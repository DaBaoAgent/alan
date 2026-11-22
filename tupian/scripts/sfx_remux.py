"""Mix per-segment foley stems into finished segment mp4 (video stream copied)."""
import subprocess, os, sys

FF = os.environ.get("FFMPEG") or "ffmpeg"


def _probe(ff):
    ext = ".exe" if ff.lower().endswith(".exe") else ""
    d = os.path.dirname(ff)
    cand = os.path.join(d, "ffprobe" + ext) if d else "ffprobe" + ext
    return cand if os.path.exists(cand) else "ffprobe"


FP = _probe(FF)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.join(ROOT, "projects")
SFX = os.path.join(PROJ, "_全片", "sfx_real")

SEGS = ["09_片头第一大段", "10_第二大段", "11_第三大段", "12_第四大段",
        "13_第五大段", "14_第六大段", "15_第七大段"]

SUFFIX = ""
if "--suffix" in sys.argv:
    SUFFIX = sys.argv[sys.argv.index("--suffix") + 1]

def dur(p):
    return float(subprocess.run([FP, "-v", "error", "-show_entries", "format=duration",
                                 "-of", "default=nw=1:nk=1", p], capture_output=True, text=True).stdout.strip())

for seg in SEGS:
    src = os.path.join(PROJ, seg, "out", f"{seg}_1080p24{SUFFIX}.mp4")
    stem = os.path.join(SFX, f"{seg}_sfx.wav")
    dst = os.path.join(PROJ, seg, "out", f"{seg}_1080p24{SUFFIX}_sfx.mp4")
    if not (os.path.exists(src) and os.path.exists(stem)):
        print("SKIP", seg, os.path.exists(src), os.path.exists(stem))
        continue
    fc = ("[1:a]volume=0.90,highpass=f=40,lowpass=f=12000[s];"
          "[0:a][s]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.94[a]")
    cmd = [FF, "-y", "-hide_banner", "-loglevel", "error", "-i", src, "-i", stem,
           "-filter_complex", fc, "-map", "0:v", "-map", "[a]",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-movflags", "+faststart", "-shortest", dst]
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(seg, "rc", r.returncode, round(dur(dst), 3) if r.returncode == 0 else r.stderr[-300:])
