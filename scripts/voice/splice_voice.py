# -*- coding: utf-8 -*-
"""把指定组的新 trim wav 拼回现有 配音.wav，其余组原样保留，并重算 voice_peiyin.json。

用于只有个别组尾字被截 / 读音不清时的定点修复；整片重建仍走 pipeline.py voice --rebuild。

    python -X utf8 scripts/voice/splice_voice.py --work "films/19-蝎尾案" --groups 2,52,56
"""
from __future__ import annotations

import argparse
import array
import json
import sys
import wave
from pathlib import Path

SR = 44100
GAP_MS = 100


def load_pcm(path: Path) -> array.array:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != SR or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise SystemExit(f"{path} 不是 44.1k 单声道 16bit")
        pcm = array.array("h")
        pcm.frombytes(w.readframes(w.getnframes()))
    return pcm


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--groups", required=True, help="逗号分隔的组号，如 2,52,56")
    a = ap.parse_args()

    work = Path(a.work).resolve()
    build = work / "build"
    meta = json.loads((build / "voice_peiyin.json").read_text(encoding="utf-8"))
    old = load_pcm(work / "配音.wav")
    groups = {int(x) for x in a.groups.split(",") if x.strip()}

    gap = array.array("h", [0] * int(SR * GAP_MS / 1000))
    pieces, rows, timeline = [], [], 0.0
    chunks = meta["chunks"]
    for n, c in enumerate(chunks):
        i = c["index"]
        if i in groups:
            p = build / "voice_groups" / "trim" / f"g{i:03d}.wav"
            if not p.exists():
                raise SystemExit(f"缺新组：{p}")
            pcm = load_pcm(p)
            file = str(p)
        else:
            a0 = int(round(float(c["start"]) * SR))
            b0 = int(round((float(c["start"]) + float(c["duration"])) * SR))
            pcm = old[a0:b0]
            file = c.get("file", "")
        dur = len(pcm) / SR
        rows.append({"index": i, "text": c["text"], "spoken": c.get("spoken", c["text"]),
                     "file": file, "start": round(timeline, 4), "duration": round(dur, 4)})
        pieces.append(pcm)
        timeline += dur
        if n != len(chunks) - 1:
            pieces.append(gap)
            timeline += GAP_MS / 1000

    tmp = work / "_配音.tmp.wav"
    with wave.open(str(tmp), "wb") as o:
        o.setnchannels(1)
        o.setsampwidth(2)
        o.setframerate(SR)
        for pcm in pieces:
            o.writeframes(pcm.tobytes())
    tmp.replace(work / "配音.wav")

    meta2 = dict(meta)
    meta2["chunks"] = rows
    meta2["duration"] = round(timeline, 4)
    meta2["splice"] = {"groups": sorted(groups), "gap_ms": GAP_MS}
    (build / "voice_peiyin.json").write_text(
        json.dumps(meta2, ensure_ascii=False, indent=1), encoding="utf-8")
    vp = build / "voice.json"
    if vp.exists():
        v = json.loads(vp.read_text(encoding="utf-8"))
        v["duration"] = meta2["duration"]
        vp.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"spliced {sorted(groups)}; {meta['duration']:.3f}s -> {timeline:.3f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
