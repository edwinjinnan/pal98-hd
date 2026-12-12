#version 450

// 高清最终合成：高清像素用高清颜色，其余像素用原版索引查调色板；淡入淡出等调色板特效
// 对两者用同一套公式（与 palette.frag 一致），原版像素的结果与 palette.frag 逐像素相同。

layout(location = 0) in vec2 v_texCoord;
layout(location = 0) out vec4 o_color;

layout(set = 2, binding = 0) uniform sampler2D u_index;     // 320x200 原版索引
layout(set = 2, binding = 1) uniform sampler2D u_palette;
layout(set = 2, binding = 2) uniform sampler2D u_paletteTo;
layout(set = 2, binding = 3) uniform sampler2D u_hd;        // 高清副本
layout(set = 2, binding = 4) uniform sampler2D u_gbuf;      // 当前视口的法线 xyz + 深度（地图整景图配套）
layout(set = 2, binding = 5) uniform sampler2D u_ui;        // 高清界面层（战斗面板），盖在最上面

layout(set = 3, binding = 0) uniform Params
{
    int u_mode;
    int u_step;
    int u_color;
    int u_scale;
    int u_tint;   // 1 = 高清像素染品红，用来确认命中
    int u_light;  // 1 = 打光（有法线深度的地图场景）
    int u_nlights;
    int u_uiOn;
    vec4 u_focus;        // x 焦点深度，y 景深强度，z 辉光强度，w 时间（秒）
    vec4 u_ambient;      // rgb 环境光，a 主光强度
    vec4 u_keyDir;       // xyz 主光方向（法线空间：x 右、y 上、z 朝观众）
    vec4 u_lightPos[8];  // 高清屏幕像素 x、y，高度 z，半径 w（最多 8 盏）
    vec4 u_lightCol[8];  // rgb 颜色×强度，a 闪烁幅度
    vec4 u_shaftA[3];    // 光柱起点 xy、终点 zw（高清屏幕像素）
    vec4 u_shaftB[3];    // x 起点宽、y 终点宽
    vec4 u_shaftC[3];    // rgb 颜色×强度
    vec4 u_patchO[3];    // 地面窗光起点 xy，z 窗格列数，w 行数
    vec4 u_patchUV[3];   // 边向量 U = xy、V = zw
    vec4 u_patchC[3];    // rgb 颜色×强度
    vec4 u_counts;       // x 光柱数，y 窗光数
    vec4 u_rays;         // 户外光束：xy 方向，z 间距（高清像素），w 强度
    vec4 u_raysC;        // rgb 颜色，a 宽度（占间距比例）
    vec4 u_fx;           // xy 震屏偏移（高清屏幕像素），只挪游戏画面
    vec4 u_fx2;          // 技能动效：x 压暗，y 闪白，z 速度线，w 推镜（放大比例 - 1）
    vec4 u_fx3;          // xy 动效中心（高清屏幕像素），z 时间（秒）
    vec4 u_fxTint;       // rgb 元素颜色，a 调色强度
    vec4 u_safe;         // xy 安全区左上角（高清屏幕像素）；贴屏幕的纹理以它为原点
    vec4 u_amb;          // 过场满屏铺底：x 开关，y 亮度，z 模糊半径（高清像素），w 放大余量
};


float hash12(vec2 p)
{
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

// 窗口斜射进来的光柱：沿起点→终点渐宽、两头渐隐，带细条纹和缓慢飘落的浮尘。加在所有像素上（体积光）
vec3 shafts(vec2 P)
{
    vec3 add = vec3(0.0);
    for (int i = 0; i < 3; i++)
    {
        if (float(i) >= u_counts.x) break;
        vec2 A = u_shaftA[i].xy, AB = u_shaftA[i].zw - u_shaftA[i].xy;
        float t = dot(P - A, AB) / max(dot(AB, AB), 1.0);
        if (t < 0.0 || t > 1.0) continue;
        vec2 Q = A + AB * t;
        float w = mix(u_shaftB[i].x, u_shaftB[i].y, t) * 0.5;
        float d = length(P - Q);
        float edge = 1.0 - smoothstep(w * 0.45, w, d);
        if (edge <= 0.0) continue;
        vec2 nrm = normalize(vec2(-AB.y, AB.x));
        float s = dot(P - Q, nrm) / w;
        float streak = 0.72 + 0.28 * sin(s * 7.0 + 1.3) * sin(s * 3.1 + u_focus.w * 0.25);
        float fall = smoothstep(0.0, 0.10, t) * (1.0 - 0.55 * t) * smoothstep(1.0, 0.85, t);
        vec2 S = P - u_safe.xy;   // 浮尘格子贴安全区，满屏画布时安全区里和 16:10 一样
        vec2 dp = S + vec2(sin(u_focus.w * 0.4 + S.y * 0.01) * 6.0, -u_focus.w * 7.0);
        float h = hash12(floor(dp / 9.0));
        // 浮尘：格子里一个圆点（格内位置也随机），不是整格方块
        vec2 cc = vec2(hash12(floor(dp / 9.0) + 7.1), hash12(floor(dp / 9.0) + 3.7)) * 5.0 + 2.0;
        float dot_ = 1.0 - smoothstep(0.6, 1.8, length(mod(dp, 9.0) - cc));
        float dust = h > 0.985 ? dot_ * 0.9 : 0.0;
        add += u_shaftC[i].rgb * edge * fall * (streak + dust);
    }
    return add;
}

// 户外光束：整屏斜着的一排平行柔光带（阳光穿过树冠/云隙），每条亮度宽窄随机、缓慢横移，越往光源方向越亮
vec3 sunrays(vec2 P)
{
    if (u_rays.w <= 0.0) return vec3(0.0);
    vec2 d = u_rays.xy;
    vec2 n = vec2(-d.y, d.x);
    vec2 S = P - u_safe.xy;   // 光带位置贴安全区，满屏画布时安全区里和 16:10 一样
    float u = dot(S, n) + u_focus.w * 6.0;
    float k = floor(u / u_rays.z);
    float fu = fract(u / u_rays.z);
    float h = hash12(vec2(k, 3.1));
    float w = u_raysC.a * (0.5 + h);
    float band = smoothstep(0.5 - w * 0.5, 0.5 - w * 0.15, fu) * (1.0 - smoothstep(0.5 + w * 0.15, 0.5 + w * 0.5, fu));
    // 上亮下淡（光从画面上方的树冠/云隙漏下来），沿光束方向有起伏，不是一条条均匀的光带
    float fade = 1.0 - 0.75 * smoothstep(0.0, 1.0, P.y / float(textureSize(u_hd, 0).y));   // 按画布高（满屏画布不一定是 800）
    float along = 0.65 + 0.35 * sin(dot(S, d) / 260.0 + h * 6.28 + u_focus.w * 0.15);
    band *= along;
    return u_raysC.rgb * band * (0.35 + 0.65 * h) * fade * u_rays.w;
}

// 地面窗光：平行四边形里的窗格光斑（窗棂是暗条），只照在朝上的地图像素（地面）上
vec3 patches(vec2 P, vec3 N)
{
    vec3 add = vec3(0.0);
    for (int i = 0; i < 3; i++)
    {
        if (float(i) >= u_counts.y) break;
        vec2 O = u_patchO[i].xy, U = u_patchUV[i].xy, V = u_patchUV[i].zw;
        vec2 D = P - O;
        float det = U.x * V.y - U.y * V.x;
        if (abs(det) < 1.0) continue;
        float s = (D.x * V.y - D.y * V.x) / det;
        float t = (U.x * D.y - U.y * D.x) / det;
        if (s < 0.0 || s > 1.0 || t < 0.0 || t > 1.0) continue;
        float edge = smoothstep(0.0, 0.07, s) * smoothstep(1.0, 0.93, s) * smoothstep(0.0, 0.05, t) * smoothstep(1.0, 0.9, t);
        float fs = fract(s * u_patchO[i].z), ft = fract(t * u_patchO[i].w);
        float bar = smoothstep(0.0, 0.10, fs) * smoothstep(1.0, 0.90, fs) * smoothstep(0.0, 0.10, ft) * smoothstep(1.0, 0.90, ft);
        add += u_patchC[i].rgb * edge * (0.18 + 0.82 * bar);
    }
    return add * smoothstep(0.25, 0.6, N.y);
}

const int FADE_SCALE      = 1;
const int FADE_BLEND      = 2;
const int FADE_FROM_COLOR = 3;
const int FADE_TO_COLOR   = 4;
const int FADE_TO_RED     = 5;

ivec3 entry(sampler2D palette, int index)
{
    return ivec3(texelFetch(palette, ivec2(index, 0), 0).rgb * 255.0 + 0.5);
}

ivec3 toward(ivec3 from, ivec3 to, int limit)
{
    return from + clamp(to - from, ivec3(-limit), ivec3(limit));
}

// 地图像素（a≈1）才有法线深度；精灵（a≈0.8）当作朝向观众、在焦点上
vec3 lit(vec3 albedo, vec4 hd, ivec2 pos)
{
    bool isMap = hd.a > 0.9;
    vec4 g = texelFetch(u_gbuf, pos, 0);
    vec3 N = isMap ? normalize(g.xyz * 2.0 - 1.0) : vec3(0.0, 0.0, 1.0);
    float depth = isMap ? g.a : u_focus.x;
    vec3 light = u_ambient.rgb + u_ambient.a * max(0.0, dot(N, normalize(u_keyDir.xyz))) * vec3(1.0);
    vec3 P = vec3(vec2(pos), depth * 300.0);
    for (int i = 0; i < 8; i++)
    {
        if (i >= u_nlights) break;
        vec3 V = u_lightPos[i].xyz - P;
        vec3 L = normalize(vec3(V.x, -V.y, V.z));
        float att = clamp(1.0 - length(V.xy) / u_lightPos[i].w, 0.0, 1.0);
        float fl = 1.0 + u_lightCol[i].a * (sin(u_focus.w * 9.0 + float(i) * 1.7) * 0.6 + sin(u_focus.w * 23.0 + float(i)) * 0.4);
        light += u_lightCol[i].rgb * fl * att * att * (0.35 + 0.65 * max(0.0, dot(N, L)));
    }
    if (isMap) light += patches(vec2(pos), N);
    return albedo * light;
}

void main()
{
    ivec2 spos = ivec2(gl_FragCoord.xy);   // 屏幕上的位置：高清界面层按它取，不跟着震
    // 推镜：以动效中心为准放大取样；震屏：再整体平移
    vec2  zpos = u_fx3.xy + (vec2(spos) + 0.5 - u_fx3.xy) / (1.0 + u_fx2.w);
    ivec2 pos = clamp(ivec2(floor(zpos + u_fx.xy)), ivec2(0), textureSize(u_hd, 0) - 1);

    // 过场满屏铺底：安全区外的像素，取「把安全区放大到盖满画布」后对应的位置，圆盘多点平均（模糊）、压暗
    vec2  safeSz = vec2(320.0, 200.0) * float(u_scale);
    vec2  rel = vec2(pos) - u_safe.xy;
    bool  amb = u_amb.x > 0.5 && (rel.x < 0.0 || rel.y < 0.0 || rel.x >= safeSz.x || rel.y >= safeSz.y);
    vec3  ambCol = vec3(0.0);
    if (amb)
    {
        // 镜像延伸：贴着画面边缘的地方取画面边上的像素（颜色接得上，没有硬边），越往外取得越靠里、越模糊、越暗
        vec2 lo = u_safe.xy + 1.0, hi = u_safe.xy + safeSz - 2.0;
        vec2 P = vec2(pos) + 0.5;
        vec2 d = max(lo - P, 0.0) + max(P - hi, 0.0);              // 到安全区的距离（每个方向）
        vec2 q = clamp(P, lo, hi) + sign(clamp(P, lo, hi) - P) * d * 0.85;   // 镜像回安全区里
        q = clamp(q, lo, hi);
        float far = clamp(length(d) / (0.45 * safeSz.y), 0.0, 1.0);
        float R = u_amb.z * (0.25 + 1.2 * far);
        float wsum = 0.0;
        for (int r = 0; r < 3; r++)
        {
            float rad = R * float(r) * 0.5;
            int n = r == 0 ? 1 : 8 * r;
            for (int j = 0; j < 16; j++)
            {
                if (j >= n) break;
                float ang = 6.2832 * float(j) / float(n) + float(r) * 0.4;
                ivec2 t = ivec2(clamp(q + vec2(cos(ang), sin(ang)) * rad, lo, hi));
                vec4 h2 = texelFetch(u_hd, t, 0);
                int ix = int(texelFetch(u_index, t / u_scale, 0).r * 255.0 + 0.5);
                ambCol += h2.a > 0.5 ? h2.rgb : vec3(entry(u_palette, ix)) / 255.0;
                wsum += 1.0;
            }
        }
        ambCol /= wsum;
        ambCol *= mix(0.92, u_amb.y, smoothstep(0.0, 1.0, far));
        pos = ivec2(clamp(q, lo, hi));   // 调色板淡入淡出按这个位置的原版索引算
    }

    int index = int(texelFetch(u_index, pos / u_scale, 0).r * 255.0 + 0.5);
    vec4 hd = texelFetch(u_hd, pos, 0);
    bool useHD = hd.a > 0.5 || amb;
    if (amb) hd = vec4(ambCol, 1.0);
    ivec3 base = entry(u_palette, index);
    ivec3 color = useHD ? ivec3(hd.rgb * 255.0 + 0.5) : base;

    if (u_light != 0 && useHD && hd.a > 0.7)
    {
        vec3 albedo = hd.rgb;
        // 景深：地图像素离焦点深度越远越虚（只混合同样是地图的邻居，免得人物边缘晕开）
        if (hd.a > 0.9 && u_focus.y > 0.0)
        {
            float d = texelFetch(u_gbuf, pos, 0).a;
            float r = clamp(abs(d - u_focus.x) * u_focus.y, 0.0, 10.0);
            if (r > 0.75)
            {
                vec3 acc = albedo; float wsum = 1.0;
                for (int k = 0; k < 12; k++)
                {
                    float ang = float(k) * 0.5236;
                    ivec2 q = pos + ivec2(vec2(cos(ang), sin(ang)) * r * (k % 2 == 0 ? 1.0 : 0.55));
                    vec4 h2 = texelFetch(u_hd, q, 0);
                    if (h2.a > 0.9) { acc += h2.rgb; wsum += 1.0; }
                }
                albedo = acc / wsum;
            }
        }
        vec3 c = lit(albedo, hd, pos);
        // 光源本身的光晕：灯笼、烛火、火盆在画面上发亮，周围一圈暖色辉光（加在画面上，不乘底色）
        for (int i = 0; i < 8; i++)
        {
            if (i >= u_nlights) break;
            float d = length(vec2(pos) - u_lightPos[i].xy);
            float r = u_lightPos[i].w * 0.10;
            float fl = 1.0 + u_lightCol[i].a * sin(u_focus.w * 11.0 + float(i) * 2.3);
            c += u_lightCol[i].rgb * fl * (0.55 * exp(-(d * d) / (r * r)) + 0.12 * exp(-(d * d) / (9.0 * r * r)));
        }
        // 辉光：周围亮部向外晕染
        if (u_focus.z > 0.0)
        {
            vec3 bl = vec3(0.0);
            for (int k = 0; k < 16; k++)
            {
                float ang = float(k) * 0.3927;
                float rad = (k % 2 == 0) ? 18.0 : 40.0;
                ivec2 q = pos + ivec2(vec2(cos(ang), sin(ang)) * rad);
                vec4 h2 = texelFetch(u_hd, q, 0);
                if (h2.a > 0.7) bl += max(lit(h2.rgb, h2, q) - 0.72, 0.0);
            }
            c += bl / 16.0 * u_focus.z;
        }
        // 光柱按「滤色」叠加：暗处提亮多、亮处不过曝，像空气里的光
        vec3 sh = clamp(shafts(vec2(pos)) + sunrays(vec2(pos)), 0.0, 1.0);
        c = 1.0 - (1.0 - c) * (1.0 - sh);
        color = ivec3(clamp(c, 0.0, 1.0) * 255.0 + 0.5);
    }

    if (u_mode == FADE_SCALE)
    {
        color = (color * u_step) >> 6;
    }
    else if (u_mode == FADE_BLEND)
    {
        ivec3 delta = entry(u_paletteTo, index) - base;
        color = useHD ? clamp(color + delta * u_step / 31, ivec3(0), ivec3(255))
                      : (base * (31 - u_step) + entry(u_paletteTo, index) * u_step) / 31;
    }
    else if (u_mode == FADE_FROM_COLOR)
    {
        color = toward(entry(u_palette, u_color), color, 4 * u_step);
    }
    else if (u_mode == FADE_TO_COLOR)
    {
        color = toward(color, entry(u_palette, u_color), 4 * u_step);
    }
    else if (u_mode == FADE_TO_RED && index != 0x4F)
    {
        int red = (color.r + color.g + color.b) / 4 + 64;
        color = toward(color, ivec3(red, 0, 0), 8 * u_step);
    }

    vec3 rgb = vec3(color) / 255.0;

    // 技能动效（只作用在游戏画面上，高清界面层在后面盖上去，不受影响）
    if (u_fx2.x + u_fx2.y + u_fx2.z + u_fxTint.a > 0.0)
    {
        vec2  d = vec2(spos) - u_fx3.xy;
        float dist = length(d);
        // 元素调色：按亮度染上元素色，保留明暗层次
        float lum = dot(rgb, vec3(0.299, 0.587, 0.114));
        rgb = mix(rgb, clamp(lum * 1.35 * u_fxTint.rgb + rgb * 0.25, 0.0, 1.0), u_fxTint.a);
        // 压暗：中心附近轻、四周重，把目光聚到施法者 / 目标
        rgb *= 1.0 - u_fx2.x * mix(0.55, 1.0, smoothstep(120.0, 700.0, dist));
        // 速度线：从中心向外的放射细线，每 1/12 秒换一次
        if (u_fx2.z > 0.0)
        {
            // 每 2° 一个槽，少数槽亮；线只占槽中间一窄条（随机粗细，离中心 500 像素处约 2–5 像素宽），
            // 越往外越淡入、到屏幕边又收，像漫画集中线而不是白色扇面。
            float ang = atan(d.y, d.x) * 57.2958 / 2.0;
            float slot = floor(ang);
            float t = floor(u_fx3.z * 12.0);
            float n = hash12(vec2(slot, t));
            float w = mix(0.12, 0.30, hash12(vec2(slot + 17.0, t)));
            float f = abs(fract(ang) - 0.5) * 2.0;
            float streak = (1.0 - smoothstep(w * 0.5, w, f)) * step(0.78, n);
            // 半径按安全区高（200 原版像素）算：16:10、4 倍时就是 240..520 高清像素；满屏画布安全区大小不变
            float safeH = 200.0 * float(u_scale);
            float fade = smoothstep(0.30 * safeH, 0.65 * safeH, dist) * (0.6 + 0.4 * hash12(vec2(slot, t + 3.0)));
            rgb = mix(rgb, mix(vec3(1.0), u_fxTint.rgb, 0.3), streak * fade * u_fx2.z * 0.55);
        }
        // 闪白：略带元素色
        rgb = mix(rgb, mix(vec3(1.0), u_fxTint.rgb, 0.25), u_fx2.y);
    }

    if (u_uiOn != 0)
    {
        vec4 ui = texelFetch(u_ui, spos, 0);
        float fade = (u_mode == FADE_SCALE) ? float(u_step) / 64.0 : 1.0;
        rgb = mix(rgb, ui.rgb, ui.a * fade);
    }
    if (useHD && u_tint != 0)
    {
        rgb = mix(rgb, vec3(1.0, 0.0, 1.0), 0.45);
    }
    o_color = vec4(rgb, 1.0);
}
