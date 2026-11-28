---
name: tupian
description: 用「配音真实时码 + 口播稿」驱动静帧电影化出片的 Alan 管线：Qwen-Image 2.1 出定妆/场景锚点/关键帧（统一权重可编辑保一致性），Wan2.2-TI2V-5B 作视频后端补 hero 镜头，Remotion 亚像素运镜（六模板）把静帧拼成 1080p/24fps 成片，ffmpeg 统一老片颗粒质感。当用户说「tupian 出片」「按 tupian 出这一段」「静帧拼接」「定妆/锚点/关键帧」「分镜表」时使用。
---

# tupian：静帧驱动的电影化出片管线

一条「配音 + 口播稿」→「全 AI 原创画面成片」的工程化管线。
画面是**静帧 + 亚像素运镜 + 胶片质感**，不是逐镜图生视频——12 GB 卡上这是唯一能在半天内出 10 分钟片的形态。

> 全流程命令与阶段细则见根目录 `D:\@kaifa\Alan\SKILL.md`；统一入口是根 `pipeline.py`（`doctor / script / voice / segments / storyboard / cast / anchors / share-refs / keys / review / sfx / motion / compose / film / deliver / loudness / clean / cover / publish / cloud`）。
> 分段边界见 `films\<片>\build\story_segments.json`；封面按 `docs\封面规范-2026-11-25.md` 用 `image_gen` 独立出图（发布层参考根目录 `vendor\fengmian\`）。除配音（外部 GPT-SoVITS）外，本管线自包含。

## 输入契约

| 输入 | 必填 | 说明 |
|---|---|---|
| `films/<片>/build/voice_peiyin.json` | 是 | **唯一时间轴来源**：96 个 chunk，每个带 `start` / `duration`，合计 641.4 s |
| `films/<片>/口播稿_定稿.txt` | 是 | 分镜内容与台词的依据 |
| `films/<片>/配音.wav` | 是 | 合成时直接挂，不重新切 |
| `projects/<段>/content.json` | 是 | 人写分镜内容（景别/运镜/角色/场景/中文画面/英文 prompt/音效） |
| 定妆图 `cast/*.png`、锚点图 `scenes/*.png` | 是 | 关键帧一律以锚点为 `image_1` 做编辑派生，不纯文生图 |

> 禁止用 `segments.json` 的 `est_sec`（估算偏大约 24%），一律用 `voice_peiyin.json` 的实测时码。

## 目录

```
tupian/
├── SKILL.md / pipeline.json          契约与定版参数
├── scripts/
│   ├── shots_from_voice.py           时码 → shots.json + 分镜表.md
│   ├── comfy_client.py               ComfyUI API（出图 / 编辑 / I2V）
│   ├── gen_cast.py                   定妆 + 场景锚点
│   ├── gen_keys.py                   关键帧（挂锚点编辑派生）
│   ├── render_motion.py              Remotion 运镜渲染（ffmpeg 超采样回退）
│   ├── compose.py                    配音/字幕/颗粒/成片
│   └── qa.py                         抽帧质检
└── projects/<片号_段名>/
    ├── content.json   shots.json   分镜表.md
    ├── cast/  scenes/  keys/  clips/  out/
```

## 四阶段与审核门禁

| 阶段 | 产物 | 审核点 |
|---|---|---|
| **1 分镜** | `分镜表.md` + `shots.json` | 段落边界、每镜 2–4 s、运镜与内容是否对得上 |
| **2 定妆/锚点** | `cast/*.png` `scenes/*.png` | 脸是否够真、是否符合 1988 年代、是否像某个真实演员（红线） |
| **3 关键帧** | `keys/*.png` | 构图/景别/光线/人物一致性；**每 6 张一批，出完立即 `review_sheet` 审一遍**，不合格当场改写重出 |

关键帧阶段铁律：不许整段跑完再审查。`gen_keys.py` 默认 `--batch 6 --review`，每批结束自动出接触表；锚点/定妆一张都没挂上（`refs=0`）时报 `[REF_MISS]` 直接拒出，避免整批白跑。
| **4 成片** | `clips/*.mp4` `out/<段名>_1080p24.mp4` | 运镜是否顺、静帧是否"活"、音画是否同步 |

每阶段交付后**等用户点头再进下一阶段**，不自动连跑。

## 出图规格（定版）

- 画布 1536×864（16:9），交付 1920×1080（Lanczos + 颗粒覆盖）
- Qwen-Image 2.1 Q4 GGUF：euler / simple，**26 步**，cfg 1.5，shift 3.1
- 每镜 2 张候选，靠**局部编辑**修，不靠整张重跑
- 中文文字画面（片名卡、频道卡、招牌）单独出，Qwen 是唯一能一次写对的

## 运镜六模板（1080p 输出，3–4.5 s）

| 模板 | 参数 | 适用 |
|---|---|---|
| 慢推 | 1.00 → 1.06，中心略偏主体 | 台词重音、情绪积累 |
| 慢拉 | 1.06 → 1.00，从细节退回全景 | 段落收尾、揭示环境 |
| 横移 | 画宽 4%，缓入缓出 | 走廊、球道、奖杯柜 |
| 竖移 | 画高 3% | 人物全身、楼层 |
| 微旋 | ±0.3° + 1.02 缩放 | 不安、眩晕 |
| 手持 | ±0.5 px 抖动 + 呼吸缩放 | 窥视、追逐、纪实 |

引擎：**Remotion 优先**（亚像素、无跳变）；回退方案是 ffmpeg 先渲 2× 画布再降采样（整数跳变减半）。

## 质感链（24 fps，不是 25）

颗粒 12–18 / 柔光 0.15 / 色散 0.5 px / 暗角 / gate weave 1–2 px 随机位移。
这是静帧"不像 PPT"的核心，不做这一步等于白干。

## 后端

| 用途 | 模型 | 状态 |
|---|---|---|
| 出图 / 编辑 | `qwen-image-2.1-Q4_K_M.gguf` | 已装 |
| 视频（hero 镜头） | `Wan2.2-TI2V-5B-Q4_K_M.gguf` | 已装，本段未启用 |
| 运镜 | Remotion 4（`OpenMontage\remotion-composer`） | 需一次 `npm install` |

## 定妆：性别分组与参考帧（固化 2026-11-20）

`style_suffix` 只对女性生效（voluptuous / S-curve / cinched waist）。**男性角色必须在条目里带自己的 `style_suffix` 覆写**：average / heavy-set / stocky male build、flat-chested male torso、no S-curve，否则全片男性都会长出女性胸部。`gen_cast.py` 的取值顺序是 `char.style_suffix or spec.style_suffix`。

男性与年代感角色一律用**原片静帧作参考**，流程固化为三步：

```powershell
# 1 抽静帧（时间点来自原片 SRT / 联系表定位）
ffmpeg -y -ss <t> -frames:v 1 -i "<原片.mp4>" "refs_film/pick/<id>_<t>.png"
# 2 双尺寸：ref_ 定画布，ref768_ 降编码开销
ffmpeg -y -i "pick/<id>_<t>.png" -vf "scale=1536:864:force_original_aspect_ratio=increase,crop=1536:864" "pick/ref_<id>_<t>.png"
ffmpeg -y -i "pick/<id>_<t>.png" -vf "scale=768:-2" "pick/ref768_<id>_<t>.png"
```

3 在 `cast_spec.json` 条目写 `"refs": ["@canvas", "<...>/ref768_<id>_<t>.png"]`。**顺序不能反**：`image_1` 决定输出画布，画布必须排第一；原片静帧直接当 `image_1` 会把画布拉到 1920×1080 并拖慢数倍。

参考图只取年代、发型、体型、服装信息，prompt 里固定写 `newly designed fictional face`，不复刻可识别演员（红线）。

本片已验证的角色↔帧位映射：玛德 1500s（藏蓝 polo+徽章）、法克 1530s（大卷发+薄荷绿条纹衫）、谢特 1524s（胖+图案衬衫+啤酒罐）、老伯 3680s（61:20 络腮胡+挂脖耳机）。

## 定妆固化：身材/雄伟胸围/浅乳沟/美女 60%（2026-11-26 v2，全局默认）

- 身材：前凸后翘、腰细胯圆、S-curve、**身材傲人**、紧身显形；cast 至少一张侧后 45° 或侧身，腰胯要看得见。
- 胸围：女主/女配**必须雄伟**——全局措辞 `voluptuous hourglass figure with a proud full bust ...`，按角色可再加大（19 小拉“大 2 号”仍是加大样板）。
- 领口：默认**允许一点浅乳沟**——`a straight one-line boat neckline lowered to sit below the collarbones, the neckline showing a small modest amount of cleavage while the breasts stay fully covered`；禁露胸、露乳头、露内衣、深 V。要严领口的角色在 cast_spec 写 `"neckline": "strict"`，只有这种角色才保留 `cleavage` 负词。
- 全局 negative 模板：去掉 `cleavage, low-cut neckline, low-cut top, revealing outfit`，保留 `exposed breasts, nudity, topless, exposed nipples, deep v neckline, lingerie, bare midriff`。
- 技术：规则集中在 `scripts/appearance_policy.py`；`gen_cast.py` 启动即审（硬项不过退出，`--ignore-policy` 仅限豁免片）；`scripts/beauty_ratio.py` 统计全片关键帧；`pipeline.py keys / film` 出图前、拼片前强制跑，<60% 或负词不合规直接退出。`pipeline.py beauty --film <片>` 可单独查看。
- **19《蝎尾案》**：`cast_spec.json` 写 `"appearance_policy": "legacy"`，外观审计跳过；其定稿样板（houli 白色吊带大胸、mimi 侧身解两扣、lara 一字领低一点 + 大 2 号 + 一点乳沟）保留不改，复审图在 `out\19-蝎尾案\`。**美女 60% 比例不跳过**：2026-11-26 大宝要求重排关键帧，`beauty_ratio.py` 对 legacy 片也强制比例（只豁免外观硬项与 cleavage 负词检查）。

## GPU 退化与恢复（固化 2026-11-20）

单张 1536×864 / 26 步的健康基线是 **120–145 s**（带 2 张参考图）。

- **禁止连续 `/interrupt`**：一次以上打断会让 CUDA 上下文退化，同样参数掉到 10–15 分钟/张，严重时 `GPU is lost`。
- 发现耗时异常（>300 s 且 GPU 利用率长期不满）→ **只重启 ComfyUI 进程**，不要重启整机：

```powershell
Stop-Process -Id <ComfyUI pid> -Force
Start-Process -FilePath "D:\@kaifa\ComfyUI\python_embeded\python.exe" `
  -ArgumentList "-s","ComfyUI\main.py","--windows-standalone-build","--listen","127.0.0.1","--port","8288" `
  -WorkingDirectory "D:\@kaifa\ComfyUI" -WindowStyle Hidden
```

- 停掉 llama-server 之外，别开别的吃显存服务（桌面 + windows-mcp 占 1.5–2 GB，12 GB 卡只剩 10 GB 给模型）。
- 需要重出单张时直接 `--force` 重跑同 id：同 seed 同 prompt 会命中 ComfyUI 缓存（秒回），改过 prompt 才真正重算。

## 字幕（固化 2026-11-20）

- 微软雅黑 **68 px**（2026-11-21 用户定稿，原 64 px），黑色描边 **2 px**、**无阴影**、贴底居中（MarginV 64）。
- **一次只显示一行**：按标点（，。！？、；：）断句，每句一条事件；**字幕文本里不出现任何标点**。
- 单句超过 24 字按 24 字等分，保证一行不出框；时间按字数十等分（同一 chunk 内均摊）。
- 实现：`compose.py` 的 `split_sentences()` + `build_ass()`。

## 文字卡运镜（固化 2026-11-20）

中文标题 / 频道卡一律用 **`flat`** 模板：overscan = 1.0、scale 恒 1.0 + 0.05% 亚像素位移。其它模板的 OVERSCAN 是 1.15，起手就裁掉 7.5%，文字会被运镜带出画面。

## BGM（固化 2026-11-20）

铅黄 / 欧洲老电影解说固定用 `tupian\assets\bgm\铅黄 悲伤 Spirit_of_the_Dead.mp3`，音量 0.22，入 1.5 s / 出 2 s 淡变，`amix normalize=0` 不压人声。`compose.py --bgm ... --bgm-vol 0.22`。

## 内容红线：清凉镜头一律全景（固化 2026-11-20）

凡画面里有穿着清凉/性感的角色（浴巾、内衣、泳装、低胸、露肩背），**一律出全景**：

- 人物高度不超过画面 **1/3**，瓷砖、镜子、蒸汽、墙面等环境占主导；
- 出图时**不挂角色定妆参考图**，只挂场景锚点 —— 挂了定妆图模型一定把人物拉近成半身像；
- 需要露肤时优先给**背对镜头 / 侧身 / 剪影**，避免正面特写；
- 这条优先于"景别好看"，目的是过 B 站/抖音风控。

## 抖音打码版：定稿后必出的第二版（固化 2026-11-21）

**规则**：全片定稿（`film` 跑完）之后，必须再出一版 `*_抖音安全版.mp4`，抖音只发这一版。

- 信源 `build/censor_rects.json`：`{"段id/帧名": [[x,y,w,h], …]}`，坐标按 1536×864 关键帧量；只写**人眼确认过真露沟**的帧。
- 框位口径：压住乳沟且留 10–15% 余量，不碰脸、不碰字幕带（底部 200px）、不碰旁人；同帧多个女主各给一块。
- 命令：根 `pipeline.py` 目前没有 `censor` 子命令（09 片由旧 `tupian\pipeline.py` 完成，该入口已清除）；重做时按下面工序手工调用。
- 工序：`censor_cleavage.py` 写 `keys_safe/` → `render_motion.py --keys-dir keys_safe` 重渲命中段 → `compose.py` 混音（含 sfx）→ 无损 concat。
- **禁全自动**：NudeNet 的 `FEMALE_BREAST_COVERED` 会把米色/薄荷色衬衫的男角色、绿皮小恶魔误判成女性胸部，自动框位会糊掉男人胸口；本片实测 219 帧只有 7 帧真露沟，所以说"自动打码"省不了事，只会多一轮返工。
- 验收：抽帧看框位（`projects/<段>/qa_censor/*_cmp.jpg`）；打码版与原版时长、响度、字幕必须完全一致。
- **同一帧有多人时逐个过，别只看最显眼那个**：09/S11 三女主、10/S10 两位浴巾女就是两次退回的案例（S10 先只框了左面红发女，右面金发女漏了）。定框时按「人」列表核对，一人一块，缺一块重跑整段。

## 老片质感基调（全片锁定，2026-11-20 定稿）

**这是本片所有段落的默认底色，不再逐段商量**（`pipeline.json → post.baseline`）。一条画面上同时叠八样东西，缺一样就"不像老片"，多一样就"像滤镜"：

| 层 | 参数 | 作用 |
|---|---|---|
| 片门抖动 weave | `crop` 边距 4px + `sin(n/7)`/`cos(n/9)` 双频 | 过片时画框轻微游移 |
| 边缘磨损 edge_wear | `assets/film_wear.png`（88px 边带、op 0.85、随 weave 同步位移） | 四边一圈被压片板磨出的白口与碎屑 |
| 色散 rgbashift | rh=1 / bh=-1 | 胶片边缘色偏 |
| 暗角 vignette | PI/5 | 放映镜头渐晕 |
| 颗粒 grain | `noise=alls=24:allf=t+u` | 重颗粒（本片定档 24） |
| 浮尘 dust | `noise=alls=5:allf=t` | 每帧变化的小白点 |
| 高光光晕 halation | `gblur sigma=14 + brightness 0.06`，`screen 0.18` | 灯罩/玻璃/金属边缘泛光 |
| 放映机闪烁 flicker | Remotion `Shot.tsx`：`brightness(1+0.025sin+0.012sin)` | ±3.7% 亮度泵动 |

**明确不做**：贯穿画面的长竖划痕（`--scratches` 永久关闭）。用户看过两版都嫌假，改由"边缘磨损"承担脏感。

**叠加顺序**（`compose.py` 里的真实顺序，别乱调）：crop+weave → scale → rgbashift → vignette → grain → dust → **edge_wear overlay** → scratches(关) → halation → flicker → **subtitles 最后**。字幕放最后是因为磨损碎屑不能压在字上。

**边缘磨损怎么来的**：`python scripts/make_film_wear.py --band 88` 生成 1920×1080 RGBA 纹理——820 条贴边细口（长度 ≤60px，不出边带）、900 颗贴边碎屑、四角软磨白斑、260 个最外 22px 的压片板白点。要更重/更轻改 `--band`（60 轻，120 重），换 `--seed` 换花纹。**不要**用长竖线，一比就像划痕。

## 质感档位（grain + 划痕）

`pipeline.json` → `post.grain_levels`：light 11 / medium 18 / heavy 24（**本片定 24**），crf 25 输出（grain 24 用 crf 20 会飙到 85 Mbps）。

老胶片划痕（`compose.py` 默认**关**，`--scratches` 才开，**本片不用**）：9 条短竖线，位置 x 40–1880 / y 0–820 全随机，长度 110–540 px，宽度 0.8–1.8 px，亮度 110–200，每条只活 3–7 帧，`blend screen 0.32`。

**坑**：① `color=` 源是无限长，叠进 `filter_complex` 后必须给输出加 `-t`；② ffmpeg 表达式 `max()` 只吃两个参数，多候选要嵌套；③ `geq` 逐像素求值极贵，1080p 约 1.4 fps，别拿它跑长片；④ **别用 ffmpeg 的 gray 层 multiply 做闪烁**，YUV 单平面混叠会把整帧染绿，闪烁只能放 Remotion；⑤ 磨损 PNG 是静态纹理，必须跟 weave 一起位移，否则会"钉"在画面上像贴纸。

## 交付分发：分卷打包 + 逐卷上传（固化 2026-11-23）

定稿、`deliver` 之后，交付包按这套口径走，不要临时发挥：

- **打包**：`python pipeline.py pack --dir 01_保龄球馆尖叫女郎`，`out\_分卷\` 下按 300 MB 一卷（`7z a -tzip -mx0 -v300m`）；2.3 GB 交付目录 ≈ 8 卷。解包用 `7z x *.zip.001`。
- **上传**：一卷一次调用，一卷一个链接。**300 MB 是硬上限附近**，2.3 GB 整包、1.2 GB 单文件实测都直接超时，别试。
- **跨机落地**：目标机按链接把分卷下齐 → 按文件名顺序做字节拼接成单包 → `7z t` 校验（文件数、总字节要跟源目录一致）。
- **不要拿这些当公网直链**：豆包 CDN 短链（`aka.doubaocdn.com/s/…`）第三方服务器抓取被挡；飞书 `/file/<token>` 要登录；百度网盘“按链接上传”只吃公开直链且稍大就超时。要进百度网盘只能本地 `bdpan` CLI 直传。
- 交付目录只放成片/封面/发布信息；分卷包是传输中间物，传完可删。

## 命令

```powershell
python scripts/shots_from_voice.py --film "09-保龄球馆尖叫女郎" --to 37.15 --project "09_片头第一大段"
python scripts/gen_cast.py --project "09_片头第一大段" --only cast
python scripts/gen_keys.py --project "09_片头第一大段"
python scripts/render_motion.py --project "09_片头第一大段"
python scripts/compose.py --project "09_片头第一大段"
```
- 2026-11-20：`shots_from_voice.py` 修 `--from` 不生效的 bug（原先从全片第 1 句开始排，导致跨段时镜号/时码全错）。
- 新增 `make_film_wear.py` 与 `assets/film_wear.png`（淡档 60px/0.72）。

## 已固化的阶段 4 规则（2026-11-20）
- **帧分配必须按绝对时码**：`render_motion.py` 里每镜的帧数 = round((下一镜 start - base)*24) - round((本镜 start - base)*24)，把句间 0.1s 空隙并进前镜。禁止逐镜 round(dur*24)，那样 30 镜以上会丢 1 秒多、片尾变冻结帧。
- **分段合成必须用 `compose.py --from <段首> --to <段尾>`**：字幕时间轴整体减去段首偏移，配音 `-ss 段首`，BGM 与淡出按段长（不是绝对终点）算。
- **ffmpeg 位置兜底**：`ffmpeg_bin()` 依次查 环境变量 FFMPEG → PATH → WinGet 的 Gyan.FFmpeg 9.0.2 full build。电脑崩溃重启后 PATH 常丢 ffmpeg，compose 会直接崩。
- **ComfyUI 端口**：8188 有时绑不上（10013），改用 **8288**；静默启动走 `D:\@kaifa\ComfyUI\start_hidden.vbs`（wscript + cmd /c ... > comfyui_run.log，无窗口）。脚本一律用 `=http://127.0.0.1:8288`。
- **GPU 显存**：本机 llama-server 常驻约 8.5 GB，会挤爆 12 GB 卡；出图前先停它的进程，出完再起。
- **提示词红线（新增）**：霓虹/招牌一律写「空白灯管框、无任何字母」，否则模型会生成乱码字；单点近景若只挂定妆照，会被拉成影棚灰底，必须显式写环境和家具。
- **提示词红线（2026-11-20 复验）**：只要挂了带霓虹的锚点（scene_alley_ext 等），即使 prompt 没提招牌，模型也会自己补一块乱码霓虹。修法是 prompt 里显式写 `plain dark wall with NO neon tubes, NO sign frames, NO lettering`，并用 `--ids S04 S06a ... --force` 单张重出。
- **群像防复制**：写「four young people」这类笼统人数，模型会克隆同一张脸。必须逐人写清体型/发型/服装（heavyset in patterned shirt / tall skinny in navy polo with glasses / curly-haired in mint striped shirt / punk black hair in leather jacket）。
- **本片风控例外（2026-11-20 用户定）**：09 这部母片按原样出，不为平台风控缩人缩景；母片只在 B 站和外网发，抖音另走 `pipeline.py censor` 出的打码版（见下节），不再靠人工返工。其余片子仍按上面「清凉镜头一律全景」原规则。
- **段落边界只能取 `load_timeline()` 真值（2026-11-21 复验）**：句子时长是按字数比例切 chunk 的，不是等分。用等分表算边界会差 0.5–1.5 s，表现是上一段把末句切掉半句、下一段又把该句整段重做一遍（同一句在成片里念两遍）。取边界一律：

```powershell
python -c "import importlib.util;spec=importlib.util.spec_from_file_location('sfv',r'scripts\shots_from_voice.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);d,s=m.load_timeline('09-保龄球馆尖叫女郎');[print(i+1,x['start'],x['end'],x['text'][:20]) for i,x in enumerate(s) if 429<x['start']<436]"
```

  `--from` 要比上一段末句的 end 大 0.1 s 才会被 `end <= t0+0.01` 跳过；等于边界值时那句会被重复算进来。
- **parts 必须跟着所属句一起写**：把长句的第二段单独写成一条 `"sentence": ""` 的条目，会被当作新的一句去吞下一句时间，结果是镜数与句数错位、长镜头超过 5 s。正确写法是一条 item 带 `parts: [ {...}, {...} ]`，且 item 上的 shot_size/move/visual/prompt 要么删掉、要么与 parts[0] 一致。

## 提示词红线补充：多人镜头会"越写越多"（2026-11-21 复验）
- 写 `exactly two people, no other people` 也可能出三个：**出门/进门、拽人、贴门缝看**这类"有人在外面"的动作最容易让模型再克隆一个同款角色。
- 有效压法：改成 **medium two-shot / 半身双人镜**，两人占满画面，动作写"两人一起进门"，并显式写 `nobody outside the door`、`no third figure`、`no duplicate faces`。
- 广角 + 门口机位是复发高发区，宁可换机位也不要硬压人数。

## 配音返工：参考音色缺失时的兜底（2026-11-21）
- 契约里的 `dabao3.wav` 可能不在本机；**可从该片已成 `配音.wav` 切 5–7 s 干净段当参考音色**，提示文本用被切组原文即可继续克隆，音色一致。
- 本地 GPT-SoVITS 根目录现为 `D:\@kaifa\PeiYin\GPT-SoVITS`（默认写死的 `D:\@佳康顺矩阵\@工具\GPT-SoVITS` 已不存在）。
- venv 里 torchaudio 2.x 读 wav 会靠 torchcodec（DLL 常加载失败）。跑之前先打 soundfile 补丁：把 `torchaudio.load` 换成 `soundfile.read` 包装；脚本调用用 venv 的 python（系统 python 没有 soundfile）。
- 换读音只改同音字/换词，合成后 `atempo` 拉回原组时长再原位替换 `voice_groups\trim\*.wav`，concat 重建后总长必须与原 `配音.wav` 完全一致（时间轴不动）。
- 改词会牵动字幕：同时改 `voice_peiyin.json` 与对应 `voice_groups\g0xx.json` 的 text，并重合成对应段落，否则字幕与配音不一致。

## 配音验收：两字级漏读必须抓（2026-11-24 固化）
- 旧验收 `voice_asr_check.py` 默认 `--min-span 3`，**两字漏读会放过**（"玛德""下个""是谁"）。一律跑 `--min-span 2`。
- 组尾被截是系统性问题，不是个别句子：合成后按 `配音.wav` + `voice_peiyin.json` 的时码切片逐句转写，漏字就整片重合成。
- 修复路径：`python pipeline.py voice --film <片> --rebuild` → `scripts\voice\rebuild_voice.py`。它按原 104 条分句原文逐条重合成，每组合成完立刻单组转写验收（两字级），不合格当组重来；trim 阈值 300、pad 60 ms（旧版 600/10 ms 会切掉软起音）；最后重拼 `配音.wav` 并重写 `voice_peiyin.json`。
- 配音时长一变，时间轴必须整条重排：`pipeline.py segments` 先重算段边界 → `storyboard --segment` 八段重跑 → `motion` → `compose` → `film`。段边界只认 `films\<片>\build\story_segments.json`，不许再把时码写死在脚本里。
- 验收口径：重跑 `scripts\voice\check_by_time.py --min-span 2`，必须是 `0 组有问题`。

## 音效轨（2026-11-21 二次修订：只留关键处、只用实录）
- 原则：普通场合不加音效。只铺用户点名的几类——浴室/花洒水流、笑声、脚步声、尖叫/惨叫、倒地/放倒/摔。
- 库：**项目内** `assets\sfx`（已拷入人声/水声/脚步/CC0 实录；不再读 `D:\@kaifa\@\音效素材`）。实录拟音含 Kenney CC0：footstep-concrete/wood、punch-soft/hit、water-drop、door-creak、cloth。不要用程序合成的拟音（用户已否决，效果差），`人造_电影拟音` 已删。
- 铺轨（2026-11-24 改版）：`scripts\sfx_build_film.py`（`pipeline.py sfx --film …`）分两层——
  1) 环境床：低频车体轰鸣 + 轨缝咔哒 + 车外风雪（本机没有实录火车素材，所以这一段用程序化噪声合成，只做背景床，音量压在 −22 dB 左右）；
  2) 点位 foley 全部用**实录**：笑声/尖叫/惨叫/脚步/门轴/关门/砸击/落水/水滴（`assets\sfx`），按镜头画面关键词落点，单镜最多 2 个元素。
- 混流（2026-11-24 改版）：不再单独 remux，改由 `compose.py` 直接三段混音——人声 + BGM(0.22) + sfx(`--sfx-vol 0.55`) → `loudnorm=I=-14:TP=-2.0` → `volume=0.6dB` → `alimiter=limit=0.80`；导出后必须复测，真峰 ≤ −1.0 dBTP。
- 音效轨文件落在 `projects\<段>\sfx.wav`（段内相对时码，48k 单声道），compose 发现即自动混入。
- **笑声必须听得出**：浴室戏的水底噪会盖住笑声，`laugh()` 先按峰值归一到 0.75，笑声元素在含水镜里延后到镜内 +1.85 s 落点（约全片 4.5–5.6 s），增益 0.40；验收看 stem 该窗口 peak ≥0.35。
- 多音字（2026-11-21 定稿）：
  - 同行 = **háng**（道上同行，同航改读）；
  - 一行五人 = **xíng**（一支队伍、一形改读；**不是** háng）；
  - 打烊 = **yáng**（打羊改读）。
  三处都用同音字改读，字幕保持正确书写；改完必跑 FunASR 复核。

## 音色统一（2026-11-21 固化）
- 本线所有配音（含返工、补句、改读音）**只允许**用标准音色 `D:\@kaifa\PeiYin\GPT-SoVITS\voices\dabao\ref_dabao3-1.wav` + `ref_dabao3-1.txt` 提示文本；`voices\dabao\preset.json` / `preset.cut5.json` 的 `voice.ref_audio_path`、`prompt_text` 必须指向它，`verified_at` 随改随记。
- 用本片 `配音.wav` 切片兜底只是"标准音色不在本机"的临时办法；一旦标准 wav 可用，**已兜底的组必须重合成替换**（`voice_groups\trim\g0xx.wav` 覆盖，`.orig.wav` 留档）。
- 换音色后重建 `配音.wav` 总长必须仍是时间轴总长（本片 641.393 s），再重合成受影响的段、重铺音效、重拼全片。
## 片尾评论段镜头配比（2026-11-21 用户定）
- 片尾"评论/收尾"段不要只排剧情收束镜头：**多排美女素材**（女主/配角的高光、慢镜、回眸、笑闹），持续拉停留与完播。
- 做法：评论段落的分镜表按"每 2–3 句插一个美女镜头"排；素材优先从本片已出的高颜值键帧里选，不够再补按 `cast_spec.json` 定妆重出，人物不与前面撞脸。
- 与"清凉镜头一律全景"并行：性感镜头仍用全景/缩小人物，避免平台风控。

## 提示词控制（2026-11-28 复验，02《你的恶习是密室》）

- **领口收放**：Qwen 对 `scoop neckline + cleavage` 会系统性画深（同一个 seed 改措辞也压不住）。
  要"露一点、不太多"时用方领横切：
  `a straight square neckline cut horizontally high across the chest, the fabric covering the top of the bust completely, only a narrow sliver of skin below the collarbones`；
  要"浅乳沟"就用 `a rounded scoop neckline cut across the top of the bust, showing a moderate but clearly visible line of cleavage`。
  照着大宝的参考图（绿裙+米开衫）那张的措辞最稳：`cream knitted twinset cardigan over a dark forest-green dress`。
- **睡裙/床戏防露腰**：写 `long sleeves, covering her to the waist` / `a high round neck`，
  否则模型会给短上衣+露腰（02 片 S02a 因此重出过一次）。
- **镜中窥视类镜头**：只写 "a pair of eyes in the dark gap" 画不出来；要写
  `two small bright eye-reflections in the black gap, unmistakably a watcher in the dark, the eyes the only highlight`。
- **衣色去白**：女主和女配同时在场时，女主的白色系会被女配撞掉；主裙改 `deep wine-red`、
  泳池改 `pale dusty-blue`、睡裙改 `pale dusty-rose`，围裙改 `muted olive`，开衫改 `camel`。
- **`gen_keys` 读 `shots.json`**：改 `content.json` 的 prompt / cast 后必须重跑该段
  `pipeline.py storyboard --segment S0x`，`keys --ids ... --force` 才会用上新 prompt。
- **定稿槽位**：`gen_keys` 只认 `cast\<id>_a.png` / `scenes\<scene>_a.png`；定稿就是覆盖 `_a`。
