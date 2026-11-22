# -*- coding: utf-8 -*-
"""关键帧乳沟打码（抖音安全版专用，PIL 实现，不依赖 opencv / 模型）。

信源是人工确认过的框位表 build/censor_rects.json（1536×864 原图像素坐标）：
  {"10_第二大段/S15": [[910, 455, 360, 210]], ...}
脚本只做三件事：整块马赛克、边缘羽化、写 keys_safe/；原 keys/ 一张不动。

用法：
  python scripts/censor_cleavage.py --rects build/censor_rects.json [--qa]
"""
from __future__ import annotations

import argparse, json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "projects"


def censor(img: Image.Image, rects, mode: str = "mosaic", block: int = 18, feather: int = 14) -> Image.Image:
    w, h = img.size
    if mode == "gauss":
        eff = img.filter(ImageFilter.GaussianBlur(block * 1.2))
    else:
        small = img.resize((max(1, w // block), max(1, h // block)), Image.BILINEAR)
        eff = small.resize((w, h), Image.NEAREST)
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    for x, y, rw, rh in rects:
        d.rectangle([int(x), int(y), int(x + rw), int(y + rh)], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(feather))
    return Image.composite(eff, img, mask)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rects", default="build/censor_rects.json")
    ap.add_argument("--mode", choices=["mosaic", "gauss"], default="mosaic")
    ap.add_argument("--block", type=int, default=18)
    ap.add_argument("--feather", type=int, default=14)
    ap.add_argument("--out-dir", default="keys_safe")
    ap.add_argument("--qa", action="store_true")
    a = ap.parse_args()

    cfg_path = ROOT / a.rects
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    if not cfg:
        print(f"[warn] 没有打码框位表：{cfg_path}，跳过")
        return

    n = 0
    for key, rects in cfg.items():
        if not rects:
            continue
        seg, stem = key.split("/")
        src = PROJECTS / seg / "keys" / f"{stem}.png"
        if not src.exists():
            print(f"[miss] {key}"); continue
        dst_dir = PROJECTS / seg / a.out_dir
        dst_dir.mkdir(parents=True, exist_ok=True)
        img = Image.open(src).convert("RGB")
        out = censor(img, rects, a.mode, a.block, a.feather)
        out.save(dst_dir / f"{stem}.png")
        n += 1
        print(f"{key}: {len(rects)} 块 -> {dst_dir / (stem + '.png')}")
        if a.qa:
            qa = PROJECTS / seg / "qa_censor"; qa.mkdir(parents=True, exist_ok=True)
            pair = Image.new("RGB", (img.width, img.height * 2))
            pair.paste(img, (0, 0)); pair.paste(out, (0, img.height))
            pair.resize((1280, int(1280 * pair.height / pair.width))).save(qa / f"{stem}_cmp.jpg", quality=90)

    # 其余帧原样补齐，保证 keys_safe 是整段全量
    for proj in sorted(PROJECTS.glob("*段")):
        src_dir, dst_dir = proj / "keys", proj / a.out_dir
        if not src_dir.exists():
            continue
        dst_dir.mkdir(parents=True, exist_ok=True)
        for p in src_dir.glob("*.png"):
            dst = dst_dir / p.name
            if not dst.exists():
                Image.open(p).save(dst)
    print(f"打码 {n} 帧；keys_safe 已补齐")


if __name__ == "__main__":
    main()
