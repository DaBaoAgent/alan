# -*- coding: utf-8 -*-
"""按时间轴切片复查配音：逐 chunk 从 配音.wav 里截出对应片段转写，和稿子比对。

用在 voice_groups/trim 已被清掉、只剩 配音.wav 的时候。
两字级的漏读（玛德 / 下个）也会被抓出来（min-span 默认 2）。

    python -X utf8 scripts/voice/check_by_time.py --work "films/18-恐怖列车" --min-span 2
产物：build/asr_by_time.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import wave
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import voice_asr_check as vac  # noqa: E402

FF = "ffmpeg"


def slice_wav(src: Path, t0: float, dur: float, dst: Path) -> bool:
    subprocess.run([FF, "-y", "-v", "error", "-ss", f"{max(0, t0 - 0.15):.3f}", "-t",
                    f"{dur + 0.30:.3f}", "-i", str(src), "-ar", "44100", "-ac", "1", str(dst)],
                   check=False)
    return dst.exists() and dst.stat().st_size > 1000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--min-span", type=int, default=2)
    ap.add_argument("--engine", default="funasr")
    args = ap.parse_args()

    work = Path(args.work).resolve()
    meta = json.loads((work / "build" / "voice_peiyin.json").read_text(encoding="utf-8"))
    chunks = meta["chunks"]
    wav = work / "配音.wav"
    run = vac.build_engine(args.engine)
    tmpdir = Path(tempfile.mkdtemp(prefix="asr_slice_"))

    out, bad = [], []
    for c in chunks:
        idx = c["index"]
        clip = tmpdir / f"g{idx:03d}.wav"
        if not slice_wav(wav, c["start"], c["duration"], clip):
            print(f"[{idx}] 切片失败", flush=True)
            continue
        heard = vac.canon(vac.norm(run(clip)))
        want = vac.canon(vac.norm(c.get("spoken") or c["text"]))
        missing = []
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, want, heard, autojunk=False).get_opcodes():
            if tag in ("equal", "insert"):
                continue
            span = want[i1:i2]
            if len(span) < args.min_span:
                continue
            if vac.is_noise(span) or vac.sounds_alike(span, heard[j1:j2]):
                continue
            missing.append(span)
        rec = {"chunk": idx, "start": c["start"], "dur": c["duration"],
               "ratio": round(SequenceMatcher(None, want, heard).ratio(), 3),
               "want": want, "heard": heard, "missing": missing}
        out.append(rec)
        if missing:
            bad.append(rec)
            print(f"[{idx}/{len(chunks)}] 漏 {'、'.join(missing)}  ({c['start']:.2f}s)", flush=True)
        else:
            print(f"[{idx}/{len(chunks)}] ok", flush=True)

    p = work / "build" / "asr_by_time.json"
    p.write_text(json.dumps({"checked": out, "bad": [r["chunk"] for r in bad]},
                            ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n复查完 {len(out)} 组，有问题 {len(bad)} 组 -> {p}")
    for r in bad:
        print(f"  [{r['chunk']}] {r['start']:.2f}s 漏：{'、'.join(r['missing'])}\n      稿：{r['want']}\n      听：{r['heard']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
