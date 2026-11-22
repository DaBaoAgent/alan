# -*- coding: utf-8 -*-
"""用 ffmpeg xstack 拼联系表（contact sheet），供审核。"""
import argparse, subprocess
from pathlib import Path

FONT = "C\\:/Windows/Fonts/arial.ttf"   # ffmpeg 滤镜里 Windows 盘符冒号需转义


def sheet(images, cols, out: Path, cell=(480, 270)):
    w, h = cell
    n = len(images)
    rows = (n + cols - 1) // cols
    inputs = []
    for p in images:
        inputs += ["-i", str(p)]
    parts = []
    for i in range(n):
        parts.append(
            f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"drawtext=fontfile='{FONT}':text='{Path(images[i]).stem}':x=8:y=8:fontsize=22:"
            f"fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=6[v{i}]"
        )
    layout = "|".join(
        f"{(i % cols) * w}_{(i // cols) * h}" for i in range(n)
    )
    filt = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(n)) + \
           f"xstack=inputs={n}:layout={layout}:fill=black[out]"
    cmd = ["ffmpeg", "-y"] + inputs + ["-filter_complex", filt, "-map", "[out]",
           "-frames:v", "1", "-update", "1", str(out)]
    rc = subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if rc != 0:
        print(f"[FAIL] {out}")
        return False
    print(f"OK {out} ({n} imgs, {rows} rows)")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=r"D:\@kaifa\Alan\tupian\projects\09_片头第一大段")
    a = ap.parse_args()
    proj = Path(a.project)
    out = proj / "review"
    out.mkdir(exist_ok=True)

    cast = sorted((proj / "cast").glob("*_a.png")) + sorted((proj / "cast").glob("*_b.png"))
    cast_a = sorted((proj / "cast").glob("*_a.png"))
    cast_b = sorted((proj / "cast").glob("*_b.png"))
    scenes = sorted((proj / "scenes").glob("*.png"))

    if cast_a:
        sheet(cast_a, 4, out / "联系表_定妆A.png")
    if cast_b:
        sheet(cast_b, 4, out / "联系表_定妆B.png")
    if scenes:
        sheet(scenes, 4, out / "联系表_场景锚点.png")


if __name__ == "__main__":
    main()
