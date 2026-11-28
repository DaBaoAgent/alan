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
import appearance_policy as apol


def seed_of(key: str, k: int = 0) -> int:
    h = hashlib.md5(f"{key}:{k}".encode()).hexdigest()
    return int(h[:6], 16) % 100000 + 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="09_片头第一大段")
    ap.add_argument("--film", default="", help="spec 目录名，如 18-恐怖列车（refs/<film>/cast_spec.json）")
    ap.add_argument("--only", choices=["cast", "scenes", "all"], default="all")
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--candidates", type=int, default=2)
    ap.add_argument("--steps", type=int, default=26)
    ap.add_argument("--cfg", type=float, default=1.5)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--ignore-policy", action="store_true",
                    help="跳过 2026-11-26 外观规则审计（仅限明确决定不遵守的片）")
    a = ap.parse_args()

    if not cc.alive():
        print(f"ComfyUI 未运行，静默启动 {cc.SRV} …", flush=True)
        try:
            cc.ensure_server(300)
        except Exception as e:
            sys.exit(f"ComfyUI 未就绪（{cc.SRV}）: {e}")

    proj = ROOT / "projects" / a.project
    spec_dir = (ROOT / "refs" / a.film) if a.film and (ROOT / "refs" / a.film).exists() else (ROOT / "refs")
    cast = json.loads((spec_dir / "cast_spec.json").read_text(encoding="utf-8"))
    scen = json.loads((spec_dir / "scene_spec.json").read_text(encoding="utf-8"))
    # 可选：cast_spec 顶层写 "canvas": "canvas_864x1536.png" 出竖版定妆（默认 1536x864 不变）
    canvas = cast.get("canvas") or cc.CANVAS

    if a.only in ("cast", "all"):
        pol, hard, warn = apol.audit_cast(cast)
        print(f"[外观规则] {a.film or 'refs'}  policy={pol}", flush=True)
        for w in warn:
            print("  [warn]", w, flush=True)
        for x in hard:
            print("  [FAIL]", x, flush=True)
        if hard and not a.ignore_policy and pol != apol.LEGACY:
            sys.exit("[POLICY_FAIL] cast_spec 不符合 2026-11-26 外观规则；"
                     "改 spec 或加 --ignore-policy（19《蝎尾案》等 legacy 片不受影响）")

    jobs = []
    if a.only in ("cast", "all"):
        for c in cast["chars"]:
            style = c.get("style_suffix") or cast["style_suffix"]
            neg = c.get("negative_override") or (cast["negative"] + (", " + c["negative"] if c.get("negative") else ""))
            raw = c.get("refs") or []
            refs = None
            if raw:
                refs = []
                for r in raw:
                    if r == "@canvas":
                        # 片级 canvas：竖版片（cast_spec "canvas": "canvas_864x1536.png"）也生效
                        refs.append(canvas)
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
    fails = 0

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
                               steps=a.steps, cfg=a.cfg, refs=j.get("refs"), canvas=canvas)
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
                            print(f"[WARN] {j['id']}_{chr(97 + k)} 服务假死，已重启后重试",
                                  file=sys.stderr, flush=True)
                    except Exception as e2:
                        err = e2
                    if attempt < 2:
                        time.sleep(5)
            if not ok:
                print(f"[FAIL] {j['id']}_{chr(97 + k)}: {err}")
                fails += 1
                continue
            made += 1
            manifest[f"{j['id']}_{chr(97 + k)}"] = {"seed": seed, "seconds": round(secs, 1),
                                                    "prompt": j["prompt"], "kind": j["kind"]}
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{dest.name}  {secs:.0f}s  总 {made} 张", flush=True)

    print(f"\n完成 {made} 张，用时 {(time.time()-t_all)/60:.1f} 分钟 -> {proj}")
    if fails:
        sys.exit(f"{fails} 张失败")


if __name__ == "__main__":
    main()
