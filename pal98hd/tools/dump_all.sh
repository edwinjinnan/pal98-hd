#!/bin/bash
# 拆开仙剑98全部图像相关 MKF 到 dump/（模式见 mkfdump.c）
set -e
G=${1:-game/PAL/PAL98}; OUT=${2:-dump}; mkdir -p "$OUT"
for x in "z Abc" "z F" "z Fire" "z Fbp" "z Mgo" "z Map" "raw Gop" "raw Rgm" "raw Ball" "raw Data" "raw Pat" "zsub Rng"; do
  set -- $x; n=$(echo "$2" | tr A-Z a-z)
  tools/mkfdump "$1" "$G/$2.mkf" "$OUT/$n" > "$OUT/$n.idx" 2> "$OUT/$n.err"
  echo "$n: 块 $(wc -l < "$OUT/$n.idx" | tr -d ' ')，失败 $(wc -l < "$OUT/$n.err" | tr -d ' ')，输出 $(awk '{s+=$3}END{print s}' "$OUT/$n.idx") 字节"
done
