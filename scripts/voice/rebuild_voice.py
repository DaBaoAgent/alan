# -*- coding: utf-8 -*-
"""重建配音：用旧 voice_peiyin.json 里的 104 条分句原文重合成，逐组 ASR 验收后拼成新的 配音.wav。

旧版问题：部分组尾部被截（"是谁"/"她早就没了"/"电影结束"整句丢了），
而 min-span=3 的验收放过两字级漏读。这里改用 min-span=2，并把 trim 阈值调软。

    python -X utf8 build/rebuild_voice.py --work "D:\@kaifa\Alan\films\18-恐怖列车"
"""
from __future__ import annotations

import argparse, json, re, subprocess, sys, time, wave
from pathlib import Path

sys.path.insert(0, r"D:\@kaifa\Alan\scripts\voice")
import voice_asr_check as vac  # noqa: E402

SR = 44100
GAP_MS = 100
PAD_MS = 60
THR = 300
VENV = Path(r"D:\@kaifa\PeiYin\GPT-SoVITS\.venv\Scripts\python.exe")
ENGINE = Path(r"D:\@kaifa\PeiYin\GPT-SoVITS\dabao_tts.py")
PRESET = Path(r"D:\@kaifa\PeiYin\GPT-SoVITS\voices\dabao\preset.json")
CWD = Path(r"D:\@kaifa\PeiYin\GPT-SoVITS")


def synth(text: str, out: Path, tmp: Path, speed: float | None = None):
    tmp.mkdir(parents=True, exist_ok=True)
    tf = tmp / (out.stem + ".txt")
    tf.write_text(text + "\n", encoding="utf-8")
    cmd = [str(VENV), "-X", "utf8", str(ENGINE), "--text-file", str(tf), "--out", str(out),
           "--config", str(PRESET), "--force", "--keep-server"]
    if speed:
        cmd += ["--speed", f"{speed}"]
    p = subprocess.run(cmd, cwd=str(CWD), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0 or not out.exists():
        raise RuntimeError((p.stderr or p.stdout)[-600:])


def trim(src: Path, dst: Path) -> float:
    with wave.open(str(src), "rb") as w:
        sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    import array
    pcm = array.array("h")
    pcm.frombytes(raw)
    first = last = None
    for i, v in enumerate(pcm):
        if abs(v) > THR:
            first = i
            break
    for i in range(len(pcm) - 1, -1, -1):
        if abs(pcm[i]) > THR:
            last = i
            break
    if first is None:
        first, last = 0, len(pcm) - 1
    pad = int(sr * PAD_MS / 1000)
    a, b = max(0, first - pad), min(len(pcm), last + pad + 1)
    with wave.open(str(dst), "wb") as o:
        o.setnchannels(1); o.setsampwidth(2); o.setframerate(sr)
        o.writeframes(pcm[a:b].tobytes())
    return (b - a) / sr


def content_ok(want: str, heard: str) -> bool:
    w, h = vac.canon(vac.norm(want)), vac.canon(vac.norm(heard))
    for tag, i1, i2, j1, j2 in __import__("difflib").SequenceMatcher(None, w, h, autojunk=False).get_opcodes():
        if tag in ("equal", "insert"):
            continue
        span = w[i1:i2]
        if len(span) < 2:
            continue
        if vac.is_noise(span) or vac.sounds_alike(span, h[j1:j2]):
            continue
        return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--only", help="只重建这些组，逗号分隔")
    args = ap.parse_args()

    work = Path(args.work).resolve()
    build = work / "build"
    meta = json.loads((build / "voice_peiyin.json").read_text(encoding="utf-8"))
    chunks = meta["chunks"]
    only = {int(x) for x in args.only.split(",")} if args.only else None

    cache = build / "voice_groups"
    raw_dir = cache / "raw"
    trim_dir = cache / "trim"
    tmp_dir = cache / "_txt"
    for d in (raw_dir, trim_dir, tmp_dir):
        d.mkdir(parents=True, exist_ok=True)

    run = vac.build_engine("funasr")
    bad = []
    t0 = time.time()
    for c in chunks:
        i = c["index"]
        if only and i not in only:
            continue
        text = c.get("spoken") and c["text"] or c["text"]
        raw = raw_dir / f"g{i:03d}.wav"
        ok = False
        for attempt, speed in enumerate((None, 0.95, 1.05)):
            if not raw.exists() or attempt:
                synth(c["text"], raw, tmp_dir, speed)
            clipped = trim(raw, trim_dir / f"g{i:03d}.wav")
            heard = run(trim_dir / f"g{i:03d}.wav")
            if content_ok(c["text"], heard):
                print(f"[{i}] ok {clipped:.2f}s  {heard.strip()[:26]}", flush=True)
                ok = True
                break
            print(f"[{i}] 重试({attempt + 1}) 听：{heard.strip()[:26]}", flush=True)
        if not ok:
            bad.append(i)
        if time.time() - t0 > 2400:
            print("时间到，先停", flush=True)
            break

    if only:
        print(f"指定组重建完，问题组 {bad}")
        return 0

    # 拼装
    gap = tmp_dir / "_gap.wav"
    with wave.open(str(gap), "wb") as o:
        o.setnchannels(1); o.setsampwidth(2); o.setframerate(SR)
        o.writeframes(b"\x00\x00" * int(SR * GAP_MS / 1000))
    pieces, rows, timeline = [], [], 0.0
    for c in chunks:
        i = c["index"]
        p = trim_dir / f"g{i:03d}.wav"
        if not p.exists():
            raise SystemExit(f"缺组 {i}")
        with wave.open(str(p), "rb") as w:
            dur = w.getnframes() / w.getframerate()
        rows.append({"index": i, "text": c["text"], "spoken": c.get("spoken", c["text"]),
                     "file": str(p), "start": round(timeline, 4), "duration": round(dur, 4)})
        pieces.append(p)
        timeline += dur
        if i < len(chunks):
            pieces.append(gap)
            timeline += GAP_MS / 1000

    lst = tmp_dir / "concat.txt"
    lst.write_text("".join("file '" + x.as_posix() + "'\n" for x in pieces), encoding="utf-8")
    out = work / "配音.wav"
    tmpout = work / "_配音.tmp.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", str(tmpout)], check=True)
    tmpout.replace(out)

    meta2 = dict(meta)
    meta2["chunks"] = rows
    meta2["duration"] = round(timeline, 3)
    meta2["rebuild"] = {"reason": "尾字被截重建", "gap_ms": GAP_MS, "trim_thr": THR, "trim_pad_ms": PAD_MS}
    (build / "voice_peiyin.json").write_text(json.dumps(meta2, ensure_ascii=False, indent=1), encoding="utf-8")
    (build / "voice.json").write_text(json.dumps({
        "backend": "peiyin", "audio": str(out), "duration": meta2["duration"],
        "text": str(build / "配音稿.txt"), "params": {"engine": f"groups:{len(rows)}",
                                                     "model": "gpt-sovits-v5turbo", "group_chars": None},
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n新配音：{timeline:.2f}s（旧 {meta['duration']:.2f}s），问题组 {bad}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
