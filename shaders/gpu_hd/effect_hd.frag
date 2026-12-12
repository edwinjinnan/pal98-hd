#version 450

// 高清层的整屏特效，对应 effect.frag 的各模式。8 位层的结果仍由 effect.frag 精确算出，
// 这里只处理高清像素（a = 1）；a = 0 的像素照样表示「看原版」。

layout(location = 0) out vec4 o_color;
#ifdef DXIL
layout(location = 0) in vec2 v_texCoord;
#endif

layout(set = 2, binding = 0) uniform sampler2D u_first;   // 高清
layout(set = 2, binding = 1) uniform sampler2D u_second;  // 高清

layout(set = 3, binding = 0) uniform Params
{
    int u_mode;
    int u_phase;
    int u_pitch;
    int u_shift;
    int u_from;
    int u_to;
    int u_step;
    int u_waveIndex;
    ivec4 u_wave[8];
    int u_scale;
    int u_pad0, u_pad1, u_pad2;
};

const int MODE_SHIFT_BACKGROUND = 0;
const int MODE_WAVE             = 1;
const int MODE_CROSS_FADE       = 2;
const int MODE_SWITCH           = 3;

void main()
{
    ivec2 pos = ivec2(gl_FragCoord.xy);
    ivec2 low = pos / u_scale;

    if (u_mode == MODE_SHIFT_BACKGROUND)
    {
        vec4 c = texelFetch(u_first, pos, 0);
        o_color = (c.a < 0.5) ? vec4(0.0) : vec4(clamp(c.rgb + vec3(float(u_shift) / 15.0), 0.0, 1.0), 1.0);
    }
    else if (u_mode == MODE_WAVE)
    {
        // 原版每个原版行整体平移整数个原版像素，放大后是 4 像素一级的台阶。
        // 高清层按高清行在相邻两行的偏移之间插值、按高清像素平移，波纹是平滑的。
        float fy = (float(pos.y) + 0.5) / float(u_scale) - 0.5;
        int   r0 = int(floor(fy));
        float t = fy - float(r0);
        int   rows = textureSize(u_first, 0).y / u_scale;   // 原版行数（满屏画布不一定是 200）
        int   a = (u_waveIndex + ((r0 % rows) + rows) % rows) % 32;
        int   b = (a + 1) % 32;
        float offset = mix(float(u_wave[a / 4][a % 4]), float(u_wave[b / 4][b % 4]), t);
        int   w = textureSize(u_first, 0).x;   // 高清行宽 = 画布宽 x 倍数
        int   x = ((pos.x + int(round(offset * float(u_scale)))) % w + w) % w;
        o_color = texelFetch(u_first, ivec2(x, pos.y), 0);
    }
    else
    {
        if ((low.y * u_pitch + low.x) % 6 != u_phase)
        {
            discard;
        }
        o_color = texelFetch(u_first, pos, 0);
    }
}
