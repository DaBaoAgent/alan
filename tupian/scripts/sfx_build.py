"""Real-recording foley only: bath water, laughter, footsteps, screams, body falls.
Few, key moments only. Sources: assets/sfx (project-local library).
"""
import json, os, re, wave as wavmod, numpy as np, subprocess, tempfile

SR = 48000
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "assets", "sfx")
PROJ = os.path.join(ROOT, "projects")
OUT = os.path.join(PROJ, "_全片", "sfx_real")
FF = os.environ.get("FFMPEG") or "ffmpeg"

SEGS = [("09_片头第一大段", 0.0, 37.15), ("10_第二大段", 37.15, 129.73), ("11_第三大段", 129.73, 230.32),
        ("12_第四大段", 230.32, 329.60), ("13_第五大段", 329.60, 433.26), ("14_第六大段", 433.26, 529.72),
        ("15_第七大段", 529.72, 641.34)]

def load_any(p):
    tmp = os.path.join(tempfile.gettempdir(), "sfx_resample.wav")
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-i", p, "-ar", str(SR), "-ac", "1", tmp], check=True)
    with wavmod.open(tmp, "rb") as w:
        n = w.getnframes()
        a = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768
    return a

CACHE = {}
def get(name):
    if name in CACHE:
        return CACHE[name]
    for p in (os.path.join(LIB, name),):
        if os.path.exists(p):
            a = load_any(p)
            CACHE[name] = a
            return a
    raise FileNotFoundError(name)

def trim_head(a, thr=0.006):
    idx = np.where(np.abs(a) > thr)[0]
    return a[idx[0]:] if len(idx) else a

def fade(a, fin=0.025, fout=0.04):
    nf, no = int(fin * SR), int(fout * SR)
    if len(a) > nf + no:
        a[:nf] *= np.linspace(0, 1, nf)
        a[-no:] *= np.linspace(1, 0, no)
    return a

def step_run(gap_s=0.34, count=4):
    a = np.zeros(int(SR * (gap_s * count + 0.3)), dtype=np.float32)
    for i in range(count):
        s = trim_head(get("footstep-concrete.wav" if i % 2 == 0 else "footstep-wood-1.wav"))
        o = int(SR * i * gap_s)
        e = min(len(a), o + len(s))
        a[o:e] += s[:e - o] * (1.0 - 0.12 * i)
    return fade(a)

def water_bed(dur):
    """tile a real water recording into a bathroom water bed, crossfaded"""
    name = "划水声.mp3" if os.path.exists(os.path.join(LIB, "划水声.mp3")) else "水冒泡声.mp3"
    src = trim_head(get(name))
    seg = src[:int(SR * 2.0)].copy()
    if len(seg) < int(0.3 * SR):
        seg = np.tile(seg, 4)
    total = int(dur * SR)
    out = np.zeros(total, dtype=np.float32)
    xf = int(0.25 * SR)
    pos = 0
    while pos < total:
        avail = total - pos
        buf = seg[:max(1, min(len(seg), avail))]
        out[pos:pos + len(buf)] += buf
        pos += max(1, len(seg) - xf)
    return fade(out, 0.08, 0.2)

def one(name, maxlen=2.0):
    a = trim_head(get(name))[:int(maxlen * SR)]
    return fade(a) if len(a) > int(0.05 * SR) else None

def laugh(which="women"):
    a = one({"women": "女人的笑声.mp3", "girl": "女孩开心的笑.mp3", "loud": "女人大声笑.mp3"}[which], 2.0)
    if a is not None:
        pk = max(1e-6, float(abs(a).max()))
        if pk < 0.75:
            a = a * (0.75 / pk)
    return a

def scream(which="multi"):
    return one({"multi": "女声连续尖叫.mp3", "single": "尖叫.mp3", "male": "男人惨叫.mp3"}[which], 2.0)

def fall(hard=False):
    return one("punch-hit.wav" if hard else "punch-soft.wav", 1.6)

def pick(shot):
    """returns list of (buffer, gain) for a shot based on its cue"""
    cue = (shot.get("sfx") or "")
    items = []
    is_bath = any(k in cue for k in ("水声", "水花", "瓷砖", "浴室")) or any(k in (shot.get("visual") or "") for k in ("浴室", "花洒", "淋浴"))
    if is_bath:
        items.append(("WATER", 0.34))
    if "笑" in cue:
        items.append((("LAUGH", laugh("loud" if is_bath else ("loud" if "哄笑" in cue or "大声" in cue else "women"))), 0.40 if is_bath else 0.34))
    if any(k in cue for k in ("尖叫", "惨叫", "嘶叫", "惊叫", "哭嚎", "尖叫余音")):
        items.append((scream("male" if "男人" in cue else "multi"), 0.30))
    if any(k in cue for k in ("倒地", "放倒", "摔", "扑通", "滚落", "身体压", "脑袋往", "落地闷响")):
        items.append((fall("砸" in cue), 0.36))
    if any(k in cue for k in ("脚步", "奔跑", "赤脚", "拖步", "鞋底")):
        items.append((step_run(), 0.30))
    return items

os.makedirs(OUT, exist_ok=True)
report = []
for seg, t0, t1 in SEGS:
    shots = json.load(open(os.path.join(PROJ, seg, "shots.json"), encoding="utf-8"))["shots"]
    dur = t1 - t0
    track = np.zeros(int(dur * SR) + SR, dtype=np.float32)
    n = 0
    for s in shots:
        cue = (s.get("sfx") or "").strip()
        if not cue:
            continue
        st = s["start"] - t0
        if st < 0 or st >= dur:
            continue
        items = pick(s)
        if not items:
            continue
        offset = 0.0
        has_water = any(isinstance(x, str) and x == "WATER" for x, _ in items)
        for it, gain in items:
            is_water = isinstance(it, str) and it == "WATER"
            if is_water:
                a = water_bed(min(3.6, max(2.0, s["dur"])))
            elif isinstance(it, tuple) and it[0] == "LAUGH":
                a = it[1]
                if has_water and s["dur"] > 2.6:
                    offset = 1.85
            elif isinstance(it, np.ndarray):
                a = it
            elif isinstance(it, tuple):
                a = it[0]
            else:
                a = it
            if a is None:
                continue
            o = int((st + offset) * SR)
            e = min(len(track), o + len(a))
            if e <= o:
                continue
            track[o:e] += a[:e - o] * gain
            if not is_water:
                offset = 0.0
            n += 1
        report.append((seg, s["id"], cue, len(items)))
    peak = float(np.max(np.abs(track))) if len(track) else 0
    if peak > 0.98:
        track *= 0.98 / peak
    p = os.path.join(OUT, seg + "_sfx.wav")
    with wavmod.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(track, -1, 1) * 32767).astype(np.int16).tobytes())
    print(seg, "events", n, "peak", round(peak, 3))

print("total shots with sfx", len(report))
for r in report[:60]:
    print(r)



