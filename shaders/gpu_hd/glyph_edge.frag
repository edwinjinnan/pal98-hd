#version 450

// 字和数字的柔和边缘（2026-12-22）。sprite_hd.frag 只画覆盖度过半的像素（高清副本的 alpha 记的是来源，不能拿来混色），
// 字边就成了硬台阶，放大到大屏更明显。这里用混色管线补画覆盖度不到一半的那圈；目标的 alpha 不动。

layout(location = 0) in vec2 v_src;
layout(location = 1) flat in uvec4 v_params;
layout(location = 2) in vec2 v_hd;
layout(location = 3) in vec2 v_fill;

layout(location = 0) out vec4 o_color;

layout(set = 2, binding = 0) uniform sampler2D u_atlas;
layout(set = 2, binding = 1) uniform sampler2D u_hdAtlas;
layout(set = 2, binding = 2) uniform sampler2D u_hdScreen;
layout(set = 2, binding = 3) uniform sampler2D u_palette;
layout(set = 2, binding = 4) uniform sampler2D u_chunks;

void main()
{
    bool glyph = (v_params.w & 15u) == 3u;
    if (!glyph && (v_params.w & 64u) == 0u) discard;
    vec4 t = texelFetch(u_hdAtlas, ivec2(v_hd), 0);
    if (t.a >= 0.5 || t.a < 0.02) discard;
    o_color = vec4(glyph ? texelFetch(u_palette, ivec2(int(v_params.z), 0), 0).rgb : t.rgb, t.a * 2.0);
}
