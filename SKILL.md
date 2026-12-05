---
name: alan-chutu
description: Alan 出片唯一管线 chutu——定妆(人给)→解说稿→配音→时码→切镜→关键帧(公司4 ComfyUI)→审查→音效→运镜渲染→油管版→抖音换帧版→交付/封面/发布。当用户说"出片/做这个片/按管线跑/切分镜/出关键帧/抖音版"时使用。锚点图、donghua、seedream 会话出图等旧路线一律不再使用。
version: 3.0.0
author: 大宝
platforms: [windows]
---

# chutu — Alan 唯一管线

一台片只走这十二步，没有第二条路径：

```
定妆(人) → 解说稿 → 配音 → 时码 → 切镜 → 关键帧 → 审查 → 音效 → 运镜渲染
        → 油管版 → 抖音换帧版 → 交付/封面/发布信息
```

入口只有 `D:\@kaifa\Alan\tools\chutu\chutu.py`。下游阶段用 `chutu.py stage <x>` 转给 `pipeline.py`。

## 解说稿写法（先读风格模型）

步骤二「解说稿」不许凭空发挥，必须先读 `docs\口播稿风格模型.md`，按其骨架与自检八条写：

- 声线二选一：艾伦（资料控/技术癖/收藏夹盘点）或 艾薇（画面陪伴/情绪反应/粉丝互动），一篇不混。
- 句子：短句换行一行一意（约 11–12 字/行），或长段落逗号流（≤120 字必须断），句号只在段末。
- 每 3–5 句一次反应（吐槽/外号/自嘲/点观众）；转折用口语词（就在…的时候/眼看/结果/没想到/竟然/好家伙），禁书面连词。
- 结尾三件套：CTA + 下期预告 + 落款（艾伦`偶要去遛狗则 明朝会`／艾薇`记得要打开小铃铛哦，么么哒`）。
- 语料原文：`艾伦和艾薇口播稿-新\01 口播稿`（检索用 `_utf8\01 口播稿`），词库：`02 文案词库`。

## 机器分工（不可交叉）

- **人**：给 TY 人物定妆（每人 4–6 张，正/侧/半身/全身/脸特写）。定妆是身份基准，不做 AI 重新生成。
- **TY**：稿件、配音、时码、切镜、分镜表、派单、审图、渲染、成片、两版、交付、封面文案、发布信息。
- **公司4**：ComfyUI `qwen-image-2.1-turbo` 出关键帧与封面；参考图裁切。**任何时刻只允许一个 ComfyUI 进程**，重启前后都要 `chutu.py doctor` 确认单实例。
- **公司2**：定妆暂存。**云主机 vm**：运镜渲染。

## 四条分镜宪法

1. 电影级分镜，母本 Cat People (1982)；偷窥视角、框中框、长焦压缩、冷蓝月光+单一暖光；**人物绝不看镜头**。
2. **全片不能有空镜**，每帧必须有真人入画。
3. **亲热桥段一律全景带环境**，女方动作写"抓住男人的手"。
4. **2–4 秒一镜按时码切**，镜号由 `split` 生成，md 与 json 同源导出，禁止手编。

## 命令

```powershell
python tools\chutu\chutu.py split   --codec <时码.json> --out shots_src.json [--merge "8,101,102"] [--blocks "1-2:3,92-93:2"]
python tools\chutu\chutu.py build   --src shots_src.json --plan plan.json --gen shots_v2.json --md 分镜表.md
python tools\chutu\chutu.py refs    --codes houli_h1 --presets waist,face,legs      # 公司4
python tools\chutu\chutu.py run     --gen shots_v2.json --out <目录> --batch 10     # 公司4
python tools\chutu\chutu.py check   --src shots_src.json --gen shots_v2.json --md 分镜表.md --out <目录>
python tools\chutu\chutu.py variant --gen shots_v2.json --out shots_v2_douyin.json --name "片名"
python tools\chutu\chutu.py stage   sfx|motion|film|douyin|deliver|cover|publish --film <片>
python tools\chutu\chutu.py doctor
```

## 出图固定参数

- 1024×576，8 步，CFG 1.0；参考图 **≤2 张**（`c_<码>_<景别>.png` + `<码>_face.png`）。
- 耗时基准：t2i ≈42s / 1 参考 ≈60s / 2 参考 ≈63s / 3 参考 ≈216s（禁用）。
- 景别配画布：脸→`face`，半身→`upper`，腰手→`waist`，小腿→`legs`，脖→`neck`；`pad_*` 只在人物占满画幅时用（会锁死姿态）。
- 一批 6–10 张，出完立刻审；返工 `--force --seed-offset`。

## 两个版本

1. **油管 / B 站版先出**：深 V、裸背、裸肩可以，**不露点**。
2. 第一版定稿后做抖音安全版：`variant` 扫出带"露"的镜 → 换不露景别重出 → 写入 `films\<片>\safe_overrides.json` → `stage douyin`。**只换帧，不重剪**。

## 硬门禁

- 稿：重复词/赘述/错词/多音字不过不许配音。
- 配：≤45 字短组，逐组 FunASR，漏读=0。
- 分镜：2–4s、无空镜、无人看镜头、镜号连续。
- 关键帧：参考图 ≤2、尺寸 1024×576、出完即审。
- 版本：抖音版必须在油管版定稿之后。
- 交付：成片 + 4:3/3:4 封面 + 发布信息.txt。

## 禁止

- 禁止启用锚点图 / donghua / seedream 会话出图等旧路线（已归档到 `docs\_归档_旧管线_2026-12-02.zip`）。
- 禁止公司4 同时跑两个 ComfyUI；杀进程前先看父子关系。
- 禁止手编镜号、手改 md 或 json 单边。
- 禁止把定妆重画成"差不多的另一个人"。
- 禁止抽成片帧拼封面文字。
