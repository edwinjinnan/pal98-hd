#version 450

// 复古 CRT 滤镜（2026-12-11 网友建议「加 CRT 滤镜柔和一下」）：在把整帧画到窗口时套上。
// 扫描线按原版 200 行分布（不随输入分辨率变密）、轻微模糊与亮部辉光（柔和）、RGB 荧光条纹、轻微桶形弯曲、四角压暗。

layout(location = 0) in vec2 v_texCoord;
layout(location = 0) out vec4 o_color;

layout(set = 2, binding = 0) uniform sampler2D u_src;

layout(set = 3, binding = 0) uniform Params
{
    vec4 u_size;   // xy 输入图尺寸，zw 窗口里画面的尺寸
    vec4 u_canvas; // xy 画布尺寸（原版像素；16:10 时 320x200，满屏画布随屏幕比例）
};

vec2 curve(vec2 uv)
{
    uv = uv * 2.0 - 1.0;
    vec2 off = abs(uv.yx) / vec2(10.0, 8.0);
    uv = uv + uv * off * off;
    return uv * 0.5 + 0.5;
}

void main()
{
    vec2 uv = curve(v_texCoord);
    if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0)
    {
        o_color = vec4(0.0, 0.0, 0.0, 1.0);
        return;
    }
    // 柔和：以画面上「原版一个像素」的四分之一为步长做小模糊
    vec2 px = 1.0 / u_canvas.xy * 0.18;
    vec3 c = texture(u_src, uv).rgb * 0.36;
    c += (texture(u_src, uv + vec2(px.x, 0.0)).rgb + texture(u_src, uv - vec2(px.x, 0.0)).rgb) * 0.16;
    c += (texture(u_src, uv + vec2(0.0, px.y)).rgb + texture(u_src, uv - vec2(0.0, px.y)).rgb) * 0.16;
    // 辉光：亮部向外晕
    vec3 g = vec3(0.0);
    for (int k = 0; k < 8; k++)
    {
        float a = float(k) * 0.7854;
        g += texture(u_src, uv + vec2(cos(a), sin(a)) * px * 4.0).rgb;
    }
    g /= 8.0;
    c += max(g - 0.5, 0.0) * 0.55;
    // 扫描线：每个原版行一条，每行中间亮、行间暗
    float f = fract(uv.y * u_canvas.y);
    float scan = 0.80 + 0.20 * sin(f * 3.14159);
    c *= mix(1.0, scan, 0.85);
    // 荧光条纹：按窗口像素三列一组 RGB
    float m = mod(gl_FragCoord.x, 3.0);
    vec3 mask = vec3(0.98);
    if (m < 1.0) mask.r = 1.02; else if (m < 2.0) mask.g = 1.02; else mask.b = 1.02;
    c *= mask;
    // 四角压暗
    vec2 v = uv * (1.0 - uv.yx);
    c *= pow(clamp(v.x * v.y * 16.0, 0.0, 1.0), 0.25);
    // 扫描线让整体变暗，补回一些亮度
    c = pow(clamp(c * 1.10, 0.0, 1.0), vec3(0.95));
    o_color = vec4(c, 1.0);
}
