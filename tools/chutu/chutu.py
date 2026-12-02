# -*- coding: utf-8 -*-
"""
chutu — Alan 频道「AI 关键帧」出图管线（单一入口，替代一次性脚本）

六步流水：
    split   配音时码 -> 切镜草稿 shots_src.json（2-4s/镜，镜号由脚本生成，禁止手编）
    build   plan.json + shots_src.json -> shots_gen.json + 分镜表.md（同源一次导出）
    refs    备参考图：pad_<code>.png / <code>_face.png / c_<code>_<preset>.png（ComfyUI 机执行）
    run     批量出图，封装 kf04.py（ComfyUI 机执行）
    check   四项校验：镜号连续 / 时长 2-4s / 图 1024x576 / 缺图清单
    doctor  ComfyUI 单实例、显存、脚本在位

用法示例：
    python chutu.py split --codec "D:\\@kaifa\\Alan\\原片\\04-豹妹\\04-豹妹配音时码.json" --out shots_src.json
    python chutu.py build --src shots_src.json --plan plan.json --md 分镜表.md --gen shots_gen.json
    python chutu.py check --src shots_src.json --gen shots_gen.json --md 分镜表.md --out D:\\@kaifa\\outputs\\04bao\\v2
    python chutu.py refs  --codes houli_h1,houli_h2 --presets waist,face,legs
    python chutu.py run   --gen shots_gen.json --out D:\\@kaifa\\outputs\\04bao\\v2 --batch 10
    python chutu.py run   --gen shots_gen.json --only S007,S016,S017 --force --seed-offset 1000
    python chutu.py doctor

约定（写在提示词里的硬规则见 chutu.md）：
    - 参考图上限 2 张：1 张≈60s，2 张≈63s，3 张≈216s（167 镜会拖到 10 小时）
    - i2i 第一张参考是「裁切到该景别的 16:9 画布」，不是 pad 全身画布（pad 会锁死姿态）
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

COMFY_SCRIPTS = r"D:\@kaifa\ComfyUI\scripts"
PY_COMFY = r"D:\@kaifa\ComfyUI\venv\Scripts\python.exe"
COMFY_URL = "http://127.0.0.1:8188"
W, H = 1024, 576


# ---------------------------------------------------------------- 小工具
def read_json(p):
    with open(p, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(p, obj):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def png_size(path):
    """不依赖 PIL 读 PNG 宽高。"""
    with open(path, "rb") as f:
        head = f.read(33)
    if len(head) < 33 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def mmss(t):
    return "%d:%05.2f" % (int(t) // 60, t - (int(t) // 60) * 60)


# ---------------------------------------------------------------- split
def cmd_split(a):
    j = read_json(a.codec)
    chunks = sorted(j.get("chunks") or j.get("groups_data") or [], key=lambda x: x["index"])
    if not chunks:
        sys.exit("[err] 时码 json 里没有 chunks")

    merge = {int(x) for x in a.merge.split(",") if x.strip()} if a.merge else set()

    # 0) BLOCKS：跨音组共用一个视觉块（如 1-2 组合成 3 镜等分），格式 "1-2:3,92-93:2"
    blocks = {}
    for spec in (a.blocks or "").split(","):
        if not spec.strip():
            continue
        rng, n = spec.split(":")
        b0, _, b1 = rng.partition("-")
        blocks[(int(b0), int(b1 or b0))] = int(n)

    # 1) 先把超长音组按 target 等分成多段（音组本身不可切，只能均分）
    segs = []
    i = 0
    while i < len(chunks):
        c = chunks[i]
        hit = next(((k, v) for k, v in blocks.items() if k[0] == c["index"]), None)
        if hit:
            (b0, b1), n = hit
            grp = [x for x in chunks if b0 <= x["index"] <= b1]
            s = float(grp[0]["start"])
            e = float(grp[-1]["start"]) + float(grp[-1]["duration"])
            step = (e - s) / n
            txt = "".join(x.get("text", "") for x in grp)
            for j in range(n):
                segs.append({"start": s + j * step, "end": s + (j + 1) * step, "dur": step,
                             "text": txt, "index": b0 if j == 0 else b1, "force": False})
            i += len(grp)
            continue
        dur = float(c["duration"])
        s = float(c["start"])
        k = 1 if dur <= a.max + 1e-6 else int(math.ceil(dur / a.target))
        step = dur / k
        for j in range(k):
            segs.append({"start": s + j * step, "end": s + (j + 1) * step, "dur": step,
                         "text": c.get("text", ""), "index": c["index"],
                         "force": (c["index"] in merge and j == 0)})
        i += 1

    # 2) 短段（<min）与强制段并入前一镜，保证镜号无空洞
    groups = []
    for sg in segs:
        if groups and (sg["force"] or sg["dur"] < a.min):
            groups[-1].append(sg)
        elif groups and groups[-1][0]["force"]:
            groups[-1].append(sg)
        else:
            groups.append([sg])
    if len(groups) > 1 and groups[0][0]["dur"] < a.min:
        groups[1] = groups[0] + groups[1]
        groups.pop(0)

    # 3) 编号由这里生成，后续任何环节都不许手改
    shots, warn = [], []
    for n, b in enumerate(groups, 1):
        s, e = b[0]["start"], b[-1]["end"]
        dur = round(e - s, 3)
        sid = "S%03d" % n
        if dur > a.max + 0.05:
            warn.append("%s 超 %.2fs（音组不可分，做长镜处理）" % (sid, a.max))
        shots.append({"id": sid, "i0": b[0]["index"], "i1": b[-1]["index"],
                      "start": round(s, 3), "end": round(e, 3), "dur": dur,
                      "text": "".join(dict.fromkeys(x["text"] for x in b))})

    out = {"source": os.path.abspath(a.codec), "total": len(shots),
           "sum_dur": round(sum(s["dur"] for s in shots), 3), "shots": shots}
    write_json(a.out, out)
    print("[ok] %d 镜 -> %s（总 %.2fs，均 %.2fs，最长 %.2fs）" % (
        len(shots), a.out, out["sum_dur"], out["sum_dur"] / len(shots),
        max(s["dur"] for s in shots)))
    for w in warn:
        print("[warn] " + w)


# ---------------------------------------------------------------- build
def cmd_build(a):
    src = read_json(a.src)
    plan = read_json(a.plan) if a.plan and os.path.exists(a.plan) else {}
    style = plan.get("style", "").strip()
    guard = plan.get("guard", "").strip()

    # plan.shots 支持按镜号；plan.chunks 支持按音组顺序吃掉该组镜数
    byid = dict(plan.get("shots") or {})
    seq = []
    for chunk_key, items in (plan.get("chunks") or {}).items():
        k = int(chunk_key)
        idxs = [i for i, s in enumerate(src["shots"]) if int(s["i0"]) <= k <= int(s["i1"])]
        if not idxs:
            print("[warn] plan.chunks[%s] 找不到对应镜" % chunk_key)
            continue
        base = idxs[0]
        for n, it in enumerate(items):
            if base + n < len(src["shots"]):
                seq.append((base + n, it))
            else:
                print("[warn] plan.chunks[%s] 镜头数超了，第 %d 条丢弃" % (chunk_key, n + 1))
    for pos, it in seq:
        byid.setdefault(src["shots"][pos]["id"], it)

    gen, rows = [], []
    for n, s in enumerate(src["shots"], 1):
        p = byid.get(s["id"], {})
        shot = p.get("shot", "")
        angle = p.get("angle", "")
        desc = p.get("desc", "")
        if shot or angle:
            head = shot + ("，" + angle if angle else "") + "："
        else:
            head = ""
        body = (head + desc).strip("：。 ")
        if body and not body.endswith("。"):
            body += "。"
        body = (body + style + guard).strip()
        refs = p.get("refs") or []
        gen.append({
            "id": s["id"],
            "mode": p.get("mode") or ("i2i" if refs else "t2i"),
            "refs": refs,
            "body": body,
            "dur": s["dur"],
            "seed": p.get("seed", (a.seed_base + n)),
        })
        rows.append("| %s | %s | %s | %.2f | %s %s | %s | %s |" % (
            s["id"], mmss(s["start"]), mmss(s["end"]), s["dur"],
            shot or "-", angle or "", desc.replace("|", "/") or "（待填）",
            p.get("ref", "-")))

    write_json(a.gen, {"style": style, "guard": guard, "shots": gen})

    if a.md:
        lines = ["# %s 关键帧分镜表（chutu 导出）" % a.name,
                 "",
                 "> 由 `chutu.py build` 从 `%s` 一次导出；镜号来自切镜脚本，勿手改。" % os.path.basename(a.src),
                 "",
                 "| 镜号 | 入点 | 出点 | 时长 | 景别 机位 | 画面 | 造型 |",
                 "| --- | --- | --- | --- | --- | --- | --- |"] + rows
        os.makedirs(os.path.dirname(os.path.abspath(a.md)) or ".", exist_ok=True)
        with open(a.md, "w", encoding="utf-8-sig") as f:
            f.write("\n".join(lines) + "\n")
        print("[ok] %s" % a.md)
    filled = sum(1 for g in gen if g["body"])
    print("[ok] %s（%d 镜，已填画面 %d 镜）" % (a.gen, len(gen), filled))


# ---------------------------------------------------------------- refs
def cmd_refs(a):
    if not os.path.isdir(COMFY_SCRIPTS):
        sys.exit("[ERR] 找不到 %s，refs 必须在 ComfyUI 机执行" % COMFY_SCRIPTS)
    py = PY_COMFY if os.path.exists(PY_COMFY) else sys.executable
    codes = [c.strip() for c in a.codes.split(",") if c.strip()]
    if codes:
        r = subprocess.run([py, os.path.join(COMFY_SCRIPTS, "prep_refs04.py")] + codes,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(r.stdout.strip())
        if r.returncode:
            print(r.stderr.strip())
    for c in codes:
        for ps in [x.strip() for x in a.presets.split(",") if x.strip()]:
            cmd = [py, os.path.join(COMFY_SCRIPTS, "crop_canvas04.py"), c, ps]
            r = subprocess.run(cmd, capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            print("[refs] %s/%s -> %s" % (c, ps, (r.stdout or r.stderr).strip()[:120]))


# ---------------------------------------------------------------- run
def cmd_run(a):
    if not os.path.isdir(COMFY_SCRIPTS):
        sys.exit("[ERR] 找不到 %s，run 必须在 ComfyUI 机执行" % COMFY_SCRIPTS)
    data = read_json(a.gen)
    shots = data.get("shots", data)
    if a.only:
        want = {x.strip() for x in a.only.split(",") if x.strip()}
        shots = [s for s in shots if s["id"] in want]
        if not shots:
            sys.exit("[ERR] --only 没匹配到镜号")
    for s in shots:
        if a.force:
            s["force"] = True
        if a.seed_offset:
            s["seed"] = int(s.get("seed", 0)) + a.seed_offset

    tmp = os.path.join(tempfile.gettempdir(), "chutu_run_%d.json" % os.getpid())
    write_json(tmp, {"style": data.get("style", ""), "guard": data.get("guard", ""), "shots": shots})
    py = PY_COMFY if os.path.exists(PY_COMFY) else sys.executable
    cmd = [py, os.path.join(COMFY_SCRIPTS, "kf04.py"), "--shots", tmp,
           "--out", a.out, "--batch", str(a.batch)]
    print("[run] %d 镜 -> %s" % (len(shots), a.out))
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    ok = re.findall(r"\[ok\]\s+(S\d+)\s*->\s*(.+?\.png)", r.stdout or "")
    err = re.findall(r"\[ERR\].*", r.stdout or "")
    for sid, p in ok:
        print("[ok] %s -> %s" % (sid, p))
    for e in err:
        print(e)
    if r.returncode and not ok:
        print((r.stderr or "")[-2000:])
    print("[run] 完成 %d / %d" % (len({s for s, _ in ok}), len(shots)))


# ---------------------------------------------------------------- check
def cmd_check(a):
    problems = []
    src = read_json(a.src)["shots"] if a.src else None
    gen = read_json(a.gen)
    gshots = gen.get("shots", gen)

    ids = [s["id"] for s in gshots]
    want = ["S%03d" % i for i in range(1, len(ids) + 1)]
    if a.prefix_zero is not False and ids != want:
        diff = [(i + 1, w, g) for i, (w, g) in enumerate(zip(want, ids)) if w != g]
        problems.append("镜号不连续/有缺：%s" % diff[:5])

    if src and len(src) != len(gshots):
        problems.append("shots_src(%d) 与 shots_gen(%d) 数量不一致" % (len(src), len(gshots)))

    if a.md and os.path.exists(a.md):
        n_rows = sum(1 for ln in open(a.md, encoding="utf-8-sig") if re.match(r"\|\s*S\d{3}\s*\|", ln))
        if n_rows != len(gshots):
            problems.append("md 表 %d 行 vs json %d 镜" % (n_rows, len(gshots)))

    for s in gshots:
        d = s.get("dur")
        if d is not None and not (a.min - 1e-6 <= d <= a.max + 1e-6):
            problems.append("%s 时长 %.2fs 越界（%.1f-%.1f）" % (s["id"], d, a.min, a.max))
        if not s.get("body"):
            problems.append("%s 提示词为空" % s["id"])
        if len(s.get("refs") or []) > 2:
            problems.append("%s 参考图 %d 张 > 2（单张会从 63s 涨到 216s）" % (s["id"], len(s["refs"])))

    missing, bad = [], []
    if a.out and os.path.isdir(a.out):
        for s in gshots:
            p = os.path.join(a.out, s["id"] + ".png")
            if not os.path.exists(p):
                missing.append(s["id"])
                continue
            sz = png_size(p)
            if sz != (W, H):
                bad.append("%s %s" % (s["id"], sz))
    elif a.out:
        problems.append("输出目录不存在：%s" % a.out)

    print("镜数 %d | 已出图 %d | 缺 %d" % (len(gshots), len(gshots) - len(missing), len(missing)))
    if missing:
        print("缺图：" + ",".join(missing))
    if bad:
        print("尺寸不符：" + "; ".join(bad))
    for p in problems:
        print("[warn] " + p)
    if not (problems or missing or bad):
        print("[ok] 四项校验全过")
    return 1 if (missing or bad) else 0


# ---------------------------------------------------------------- variant
# 双版本：先出油管版（深V/裸背可以，不露点），定稿后只把"露"的镜换成安全版，重渲相关段 -> 抖音版
SAFE_WORDS = ("深V", "深v", "裸背", "露背", "乳沟", "吊带", "睡裙", "内衣",
              "肩头滑", "胸前", "半裸", "裸")


def cmd_variant(a):
    data = read_json(a.gen)
    shots = data.get("shots", data)
    want = {x.strip() for x in a.shots.split(",") if x.strip()}
    hit, why = [], {}
    for s in shots:
        words = [w for w in SAFE_WORDS if w in (s.get("body") or "")]
        if s["id"] in want or (words and not want):
            hit.append(s["id"])
            if words:
                why[s["id"]] = "/".join(sorted(set(words)))
    if not hit:
        sys.exit("[err] 没扫到需要换的镜，用 --shots 手工点名")

    out = []
    for s in shots:
        if s["id"] not in hit:
            continue
        t = {"id": s["id"], "mode": s.get("mode", "i2i"), "refs": s.get("refs") or [],
             "body": s.get("body", ""), "dur": s.get("dur"),
             "seed": int(s.get("seed", 0)) + 1000, "force": True}
        out.append(t)
    write_json(a.out, {"style": data.get("style", ""), "guard": data.get("guard", ""),
                       "shots": out})
    print("[ok] 抖音版替换清单 %d 镜 -> %s" % (len(out), a.out))
    print("镜号：" + ",".join(hit))
    for k, v in why.items():
        print("  %s 命中：%s" % (k, v))
    print("[next] 把这 %d 张的 refs 换成不露的景别（upper/neck/face）再出，"
          "然后按 films\\<片>\\safe_overrides.json 交给 `chutu.py stage douyin`" % len(out))

    if a.overrides:
        ov = {"suffix": "_douyin",
              "out_name": "%s-抖音安全版.mp4" % a.name,
              "segments": {a.project: {i: "keys_safe/%s.png" % i for i in hit}}}
        write_json(a.overrides, ov)
        print("[ok] safe_overrides 骨架 -> %s（按段拆分后填进 films\\<片>\\）" % a.overrides)


# ---------------------------------------------------------------- stage
PIPE_STAGES = ("voice", "sfx", "motion", "film", "douyin", "deliver", "cover", "publish", "clean")


def cmd_stage(a):
    """下游执行器：转发给 pipeline.py（配音/音效/运镜/合成/抖音版/交付/封面/发布）。"""
    if a.what not in PIPE_STAGES:
        sys.exit("[err] stage 只接 %s" % "/".join(PIPE_STAGES))
    py = os.path.join(a.root, "pipeline.py")
    if not os.path.exists(py):
        sys.exit("[err] 找不到 %s" % py)
    cmd = [sys.executable, py, a.what] + list(a.rest)
    print("[stage] pipeline.py " + " ".join(cmd[2:]))
    return subprocess.call(cmd)


# ---------------------------------------------------------------- doctor
def cmd_doctor(a):
    ok = True
    for f in ("kf04.py", "i2i_qwen21.py", "t2i_qwen21.py", "pad16x9.py",
              "crop_canvas04.py", "prep_refs04.py"):
        p = os.path.join(COMFY_SCRIPTS, f)
        print(("[ok] " if os.path.exists(p) else "[MISS] ") + f)
        ok &= os.path.exists(p)
    try:
        with urllib.request.urlopen(COMFY_URL + "/system_stats", timeout=8) as r:
            st = json.loads(r.read().decode("utf-8"))
        dev = st.get("devices", [{}])[0]
        print("[ok] ComfyUI %s vram %d MiB free %d MiB" % (
            dev.get("name", "?"), dev.get("vram_total", 0) // 1048576,
            dev.get("vram_free", 0) // 1048576))
    except Exception as e:
        print("[ERR] ComfyUI 不可达 %s：%s" % (COMFY_URL, e))
        ok = False
    try:
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
              "Where-Object { $_.CommandLine -like '*main.py*' } | "
              "Select-Object ProcessId,ParentProcessId | ConvertTo-Json -Compress")
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace").stdout.strip()
        rows = json.loads(out) if out else []
        rows = rows if isinstance(rows, list) else [rows]
        ids = {r["ProcessId"] for r in rows}
        roots = [r for r in rows if r.get("ParentProcessId") not in ids]
        print("[%s] ComfyUI 实例 %d 个（venv launcher 子进程属正常，别一起杀）%s" % (
            "ok" if len(roots) <= 1 else "warn", len(roots),
            "" if len(roots) <= 1 else " —— 双实例！先看父子再动手"))
        ok &= len(roots) <= 1
    except Exception as e:
        print("[warn] 进程检查失败：%s" % e)
    return 0 if ok else 1


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(prog="chutu", description="Alan 关键帧出图管线")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("split", help="配音时码 -> 切镜草稿")
    s.add_argument("--codec", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--min", type=float, default=2.0)
    s.add_argument("--max", type=float, default=4.0)
    s.add_argument("--target", type=float, default=3.2, help="超长音组按此长度等分（3.2 可复现 v2 的 167 镜）")
    s.add_argument("--blocks", default="", help="跨音组共用视觉块，如 1-2:3,92-93:2")
    s.add_argument("--merge", default="", help="强制并入前一镜的音组 index，逗号分隔")
    s.set_defaults(func=cmd_split)

    b = sub.add_parser("build", help="切镜草稿 + plan -> gen json + md")
    b.add_argument("--src", required=True)
    b.add_argument("--plan", default="")
    b.add_argument("--gen", required=True)
    b.add_argument("--md", default="")
    b.add_argument("--name", default="未命名")
    b.add_argument("--seed-base", type=int, default=930000)
    b.set_defaults(func=cmd_build)

    r = sub.add_parser("refs", help="备参考图（ComfyUI 机）")
    r.add_argument("--codes", required=True)
    r.add_argument("--presets", default="face,upper,waist,legs")
    r.set_defaults(func=cmd_refs)

    u = sub.add_parser("run", help="批量出图（ComfyUI 机）")
    u.add_argument("--gen", required=True)
    u.add_argument("--out", required=True)
    u.add_argument("--batch", type=int, default=10)
    u.add_argument("--only", default="")
    u.add_argument("--force", action="store_true")
    u.add_argument("--seed-offset", type=int, default=0)
    u.set_defaults(func=cmd_run)

    c = sub.add_parser("check", help="四项校验")
    c.add_argument("--src", default="")
    c.add_argument("--gen", required=True)
    c.add_argument("--md", default="")
    c.add_argument("--out", default="")
    c.add_argument("--min", type=float, default=2.0)
    c.add_argument("--max", type=float, default=4.0)
    c.add_argument("--prefix-zero", dest="prefix_zero", action="store_true", default=True)
    c.set_defaults(func=cmd_check)

    d = sub.add_parser("doctor", help="环境体检")
    d.set_defaults(func=cmd_doctor)

    v = sub.add_parser("variant", help="抖音版替换清单")
    v.add_argument("--gen", required=True)
    v.add_argument("--out", required=True)
    v.add_argument("--shots", default="", help="手工点名要换的镜号，逗号分隔")
    v.add_argument("--project", default="", help="段工程名，用于生成 safe_overrides")
    v.add_argument("--overrides", default="", help="顺带输出 safe_overrides.json 骨架")
    v.add_argument("--name", default="片名")
    v.set_defaults(func=cmd_variant)

    st = sub.add_parser("stage", help="下游执行器：转发 pipeline.py")
    st.add_argument("what")
    st.add_argument("--root", default=r"D:\@kaifa\Alan")
    st.add_argument("rest", nargs=argparse.REMAINDER)
    st.set_defaults(func=cmd_stage)

    a = ap.parse_args()
    rc = a.func(a)
    sys.exit(rc or 0)


if __name__ == "__main__":
    main()


