# PeiYin / dianying 管线配音契约（Alan 侧）

Alan 的成片配音默认走 PeiYin 的 dianying 管线（dabao 克隆音色），不在 Alan 侧另养一套音色参数。
本文件是 2026-11 同步过来的最新参数与阅读约定；改参数一律改 PeiYin 的 preset，不要改这里抄一份。

## 一条命令

```powershell
# 推荐：走 Alan 的编排（自动把配音稿、元数据放对位置）
python scripts\edit\alan_edit.py voice --work "<片目录>" --backend peiyin
```

等价于直接调 dianying 管线：

```powershell
D:\@kaifa\PeiYin\GPT-SoVITS\.venv\Scripts\python.exe -X utf8 `
  D:\@kaifa\PeiYin\GPT-SoVITS\dabao_tts.py `
  --text-file "<片目录>\build\配音稿.txt" `
  --out "<片目录>\配音.wav" --force
```

- 产物：`<片目录>/配音.wav`（pcm_s16le 44.1kHz 单声道）+ 同名 `.json`（分段与生效参数）；
  `voiceover.py` 会把 json 挪到 `build/voice_peiyin.json`，片目录根只留 wav。
- dianying 引擎会自动拉起本机 GPT-SoVITS 服务，首次约 1 分钟，之后逐段合成。

## 锁定参数（`voices/dabao/preset.json`，2026-11 定稿）

| 项 | 值 |
|---|---|
| 模型 / 音色 | gpt-sovits-v5turbo / `dabao`（艾伦男声） |
| speed | 1.0（固定，不要用 `--speed` 另设） |
| temperature / top_p / top_k | 0.9 / 0.9 / 20 |
| repetition_penalty | 1.3 |
| fragment_interval | 0.2 s |
| max_chunk_chars / split | 150 字 / cut1 |
| 句间保留静音 keep_gap | 100 ms |
| 可压缩静音判定 min_gap | 150 ms |
| 静音阈值 / 噪声门 / 门内保留 | -40 dB / -33 dB / 0.3 |
| 段间补 gap | 20 ms |
| 采样 / 格式 | 44.1 kHz 单声道 / wav |

`build/voice.json` 的 `params` 会记录本次实际生效值（engine/model/speed/temp/top_p/top_k/rep/fragment/max_chunk/gap/gate），排障先看它。

## 配音前读法门禁（2026-11 固化，硬门禁）

`voice` 步骤合成前必跑 `scripts/edit/pronounce_gate.py`，核对 `build/配音稿.txt`：

```powershell
python scripts\edit\alan_edit.py pronounce --work "<片目录>"      # 单跑
python scripts\edit\alan_edit.py voice --work "<片目录>" --backend peiyin   # 自动先跑门禁
```

产物：`build/pronounce_gate.md`（逐条核对表：正确读法 + 段号 + 处理）、`build/pronounce_gate.json`、`build/pronounce_fixes.json`（累计改写记录）。

- **自动改写**（只改 `build/配音稿.txt`，不动片目录定稿）：阿拉伯数字→中文；词库里带 `fix` 的歧义词（`看宅子的`→`守宅子的`、`应下了`→`答应了`）。
- **硬项拦截**（退出码 2，配音停下）：数字残留 / 英文未音读 / CJK 扩展区生僻字 / 间隔号不在两个汉字之间。
- **软提示**：多音字、成语、生僻字逐条给正确读法，不改词，供人确认。
- 词库 `references/pronounce_lexicon.json`（polyphone / idiom / rare / names 四组），新踩的坑往里加，改完重跑。
- 放行：`--skip-pronounce-gate`（只在明确知道某项读法没问题时用）。
- 稿子「一句一行不带句号」，`read_script.py` 会自动在行尾补「。」，否则 TTS 没有停顿点、只能按 150 字硬切。
- 门禁还会把汉字之间的空格转成「，」：TTS 读不到空格，靠空格分顿的长串会被模型整句跳读。

## 跳读与短组重建（2026-11-18 定稿）

v5turbo 一次推 150 字时，短句密集的稿会整句漏读（本片 34 段里 16 段有漏，「还有个胆大的姑娘 直接跳上桌子」整句没读）。字数/时长比对看不出来（漏句后语速照样落在 6 字/秒附近）。

- 先修停顿：汉字间空格→逗号（门禁自动做）。
- 再短组重建：`python scripts/edit/voice_groups_resume.py --work "<片目录>" --group-chars 45` → 每组 ≤45 字单独合成，组间 100ms；本片 110 组、680.4 s。
- **必须分批**：本机环境十来分钟会回收子进程（TTS 服务一起没），一次 110 组跑不完。脚本每组落 `build/voice_groups/gNNN.wav`，`--budget-seconds` 到点保存进度退出（3=预算到点、4=还缺组），下次跳过已完成的组，全齐后自动裁首尾静音（阈值 600、补 10ms）+ 拼接 + 写 `voice_peiyin.json`/`voice.json`。已合成的组可复用，单组重配就删掉 `gNNN.wav` 和 `trim/gNNN.wav` 再续跑。
- **顽固句换切句法**：默认 `text_split_method=cut1`（凑四句一切）会把多句并成一次推理，个别句子（本片第 33 组「他不敢报警，更不敢让探长知道」固定吞「报警，更不」）怎么重配都漏。用 `--preset "D:\@kaifa\PeiYin\GPT-SoVITS\voices\dabao\preset.cut5.json"`（按标点逐句切）单独重配该组，实测一次就补齐，参数/音色不变，只是停顿略多。

## 配音 ASR 自检（交付前必跑）

```powershell
python scripts/edit/alan_edit.py check --work "<片目录>"
D:\@kaifa\PeiYin\GPT-SoVITS\.venv\Scripts\python.exe -X utf8 `
  scripts\edit\voice_asr_check.py --work "<片目录>"
```

- FunASR / faster-whisper 只装在 PeiYin 的 venv，Alan 侧系统 python 会报缺依赖；`check` 步骤自动借那个 venv 跑。
- 逐组转写 `build/voice_groups/trim/gNNN.wav` 并与该组文本比对，输出 `build/asr_check.json`；有漏读退出码 2，按报告重配。
- 三条铁律：① 不要整篇一次转写（长音频会丢字，本片第 25/26/61/62/109 组被误报，单独切出来全在）；② 中文优先 FunASR Paraformer（whisper 对叠词/生僻词误听多）；③ 比对前繁体→简体（opencc）+ 人名谐音归一（幂幂/玛德/侯丽/谢特），漏读片段与实听片段读音近似（pypinyin 0.8）即放行。

## 阅读约定（写作与改稿都要遵守）

- **数字写中文**：一九七一年、十三个人、第九十四，不写 1971 / 13 / 94。
- **外国人名连读**：引擎把「·」当断句点，每个点多停约 0.2 s。合成前 `strip_name_dots` 会自动删掉夹在两个汉字之间的间隔号，`马里奥·巴瓦` 读作「马里奥巴瓦」。**稿子里照常写「·」用于显示**，不要把去点后的名字写进源稿。
- **段首/段尾独立短句要并句**：`先交代一下背景。` `重头戏在这儿。` 这类短句容易被整句吞掉，TTS 稿里改成逗号并入后一句。
- **英文缩写/片名按中文音读**：必要时在 PeiYin preset 的 `speak_fixes` 里加一条替换（如 IndieWire → 独立连线），别在稿子里写英文让模型猜。

## 交付前核对（必做）

0. 先看 `build/pronounce_gate.md`：硬项 0、数字已转中文、人名标注为连读；核对表随配音一起留档。
1. 读 `build/voice_peiyin.json` 的 `chunks[].spoken`：应无「·」残留，人名连续。
2. 每段字数与时长比对：字数明显偏少的那段就是被吞了，改文本重配。
3. 需要质检门禁时加 `--check`，跑 `PeiYin\scripts\check_dabao_audio.ps1`。
4. 试听开头 20 秒 + 抽听人名/人名密集处。

## 可选：段落模式

```powershell
python scripts\edit\alan_edit.py voice --work "<片目录>" --backend peiyin --paragraph-gap-ms 200
```

走 `PeiYin\scripts\synthesize_dabao_paragraphs.py`：按空行切段、每段单独合成再拼，段间留固定停顿，长片分节呼吸感更好。默认 `0` = dianying 直连（一次成片，停顿全走 preset）。

## 环境

- PeiYin 根目录默认 `D:\@kaifa\PeiYin`，可用 `--peiyin-root` 或 `PEIYIN_ROOT` 覆盖。
- 需要本机 GPT-SoVITS（`GPT-SoVITS\dabao_tts.py` + `.venv`）与 ffmpeg（preset 里的 `runtime/ffmpeg.exe` 优先）。
- 音色参考音频是 Git LFS 文件，缺失时引擎会直接报错，别静默降级到别的音色。
