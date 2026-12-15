#version 450

// 高清层的精灵/字形/填充。高清副本每个像素是 RGBA：
//   a > 0.5 表示这里有高清颜色（rgb 是按绘制时调色板的颜色，淡入淡出在最终合成时再做）；
//   a 的具体值记录来源：1.0 地图地块、0.8 精灵、0.6 字（最终合成按它决定是否打光）；
//   a = 0 表示这里显示原版 8 位画面（最终合成时按原版索引查调色板，结果与原版逐像素一致）。
// 所以没有高清图的绘制只需把覆盖到的像素写成 a = 0。

layout(location = 0) in vec2 v_src;
layout(location = 1) flat in uvec4 v_params;
layout(location = 2) in vec2 v_hd;
layout(location = 3) in vec2 v_fill;

layout(location = 0) out vec4 o_color;

layout(set = 2, binding = 0) uniform sampler2D u_atlas;    // 原版图集：R = 索引，G = 不透明
layout(set = 2, binding = 1) uniform sampler2D u_hdAtlas;  // 高清图集 RGBA
layout(set = 2, binding = 2) uniform sampler2D u_hdScreen; // 目标高清副本的拷贝，给阴影读
layout(set = 2, binding = 3) uniform sampler2D u_palette;  // 当前调色板（单色剪影用）
layout(set = 2, binding = 4) uniform sampler2D u_chunks;   // 地图整景图块（每块 512 见方，按槽位排）

const uint MODE_NORMAL = 0u;
const uint MODE_SHIFT  = 1u;
const uint MODE_MONO   = 2u;
const uint MODE_GLYPH  = 3u;
const uint MODE_SHADOW = 4u;
const uint MODE_FILL   = 5u;

void main()
{
    uint mode = v_params.x;
    int shift = int(v_params.y) - 128;
    int color = int(v_params.z);
    uint hdKind = v_params.w & 15u;   // 0 = 无高清图，1 = 精灵（轮廓取高清 alpha），2 = 地图地块（轮廓取原版），3 = 字
    bool hasChunk = (v_params.w & 16u) != 0u;   // 地图地块：这一片的整景图块在纹理里
    bool hasFill = (v_params.w & 32u) != 0u;    // 地图地块：有填充地块高清版
    bool hasHD = hdKind != 0u;

    if (mode == MODE_FILL)
    {
        o_color = vec4(0.0);
        return;
    }

    if (!hasHD)
    {
        vec4 texel = texelFetch(u_atlas, ivec2(v_src), 0);
        if (texel.g < 0.5)
        {
            discard;
        }
        if (mode == MODE_SHADOW)
        {
            // 原版阴影在 8 位层已精确完成；这里只把已有的高清像素压暗。
            vec4 below = texelFetch(u_hdScreen, ivec2(gl_FragCoord.xy), 0);
            if (below.a < 0.5)
            {
                discard;
            }
            o_color = vec4(below.rgb * 0.5, below.a);
            return;
        }
        o_color = vec4(0.0);
        return;
    }

    vec4 t;
    if (hdKind == 2u)
    {
        // 地图地块（2026-12-14 起逐像素）：轮廓按原版地块；整景图这一像素透明就用填充地块高清版，再没有就显示原版像素。
        // 原来是整块裁进高清图集、块里有一个透明像素就整块退回原版（墙边一条条原版、图集几秒满一次）。
        if (texelFetch(u_atlas, ivec2(v_src), 0).g < 0.5)
        {
            discard;
        }
        t = hasChunk ? texelFetch(u_chunks, ivec2(v_hd), 0) : vec4(0.0);
        if (t.a < 0.5 && hasFill)
        {
            t = texelFetch(u_hdAtlas, ivec2(v_fill), 0);
        }
        if (t.a < 0.5)
        {
            o_color = vec4(0.0);   // a = 0：这一像素显示原版
            return;
        }
    }
    else
    {
        t = texelFetch(u_hdAtlas, ivec2(v_hd), 0);
        if (hdKind == 3u)
        {
            // 字：高清字形的覆盖度做轮廓，颜色用原版传进来的调色板色
            if (t.a < 0.5)
            {
                discard;
            }
            o_color = vec4(texelFetch(u_palette, ivec2(color, 0), 0).rgb, 0.6);   // a=0.6：字，不打光
            return;
        }
        if (t.a < 0.5)
        {
            discard;
        }
    }

    vec3 rgb = t.rgb;
    if (mode == MODE_SHADOW)
    {
        vec4 below = texelFetch(u_hdScreen, ivec2(gl_FragCoord.xy), 0);
        if (below.a < 0.5)
        {
            discard;
        }
        rgb = below.rgb * 0.5;
        o_color = vec4(rgb, below.a);
        return;
    }
    else if (mode == MODE_SHIFT)
    {
        // 原版是在 16 级明暗里挪 shift 级；这里按同样的比例加减亮度。
        rgb = clamp(rgb + vec3(float(shift) / 15.0), 0.0, 1.0);
    }
    else if (mode == MODE_MONO)
    {
        // 原版把像素的明暗级套到 color 那一族颜色上；这里用亮度算明暗级再查调色板。
        float lum = dot(rgb, vec3(0.299, 0.587, 0.114));
        int level = clamp(int(lum * 15.0 + 0.5) + shift, 0, 15);
        rgb = texelFetch(u_palette, ivec2((color & 0xF0) | level, 0), 0).rgb;
    }
    // a 记录像素来源，给最终合成打光用：1.0 = 地图地块，0.8 = 精灵
    o_color = vec4(rgb, hdKind == 2u ? 1.0 : 0.8);
}
