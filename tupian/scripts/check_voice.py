# -*- coding: utf-8 -*-
"""配音自检：逐组把音频转回来，和该组文本比对，揪出被跳读的字。

两条经验（都是实测踩出来的）：
1. 整篇 11 分钟一次性转写会丢字，误报一堆 —— 必须逐组独立转写（直接转拼接用的
   build/voice_groups/trim/gNNN.wav）。
2. faster-whisper 对叠词、生僻词（干干净净/滴溜溜/笑吟吟/醉醺醺/齁）误听多，
   FunASR 的 Paraformer-large 对中文准得多，所以默认用它；`--engine whisper` 可切回。

    D:\@kaifa\PeiYin\GPT-SoVITS\.venv\Scripts\python.exe -X utf8 ^
      scripts\edit\voice_asr_check.py --work "<片目录>"

产物：build/asr_check.json；有内容性漏读返回 2。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

CN_NUM = set("零一二三四五六七八九十百千万亿两点")
ONOMATOPOEIA = ("噗呲", "噗哧", "扑哧", "咔哒", "咔咔", "喵呜", "突突", "咕咚", "轰隆")
FUNCTION_CHARS = set("的了着就都也还又是在和跟把被给地得之其并且而或")
# 同音近音误听：右边是 ASR 常写出来的，统一成稿子里的写法
HOMOPHONE_PAIRS = [("幂幂", "秘密"), ("幂幂", "咪咪"), ("幂幂", "蜜蜜"), ("幂幂", "密密"),
                   ("玛德", "马德"), ("侯丽", "侯莉"), ("侯丽", "候丽"), ("谢特", "谢德"),
                   ("法克", "法科"), ("槽点", "草点"), ("撒旦", "萨旦")]


def norm(s: str) -> str:
    s = re.sub(r"[^\u4e00-\u9fff]", "", s)
    try:
        from opencc import OpenCC
        s = _cc().convert(s)      # ASR 偶尔吐繁体，统一成简体再比
    except Exception:
        pass
    return s


_CC = None


def _cc():
    global _CC
    if _CC is None:
        from opencc import OpenCC
        _CC = OpenCC("t2s")
    return _CC


def pinyin(s: str) -> tuple:
    from pypinyin import lazy_pinyin, Style
    # 前后鼻音不计较（ying/yin、sheng/shen）；「地」轻声读 de，和「的」同音
    ps = [p.replace("ng", "n") for p in lazy_pinyin(s, style=Style.NORMAL)]
    return tuple("de" if p == "di" else p for p in ps)


def sounds_alike(a: str, b: str) -> bool:
    """两个片段读音是否相同/极接近（用于放过人名、齁、叠词之类误听）。"""
    pa, pb = pinyin(a), pinyin(b)
    if not pa or not pb:
        return False
    if pa == pb:
        return True
    if len(pa) != len(pb):
        return False   # 音节数不同=真的吞了字，不放行
    same = sum(1 for x, y in zip(pa, pb) if x == y)
    return same / len(pa) >= 0.7


def canon(s: str) -> str:
    for a, b in HOMOPHONE_PAIRS:
        s = s.replace(b, a)
    return s


def is_noise(span: str) -> bool:
    if any(w in span for w in ONOMATOPOEIA):
        return True
    if all(ch in FUNCTION_CHARS for ch in span):
        return True
    return all(ch in CN_NUM for ch in span)


def build_engine(name: str):
    if name == "whisper":
        from faster_whisper import WhisperModel
        m = WhisperModel("medium", device="cpu", compute_type="int8", cpu_threads=8)

        def run(path: Path) -> str:
            segs, _ = m.transcribe(str(path), language="zh", beam_size=5,
                                   vad_filter=False, condition_on_previous_text=False)
            return "".join(s.text for s in segs)
        return run

    import logging
    logging.disable(logging.INFO)
    from funasr import AutoModel
    m = AutoModel(model="paraformer-zh", vad_model="fsmn-vad", punc_model="ct-punc",
                  disable_update=True, device="cpu")

    def run(path: Path) -> str:
        return m.generate(input=str(path), batch_size_s=1)[0]["text"]
    return run


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="配音逐组 ASR 自检")
    ap.add_argument("--work", required=True)
    ap.add_argument("--engine", default="funasr", choices=["funasr", "whisper"])
    ap.add_argument("--min-span", type=int, default=3)
    ap.add_argument("--only", help="只查这几组，逗号分隔，如 33,45,109")
    ap.add_argument("--budget-seconds", type=int, default=280)
    ap.add_argument("--out")
    args = ap.parse_args(argv)

    work = Path(args.work).resolve()
    meta_path = work / "build" / "voice_peiyin.json"
    chunks = json.loads(meta_path.read_text(encoding="utf-8"))["chunks"]
    trim_dir = work / "build" / "voice_groups" / "trim"
    target = {int(x) for x in args.only.split(",")} if args.only else {c["index"] for c in chunks}
    out = Path(args.out) if args.out else work / "build" / "asr_check.json"

    run = build_engine(args.engine)
    try:
        done = {c["chunk"]: c for c in json.loads(out.read_text(encoding="utf-8"))["checked"]}
    except Exception:
        done = {}

    t0 = time.time()
    for c in chunks:
        idx = c["index"]
        if idx not in target or idx in done:
            continue
        if time.time() - t0 > args.budget_seconds:
            break
        wav = trim_dir / f"g{idx:03d}.wav"
        if not wav.exists():
            wav = work / "build" / "voice_groups" / f"g{idx:03d}.wav"
        heard = canon(norm(run(wav)))
        want = canon(norm(c["spoken"]))
        missing, noise = [], []
        for tag, i1, i2, j1, j2 in SequenceMatcher(None, want, heard, autojunk=False).get_opcodes():
            if tag in ("equal", "insert"):
                continue
            span = want[i1:i2]
            if len(span) < args.min_span:
                continue
            heard_span = heard[j1:j2]
            if is_noise(span) or sounds_alike(span, heard_span):
                noise.append(span)     # 读音一样/拟声词：ASR 听错，不算漏读
                continue
            missing.append(span)
        done[idx] = {
            "chunk": idx,
            "ratio": round(SequenceMatcher(None, want, heard).ratio(), 3),
            "want": want, "heard": heard,
            "missing": missing, "noise": noise,
        }
        flag = ("漏 " + "、".join(done[idx]["missing"])) if done[idx]["missing"] else "ok"
        print(f"[{idx}/{len(chunks)}] {done[idx]['ratio']:.2f} {flag}", flush=True)

    checked = [done[k] for k in sorted(done)]
    bad = [c for c in checked if c["missing"]]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"mode": "per_chunk", "engine": args.engine,
                               "checked": checked, "missing_chunks": [c["chunk"] for c in bad]},
                              ensure_ascii=False, indent=2), encoding="utf-8")

    left = [c["index"] for c in chunks if c["index"] not in done]
    if left:
        print(f"未查完，还差 {len(left)} 组（从第 {left[0]} 组起）", flush=True)
        return 3
    print(f"逐组自检完成：{len(checked)} 组，有内容漏读 {len(bad)} 组", flush=True)
    for c in bad:
        print(f"  [{c['chunk']}] 漏：{'、'.join(c['missing'])}\n      稿：{c['want']}\n      听：{c['heard']}",
              flush=True)
    return 2 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
