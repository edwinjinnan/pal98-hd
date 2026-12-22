#version 450

// 把 4 倍高清画面放大到屏幕的物理像素（2026-12-22），一遍完成：线性取色，再按 12 个邻点的亮度沿边缘方向补锐度。
// 算法是 Snapdragon Game Super Resolution 1（SPDX-License-Identifier: BSD-3-Clause，
// Copyright (c) 2023, Qualcomm Innovation Center, Inc. All rights reserved.）。
// 试过 FSR 1（EASU + RCAS，两遍全分辨率）：清楚程度差不多，手机上走路从 57 帧掉到 46 帧，所以用这个（54–56 帧）。

layout(location = 0) in vec2 v_texCoord;
layout(location = 0) out vec4 o_color;

layout(set = 2, binding = 0) uniform sampler2D u_image;    // 线性采样

layout(set = 3, binding = 0) uniform Params
{
    vec2 u_sourceSize;
    vec2 u_outputSize;
};

const float EDGE_THRESHOLD = 8.0 / 255.0;
const float EDGE_SHARPNESS = 2.0;
const float MAX_DELTA = 23.0 / 255.0;

vec2 weigh(float dx, float dy, float c, vec3 data)
{
    float edge = dx * data.z + dy * data.y;
    float x = dx * dx + dy * dy + edge * edge * (clamp(c * c * data.x, 0.0, 1.0) * 0.7 - 1.0);
    float a = x - 4.0;
    float w = (x * a - a) * a * a;
    return vec2(w, w * c);
}

void main()
{
    vec2 texel = 1.0 / u_sourceSize;
    vec3 color = textureLod(u_image, v_texCoord, 0.0).rgb;
    vec2 pos = v_texCoord * u_sourceSize + vec2(-0.5, 0.5);
    vec2 base = floor(pos);
    vec2 pl = pos - base;
    vec2 at = base * texel;
    vec4 left = textureGather(u_image, at, 1);

    if (abs(left.z - left.y) + abs(color.g - left.y) + abs(color.g - left.z) > EDGE_THRESHOLD)
    {
        at.x += texel.x;
        vec4 right = textureGather(u_image, at + vec2(texel.x, 0.0), 1);
        vec4 upDown = vec4(textureGather(u_image, at + vec2(0.0, -texel.y), 1).wz,
                           textureGather(u_image, at + vec2(0.0, texel.y), 1).yx);
        float mean = (left.y + left.z + right.x + right.w) * 0.25;
        left -= mean;
        right -= mean;
        upDown -= mean;
        float center = color.g - mean;
        float sum = dot(abs(left), vec4(1.0)) + dot(abs(right), vec4(1.0)) + dot(abs(upDown), vec4(1.0));
        float k = 10.14185 / max(sum, 1e-4);
        float RxLz = right.x - left.z, RwLy = right.w - left.y;
        vec2 dir = vec2(RxLz + RwLy, RxLz - RwLy);
        vec3 data = vec3(k * k, dir * inversesqrt(dot(dir, dir) + 3.07574e-5));

        vec2 w = weigh(pl.x,       pl.y + 1.0, upDown.x, data);
        w += weigh(pl.x - 1.0, pl.y + 1.0, upDown.y, data);
        w += weigh(pl.x - 1.0, pl.y - 2.0, upDown.z, data);
        w += weigh(pl.x,       pl.y - 2.0, upDown.w, data);
        w += weigh(pl.x + 1.0, pl.y - 1.0, left.x, data);
        w += weigh(pl.x,       pl.y - 1.0, left.y, data);
        w += weigh(pl.x,       pl.y,       left.z, data);
        w += weigh(pl.x + 1.0, pl.y,       left.w, data);
        w += weigh(pl.x - 1.0, pl.y - 1.0, right.x, data);
        w += weigh(pl.x - 2.0, pl.y - 1.0, right.y, data);
        w += weigh(pl.x - 2.0, pl.y,       right.z, data);
        w += weigh(pl.x - 1.0, pl.y,       right.w, data);

        float hi = max(max(left.y, left.z), max(right.x, right.w));
        float lo = min(min(left.y, left.z), min(right.x, right.w));
        float y = clamp(EDGE_SHARPNESS * w.y / w.x, lo, hi);
        color = clamp(color + clamp(y - center, -MAX_DELTA, MAX_DELTA), 0.0, 1.0);
    }
    o_color = vec4(color, 1.0);
}
