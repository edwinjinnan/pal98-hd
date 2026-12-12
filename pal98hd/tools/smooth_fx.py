#!/usr/bin/env python3
"""退回原版像素的特效套：用「平滑放大」代替 AI 重画。
AI 重画这些套（细线、半透明、整屏小元素）位置/抠图总出问题，整套退回了原版像素，高清画面里显得一格一格。
这里不改内容，只把像素边缘变成平滑曲线：
  - 形状（不透明区域）：4 倍双三次放大后用 S 形软阈值收成平滑边缘（细线保持约 1 原版像素宽）；
  - 颜色：只在形状内部做归一化插值（不和透明底混色，没有黑边/品红边）；
  - 色块之间保留原版的分界（每种颜色单独放大，按距离取最近的颜色），不糊成一片。
位置、帧数、时序与原版完全一致，不会闪。
用法：smooth_fx.py <套号...> [--preview]"""
import os
import sys

import numpy as np
import cv2
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes, rle_decode, rle_key, sprite_frames  # noqa: E402

S = 4
PAL, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())


def smooth(idx):
    """idx: (h,w) 调色板下标，-1 透明。返回 (h*S, w*S, 4) uint8。"""
    h, w = idx.shape
    P = 3
    pad = np.pad(idx, P, constant_values=-1)
    H, W = pad.shape[0] * S, pad.shape[1] * S
    m = (pad >= 0).astype(np.float32)
    # 形状
    am = cv2.resize(m, (W, H), interpolation=cv2.INTER_CUBIC)
    am = cv2.GaussianBlur(am, (0, 0), S * 0.18)
    alpha = np.clip((am - 0.5) * 3.2 + 0.5, 0, 1)
    # 颜色：每种颜色一张「隶属度」图，平滑放大后取隶属度最大的颜色 → 色块分界平滑但不混色
    cols = np.unique(pad[pad >= 0])
    best = np.full((H, W), -1.0, np.float32)
    out = np.zeros((H, W, 3), np.float32)
    for c in cols:
        mc = (pad == c).astype(np.float32)
        u = cv2.resize(mc, (W, H), interpolation=cv2.INTER_CUBIC)
        u = cv2.GaussianBlur(u, (0, 0), S * 0.18)
        sel = u > best
        best[sel] = u[sel]
        out[sel] = PAL[c]
    # 色块交界处再轻微柔化一点（只在形状内）
    soft = cv2.GaussianBlur(out * alpha[..., None], (0, 0), S * 0.22)
    wgt = cv2.GaussianBlur(alpha, (0, 0), S * 0.22)[..., None]
    soft = soft / np.maximum(wgt, 1e-4)
    out = out * 0.55 + soft * 0.45
    rgba = np.dstack([np.clip(out, 0, 255), alpha * 255]).astype(np.uint8)
    return rgba[P * S:(P + h) * S, P * S:(P + w) * S]


SOFT = {53: 2.2}   # 额外柔化（高清像素 sigma）：雪点这类小圆点要软边，不要八角形


def soften(rgba, sigma):
    a = rgba[..., 3:].astype(np.float32) / 255.0
    pre = cv2.GaussianBlur(rgba[..., :3].astype(np.float32) * a, (0, 0), sigma)
    aa = cv2.GaussianBlur(a[..., 0], (0, 0), sigma)
    rgb = pre / np.maximum(aa[..., None], 1e-4)
    return np.dstack([np.clip(rgb, 0, 255), np.clip(aa * 1.15, 0, 1) * 255]).astype(np.uint8)


def run(n, preview=False, cat="fire", missing=False):
    buf = open(os.path.join(ROOT, "dump", cat, f"{n:04d}.bin"), "rb").read()
    fr = [buf] if cat in ("rgm", "ball") else (sprite_frames(buf) or [])   # 头像、道具图标是单张
    done, seen = 0, set()
    wd = os.path.join(ROOT, "work", "fire" if cat == "fire" else cat, f"smooth{n:04d}")
    os.makedirs(wd, exist_ok=True)
    for i, f in enumerate(fr):
        im = rle_decode(f)
        k = rle_key(f)
        if im is None or not (im >= 0).any() or k in seen:
            continue
        seen.add(k)
        if missing and os.path.exists(os.path.join(ROOT, "pack", "hd2d", f"{k:016x}.png")):
            continue        # --missing：只补没有高清图的帧
        rgba = smooth(im)
        if n in SOFT:
            rgba = soften(rgba, SOFT[n])
        Image.fromarray(rgba).save(os.path.join(wd, f"{i:02d}.png"))
        if not preview:
            Image.fromarray(rgba).save(os.path.join(ROOT, "pack", "hd2d", f"{k:016x}.png"))
        done += 1
    print(f"{cat}:{n} 平滑放大 {done} 帧" + ("（只预览，未写 pack）" if preview else ""))


if __name__ == "__main__":
    pv = "--preview" in sys.argv
    ms = "--missing" in sys.argv
    for a in sys.argv[1:]:
        if a.isdigit():
            run(int(a), pv, "fire", ms)
        elif ":" in a:          # 其他类别，如 abc:63
            c, k = a.split(":")
            run(int(k), pv, c, ms)
