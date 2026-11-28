# -*- coding: utf-8 -*-
"""关键帧审查：拼接触表 + 出审查清单 + 建立 review.json 门禁。

用法：
  python scripts/review_sheet.py --project 18_片头第一大段 [--per-sheet 8]

产物：
  qa/接触表_NN.jpg   每格带镜号和景别，逐张看构图/视线/年代感
  审查.md            镜号 / 时码 / 景别 / 镜头语言 / 画面 / prompt 一览
  review.json        逐镜 ok/未审；compose 前会拦未审项
"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

TILE_W, TILE_H = 640, 360
PAD = 10
LABEL_H = 34
FONT = "C:/Windows/Fonts/msyh.ttc"


def cuts(shots, per_sheet):
    for i in range(0, len(shots), per_sheet):
        yield i // per_sheet + 1, shots[i:i + per_sheet]


def sheet(path: Path, items, page: int, total: int):
    cols = 2 if len(items) <= 8 else 3
    rows = (len(items) + cols - 1) // cols
    W = cols * (TILE_W + PAD) + PAD
    H = rows * (TILE_H + LABEL_H + PAD) + PAD
    canvas = Image.new("RGB", (W, H), (18, 18, 18))
    d = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(FONT, 20)
    for k, s in enumerate(items):
        r, c = divmod(k, cols)
        x = PAD + c * (TILE_W + PAD)
        y = PAD + r * (TILE_H + LABEL_H + PAD)
        key = path.parent.parent / "keys" / f"{s['id']}.png"
        if key.exists():
            im = Image.open(key).convert("RGB")
            im.thumbnail((TILE_W, TILE_H))
            canvas.paste(im, (x, y))
        else:
            d.rectangle([x, y, x + TILE_W, y + TILE_H], outline=(120, 40, 40), width=2)
            d.text((x + 8, y + 8), "缺图", font=font, fill=(200, 60, 60))
        label = f"{s['id']}  {s.get('shot_size', '')}  {s['dur']:.2f}s"
        d.text((x + 2, y + TILE_H + 6), label, font=font, fill=(235, 235, 235))
    d.text((W - 150, H - 26), f"{page}/{total}", font=font, fill=(150, 150, 150))
    canvas.save(path, quality=88)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--per-sheet", type=int, default=6)
    a = ap.parse_args()

    proj = ROOT / "projects" / a.project
    data = json.loads((proj / "shots.json").read_text(encoding="utf-8"))
    shots = data["shots"]
    qa = proj / "qa"
    qa.mkdir(exist_ok=True)

    groups = list(cuts(shots, a.per_sheet))
    for page, items in groups:
        sheet(qa / f"接触表_{page:02d}.jpg", items, page, len(groups))

    missing = [s["id"] for s in shots if not (proj / "keys" / f"{s['id']}.png").exists()]

    lines = [f"# {data['meta']['segment_name']} · 关键帧审查", "",
             f"- 镜数 {len(shots)}，总长 {data['summary']['total_sec']}s，接触表 {len(groups)} 张",
             f"- 缺图 {len(missing)} 个：{', '.join(missing) if missing else '无'}", "",
             "| 镜号 | 时码 | 景别 | 角度机位 | 视线 | 光源 | 前景 | 画面 |",
             "|---|---|---|---|---|---|---|---|"]
    for s in shots:
        tc = f"{int(s['start']//60):02d}:{s['start']%60:05.2f}"
        lines.append("| {id} | {tc} | {ss} | {cam} | {gaze} | {light} | {fg} | {vis} |".format(
            id=s["id"], tc=tc, ss=s.get("shot_size", ""), cam=s.get("camera", ""),
            gaze=s.get("gaze", ""), light=s.get("light", ""), fg=s.get("foreground", ""),
            vis=s.get("visual", "")))
    lines += ["", "## 过审清单（逐镜勾，人工）", "",
              "- [ ] 没有人物直视镜头（POV 除外）",
              "- [ ] 构图不居中、不像摆拍，有前景或遮挡",
              "- [ ] 年代感对：发型/妆面/服装/道具/光线是 1980 的",
              "- [ ] 人物与前面同一角色长相一致，没换脸",
              "- [ ] 没有多余的手/人/乱码字",
              "- [ ] 画面与这句台词讲的是同一件事"]
    (proj / "审查.md").write_text("\n".join(lines), encoding="utf-8")

    rv_path = proj / "review.json"
    rv = json.loads(rv_path.read_text(encoding="utf-8")) if rv_path.exists() else {"shots": {}}
    for s in shots:
        rv["shots"].setdefault(s["id"], {"ok": None, "note": ""})
    rv_path.write_text(json.dumps(rv, ensure_ascii=False, indent=1), encoding="utf-8")

    pending = sum(1 for v in rv["shots"].values() if v.get("ok") is None)
    bad = [k for k, v in rv["shots"].items() if v.get("ok") is False]
    print(f"接触表 {len(groups)} 张 -> {qa}")
    print(f"审查.md -> {proj / '审查.md'}")
    print(f"待审 {pending} 镜 / 已判不合格 {len(bad)} 镜 {bad if bad else ''}")
    if missing:
        sys.exit(f"还缺关键帧：{missing}")


if __name__ == "__main__":
    main()
