---
name: alan-chupian
description: Alan 出片唯一管线——口播稿→配音→新标准分镜表→定妆→锚点图→关键帧→审查→渲染运镜→成片→交付。全 AI 原创画面，不读原片、不做原片剪辑匹配。当用户说"出片/做这个片/按管线跑一遍/分镜表/定妆/锚点/关键帧"时使用。
version: 2.0.0
author: 大宝
platforms: [windows]
---

# Alan 出片管线（唯一流程）

一条片只走这十三步，没有第二条路径：

```
口播稿 → 配音 → 分镜表 → 定妆 → 锚点图 → 关键帧 → 审查 → 音效 → 渲染运镜 → 成片 → 交付 → 封面 → 发布信息
```

第 12–13 步不重渲画面：封面走**独立 AI 海报出图**（红色毛笔主标直接画在图里，2048×1536 / 1536×2048 两张，无副标无署名），**禁止抽成片帧 + `drawtext` 拼字**；发布信息按平台写标题/简介/标签；产物与成片一起进 `out\<片名>\`。画风、身材、领口、封面细则一律见 `docs\出图标准定稿-2026-12-01.md`（唯一标准）。

**出图后端（2026-11-30 定版，覆盖本文档下文所有 ComfyUI 相关描述）**：本机 GPU 已挂，ComfyUI 出图不可用；定妆、锚点图、关键帧**一律改走会话内置 Seedream `seedream_5.5`**（约 0.18 元/张），画布＝定妆 864×1536 竖、锚点与关键帧 1536×864 横。`comfy_client.py` / `gen_keys.py` / `gen_cast.py` 的 ComfyUI 分支为历史实现，保留但不再使用。完整口径见 `docs\出图标准定稿-2026-12-01.md`（唯一标准，含 2026-12-01 定稿的实拍胶片剧照画风、上围体积、只露肩领口）；旧 `出图规范-统一版`、`定妆规范-2026-11-26`、`封面规范-2026-11-25` 已废止删除。

**关键帧这一段已单独封装成 `doubao` 管线**（2026-12-01）：`python doubao\pipe.py plan|jobs|ingest|distribute|review|audit`，参数与禁令在 `doubao\params.json`，流程手册在 `doubao\SKILL.md`。它只负责出图→入册→铺键，运镜与合成仍回本文件第 9–11 步。

**唯一入口是根目录 `pipeline.py`**；`tupian\` 只是引擎（出图/运镜/合成/音效的实现），里面**没有**第二个入口。旧的 `tupian\pipeline.py`、`tupian\segments.json`（09 片七段）、`sfx_build.py`/`sfx_remux.py` 已于 2026-11-24 归档、2026-11-25 随旧管线一并清除，不再使用（git 历史可查）。

段边界只有一个真源：`films\<片>\build\story_segments.json`（八段 + 起止时码）。它由 `pipeline.py segments` 从 `build\segment_plan.json`（每段起始句号，1-based）＋ `voice_peiyin.json` 的实测时码生成；`compose` / `film` 强制读它。配音一变，先跑 `segments` 重排，禁止把时码写死在脚本里。

画面**全部由定妆图 + 场景锚点图派生**出来的静帧，再用亚像素运镜做成 24fps 成片。
**不读原片、不做原片剪辑、不做逐镜复刻**——分镜只按口播稿设计电影语言。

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
python pipeline.py keys       --film <片名> --project <段> [--ids S01 S02] [--force] [--batch 6]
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

配音引擎在管线外（GPT-SoVITS，`D:\@kaifa\PeiYin`）；出图走本机 ComfyUI（`COMFY_URL`，默认 8288）；其余模块全在本仓库内。

## 目录

```
D:\@kaifa\Alan\
├─ pipeline.py            唯一入口
├─ films\<片名>\          口播稿_定稿.txt / 配音.wav / build（配音稿、segments、voice_peiyin、voice_groups、segment_plan、story_segments）
├─ tupian\                引擎：scripts + refs + projects + assets + remotion
│  ├─ refs\<片名>\        cast_spec.json（定妆） scene_spec.json（锚点）
│  └─ projects\<段>\      content.json（人工分镜）/ shots.json / cast / scenes / keys / qa / clips / out
└─ out\                   成片与交付
```

## 分镜表标准（每镜七项，缺一项就重写）

| 栏 | 写什么 |
|---|---|
| 景别 | 大特写 / 特写 / 近景 / 中近景 / 中景 / 全景 / 大远景 / 文字卡 |
| 角度机位 | 机身高低、与轴线的夹角、从谁身后过肩、消失点落哪 |
| 焦段 | 28 / 32 / 35 / 40 anamorphic / 50 / 85，浅景深还是中景深 |
| 视线 | 落在画面外哪个具体目标；**全片禁止直视镜头**，只有 POV 镜例外 |
| 光源 | 有动机的单一光源 + 补光，写清方向和硬软 |
| 前景遮挡 | 门框、肩背、酒瓶、树、门帘，虚焦压边 |
| 运镜 | push_in / pull_out / pan_x / pan_y / rot / handheld / flat（文字卡固定） |

`content.json` 每镜写 `prompt` 时把这七项翻译成英文并写死相机位置，例如
`medium 3/4 side shot from behind, 50mm shallow, hard wall lamp from the left, blurred cardigan at the left foreground, eyes on the glass past the frame, nobody looking into the lens`。

## 年代与质感（1980 老片）

- 提示词统一挂 `Eastman 5247` 胶片调：暖黄高光、青绿阴影、低对比、柔和光晕、可见颗粒、光学软而不是数码锐。
- 妆发必须是 1980 的：羽化层次发型、哑光皮肤、细眉、砖红哑光唇；负面词压 `modern hairstyle / glossy lips / contouring / digital sharpness / teal and orange grade`。
- 成片质感链（`compose.py`）：片门抖动 4px → 边缘磨损 60px/0.72 → 色散 1px → 暗角 → 颗粒 24 → 浮尘 → 光晕 → 闪烁 → 字幕最后；**禁长划痕**。
- 画幅 1536×864 出图，交付 1920×1080 / 24fps；字幕微软雅黑 68px 单行贴底，文本内不带标点。

## 人名与角色

- 角色一律"造型照参考、脸重设计"：服装/发型/体型按年代与剧本定，脸写 `newly designed fictional face`，不复刻任何真实演员。
- 同一角色跨镜靠定妆图 `cast/<id>_a.png` 作参考图，必要时加一句识别点（痣/疤/耳环）。

## 出图固化（2026-12-01 定稿，全局唯一标准）

- 画风：**实拍 35mm 胶片剧照质感**，不要插画、不要 CG 感（浅景深、真实皮肤纹理、发丝清晰、实拍电影感调色）。
- 身材：前凸后翘、腰细胯圆、S-curve；女主/女配**上围非常饱满、体量抢眼**（定稿口径＝饱满再推两档），衣料贴身把曲线勾出来。
- 领口：**只露肩、不露乳沟**——平直一字领/圆领盖过锁骨，胸口全遮，只露两侧肩头与锁骨上缘；禁露点、禁深 V、禁敞开 >40%。
- 全局 negative 保留 `exposed breasts, nudity, topless, exposed nipples, deep v neckline, lingerie, bare midriff`；**不要往 negative 里写 `cleavage`**（`beauty_ratio.py` 会记为 neg_bad 报错）。
- **美女（女主/女配出镜）关键帧占比 ≥ 60%**：`pipeline.py beauty` 统计，`keys` 与 `film` 强制门禁，不达标不许出关键帧、不许拼片。
- 唯一标准文件：`docs\出图标准定稿-2026-12-01.md`（模板、检查表、审核红线、封面口径全在里面）；`gen_cast.py` 启动即审 cast_spec（硬项不过退出）。
- **19《蝎尾案》**：`cast_spec.json` 写 `"appearance_policy": "legacy"`，外观审计豁免（定妆沿用已批准 v5）；**美女 60% 比例不豁免**。

## 门禁

1. **稿件**：`script` 阶段跑重复词/同义赘述/错词校对 + 多音字读法门禁，硬项不过不许合成。
2. **配音（两字级验收）**：≤45 字短组，逐组 FunASR 自检，`--min-span 2`（3 字口径会放过"玛德""下个""是谁"这类两字漏读），漏读=0 才准出片；组间 100ms，配音.wav 总长＝时间轴总长。合成后按 `配音.wav` + `voice_peiyin.json` 时码切片再逐句复核一次（`scripts\voice\check_by_time.py`），要求 0 组有问题；整片重合成走 `voice --rebuild`（trim 阈值 300 / pad 60 ms）。
3. **审查（分批强制）**：`keys` 默认按 `--batch 6` 小批出图，**每批出完立刻自动跑 `review_sheet`** 出接触表 + 审查.md + review.json，逐镜勾"不直视镜头 / 不居中 / 年代对 / 脸一致 / 无多余手人字 / 画面与台词对"；发现不对当场改 prompt 用 `keys --ids ... --force` 重出，不许等整段跑完。整段跑完再走一次 `review` 复核。任何镜锚点/定妆一张都没挂上（`refs=0`）时 `gen_keys` 直接报 `[REF_MISS]` 拒绝出图并退出，不再静默出无参考的图。
4. **美女比例/外观（2026-11-26 新增）**：`beauty --film` 统计全片关键帧，美女（女主/女配出镜）占比必须 ≥ 60%，关键帧 negative 不得再禁 `cleavage` 且必须保留 `exposed breasts / nudity`；`keys` 出图前、`film` 拼片前各跑一次，不过直接退出（19《蝎尾案》只豁免外观审计，美女比例仍检查）。
5. **音效/响度**：`sfx --film` 铺 `projects\<段>\sfx.wav`（环境床 + 实录 foley），`compose` 自动混入；`film` 拼完自动跑 `loudnorm`，真峰 > −1.0 dBTP 直接失败；单文件复测用 `loudness --file`。
6. **成片**：一次只显示一行字幕；清凉镜一律全景（人物 ≤1/3 画面、不挂定妆图）。
7. **交付**：`deliver` 检查成片 + 4:3/3:4 封面 + `发布信息.txt`，缺一失败。

> 十三步的逐步命令、产物、门禁与踩坑已固化成 runbook：`docs\出片流程固化-2026-11-28.md`（以 02《你的恶习是密室》为样例）。新片按它执行。

## 清理

- `pipeline.py clean --film <片名> --dry-run` 先看会删什么；去掉 `--dry-run` 清 QA、`*_silent*`、旧 `*_douyin*` 段与 Remotion 缓存。
- `clean --film <片名> --projects` 删该片全部段工程（cast/scenes/keys/out），只在成片已交付后跑。
- **`out\<片名>\` 交付目录永久保留，任何 clean / 巡检都不得删除**（成片、两张封面、发布信息、源文件都不删，发布后也不删）；`pipeline.py clean` 内置 `[KEEP]` 保护，任何 `out\<片名>\` 路径直接跳过，只清 `out` 根目录的 `*_concat.txt`。细则见 `docs\交付保留-2026-11-27.md`。
- **交付区目录排序（2026-11-28 大宝定）**：`out\` 下按制作先后加序号，目录顺序即制作顺序——现有 `1-恐怖列车`、`2-蝎尾案`、`3-你的恶习是密室`；以后每交付一条续 `4-`、`5-`。`deliver` 仍以 `out\<片名>\` 写入，交付完成后由大宝的统一编号重命名。

## 封面/发布

- 封面：`cover --film` 生成两张提示词——**注意默认 scene/background 是旧片模板，必须用 `--title/--scene/--background` 按本片重写**（02 片试过默认会写成《恐怖列车》的夜车包厢）；出图**走会话内置 `seedream_5.5`**（原"交 Codex 公司 1"的做法随公司1 目录删除一并废止）；直接出 2048×1536 / 1536×2048 两张，不用再 lanczos 放大；红色毛笔主标画在图里，无副标无署名；女主按 `docs\出图标准定稿-2026-12-01.md` 第三节/第四节（实拍风、上围饱满、只露肩不露沟、正视镜头），同一片两张脸型发色必须一致。
- 出图后把两张源图放到一个目录（文件名 `封面-4比3.*` / `封面-3比4.*`），跑 `cover --film <片名> --adopt <目录>`：自动 lanczos 落到交付目录 `out\<片名>\封面-4比3.png`（2048×1536）/ `封面-3比4.png`（1536×2048），并 `ffprobe` 断言；也可用 `cover --resize <4x3源图> <3x4源图>`。
- 发布信息：`publish --film --title ... --tags ...` 写 `out\<片名>\发布信息.txt`；`--check` 校验话题 ≤4。**标题一律按 `docs\标题风格-2026-12-01.md` 的四步写法执行**（挑画面→给人物坐标→填三段（处境／夜里的事／身体代价）→挂片名背书；抖音三段式总字符 ≤30、B 站 30–45 字分开写；暗场用"噩梦/贴着睡"兜，禁禁片类词与空转形容词，艾伦/艾薇两号分工）。
- `deliver` 把 `out\<片名>.mp4` 复制进 `out\<片名>\` 后，会删除 `out` 根目录的 staging 成片；交付目录只留一份 `out\<片名>\<片名>.mp4`。
- 邮件交付：附件必须是 **MP4**，MIME 用 `video/mp4`，文件名用 ASCII（如 `19_xieweian_720p.mp4`），不要把中文文件名直接塞进 `Content-Disposition`（QQ 邮箱会显示成 .bin）；成片 >50MB 时邮件带不动，只发 720p 压缩版并另给大文件通道。

## 云主机

- 先按 `scripts\cloud\README.md` 配置 `config.json` 与 `autodl.token`；`pipeline.py cloud --film <片名> --stages motion` 入队，`cloud --list` 看队列。
- 云端执行器按 `scripts\cloud\run_stage.example.sh` 适配；本机调度器负责开关机与时长上限。

## 常用参数

| 项 | 值 |
|---|---|
| 出图 | Qwen-Image 2.1 Q4 GGUF，1536×864，26 步，cfg 1.5，shift 3.1 |
| 单张耗时基线 | 120–190 s（带 2 张参考图）；>300 s 只重启 ComfyUI 进程 |
| 运镜 | 慢推 1.00→1.06 / 慢拉 / 横移 4% / 竖移 3% / 微旋 ±0.3° / 手持 ±0.5px；文字卡 flat |
| 帧分配 | 按绝对时码 `round((next-start)*24)-round((this-start)*24)`，禁逐镜 round(dur*24) |
| 质感 | grain 24 / 光晕 / 闪烁 / 抖动 4px / 边缘磨损 60px·0.72 / 无长划痕 |
| BGM | 默认 `D:\@kaifa\@\BGM` 无版权库按故事递进选 2–5 支；铅黄片固定 `tupian/assets/bgm/铅黄 悲伤 Spirit_of_the_Dead.mp3`，音量 0.32 |
| 女主/女配造型 | 实拍胶片剧照画风；前凸后翘、腰细胯圆、S-curve，**上围非常饱满、体量抢眼**；领口**只露肩、不露乳沟**（平直一字领盖过锁骨，胸口全遮）；**美女关键帧 ≥60%**（`beauty` 门禁）；清凉/性感镜头仍一律全景、人物缩小；19《蝎尾案》外观按 legacy 豁免，美女 60% 比例仍检查 |
| 封面 | 独立 AI 海报（`seedream_5.5`），2048×1536 与 1536×2048 各一张，全幅满画面，红色毛笔主标横贯顶部约占版面九成，**无副标、无署名、无黑边**；女主实拍风、上围饱满、只露肩不露沟；见 `docs\出图标准定稿-2026-12-01.md` |

## 踩过的坑

- `gen_keys` 挂了定妆图会把人物拉成半身像：全景/群像镜只挂场景锚点，不挂 cast。
- 场景锚点要按机位分别出（门口位 / 过肩位 / 低机位），一个场景只出一张中性全景，必然"千篇一律"。
- ComfyUI 端口 8288，静默启动 `start_hidden.vbs`；出图前确认显存没被 llama-server 占住。
- 长任务一律后台分离（`Start-Process -WindowStyle Hidden` + 轮询日志），前台管道会被超时杀掉。
- `cast_spec.json` / `scene_spec.json` 按片写在 `tupian\refs\<片名>\`，不再全片共用一份。
- 旧剪辑管线（原片匹配、EDL、锚点补偿、render_edl、ffmpeg-skill）已清除，不参与出片。
