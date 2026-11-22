# -*- coding: utf-8 -*-
"""按 shots.json 出关键帧：以场景锚点（+ 主角定妆）为参考图做编辑派生。

用法：
  python scripts/gen_keys.py --project 09_片头第一大段
  python scripts/gen_keys.py --project 09_片头第一大段 --ids S01 S02
"""
import argparse, hashlib, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import comfy_client as cc


def seed_of(key: str) -> int:
    return int(hashlib.md5(key.encode()).hexdigest()[:6], 16) % 100000 + 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="09_片头第一大段")
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--steps", type=int, default=26)
    ap.add_argument("--cfg", type=float, default=1.5)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    if not cc.wait_ready(240):
        sys.exit("ComfyUI 未就绪")

    proj = ROOT / "projects" / a.project
    data = json.loads((proj / "shots.json").read_text(encoding="utf-8"))
    cast = json.loads((ROOT / "refs" / "cast_spec.json").read_text(encoding="utf-8"))
    scen = json.loads((ROOT / "refs" / "scene_spec.json").read_text(encoding="utf-8"))
    name2id = {c["name"]: c["id"] for c in cast["chars"]}
    alias = {
        "女孩A": "girl_a", "女孩B": "girl_b", "女孩C": "girl_c",
        "匿名女孩A": "girl_a", "匿名女孩B": "girl_b", "匿名女孩C": "girl_c",
        "群像女孩": "girl_a",
        "玛德": "made", "法克": "fake", "谢特": "xiete", "老伯": "laobo",
        "芭姐": "baba", "幂幂": "mimi", "小泰": "xiaotai", "侯丽": "houli", "小恶魔": "imp",
        "弗兰": "fran", "朗姐": "lang",
    }
    name2id.update(alias)
    scene_ids = {s["id"] for s in scen["scenes"]}

    out_dir = proj / "keys"
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = [s for s in data["shots"] if (not a.ids or s["id"] in a.ids)]

    for s in shots:
        dest = out_dir / f"{s['id']}.png"
        if dest.exists() and not a.force:
            print(f"skip {dest.name}")
            continue

        refs = []
        anchor = s.get("anchor") or ""
        scene_png = proj / "scenes" / f"{anchor}_a.png"
        if anchor in scene_ids and scene_png.exists():
            refs.append(cc.push_input(scene_png))
        elif anchor == "cast_group_3":
            for cid in ("baba", "mimi", "xiaotai"):
                p = proj / "cast" / f"{cid}_a.png"
                if p.exists():
                    refs.append(cc.push_input(p))

        for name in (s.get("cast") or [])[:2]:
            cid = name2id.get(name)
            p = proj / "cast" / f"{cid}_a.png" if cid else None
            if p and p.exists() and cc.push_input(p) not in refs:
                refs.append(cc.push_input(p))

        wf = cc.build_qwen(s["prompt"], s["negative"], seed_of(s["id"]),
                           prefix=f"tupian/{a.project}/keys/{s['id']}",
                           steps=a.steps, cfg=a.cfg, refs=refs or None)
        try:
            sub, fn, secs = cc.run(wf)
            cc.fetch(sub, fn, dest)
        except Exception as e:
            print(f"[FAIL] {s['id']}: {e}", file=sys.stderr)
            continue
        print(f"{dest.name}  {secs:.0f}s  refs={len(refs)}", flush=True)

    print(f"完成 -> {out_dir}")


if __name__ == "__main__":
    main()
