# tupian · 静帧电影化引擎

> 根 `pipeline.py` 的引擎层：出图（本机 ComfyUI）/ 运镜（Remotion）/ 合成 / 音效 / 审查。
> **这里没有第二个入口**；片级流程、门禁与命令一律走根 `D:\@kaifa\Alan\SKILL.md`。

## 目录

```
tupian/
├─ scripts/                引擎脚本（由根 pipeline 调用）
│  ├─ shots_from_voice.py  配音时码 → shots.json + 分镜表.md
│  ├─ gen_cast.py          定妆 cast / 锚点 scenes
│  ├─ gen_keys.py          关键帧（默认 --batch 6 --review，refs=0 报 [REF_MISS]）
│  ├─ review_sheet.py      接触表 + 审查.md + review.json
│  ├─ render_motion.py     Remotion 亚像素运镜 → *_silent.mp4
│  ├─ compose.py           配音 + 字幕 + 颗粒 + BGM + sfx
│  ├─ sfx_build_film.py    按 story_segments 铺环境床 + 实录 foley
│  ├─ censor_cleavage.py   抖音打码键帧（附属工具）
│  └─ make_film_wear.py    边缘磨损纹理生成
├─ projects/<段>/          content.json / shots.json / cast / scenes / keys / out
├─ refs/<片名>/            cast_spec.json / scene_spec.json
├─ assets/                 bgm / sfx / film_wear.png
├─ remotion/               Remotion 工程（node_modules 已装）
└─ build/                  full_run.py / content_src*.py / 打码框位表
```

## 输入契约

| 输入 | 说明 |
|---|---|
| `films/<片>/build/voice_peiyin.json` | 唯一时间轴来源（chunk 级 start/duration） |
| `films/<片>/口播稿_定稿.txt` | 分镜内容与台词依据 |
| `films/<片>/配音.wav` | 合成时直接挂，不重切 |
| `projects/<段>/content.json` | 人写分镜（景别/运镜/角色/场景/中文画面/英文 prompt/音效） |
| `cast/*.png`、`scenes/*.png` | 关键帧以锚点为 `image_1` 编辑派生，不纯文生图 |

## 常用引擎命令（调试用）

```powershell
# 在 D:\@kaifa\Alan\tupian 下
python scripts\shots_from_voice.py --film "18-恐怖列车" --project "18_片头第一大段" --from 0 --to 61.648
python scripts\gen_cast.py --film "18-恐怖列车" --project "18_片头第一大段" --only cast
python scripts\gen_keys.py --film "18-恐怖列车" --project "18_片头第一大段" --batch 6 --review
python scripts\render_motion.py --project "18_片头第一大段" --dry-run
python scripts\render_motion.py --project "18_片头第一大段" --concurrency 2
python scripts\compose.py --film "18-恐怖列车" --project "18_片头第一大段" --from 0 --to 61.648 --grain 24 --crf 25 --wear-op 0.72
```

- `render_motion.py` 每段把 keys 复制到 `remotion\public\keys\<project>\`，渲染成功即删该段缓存；`--dry-run` 只生成 `segment.json` 并打印。
- 出图服务 `COMFY_URL` 默认 `http://127.0.0.1:8288`；健康基线 120–190 s/张（带 2 张参考图），>300 s 只重启 ComfyUI 进程。
- 旧入口（`tupian\pipeline.py`、`segments.json`、`sfx_build.py`/`sfx_remux.py`）已清除，不再使用。

## 文档

- 根 `..\SKILL.md`：十三步契约、门禁、固定参数。
- `SKILL.md`：引擎细节与历年踩坑（提示词红线、分镜七项、质感链、配音返工）。
- `..\docs\封面规范-2026-11-25.md`：封面海报规范。
