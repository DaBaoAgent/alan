# -*- coding: utf-8 -*-
"""美女关键帧比例 + 外观规则门禁（2026-11-26 v2）。

规则：女主/女配出镜的关键帧占比 >= 60%；关键帧 negative 不得再禁 cleavage
（允许一点浅乳沟），且必须保留 exposed breasts / nudity 防露胸底线。
cast_spec.json 写 "appearance_policy": "legacy" 的片（19《蝎尾案》）只跳过外观审计，
美女比例仍强制拦截（2026-11-26 大宝要求 19 也按 60% 规则重排关键帧）。

用法：
  python scripts/beauty_ratio.py --film 20-新片 [--min 0.60] [--warn] [--json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALAN = ROOT.parent
sys.path.insert(0, str(ROOT / "scripts"))

from appearance_policy import (  # noqa: E402
    LEGACY,
    MIN_BEAUTY_RATIO,
    audit_cast,
    female_ids,
    is_beauty_shot,
    name_map,
    policy_of,
)


def load_json(p: Path):
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def load_cast(film: str) -> dict:
    for p in (ROOT / "refs" / film / "cast_spec.json", ROOT / "refs" / "cast_spec.json"):
        d = load_json(p)
        if d:
            return d
    return {}


def stories(film: str) -> list:
    d = load_json(ALAN / "films" / film / "build" / "story_segments.json")
    return (d or {}).get("segments") or []


def segment_shots(pid: str) -> tuple[list, str]:
    """返回 (镜头列表, 来源)。优先 shots.json，缺了退回 content.json 的 parts。"""
    proj = ROOT / "projects" / pid
    sj_path, cj_path = proj / "shots.json", proj / "content.json"
    sj = load_json(sj_path)
    fresh = (not cj_path.exists()) or (sj_path.exists() and sj_path.stat().st_mtime >= cj_path.stat().st_mtime)
    if sj and sj.get("shots") and fresh:
        return sj["shots"], "shots.json"
    cj = load_json(cj_path)
    if not cj or not cj.get("shots"):
        return [], ""
    base_neg = str((cj.get("rules") or {}).get("negative") or "")
    out = []
    for idx, item in enumerate(cj["shots"], 1):
        for k, p in enumerate(item.get("parts") or [item]):
            sid = f"S{idx:02d}" + (chr(97 + k) if len(item.get("parts") or []) > 1 else "")
            out.append(
                {
                    "id": sid,
                    "cast": p.get("cast", item.get("cast", [])),
                    "visual": p.get("visual", item.get("visual", "")),
                    "prompt": p.get("prompt", item.get("prompt", "")),
                    "negative": p.get("negative", base_neg),
                    "beauty": p.get("beauty", item.get("beauty")),
                }
            )
    return out, "content.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--film", required=True)
    ap.add_argument("--min", type=float, default=MIN_BEAUTY_RATIO)
    ap.add_argument("--warn", action="store_true", help="只报告，不因比例/规则不过而失败")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    cast = load_cast(a.film)
    pol = policy_of(cast)
    female = female_ids(cast)
    nmap = name_map(cast)

    segs = stories(a.film)
    if not segs:
        if pol == LEGACY:
            print(f"片：{a.film}  policy={pol}  无 story_segments，跳过")
            return 0
        print(f"[BEAUTY_FAIL] 片：{a.film}  缺 story_segments.json，无法检查美女比例"
              f"（先跑 pipeline.py segments）")
        return 1

    rows, missing, neg_bad = [], [], []
    for seg in segs:
        pid = seg.get("project") or seg["id"]
        shots, src = segment_shots(pid)
        if not shots:
            missing.append(pid)
            continue
        n_beauty = 0
        for s in shots:
            hit = is_beauty_shot(s, female, nmap)
            n_beauty += 1 if hit else 0
            rows.append((pid, s.get("id", ""), hit, s.get("scene", ""), str(s.get("visual", ""))[:24]))
            neg = str(s.get("negative") or "").lower()
            if "cleavage" in neg and len(neg_bad) < 20:
                neg_bad.append((pid, s.get("id", "")))

    _, hard, warn = audit_cast(cast)
    total = len(rows)
    beauty = sum(1 for r in rows if r[2])
    ratio = beauty / total if total else 0.0

    if a.json:
        print(json.dumps(
            {
                "film": a.film, "policy": pol, "total": total, "beauty": beauty,
                "ratio": round(ratio, 4), "min": a.min,
                "missing_segments": missing, "neg_cleavage": neg_bad,
                "hard": hard, "warn": warn,
            },
            ensure_ascii=False,
        ))
    else:
        print(f"片：{a.film}   策略：{pol}" + ("（legacy 豁免）" if pol == LEGACY else ""))
        print(f"{'段':<24}{'关键帧':>6}{'美女':>6}{'比例':>8}")
        by_seg = {}
        for pid, _, hit, _, _ in rows:
            t, b = by_seg.get(pid, (0, 0))
            by_seg[pid] = (t + 1, b + (1 if hit else 0))
        for pid, (t, b) in by_seg.items():
            print(f"{pid:<24}{t:>6}{b:>6}{b / t:>8.1%}")
        if missing:
            print(f"未分镜（不计入）：{', '.join(missing)}")
        print(f"{'合计':<24}{total:>6}{beauty:>6}{ratio:>8.1%}")
        if hard:
            print("\n外观规则硬项：")
            for x in hard:
                print("  -", x)
        if warn:
            print("\n提醒：")
            for x in warn:
                print("  -", x)
        if neg_bad and pol != LEGACY:
            print(f"\n关键帧 negative 仍禁 cleavage 的镜（前 {len(neg_bad)} 个）：")
            print("  " + ", ".join(f"{p}/{i}" for p, i in neg_bad))

    if pol == LEGACY:
        print("\n[LEGACY] 外观规则豁免（19《蝎尾案》定妆沿用已批准 v5）；美女比例仍强制检查")
        if total == 0:
            print("[BEAUTY_FAIL] 没有可统计的关键帧")
            return 1
        if ratio < a.min:
            print(f"\n[BEAUTY_FAIL] 美女关键帧 {beauty}/{total} = {ratio:.1%} < {a.min:.0%}"
                  "（legacy 外观豁免，但比例不豁免）")
            print("非美女关键帧：" + ", ".join(f"{p}/{i}" for p, i, hit, _, _ in rows if not hit)[:800])
            return 1
        print(f"\n[BEAUTY_OK] 美女关键帧 {beauty}/{total} = {ratio:.1%} >= {a.min:.0%}（legacy 外观豁免）")
        return 0
    if a.warn:
        print(f"\n[WARN] 比例 {ratio:.1%} / 硬项 {len(hard)} / cleavage 负词 {len(neg_bad)}，--warn 不拦截")
        return 0
    fails = []
    if total == 0:
        fails.append("没有可统计的关键帧")
    if ratio < a.min:
        fails.append(f"美女关键帧 {beauty}/{total} = {ratio:.1%} < {a.min:.0%}")
    if hard:
        fails.append(f"外观规则硬项 {len(hard)} 条")
    if neg_bad:
        fails.append(f"{len(neg_bad)} 镜 negative 仍禁 cleavage")
    if fails:
        print("\n[BEAUTY_FAIL] " + "；".join(fails))
        if total and ratio < a.min:
            print("非美女关键帧：" + ", ".join(f"{p}/{i}" for p, i, hit, _, _ in rows if not hit)[:800])
        return 1
    print(f"\n[BEAUTY_OK] 美女关键帧 {beauty}/{total} = {ratio:.1%} >= {a.min:.0%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
