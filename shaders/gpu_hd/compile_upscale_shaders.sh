#!/usr/bin/env bash
# 生成 ../../video_gpu_upscale_shaders.h（放大、字的柔和边缘，只含 SPIR-V；没有 MSL 的平台照旧用原来的放大）。
# 需要 glslangValidator（或用环境变量 GLSLANG 指定）和 python。
set -euo pipefail
cd "$(dirname "$0")"
G="${GLSLANG:-glslangValidator}"
for s in sgsr glyph_edge; do "$G" -V --target-env vulkan1.0 -o "$s.spv" "$s.frag" >/dev/null; done
"${PYTHON:-python3}" - <<'P'
import os
o = ['/* 由 shaders/gpu_hd/compile_upscale_shaders.sh 生成，勿手改。只有 SPIR-V。 */']
for s in ("sgsr", "glyph_edge"):
    b = open(s + '.spv', 'rb').read(); os.remove(s + '.spv')
    o.append('static const unsigned char %s_frag_spv[] = {' % s)
    o += ['  ' + ', '.join('0x%02x' % x for x in b[i:i + 12]) + ',' for i in range(0, len(b), 12)]
    o.append('};')
open('../../video_gpu_upscale_shaders.h', 'w', encoding='utf-8', newline='\n').write('\n'.join(o) + '\n')
P
