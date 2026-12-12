#!/bin/bash
# 无人值守跑一次游戏。用法: run.sh <输出目录> [额外环境变量...]
# 例: run.sh out/t1 SDLPAL_HD_SCALE=4 SDLPAL_AUTO_SLOT=0 'SDLPAL_AUTO_SHOTS=8000:a.bmp' SDLPAL_AUTO_QUIT=9000
# 截图文件名相对输出目录；日志写到 输出目录/sdlpal.log。
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$1"; shift
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
cat > "$OUT/sdlpal.cfg" <<CFG
GamePath=$ROOT/game/PAL/PAL98/
SavePath=$OUT/
MessageFileName=$ROOT/run98/pal98_chs.msg
LogFileName=$OUT/sdlpal.log
LogLevel=1
CD=OGG
Music=RIX
EnableGPU=1
WindowWidth=1280
WindowHeight=800
KeepAspectRatio=1
SoundVolume=0
MusicVolume=0
CFG
rm -f "$OUT/sdlpal.log"
cd "$OUT"
# 截图路径改成绝对路径
args=()
for kv in "$@"; do
  if [[ $kv == SDLPAL_AUTO_SHOTS=* ]]; then
    v=${kv#SDLPAL_AUTO_SHOTS=}; nv=""
    IFS=';' read -ra parts <<< "$v"
    for p in "${parts[@]}"; do nv+="${p%%:*}:$OUT/${p#*:};"; done
    kv="SDLPAL_AUTO_SHOTS=${nv%;}"
  fi
  args+=("$kv")
done
env "${args[@]}" "$ROOT/sdlpal/unix/sdlpal" > "$OUT/stdout.txt" 2>&1 || true
grep -E '\[HD\]|\[AUTO\]|ERROR|rror' "$OUT/sdlpal.log" | head -40
