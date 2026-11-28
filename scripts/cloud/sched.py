#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Alan 云主机 · 按量计费 + 定时开关机调度器

设计要点
--------
1. 钱只花在"有活干"的时候：窗口内 + 队列里有待跑作业才开机，其余时间保持关机。
2. 三重关机兜底：
   a. 云上 boot.sh 跑完队列自己调 power_off（主路径，最快停机）
   b. 本机调度器按 max_run_hours 硬超时强制关机（防止云上脚本卡死空转）
   c. 本机调度器发现已离开工作窗口超过宽限时间，强制关机
3. 全链路留痕：每次决策写 logs/sched-YYYYMMDD.log，每日用量与费用写 state/sched.json。
4. 无控制台：由 start_sched.vbs / 计划任务用 pythonw 拉起。

常用命令
--------
  python sched.py doctor              # 体检：配置/token/API/实例
  python sched.py status              # 实例状态 + 今日用量 + 估算费用
  python sched.py on                  # 立即开机（默认检查队列与限制）
  python sched.py on --force          # 强制开机，忽略窗口/队列/冷却
  python sched.py off                 # 立即关机
  python sched.py job add --film 18-恐怖列车 --stages voice,keys,motion
  python sched.py job list
  python sched.py once                # 跑一次决策就退出（计划任务用）
  python sched.py watch               # 常驻守护（默认模式）
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from autodl_api import AutoDL, AutoDLError, DryRunAutoDL  # noqa: E402

CFG_FILE = HERE / "config.json"
STATE_FILE = HERE / "state" / "sched.json"
QUEUE_FILE = HERE / "queue.json"
LOG_DIR = HERE / "logs"

DEFAULT_CFG: dict = {
    "instance_uuid": "",
    "api_base": "https://api.autodl.com",
    "token_file": "autodl.token",
    "price_per_hour": 2.78,
    "window": ["08:00", "23:59"],
    "window_grace_minutes": 60,
    "max_run_hours": 8,
    "min_on_interval_minutes": 15,
    "min_off_interval_minutes": 5,
    "max_power_on_per_day": 4,
    "poll_seconds": 180,
    "require_jobs": True,
    "boot_command": (
        "nohup bash /root/alan/cloud/boot.sh "
        ">> /root/autodl-tmp/logs/boot.log 2>&1 &"
    ),
}

DEFAULT_STATE: dict = {
    "date": "",
    "power_on_today": 0,
    "last_on_ts": 0,
    "last_off_ts": 0,
    "running_since": 0,
    "billed_seconds_today": 0,
    "last_poll_ts": 0,
    "last_status": "",
    "fake_status": "stopped",
}


# --------------------------------------------------------------------- 基础设施
def now_dt() -> datetime:
    return datetime.now()


def ts() -> float:
    return time.time()


def stamp(t: float | None = None) -> str:
    return datetime.fromtimestamp(t or ts()).strftime("%Y-%m-%d %H:%M:%S")


def day_str(t: float | None = None) -> str:
    return datetime.fromtimestamp(t or ts()).strftime("%Y-%m-%d")


def log(msg: str, level: str = "INFO") -> None:
    line = f"[{stamp()}] {level:<5} {msg}"
    try:
        if sys.stdout is not None:
            print(line, flush=True)
    except Exception:
        pass
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_DIR / f"sched-{day_str()}.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return dict(default)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        merged = dict(default)
        merged.update(data or {})
        return merged
    except Exception as e:
        log(f"读取 {path.name} 失败：{e}", "WARN")
        return dict(default)


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_cfg(explicit: str | None) -> dict:
    cfg = load_json(CFG_FILE, DEFAULT_CFG)
    if explicit:
        cfg = load_json(Path(explicit), DEFAULT_CFG)
    # 环境变量优先，便于临时覆盖
    for key, env in (("instance_uuid", "ALAN_INSTANCE_UUID"),
                     ("api_base", "AUTODL_API_BASE"),
                     ("price_per_hour", "ALAN_PRICE_PER_HOUR")):
        val = os_env(env)
        if val:
            cfg[key] = float(val) if key == "price_per_hour" else val
    return cfg


def os_env(name: str) -> str:
    import os
    return (os.environ.get(name) or "").strip()


def load_token(cfg: dict) -> str:
    env = os_env("AUTODL_TOKEN")
    if env:
        return env
    tf = cfg.get("token_file") or "autodl.token"
    path = Path(tf)
    if not path.is_absolute():
        path = HERE / path
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return ""


def load_state() -> dict:
    return load_json(STATE_FILE, DEFAULT_STATE)


def save_state(st: dict) -> None:
    save_json(STATE_FILE, st)


def load_queue() -> list:
    if not QUEUE_FILE.exists():
        return []
    try:
        data = json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
        return data.get("jobs") or []
    except Exception as e:
        log(f"queue.json 解析失败：{e}", "WARN")
        return []


def save_queue(jobs: list) -> None:
    save_json(QUEUE_FILE, {"jobs": jobs})


# --------------------------------------------------------------------- 规则
def _hm(s: str) -> int:
    h, m = str(s).split(":")
    return int(h) * 60 + int(m)


def in_window(dt: datetime, cfg: dict) -> bool:
    start, end = _hm(cfg["window"][0]), _hm(cfg["window"][1])
    cur = dt.hour * 60 + dt.minute
    if start <= end:
        return start <= cur <= end
    return cur >= start or cur <= end


def minutes_outside(dt: datetime, cfg: dict) -> int:
    """当前离工作窗口结束过了多少分钟（仅在窗口外时调用）。"""
    end = _hm(cfg["window"][1])
    cur = dt.hour * 60 + dt.minute
    return (cur - end) % 1440


def roll_day(st: dict) -> None:
    today = day_str()
    if st.get("date") != today:
        st["date"] = today
        st["power_on_today"] = 0
        st["billed_seconds_today"] = 0


def client_of(cfg: dict, st: dict, dry: bool):
    if dry:
        return DryRunAutoDL(st)
    uuid = cfg.get("instance_uuid", "")
    if not uuid:
        raise AutoDLError("NoUUID", "config.json 里没填 instance_uuid")
    return AutoDL(load_token(cfg), cfg.get("api_base", "https://api.autodl.com"))


def refresh(client, cfg: dict, st: dict) -> str:
    """拉一次状态并把计费/时长累计写回 state。"""
    uuid = cfg.get("instance_uuid") or "dry-run"
    status = client.status(uuid)
    t = ts()
    roll_day(st)
    last = st.get("last_poll_ts") or 0
    if status == "running":
        if not st.get("running_since"):
            st["running_since"] = t
        gap = min(t - last, max(cfg["poll_seconds"] * 3, 60)) if last else 0
        st["billed_seconds_today"] = int(st.get("billed_seconds_today", 0) + max(gap, 0))
    else:
        st["running_since"] = 0
    st["last_poll_ts"] = t
    st["last_status"] = status
    return status


def decide(status: str, cfg: dict, st: dict) -> tuple[str, str]:
    """返回 (动作, 原因)。动作为 on / off / hold。"""
    now = now_dt()
    if status == "running":
        up_h = (ts() - st["running_since"]) / 3600 if st.get("running_since") else 0.0
        if up_h >= float(cfg["max_run_hours"]):
            return "off", f"单次已跑 {up_h:.1f}h，达到上限 {cfg['max_run_hours']}h"
        if not in_window(now, cfg):
            outside = minutes_outside(now, cfg)
            if outside >= int(cfg["window_grace_minutes"]):
                return "off", f"已离开工作窗口 {outside} 分钟，超过宽限 {cfg['window_grace_minutes']} 分钟"
            return "hold", f"窗口外，仍在宽限期内（{outside}/{cfg['window_grace_minutes']} 分钟）"
        return "hold", f"在跑（已 {up_h:.1f}h），继续"

    # 停机状态
    if not in_window(now, cfg):
        return "hold", "窗口外，不开机"
    jobs = load_queue()
    if cfg.get("require_jobs", True) and not jobs:
        return "hold", "队列为空，不开机（省钱）"
    if st.get("last_on_ts") and ts() - st["last_on_ts"] < int(cfg["min_on_interval_minutes"]) * 60:
        return "hold", "距上次开机太近，防抖"
    if st.get("last_off_ts") and ts() - st["last_off_ts"] < int(cfg["min_off_interval_minutes"]) * 60:
        return "hold", "距上次关机太近，防抖"
    if int(st.get("power_on_today", 0)) >= int(cfg["max_power_on_per_day"]):
        return "hold", f"今日已开机 {st['power_on_today']} 次，达到上限"
    return "on", f"队列有 {len(jobs)} 个作业，窗口内，可以开机"


# --------------------------------------------------------------------- 动作
def power_on(client, cfg: dict, st: dict) -> None:
    uuid = cfg.get("instance_uuid") or "dry-run"
    log(f"开机：{uuid}  boot_command={cfg['boot_command'][:60]}...", "OPEN")
    client.power_on(uuid, cfg.get("boot_command"))
    st["last_on_ts"] = ts()
    st["power_on_today"] = int(st.get("power_on_today", 0)) + 1
    st["running_since"] = ts()


def power_off(client, cfg: dict, st: dict) -> None:
    uuid = cfg.get("instance_uuid") or "dry-run"
    log(f"关机：{uuid}", "CLOSE")
    client.power_off(uuid)
    st["last_off_ts"] = ts()
    st["running_since"] = 0


# --------------------------------------------------------------------- 命令
def cmd_doctor(a, cfg: dict, st: dict) -> int:
    ok = True
    print("== 配置 ==")
    print(f"  配置文件 : {CFG_FILE}  {'存在' if CFG_FILE.exists() else '缺失'}")
    print(f"  实例 UUID: {cfg.get('instance_uuid') or '（未填）'}")
    print(f"  计费单价 : ¥{cfg.get('price_per_hour')}/小时")
    print(f"  工作窗口 : {cfg['window'][0]} - {cfg['window'][1]}")
    print(f"  单次上限 : {cfg['max_run_hours']} 小时 | 每日最多开机 {cfg['max_power_on_per_day']} 次")
    print(f"  boot_cmd : {cfg.get('boot_command')}")
    token = load_token(cfg)
    print(f"  Token    : {'已配置（' + token[:6] + '***）' if token else '缺失（控制台→账号→设置→开发者Token）'}")
    print(f"  待跑队列 : {len(load_queue())} 个作业  ({QUEUE_FILE})")
    if not cfg.get("instance_uuid") or not token:
        print("\n[!] 缺 instance_uuid 或 token，先补齐再跑 watch。")
        ok = False
    if cfg.get("instance_uuid") and token:
        try:
            cli = AutoDL(token, cfg.get("api_base"))
            status = cli.status(cfg["instance_uuid"])
            snap = cli.snapshot(cfg["instance_uuid"])
            print("\n== 实例 ==")
            print(f"  状态     : {status}")
            print(f"  SSH      : {snap.get('ssh_command', '')}")
            print(f"  地区     : {snap.get('region_sign', '')}")
            print(f"  当前单价 : {snap.get('payg_price', '')}")
            inst = cli.find(cfg["instance_uuid"])
            if inst:
                print(f"  计费方式 : {inst.get('charge_type')}  开机于 {inst.get('started_at', {}).get('Time', '')}")
        except AutoDLError as e:
            print(f"\n[!] API 调用失败：{e}")
            ok = False
    return 0 if ok else 1


def cmd_status(a, cfg: dict, st: dict) -> int:
    cli = client_of(cfg, st, a.dry_run)
    status = refresh(cli, cfg, st)
    save_state(st)
    up_h = (ts() - st["running_since"]) / 3600 if st.get("running_since") else 0.0
    cost = st.get("billed_seconds_today", 0) / 3600 * float(cfg.get("price_per_hour", 0))
    print(f"实例      : {cfg.get('instance_uuid') or 'dry-run'}")
    print(f"状态      : {status}")
    print(f"本次已跑  : {up_h:.2f} 小时")
    print(f"今日用量  : {st.get('billed_seconds_today', 0)/3600:.2f} 小时 ≈ ¥{cost:.2f}")
    print(f"今日开机  : {st.get('power_on_today', 0)} 次 / 上限 {cfg['max_power_on_per_day']} 次")
    print(f"最近动作  : 开机 {stamp(st['last_on_ts']) if st.get('last_on_ts') else '-'} | 关机 {stamp(st['last_off_ts']) if st.get('last_off_ts') else '-'}")
    print(f"待跑队列  : {len(load_queue())} 个作业")
    _, reason = decide(status, cfg, st)
    print(f"下一次决策: {reason}")
    return 0


def cmd_on(a, cfg: dict, st: dict) -> int:
    if not a.force:
        _, reason = decide("stopped", cfg, st)
        if not reason.startswith("队列有") and not a.dry_run:
            print(f"[拒绝开机] {reason}（要无视限制请加 --force）")
            return 2
    cli = client_of(cfg, st, a.dry_run)
    status = refresh(cli, cfg, st)
    if status == "running":
        print("[跳过] 实例已在运行")
        save_state(st)
        return 0
    power_on(cli, cfg, st)
    save_state(st)
    print("[成功] 已下发开机，通常 1-3 分钟内进入 running")
    return 0


def cmd_off(a, cfg: dict, st: dict) -> int:
    cli = client_of(cfg, st, a.dry_run)
    status = refresh(cli, cfg, st)
    if status != "running":
        print(f"[跳过] 当前状态 {status}，无需关机")
        save_state(st)
        return 0
    power_off(cli, cfg, st)
    save_state(st)
    print("[成功] 已下发关机")
    return 0


def cmd_job(a, cfg: dict, st: dict) -> int:
    jobs = load_queue()
    if a.action == "list":
        if not jobs:
            print("队列为空")
        for i, j in enumerate(jobs, 1):
            print(f"{i:>2}. {j.get('film','?')}  阶段={','.join(j.get('stages') or [])}  {j.get('note','')}")
        return 0
    if a.action == "add":
        if not a.film:
            print("缺少 --film")
            return 2
        jobs.append({
            "film": a.film,
            "stages": [s.strip() for s in (a.stages or "full").split(",") if s.strip()],
            "note": a.note or "",
            "added_at": stamp(),
        })
        save_queue(jobs)
        print(f"[成功] 已加入队列，共 {len(jobs)} 个作业")
        return 0
    if a.action == "rm":
        if not a.film:
            print("缺少 --film")
            return 2
        left = [j for j in jobs if j.get("film") != a.film]
        save_queue(left)
        print(f"[成功] 移除 {len(jobs)-len(left)} 个，剩 {len(left)} 个")
        return 0
    if a.action == "clear":
        save_queue([])
        print("[成功] 队列已清空")
        return 0
    print("未知动作，用 add/list/rm/clear")
    return 2


def tick(cli, cfg: dict, st: dict, dry: bool) -> str:
    status = refresh(cli, cfg, st)
    action, reason = decide(status, cfg, st)
    log(f"状态={status} 决策={action} 原因={reason}")
    if action == "on":
        power_on(cli, cfg, st)
    elif action == "off":
        power_off(cli, cfg, st)
    save_state(st)
    return action


def cmd_once(a, cfg: dict, st: dict) -> int:
    cli = client_of(cfg, st, a.dry_run)
    tick(cli, cfg, st, a.dry_run)
    return 0


def cmd_watch(a, cfg: dict, st: dict) -> int:
    log(f"调度器启动：窗口 {cfg['window'][0]}-{cfg['window'][1]}，"
        f"上限 {cfg['max_run_hours']}h/次，轮询 {cfg['poll_seconds']}s，dry_run={a.dry_run}", "START")
    cli = client_of(cfg, st, a.dry_run)
    while True:
        try:
            tick(cli, cfg, st, a.dry_run)
        except AutoDLError as e:
            log(f"API 异常：{e}", "ERROR")
        except KeyboardInterrupt:
            log("收到中断，退出", "STOP")
            return 0
        except Exception:
            log("未捕获异常：\n" + traceback.format_exc(), "ERROR")
        time.sleep(max(int(cfg["poll_seconds"]), 30))


# --------------------------------------------------------------------- 入口
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Alan 云主机按量计费调度器")
    parser.add_argument("--config", help="自定义 config.json 路径")
    parser.add_argument("--dry-run", action="store_true", help="不调真实 API，只演练决策")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor")
    sub.add_parser("status")

    p_on = sub.add_parser("on")
    p_on.add_argument("--force", action="store_true")

    sub.add_parser("off")
    sub.add_parser("once")
    sub.add_parser("watch")

    p_job = sub.add_parser("job")
    p_job.add_argument("action", choices=["add", "list", "rm", "clear"])
    p_job.add_argument("--film")
    p_job.add_argument("--stages")
    p_job.add_argument("--note")

    a = parser.parse_args(argv)
    cfg = load_cfg(a.config)
    st = load_state()

    handlers = {
        "doctor": cmd_doctor,
        "status": cmd_status,
        "on": cmd_on,
        "off": cmd_off,
        "job": cmd_job,
        "once": cmd_once,
        "watch": cmd_watch,
    }
    return handlers[a.cmd](a, cfg, st)


if __name__ == "__main__":
    sys.exit(main())
