#!/bin/bash
# 界面截图一套（改面板风格前后对比用）。用法：ui_shots.sh <输出目录>
# 新游戏，先自动翻完开场对话（0.5–58 秒连按确认），60 秒起操作；a=战斗指令面板，m0=主菜单，m1..m4=主菜单第 1..4 项点进去
cd ~/pal98-hd; O=$1; rm -rf $O; mkdir -p $O
C="SDLPAL_HD_SCALE=4 SDLPAL_HD_ART=$PWD/pack/hd2d SDLPAL_MODERN_UI=1 SDLPAL_AUTO_SLOT=0 SDLPAL_HD_TIME=1000"; S="search@500,0,58000"
env $C tools/run.sh $O/b "SDLPAL_AUTO_KEYS=$S" SDLPAL_AUTO_BATTLE=60000:13:12 'SDLPAL_AUTO_SHOTS=65000:a.bmp' SDLPAL_AUTO_QUIT=65500 >/dev/null 2>&1 &
env $C tools/run.sh $O/m0 "SDLPAL_AUTO_KEYS=$S;menu@10000,60000,60400" 'SDLPAL_AUTO_SHOTS=61000:a.bmp' SDLPAL_AUTO_QUIT=61500 >/dev/null 2>&1 &
for i in 1 2 3 4; do
  K="$S;menu@10000,60000,60400"; t=61200
  for ((j=1;j<i;j++)); do K="$K;down@10000,$t,$((t+400))"; t=$((t+700)); done
  K="$K;search@10000,$t,$((t+400))"
  env $C tools/run.sh $O/m$i "SDLPAL_AUTO_KEYS=$K" "SDLPAL_AUTO_SHOTS=$((t+1500)):a.bmp" SDLPAL_AUTO_QUIT=$((t+2000)) >/dev/null 2>&1 &
done
# m5 = 物品→使用（道具网格），m6 = 物品→装备
for spec in "5:2:1" "6:2:0"; do
  n=${spec%%:*}; r=${spec#*:}; d1=${r%%:*}; d2=${r##*:}
  K="$S;menu@10000,60000,60400"; t=61200
  for ((j=0;j<d1;j++)); do K="$K;down@10000,$t,$((t+400))"; t=$((t+700)); done
  K="$K;search@10000,$t,$((t+400))"; t=$((t+900))
  for ((j=0;j<d2;j++)); do K="$K;down@10000,$t,$((t+400))"; t=$((t+700)); done
  K="$K;search@10000,$t,$((t+400))"
  env $C tools/run.sh $O/m$n "SDLPAL_AUTO_KEYS=$K" "SDLPAL_AUTO_SHOTS=$((t+1500)):a.bmp" SDLPAL_AUTO_QUIT=$((t+2000)) >/dev/null 2>&1 &
done
wait
ls $O/*/a.bmp
