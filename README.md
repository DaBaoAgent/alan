<!-- README-PROMO:START -->
<p align="center">
  <img src="assets/readme/hero.webp" alt="ALAN 艾伦：电影解说全流程工作台" width="100%" />
  <img src="assets/readme/workflow.webp" alt="ALAN 工作流：选片、写稿、配音、出片" width="100%" />
  <img src="assets/readme/beginner.webp" alt="ALAN 新手上手：选片、写稿、成片" width="100%" />
</p>
<!-- README-PROMO:END -->

# ALAN 艾伦 — 电影解说全流程工作台

现行管线：**十三步，唯一入口 `pipeline.py`**。画面全部由定妆图 + 场景锚点派生的静帧，用亚像素运镜做成 24fps 成片；**不读原片、不剪原片、不逐镜复刻**。

> 旧的原片剪辑链路（EDL / ffmpeg-skill / fengmian）已于 2026-11-25 停用并清理；历史见 git 与 `docs\管线清理与优化-2026-11-25.md`。

## 一条片的十三步

```
口播稿 → 配音 → 分镜表 → 定妆 → 锚点图 → 关键帧 → 审查 → 音效 → 渲染运镜 → 成片 → 交付 → 封面 → 发布信息
```

段边界唯一真源：`films\<片名>\build\story_segments.json`。它由 `pipeline.py segments` 从 `build\segment_plan.json`（每段起始句号）＋ `voice_peiyin.json` 的实测时码生成；`compose` / `film` 强制读它。

## 入口

在 `D:\@kaifa\Alan` 下：

```powershell
python pipeline.py doctor     --film <片名> [--disk]
python pipeline.py script     --film <片名>
python pipeline.py voice      --film <片名> [--rebuild]
python pipeline.py segments   --film <片名> [--init | --names ... --starts ...]
python pipeline.py storyboard --film <片名> --segment <段id>
python pipeline.py cast       --film <片名> --project <段>
python pipeline.py anchors    --film <片名> --project <段>
python pipeline.py keys       --film <片名> --project <段> [--ids S01 S02] [--force]
python pipeline.py review     --project <段>
python pipeline.py beauty     --film <片名> [--warn]
python pipeline.py share-refs --film <片名>
python pipeline.py sfx        --film <片名>
python pipeline.py motion     --project <段>
python pipeline.py compose    --film <片名> --project <段>
python pipeline.py film       --film <片名> [--dry-run] [--legacy] [--skip-qc]
python pipeline.py deliver    --film <片名> [--dry-run]
python pipeline.py loudness   --file <成片.mp4>
python pipeline.py clean      --film <片名> [--dry-run] [--projects] | --all
python pipeline.py cover      --film <片名> [--title ...] [--check | --resize <4x3源图> <3x4源图>]
python pipeline.py publish    --film <片名> --title "..." --tags "#..." [--check]
python pipeline.py cloud      --film <片名> --stages motion [--note ...] | --list
```

配音引擎在管线外（GPT-SoVITS，`D:\@kaifa\PeiYin`）；出图走本机 ComfyUI（`COMFY_URL`，默认 8288）；运镜、字幕、质感、合成、音效都在本仓库。

## 目录

```
D:\@kaifa\Alan\
├─ pipeline.py            唯一入口
├─ films\<片名>\          口播稿_定稿.txt / 配音.wav / build（voice_peiyin、segment_plan、story_segments、voice_groups）
├─ tupian\                引擎：scripts + projects + assets + remotion + refs
│  ├─ refs\<片名>\        cast_spec.json（定妆） scene_spec.json（锚点）
│  └─ projects\<段>\      content.json / shots.json / cast / scenes / keys / out
├─ out\<片名>\            成片 + 4:3/3:4 封面 + 发布信息.txt
└─ docs\                  封面规范、清理与优化记录、发布记录
```

## 关键门禁

- **稿件**：`script` 跑重复词/同义赘述/错词/多音字门禁，硬项不过不许合成。
- **配音**：≤45 字短组，逐组 FunASR 两字级验收，漏读=0 才出片；合成后按时码逐句复核。
- **关键帧**：`keys --batch 6`，每 6 张出完立刻 review；`refs=0` 直接 `[REF_MISS]` 拒出。
- **音效/响度**：`sfx --film` 铺环境床 + 实录 foley；`film` 拼完自动 `loudnorm`，真峰 > −1.0 dBTP 失败。
- **字幕**：一次一行，微软雅黑 68px 单行贴底，文本内不带标点。
- **交付**：`deliver` 检查成片 + 4:3/3:4 封面 + `发布信息.txt`，缺一失败。

## 文档

- `SKILL.md`：十三步契约、门禁、固定参数（最权威）。
- `tupian\SKILL.md`：引擎细节与历年踩坑。
- `docs\封面规范-2026-11-25.md`：封面海报规范与提示词模板。
- `docs\管线清理与优化-2026-11-25.md`：本次清理、审查与执行状态。
- `scripts\cloud\README.md`：云主机按量计费调度。
