# chutu — Alan 项目唯一管线（v2，2026-12-02 定稿）

> 本文件取代此前所有管线文档：锚点图路线、donghua 管线、一次性 build_epNN 脚本、seedream 会话出图口径，全部废止（备份见 `docs\_归档_旧管线_2026-12-02.zip`）。
> 以后 Alan 的片只有一种做法：**时码切镜 → 关键帧（ComfyUI 公司4）→ 运镜渲染 → 两个版本**。
>
> **公开仓库范围**：只含 chutu（split / build / refs / run / check / variant / doctor）。`stage` 指向的 `pipeline.py` 与 `tupian/` 引擎是私有实现，不在公开仓库内。

---

## 0. 两条铁律

1. **两台电脑分工**，不交叉：定妆在人手，出图在公司4，其余全在 TY。
2. **全项目只有一个 ComfyUI 进程**，公司4 上永远不许开第二个。

---

## 1. 谁干什么

| 机器 | 角色 | 负责 |
| --- | --- | --- |
| 人 | 定妆 | 给 TY 11 张以内人物定妆（每人 4–6 张：正/侧/半身/全身/脸特写），像素即身份基准 |
| TY | 大脑 | 解说稿、配音、时码、切镜、分镜表、备参考、派单、审图、运镜渲染、字幕、合成、两个版本、交付、封面文案、发布信息 |
| 公司4 | 手 | ComfyUI（qwen-image-2.1-turbo）出关键帧、出封面；参考图裁切；**只跑一个实例** |
| 公司2 | 仓库 | 定妆原图暂存（`D:\BaiduSyncdisk\19 最近待办\@Alan\`） |
| 云主机 vm | 渲染加速 | 运镜渲染，成品回传 TY |

数据流单向：定妆 → TY（切片备画布）→ 公司4（出图）→ TY（审图、渲染、成片）。

---

## 2. 十二步（唯一流程）

```
定妆(人) → 解说稿 → 配音 → 时码 → 切镜 → 关键帧 → 审查 → 音效 → 运镜渲染
        → 成片·油管版 → 抖音版(换帧重渲) → 交付/封面/发布信息
```

| 步 | 谁跑 | 命令 |
| --- | --- | --- |
| 1 定妆 | 人给图 | 拷到 TY `原片\<片>\@定妆\`，规范命名 |
| 2 稿 | TY | `pipeline.py script --film <片>` |
| 3 配音 | TY | `pipeline.py voice --film <片>` → 时码 json |
| 4 时码 | TY | 配音工具产出 `…配音时码.json`（102 组左右） |
| 5 切镜 | TY | `python tools\chutu\chutu.py split --codec …时码.json --out …shots_src.json --merge … --blocks …` |
| 6 分镜表 | TY | `chutu.py build --src … --plan plan.json --gen shots_v2.json --md 分镜表.md` |
| 7 关键帧 | 公司4 | `chutu.py refs` + `chutu.py run --batch 10` |
| 8 审查 | TY | `chutu.py check` + 逐批看图，返工 `--force --seed-offset` |
| 9 音效 | TY | `chutu.py stage sfx --film <片>` |
| 10 运镜渲染 | TY / vm | `chutu.py stage motion --film <片>` |
| 11 油管版 | TY | `chutu.py stage film --film <片>` |
| 12 抖音版 | TY | `chutu.py variant …` → `chutu.py stage douyin --film <片>` |
| 13 交付 | TY | `chutu.py stage deliver / cover / publish --film <片>` |

`chutu.py stage <x>` 只是把请求转给 `pipeline.py <x>`，保证**入口只有一个**，下游能力不重复实现。

---

## 3. 分镜宪法（四条，违反就重出）

1. **电影级分镜**：母本 Cat People (1982)，施拉德导演 / 贝利摄影。偷窥视角、框中框、长焦压缩浅景深、冷蓝月光配单一暖光、人物贴画框边缘。**人物绝不看镜头、不与观众对视。**
2. **全片不能有空镜**：每一帧都必须有真人入画。纯景别镜头也要带背影、手、脚、肩。
3. **亲热桥段一律全景带环境**：床、窗帘、烛台、画都进画；女方动作写"抓住男人的手"，不写"手放自己胸口"。
4. **2–4 秒一镜，按时码切**：镜号由 `chutu split` 生成，md 与 json 同源一次导出，禁止手编。

---

## 4. 出图参数（固定，不试别的）

- 模型 `qwen-image-2.1-turbo`，1024×576，8 步，CFG 1.0。
- **参考图 ≤2 张**：`c_<定妆码>_<景别>.png` 裁切画布 + `<定妆码>_face.png`。
- 耗时基准：t2i ≈42s；i2i 1 参考 ≈60s；2 参考 ≈63s；**3 参考 ≈216s（禁用）**。
- 一批 6–10 张，出完立刻审。返工必带 `force` + 换 seed。

景别→画布对应表：

| 镜头 | 画布 |
| --- | --- |
| 大特写/脸 | `c_*_face` |
| 半身/肩颈 | `c_*_upper` |
| 腰/手/坐姿 | `c_*_waist` |
| 小腿/脚踝/地板 | `c_*_legs` |
| 脖子/下颌（无眼） | `c_*_neck` |
| 全身占满画幅 | `pad_*`（**会锁死姿态，慎用**） |

---

## 5. 两个版本（2026-12-02 定）

- **第一版 = 油管 / B 站版**：深 V、裸背、裸肩都行，**只守一条：不露点**。
- 第一版**定稿之后**才做第二版：只把带"露"的关键帧换掉，其余帧不动，重渲相关段，出独立成片。

```powershell
# 1) 扫出要换的镜（深V/裸背/睡裙/乳沟…）
chutu.py variant --gen shots_v2.json --out shots_v2_douyin.json --name "04-豹妹"
# 2) 这些镜的 refs 换成 upper / neck / face（不露的景别），force + 换 seed 重出
chutu.py run --gen shots_v2_douyin.json --out D:\@kaifa\outputs\04bao\v2_safe --force
# 3) 按段填进 films\<片>\safe_overrides.json，然后一键出抖音版
chutu.py stage douyin --film <片>
```

- 抖音版**不重做分镜、不重配音、不重剪**，只换帧。
- `safe_overrides.json` 由 `chutu variant --overrides` 生成骨架，段工程名要按 `films\<片>\build\story_segments.json` 填。
- 两版共用一套运镜与字幕，只换底图。

---

## 6. 封面（公司4 出，不拼字）

- 2048×1536（4:3）+ 1536×2048（3:4）两张，**主标直接画进图里**，不用 `drawtext` 抽帧拼字。
- 红色毛笔主标、无副标无署名；人物仍是偷窥视角，不看镜头。
- 走 `chutu.py stage cover --film <片>`，产物进 `out\<片>\`。

---

## 7. 今天踩的坑（15 条，全部已解决）

| # | 坑 | 结论 |
| --- | --- | --- |
| 1 | 手编镜号 | 镜号只由 `split` 输出；错一次全片错位 |
| 2 | 只用 pad 全身画布 | 人物只占 324px，脸被重画；改用裁切画布 |
| 3 | pad 锁死姿态 | 要拍小腿却画出站姿全身 |
| 4 | 3 张参考 | 216s/张，167 镜要 10 小时 |
| 5 | 看镜头高发 | 纯侧脸 / 纯背影 / 无眼特写，三种解剖解 |
| 6 | 空镜 | guard 写死"必须有真人入画" |
| 7 | 黑豹出花豹 | 写"纯黑无斑点、不是花豹/猎豹" |
| 8 | 亲密动作歧义 | 全景带环境 + 抓男人的手；不确定先问 |
| 9 | 双 ComfyUI 实例 | 父子互杀把 8188 弄挂；只允许一个实例，`doctor` 先看 |
| 10 | 队列空但在跑 | 挂死的 kf04 子进程要手动 kill |
| 11 | skip 逻辑 | 返工不加 force 等于没跑 |
| 12 | 成功行正则 | `\[ok\]\s+(.+?\.png)` |
| 13 | 前台超时 | 长任务走后台 + 轮询 |
| 14 | 音组不可切 | 极少数 >4s 长镜允许，check 标 warn |
| 15 | 场景与文案冲突 | 时间/天气/光写进 body，别让模型自由定 |

---

## 8. 交审清单

- [ ] 镜号与 md 一致，无跳号
- [ ] 脸是定妆本人
- [ ] 没有一个人看镜头
- [ ] 有真人，不是空镜
- [ ] 景别与 md 一致
- [ ] 时间/光/天气与文案一致
- [ ] 动物品种毛色正确
- [ ] 亲热镜头＝全景＋抓男人的手
- [ ] 1024×576，无文字无字幕

---

## 9. 文件位置

```
D:\@kaifa\Alan\README.md                     项目总说明（本管线的对外入口）
D:\@kaifa\Alan\SKILL.md                       chutu 契约（给 agent 看的执行规范）
D:\@kaifa\Alan\tools\chutu\chutu.py           管线主脚本
D:\@kaifa\Alan\tools\chutu\chutu.md           本文档
D:\@kaifa\Alan\原片\<片>\@定妆\                人给的定妆
D:\@kaifa\Alan\原片\<片>\…配音时码.json        输入
D:\@kaifa\Alan\原片\<片>\shots_src.json        切镜（镜号来源）
D:\@kaifa\Alan\原片\<片>\plan.json             画面/景别/参考图
D:\@kaifa\Alan\原片\<片>\shots_v2.json         出图清单
D:\@kaifa\Alan\原片\<片>\分镜表_<片>_v2.md      人看的表
D:\@kaifa\outputs\<片代号>\v2\S001.png …       油管版关键帧
D:\@kaifa\outputs\<片代号>\v2_safe\           抖音版换帧
D:\@kaifa\ComfyUI\scripts\chutu.py             公司4 部署副本
```

`check` 四查：镜号连续 / 时长 2–4s / 参考图 ≤2 / 成品 1024×576。
`doctor` 三查：六个脚本在位 / ComfyUI 单实例 / 显存余量。
