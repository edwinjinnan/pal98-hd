#!/usr/bin/env python3
"""补画区的大尺度色调统一（2026-12-14）：tools/fill_holes.py 按窗口一块块补画，每块单独泊松融合到「当时的周围」，相邻窗口
之间仍有一块块色调台阶（地图 1、81 顶边草地看得出矩形）。这里不动 AI 画的细节，只换补画区的低频（大尺度明暗色调）：
  1. 1/8 高清分辨率上，补画区外不透明的高清像素拟合「原版低频 → 高清低频」的 3×4 颜色仿射（全图一套），补画区的目标低频
     T = 仿射(原版低频)——明暗关系跟原版（树林暗、草地亮），整张图一个色调，不再一块一个样；
  2. 补画区边界外「实际高清低频 − T」的差，调和插值（拉普拉斯方程，雅可比迭代）铺进补画区，让补画区边缘和周围高清严丝合缝；
  3. 补画区像素 += 放大后的（T + 插值差 − 现低频），边缘羽化。
补画区 = work/fill_holes/<图>/w*/mask.png 的蒙版并集。改前的块备份到 work/fill_harmonize/<图>/。
用法：fill_harmonize.py <地图号>... [--dry]（只报每图补画区大小和改动幅度）"""
import os
import shutil
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes  # noqa: E402
from palmap import render  # noqa: E402

S, C, K = 4, 512, 8                # 高清倍数、块边长、低频网格缩小倍数
WW, WH = 360, 240
SIG = 6.0                          # 低频：1/8 网格上 σ=6（≈ 48 高清像素）


def painted_mask(m, H, W):
    P = np.zeros((H, W), bool)
    d = os.path.join(ROOT, "work", "fill_holes", f"{m:04d}")
    for w in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        mk = os.path.join(d, w, "mask.png")
        if not w.startswith("w") or not os.path.exists(os.path.join(d, w, "ai.png")) or not os.path.exists(mk):
            continue
        x0, y0 = map(int, w[1:].split("_"))
        g = np.asarray(Image.open(mk))[..., 3] == 0
        g = cv2.resize(g.astype(np.uint8), (WW * S, WH * S), interpolation=cv2.INTER_NEAREST).astype(bool)
        X0, Y0 = x0 * S, y0 * S
        h, w_ = min(WH * S, H - Y0), min(WW * S, W - X0)
        P[Y0:Y0 + h, X0:X0 + w_] |= g[:h, :w_]
    return P


def laplace_fill(D, known, iters=800):
    """known 处固定 D，其余处解拉普拉斯方程（雅可比迭代；先用大模糊填一个初值加快收敛）。"""
    out = D.copy()
    k = known.astype(np.float32)[..., None]
    num = cv2.GaussianBlur(D * k, (0, 0), 16)
    den = cv2.GaussianBlur(k[..., 0], (0, 0), 16)[..., None]
    out = np.where(known[..., None], D, num / np.maximum(den, 1e-3))
    ker = np.array([[0, .25, 0], [.25, 0, .25], [0, .25, 0]], np.float32)
    for _ in range(iters):
        nb = cv2.filter2D(out, -1, ker, borderType=cv2.BORDER_REPLICATE)
        out = np.where(known[..., None], D, nb)
    return out


def one(m, dry):
    pal = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())[0]
    o = render(m, pal)
    rgb1 = np.where(o[..., 3:] > 0, o[..., :3], 0).astype(np.uint8)
    mdir = os.path.join(ROOT, "pack", "hd2d", "map", f"{m:04d}")
    xy = [tuple(map(int, f[:-4].split("_"))) for f in os.listdir(mdir) if f.endswith(".png") and f.count(".") == 1 and "_" in f]
    nx, ny = max(x for x, _ in xy) + 1, max(y for _, y in xy) + 1
    H, W = ny * C, nx * C
    full = np.zeros((H, W, 4), np.uint8)
    for x, y in xy:
        full[y * C:(y + 1) * C, x * C:(x + 1) * C] = np.asarray(Image.open(os.path.join(mdir, f"{x}_{y}.png")).convert("RGBA"))
    P = painted_mask(m, H, W) & (full[..., 3] == 255)
    if not P.any():
        return m, "没有补画区"
    h8, w8 = H // K, W // K
    cur8 = cv2.resize(full[..., :3], (w8, h8), interpolation=cv2.INTER_AREA).astype(np.float32)
    op8 = cv2.resize((full[..., 3] == 255).astype(np.float32), (w8, h8), interpolation=cv2.INTER_AREA) > 0.99
    P8 = cv2.resize(P.astype(np.float32), (w8, h8), interpolation=cv2.INTER_AREA) > 0.01
    o8 = np.zeros((h8, w8, 3), np.float32)
    oo = cv2.resize(rgb1, (rgb1.shape[1] * S // K, rgb1.shape[0] * S // K), interpolation=cv2.INTER_AREA).astype(np.float32)
    o8[:min(h8, oo.shape[0]), :min(w8, oo.shape[1])] = oo[:h8, :w8]
    Lc = cv2.GaussianBlur(cur8, (0, 0), SIG)
    Lo = cv2.GaussianBlur(o8, (0, 0), SIG)
    ref = op8 & ~cv2.dilate(P8.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & (o8.max(-1) > 10)
    if ref.sum() < 500:
        return m, f"补画区外可对照的高清太少（{int(ref.sum())}），不动"
    X = np.c_[Lo[ref], np.ones(int(ref.sum()), np.float32)]
    M = np.linalg.lstsq(X, Lc[ref], rcond=None)[0]
    T = (np.c_[Lo.reshape(-1, 3), np.ones(h8 * w8, np.float32)] @ M).reshape(h8, w8, 3)
    known = ~P8 & op8
    Dh = laplace_fill(Lc - T, known)
    corr = np.where(P8[..., None], T + Dh - Lc, 0).astype(np.float32)
    corr = cv2.GaussianBlur(corr, (0, 0), 2)
    amp = float(np.abs(corr[P8]).mean())
    if dry:
        return m, f"补画区 {int(P.sum())} 高清像素，平均改动 {amp:.1f}（0–255）"
    c4 = cv2.resize(corr, (W, H), interpolation=cv2.INTER_LINEAR)
    wgt = cv2.GaussianBlur(P.astype(np.float32), (0, 0), 3)
    wgt = np.where(P, 1.0, wgt)[..., None]
    new = np.clip(full[..., :3].astype(np.float32) + c4 * wgt, 0, 255).astype(np.uint8)
    nch = 0
    bk = os.path.join(ROOT, "work", "fill_harmonize", f"{m:04d}")
    for x, y in xy:
        sl = (slice(y * C, (y + 1) * C), slice(x * C, (x + 1) * C))
        if not (wgt[sl][..., 0] > 0.01).any():
            continue
        p = os.path.join(mdir, f"{x}_{y}.png")
        os.makedirs(bk, exist_ok=True)
        if not os.path.exists(os.path.join(bk, f"{x}_{y}.png")):
            shutil.copy2(p, os.path.join(bk, f"{x}_{y}.png"))
        blk = full[sl].copy()
        blk[..., :3] = new[sl]
        Image.fromarray(blk, "RGBA").save(p)
        nch += 1
    return m, f"补画区 {int(P.sum())} 高清像素，平均改动 {amp:.1f}，写 {nch} 块"


if __name__ == "__main__":
    a = sys.argv[1:]
    dry = "--dry" in a
    for m in [int(v) for v in a if v.isdigit()]:
        print(f"地图 {m}: " + one(m, dry)[1], flush=True)
