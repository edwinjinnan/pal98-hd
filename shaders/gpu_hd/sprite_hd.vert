#version 450

// 高清层：和 sprite.vert 画同一批实例，但目标是放大 u_scale 倍的 RGBA 高清副本。
// a_dst/a_size/a_src 仍是原版 8 位表面上的像素坐标；a_hd 是高清图集里这张图的左上角（地图地块：整景图块纹理里的位置）。

layout(location = 0) in ivec2 a_dst;
layout(location = 1) in uvec2 a_size;
layout(location = 2) in uvec2 a_src;
layout(location = 3) in uvec4 a_params; // mode, color shift + 128, color, 有无高清图
layout(location = 4) in uvec2 a_hd;
layout(location = 5) in uvec2 a_pad;  // 超框精灵：高清图比原版帧四周各多出的高清像素（其余为 0）
layout(location = 6) in uvec2 a_fill; // 地图地块：填充地块高清版在高清图集里对应这一片的左上角（没有就不用）

layout(location = 0) out vec2 v_src;
layout(location = 1) flat out uvec4 v_params;
layout(location = 2) out vec2 v_hd;
layout(location = 3) out vec2 v_fill;

layout(set = 1, binding = 0) uniform Target
{
    vec2  u_targetSize;   // 高清目标的像素尺寸
    float u_scale;
    float u_unused;
    vec2  u_offset;       // 整批再挪这么多高清像素（地图插帧用）
};

void main()
{
    vec2 corner = vec2(gl_VertexIndex & 1, (gl_VertexIndex >> 1) & 1);
    vec2 pad = vec2(a_pad);
    vec2 span = vec2(a_size) * u_scale + 2.0 * pad;      // 高清像素：四边形和图集里取的那块一样大
    vec2 pos = vec2(a_dst) * u_scale - pad + corner * span + u_offset;
    v_src = vec2(a_src) + corner * vec2(a_size);         // 只给没有高清图的实例、地块用，它们没有外扩
    v_hd = vec2(a_hd) + corner * span;
    v_fill = vec2(a_fill) + corner * span;
    v_params = a_params;
    gl_Position = vec4(pos.x / u_targetSize.x * 2.0 - 1.0, 1.0 - pos.y / u_targetSize.y * 2.0, 0.0, 1.0);
}
