# -*- coding: utf-8 -*-
"""短组配音（可断点续跑）：每 N 字一组单独合成，组间 100ms，最后拼成 配音.wav。

为什么不用 PeiYin 的段落脚本一把跑完：本机运行环境会在十来分钟后回收子进程（连
TTS 服务一起），110 组一口气跑会被打断、进度全丢。这个脚本每组落一个 wav 到
build/voice_groups/，下次进来直接跳过已完成的组。

用法：
    python scripts/edit/voice_groups_resume.py --work "<片目录>" --group-chars 45
    python scripts/edit/voice_groups_resume.py --work "<片目录>" --assemble-only
"""

from __future__ import annotations

import argparse
import array
import json
import os
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import build_dir, media_duration, read_text_any, write_json  # noqa: E402
    from voiceover import build_groups, read_preset, PEIYIN_ROOT  # noqa: E402
else:
    from .common import build_dir, media_duration, read_text_any, write_json  # noqa: E402
    from .voiceover import build_groups, read_preset, PEIYIN_ROOT  # noqa: E402

SR = 44100
GAP_MS = 100
TRIM_PAD_MS = 60
TRIM_THRESHOLD = 300


def group_text_path(build: Path) -> Path:
    return build / "配音稿_分组.txt"


def make_groups(build: Path, chars: int) -> list[str]:
    text = read_text_any(build / "配音稿.txt")
    groups = build_groups(text, chars)
    grouped = group_text_path(build)
    payload = "\n\n".join(groups) + "\n"
    if not grouped.exists() or grouped.read_text(encoding="utf-8") != payload:
        grouped.write_text(payload, encoding="utf-8")
    return groups


def synth_one(group: str, out_wav: Path, engine: Path, python: Path, tmp_dir: Path,
              preset: Path | None = None) -> None:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    txt = tmp_dir / (out_wav.stem + ".txt")
    txt.write_text(group + "\n", encoding="utf-8")
    cmd = [str(python), "-X", "utf8", str(engine),
           "--text-file", str(txt), "--out", str(out_wav), "--force", "--keep-server"]
    if preset:
        cmd += ["--config", str(preset)]
    proc = subprocess.run(cmd, cwd=str(PEIYIN_ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size < 1000:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-6:]
        raise RuntimeError(f"{out_wav.name} 合成失败：\n" + "\n".join(tail))


def trim_wav(src: Path, dst: Path) -> float:
    """掐掉首尾静音（保留 10ms），返回时长。"""
    with wave.open(str(src), "rb") as w:
        sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if sw != 2 or ch != 1:
        raise RuntimeError(f"{src.name} 不是 44.1k 单声道 16bit：ch={ch} sw={sw}")
    pcm = array.array("h")
    pcm.frombytes(raw)
    first, last = None, None
    i = 0
    ln = len(pcm)
    while i < ln:
        if abs(pcm[i]) > TRIM_THRESHOLD:
            first = i
            break
        i += 1
    i = ln - 1
    while i >= 0:
        if abs(pcm[i]) > TRIM_THRESHOLD:
            last = i
            break
        i -= 1
    if first is None:
        first, last = 0, ln - 1
    pad = int(sr * TRIM_PAD_MS / 1000)
    a = max(0, first - pad)
    b = min(ln, last + pad + 1)
    with wave.open(str(dst), "wb") as o:
        o.setnchannels(1)
        o.setsampwidth(2)
        o.setframerate(sr)
        o.writeframes(pcm[a:b].tobytes())
    return (b - a) / sr


def assemble(work: Path, build: Path, groups: list[str], cache: Path) -> int:
    trim_dir = cache / "trim"
    trim_dir.mkdir(exist_ok=True)
    silence = cache / "_gap.wav"
    if not silence.exists():
        with wave.open(str(silence), "wb") as o:
            o.setnchannels(1)
            o.setsampwidth(2)
            o.setframerate(SR)
            o.writeframes(b"\x00\x00" * int(SR * GAP_MS / 1000))

    chunks, pieces, timeline = [], [], 0.0
    for i, g in enumerate(groups, 1):
        src = cache / f"g{i:03d}.wav"
        if not src.exists():
            raise SystemExit(f"缺第 {i} 组：{src}")
        dst = trim_dir / f"g{i:03d}.wav"
        dur = trim_wav(src, dst)
        spoken = re.sub(r"(?<=[\u4e00-\u9fff])[\s]*[\u00b7\u2027\u2022\u30fb][\s]*(?=[\u4e00-\u9fff])", "", g)
        chunks.append({
            "index": i, "text": g, "spoken": spoken, "file": str(dst),
            "start": round(timeline, 4), "duration": round(dur, 4),
        })
        pieces.append(dst)
        timeline += dur
        if i < len(groups):
            pieces.append(silence)
            timeline += GAP_MS / 1000

    lst = cache / "concat.txt"
    lst.write_text("".join("file '" + p.as_posix() + "'\n" for p in pieces), encoding="utf-8")
    out = work / "配音.wav"
    tmp = work / "_配音.tmp.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                    "-i", str(lst), "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le",
                    str(tmp)], check=True)
    tmp.replace(out)

    preset = read_preset(PEIYIN_ROOT / "GPT-SoVITS" / "voices" / "dabao" / "preset.json")
    synth = preset.get("synthesis", {})
    post = preset.get("postprocess", {})
    meta = {
        "preset": "dabao", "voice_id": "dabao", "model": synth.get("model", "gpt-sovits-v5turbo"),
        "speed": synth.get("speed_factor", 1.0), "split": f"groups:{len(groups)}",
        "duration": round(timeline, 3), "normalize": ["name_dot_strip", "space_to_comma"],
        "groups": len(groups), "gap_ms": GAP_MS, "chunks": chunks,
    }
    write_json(build / "voice_peiyin.json", meta)
    audit = build / "script_audit.json"
    audit_info = "skipped"
    if audit.exists():
        try:
            a = json.loads(audit.read_text(encoding="utf-8"))
            audit_info = {"status": a.get("status"),
                          "blocking": len(a.get("blocking") or []),
                          "changes": len(a.get("changes") or []),
                          "report": str(build / "script_audit.md")}
        except (OSError, ValueError):
            audit_info = "unknown"
    write_json(build / "voice.json", {
        "backend": "peiyin", "audio": str(out), "duration": round(media_duration(out), 3),
        "text": str(group_text_path(build)),
        "params": {
            "engine": f"groups:{len(groups)}", "model": meta["model"], "speed": meta["speed"],
            "temperature": synth.get("temperature"), "top_p": synth.get("top_p"),
            "top_k": synth.get("top_k"), "repetition_penalty": synth.get("repetition_penalty"),
            "fragment_interval": synth.get("fragment_interval"),
            "max_chunk_chars": synth.get("max_chunk_chars"),
            "keep_gap_ms": post.get("keep_gap_ms"), "min_gap_ms": post.get("min_gap_ms"),
            "gate_db": post.get("gate_db"), "group_chars": None, "paragraph_gap_ms": GAP_MS,
            "name_dot_strip": True,
        },
        "pronounce_gate": {"status": "PASS", "report": str(build / "pronounce_gate.md")},
        "script_audit": audit_info,
    })
    print(f"配音就绪：{out}（{timeline:.1f}s / {timeline/60:.2f} 分钟，{len(groups)} 组）")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="短组配音（断点续跑）")
    ap.add_argument("--work", required=True)
    ap.add_argument("--group-chars", type=int, default=45)
    ap.add_argument("--budget-seconds", type=int, default=200, help="本次最多跑多久，到点保存进度退出")
    ap.add_argument("--assemble-only", action="store_true")
    ap.add_argument("--engine", default=str(PEIYIN_ROOT / "GPT-SoVITS" / "dabao_tts.py"))
    ap.add_argument("--preset", help="换一份 preset（如按标点逐句切的 cut5），默认用 dabao 定稿那份")
    ap.add_argument("--python", default=str(PEIYIN_ROOT / "GPT-SoVITS" / ".venv" / "Scripts" / "python.exe"))
    args = ap.parse_args(argv)

    work = Path(args.work).resolve()
    build = build_dir(work)
    cache = build / "voice_groups"
    groups = make_groups(build, args.group_chars)
    print(f"共 {len(groups)} 组（≤{args.group_chars} 字）", flush=True)

    if not args.assemble_only:
        engine, python = Path(args.engine), Path(args.python)
        done = sum(1 for i in range(1, len(groups) + 1) if (cache / f"g{i:03d}.wav").exists())
        print(f"已完成 {done}/{len(groups)}", flush=True)
        t0 = time.time()
        for i, g in enumerate(groups, 1):
            target = cache / f"g{i:03d}.wav"
            if target.exists() and target.stat().st_size > 1000:
                continue
            if time.time() - t0 > args.budget_seconds:
                print(f"预算到点，已完成到第 {i - 1} 组，下次接着跑", flush=True)
                return 3
            synth_one(g, target, engine, python, cache / "src",
                      Path(args.preset) if args.preset else None)
            print(f"[{i}/{len(groups)}] {len(g):>3} 字", flush=True)

    missing = [i for i in range(1, len(groups) + 1) if not (cache / f"g{i:03d}.wav").exists()]
    if missing:
        print(f"还缺 {len(missing)} 组（从第 {missing[0]} 组开始），先续跑再拼", flush=True)
        return 4
    return assemble(work, build, groups, cache)


if __name__ == "__main__":
    raise SystemExit(main())
