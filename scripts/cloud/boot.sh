#!/usr/bin/env bash
# Alan 云主机 · 开机自启脚本（AutoDL 实例内运行）
#
# 由 AutoDL Pro API 的 start_command 在开机后触发，典型写法：
#   nohup bash /root/alan/cloud/boot.sh >> /root/autodl-tmp/logs/boot.log 2>&1 &
#
# 它做四件事：
#   1) 拉起 ComfyUI（已在跑就跳过），等到 /system_stats 可用
#   2) 消费 /root/alan/cloud/jobs/*.json 里的作业，逐个跑 pipeline 阶段
#   3) 每 60 秒写一次心跳，跑完写 DONE 标记
#   4) 跑完（无论成败）调用 AutoDL API 自己关机 —— 不空转，不烧钱
#
# 需要放在云上的两个秘密文件（只读权限）：
#   $SECRET_DIR/autodl.token       AutoDL 开发者 Token
#   $SECRET_DIR/instance_uuid      实例 UUID，如 pro-759127a8714f
#
# 想留机器排查问题，开机前设 AUTODL_AUTO_POWEROFF=0 即可（就会一直计费，注意）。
set -uo pipefail

ALAN_HOME="${ALAN_HOME:-/root/alan}"
JOBS_DIR="${JOBS_DIR:-$ALAN_HOME/cloud/jobs}"
DONE_DIR="${DONE_DIR:-$ALAN_HOME/cloud/done}"
WORK="${WORK_DIR:-/root/autodl-tmp/alan}"
STATE_DIR="$WORK/state"
LOG_DIR="$WORK/logs"
SECRET_DIR="${SECRET_DIR:-/root/autodl-tmp/.autodl}"
COMFY_DIR="${COMFY_DIR:-/root/ComfyUI}"
COMFY_PORT="${COMFY_PORT:-8188}"
COMFY_ARGS="${COMFY_ARGS:---listen 127.0.0.1 --port $COMFY_PORT --disable-auto-launch}"
AUTO_POWEROFF="${AUTODL_AUTO_POWEROFF:-1}"
HEARTBEAT_SECONDS="${HEARTBEAT_SECONDS:-60}"
API_BASE="${AUTODL_API_BASE:-https://api.autodl.com}"

mkdir -p "$JOBS_DIR" "$DONE_DIR" "$STATE_DIR" "$LOG_DIR" "$SECRET_DIR"

log() { printf '[%s] %s\n' "$(date '+%F %T')" "$*"; }

# 单实例互斥：重复触发时后到的直接退出
LOCK="$STATE_DIR/boot.lock"
exec 9>"$LOCK" || exit 0
if ! flock -n 9; then
  log "已有 boot.sh 在跑，本次退出"
  exit 0
fi

fail_count=0
ok_count=0
log "==== boot start | host=$(hostname) | jobs=$JOBS_DIR ===="

# ---------------------------------------------------------------- 1. ComfyUI
comfy_alive() { curl -s --max-time 3 "http://127.0.0.1:$COMFY_PORT/system_stats" >/dev/null 2>&1; }

if comfy_alive; then
  log "ComfyUI 已在运行，跳过启动"
else
  if [ -f "$COMFY_DIR/main.py" ]; then
    log "启动 ComfyUI: $COMFY_DIR ($COMFY_ARGS)"
    (
      cd "$COMFY_DIR" || exit 1
      nohup python3 main.py $COMFY_ARGS >> "$LOG_DIR/comfy.log" 2>&1 &
      echo $! > "$STATE_DIR/comfy.pid"
    )
  else
    log "WARN: 找不到 $COMFY_DIR/main.py，跳过启动"
  fi
  waited=0
  until comfy_alive; do
    sleep 5; waited=$((waited + 5))
    if [ "$waited" -ge "${COMFY_WAIT_SECONDS:-300}" ]; then
      log "ERROR: ComfyUI ${COMFY_WAIT_SECONDS:-300}s 未就绪，直接收尾关机"
      break
    fi
  done
  comfy_alive && log "ComfyUI 就绪，用时 ${waited}s"
fi

# ---------------------------------------------------------------- 2. 心跳
(
  while :; do
    printf '%s %s\n' "$(date '+%F %T')" "$$" > "$STATE_DIR/heartbeat"
    sleep "$HEARTBEAT_SECONDS"
  done
) &
HB_PID=$!
trap 'kill $HB_PID 2>/dev/null' EXIT

# ---------------------------------------------------------------- 3. 队列
run_stage() {
  local film="$1" stage="$2"
  log "---- $film / $stage ----"
  if [ -x "$ALAN_HOME/cloud/run_stage.sh" ]; then
    bash "$ALAN_HOME/cloud/run_stage.sh" "$film" "$stage"
  else
    python3 "$ALAN_HOME/pipeline.py" "$stage" --film "$film"
  fi
}

job_field() {  # job_field <json> <key>  —— 避开对 jq 的依赖
  python3 - "$1" "$2" <<'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    print(""); raise SystemExit(0)
v = d.get(sys.argv[2], "")
if isinstance(v, list):
    print(",".join(str(x) for x in v))
else:
    print(v)
PY
}

shopt -s nullglob
jobs=("$JOBS_DIR"/*.json)
if [ "${#jobs[@]}" -eq 0 ]; then
  log "队列为空，不跑任务，直接收尾"
else
  for f in "${jobs[@]}"; do
    film="$(job_field "$f" film)"
    stages="$(job_field "$f" stages)"
    [ -z "$stages" ] && stages="full"
    [ -z "$film" ] && { log "跳过无 film 字段的作业：$f"; continue; }
    job_ok=1
    IFS=',' read -ra arr <<< "$stages"
    for st in "${arr[@]}"; do
      st="$(echo "$st" | xargs)"
      if ! run_stage "$film" "$st"; then
        job_ok=0
        log "ERROR: $film / $st 失败"
        break
      fi
    done
    if [ "$job_ok" -eq 1 ]; then
      ok_count=$((ok_count + 1))
      mkdir -p "$DONE_DIR"
      mv "$f" "$DONE_DIR/$(basename "$f")" 2>/dev/null || cp "$f" "$DONE_DIR/"
      log "完成并归档：$film"
    else
      fail_count=$((fail_count + 1))
      mv "$f" "$DONE_DIR/$(basename "$f" .json).failed.json" 2>/dev/null || true
    fi
  done
fi

# ---------------------------------------------------------------- 4. 收尾关机
printf 'finish=%s ok=%s fail=%s\n' "$(date '+%F %T')" "$ok_count" "$fail_count" > "$STATE_DIR/DONE"
log "==== boot done | ok=$ok_count fail=$fail_count | ${AUTO_POWEROFF:---} ===="

if [ "$AUTO_POWEROFF" = "1" ]; then
  token="$(cat "$SECRET_DIR/autodl.token" 2>/dev/null || true)"
  uuid="$(cat "$SECRET_DIR/instance_uuid" 2>/dev/null || true)"
  if [ -z "$token" ] || [ -z "$uuid" ]; then
    log "WARN: 缺 $SECRET_DIR/autodl.token 或 instance_uuid，跳过自动关机（请让本机调度器兜底）"
  else
    for i in 1 2 3; do
      resp="$(curl -s --max-time 20 -X POST "$API_BASE/api/v1/dev/instance/pro/power_off" \
        -H "Authorization: $token" -H 'Content-Type: application/json' \
        -d "{\"instance_uuid\":\"$uuid\"}")"
      log "关机请求 #$i: $resp"
      case "$resp" in
        *'"code":"Success"'*) break ;;
      esac
      sleep 5
    done
  fi
fi
