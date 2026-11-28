# tupian 管线 runbook（2026-11-25 重写）

> 现行唯一入口是根 `pipeline.py`。本文件只保留引擎阶段、产物与故障索引；完整十三步契约与门禁见根 `D:\@kaifa\Alan\SKILL.md`。

## 阶段与产物

| 阶段 | 根命令 | 产物 |
|---|---|---|
| 分镜 | `storyboard --segment <id>` | `projects/<段>/shots.json`、`分镜表.md` |
| 定妆 | `cast --project <段>` | `projects/<段>/cast/*.png` |
| 锚点 | `anchors --project <段>` | `projects/<段>/scenes/*.png` |
| 关键帧 | `keys --project <段>` | `projects/<段>/keys/*.png` + `review/` |
| 审查 | `review --project <段>` | 接触表 + `审查.md` + `review.json` |
| 音效 | `sfx --film <片>` | `projects/<段>/sfx.wav` |
| 运镜 | `motion --project <段>` | `projects/<段>/out/<段>_silent.mp4` |
| 合成 | `compose --film <片> --project <段>` | `projects/<段>/out/<段>_1080p24.mp4` |
| 拼片 | `film --film <片>` | `out/<片>.mp4` + 自动响度验收 |
| 交付 | `deliver --film <片>` | `out/<片>/`（成片 + 封面 + 发布信息） |

## 段边界

- `films/<片>/build/segment_plan.json`：每段 `id`、可选 `project`、`start_sentence`（1-based 句号）。
- `pipeline.py segments --film <片>`：读 `voice_peiyin.json` 计算实测时码，写 `story_segments.json`。
- 配音一变先跑 `segments`，再 `storyboard --segment`；`compose`/`film` 强制读 `story_segments.json`。

## 质感链（compose.py）

片门抖动 4px → 边缘磨损 60px/0.72 → 色散 1px → 暗角 → 颗粒 24 → 浮尘 → 光晕 → 闪烁 → 字幕最后；禁长划痕。画幅 1536×864 出图，交付 1920×1080 / 24fps。

## 常见故障

- `refs=0` 报 `[REF_MISS]`：锚点/定妆参考图没挂上，不是模型问题。
- 单张 >300 s：只重启 ComfyUI 进程，别连续 `/interrupt`。
- Remotion 渲染失败：先跑 `render_motion.py --dry-run` 看 `segment.json` 与 keys 路径。
- 拼片后真峰 > −1.0 dBTP：按根 `SKILL.md` 用 `volume+alimiter -c:v copy` 压后再 `loudness --file` 复测。
- 旧成片被播放器占用：另存新名再交付，删不掉的记下来，别硬来。
