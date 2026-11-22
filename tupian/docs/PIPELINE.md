# tupian 管线 · 静帧电影化（艾伦）

一条片子的完整生产链：**口播稿 → 时间轴 → 分镜 → 定妆/锚点 → 关键帧 → 运镜渲染 → 合成（字幕/质感/BGM）→ 音效 → 全片拼接 → 交付（成片 + 2 封面 + 发布信息）**。

除**配音**仍走外部 `D:\@kaifa\PeiYin\GPT-SoVITS`，其余全部在本项目内完成：出图（本机 ComfyUI）、渲染（本项目 `remotion/`）、合成、音效库（`assets/sfx`）、BGM（`assets/bgm`）、封面（`vendor/fengmian`）、发布信息校验（`vendor/fengmian/scripts/validate_publication_info.py`）。

## 目录

```
tupian/
├─ pipeline.py             # 唯一入口（见下）
├─ segments.json           # 片名 + 七段时码边界（换片只改这里）
├─ SKILL.md                # 契约与红线（提示词、质感、字幕、音效口径）
├─ docs/PIPELINE.md        # 本文：全流程 runbook
├─ scripts/                # 各阶段脚本
│  ├─ shots_from_voice.py  # ① 配音时间轴 → 分镜表
│  ├─ gen_cast.py          # ② 定妆照
│  ├─ gen_keys.py          # ③ 关键帧（ComfyUI）
│  ├─ render_motion.py     # ④ 运镜渲染（remotion，无声片段）
│  ├─ compose.py           # ⑤ 合成（配音+68px字幕+颗粒+BGM）
│  ├─ sfx_build.py         # ⑥ 音效 stem（只五类关键音，实录）
│  ├─ sfx_remux.py         # ⑦ 音效混流（-c:v copy）
│  ├─ check_voice.py       # 配音逐组 FunASR 自检
│  └─ …                    # find_refs / plan_cast / contact_sheet / sheet_folder / make_film_wear
├─ refs/                   # cast_spec.json（角色）/ scene_spec.json（场景锚点）
├─ assets/                 # film_wear.png / bgm / sfx（项目内资产）
├─ vendor/fengmian/        # 封面 + 发布信息模块（从 Auto-Video 移植，已内置）
├─ remotion/               # 运镜渲染器（项目内）
└─ projects/
   ├─ 09_片头第一大段 … 15_第七大段/
   │  ├─ shots.json        # 分镜（时码/运镜/画面/提示词/sfx 提示）
   │  ├─ cast/ keys/ scenes/ refs_film/
   │  ├─ 分镜表.md / 进度.md / content.json
   │  └─ out/              # 静帧渲染、合成、混流的分段产物
   └─ _全片/               # sfx_real / concat_sfx.txt / out/全片
```

## 产物约定
- `projects/<段>/out/` 只留 `<段>_1080p24_sfx.mp4`（拼接源）；`*_silent.mp4`、`*_1080p24.mp4`、`subs.ass` 都是过程文件，重做单段时由 `render` / `compose` 重新生成。
- `projects/_全片/` 只留 `sfx_real/*.wav`、`concat_sfx.txt`、`out/全片`、`进度.md`。
- 全片只保留 `projects/_全片/out/` 一份 + 交付目录一份，不再留旧版备份。

### 交付分发（固化 2026-11-23）

1. `deliver` 出目录 → `pack` 出分卷（`out\_分卷\<NN_片名>.zip.001…`，300 MB 一卷，`-mx0` 只存储不压缩）。
2. 云盘侧**逐卷**上传，一卷一个链接；别把 2.3 GB 整包或 1.2 GB 单文件一次性塞给上传接口——实测都会超时。
3. 目标机要落地时：先按链接下齐全部分卷，再按文件名顺序做字节拼接成单包（分卷本身就是字节切分，拼完就是原 zip），最后 `7z t` 校验文件数/总字节。
4. 通道能力（踩过的）：
   - 豆包 CDN 短链 `aka.doubaocdn.com/s/xxx`：浏览器能下，但第三方服务器抓取被挡（百度网盘报 1003）。
   - 飞书云盘文件链接 `/file/<token>`：要登录，外部抓取只拿到登录页。
   - 百度网盘“按链接上传”：只对**公开直链**有效，且文件越大越容易超时（146 B 秒成、150 MB 起基本必超时）；真要把包放进百度网盘，走本地 `bdpan` CLI 直传（落到 `我的应用数据/bdpan/`）。
5. 交付口径不变：交付目录只放成片 / 封面 / 发布信息，分卷包只作为传输中间物，传完可删。

## 命令

```powershell
cd D:\@kaifa\Alan\tupian
python pipeline.py doctor                     # ffmpeg / ComfyUI(8288) / 资产 / keys 齐全度
python pipeline.py keys   --seg 10_第二大段 --ids S04 S05 --force
python pipeline.py render --seg 10_第二大段
python pipeline.py compose --seg 10_第二大段
python pipeline.py sfx                        # 55 个关键音，重建 sfx_real/*
python pipeline.py remux                      # 七段各出 *_1080p24_sfx.mp4
python pipeline.py film                       # 拼全片 -> projects/_全片/out/
python pipeline.py censor                     # 另出抖音打码版（只重渲命中段）
python pipeline.py all                        # 以上串起来（含打码版，不含交付）
python pipeline.py deliver --dir 01_保龄球馆尖叫女郎 --covers 2张.png --info 发布信息.txt
python pipeline.py pack --dir 01_保龄球馆尖叫女郎      # 打成 300MB 分卷，交付分发用
```

单段脚本也可直接用：`python scripts\compose.py --project 13_第五大段 --from 329.60 --to 433.26 --grain 24 --crf 25`。

## 阶段细则

### 0. 环境
- ComfyUI 端口 **8288**（`D:\@kaifa\ComfyUI\start_hidden.vbs` 静默启动）；`COMFY_URL=http://127.0.0.1:8288`。
- ffmpeg 走 PATH，找不到时 `pipeline.py` 自动在 WinGet 包里找；也可设 `FFMPEG`。
- TTS 用 `D:\@kaifa\PeiYin\GPT-SoVITS\.venv\Scripts\python.exe`（系统 python 无 soundfile）。

### 1. 配音（外部，本项目只接收产物）
1. 口播稿定稿 → 稿件校对（重复词/同义赘述/错词，硬项不过不许合成）。
2. 读音门禁：多音字/生僻字/成语/人名/数字逐条核对，写 `films/<片>/build/pronounce_gate.md`。
3. 按 **≤45 字短组**合成，音色统一用 `voices\dabao\ref_dabao3-1.wav`（禁用本片切片兜底）。
4. 逐组 **FunASR 自检**（`python scripts\check_voice.py --work <片目录>`），文本不一致就重合成。
5. 组间 0.1 s 拼接 → `配音.wav`，总长必须等于时间轴总长；`voice_peiyin.json` 为唯一时间轴。
6. 读音改写只改朗读文本（`preset.json` 的 speak_fixes + 组文本），字幕保留原书写。

### 2. 分镜
`python scripts\shots_from_voice.py --film 09-保龄球馆尖叫女郎` → 每段 `shots.json`。单镜 2.0–4.5 s，长句用 `parts` 合并写，不得拆成独立条目（会错位）。

### 3. 定妆与场景锚点
`gen_cast.py` 出角色定妆照（`cast_spec.json` 为唯一角色表），`find_refs.py` 抽参考帧，场景锚点写 `scene_spec.json`。定妆照是后续关键帧的人数/服装基准。

### 4. 关键帧（ComfyUI / Qwen-Image 2.1）
`pipeline.py keys`。1536×864、26 步、cfg 1.5、shift 3.1，约 120–190 s/张。
**多人镜头红线**：逐人写"体型+发型+服装"，并写死 `exactly N people, no duplicates, no extra figures`；门口/拽人/广角是克隆高发点，宁可改 medium two-shot。出图后必须逐张看人数与脸，缺图会静默跳过，`doctor` 里核对 keys 数量。

### 5. 运镜渲染
`pipeline.py render`（remotion，2 并发）。按绝对时码分配帧（不要逐镜 round，尾部会冻结）。产物 `out/<段>_silent.mp4`。

### 6. 合成
`pipeline.py compose`：- 字幕 **微软雅黑 68 px**、黑描边 2 px、无阴影、单行无标点、MarginV 64；
- 老片质感：grain 24 + 光晕 + 闪烁 + 片门抖动 4 px + 边缘磨损 60 px（`assets/film_wear.png`），**禁长划痕**；
- BGM `assets/bgm/铅黄 悲伤 Spirit_of_the_Dead.mp3` vol 0.22；
- 输出 1920×1080 / 24 fps / crf 25。

### 7. 音效
`pipeline.py sfx` → `sfx_real/<段>_sfx.wav`；`pipeline.py remux` 混进七段。
- **只铺关键处**：浴室水流/花洒、笑声、脚步、尖叫/惨叫、倒地；普通场合不加。
- **只用实录**，禁用程序合成拟音（`人造_电影拟音` 已删）。
- 单镜最多 2 元素、每条约 2 s、去头静音、淡入淡出；浴室戏用 `划水声.mp3` 交叉淡接 2–3.6 s 水底噪。
- 笑声要压过水声：峰归一到 0.75，含水镜里延后到镜内 +1.85 s（约 4.4–5.6 s），增益 0.40。
- 混流 `volume 0.90 + highpass/lowpass + amix normalize=0 + alimiter 0.94`，`-c:v copy`。

### 8. 全片
`pipeline.py film` → `projects/_全片/out/09-保龄球馆尖叫女郎_全片_1080p24.mp4`。清单 `concat_sfx.txt` 必须无 BOM UTF-8。抽查段界音频无断口、尾帧不冻结。

### 8.5 抖音打码版（定稿后必出第二版）
`pipeline.py censor`（`all` 里已接在 `film` 之后）→ `projects/_全片/out/09-保龄球馆尖叫女郎_全片_1080p24_抖音安全版.mp4`。

- **信源**：`build/censor_rects.json`，格式 `{"段id/帧名": [[x, y, w, h], …]}`，坐标是 1536×864 关键帧的像素。
- **怎么定框**：先看 `keys` 里哪几帧真露沟（宽画幅缩略图看不出，用 NudeNet/胸部裁切图辅助定位，再人眼确认），只给确认过的帧写框位；框要压住乳沟、不碰脸/字幕/旁人。
- **流程**：`censor_cleavage.py` 出 `keys_safe/`（18 px 马赛克 + 14 px 羽化，PIL 实现，无模型依赖）→ 只对命中段 `render --keys-dir keys_safe --out-suffix _douyin` → `compose --suffix _douyin --grain 24 --crf 25` → `sfx_remux --suffix _douyin` → 与未命中段的原 `_sfx` 无损 concat。
- **画质**：命中段重渲有一次性 x264 损失，未命中段直接沿用，整体体积与原片同级（15 Mbps 左右）。
- **别用全自动**：NudeNet 的 `FEMALE_BREAST_COVERED` 在米色/薄荷色衬衫的男角色、绿皮小恶魔上会误报，自动框位会把男人胸口一起糊；本片 219 帧里真露沟只有 7 帧，人工框位成本远低于返工。
- **核对**：成片抽帧看框位（`*_cmp.jpg` 在 `projects/<段>/qa_censor/`），两版时长/响度必须一致。

### 9. 交付
`pipeline.py deliver` → `D:\@kaifa\Alan\out\<NN_片名>\`：
```
<片名>_全片_1080p24.mp4
<片名>_全片_1080p24_抖音安全版.mp4   (打码版，由 censor 生成)
<片名>_封面_3x4.png   (1536×2048)
<片名>_封面_4x3.png   (2048×1536)
发布信息.txt           (标题≤25字 + 5 个 #话题，过 vendor/fengmian 校验)
```
封面：手写红字＋细黑描边大字标题、画面无其他文字；女主造型高领遮胸不露乳沟，曲线靠剪裁与站姿。发布信息标题走钩子句式，不带《片名》，话题固定含 `#艾伦和艾薇`。

## 重启后怎么继续
1. `python pipeline.py doctor` 看 ComfyUI 是否在 8288、keys 是否齐。
2. ComfyUI 未起：`D:\@kaifa\ComfyUI\start_hidden.vbs`（无窗口）；等 `/system_stats` 返回 200。
3. 断在哪一步就从哪一步续：`keys → render → compose → sfx → remux → film`；这几步都是幂等的。

## 已知坑（踩过的）
- 参考音色 `dabao3.wav` 可能不在本机；标准音色统一 `ref_dabao3-1.wav`，别再用本片切片兜底。
- venv 的 torchaudio 2.x 走 torchcodec 会 DLL 失败：用 `D:\@kaifa\Alan\build_patch.py` 打 soundfile 补丁。
- 同一句改读音后必须同步 `voice_peiyin.json` 与 `voice_groups/g0xx.json` 的 text，否则字幕和配音对不上。
- `gen_keys.py` 少出图退出码仍是 0；出片前用 `doctor` 核对 keys 与 shots 的 id 集合。
- 逐镜 `round(dur*24)` 会丢帧导致尾部冻结：按绝对时码分配。
- ffmpeg 的 `subtitles` 滤镜吃不了 Windows 绝对路径：cwd 到段 out、用裸 `subs.ass`。
- PowerShell 写 concat 清单必须无 BOM UTF-8，否则 `Impossible to open` / `Invalid data`。
- 连续打断 ComfyUI 会让 CUDA 退化，只重启 ComfyUI，不要反复 `/interrupt`。
