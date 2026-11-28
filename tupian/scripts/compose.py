# -*- coding: utf-8 -*-
"""把 Remotion 的无声片段 + 配音 + 字幕 + 老片质感合成最终成片。

用法：
  python scripts/compose.py --project 09_片头第一大段 --to 37.15
"""
import argparse, json, os, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALAN = ROOT.parent


def ffmpeg_bin() -> str:
    """优先 PATH；崩溃重启后 PATH 可能丢 ffmpeg，退到 WinGet full build。"""
    cand = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if cand:
        return cand
    base = Path(r"C:\Users\Administrator\AppData\Local\Microsoft\WinGet\Packages")
    for p in base.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe"):
        return str(p)
    return "ffmpeg"

ASS_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,Microsoft YaHei,68,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,2,0,2,90,90,64,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ts(sec: float) -> str:
    h = int(sec // 3600); m = int(sec % 3600 // 60); s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


PUNCT = "，。！？、；：,.!?;:…—-·「」『』“”‘’（）()《》〈〉 "
MAX_CHARS = 24


def clean(text: str) -> str:
    for ch in PUNCT:
        text = text.replace(ch, "")
    return re.sub(r"\s+", "", text)


def split_sentences(text: str):
    """按标点断句，返回去掉标点的纯文字句子。"""
    parts = [clean(p) for p in re.split(r"[，。！？、；：,.!?;:…]+", text)]
    out = []
    for p in parts:
        while len(p) > MAX_CHARS:          # 超长句再等分，保证单行不出框
            out.append(p[:MAX_CHARS]); p = p[MAX_CHARS:]
        if p:
            out.append(p)
    return out


def build_ass(film: str, t0: float, t1: float, dest: Path):
    data = json.loads((ALAN / "films" / film / "build" / "voice_peiyin.json").read_text(encoding="utf-8"))
    ev = []
    for ch in data["chunks"]:
        st, en = float(ch["start"]), float(ch["start"]) + float(ch["duration"])
        if en <= t0 or st >= t1:
            continue
        st, en = max(st, t0), min(en, t1)
        sents = split_sentences(ch["text"])
        if not sents:
            continue
        total_chars = sum(len(s) for s in sents) or 1
        cur = st
        for s in sents:
            dur = (en - st) * len(s) / total_chars
            ev.append(f"Dialogue: 0,{ts(cur - t0)},{ts(min(en, cur + dur) - t0)},Main,,0,0,0,,{s}")
            cur += dur
    dest.write_text(ASS_HEAD + "\n".join(ev) + "\n", encoding="utf-8")
    return len(ev)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="09_片头第一大段")
    ap.add_argument("--film", default="09-保龄球馆尖叫女郎")
    ap.add_argument("--to", type=float, required=True)
    ap.add_argument("--from", dest="t0", type=float, default=0.0, help="配音/时间轴起点（秒），分段合成时填段首")
    ap.add_argument("--grain", type=int, default=24)
    ap.add_argument("--crf", type=int, default=22)
    ap.add_argument("--no-scratches", action="store_true", default=True)
    ap.add_argument("--scratches", action="store_true", help="开启竖条划痕（默认关）")
    ap.add_argument("--no-halation", action="store_true")
    ap.add_argument("--no-flicker", action="store_true")
    ap.add_argument("--weave", type=int, default=4, help="片门抖动幅度 px")
    ap.add_argument("--no-wear", action="store_true", help="关闭边缘磨损")
    ap.add_argument("--wear-op", type=float, default=0.85, help="边缘磨损叠加不透明度")
    ap.add_argument("--wear-png", default=str(ROOT / "assets" / "film_wear.png"))
    ap.add_argument("--bgm", default=str(ROOT / "assets" / "bgm" / "铅黄 悲伤 Spirit_of_the_Dead.mp3"))
    ap.add_argument("--bgm-vol", type=float, default=0.22)
    ap.add_argument("--sfx", default="", help="音效轨 wav，默认 <段>/sfx.wav，存在即混入")
    ap.add_argument("--sfx-vol", type=float, default=0.55)
    ap.add_argument("--no-subs", action="store_true")
    ap.add_argument("--suffix", default="",
                    help="版本后缀，如 _douyin：读 {项目}_silent{suffix}.mp4，写 {项目}_1080p24{suffix}.mp4")
    a = ap.parse_args()

    proj = ROOT / "projects" / a.project
    silent = proj / "out" / f"{a.project}_silent{a.suffix}.mp4"
    voice = ALAN / "films" / a.film / "配音.wav"
    if not silent.exists():
        sys.exit(f"缺少无声片段: {silent}（先跑 render_motion.py）")
    if not voice.exists():
        sys.exit(f"缺少配音: {voice}")

    ass = proj / "out" / "subs.ass"
    n = build_ass(a.film, a.t0, a.to, ass)
    print(f"字幕 {n} 条")
    seg = a.to - a.t0

    vf = [
        # gate weave：裁边再放大回去，x/y 做缓慢随机位移（放映机片门抖动）
        f"crop=iw-{a.weave*2}:ih-{a.weave*2}:x={a.weave}+{a.weave}*sin(n/7)+{a.weave*0.3:.1f}*sin(n/2.3)"
        f":y={a.weave}+{a.weave}*cos(n/9)+{a.weave*0.3:.1f}*cos(n/3.1)",
        "scale=1920:1080:flags=lanczos",
        "rgbashift=rh=1:bh=-1",
        "vignette=PI/5",
        "noise=alls=%d:allf=t+u" % a.grain,
        "noise=alls=5:allf=t",             # 逐帧浮尘（动态雪花）
    ]
    # 字幕挪到最后一步叠加，避免边缘磨损的碎屑压在字上
    subs_tail = "" if a.no_subs else "subtitles=subs.ass"

    if a.scratches:
        vf.append("noise=alls=6:allf=t")

    # 老胶片短划痕（默认关）：K 条短竖线，位置/长度/亮度/出现周期全部伪随机
    K = 9

    def hsh(slot, k):
        return f"mod(sin(({slot})*12.9898+{k}*78.233)*43758.5453,1)"

    terms = []
    for k in range(K):
        life = 3 + (k * 7) % 5                       # 每条只活 3–7 帧
        slot = f"floor(N/{life})"
        hx, hy = hsh(slot, k * 5 + 1), hsh(slot, k * 5 + 2)
        hl, hw = hsh(slot, k * 5 + 3), hsh(slot, k * 5 + 4)
        ha, hb = hsh(slot, k * 5 + 5), hsh(slot, k * 5 + 6)
        x = f"(40+{hx}*1840)"
        y = f"({hy}*820)"
        ln = f"(110+{hl}*430)"                       # 划痕只占屏高 10%–50%
        wd = f"(0.8+{hw}*1.0)"
        inten = f"(110+{hb}*90)"
        terms.append(
            f"if(lt(abs(X-{x}),({wd})/2)*gte(Y,{y})*lt(Y,{y}+({ln}))*gt({ha},0.35),{inten},0)"
        )
    lum = terms[0]
    for t in terms[1:]:
        lum = f"max({lum},{t})"
    SCRATCH = (
        "color=c=black:s=1920x1080:r=24,format=gray,"
        f"geq=lum='{lum}'[scr];"
        "[v0][scr]blend=all_mode=screen:all_opacity=0.32[v1]"
    )

    # 高光光晕（halation）：模糊高光以 screen 叠回，模拟胶片乳剂层散射
    HALATION = (
        "[v1]split=2[va][vb];[vb]gblur=sigma=14,eq=brightness=0.06[hb];"
        "[va][hb]blend=all_mode=screen:all_opacity=0.18[v2]"
    )
    # 放映机闪烁（flicker）：16×16 灰度逐帧亮度，multiply 叠回，±4% 泵动
    FLICKER = (
        "color=c=gray:s=16x16:r=24,format=gray,"
        "geq=lum='246+7*sin(N*13.7)+3*sin(N*2.9)',"
        "scale=1920:1080:flags=bilinear[vf];"
        "[v2][vf]blend=all_mode=multiply[v3]"
    )

    af = "[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[vo]"
    bgm = Path(a.bgm)
    use_bgm = bgm.exists() and a.bgm_vol > 0
    sfx = Path(a.sfx) if a.sfx else (proj / "sfx.wav")
    use_sfx = sfx.exists() and a.sfx_vol > 0
    wear_png = Path(a.wear_png)
    use_wear = wear_png.exists() and not a.no_wear

    inputs = [ffmpeg_bin(), "-y", "-i", str(silent), "-ss", f"{a.t0:.3f}", "-t", f"{seg:.3f}", "-i", str(voice)]
    wi = bi = si = None
    nxt = 2
    if use_wear:
        wi = nxt; nxt += 1
        inputs += ["-loop", "1", "-framerate", "24", "-i", str(wear_png)]
    if use_bgm:
        bi = nxt; nxt += 1
        inputs += ["-stream_loop", "-1", "-i", str(bgm)]
    if use_sfx:
        si = nxt; nxt += 1
        inputs += ["-i", str(sfx)]

    labels, tail = ["[vo]"], f"loudnorm=I=-14:TP=-2.0:LRA=11,volume=0.6dB,alimiter=limit=0.80:level=false[a]"
    if use_bgm:
        fade_out = max(0.0, seg - 2.0)
        af += (f";[{bi}:a]atrim=0:{seg:.3f},asetpts=N/SR/TB,volume={a.bgm_vol},"
               f"afade=t=in:d=1.5,afade=t=out:st={fade_out:.2f}:d=2,aresample=48000[bg]")
        labels.append("[bg]")
        print(f"BGM: {bgm.name} vol={a.bgm_vol}")
    if use_sfx:
        af += (f";[{si}:a]atrim=0:{seg:.3f},asetpts=N/SR/TB,volume={a.sfx_vol},"
               f"afade=t=in:d=0.3,afade=t=out:st={max(0.0, seg - 0.6):.2f}:d=0.6,aresample=48000[sx]")
        labels.append("[sx]")
        print(f"SFX: {sfx.name} vol={a.sfx_vol}")
    if len(labels) > 1:
        af += (f";{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,{tail}")
    else:
        af += ";" + tail

    vchain = "[0:v]" + ",".join(vf) + "[v0]"
    cur = "[v0]"
    if use_wear:
        # 边缘磨损：静态纹理跟着片门抖动同步位移，透明度可调
        drift_x = f"{a.weave}*sin(t*24/7)+{a.weave * 0.3:.1f}*sin(t*24/2.3)"
        drift_y = f"{a.weave}*cos(t*24/9)+{a.weave * 0.3:.1f}*cos(t*24/3.1)"
        vchain += (f";[{wi}:v]format=rgba,scale=1920:1080,colorchannelmixer=aa={a.wear_op}[wr];"
                   f"{cur}[wr]overlay=x='{drift_x}':y='{drift_y}':format=auto:shortest=1[vw]")
        cur = "[vw]"
        print(f"边缘磨损: {wear_png.name} op={a.wear_op}")
    if a.scratches:
        vchain += ";" + SCRATCH          # 吃 cur，产 [v1]
        cur = "[v1]"
    if not a.no_halation:
        vchain += (f";{cur}split=2[va][vb];[vb]gblur=sigma=14,eq=brightness=0.06[hb];"
                   "[va][hb]blend=all_mode=screen:all_opacity=0.18[vha]")
        cur = "[vha]"
    if not a.no_flicker:
        vchain += (";color=c=gray:s=16x16:r=24,format=gray,"
                   "geq=lum='246+7*sin(N*13.7)+3*sin(N*2.9)',"
                   "scale=1920:1080:flags=bilinear[vfl];"
                   f"{cur}[vfl]blend=all_mode=multiply[vfk]")
        cur = "[vfk]"
    if subs_tail:
        vchain += f";{cur}scale=1920:1080,{subs_tail}[vsub]"
        cur = "[vsub]"
    vlabel = cur

    cmd = inputs + ["-filter_complex",
                    vchain + ";" + af,
                    "-map", vlabel, "-map", "[a]", "-r", "24", "-c:v", "libx264", "-crf", str(a.crf),
                    "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    "-t", f"{seg:.3f}",
                    f"{a.project}_1080p24{a.suffix}.mp4"]
    print(" ".join(cmd))
    rc = subprocess.call(cmd, cwd=str(proj / "out"))
    if rc != 0:
        sys.exit(f"ffmpeg 失败 rc={rc}")
    print("OK ->", proj / "out" / f"{a.project}_1080p24{a.suffix}.mp4")


if __name__ == "__main__":
    main()
