#!/bin/bash
# 按逐帧描述重画我方战斗形象：run_f3.sh <套号> <帧对...>，如 run_f3.sh 2 0-1 2-3
# 环境变量 KEY=green 用绿底（紫衣角色），PREFIX 指定工作目录前缀（默认 f3）
cd "$(dirname "$0")/.."
. ./.imgenv; export IMG_KEY IMG_URL
n=$1; shift
for pair in "$@"; do
  a=${pair%-*}; b=${pair#*-}
  frames=$(seq "$a" "$b" | tr '\n' ' ')
  ( .venv/bin/python tools/repaint_sprites.py pack/hd2d "work/${PREFIX:-f3}_f${n}_$a" "f:$n#$a-$b" \
      --prompt "$(.venv/bin/python tools/battle_prompts.py "$n" $frames)" --key "${KEY:-$(.venv/bin/python tools/battle_prompts.py key "$n")}" 2>&1 | tail -1 | sed "s/^/f:$n#$a-$b /" ) &
done
wait
