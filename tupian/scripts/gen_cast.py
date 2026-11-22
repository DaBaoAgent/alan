# -*- coding: utf-8 -*-
"""出定妆图与场景锚点图（Qwen-Image 2.1 Q4，1536×864）。

用法：
  python scripts/gen_cast.py --ids baba            # 单张试跑（计时）
  python scripts/gen_cast.py --only cast           # 12 张定妆 × 2 候选
  python scripts/gen_cast.py --only scenes         # 7 张锚点 × 2 候选
  python scripts/gen_cast.py --all                 # 全部
"""
import argparse, hashlib, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import comfy_client as cc


def seed_of(key: str, k: int = 0) -> int:
    h = hashlib.md5(f"{key}:{k}".encode()).hexdigest()
    return int(h[:6], 16) % 100000 + 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="09_片头第一大段")
    ap.add_argument("--only", choices=["cast", "scenes", "all"], default="all")
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--candidates", type=int, default=2)
    ap.add_argument("--steps", type=int, default=26)
    ap.add_argument("--cfg", type=float, default=1.5)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    if not cc.wait_ready(240):
        sys.exit("ComfyUI 未就绪（127.0.0.1:8188）")

    proj = ROOT / "projects" / a.project
    cast = json.loads((ROOT / "refs" / "cast_spec.json").read_text(encoding="utf-8"))
    scen = json.loads((ROOT / "refs" / "scene_spec.json").read_text(encoding="utf-8"))

    jobs = []
    if a.only in ("cast", "all"):
        for c in cast["chars"]:
            style = c.get("style_suffix") or cast["style_suffix"]
            neg = cast["negative"] + (", " + c["negative"] if c.get("negative") else "")
            raw = c.get("refs") or []
            refs = None
            if raw:
                refs = []
                for r in raw:
                    if r == "@canvas":
                        refs.append(cc.CANVAS)
                    else:
                        refs.append(cc.push_input(Path(r)))
            jobs.append(dict(kind="cast", id=c["id"], name=c["name"],
                             prompt=f"{c['prompt']}. {style}",
                             negative=neg, refs=refs))
    if a.only in ("scenes", "all"):
        for s in scen["scenes"]:
            jobs.append(dict(kind="scenes", id=s["id"], name=s["name"],
                             prompt=f"{s['prompt']}. {scen['style_suffix']}",
                             negative=scen["negative"]))
    if a.ids:
        jobs = [j for j in jobs if j["id"] in a.ids]
    if not jobs:
        sys.exit("没有匹配的任务")

    manifest_path = proj / "gen_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    t_all = time.time()
    made = 0

    for j in jobs:
        out_dir = proj / j["kind"]
        out_dir.mkdir(parents=True, exist_ok=True)
        for k in range(a.candidates):
            dest = out_dir / f"{j['id']}_{chr(97 + k)}.png"
            if dest.exists() and not a.force:
                print(f"skip {dest.name}")
                continue
            seed = seed_of(j["id"], k)
            wf = cc.build_qwen(j["prompt"], j["negative"], seed,
                               prefix=f"tupian/{a.project}/{j['kind']}/{j['id']}_{chr(97 + k)}",
                               steps=a.steps, cfg=a.cfg, refs=j.get("refs"))
            try:
                sub, fn, secs = cc.run(wf)
                cc.fetch(sub, fn, dest)
            except Exception as e:
                print(f"[FAIL] {j['id']}_{chr(97 + k)}: {e}")
                continue
            made += 1
            manifest[f"{j['id']}_{chr(97 + k)}"] = {"seed": seed, "seconds": round(secs, 1),
                                                    "prompt": j["prompt"], "kind": j["kind"]}
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{dest.name}  {secs:.0f}s  总 {made} 张", flush=True)

    print(f"\n完成 {made} 张，用时 {(time.time()-t_all)/60:.1f} 分钟 -> {proj}")


if __name__ == "__main__":
    main()
