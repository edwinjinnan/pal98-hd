#!/usr/bin/env python3
"""国风进度条素材（2026-12-11 用户：进度条没质感）。程序生成，写进 ui/：
  bar_groove.png  凹槽：外圈深铜线 + 铜边渐变 + 内部漆黑槽带内阴影，两端圆头。引擎横向三段拉伸（两端各 H 像素不变形）。
  bar_hp.png      体力填充：朱红竖向渐变 + 顶部光泽 + 横向笔刷纹
  bar_mp.png      真气填充：青碧，同上
高 H=48（设计时按 1/4 用），长 W=768。用法：make_bars.py"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "pack/hd2d/ui")
W, H = 768, 48
rng = np.random.default_rng(7)


def lerp3(stops, n):
    xs = np.linspace(0, 1, n)
    out = np.zeros((n, 3))
    for i in range(3):
        out[:, i] = np.interp(xs, [s[0] for s in stops], [s[1][i] for s in stops])
    return out


def capsule_mask(w, h, inset=0.0, ss=4):
    m = Image.new("L", (w * ss, h * ss), 0)
    r = (h / 2 - inset) * ss
    ImageDraw.Draw(m).rounded_rectangle([inset * ss, inset * ss, (w - inset) * ss - 1, (h - inset) * ss - 1], radius=r, fill=255)
    return np.asarray(m.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255


# 凹槽
outer = capsule_mask(W, H, 0.5)
rim = capsule_mask(W, H, 3.0)
chan = capsule_mask(W, H, 9.0)
img = np.zeros((H, W, 4), np.float32)
img[..., :3] = np.array([52, 30, 14])                                    # 外圈深铜线
bronze = lerp3([(0, (236, 206, 140)), (0.45, (190, 140, 74)), (1, (110, 70, 32))], H)
img[..., :3] = img[..., :3] * (1 - rim[..., None]) + bronze[:, None, :] * rim[..., None]
lac = lerp3([(0, (22, 12, 8)), (0.5, (44, 28, 18)), (1, (58, 38, 24))], H)   # 漆槽：上深下浅（内阴影）
img[..., :3] = img[..., :3] * (1 - chan[..., None]) + lac[:, None, :] * chan[..., None]
img[..., 3] = outer * 255
Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(os.path.join(OUT, "bar_groove.png"))


def fill(stops, name):
    g = lerp3(stops, H)[:, None, :].repeat(W, 1)
    streak = rng.normal(0, 1, (H, W // 6)).astype(np.float32)          # 横向笔刷纹：横向拉长的噪声
    streak = np.asarray(Image.fromarray(streak).resize((W, H), Image.BICUBIC))
    import cv2; streak = cv2.GaussianBlur(streak, (0, 0), 0.6)
    g = g * (1 + 0.05 * streak[..., None])
    yy = np.arange(H)[:, None] / H
    gloss = np.clip(1 - np.abs(yy - 0.22) / 0.14, 0, 1) * 0.35               # 顶部一道光泽
    g = g + (255 - g) * gloss[..., None]
    a = np.full((H, W), 255, np.float32)
    out = np.dstack([np.clip(g, 0, 255), a]).astype(np.uint8)
    Image.fromarray(out).save(os.path.join(OUT, name))


fill([(0, (255, 168, 132)), (0.35, (226, 70, 44)), (0.75, (160, 30, 18)), (1, (96, 14, 8))], "bar_hp.png")
fill([(0, (186, 230, 214)), (0.35, (70, 150, 150)), (0.75, (30, 98, 112)), (1, (14, 56, 72))], "bar_mp.png")
print("ok")
