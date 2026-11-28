# -*- coding: utf-8 -*-
"""Alan 出片管线 · 唯一入口

一条片只有这套流程：
  口播稿 → 配音 → 分镜表 → 定妆 → 锚点图 → 关键帧 → 审查 → 音效 → 渲染运镜 → 成片 → 交付 → 封面 → 发布信息

不读原片、不做原片剪辑匹配；画面全部由定妆+锚点派生出来。

用法（在 D:\\@kaifa\\Alan 下）：
  python pipeline.py doctor     --film 18-恐怖列车
  python pipeline.py script     --film 18-恐怖列车
  python pipeline.py voice      --film 18-恐怖列车 [--rebuild]
  python pipeline.py segments   --film 18-恐怖列车 [--init | --names ... --starts ...]
  python pipeline.py storyboard --film 18-恐怖列车 --segment 18_片头第一大段
  python pipeline.py cast       --film 18-恐怖列车 --project 18_片头第一大段 [--force]
  python pipeline.py anchors    --film 18-恐怖列车 --project 18_片头第一大段 [--force]
  python pipeline.py keys       --film 18-恐怖列车 --project 18_片头第一大段 [--ids S01 S02] [--force]
  python pipeline.py review     --project 18_片头第一大段
  python pipeline.py beauty     --film 18-恐怖列车 [--warn]
  python pipeline.py sfx        --film 18-恐怖列车
  python pipeline.py motion     --project 18_片头第一大段 [--concurrency 2]
  python pipeline.py compose    --film 18-恐怖列车 --project 18_片头第一大段
  python pipeline.py film       --film 18-恐怖列车 [--dry-run] [--legacy] [--skip-qc]
  python pipeline.py deliver    --film 18-恐怖列车 [--dry-run]
  python pipeline.py loudness   --file out/18-恐怖列车/成片.mp4
  python pipeline.py clean      --film 18-恐怖列车 [--dry-run] [--projects] | --all

约定：配音引擎在管线外（GPT-SoVITS），其余（出图服务 ComfyUI、运镜、字幕、质感、成片）都在本仓库。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / "tupian"
SCRIPTS = ENGINE / "scripts"
PROJECTS = ENGINE / "projects"
FILMS = ROOT / "films"
VENV = Path(r"D:\@kaifa\PeiYin\GPT-SoVITS\.venv\Scripts\python.exe")
COMFY = os.environ.get("COMFY_URL", "http://127.0.0.1:8288")
TP_LIMIT = -1.0  # 成片真峰上限 dBTP

# PATH 兜底：node（remotion 运镜）与 ffmpeg（合成）在部分终端里缺失，统一在这里补上
_NODE = Path(r"C:\Program Files\nodejs")
_FF = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
_FFBIN = next((p for p in _FF.glob("Gyan.FFmpeg*/**/bin") if p.is_dir()), None)
_PRE = [str(p) for p in (_NODE, _FFBIN) if p and Path(p).is_dir()]
ENV = dict(os.environ, COMFY_URL=COMFY, PYTHONUTF8="1",
           PATH=";".join(_PRE + [os.environ.get("PATH", "")]))


def ffmpeg() -> str:
    cand = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if cand:
        return cand
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    for p in base.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
        return str(p)
    raise SystemExit("找不到 ffmpeg，请设置 FFMPEG")


def run(cmd: list, py: Path | None = None, cwd: Path | None = None) -> int:
    exe = str(py or sys.executable)
    print("→", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([exe, *cmd], cwd=str(cwd or ROOT), env=ENV).returncode


def beauty_gate(film: str) -> int:
    """美女关键帧 >=60% + 外观规则门禁（2026-11-26）；legacy 片自动豁免。"""
    print("→ [gate] 美女关键帧比例 + 外观规则", flush=True)
    return subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / "beauty_ratio.py"),
                           "--film", film], cwd=str(ROOT), env=ENV).returncode


def work(film: str) -> Path:
    w = FILMS / film
    if not w.exists():
        raise SystemExit(f"没有这个片目录：{w}")
    return w


def build(film: str) -> Path:
    b = work(film) / "build"
    b.mkdir(parents=True, exist_ok=True)
    return b


def segments_of(film: str) -> list:
    """段边界唯一真源：films/<片>/build/story_segments.json"""
    p = build(film) / "story_segments.json"
    if not p.exists():
        raise SystemExit(f"缺分段边界文件：{p}（先跑 pipeline.py segments）")
    d = json.loads(p.read_text(encoding="utf-8"))
    return d["segments"]


def load_plan(film: str):
    p = build(film) / "segment_plan.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def sentences_of(film: str, source: str = "voice"):
    """按 shots_from_voice 的同一口径切句，保证句号与分镜一致。

    source=voice：按 voice_peiyin 的 chunk 标点切句；
    source=segments：按 build/segments.json 的句子切分（content.json 与它逐句对齐时用）。
    """
    if not (build(film) / "voice_peiyin.json").exists():
        raise SystemExit(f"缺时间轴：{build(film) / 'voice_peiyin.json'}（先跑 voice）")
    sp = SCRIPTS / "shots_from_voice.py"
    spec = importlib.util.spec_from_file_location("alan_sfv", sp)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if source == "segments":
        return mod.load_timeline_from_segments(film)
    return mod.load_timeline(film)


def write_story_segments(film: str, plan: dict, out_name: str = "", dry_run: bool = False) -> dict:
    """segment_plan.json（8 段起始句号）+ voice_peiyin.json（实测时码）→ story_segments.json"""
    data, sents = sentences_of(film, plan.get("source", "voice"))
    items = sorted(plan.get("segments", []), key=lambda x: int(x["start_sentence"]))
    if not items:
        raise SystemExit("segment_plan 里没有 segments")
    seen = set()
    for x in items:
        idx = int(x["start_sentence"])
        if idx < 1 or idx > len(sents):
            raise SystemExit(f"段 {x['id']} 的起始句号 {idx} 超出 1..{len(sents)}")
        if idx in seen:
            raise SystemExit(f"段 {x['id']} 的起始句号重复：{idx}")
        seen.add(idx)
    segs = []
    for i, x in enumerate(items):
        idx = int(x["start_sentence"]) - 1
        start = float(sents[idx]["start"])
        end = float(sents[int(items[i + 1]["start_sentence"]) - 1]["start"]) if i + 1 < len(items) else float(data["duration"])
        if end <= start:
            raise SystemExit(f"段 {x['id']} 的时码不递增：{start} → {end}")
        rec = {"id": x["id"], "project": x.get("project") or x["id"]}
        if x.get("name"):
            rec["name"] = x["name"]
        if x.get("start_sentence"):
            rec["from_sentence"] = int(x["start_sentence"])
        rec.update({"start": round(start, 3), "end": round(end, 3)})
        segs.append(rec)
    payload = {
        "film": film,
        "out_name": out_name or plan.get("out_name") or f"{film}.mp4",
        "note": plan.get("note") or "八段边界唯一真源；时码由 segment_plan.json + voice_peiyin.json 计算",
        "segments": segs,
    }
    if not dry_run:
        p = build(film) / "story_segments.json"
        p.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return payload


def find_segment_out(proj: Path, pid: str) -> Path | None:
    exact = proj / "out" / f"{pid}_1080p24.mp4"
    if exact.exists():
        return exact
    # 09 片旧命名是 *_1080p24_sfx.mp4；沿用命中，避免 legacy 拼片误报缺段
    for pat in ("*_1080p24.mp4", "*_1080p24_sfx.mp4"):
        cand = [p for p in (proj / "out").glob(pat) if p.is_file()]
        if cand:
            return max(cand, key=lambda p: p.stat().st_mtime)
    return None


def measure_loudness(path: Path) -> tuple:
    """读 loudnorm 的 input_i / input_tp；真峰门禁用。"""
    cmd = [ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-vn",
           "-af", "loudnorm=I=-14:TP=-2.0:print_format=json", "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = (p.stderr or "") + (p.stdout or "")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", text, re.S)
    if not m:
        raise SystemExit(f"loudnorm 未返回 JSON（ffmpeg rc={p.returncode}）")
    d = json.loads(m.group(0))
    return float(d["input_i"]), float(d["input_tp"])


def ffprobe() -> str:
    return str(Path(ffmpeg()).with_name("ffprobe.exe"))


def image_size(path: Path) -> tuple:
    p = subprocess.run([ffprobe(), "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height",
                        "-of", "csv=s=x:p=0", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    s = (p.stdout or "").strip()
    if "x" in s:
        w, h = s.split("x")[:2]
        return int(w), int(h)
    raise SystemExit(f"读不到图片尺寸：{path}（ffprobe rc={p.returncode}）")


def path_size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    if p.is_dir():
        total = 0
        for f in p.rglob("*"):
            if f.is_file():
                try:
                    total += f.stat().st_size
                except OSError:
                    pass
        return total
    return 0


def _remove(p: Path, dry: bool) -> tuple:
    if not p.exists():
        return 0, []
    size = path_size(p)
    if dry:
        print(f"[dry] {p}  {size / 2**20:.1f} MB")
        return size, []
    try:
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
        print(f"rm  {p}  {size / 2**20:.1f} MB")
        return size, []
    except OSError as e:
        print(f"[skip] {p} -> {e}")
        return 0, [str(p)]


def render_running() -> bool:
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"name='node.exe'\" | "
             "Select-Object -ExpandProperty CommandLine"],
            capture_output=True, text=True, timeout=20).stdout
        return "remotion" in out.lower()
    except Exception:
        return False


def projects_of(film: str) -> list:
    ids = []
    try:
        ids = [s.get("project") or s["id"] for s in segments_of(film)]
    except SystemExit:
        pass
    if not ids:
        for proj in sorted(PROJECTS.iterdir()):
            sj = proj / "shots.json"
            if not sj.exists():
                continue
            try:
                meta = json.loads(sj.read_text(encoding="utf-8")).get("meta", {})
            except Exception:
                continue
            if meta.get("film") == film:
                ids.append(proj.name)
    return sorted(set(ids))


# ---------------- stages ----------------

def cmd_doctor(a) -> int:
    print("ffmpeg :", ffmpeg())
    print("disk   :", f"{shutil.disk_usage(ROOT).free / 2**30:.0f} GiB free")
    print("python :", sys.executable)
    print("venv   :", VENV, "ok" if VENV.exists() else "缺失")
    try:
        import urllib.request
        with urllib.request.urlopen(COMFY + "/system_stats", timeout=6) as r:
            st = json.loads(r.read().decode("utf-8"))
            vram = st.get("devices", [{}])[0].get("vram_free", 0) / 2**30
            print("comfy  :", COMFY, "ok", r.status, f"VRAM {vram:.1f} GiB free")
    except Exception as e:
        print("comfy  :", COMFY, "不可用 ->", e)
    for p in ("assets/bgm/铅黄 悲伤 Spirit_of_the_Dead.mp3", "assets/film_wear.png"):
        print(("ok   " if (ENGINE / p).exists() else "缺失 "), "tupian/" + p)
    if a.film:
        w = work(a.film)
        for f in ("口播稿_定稿.txt", "配音.wav", "build/voice_peiyin.json",
                  "build/segments.json", "build/story_segments.json"):
            print(("ok   " if (w / f).exists() else "待产 "), f)
    if getattr(a, "disk", False):
        print("=== 大目录 ===")
        for label, base in (("projects", PROJECTS), ("out", ROOT / "out"), ("films", FILMS)):
            if not base.exists():
                continue
            rows = []
            for p in base.iterdir():
                if p.is_dir():
                    rows.append((path_size(p), p))
            rows.sort(reverse=True)
            for size, p in rows[:8]:
                print(f"  {size / 2**30:7.2f} G  {label}/{p.name}")
        orphans = []
        for p in PROJECTS.iterdir():
            if p.is_dir() and not (p / "content.json").exists() and not (p / "shots.json").exists():
                orphans.append(p.name)
        print("  孤儿 projects:", ", ".join(sorted(orphans)) or "无")
    return 0


def cmd_script(a) -> int:
    w = work(a.film)
    rc = run(["scripts/prep_script.py", "--work", str(w)])
    if rc:
        return rc
    rc = run(["scripts/voice/script_audit.py", "--work", str(w), "--apply"])
    if rc:
        return rc
    return run(["scripts/voice/pronounce_gate.py", "--work", str(w)])


def cmd_voice(a) -> int:
    w = work(a.film)
    if getattr(a, "rebuild", False):
        # 组尾被截的修补路径：按原句全量重合成 + 逐组两字级验收
        return run(["scripts/voice/rebuild_voice.py", "--work", str(w)], py=VENV)
    for i in range(a.rounds):
        rc = run(["scripts/voice/voice_groups_resume.py", "--work", str(w),
                  "--group-chars", "45", "--budget-seconds", "300"], py=VENV)
        if rc == 0:
            break
        if rc not in (3, 4):
            return rc
    else:
        print("还有组没合成，再跑一次 voice")
    rc = run(["scripts/voice/voice_asr_check.py", "--work", str(w), "--min-span", "2"], py=VENV)
    if rc:
        return rc
    return run(["scripts/voice/voice_groups_resume.py", "--work", str(w), "--assemble-only"], py=VENV)


def cmd_sfx(a) -> int:
    """按 story_segments.json 的段边界铺音效轨（环境床 + 关键节点 foley）"""
    segs = segments_of(a.film)
    arg = ";".join(f"{s.get('project') or s['id']}:{s['start']}:{s['end']}" for s in segs)
    return run(["scripts/sfx_build_film.py", "--film", a.film, "--segments", arg], cwd=ENGINE)


def cmd_segments(a) -> int:
    film = a.film
    ssp = build(film) / "story_segments.json"
    planp = build(film) / "segment_plan.json"
    existing = json.loads(ssp.read_text(encoding="utf-8")) if ssp.exists() else None

    if a.init:
        if not existing:
            raise SystemExit("没有 story_segments.json，无法 --init；请用 --names/--starts")
        data, sents = sentences_of(film, a.source or "voice")
        items, used = [], set()
        for s in existing["segments"]:
            best = min(range(len(sents)), key=lambda i: abs(sents[i]["start"] - float(s["start"])))
            if best in used:
                raise SystemExit(f"段 {s['id']} 反推句号重复：{best + 1}")
            used.add(best)
            items.append({"id": s["id"], "project": s.get("project") or s["id"],
                          "name": s.get("name", ""), "start_sentence": best + 1})
        plan = {"film": film,
                "source": a.source or "voice",
                "out_name": existing.get("out_name") or f"{film}.mp4",
                "note": existing.get("note") or "",
                "segments": items}
        if not a.dry_run:
            planp.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print("plan ->", planp)
    elif a.names or a.starts:
        names = [x.strip() for x in a.names.split(",") if x.strip()]
        try:
            starts = [int(x) for x in a.starts.split(",") if x.strip()]
        except ValueError:
            raise SystemExit("--starts 必须是逗号分隔的整数（1-based 句号）")
        if len(names) != len(starts) or not names:
            raise SystemExit("--names 与 --starts 数量必须一致且非空")
        plan = {"film": film,
                "source": a.source or "voice",
                "out_name": a.out_name or f"{film}.mp4",
                "note": "段起始句号（1-based）；时码由 voice_peiyin.json 计算",
                "segments": [{"id": n, "start_sentence": s} for n, s in zip(names, starts)]}
        if not a.dry_run:
            planp.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print("plan ->", planp)
    else:
        if not planp.exists():
            raise SystemExit(f"缺 segment_plan.json：{planp}（用 --init 或 --names/--starts 生成）")
        plan = json.loads(planp.read_text(encoding="utf-8"))

    if a.out_name:
        plan["out_name"] = a.out_name
    payload = write_story_segments(film, plan, out_name=a.out_name, dry_run=a.dry_run)
    print(f"{'[dry-run] ' if a.dry_run else ''}story_segments: {len(payload['segments'])} 段")
    for s in payload["segments"]:
        print(f"  {s['start']:8.3f} → {s['end']:8.3f}  {s['id']}")
    if a.dry_run:
        print("[dry-run] 未写文件")
    else:
        print("story_segments ->", ssp)
    return 0


def cmd_storyboard(a) -> int:
    project = a.project
    if a.segment:
        segs = segments_of(a.film)
        seg = next((s for s in segs if s["id"] == a.segment), None)
        if not seg:
            raise SystemExit(f"story_segments 里没有段：{a.segment}")
        t0, t1 = float(seg["start"]), float(seg["end"])
        project = project or seg.get("project") or seg["id"]
    else:
        if not project or a.t1 is None:
            raise SystemExit("storyboard 需要 --segment，或 --project 且 --to")
        t0, t1 = a.t0, a.t1
    cmd = ["scripts/shots_from_voice.py", "--film", a.film, "--project", project,
           "--from", str(t0), "--to", str(t1)]
    if (load_plan(a.film) or {}).get("source") == "segments":
        cmd += ["--timeline", "segments"]
    if a.segment_name or a.segment:
        cmd += ["--segment-name", a.segment_name or project]
    return run(cmd, cwd=ENGINE)


def cmd_cast(a) -> int:
    cmd = ["scripts/gen_cast.py", "--film", a.film, "--project", a.project, "--only", "cast",
           "--candidates", str(getattr(a, "candidates", 2))]
    if getattr(a, "ids", None):
        cmd += ["--ids", *a.ids]
    if a.force:
        cmd.append("--force")
    return run(cmd, cwd=ENGINE)


def cmd_anchors(a) -> int:
    cmd = ["scripts/gen_cast.py", "--film", a.film, "--project", a.project, "--only", "scenes",
           "--candidates", str(getattr(a, "candidates", 2))]
    if getattr(a, "ids", None):
        cmd += ["--ids", *a.ids]
    if a.force:
        cmd.append("--force")
    return run(cmd, cwd=ENGINE)


def cmd_share_refs(a) -> int:
    """把首段的 cast/scenes 复制到其余分段（关键帧阶段每段都要用）。"""
    segs = segments_of(a.film)
    if not segs:
        raise SystemExit("story_segments 为空")
    src = PROJECTS / (segs[0].get("project") or segs[0]["id"])
    if not src.exists():
        raise SystemExit(f"首段工程不存在：{src}")
    copied = 0
    for s in segs[1:]:
        dst = PROJECTS / (s.get("project") or s["id"])
        for sub in ("cast", "scenes"):
            sd = src / sub
            dd = dst / sub
            if not sd.exists():
                continue
            dd.mkdir(parents=True, exist_ok=True)
            for f in sd.glob("*.png"):
                target = dd / f.name
                if not target.exists() or target.stat().st_mtime < f.stat().st_mtime:
                    shutil.copy2(f, target)
                    copied += 1
    print(f"shared {copied} files from {src.name} -> {len(segs) - 1} segments")
    return 0


def cmd_keys(a) -> int:
    if beauty_gate(a.film) != 0:
        print("[KEYS_FAIL] 美女关键帧比例/外观规则门禁未过；先改分镜表再出关键帧")
        return 1
    cmd = ["scripts/gen_keys.py", "--film", a.film, "--project", a.project,
           "--batch", "6", "--review"]
    if a.ids:
        cmd += ["--ids", *a.ids]
    if a.force:
        cmd.append("--force")
    return run(cmd, cwd=ENGINE)


def cmd_review(a) -> int:
    return run(["scripts/review_sheet.py", "--project", a.project], cwd=ENGINE)


def cmd_beauty(a) -> int:
    cmd = ["scripts/beauty_ratio.py", "--film", a.film, "--min", str(a.min)]
    if a.warn:
        cmd.append("--warn")
    if a.json:
        cmd.append("--json")
    return run(cmd, cwd=ENGINE)


def cmd_motion(a) -> int:
    return run(["scripts/render_motion.py", "--project", a.project,
                "--concurrency", str(a.concurrency)], cwd=ENGINE)


def cmd_compose(a) -> int:
    try:
        segs = segments_of(a.film)
    except SystemExit:
        segs = []
    seg = next((s for s in segs if s["id"] == a.project or s.get("project") == a.project), None)
    proj_id = (seg.get("project") or seg["id"]) if seg else a.project
    proj = PROJECTS / proj_id
    sj = proj / "shots.json"
    if not sj.exists():
        raise SystemExit(f"缺 shots.json：{sj}")
    meta = json.loads(sj.read_text(encoding="utf-8"))["meta"]
    t0, t1 = meta["from"], meta["to"]
    if seg:
        if abs(float(meta["from"]) - float(seg["start"])) > 0.05 or abs(float(meta["to"]) - float(seg["end"])) > 0.05:
            print(f"[warn] shots.json meta 与 story_segments 不一致"
                  f"（{meta['from']}–{meta['to']} vs {seg['start']}–{seg['end']}），"
                  f"按 story_segments 合成；建议重跑 storyboard --segment")
        t0, t1 = seg["start"], seg["end"]
    if a.t0 is not None:
        t0 = a.t0
    if a.t1 is not None:
        t1 = a.t1
    return run(["scripts/compose.py", "--film", a.film, "--project", proj_id,
                "--from", f"{t0:.2f}", "--to", f"{t1:.2f}", "--grain", "24", "--crf", "25",
                "--wear-op", "0.72"], cwd=ENGINE)


def cmd_film(a) -> int:
    missing, segs = [], []
    try:
        story = segments_of(a.film)
    except SystemExit:
        story = None

    if story is not None:
        if beauty_gate(a.film) != 0:
            print("[FILM_FAIL] 美女关键帧比例/外观规则门禁未过，拒绝拼片")
            return 1
        for s in story:
            pid = s.get("project") or s["id"]
            proj = PROJECTS / pid
            if not (proj / "content.json").exists() or not (proj / "shots.json").exists():
                missing.append(f"{pid}（缺 content/shots）")
                continue
            out = find_segment_out(proj, pid)
            if not out:
                missing.append(f"{pid}（缺 *_1080p24.mp4）")
                continue
            segs.append((float(s["start"]), out, pid))
    elif a.legacy:
        print("[warn] 未找到 story_segments.json，按 --legacy 扫描 shots.json 拼片")
        for proj in sorted(PROJECTS.iterdir()):
            cj, sj = proj / "content.json", proj / "shots.json"
            if not (cj.exists() and sj.exists()):
                continue
            meta = json.loads(sj.read_text(encoding="utf-8"))["meta"]
            if meta.get("film") != a.film:
                continue
            out = find_segment_out(proj, proj.name)
            if out:
                segs.append((float(meta["from"]), out, proj.name))
    else:
        raise SystemExit(f"缺分段边界文件：{build(a.film) / 'story_segments.json'}；"
                         f"先跑 pipeline.py segments，或加 --legacy")

    if missing:
        print("[FILM_FAIL] 缺段：" + "；".join(missing))
        return 1
    if not segs:
        raise SystemExit("没有可拼的分段（先跑 compose）")
    segs.sort(key=lambda x: x[0])

    if a.dry_run:
        for t0, p, pid in segs:
            print(f"  {t0:8.3f}  {pid}  {p}")
        print(f"[dry-run] {len(segs)} 段，未拼片")
        return 0

    lst = ROOT / "out" / f"{a.film}_concat.txt"
    lst.parent.mkdir(parents=True, exist_ok=True)
    lst.write_text("\n".join(f"file '{p.as_posix()}'" for _, p, _ in segs) + "\n", encoding="utf-8")
    dst = ROOT / "out" / (a.out or f"{a.film}.mp4")
    rc = subprocess.run([ffmpeg(), "-y", "-v", "error", "-f", "concat", "-safe", "0",
                         "-i", str(lst), "-c", "copy", str(dst)]).returncode
    if rc == 0:
        print(f"成片 -> {dst}（{len(segs)} 段）")
        lst.unlink(missing_ok=True)  # concat 清单是中间物，拼完即删
        if not a.skip_qc:
            try:
                i, tp = measure_loudness(dst)
                print(f"响度   : input_i={i:.2f} LUFS  input_tp={tp:.2f} dBTP")
                if tp > TP_LIMIT:
                    print(f"[LOUDNESS_FAIL] 真峰 {tp:.2f} dBTP > {TP_LIMIT}；"
                          f"按 volume+alimiter 压后再测")
                    return 1
                print(f"[LOUDNESS_OK] 真峰 <= {TP_LIMIT} dBTP")
            except SystemExit as e:
                print(f"[LOUDNESS_FAIL] {e}")
                return 1
    return rc


def cmd_deliver(a) -> int:
    dst = ROOT / "out" / a.film
    if not dst.exists():
        if a.dry_run:
            raise SystemExit(f"[DELIVER_FAIL] 交付目录不存在：{dst}")
        dst.mkdir(parents=True, exist_ok=True)
    src = ROOT / "out" / (a.out or f"{a.film}.mp4")
    if src.exists() and src.resolve().parent != dst.resolve():
        if a.dry_run:
            print("would copy ->", dst / src.name)
            if src.resolve().parent == (ROOT / "out").resolve():
                print("would remove staging ->", src)
        else:
            copied = dst / src.name
            shutil.copy2(src, copied)
            print("copy ->", copied)
            # 2026-11-27 大宝定：交付目录只留一份成片，out 根目录的 staging 副本复制成功后删除。
            if src.resolve().parent == (ROOT / "out").resolve() and copied.exists() and copied.stat().st_size == src.stat().st_size:
                src.unlink()
                print("remove staging ->", src)

    films = [p for p in dst.glob("*.mp4") if p.is_file()]
    if not films:
        print(f"[DELIVER_FAIL] 交付目录没有成片：{dst}")
        return 1

    def kind(name: str):
        n = name.lower()
        if "4x3" in n or "4比3" in n:
            return "4:3"
        if "3x4" in n or "3比4" in n:
            return "3:4"
        return None

    covers = {}
    for p in dst.glob("*.png"):
        k = kind(p.name)
        if k and k not in covers:
            covers[k] = p
    missing = []
    if "4:3" not in covers:
        missing.append("4:3 封面")
    if "3:4" not in covers:
        missing.append("3:4 封面")
    if not (dst / "发布信息.txt").exists():
        missing.append("发布信息.txt")
    if missing:
        print(f"[DELIVER_FAIL] 缺：{', '.join(missing)}")
        return 1

    print("交付 ->", dst)
    for p in sorted(dst.iterdir()):
        if p.is_file():
            print("  ", p.name, f"{p.stat().st_size / 2**20:.1f} MB")
    return 0


def cmd_loudness(a) -> int:
    p = Path(a.file)
    if not p.exists():
        raise SystemExit(f"没有这个文件：{p}")
    i, tp = measure_loudness(p)
    print(f"file    : {p}")
    print(f"input_i : {i:.2f} LUFS")
    print(f"input_tp: {tp:.2f} dBTP")
    if tp > TP_LIMIT:
        print(f"[LOUDNESS_FAIL] 真峰 {tp:.2f} > {TP_LIMIT} dBTP")
        return 1
    print(f"[LOUDNESS_OK] 真峰 <= {TP_LIMIT} dBTP")
    return 0


def cmd_cover(a) -> int:
    outdir = ROOT / "out" / a.film
    src_dir = outdir / "源文件"
    if getattr(a, "adopt", None):
        src = Path(a.adopt)
        def find_cover(tag: str) -> Path:
            for ext in ("png", "jpg", "jpeg", "webp"):
                p = src / f"封面-{tag}.{ext}"
                if p.exists():
                    return p
            raise SystemExit(f"[COVER_FAIL] {src} 里没有 封面-{tag}.png/.jpg/.webp")
        a.resize = [str(find_cover("4比3")), str(find_cover("3比4"))]
        print(f"adopt -> {a.resize[0]} / {a.resize[1]}")
    if a.resize:
        src43, src34 = Path(a.resize[0]), Path(a.resize[1])
        for sp, name, (w, h) in ((src43, "封面-4比3.png", (2048, 1536)),
                                 (src34, "封面-3比4.png", (1536, 2048))):
            if not sp.exists():
                raise SystemExit(f"没有源图：{sp}")
            outdir.mkdir(parents=True, exist_ok=True)
            dst = outdir / name
            subprocess.run([ffmpeg(), "-y", "-v", "error", "-i", str(sp),
                            "-vf", f"scale={w}:{h}:flags=lanczos",
                            "-frames:v", "1", "-update", "1", str(dst)], check=True)
            print(f"resized -> {dst}  ({w}x{h})")

    if a.check or a.resize:
        covers = {}
        for p in outdir.glob("*.png"):
            n = p.name.lower()
            if "4比3" in n or "4x3" in n:
                covers["4:3"] = p
            elif "3比4" in n or "3x4" in n:
                covers["3:4"] = p
        missing = []
        for kind, size in (("4:3", (2048, 1536)), ("3:4", (1536, 2048))):
            p = covers.get(kind)
            if not p:
                missing.append(f"{kind} 封面")
                continue
            wh = image_size(p)
            ok = wh == size
            print(f"{kind}: {p.name} {wh[0]}x{wh[1]} {'OK' if ok else 'FAIL'}")
            if not ok:
                missing.append(f"{kind} 尺寸 {wh[0]}x{wh[1]} != {size[0]}x{size[1]}")
        if missing:
            print("[COVER_FAIL] " + "；".join(missing))
            return 1
        print("[COVER_OK] 两张封面尺寸正确")
        return 0

    title = a.title.strip() or (a.film.split("-", 1)[1] if "-" in a.film else a.film)
    scene = a.scene.strip() or (
        "一位二十岁上下的年轻女人穿贴身银色亮片一字领长裙站在窗前，身体侧转四十五度，"
        "栗色长发垂在一侧肩后，胸型饱满、腰细胯圆，领口高而严实绝不露乳沟，眼神看向画外")
    background = a.background.strip() or (
        "1980年代夜车包厢，暗红丝绒座椅与窗外风雪，暖钨丝灯，烟雾与胶片颗粒")
    tpl43 = (
        f"1980年代铅黄（giallo）恐怖电影海报，横版4:3构图：{scene}；"
        f"背景是{background}，胶片颗粒、烟雾、边缘稍暗；"
        f"画面顶部横贯一行鲜红色毛笔书法大字“{title}”，笔锋飞白、边缘有墨点飞溅，"
        f"字宽约占版面九成，居中对齐；除这行字外画面里没有任何其他文字、英文、logo、水印，无黑边、无副标题")
    tpl34 = (
        f"1980年代铅黄（giallo）恐怖电影海报，竖版3:4构图：{scene}；"
        f"背景是{background}，烟雾与胶片颗粒；"
        f"画面顶部横贯一行鲜红色毛笔书法大字“{title}”，笔锋飞白、边缘有墨点飞溅，"
        f"字宽约占版面九成，居中对齐；除这行字外画面里没有任何其他文字、英文、logo、水印，无黑边、无副标题")
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "封面提示词-4比3.txt").write_text(tpl43 + "\n", encoding="utf-8")
    (src_dir / "封面提示词-3比4.txt").write_text(tpl34 + "\n", encoding="utf-8")
    meta = {"cover_text": title,
            "cover_method": "image_gen (Codex 公司1 自带生图, no Ark) text-to-image",
            "cover_style_ref": "docs/封面规范-2026-11-25.md"}
    (src_dir / "封面元信息.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("提示词 ->", src_dir / "封面提示词-4比3.txt")
    print("提示词 ->", src_dir / "封面提示词-3比4.txt")
    print("下一步：交 Codex 公司1 用自带生图出图（禁火山/ARK），存到源文件，再跑：")
    print(f"  python pipeline.py cover --film \"{a.film}\" --resize <4x3源图> <3x4源图>")
    return 0


def cmd_publish(a) -> int:
    outdir = ROOT / "out" / a.film
    p = outdir / "发布信息.txt"

    def tags_of(s: str) -> list:
        raw = [x for x in re.split(r"[\s,，]+", s) if x]
        return ["#" + x.lstrip("#") for x in raw]

    def check(title: str, tags: list) -> list:
        errs = []
        if not re.search(r"\d|[一二三四五六七八九十百千万亿两]", title):
            print("[warn] 标题没有量级数字（阿拉伯或中文数字）")
        if len(tags) > 4:
            errs.append(f"话题 {len(tags)} 个 > 4")
        if len(set(tags)) != len(tags):
            errs.append("话题重复")
        if not all(t.startswith("#") for t in tags):
            errs.append("话题必须以 # 开头")
        return errs

    if a.check:
        if not p.exists():
            print(f"[PUBLISH_FAIL] 缺发布信息：{p}")
            return 1
        lines = [x.strip() for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        if len(lines) < 2:
            print("[PUBLISH_FAIL] 发布信息至少要有标题行 + 话题行")
            return 1
        title = lines[0]
        tags = tags_of(lines[1])
        errs = check(title, tags)
        print(f"标题: {title}")
        print(f"话题: {' '.join(tags)}（{len(tags)} 个）")
        if errs:
            print("[PUBLISH_FAIL] " + "；".join(errs))
            return 1
        print("[PUBLISH_OK]")
        return 0

    if not a.title or not a.tags:
        raise SystemExit("publish 需要 --title 和 --tags，或用 --check 校验现有文件")
    tags = tags_of(a.tags)
    errs = check(a.title, tags)
    if errs:
        raise SystemExit("[PUBLISH_FAIL] " + "；".join(errs))
    outdir.mkdir(parents=True, exist_ok=True)
    p.write_text(a.title.strip() + "\n" + " ".join(tags) + "\n", encoding="utf-8")
    print("publish ->", p)
    print(a.title.strip())
    print(" ".join(tags))
    return 0


def cmd_cloud(a) -> int:
    sched = ROOT / "scripts" / "cloud" / "sched.py"
    if not sched.exists():
        raise SystemExit(f"缺云调度器：{sched}")
    if a.list:
        return run(["scripts/cloud/sched.py", "job", "list"], cwd=ROOT)
    if not a.film:
        raise SystemExit("cloud 需要 --film <片名>，或 --list 查看队列")
    cmd = ["scripts/cloud/sched.py", "job", "add", "--film", a.film,
           "--stages", a.stages or "motion"]
    if a.note:
        cmd += ["--note", a.note]
    return run(cmd, cwd=ROOT)


def cmd_clean(a) -> int:
    if a.film and a.all:
        raise SystemExit("--film 与 --all 只能选一个")
    if not a.film and not a.all:
        raise SystemExit("clean 需要 --film <片名> 或 --all")
    if render_running() and not a.force:
        print("[warn] 检测到 Remotion 渲染在跑，clean 退出；确认没在渲染可加 --force")
        return 2

    if a.film:
        ids = projects_of(a.film)
    else:
        ids = sorted([p.name for p in PROJECTS.iterdir() if p.is_dir()])

    targets = []
    if a.projects:
        targets = [PROJECTS / i for i in ids]
    else:
        for pid in ids:
            proj = PROJECTS / pid
            if not proj.exists():
                continue
            for sub in ("review", "qa", "qa_censor"):
                targets.append(proj / sub)
            out = proj / "out"
            if out.exists():
                targets += list(out.glob("*_silent*.mp4"))
                targets += list(out.glob("*_douyin*.mp4"))
        targets.append(ENGINE / "remotion" / "public" / "keys")
        targets += list((ROOT / "out").glob("*_concat.txt"))
        if a.film:
            for sub in ("tts_fix", "tts_test"):
                targets.append(build(a.film) / sub)

    seen, uniq = set(), []
    for p in targets:
        rp = p.resolve()
        if rp in seen:
            continue
        seen.add(rp)
        uniq.append(p)

    # 2026-11-27 大宝定：out\<片名>\ 成片交付目录永久保留，任何 clean 都不得删除。
    out_root = (ROOT / "out").resolve()
    safe = []
    for p in uniq:
        rp = p.resolve()
        if out_root in rp.parents:
            if rp.parent == out_root and rp.name.endswith("_concat.txt"):
                safe.append(p)
            else:
                print(f"[KEEP] 交付目录受保护，跳过：{p}")
            continue
        safe.append(p)
    uniq = safe

    total, errors = 0, []
    for p in uniq:
        s, e = _remove(p, a.dry_run)
        total += s
        errors += e
    print(f"{'[dry-run] 可清' if a.dry_run else '共清'} {total / 2**20:.1f} MB")
    if errors:
        print("[locked] " + ", ".join(errors))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Alan 出片管线")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("doctor"); p.set_defaults(fn=cmd_doctor)
    p.add_argument("--film", default="")
    p.add_argument("--disk", action="store_true", help="列出大目录与孤儿 projects")

    p = sub.add_parser("script"); p.set_defaults(fn=cmd_script); p.add_argument("--film", required=True)

    p = sub.add_parser("voice"); p.set_defaults(fn=cmd_voice)
    p.add_argument("--film", required=True)
    p.add_argument("--rounds", type=int, default=10, help="最多续跑几轮，每轮 300s")
    p.add_argument("--rebuild", action="store_true", help="按原句全量重合成并逐组两字级验收（修组尾被截）")

    p = sub.add_parser("sfx"); p.set_defaults(fn=cmd_sfx)
    p.add_argument("--film", required=True)

    p = sub.add_parser("segments"); p.set_defaults(fn=cmd_segments)
    p.add_argument("--film", required=True)
    p.add_argument("--init", action="store_true", help="从现有 story_segments.json 反推 segment_plan.json")
    p.add_argument("--names", default="", help="逗号分隔的段 id，如 18_片头第一大段,18_第二段_...")
    p.add_argument("--starts", default="", help="逗号分隔的起始句号（1-based），与 --names 一一对应")
    p.add_argument("--source", choices=["voice", "segments"], default="",
                   help="句号来源：voice=voice_peiyin 切句；segments=build/segments.json 切句")
    p.add_argument("--out-name", default="")
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("storyboard"); p.set_defaults(fn=cmd_storyboard)
    p.add_argument("--film", required=True)
    p.add_argument("--project", default="")
    p.add_argument("--segment", default="", help="段 id；从 story_segments.json 取 from/to")
    p.add_argument("--from", dest="t0", type=float, default=0.0)
    p.add_argument("--to", dest="t1", type=float, default=None)
    p.add_argument("--segment-name", default="")

    for name, fn in (("cast", cmd_cast), ("anchors", cmd_anchors), ("keys", cmd_keys)):
        p = sub.add_parser(name); p.set_defaults(fn=fn)
        p.add_argument("--film", required=True)
        p.add_argument("--project", required=True)
        p.add_argument("--force", action="store_true")
        if name in ("cast", "anchors"):
            p.add_argument("--candidates", type=int, default=2)
        if name in ("cast", "anchors", "keys"):
            p.add_argument("--ids", nargs="*")

    p = sub.add_parser("review"); p.set_defaults(fn=cmd_review); p.add_argument("--project", required=True)

    p = sub.add_parser("beauty"); p.set_defaults(fn=cmd_beauty)
    p.add_argument("--film", required=True)
    p.add_argument("--min", type=float, default=0.60, help="美女关键帧占比下限（默认 60%%）")
    p.add_argument("--warn", action="store_true", help="只报告，不拦截")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("share-refs"); p.set_defaults(fn=cmd_share_refs); p.add_argument("--film", required=True)

    p = sub.add_parser("motion"); p.set_defaults(fn=cmd_motion)
    p.add_argument("--project", required=True)
    p.add_argument("--concurrency", type=int, default=2)

    p = sub.add_parser("compose"); p.set_defaults(fn=cmd_compose)
    p.add_argument("--film", required=True)
    p.add_argument("--project", required=True)
    p.add_argument("--from", dest="t0", type=float, default=None)
    p.add_argument("--to", dest="t1", type=float, default=None)

    p = sub.add_parser("film"); p.set_defaults(fn=cmd_film)
    p.add_argument("--film", required=True)
    p.add_argument("--out", default="")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--legacy", action="store_true", help="没有 story_segments.json 时按 shots.json 扫描")
    p.add_argument("--skip-qc", action="store_true", help="跳过拼片后的响度验收")

    p = sub.add_parser("deliver"); p.set_defaults(fn=cmd_deliver)
    p.add_argument("--film", required=True)
    p.add_argument("--out", default="")
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("loudness"); p.set_defaults(fn=cmd_loudness)
    p.add_argument("--file", required=True)

    p = sub.add_parser("cover"); p.set_defaults(fn=cmd_cover)
    p.add_argument("--film", required=True)
    p.add_argument("--title", default="")
    p.add_argument("--scene", default="")
    p.add_argument("--background", default="")
    p.add_argument("--check", action="store_true")
    p.add_argument("--resize", nargs=2, metavar=("4x3源图", "3x4源图"))
    p.add_argument("--adopt", metavar="DIR",
                   help="从 Codex 出图目录接管 封面-4比3.* / 封面-3比4.*，落尺寸到交付目录并校验")

    p = sub.add_parser("publish"); p.set_defaults(fn=cmd_publish)
    p.add_argument("--film", required=True)
    p.add_argument("--title", default="")
    p.add_argument("--tags", default="")
    p.add_argument("--check", action="store_true")

    p = sub.add_parser("cloud"); p.set_defaults(fn=cmd_cloud)
    p.add_argument("--film", default="")
    p.add_argument("--stages", default="motion")
    p.add_argument("--note", default="")
    p.add_argument("--list", action="store_true")

    p = sub.add_parser("clean"); p.set_defaults(fn=cmd_clean)
    p.add_argument("--film", default="")
    p.add_argument("--all", action="store_true")
    p.add_argument("--projects", action="store_true", help="删除该片全部段工程（cast/scenes/keys/out）")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true", help="渲染在跑也强删 public/keys")

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
