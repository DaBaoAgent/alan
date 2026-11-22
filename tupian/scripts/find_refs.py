# -*- coding: utf-8 -*-
"""解析 SRT，输出关键词对应的命中时间点（用于定位原片静帧）。"""
import re, sys
from pathlib import Path

SRT = Path(r"D:\@kaifa\Alan\原片\09-保龄球馆尖叫女郎\Sorority Babes In The Slimeball Bowl O Rama.srt")


def parse(p: Path):
    raw = p.read_text(encoding="utf-8", errors="ignore").replace("\r", "")
    blocks = re.split(r"\n\s*\n", raw)
    out = []
    for b in blocks:
        lines = [l.strip() for l in b.split("\n") if l.strip()]
        if not lines:
            continue
        tline = next((l for l in lines if "-->" in l), None)
        if not tline:
            continue
        m = re.match(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})", tline)
        if not m:
            continue
        h, mi, s, ms = map(int, m.groups())
        start = h * 3600 + mi * 60 + s + ms / 1000
        text = " ".join(l for l in lines if "-->" not in l and not l.isdigit())
        out.append((start, text))
    return out


def main():
    kws = sys.argv[1:] or ["Babs", "Taffy", "Mimi", "Calvin", "guys", "bowl", "towel", "shower"]
    entries = parse(SRT)
    for kw in kws:
        hits = [(t, x) for t, x in entries if kw.lower() in x.lower()]
        print(f"\n### {kw}  ({len(hits)} hits)")
        for t, x in hits[:14]:
            print(f"  {int(t//60):02d}:{t%60:05.2f}  {x[:90]}")


if __name__ == "__main__":
    main()
