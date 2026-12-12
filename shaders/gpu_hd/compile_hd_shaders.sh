#!/usr/bin/env bash
# 生成 ../../video_gpu_hd_shaders.h（高清层着色器，只含 SPIR-V 与 MSL）。
# 需要 glslangValidator 与 spirv-cross（Homebrew: glslang、spirv-cross）。
set -euo pipefail
cd "$(dirname "$0")"
OUT=../../video_gpu_hd_shaders.h
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
emit() { cp "$2" "$WORK/$1"; (cd "$WORK" && xxd -i "$1") | sed -e 's/^unsigned char/static const unsigned char/' -e 's/^unsigned int/static const unsigned int/'; }
{
  echo "/* 由 shaders/gpu_hd/compile_hd_shaders.sh 生成，勿手改。 */"
  for s in sprite_hd.vert sprite_hd.frag effect_hd.frag present_hd.frag crt_hd.frag; do
    sym=${s/./_}
    glslangValidator -V --target-env vulkan1.0 -o "$WORK/$sym.spv" "$s" >/dev/null
    spirv-cross "$WORK/$sym.spv" --msl --msl-version 20000 --msl-decoration-binding --output "$WORK/$sym.msl"
    emit "${sym}_spv" "$WORK/$sym.spv"
    emit "${sym}_msl" "$WORK/$sym.msl"
  done
} > "$OUT"
echo "wrote $OUT"
