# -*- coding: utf-8 -*-
"""tupian 管线统一入口（艾伦·静帧电影化）。

用法（在 D:\\@kaifa\\Alan\\tupian 下）：
  python pipeline.py doctor                    # 环境自检：ffmpeg / ComfyUI / 资产 / 关键帧齐全度
  python pipeline.py keys    --seg 10_第二大段 [--ids S04 S05] [--force]
  python pipeline.py render  --seg 10_第二大段 [--concurrency 2]
  python pipeline.py compose --seg 10_第二大段
  python pipeline.py sfx                       # 按 shots.json 的 sfx 提示铺音效 stem
  python pipeline.py remux                     # 把 stem 混进七段
  python pipeline.py film                      # 七段拼接成全片
  python pipeline.py censor                    # 定稿后另出抖音打码版（只重渲命中段）
  python pipeline.py all                       # 关键帧→渲染→合成→音效→混流→全片→打码版
  python pipeline.py deliver --dir 01_保龄球馆尖叫女郎 --covers a.png b.png --info 发布信息.txt

约定：除配音走外部 GPT-SoVITS，其余（出图服务、渲染、合成、音效、拼接、交付）都在本管线内。
分段边界与片名写在 segments.json，改片子只动那一个文件。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
PROJECTS = ROOT / "projects"
FULL = PROJECTS / "_全片"
SPEC = json.loads((ROOT / "segments.json").read_text(encoding="utf-8"))
FILM = SPEC["film"]
OUT_NAME = SPEC["out_name"]
DOUYIN_NAME = OUT_NAME.replace(".mp4", "_抖音安全版.mp4")
CENSOR_CFG = ROOT / "build" / "censor_rects.json"


def ffmpeg() -> str:
    cand = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if cand:
        return cand
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    for p in base.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
        return str(p)
    raise SystemExit("找不到 ffmpeg，请设置 FFMPEG")


def ffprobe() -> str:
    ff = ffmpeg()
    ext = ".exe" if ff.lower().endswith(".exe") else ""
    cand = Path(ff).with_name("ffprobe" + ext)
    return str(cand) if cand.exists() else "ffprobe"


def run(cmd: list) -> int:
    print("→", " ".join(str(c) for c in cmd))
    return subprocess.run(cmd, cwd=ROOT).returncode


def segs(only: str | None) -> list:
    items = SPEC["segments"]
    return [s for s in items if only in (None, "all", s["id"])]


def py(script: str) -> list:
    return [sys.executable, str(SCRIPTS / script)]


def cmd_doctor(_a) -> int:
    print("ffmpeg :", ffmpeg())
    print("python :", sys.executable)
    try:
        import urllib.request
        url = os.environ.get("COMFY_URL", "http://127.0.0.1:8288")
        with urllib.request.urlopen(url + "/system_stats", timeout=5) as r:
            print("comfy  :", url, "ok", r.status)
    except Exception as e:
        print("comfy  :", url, "不可用 ->", e)
    for p in ("assets/bgm/铅黄 悲伤 Spirit_of_the_Dead.mp3", "assets/film_wear.png", "assets/sfx/尖叫.mp3"):
        print(("ok   " if (ROOT / p).exists() else "缺失 "), p)
    for s in SPEC["segments"]:
        proj = PROJECTS / s["id"]
        shots = json.loads((proj / "shots.json").read_text(encoding="utf-8"))["shots"]
        keys = list((proj / "keys").glob("*.png"))
        miss = [x["id"] for x in shots if not (proj / "keys" / (x["id"] + ".png")).exists()]
        print(f"{s['id']}: {len(shots)} 镜 / keys {len(keys)}" + (f" / 缺 {miss}" if miss else ""))
    return 0


def cmd_keys(a) -> int:
    rc = 0
    for s in segs(a.seg):
        cmd = py("gen_keys.py") + ["--project", s["id"]]
        if a.ids:
            cmd += ["--ids", *a.ids]
        if a.force:
            cmd.append("--force")
        rc |= run(cmd)
    return rc


def cmd_render(a) -> int:
    rc = 0
    for s in segs(a.seg):
        rc |= run(py("render_motion.py") + ["--project", s["id"], "--concurrency", str(a.concurrency)])
    return rc


def cmd_compose(a) -> int:
    rc = 0
    for s in segs(a.seg):
        rc |= run(py("compose.py") + ["--film", FILM, "--project", s["id"],
                                      "--from", f"{s['start']:.2f}", "--to", f"{s['end']:.2f}",
                                      "--grain", "24", "--crf", "25"])
    return rc


def cmd_sfx(_a) -> int:
    return run(py("sfx_build.py"))


def cmd_remux(_a) -> int:
    return run(py("sfx_remux.py"))


def write_concat() -> Path:
    lines = []
    for s in SPEC["segments"]:
        p = PROJECTS / s["id"] / "out" / f"{s['id']}_1080p24_sfx.mp4"
        if not p.exists():
            raise SystemExit(f"缺分段混流文件：{p}")
        lines.append("file '" + p.as_posix() + "'")
    lst = FULL / "concat_sfx.txt"
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lst


def cmd_film(_a) -> int:
    lst = write_concat()
    out = FULL / "out" / OUT_NAME
    out.parent.mkdir(parents=True, exist_ok=True)
    rc = run([ffmpeg(), "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    if rc == 0:
        d = subprocess.run([ffprobe(), "-v", "error", "-show_entries", "format=duration,size",
                            "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip()
        print("全片 ->", out, d)
    return rc


def censored_segments() -> list:
    """按 build/censor_rects.json 判定哪几段需要重出打码版。"""
    if not CENSOR_CFG.exists():
        return []
    cfg = json.loads(CENSOR_CFG.read_text(encoding="utf-8"))
    sel = {k.split("/")[0] for k, v in cfg.items() if v}
    return [s for s in SPEC["segments"] if s["id"] in sel]


def cmd_censor(a) -> int:
    """定稿后另出一版抖音打码版：只重渲命中段，其余段沿用原成片。"""
    segs_hit = censored_segments()
    if not segs_hit:
        print(f"没有打码框位（{CENSOR_CFG}），跳过打码版")
        return 0
    if getattr(a, "dry_run", False):
        print("将重出打码段：", [s["id"] for s in segs_hit])
        print("其余段沿用：", [s["id"] for s in SPEC["segments"] if s not in segs_hit])
        print("输出：", FULL / "out" / DOUYIN_NAME)
        return 0
    rc = run(py("censor_cleavage.py") + ["--rects", str(CENSOR_CFG.relative_to(ROOT)),
                                        "--mode", getattr(a, "mode", "mosaic"),
                                        "--block", str(getattr(a, "block", 18) or 18)])
    if rc:
        return rc
    conc = str(getattr(a, "concurrency", 2))
    for s in segs_hit:
        rc |= run(py("render_motion.py") + ["--project", s["id"], "--keys-dir", "keys_safe",
                                           "--out-suffix", "_douyin",
                                           "--concurrency", conc])
        rc |= run(py("compose.py") + ["--film", FILM, "--project", s["id"],
                                     "--from", f"{s['start']:.2f}", "--to", f"{s['end']:.2f}",
                                     "--grain", "24", "--crf", "25", "--suffix", "_douyin"])
        if rc:
            print(f"打码段失败：{s['id']} rc={rc}")
            return rc
    rc |= run(py("sfx_remux.py") + ["--suffix", "_douyin"])

    lines = []
    for s in SPEC["segments"]:
        tag = "_douyin_sfx" if s in segs_hit else "_sfx"
        p = PROJECTS / s["id"] / "out" / f"{s['id']}_1080p24{tag}.mp4"
        if not p.exists():
            raise SystemExit(f"缺分段：{p}")
        lines.append("file '" + p.as_posix() + "'")
    lst = FULL / "concat_douyin.txt"
    lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = FULL / "out" / DOUYIN_NAME
    out.parent.mkdir(parents=True, exist_ok=True)
    rc |= run([ffmpeg(), "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    if rc == 0:
        print("抖音打码版 ->", out, f"（重出 {len(segs_hit)} 段：{[s['id'] for s in segs_hit]}）")
    return rc


def cmd_all(a) -> int:
    for step in (cmd_keys, cmd_render, cmd_compose, cmd_sfx, cmd_remux, cmd_film, cmd_censor):
        rc = step(a)
        if rc:
            print(f"阶段失败：{step.__name__} rc={rc}")
            return rc
    return 0


def cmd_deliver(a) -> int:
    dst = ROOT.parent / "out" / a.dir
    dst.mkdir(parents=True, exist_ok=True)
    film = FULL / "out" / OUT_NAME
    if not film.exists():
        raise SystemExit(f"缺全片：{film}（先跑 film）")
    shutil.copy2(film, dst / OUT_NAME)
    douyin = FULL / "out" / DOUYIN_NAME
    if douyin.exists():
        shutil.copy2(douyin, dst / DOUYIN_NAME)
    else:
        print(f"提示：没有打码版 {DOUYIN_NAME}（先跑 censor）")
    for c in a.covers:
        shutil.copy2(c, dst / Path(c).name)
    if a.info:
        shutil.copy2(a.info, dst / "发布信息.txt")
        rc = run([sys.executable, str(SCRIPTS / "validate_publication.py"), str(dst), "--max-title", "25"])
        if rc:
            print("发布信息校验未通过，先改再发。")
            return rc
    print("交付 ->", dst)
    for p in sorted(dst.iterdir()):
        print("  ", p.name, p.stat().st_size)
    return 0


def sevenzip() -> str:
    """7-Zip 位置兜底：环境变量 SEVENZIP → PATH → Program Files。"""
    env = os.environ.get("SEVENZIP")
    if env and Path(env).exists():
        return env
    for p in ("C:/Program Files/7-Zip/7z.exe", "C:/Program Files (x86)/7-Zip/7z.exe"):
        if Path(p).exists():
            return p
    raise SystemExit("找不到 7z.exe（装 7-Zip 或设环境变量 SEVENZIP）")


def cmd_pack(a) -> int:
    """把交付子目录打成定长分卷包（默认 300MB）：云盘单次上传的上限就在这附近。"""
    src = ROOT.parent / "out" / a.dir
    if not src.exists():
        raise SystemExit(f"缺交付目录：{src}（先跑 deliver）")
    files = sorted(p for p in src.iterdir() if p.is_file())
    total = sum(p.stat().st_size for p in files)
    outdir = ROOT.parent / "out" / "_分卷"
    stem = outdir / f"{a.dir}.zip"
    vol = int(a.vol)
    print(f"打包 {src.name}：{len(files)} 个文件 / {total / 2**30:.2f} GB -> {stem}（每卷 {vol} MB）")
    if a.dry_run:
        print("dry-run：不实际打包")
        return 0
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob(f"{a.dir}.zip*"):
        old.unlink()
    rc = subprocess.call([sevenzip(), "a", "-tzip", "-mx0", f"-v{vol}m", "-mmt=on",
                          str(stem), str(src)])
    if rc:
        return rc
    parts = sorted(outdir.glob(f"{a.dir}.zip*"))
    for p in parts:
        print(f"   {p.name}  {p.stat().st_size / 2**20:.1f} MB")
    print(f"共 {len(parts)} 卷；逐卷上传（单卷约 300MB 是云盘通道的实际上限，再大就超时）")
    print("重组：7z x", parts[0].name, "或把分卷按字节顺序拼接后解压")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="tupian 管线")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("doctor"); p.set_defaults(fn=cmd_doctor)
    for name, fn in (("keys", cmd_keys), ("render", cmd_render), ("compose", cmd_compose)):
        p = sub.add_parser(name); p.set_defaults(fn=fn)
        p.add_argument("--seg", default="all", help="分段 id，默认 all")
        if name == "keys":
            p.add_argument("--ids", nargs="*")
            p.add_argument("--force", action="store_true")
        if name == "render":
            p.add_argument("--concurrency", type=int, default=2)
    for name, fn in (("sfx", cmd_sfx), ("remux", cmd_remux), ("film", cmd_film), ("all", cmd_all)):
        p = sub.add_parser(name); p.set_defaults(fn=fn)
        if name == "all":
            p.add_argument("--seg", default="all")
            p.add_argument("--concurrency", type=int, default=2)
            p.add_argument("--ids", nargs="*")
            p.add_argument("--force", action="store_true")
            p.add_argument("--mode", default="mosaic")
            p.add_argument("--block", type=int, default=18)
    p = sub.add_parser("censor"); p.set_defaults(fn=cmd_censor)
    p.add_argument("--mode", choices=["mosaic", "gauss"], default="mosaic")
    p.add_argument("--block", type=int, default=18, help="马赛克块边长（1536 宽下 18px）")
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--dry-run", action="store_true", help="只打印要重出哪几段")
    p = sub.add_parser("deliver"); p.set_defaults(fn=cmd_deliver)
    p.add_argument("--dir", required=True, help="交付子目录名，如 01_保龄球馆尖叫女郎")
    p.add_argument("--covers", nargs="*", default=[])
    p.add_argument("--info", default=None)
    p = sub.add_parser("pack"); p.set_defaults(fn=cmd_pack)
    p.add_argument("--dir", required=True, help="交付子目录名，如 01_保龄球馆尖叫女郎")
    p.add_argument("--vol", type=int, default=300, help="分卷大小 MB，默认 300")
    p.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
