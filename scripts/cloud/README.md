# Alan 云主机 · 按量计费 + 定时开关机

一套"只在有活干的时候花钱"的调度：窗口内、队列里有作业才开机；跑完立刻关机；本机兜底防空转。

## 怎么做到省钱

三层防线，任何一层生效都能停止计费：

1. **云上自关机（主路径，最快）**：开机时 AutoDL 执行 `boot.sh`，跑完队列自己调 `power_off`，通常比本机发现快 1-3 分钟。
2. **单次时长上限（硬兜底）**：本机调度器发现实例已跑满 `max_run_hours`（默认 8h）就强制关机，防止云上脚本卡死、ComfyUI 死循环。
3. **工作窗口（软约束）**：默认 08:00–23:59 允许开机；离开窗口超过宽限（默认 60 分钟）就关机。

再加两条防傻逻辑：**队列空不开机**、**距上次开关机太近不动手**（防抖，避免 API 失败后疯狂重试）。

## 文件

| 文件 | 作用 | 跑在哪 |
|---|---|---|
| `sched.py` | 调度器主程序（doctor/status/on/off/once/watch/job） | 本机 |
| `autodl_api.py` | AutoDL Pro API 客户端（纯标准库） | 本机 |
| `config.json` | 实例 UUID、窗口、上限、单价 | 本机 |
| `autodl.token` | 开发者 Token（自己建，别提交） | 本机 |
| `queue.json` | 待跑作业队列 | 本机 |
| `start_sched.vbs` | 无控制台拉起 `watch` | 本机 |
| `install_task.ps1` | 注册登录自启计划任务 | 本机 |
| `boot.sh` | 开机后：起 ComfyUI → 跑队列 → 自关机 | 云上 |
| `run_stage.example.sh` | 云上单个阶段的执行器模板 | 云上 |

## 一、租好实例后，云上部署

AutoDL 的 Token 在**控制台 → 账号 → 设置 → 开发者 Token**。

```bash
# 本机 Git Bash / PowerShell 里上传（端口和地址看实例详情的 ssh_command）
scp -P <ssh端口> -r scripts/cloud/* root@<proxy_host>:/root/alan/cloud/

# 云上 terminal 里
chmod +x /root/alan/cloud/boot.sh
mkdir -p /root/autodl-tmp/.autodl
echo '<你的token>' > /root/autodl-tmp/.autodl/autodl.token
echo 'pro-xxxxxxxx' > /root/autodl-tmp/.autodl/instance_uuid
chmod 600 /root/autodl-tmp/.autodl/*
mkdir -p /root/alan/cloud/jobs /root/alan/cloud/done /root/autodl-tmp/logs

# 先手动完整跑一遍，确认 ComfyUI 能起、流水线能跑、关机请求能发出去
AUTODL_AUTO_POWEROFF=0 bash /root/alan/cloud/boot.sh
```

队列作业长这样（`/root/alan/cloud/jobs/001.json`）：

```json
{ "film": "18-恐怖列车", "stages": ["voice", "keys", "motion"] }
```

`stages` 会按顺序逐个调用执行器：优先用 `/root/alan/cloud/run_stage.sh`，没有就退回
`python3 /root/alan/pipeline.py <stage> --film <film>`。
云上路径和本机不同（本机的 `VENV`、node、ffmpeg 都写死在 Windows），所以把
`run_stage.example.sh` 复制成 `run_stage.sh` 后按云上实际路径改一遍，这是整条链路唯一需要你手工适配的地方。

## 二、本机配置

1. `config.json` 填 `instance_uuid`（`pro-` 开头）。
2. 新建 `autodl.token`，只写一行 token。
3. 体检：

```powershell
cd D:\@kaifa\Alan\scripts\cloud
python sched.py doctor        # 看到"实例 状态"才算通
```

4. 真正开机试一次（会花几毛钱）：

```powershell
python sched.py on --force    # 强制开机，带上 boot_command
python sched.py status        # 看状态、本次时长、今日费用
python sched.py off           # 立刻关掉
```

5. 注册登录自启（无控制台）：

```powershell
.\install_task.ps1
```

之后每次登录自动在后台跑 `watch`，日志在 `logs\sched-YYYYMMDD.log`。

## 三、日常用法

```powershell
# 排作业：先在队列里登记，调度器才允许开机
python sched.py job add --film 18-恐怖列车 --stages voice,keys,motion --note "今晚出片"
python sched.py job list
python sched.py job rm --film 18-恐怖列车
python sched.py job clear

python sched.py status        # 状态 + 今日用量 + 估算费用
python sched.py on            # 手动开机（同样受队列/窗口/上限约束）
python sched.py on --force    # 无视所有约束
python sched.py off           # 手动关机
```

不想让它自动动，直接把计划任务删掉：`.\install_task.ps1 -Remove`。

## 四、参数怎么调

| 参数 | 默认 | 说明 |
|---|---|---|
| `window` | `["08:00","23:59"]` | 允许开机的时段；跨夜写 `["20:00","06:00"]` |
| `window_grace_minutes` | 60 | 离开窗口后允许继续跑多久（给渲染收尾） |
| `max_run_hours` | 8 | 单次开机硬上限，超了强制关 |
| `max_power_on_per_day` | 4 | 每天最多开机次数，防调度器抖动 |
| `min_on_interval_minutes` | 15 | 两次开机最小间隔 |
| `poll_seconds` | 180 | 轮询间隔；180 秒足够，太短浪费 API |
| `require_jobs` | true | 队列空时拒绝开机（强烈建议保持 true） |
| `price_per_hour` | 2.78 | 只用于本地估算，按你实际卡型改 |

按你的用法（每天 8h 左右）月成本约 **650-700 元**，比包月 1819 省一半多；只有每天跑过 21.8 小时，包月才划算。

## 五、注意

- **连续关机 15 天实例会被释放**，长期不用也要每两周开一次。
- `boot.sh` 默认 **跑完就自关**。要留着排查，开机时设 `AUTODL_AUTO_POWEROFF=0`（会持续计费）。
- 云上的 token 只放数据盘、`chmod 600`；怀疑泄露就在控制台重置 Token，本机同步换掉。
- 实例开机头 1-2 分钟拉镜像/挂盘时 `status` 可能仍显示 `stopped`，属正常，`min_off_interval_minutes` 已兜住重复开机。
- ComfyUI 默认参数是 `--listen 127.0.0.1 --port 8188 --disable-auto-launch`；确认镜像支持后，把你固定的
  `--disable-comfy-compiler --vram-headroom 1` 加进 `COMFY_ARGS` 再开机。
