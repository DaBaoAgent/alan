# -*- coding: utf-8 -*-
"""配音真实时码 + content.json -> shots.json + 分镜表.md

时间轴唯一来源：films/<film>/build/voice_peiyin.json（chunk 级 start/duration）。
禁用 segments.json 的 est_sec（估算偏大约 24%）。

content.json 支持：
  merge: true          -> 本镜吞掉下一句的时间（双段镜，避免出现过短硬切）
  parts: [ {...}, {...} ] -> 合并后按 parts 均分时长，各自带 visual/prompt/move
"""
import argparse, json, re, sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # ...\Alan\tupian
ALAN = ROOT.parent                                   # ...\Alan
FILMS = ALAN / "films"

PUNCT = r"[，。！？、：:；;“”\"'·…—\-\s]"


def plain(s: str) -> str:
    return re.sub(PUNCT, "", s)


def split_sentences(text: str):
    parts = re.split(r"(?<=[。！？!?])", text)
    return [p.strip() for p in parts if plain(p)]


def load_timeline(film: str):
    path = FILMS / film / "build" / "voice_peiyin.json"
    if not path.exists():
        sys.exit(f"缺少时间轴: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    sents = []
    for ch in data["chunks"]:
        ss = split_sentences(ch["text"])
        if not ss:
            continue
        lens = [max(1, len(plain(s))) for s in ss]
        total = sum(lens)
        cursor = float(ch["start"])
        for s, L in zip(ss, lens):
            d = float(ch["duration"]) * L / total
            sents.append({"text": s, "start": round(cursor, 3),
                          "end": round(cursor + d, 3), "dur": round(d, 3),
                          "chunk": ch["index"]})
            cursor += d
    return data, sents


def load_timeline_from_segments(film: str):
    """按 build/segments.json 的句子切分，时码按字符位置映射到 voice_peiyin 的 chunk。

    用于 content.json 与 segments.json 逐句对齐、而 voice_peiyin 的标点切分多出一句的情况。
    """
    vp = FILMS / film / "build" / "voice_peiyin.json"
    sp = FILMS / film / "build" / "segments.json"
    if not vp.exists():
        sys.exit(f"缺少时间轴: {vp}")
    if not sp.exists():
        sys.exit(f"缺少脚本切分: {sp}")
    v = json.loads(vp.read_text(encoding="utf-8"))
    s = json.loads(sp.read_text(encoding="utf-8"))

    chunk_ranges, parts, acc = [], [], 0
    for c in v["chunks"]:
        t = plain(c.get("text") or c.get("spoken") or "")
        chunk_ranges.append((acc, acc + len(t), c))
        parts.append(t)
        acc += len(t)
    va = "".join(parts)

    sent_ranges, sparts, acc2 = [], [], 0
    for snt in s["segments"]:
        t = plain(snt["text"])
        sent_ranges.append((acc2, acc2 + len(t), snt))
        sparts.append(t)
        acc2 += len(t)
    sa = "".join(sparts)

    sm = SequenceMatcher(None, va, sa, autojunk=False)
    ops = sm.get_opcodes()

    def map_pos(pos: int) -> int:
        for tag, i1, i2, j1, j2 in ops:
            if j1 <= pos < j2:
                if tag == "equal":
                    return i1 + (pos - j1)
                if j2 == j1:
                    return i1
                return round(i1 + (pos - j1) * (i2 - i1) / (j2 - j1))
            if pos == j2 and tag != "insert":
                return i2
        return len(va)

    def time_at(vpos: int) -> float:
        for a, b, c in chunk_ranges:
            if vpos < b or (vpos == b and b == len(va)):
                frac = (vpos - a) / max(1, b - a)
                return float(c["start"]) + frac * float(c["duration"])
        return float(v.get("duration", 0.0))

    def chunk_at(vpos: int):
        for a, b, c in chunk_ranges:
            if vpos < b:
                return c["index"]
        return v["chunks"][-1]["index"] if v.get("chunks") else 0

    sents, prev_end = [], 0.0
    for n, (a, b, snt) in enumerate(sent_ranges):
        st = time_at(map_pos(a))
        en = time_at(map_pos(b))
        st = max(st, prev_end)
        en = max(en, st + 0.01)
        if n == len(sent_ranges) - 1:
            en = float(v.get("duration", en))
        sents.append({"text": snt["text"], "start": round(st, 3),
                      "end": round(en, 3), "dur": round(en - st, 3),
                      "chunk": chunk_at(map_pos(a))})
        prev_end = en
    return v, sents


def build_shots(sents, content, t0: float, t1: float):
    shots, items = [], content["shots"]
    # 跳过 t0 之前的句子，让 --from 真正生效（否则从全片第 1 句开始排）
    si0 = 0
    while si0 < len(sents) and sents[si0]["end"] <= t0 + 0.01:
        si0 += 1
    sents = sents[si0:]
    in_range = [s for s in sents if s["start"] < t1 - 0.01]
    if len(items) < len(in_range):
        print(f"[warn] content 只有 {len(items)} 条，本段有 {len(in_range)} 句", file=sys.stderr)

    si = 0
    for idx, item in enumerate(items):
        if si >= len(sents):
            break
        s0 = sents[si]
        if s0["start"] >= t1 - 0.01:
            break
        consume = 2 if item.get("merge") else 1
        s1 = sents[min(si + consume - 1, len(sents) - 1)]
        start = s0["start"]
        end = min(s1["end"], t1)
        text = " / ".join(x["text"] for x in sents[si:si + consume])
        parts = item.get("parts") or [item]
        n = len(parts)
        piece = round((end - start) / n, 3)
        for k, p in enumerate(parts):
            ps = round(start + k * piece, 3)
            pe = round(min(end, ps + piece), 3)
            shot = {
                "id": f"S{idx+1:02d}" + (chr(97 + k) if n > 1 else ""),
                "sentence_index": si + 1,
                "sentence": text,
                "start": ps, "end": pe, "dur": round(pe - ps, 3),
                "chunk": s0["chunk"],
                "shot_size": p.get("shot_size", item.get("shot_size", "")),
                "move": p.get("move", item.get("move", "push_in")),
                "scene": p.get("scene", item.get("scene", "")),
                "cast": p.get("cast", item.get("cast", [])),
                "anchor": p.get("anchor", item.get("anchor", "")),
                "visual": p.get("visual", item.get("visual", "")),
                "camera": p.get("camera", item.get("camera", "")),
                "lens": p.get("lens", item.get("lens", "")),
                "light": p.get("light", item.get("light", "")),
                "foreground": p.get("foreground", item.get("foreground", "")),
                "gaze": p.get("gaze", item.get("gaze", "")),
                "prompt": p.get("prompt", item.get("prompt", "")),
                "negative": p.get("negative", content["rules"]["negative"]),
                "sfx": p.get("sfx", item.get("sfx", "")),
                "transition": p.get("transition", item.get("transition", "cut")),
                "note": p.get("note", item.get("note", "")),
                "beauty": p.get("beauty", item.get("beauty")),
            }
            if shot["dur"] < content["rules"]["min_sec"] and not item.get("allow_short"):
                print(f"[warn] {shot['id']} {shot['dur']}s 低于 {content['rules']['min_sec']}s 下限", file=sys.stderr)
            if shot["dur"] > content["rules"]["max_sec"] + 0.01:
                print(f"[warn] {shot['id']} {shot['dur']}s 超过 {content['rules']['max_sec']}s 上限", file=sys.stderr)
            shots.append(shot)
        si += consume
    return shots


def write_md(project_dir: Path, meta, shots):
    lines = [f"# {meta['segment_name']} · 分镜表", "",
             f"- 片目：{meta['film']}",
             f"- 段落：{meta['from']:.2f}s → {meta['to']:.2f}s（{meta['sec']:.2f} 秒）",
             f"- 镜头数：**{len(shots)}**；画幅 1920×1080 / 24 fps；出图 1536×864",
             f"- 时间轴：voice_peiyin.json（实测），平均镜长 {sum(s['dur'] for s in shots)/len(shots):.2f}s", "",
             "| 镜号 | 时码 | 时长 | 景别 | 角度/机位 | 镜头 | 运镜 | 视线 | 光源 | 前景遮挡 | 场景 | 角色 | 画面 | 音效 |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in shots:
        tc = f"{int(s['start']//60):02d}:{s['start']%60:05.2f}–{int(s['end']//60):02d}:{s['end']%60:05.2f}"
        lines.append(f"| {s['id']} | {tc} | {s['dur']:.2f}s | {s['shot_size']} | {s.get('camera','')} | "
                     f"{s.get('lens','')} | {s['move']} | {s.get('gaze','')} | {s.get('light','')} | "
                     f"{s.get('foreground','')} | {s['scene']} | {', '.join(s['cast']) or '—'} | {s['visual']} | {s['sfx']} |")
    lines += ["", "## 关键帧 prompt（逐个审）", ""]
    for s in shots:
        lines.append(f"**{s['id']}** `{s['move']}` 锚点 `{s['anchor'] or '—'}`")
        lines.append(f"> {s['prompt']}")
        if s["note"]:
            lines.append(f"> 备注：{s['note']}")
        lines.append("")
    (project_dir / "分镜表.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--film", required=True)
    ap.add_argument("--project", required=True)
    ap.add_argument("--from", dest="t0", type=float, default=0.0)
    ap.add_argument("--to", dest="t1", type=float, required=True)
    ap.add_argument("--segment-name", default="片头第一大段")
    ap.add_argument("--timeline", choices=["voice", "segments"], default="voice",
                    help="voice=按 voice_peiyin chunk 的标点切句；segments=按 build/segments.json 的句子切分")
    a = ap.parse_args()

    proj = ROOT / "projects" / a.project
    proj.mkdir(parents=True, exist_ok=True)
    content = json.loads((proj / "content.json").read_text(encoding="utf-8"))
    if a.timeline == "segments":
        data, sents = load_timeline_from_segments(a.film)
    else:
        data, sents = load_timeline(a.film)

    shots = build_shots(sents, content, a.t0, a.t1)
    meta = {"film": a.film, "segment_name": a.segment_name,
            "from": a.t0, "to": a.t1, "sec": round(a.t1 - a.t0, 3),
            "voice_total": data.get("duration")}
    payload = {"project": a.project, "meta": meta, "shots": shots,
               "summary": {"count": len(shots),
                           "total_sec": round(sum(s["dur"] for s in shots), 3),
                           "avg_sec": round(sum(s["dur"] for s in shots) / max(1, len(shots)), 2)}}
    (proj / "shots.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_md(proj, meta, shots)
    print(f"OK  {len(shots)} 镜  {sum(s['dur'] for s in shots):.2f}s  -> {proj}")


if __name__ == "__main__":
    main()
