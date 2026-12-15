#!/usr/bin/env python3
"""补画之后的收尾蒙版（2026-12-14，用户：接缝和灌木也修掉，别留尾巴）。为 tools/fill_holes.py 生成「要重画」的蒙版（值 2）：
  1. 接缝：每个补画窗口（work/fill_holes/<图>/w*/mask.png）的补画区边界（和别的窗口、和原有高清的交界都算，地图外沿不算），外扩 ±12 原版像素。
     相邻窗口各画各的，边界上内容断开（地图 1 顶边树林一条横线）、色调台阶（地图 81 草地矩形）。
  2. 多出来的物件：补画区里，原版平整（3×3 亮度标准差小）的地方，高清比「颜色对齐后的原版」明显不同的成块东西
     （AI 自己加的灌木、石堆——地图 81 小屋旁）：高清（σ=3 模糊）和「原版经颜色仿射后」相差 > 60，连通 ≥ 40 原版像素，外扩 4 原版像素。
只在补画区里取，原有高清一个像素不碰。
用法：fill_cleanup.py <地图号>... --out <蒙版目录> [--preview 目录]（写 1 倍预览：接缝青、物件品红）"""
import os
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes  # noqa: E402
from palmap import render  # noqa: E402

S, C = 4, 512
H1, W1 = 128 * 16 + 8, 64 * 32 + 16
WW, WH = 360, 240


def windows_masks(m):
    d = os.path.join(ROOT, "work", "fill_holes", f"{m:04d}")
    out = []
    for w in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        mk = os.path.join(d, w, "mask.png")
        if w.startswith("w") and os.path.exists(mk) and os.path.exists(os.path.join(d, w, "ai.png")):
            x0, y0 = map(int, w[1:].split("_"))
            g = np.asarray(Image.open(mk))[..., 3] == 0
            g = cv2.resize(g.astype(np.uint8), (WW, WH), interpolation=cv2.INTER_NEAREST).astype(bool)
            out.append((x0, y0, g))
    return out


def one(m, outdir, prev):
    wins = windows_masks(m)
    if not wins:
        return m, 0, 0
    P = np.zeros((H1, W1), bool)
    edges = np.zeros((H1, W1), bool)
    for x0, y0, g in wins:
        h, w = min(WH, H1 - y0), min(WW, W1 - x0)
        P[y0:y0 + h, x0:x0 + w] |= g[:h, :w]
        e = g ^ cv2.erode(g.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        edges[y0:y0 + h, x0:x0 + w] |= e[:h, :w]
    # 窗口补画区的所有边界（和别的窗口、和原有高清的交界都算：交界处同样内容断开，地图 1 顶边树林横线），地图外沿不算
    border = np.zeros((H1, W1), bool)
    border[:2, :] = border[-2:, :] = True
    border[:, :2] = border[:, -2:] = True
    # 接缝带两侧都扩：断层就在补画区边界上，只扩进补画区（旧写法 & P）时边界外侧原有高清不在带里，拼贴后缝还在（2026-12-15 地图 1 高清 y≈435）
    seam = cv2.dilate((edges & ~border).astype(np.uint8), np.ones((25, 25), np.uint8)).astype(bool)
    # 多出来的物件
    pal = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())[0]
    o = render(m, pal)
    rgb1 = np.where(o[..., 3:] > 0, o[..., :3], 0).astype(np.float32)
    mdir = os.path.join(ROOT, "pack", "hd2d", "map", f"{m:04d}")
    hd1 = np.zeros((H1, W1, 3), np.float32)
    for f in os.listdir(mdir):
        if f.endswith(".png") and f.count(".") == 1 and "_" in f:
            cx, cy = map(int, f[:-4].split("_"))
            a = np.asarray(Image.open(os.path.join(mdir, f)).convert("RGB")).astype(np.float32).reshape(C // S, S, C // S, S, 3).mean((1, 3))
            y0, x0 = cy * (C // S), cx * (C // S)
            h, w = min(C // S, H1 - y0), min(C // S, W1 - x0)
            if h > 0 and w > 0:
                hd1[y0:y0 + h, x0:x0 + w] = a[:h, :w]
    lum = rgb1.max(-1)
    flat = cv2.blur(lum, (5, 5))
    flat = np.sqrt(np.maximum(cv2.blur(lum * lum, (5, 5)) - flat * flat, 0)) < 14            # 原版平整
    ob = cv2.GaussianBlur(rgb1, (0, 0), 3)
    hb = cv2.GaussianBlur(hd1, (0, 0), 3)
    ref = ~P & (lum > 10) & (hd1.max(-1) > 10)
    objs = np.zeros((H1, W1), bool)
    if ref.sum() > 2000:
        X = np.c_[ob[ref], np.ones(int(ref.sum()), np.float32)]
        M = np.linalg.lstsq(X, hb[ref], rcond=None)[0]
        pred = (np.c_[ob.reshape(-1, 3), np.ones(H1 * W1, np.float32)] @ M).reshape(H1, W1, 3)
        # 和「颜色对齐后的原版」比：原版平地，高清却明显偏离预测颜色（灌木深绿、石头灰白）
        dev = np.abs(hb - pred).sum(-1)
        cand = P & cv2.erode(flat.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & (dev > 60)
        n, lab, st, _ = cv2.connectedComponentsWithStats(cand.astype(np.uint8), connectivity=8)
        keep = np.zeros(n, bool)
        keep[1:] = st[1:, 4] >= 40
        objs = cv2.dilate(keep[lab].astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & P
    kind = np.zeros((H1, W1), np.uint8)
    kind[seam | objs] = 2
    os.makedirs(outdir, exist_ok=True)
    Image.fromarray(kind).save(os.path.join(outdir, f"{m:04d}.png"))
    if prev:
        os.makedirs(prev, exist_ok=True)
        v = hd1.astype(np.uint8).copy()
        v[seam] = (v[seam] * 0.4 + np.array([0, 255, 255]) * 0.6).astype(np.uint8)
        v[objs] = (v[objs] * 0.3 + np.array([255, 0, 255]) * 0.7).astype(np.uint8)
        Image.fromarray(v).save(os.path.join(prev, f"{m:04d}.png"))
    return m, int(seam.sum()), int(objs.sum())


if __name__ == "__main__":
    a = sys.argv[1:]
    outdir = a[a.index("--out") + 1]
    prev = a[a.index("--preview") + 1] if "--preview" in a else None
    skip = {outdir, prev}
    for m in [int(v) for v in a if v.isdigit() and v not in skip]:
        _, ns, no = one(m, outdir, prev)
        print(f"地图 {m}: 接缝带 {ns} 原版像素，多出的物件 {no} 原版像素", flush=True)
