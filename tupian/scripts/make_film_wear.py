# -*- coding: utf-8 -*-
"""生成老电影「边缘磨损」纹理：1920×1080 RGBA，中间全透明，只在四边一圈
随机长出手指量的白口子、细划口、暗色缺口，模拟胶片被放映机压片板磨过。

用法：python scripts/make_film_wear.py --out assets\film_wear.png
"""
import argparse, random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]


def build(w=1920, h=1080, band=110, seed=80808):
    rnd = random.Random(seed)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    warm = (252, 244, 226)
    gray = (200, 196, 190)
    dark = (18, 13, 10)

    # 1) 沿四条边生长的细口子：贴边、短、粗细不一
    for _ in range(820):
        side = rnd.choice(["l", "r", "t", "b"])
        depth = rnd.uniform(0, band) * rnd.random() ** 2.2      # 越靠外越密
        ln = 4 + 56 * rnd.random() ** 2.2                        # 最长约 60px，不出边带
        th = rnd.choice([1, 1, 1, 1, 2])
        color = rnd.choices([warm, gray, dark], [0.60, 0.24, 0.16])[0]
        a = int(255 * rnd.uniform(0.08, 0.34) * (1.0 - depth / band * 0.6))
        col = color + (a,)
        if side in "lr":
            x = depth if side == "l" else w - 1 - depth
            y0 = rnd.uniform(0, h - ln)
            d.line([(x, y0), (x, y0 + ln)], fill=col, width=th)
        else:
            y = depth if side == "t" else h - 1 - depth
            x0 = rnd.uniform(0, w - ln)
            d.line([(x0, y), (x0 + ln, y)], fill=col, width=th)

    # 1b) 碎屑颗粒：贴边散布的小点，制造「磨出毛边」的口子
    for _ in range(900):
        side = rnd.choice(["l", "r", "t", "b"])
        depth = rnd.uniform(0, band * 0.75) * rnd.random() ** 2.0
        s = rnd.uniform(0.5, 2.0)
        x = depth if side == "l" else (w - 1 - depth if side == "r" else rnd.uniform(0, w))
        y = depth if side == "t" else (h - 1 - depth if side == "b" else rnd.uniform(0, h))
        a = int(255 * rnd.uniform(0.05, 0.24))
        d.ellipse([x - s, y - s, x + s, y + s], fill=warm + (a,))

    # 2) 边角磨白：几个软斑，集中在四角
    blob = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(blob)
    for cx, cy in [(0, 0), (w, 0), (0, h), (w, h)]:
        for _ in range(9):
            r = rnd.uniform(40, 190)
            ox = cx + rnd.uniform(-0.4, 0.4) * r * (1 if cx in (0, w) else 1)
            oy = cy + rnd.uniform(-0.4, 0.4) * r
            a = int(255 * rnd.uniform(0.04, 0.13))
            bd.ellipse([ox - r, oy - r, ox + r, oy + r], fill=warm + (a,))
    blob = blob.filter(ImageFilter.GaussianBlur(26))
    img = Image.alpha_composite(img, blob)
    d = ImageDraw.Draw(img)

    # 3) 压片板蹭出来的短白点（只贴最外 22px）
    for _ in range(260):
        side = rnd.choice(["l", "r", "t", "b"])
        depth = rnd.uniform(0, 22)
        s = rnd.uniform(1.0, 3.2)
        x = depth if side == "l" else (w - 1 - depth if side == "r" else rnd.uniform(0, w))
        y = depth if side == "t" else (h - 1 - depth if side == "b" else rnd.uniform(0, h))
        a = int(255 * rnd.uniform(0.18, 0.55))
        d.ellipse([x - s, y - s, x + s, y + s], fill=warm + (a,))

    out = img.filter(ImageFilter.GaussianBlur(0.7))
    arr = np.array(out).astype(np.float32)
    arr[..., 3] *= 0.9
    return Image.fromarray(arr.clip(0, 255).astype(np.uint8), "RGBA")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "assets" / "film_wear.png"))
    ap.add_argument("--seed", type=int, default=80808)
    ap.add_argument("--band", type=int, default=110)
    a = ap.parse_args()
    p = Path(a.out); p.parent.mkdir(parents=True, exist_ok=True)
    build(band=a.band, seed=a.seed).save(p)
    print("OK ->", p)


if __name__ == "__main__":
    main()

