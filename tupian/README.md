# tupian · 静帧电影化管线

> 一条**口播稿**进，一部 **10 分钟 1080p24 成片 + 两张封面 + 一份可校验发布信息** 出。
> 画面全部 AI 原创：关键帧 + 亚像素运镜 + 胶片质感，不搬原片、不还原演员。

<p align="center">
  <img src="docs/preview.jpg" alt="tupian 出片示例：保龄球馆尖叫女郎 封面" width="860">
</p>

<p align="center">
  <img alt="platform" src="https://img.shields.io/badge/platform-Windows-0078D6?logo=windows&logoColor=white">
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="node" src="https://img.shields.io/badge/node-18%2B-339933?logo=node.js&logoColor=white">
  <img alt="ffmpeg" src="https://img.shields.io/badge/ffmpeg-9.x-2E2E2E?logo=ffmpeg&logoColor=white">
  <img alt="output" src="https://img.shields.io/badge/output-1920x1080%2F24fps-8A2BE2">
  <img alt="pipeline" src="https://img.shields.io/badge/pipeline-self--contained-brightgreen">
  <img alt="license" src="https://img.shields.io/badge/license-private-lightgrey">
</p>

---

## 目录

- [为什么是"静帧 + 运镜"](#为什么是静帧--运镜)
- [管线一览](#管线一览)
- [特性](#特性)
- [快速开始](#快速开始)
- [环境要求](#环境要求)
- [命令参考](#命令参考)
- [目录结构](#目录结构)
- [延伸文档](#延伸文档)
- [成片规格](#成片规格)
- [交付目录](#交付目录)
- [质量控制清单](#质量控制清单)
- [已知坑（节选）](#已知坑节选)
- [第三方与致谢](#第三方与致谢)
- [Roadmap](#roadmap)
- [License](#license)

## 为什么是"静帧 + 运镜"

12 GB 显存的卡上，逐镜图生视频出 10 分钟片要按天算。这条管线把画面拆成 **关键帧（ComfyUI / Qwen-Image 2.1）+ Remotion 亚像素运镜 + ffmpeg 胶片质感**：单张关键帧 2–3 分钟，一段 100 秒 3 分钟渲完，219 镜一天内能出整片，观感仍是"动的电影"。

## 管线一览

```text
口播稿 ──> 配音(外部 GPT-SoVITS) ──> voice_peiyin.json（唯一时间轴）
                                        │
                     ┌──────────────────┴──────────────────┐
                     ▼                                     ▼
             shots_from_voice.py                     gen_cast.py / refs
             分镜表 shots.json（时码/运镜/画面/音效提示）   定妆照 · 场景锚点
                     │                                     │
                     └──────────────┬──────────────────────┘
                                    ▼
                          gen_keys.py（ComfyUI 8288）
                          关键帧 keys/*.png  1536×864
                                    ▼
                       render_motion.py（Remotion 4）
                       无声片段 out/*_silent.mp4
                                    ▼
        compose.py（配音 + 68px 字幕 + 颗粒/光晕/闪烁 + BGM）
                      分段成片 out/*_1080p24.mp4
                                    ▼
      sfx_build.py（只五类关键音·全实录）→ sfx_remux.py（-c:v copy 混流）
                                    ▼
              concat（七段）→ 全片 641 s / 1920×1080 / 24 fps
                                    ├──────────────► deliver（成片 + 封面 + 发布信息）
                                    ▼
                  censor（只重渲露沟段）→ 抖音打码版 *_抖音安全版.mp4
                                    ▼
        deliver（成片 + 打码版 + 封面 3:4 / 4:3 + 发布信息.txt，过校验才落盘）
```

## 特性

- **时间轴只认配音**：96 段配音 JSON 驱动分镜与字幕，改词不必重排时间。
- **角色一致性**：`cast_spec.json` 定妆照作参考，逐人写"体型+发型+服装"，多人镜头强制 `exactly N people, no duplicates`。
- **老片质感五件事**：grain 24 + 光晕 + 闪烁 + 片门抖动 4 px + 边缘磨损 60 px，长划痕永久关闭。
- **字幕规范**：微软雅黑 68 px、黑描边 2 px、单行、无标点、贴底居中。
- **音效克制**：只铺浴室水流/花洒、笑声、脚步、尖叫、倒地五类，**只用实录**，10 分钟片约 55 个点。
- **交付即成品**：目录内成片 + 打码版 + 2 封面 + 发布信息，发布信息硬校验（标题 ≤25 字 + 5 个话题）。
- **一稿两版**：定稿后跑一次 `censor`，只重渲露沟那几段，另出一版全片级打码的 `*_抖音安全版.mp4`，其余段直接沿用原成片，不二次损失画质。
- **自包含**：出图服务、渲染器、音效库、BGM、封面模块都在仓库里，只有 TTS 走外部。

## 快速开始

```powershell
cd D:\@kaifa\Alan\tupian          # 仓库根（现有目录直接可用）
python pipeline.py doctor          # ffmpeg / ComfyUI(8288) / 资产 / keys 齐全度
python pipeline.py all             # 关键帧 → 渲染 → 合成 → 音效 → 混流 → 全片 → 打码版
python pipeline.py censor          # 定稿后单独补打码版（改了框位就重跑这一条）
python pipeline.py deliver --dir 01_保龄球馆尖叫女郎 `
    --covers 封面_3x4.png 封面_4x3.png --info 发布信息.txt   # 只按文件名拷进交付目录
```

单段返工（改一句词、重出一镜）：

```powershell
python pipeline.py keys    --seg 13_第五大段 --ids S12 --force   # 只重出 S12
python pipeline.py render  --seg 13_第五大段
python pipeline.py compose --seg 13_第五大段
python pipeline.py remux; python pipeline.py film
```

## 环境要求

| 依赖 | 版本 / 位置 | 用途 |
|---|---|---|
| Windows | 10/11 | 管线只在 Windows 上跑（路径与无窗口启动脚本） |
| Python | 3.10+ | `pipeline.py` 与各阶段脚本 |
| ffmpeg | 9.x（PATH 或 `FFMPEG` 环境变量） | 合成、混流、拼接 |
| Node.js | 18+ | Remotion 运镜（`remotion/node_modules` 已随仓库） |
| ComfyUI | `http://127.0.0.1:8288` | Qwen-Image 2.1 Q4 GGUF 出图，26 步 / cfg 1.5 / shift 3.1 |
| GPU | ≥12 GB 显存 | 1536×864 单张 120–190 s |
| GPT-SoVITS | `D:\@kaifa\PeiYin\GPT-SoVITS` | **唯一外部依赖**：配音合成 |
| Python 包 | `numpy` `Pillow` `funasr`（自检用，装在 TTS venv） | 音效与配音自检 |

```powershell
# 无窗口启动 ComfyUI（禁止弹黑框）
D:\@kaifa\ComfyUI\start_hidden.vbs
$env:COMFY_URL = "http://127.0.0.1:8288"
```

## 命令参考

| 命令 | 作用 | 主要参数 |
|---|---|---|
| `doctor` | 环境与素材自检 | — |
| `keys` | 出关键帧 | `--seg` `--ids` `--force` |
| `render` | 运镜渲染无声片段 | `--seg` `--concurrency` |
| `compose` | 配音+字幕+质感合成 | `--seg` |
| `sfx` | 按分镜提示铺音效 stem | — |
| `remux` | stem 混进七段（视频流直拷） | — |
| `film` | 七段拼全片 | — |
| `censor` | 定稿后另出抖音打码版（只重渲命中段） | `--mode mosaic\|gauss` `--block` `--concurrency` `--dry-run` |
| `all` | keys→render→compose→sfx→remux→film→censor | `--seg` `--concurrency` |
| `deliver` | 组交付目录并校验发布信息 | `--dir` `--covers` `--info` |
| `pack` | 把交付子目录打成定长分卷包（交付分发用） | `--dir` `--vol`（默认 300）`--dry-run` |

单脚本也可直接用，例如：

```powershell
python scripts\compose.py --project 13_第五大段 --from 329.60 --to 433.26 --grain 24 --crf 25
```

## 目录结构

```text
tupian/
├─ pipeline.py            # 统一入口
├─ pipeline.json          # 画布 / 出图后端 / 运镜模板 / 质感 / 字幕 / 音频参数
├─ segments.json          # 片名 + 七段时码边界（换片只改这里）
├─ SKILL.md               # 契约与红线（提示词 / 质感 / 字幕 / 音效）
├─ docs/PIPELINE.md       # 全流程 runbook（阶段细则 + 已知坑）
├─ docs/preview.jpg       # 示例封面
├─ docs/still.jpg         # 成片截帧（字幕 / 颗粒效果）
├─ scripts/               # 各阶段脚本（见下表）
├─ build/censor_rects.json # 抖音打码框位表（人工确认，段/帧名 → 像素矩形）
├─ refs/                  # cast_spec.json 角色表 / scene_spec.json 场景锚点
├─ assets/                # film_wear.png / bgm / sfx（项目内资产）
├─ vendor/fengmian/       # 封面与发布信息模块（内置）
├─ remotion/              # Remotion 运镜渲染器
└─ projects/
   ├─ 09_片头第一大段 … 15_第七大段/
   │  ├─ shots.json       # 分镜：时码 / 运镜 / 画面 / 提示词 / 音效提示
   │  ├─ cast/ keys/ scenes/ refs_film/
   │  ├─ keys_safe/        # 打码后的关键帧（censor 生成，原 keys 不动）
   │  └─ out/<段>_1080p24_sfx.mp4     # 拼接源（过程文件不落盘）
   └─ _全片/              # sfx_real/ · concat_sfx.txt · out/全片 · 进度.md
```

| 脚本 | 输入 → 输出 |
|---|---|
| `shots_from_voice.py` | `voice_peiyin.json` → `shots.json` |
| `gen_cast.py` / `find_refs.py` | `cast_spec.json` → `cast/*.png`、参考帧 |
| `gen_keys.py` | `shots.json` + 定妆/锚点 → `keys/*.png` |
| `render_motion.py` | `keys` + 运镜模板 → `out/*_silent.mp4` |
| `compose.py` | 无声片段 + 配音 + 字幕 + 质感 → `out/*_1080p24.mp4` |
| `sfx_build.py` / `sfx_remux.py` | 分镜音效提示 → stem → `*_1080p24_sfx.mp4` |
| `censor_cleavage.py` | `build/censor_rects.json` + `keys` → `keys_safe`（马赛克 + 羽化，PIL 实现，无模型依赖） |
| `check_voice.py` | 配音组音频 → FunASR 逐组比对 |
| `validate_publication.py` | 发布信息 → 硬校验（标题 ≤25 字 + 5 话题） |

## 延伸文档

| 文档 | 内容 |
|---|---|
| [`docs/PIPELINE.md`](docs/PIPELINE.md) | 十阶段 runbook：逐阶段命令、产物约定、重启续跑、坑位排查 |
| [`SKILL.md`](SKILL.md) | 契约与红线：提示词、定妆、质感、字幕、音效、读音、音色、交付口径 |
| [`vendor/README.md`](vendor/README.md) | 内置模块来源与更新方式 |

## 成片规格

<p align="center">
  <img src="docs/still.jpg" alt="成片截帧：68px 单行字幕 + 老片颗粒" width="820">
</p>

| 项 | 值 |
|---|---|
| 分辨率 / 帧率 | 1920×1080 / 24 fps |
| 编码 | H.264 crf 25 + AAC 192k |
| 字幕 | 微软雅黑 68 px，黑描边 2 px，单行无标点，MarginV 64 |
| 质感 | grain 24 · halation · flicker · weave 4 px · 边缘磨损 60 px |
| BGM | `assets/bgm/铅黄 悲伤 Spirit_of_the_Dead.mp3`，vol 0.22 |
| 音效 | 只五类关键音，全实录，约 55 点/10 分钟 |
| 响度 | 约 −15.7 LUFS，LRA ≈ 1.9 |

## 交付目录

```text
D:\@kaifa\Alan\out\<NN_片名>\
├─ <片名>_全片_1080p24.mp4            # 原版（B 站用）
├─ <片名>_全片_1080p24_抖音安全版.mp4 # 打码版（抖音用，只遮露沟画面）
├─ <片名>_封面_3x4.png      # 1536×2048
├─ <片名>_封面_4x3.png      # 2048×1536
└─ 发布信息.txt             # 标题（≤25 字）+ 5 个 #话题
```

封面标准：手写红字 + 细黑描边的大标题，画面里不出现其他文字；女主造型高领、上胸全遮，曲线靠剪裁与站姿。发布信息标题走钩子句式、不带《片名》，话题固定含 `#艾伦和艾薇`。

### 打包分发（固化 2026-11-23）

```powershell
python pipeline.py pack --dir 01_保龄球馆尖叫女郎            # 默认 300MB 一卷 -> out\_分卷\
```

- 包按 300 MB 定长分卷（`7z a -tzip -mx0 -v300m`），2.3 GB 的交付目录 ≈ 8 卷；解包用 `7z x *.zip.001`。
- **云盘单次上传上限就在 300 MB 附近**：再大（含单文件 2.3 GB）会超时，所以必须分卷传，不能一次塞一个整包。
- 落地顺序：`deliver` → `pack` → 逐卷上传拿链接（一卷一个链接）→ 需要的话在另一台机器上按链接下载，再按字节顺序拼回单包（`sort` 分卷名后直接顺序写流即可）。
- 别拿这两个通道当公网直链：豆包 CDN 短链和飞书文件链接都要鉴权/被挡，百度网盘“按链接上传”抓不到（豆包短链直接报 1003、飞书抓到登录页）；百度网盘只吃真正公开的直链，且大于 ~100 MB 就大概率超时。要把包塞进百度网盘，只能走本地 `bdpan` CLI 直传。

## 质量控制清单

- [ ] `doctor` 无缺图：keys 与 `shots.json` 的 id 集合一致
- [ ] 多人镜头逐张看脸：无同脸克隆、无第六人、无乱码招牌字母
- [ ] 读音门禁：多音字 / 生僻字 / 人名连读 / 数字逐条过，`check_voice.py` 全绿
- [ ] 字幕最长行不出框（24 字 @68 px 为上限）
- [ ] 段界音频无断口，尾帧不冻结
- [ ] 响度与上一片同档，音量不忽大忽小
- [ ] 打码版抽帧核对：框位压住乳沟、没糊到脸/字幕/旁人，两版时长与响度一致
- [ ] 发布信息过 `validate_publication.py`

## 已知坑（节选）

| 症状 | 原因 | 解法 |
|---|---|---|
| 画面多一个人 / 同脸克隆 | 多人提示词太笼统 | 逐人写体型+发型+服装，写死 `exactly N people, no duplicates`；门口/拽人改 medium two-shot |
| 片尾冻结 1 秒 | 逐镜 `round(dur*24)` 丢帧 | 按绝对时码分配帧 |
| 字幕全空 / 路径报错 | `subtitles` 滤镜吃不了 Windows 绝对路径 | cwd 到段 out，用裸 `subs.ass` |
| 拼接报 `Impossible to open` | concat 清单带 BOM | 用无 BOM UTF-8 写清单 |
| 配音与字幕不一致 | 改了朗读文本没同步 JSON | 同改 `voice_peiyin.json` 与 `voice_groups/g0xx.json` |
| 打码把男人的胸口糊了 / 小恶魔被当成胸 | 自动检测（NudeNet）在米色衬衫、绿皮怪物上误报 `FEMALE_BREAST_COVERED` | 不用全自动，改成人工框位表 `build/censor_rects.json`，只认确认过的帧 |
| 打码版与成片对不上 | 改了帧位却没重渲 | `pipeline.py censor` 会按框位表自动挑段重渲，别手工拼 |
| 云盘上传整包必失败 | 单次上传超时（2.3 GB 或单文件 1.2 GB 都不行） | `pipeline.py pack` 切成 300 MB 分卷，逐卷传 |
| 网盘“按链接上传”报 1003 / 超时 | 源链接要鉴权（豆包 CDN 短链、飞书文件链接）或文件过大 | 只认公开直链且 <100 MB；大文件走本地 `bdpan` 直传 |
| TTS 报 torchcodec DLL | venv torchaudio 2.x | 用 `build_patch.py` 打 soundfile 补丁 |
| ComfyUI 越跑越慢 | 连续 `/interrupt` 致 CUDA 退化 | 只重启 ComfyUI |

更多见 `docs/PIPELINE.md`。

## 第三方与致谢

- 出图：[ComfyUI](https://github.com/comfyanonymous/ComfyUI) + Qwen-Image 2.1（GGUF 量化）
- 运镜：[Remotion](https://www.remotion.dev/) 4（Apache-2.0）
- 配音：[GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS)（外部，MIT）
- 音效：Kenney CC0（footstep / punch / water / door / cloth）+ 项目自带实录库
- 封面与发布信息：`vendor/fengmian`，移植自 Auto-Video · tuiyan 发布层

## Roadmap

- [ ] 分镜冲突检测（人数 / 服装 / 场景锚点自动比对）
- [ ] 音效自动对齐台词重音（当前按 cue 关键词铺）
- [ ] 封面文字本地排版（减少即梦/生成式文字返工）
- [ ] macOS / Linux 适配（去掉 Windows 路径与无窗口脚本假设）

## License

内部生产管线，未开源授权，详见 [LICENSE](LICENSE)。`vendor/fengmian`、`remotion`、CC0 音效各自遵循上游许可；模型权重、成片与音色素材不进仓库。
