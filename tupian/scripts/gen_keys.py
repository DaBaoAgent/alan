# -*- coding: utf-8 -*-
"""按 shots.json 出关键帧：以场景锚点（+ 主角定妆）为参考图做编辑派生。

用法：
  python scripts/gen_keys.py --project 09_片头第一大段
  python scripts/gen_keys.py --project 09_片头第一大段 --ids S01 S02
"""
import argparse, hashlib, json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import comfy_client as cc


LOOK = (", 1980 film still, shot on Eastman 5247 35mm stock, warm tungsten practical key "
        "against cold cyan fill, low contrast, visible organic grain, soft halation, "
        "matte 1980s makeup with visible pores, period-accurate 1980 wardrobe and set, "
        "shallow depth of field, newly designed fictional faces, nobody looking into the lens, "
        "no text, no lettering, no watermark")

def seed_of(key: str) -> int:
    return int(hashlib.md5(key.encode()).hexdigest()[:6], 16) % 100000 + 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="09_片头第一大段")
    ap.add_argument("--film", default="", help="spec 目录名，如 18-恐怖列车（refs/<film>/…）")
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--steps", type=int, default=26)
    ap.add_argument("--cfg", type=float, default=1.5)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--batch", type=int, default=8, help="每出 N 张就停下来审一遍（0=不审）")
    ap.add_argument("--review", action="store_true", help="每批出完自动跑 review_sheet 出接触表")
    ap.add_argument("--allow-noref", action="store_true", help="锚点/定妆缺失时仍然硬出（默认拒绝）")
    a = ap.parse_args()

    if not cc.alive():
        print(f"ComfyUI 未运行，静默启动 {cc.SRV} …", flush=True)
        try:
            cc.ensure_server(300)
        except Exception as e:
            sys.exit(f"ComfyUI 未就绪（{cc.SRV}）: {e}")

    proj = ROOT / "projects" / a.project
    data = json.loads((proj / "shots.json").read_text(encoding="utf-8"))
    spec_dir = (ROOT / "refs" / a.film) if a.film and (ROOT / "refs" / a.film).exists() else (ROOT / "refs")
    cast = json.loads((spec_dir / "cast_spec.json").read_text(encoding="utf-8"))
    scen = json.loads((spec_dir / "scene_spec.json").read_text(encoding="utf-8"))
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
    name2id.update({c["id"]: c["id"] for c in cast["chars"]})
    scene_ids = {s["id"] for s in scen["scenes"]}

    out_dir = proj / "keys"
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = [s for s in data["shots"] if (not a.ids or s["id"] in a.ids)]
    fails, noref = 0, []
    step = max(1, a.batch)

    for bi in range(0, len(shots), step):
        chunk = shots[bi:bi + step]
        for s in chunk:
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

            if not refs and (anchor or s.get("cast")) and not a.allow_noref:
                noref.append(s["id"])
                print(f"[REF_MISS] {s['id']} 锚点/定妆一张都没挂上，拒绝出图", file=sys.stderr, flush=True)
                continue

            prompt = s["prompt"]
            if "film still" not in prompt:
                prompt = prompt.rstrip(" 。.") + LOOK
            wf = cc.build_qwen(prompt, s["negative"], seed_of(s["id"]),
                               prefix=f"tupian/{a.project}/keys/{s['id']}",
                               steps=a.steps, cfg=a.cfg, refs=refs or None)
            ok, err = False, None
            for attempt in range(3):
                try:
                    sub, fn, secs = cc.run(wf)
                    cc.fetch(sub, fn, dest)
                    ok = True
                    break
                except Exception as e:
                    err = e
                    try:
                        if cc.ensure_server():
                            print(f"[WARN] {s['id']} 服务假死，已重启后重试", file=sys.stderr, flush=True)
                    except Exception as e2:
                        err = e2
                    if attempt < 2:
                        time.sleep(5)
            if not ok:
                fails += 1
                print(f"[FAIL] {s['id']}: {err}", file=sys.stderr, flush=True)
                continue
            print(f"{dest.name}  {secs:.0f}s  refs={len(refs)}", flush=True)

        if a.review:
            print(f"[批审] 第 {bi // step + 1} 批 {len(chunk)} 镜出完，出接触表", flush=True)
            subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "scripts" / "review_sheet.py"),
                            "--project", a.project], check=False)

    print(f"完成 -> {out_dir}")
    if noref:
        sys.exit(f"{len(noref)} 镜参考图缺失：{noref}")
    if fails:
        sys.exit(f"{fails} 个镜头失败")


if __name__ == "__main__":
    main()
