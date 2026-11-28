#!/usr/bin/env bash
# 云上单个 stage 执行器（模板）
#
# 用法：cp run_stage.example.sh /root/alan/cloud/run_stage.sh && chmod +x
# boot.sh 会优先调用它，不存在时才退回 `python3 pipeline.py <stage> --film <film>`。
#
# 这里要把本机 Windows 的路径/依赖换成云上的：
#   - VENV        : 本机写死 D:\...\Python.exe，云上直接用 python3
#   - ffmpeg/node : 云上 apt 装或 conda 装，PATH 里已有
#   - COMFY_URL   : 指向云上 ComfyUI（127.0.0.1:8188）
# 配音（GPT-SoVITS）如果也在云上跑，改成调云端 TTS 脚本，注意和 ComfyUI 抢显存。
set -uo pipefail

FILM="${1:?缺少 film}"
STAGE="${2:?缺少 stage}"
ALAN_HOME="${ALAN_HOME:-/root/alan}"
export COMFY_URL="${COMFY_URL:-http://127.0.0.1:8188}"
export PYTHONUTF8=1

cd "$ALAN_HOME" || exit 1

echo "[run_stage] $FILM / $STAGE"

case "$STAGE" in
  voice)
    # 例：云端 GPT-SoVITS 推理
    # python3 scripts/voice/tts_cloud.py --film "$FILM" --ref "$ALAN_HOME/assets/ref_dabao3-1.wav"
    python3 pipeline.py voice --film "$FILM"
    ;;
  script)      python3 pipeline.py script      --film "$FILM" ;;
  storyboard)  python3 pipeline.py storyboard  --film "$FILM" ;;
  cast)        python3 pipeline.py cast        --film "$FILM" ;;
  anchors)     python3 pipeline.py anchors     --film "$FILM" ;;
  keys)        python3 pipeline.py keys        --film "$FILM" ;;
  review)      python3 pipeline.py review      --film "$FILM" ;;
  motion)      python3 pipeline.py motion      --film "$FILM" ;;
  film)        python3 pipeline.py film        --film "$FILM" ;;
  deliver)     python3 pipeline.py deliver     --film "$FILM" ;;
  full)
    for s in script voice storyboard cast anchors keys review motion film deliver; do
      python3 pipeline.py "$s" --film "$FILM" || exit $?
    done
    ;;
  *) echo "未知 stage: $STAGE"; exit 2 ;;
esac
