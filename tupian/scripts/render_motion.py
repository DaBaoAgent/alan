# -*- coding: utf-8 -*-
"""把关键帧按 shots.json 的时码与运镜，用 Remotion 渲成无声片段。

用法：
  python scripts/render_motion.py --project 09_片头第一大段
  python scripts/render_motion.py --project 09_片头第一大段 --placeholder   # 用 cast 图冒烟测试
"""
import argparse, json, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REM = ROOT / "remotion"
PUB = REM / "public"
KEYS_BASE = PUB / "keys"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="09_片头第一大段")
    ap.add_argument("--placeholder", action="store_true")
    ap.add_argument("--concurrency", type=int, default=2)
    ap.add_argument("--keys-dir", default=None,
                    help="关键帧目录（相对项目目录，默认 keys；抖音安全版用 keys_safe）")
    ap.add_argument("--out-suffix", default="", help="输出文件名后缀，如 _douyin")
    ap.add_argument("--dry-run", action="store_true", help="只生成 segment.json 并打印，不渲染")
    a = ap.parse_args()

    proj = ROOT / "projects" / a.project
    data = json.loads((proj / "shots.json").read_text(encoding="utf-8"))
    keys_dir = KEYS_BASE / a.project
    keys_dir.mkdir(parents=True, exist_ok=True)

    src_dir = Path(a.keys_dir) if a.keys_dir else (proj / "keys")
    if not src_dir.is_absolute():
        src_dir = proj / src_dir
    fallback = sorted((proj / "cast").glob("*.png"))
    specs, missing = [], []
    for i, s in enumerate(data["shots"]):
        src = src_dir / f"{s['id']}.png"
        if not src.exists():
            missing.append(s["id"])
            if a.placeholder and fallback:
                src = fallback[i % len(fallback)]
            else:
                continue
        dst = keys_dir / f"{s['id']}.png"
        if src.resolve() != dst.resolve():
            shutil.copyfile(src, dst)
        specs.append({"id": s["id"], "src": f"keys/{a.project}/{s['id']}.png",
                      "frames": 0,
                      "move": s["move"], "seed": i * 37 + 11})

    # 按绝对时码分配帧：每镜一直占到下一镜开始（把句间 0.1s 空隙并进前镜），
    # 否则逐镜 round(dur*24) 会一路丢帧，成片尾部多出 1 秒多的冻结帧。
    keep = [x for x in data["shots"] if any(y["id"] == x["id"] for y in specs)]
    base = float(keep[0]["start"]) if keep else 0.0
    for idx, (s, sp) in enumerate(zip(keep, specs)):
        nxt = float(keep[idx + 1]["start"]) if idx + 1 < len(keep) else float(s["end"])
        f0 = round((float(s["start"]) - base) * 24)
        f1 = round((nxt - base) * 24)
        sp["frames"] = max(1, f1 - f0)

    if missing and not a.placeholder:
        print(f"[warn] 缺 {len(missing)} 张关键帧: {missing[:6]}...", file=sys.stderr)
    if not specs:
        sys.exit("没有可渲染的镜头")

    (PUB / "segment.json").write_text(json.dumps({"shots": specs}, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    out = proj / "out"
    out.mkdir(parents=True, exist_ok=True)
    target = out / (f"{a.project}_silent{a.out_suffix}.mp4")
    if a.dry_run:
        print(f"[dry-run] {len(specs)} 镜 / {sum(s['frames'] for s in specs)/24:.2f}s -> {target}")
        print("segment.json ->", PUB / "segment.json")
        shutil.rmtree(keys_dir, ignore_errors=True)
        return
    cmd = [str(REM / "node_modules" / ".bin" / "remotion.cmd"), "render",
           "src/index.ts", "Segment", str(target),
           f"--concurrency={a.concurrency}", "--log=verbose"]
    print(" ".join(cmd), flush=True)
    rc = subprocess.call(cmd, cwd=str(REM), shell=True,
                         stdout=subprocess.STDOUT if False else None)
    if rc != 0:
        sys.exit(f"Remotion 渲染失败 rc={rc}")
    print(f"OK -> {target}  ({len(specs)} 镜 / {sum(s['frames'] for s in specs)/24:.2f}s)")
    shutil.rmtree(keys_dir, ignore_errors=True)  # 本段渲染完即删本段 keys，避免 public\keys 累积


if __name__ == "__main__":
    main()
