# -*- coding: utf-8 -*-
"""给某个帧目录拼联系表，标签带序号+推算时间码。"""
import subprocess, sys
from pathlib import Path

FONT = "C\\:/Windows/Fonts/arial.ttf"


def sheet(images, cols, out: Path, start: float, step: float, cell=(400, 225)):
    w, h = cell
    inputs = []
    for p in images:
        inputs += ["-i", str(p)]
    parts, n = [], len(images)
    for i in range(n):
        t = start + i * step
        label = f"{i+1} {int(t//60)}m{t%60:04.1f}s"
        parts.append(
            f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"drawtext=fontfile='{FONT}':text='{i+1} {label}':x=6:y=6:fontsize=20:"
            f"fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=5[v{i}]"
        )
    layout = "|".join(f"{(i % cols) * w}_{(i // cols) * h}" for i in range(n))
    filt = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(n)) + \
           f"xstack=inputs={n}:layout={layout}:fill=black[out]"
    cmd = ["ffmpeg", "-y"] + inputs + ["-filter_complex", filt, "-map", "[out]",
           "-frames:v", "1", "-update", "1", str(out)]
    ok = subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
    print(("OK " if ok else "FAIL ") + str(out))
    return ok


if __name__ == "__main__":
    folder = Path(sys.argv[1]); start = float(sys.argv[2]); step = float(sys.argv[3])
    out = Path(sys.argv[4]); cols = int(sys.argv[5]) if len(sys.argv) > 5 else 5
    imgs = sorted(folder.glob("*.png"))
    sheet(imgs, cols, out, start, step)
