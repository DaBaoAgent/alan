# -*- coding: utf-8 -*-
"""给 tupian 片配真实音效层：全片火车环境床 + 关键节点 foley。

床：低频车体轰鸣 + 轨缝咔哒 + 风雪；点位：笑声/尖叫/脚步/门轴/刀/砸击/玻璃/冰裂/落水。
产物：projects/<段>/sfx.wav（段内相对时间，48k 单声道），由 compose.py --sfx 混入。

    python -X utf8 scripts/sfx_build_film.py --film 18-恐怖列车 --out-root projects
"""
from __future__ import annotations

import argparse, json, wave as wavmod
from pathlib import Path

import numpy as np

SR = 48000
ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "assets" / "sfx"
RNG = np.random.default_rng(20261124)


def load(name: str) -> np.ndarray | None:
    p = LIB / name
    if not p.exists():
        return None
    import subprocess, tempfile
    tmp = Path(tempfile.gettempdir()) / "sfx_tmp.wav"
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(p),
                    "-ar", str(SR), "-ac", "1", str(tmp)], check=True)
    with wavmod.open(str(tmp), "rb") as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    return a


def trim_head(a: np.ndarray, thr=0.004) -> np.ndarray:
    idx = np.where(np.abs(a) > thr)[0]
    return a[idx[0]:] if len(idx) else a


def fade(a: np.ndarray, fin=0.02, fout=0.05) -> np.ndarray:
    nf, no = int(fin * SR), int(fout * SR)
    if len(a) > nf + no:
        a = a.copy()
        a[:nf] *= np.linspace(0, 1, nf)
        a[-no:] *= np.linspace(1, 0, no)
    return a


def norm(a: np.ndarray, peak=0.8) -> np.ndarray:
    p = float(np.abs(a).max()) or 1.0
    return a * (peak / p)


# ---------- 程序化素材 ----------
def brown(n: int) -> np.ndarray:
    x = RNG.standard_normal(n)
    b = np.cumsum(x)
    b -= np.linspace(b[0], b[-1], n)
    return b / (np.abs(b).max() + 1e-9)


def lowpass(a: np.ndarray, k: int = 24) -> np.ndarray:
    ker = np.ones(k) / k
    return np.convolve(a, ker, mode="same")


def bandpass(a: np.ndarray, lo: float, hi: float) -> np.ndarray:
    spec = np.fft.rfft(a)
    f = np.fft.rfftfreq(len(a), 1 / SR)
    spec[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(spec, len(a))


def train_bed(dur: float, snow: bool) -> np.ndarray:
    n = int(dur * SR)
    rumble = lowpass(brown(n), 40) * 0.55
    hum = 0.10 * np.sin(2 * np.pi * 48 * np.arange(n) / SR)
    body = bandpass(brown(n), 60, 420) * 0.18
    clack = np.zeros(n)
    pos, step = 0, int(SR * (0.62 + RNG.uniform(-0.04, 0.06)))
    while pos < n:
        for k, g in ((0, 0.5), (int(SR * 0.055), 0.36)):
            i = pos + k
            if i >= n:
                continue
            ln = int(SR * 0.09)
            env = np.exp(-np.linspace(0, 6, ln))
            hit = bandpass(RNG.standard_normal(ln), 900, 3800) * env * g * 0.5
            clack[i:i + ln] += hit[:max(0, min(ln, n - i))]
        pos += step
        step = int(SR * (0.62 + RNG.uniform(-0.05, 0.07)))
    clack = lowpass(clack, 3) * 0.55

    wind = np.zeros(n)
    if snow:
        w = bandpass(brown(n), 150, 1400)
        lfo = 0.55 + 0.45 * np.sin(2 * np.pi * 0.08 * np.arange(n) / SR + RNG.uniform(0, 6))
        wind = w * lfo * 0.35
    mix = rumble + hum + body + clack + wind
    return fade(norm(mix, 0.55), 0.4, 0.6)


def horn(dur=1.4) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 196 + 10 * np.sin(2 * np.pi * 4 * t) - 20 * (t / dur)
    ph = 2 * np.pi * np.cumsum(f) / SR
    a = (np.sin(ph) + 0.4 * np.sin(2 * ph) + 0.2 * np.sin(3 * ph))
    a *= np.minimum(1, t / 0.08) * np.minimum(1, (dur - t) / 0.25)
    return norm(fade(a, 0.05, 0.2), 0.55)


def knife() -> np.ndarray:
    n = int(SR * 0.32)
    a = bandpass(RNG.standard_normal(n), 2500, 9000)
    env = np.exp(-np.linspace(0, 14, n))
    return norm(a * env, 0.6)


def glass() -> np.ndarray:
    n = int(SR * 0.9)
    out = np.zeros(n)
    for _ in range(9):
        p = int(RNG.uniform(0, 0.5) * SR)
        ln = int(SR * RNG.uniform(0.02, 0.09))
        out[p:p + ln] += bandpass(RNG.standard_normal(ln), 3000, 12000) * np.exp(-np.linspace(0, 8, ln))
    tail = bandpass(RNG.standard_normal(n), 4000, 14000) * np.exp(-np.linspace(0, 5, n)) * 0.3
    return norm(out + tail, 0.6)


def ice_crack() -> np.ndarray:
    n = int(SR * 1.4)
    t = np.arange(n) / SR
    thump = np.sin(2 * np.pi * (60 - 25 * t) * t) * np.exp(-t * 3)
    a = thump * 0.7 + bandpass(RNG.standard_normal(n), 800, 6000) * np.exp(-t * 6) * 0.5
    return norm(a, 0.65)


def splash() -> np.ndarray:
    n = int(SR * 1.6)
    t = np.arange(n) / SR
    a = bandpass(RNG.standard_normal(n), 200, 3000) * np.exp(-t * 2.4)
    return norm(a, 0.6)


def thud(soft=True) -> np.ndarray:
    src = load("punch-soft.wav" if soft else "punch-hit.wav")
    return fade(trim_head(src)[: int(SR * 1.2)])


def steps(count=4, gap=0.34) -> np.ndarray:
    total = gap * count + 0.3
    a = np.zeros(int(total * SR))
    for i in range(count):
        s = trim_head(load("footstep-concrete.wav" if i % 2 == 0 else "footstep-wood-1.wav"))
        o = int(gap * i * SR)
        e = min(len(a), o + len(s))
        a[o:e] += s[:e - o] * (1 - 0.12 * i)
    return fade(a)


def laugh(kind="women") -> np.ndarray:
    name = {"women": "女人的笑声.mp3", "girl": "女孩开心的笑.mp3", "loud": "女人大声笑.mp3"}[kind]
    a = trim_head(load(name))[: int(SR * 2.4)]
    return fade(norm(a, 0.75))


def scream(kind="multi") -> np.ndarray:
    name = {"multi": "女声连续尖叫.mp3", "single": "尖叫.mp3", "male": "男人惨叫.mp3"}[kind]
    a = trim_head(load(name))[: int(SR * 2.0)]
    return fade(norm(a, 0.7))


def door_creak() -> np.ndarray:
    return fade(trim_head(load("door-creak.wav"))[: int(SR * 1.1)])


def door_close() -> np.ndarray:
    return fade(trim_head(load("door-close-1.wav"))[: int(SR * 0.9)])


def water_drop() -> np.ndarray:
    return fade(trim_head(load("water-drop.wav"))[: int(SR * 1.2)])


# ---------- 线索 -> 事件 ----------
def events_for(shot: dict) -> list[tuple[np.ndarray, float, float]]:
    """返回 (素材, 起始偏移秒, 增益)"""
    vis = (shot.get("visual") or "") + (shot.get("note") or "")
    sc = shot.get("scene") or ""
    out = []
    if any(k in vis for k in ("笑", "狂欢", "打闹", "举瓶", "哄")):
        out.append((laugh("loud" if "哄" in vis else "women"), 0.05, 0.42))
        if "打闹" in vis or "群" in vis or "很多" in vis:
            out.append((laugh("girl"), min(1.1, shot["dur"] * 0.45), 0.34))
    if any(k in vis for k in ("尖叫", "嘶叫", "惊叫", "惨叫", "哭")):
        out.append((scream("male" if "男人" in vis else "multi"), 0.1, 0.46))
    if any(k in vis for k in ("刀", "寒光", "匕首", "小刀")):
        out.append((knife(), 0.05, 0.5))
    if any(k in vis for k in ("砸", "倒地", "栽", "摔", "扑上去", "撞", "踹", "铁锹", "拍在")):
        out.append((thud(soft="踩" in vis or "滑" in vis), 0.05, 0.5))
    if any(k in vis for k in ("玻璃", "窗")):
        if "碎" in vis or "炸" in vis:
            out.append((glass(), 0.1, 0.45))
    if any(k in vis for k in ("冰", "河", "水面")):
        out.append((ice_crack(), 0.1, 0.5))
        out.append((splash(), 0.5, 0.42))
    if any(k in vis for k in ("脚步", "走廊", "跑", "追", "走过", "提灯")):
        out.append((steps(3, 0.4), 0.05, 0.3))
    if any(k in vis for k in ("拉开门", "推开", "门锁", "开门", "关门", "门轴", "弹开")):
        out.append((door_creak() if "开" in vis else door_close(), 0.05, 0.34))
    if "汽笛" in vis or "horn" in vis.lower():
        out.append((horn(), 0.1, 0.45))
    if "血腥" in vis or "血" in vis or "番茄" in vis:
        out.append((water_drop(), 0.2, 0.22))
    return out


def build_segment(shots: list[dict], t0: float, dur: float) -> np.ndarray:
    n = int((dur + 0.4) * SR)
    track = np.zeros(n, dtype=np.float32)
    # 环境床：全片有车厢/雪就铺
    if any((s.get("scene") or "").startswith("scene_") for s in shots):
        bed = train_bed(dur, snow=True)
        e = min(n, len(bed))
        track[:e] += bed[:e] * 0.45
    for s in shots:
        st = s["start"] - t0
        if st < 0 or st >= dur:
            continue
        for a, off, g in events_for(s):
            o = int((st + off) * SR)
            e = min(len(track), o + len(a))
            if e <= o:
                continue
            track[o:e] += a[:e - o] * g
    peak = float(np.abs(track).max()) if n else 0
    if peak > 0.95:
        track *= 0.95 / peak
    return track


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--film", required=True)
    ap.add_argument("--segments", default="", help="段名:起:止 用分号分隔；留空=按 projects/分镜表 自带 start/end")
    args = ap.parse_args()

    segs = []
    if args.segments:
        for part in args.segments.split(";"):
            name, t0, t1 = part.split(":")
            segs.append((name, float(t0), float(t1)))
    else:
        for p in sorted((ROOT / "projects").glob("*")):
            sj = p / "shots.json"
            if not sj.exists() or args.film.split("-")[-1] not in p.name:
                continue
            d = json.loads(sj.read_text(encoding="utf-8"))
            segs.append((p.name, 0.0, float(d["meta"]["sec"]) if "meta" in d else max(s["end"] for s in d["shots"])))

    for name, t0, t1 in segs:
        sj = ROOT / "projects" / name / "shots.json"
        if not sj.exists():
            print(f"跳过 {name}：无 shots.json")
            continue
        d = json.loads(sj.read_text(encoding="utf-8"))
        dur = t1 - t0 if args.segments else (max(s["end"] for s in d["shots"]) - min(s["start"] for s in d["shots"]))
        track = build_segment(d["shots"], t0, dur)
        dst = ROOT / "projects" / name / "sfx.wav"
        with wavmod.open(str(dst), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes((np.clip(track, -1, 1) * 32767).astype(np.int16).tobytes())
        print(f"{name} sfx {dur:.2f}s -> {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
