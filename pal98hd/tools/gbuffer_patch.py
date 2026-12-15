#!/usr/bin/env python3
"""给 tools/fill_holes.py 补画过的地方补「法线 + 深度」（光影用，map/<图>/g/<列>_<行>.png，RGBA = 法线 xyz + 深度）。
用 .venv-ml 运行（模型同 tools/gbuffer.py：Depth Anything V2 Small + Marigold normals）。
每个补画窗口（work/fill_holes/<图>/w<x>_<y>/）：拼出窗口现在的高清图 → 估深度、法线 → 深度是每张图各自归一的相对值，
在窗口里「原来就有法线深度、且不是这次补画」的像素上把新深度线性对齐到旧深度（最小二乘 a·d + b），免得补画处光影明暗跳一截；
只写补画蒙版内（往外羽化 3 高清像素）。原 g 块先备份到 work/fill_holes/<图>/g_orig/。
用法：.venv-ml/bin/python tools/gbuffer_patch.py <地图号>...（默认 work/fill_holes 下全部）"""
import os
import shutil
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from gbuffer import models  # noqa: E402

S, C = 4, 512
PACK = os.path.join(ROOT, "pack", "hd2d")


def load(d, X0, Y0, X1, Y1, ch):
    out = np.zeros((Y1 - Y0, X1 - X0, ch), np.uint8)
    have = np.zeros((Y1 - Y0, X1 - X0), bool)
    for cy in range(Y0 // C, (Y1 - 1) // C + 1):
        for cx in range(X0 // C, (X1 - 1) // C + 1):
            p = os.path.join(d, f"{cx}_{cy}.png")
            if not os.path.exists(p):
                continue
            b = np.asarray(Image.open(p).convert("RGBA" if ch == 4 else "RGB"))
            if b.shape[0] != C:          # 发行包里法线深度块可能是缩小存的
                b = np.asarray(Image.fromarray(b).resize((C, C), Image.BILINEAR))
            bx0, by0 = max(X0, cx * C), max(Y0, cy * C)
            bx1, by1 = min(X1, (cx + 1) * C), min(Y1, (cy + 1) * C)
            out[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0] = b[by0 - cy * C:by1 - cy * C, bx0 - cx * C:bx1 - cx * C]
            have[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0] = True
    return out, have


def patch_window(m, wd, dev):
    import torch  # noqa: F401
    x0, y0 = map(int, os.path.basename(wd)[1:].split("_"))
    mk = os.path.join(wd, "mask.png")
    if not os.path.exists(os.path.join(wd, "ai.png")) or not os.path.exists(mk):
        return "无结果，跳过"
    mdir = os.path.join(PACK, "map", f"{m:04d}")
    gdir = os.path.join(mdir, "g")
    os.makedirs(gdir, exist_ok=True)
    WW, WH = 360, 240
    X0, Y0, X1, Y1 = x0 * S, y0 * S, (x0 + WW) * S, (y0 + WH) * S
    rgb, _ = load(mdir, X0, Y0, X1, Y1, 3)
    g, gh = load(gdir, X0, Y0, X1, Y1, 4)
    hole = np.asarray(Image.open(mk))[..., 3] == 0
    hole = cv2.resize(hole.astype(np.uint8), (X1 - X0, Y1 - Y0), interpolation=cv2.INTER_NEAREST).astype(bool)
    dpipe, npipe = models(dev)
    img = Image.fromarray(rgb)
    depth = np.asarray(dpipe(img)["predicted_depth"].squeeze().float().cpu().numpy())
    depth = np.asarray(Image.fromarray(depth).resize(img.size, Image.BICUBIC))
    d = (depth - depth.min()) / max(depth.max() - depth.min(), 1e-6)
    n = npipe(img, num_inference_steps=4, ensemble_size=1, processing_resolution=768).prediction[0]
    n = np.asarray(Image.fromarray(((n * 0.5 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize(img.size, Image.BICUBIC))
    ref = gh & ~cv2.dilate(hole.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & (g[..., 3] > 0)
    if ref.sum() > 5000:
        A = np.c_[d[ref], np.ones(int(ref.sum()))]
        a, b = np.linalg.lstsq(A, g[..., 3][ref].astype(np.float32) / 255.0, rcond=None)[0]
        if a <= 0:   # 新旧深度反相关（2026-12-15：268 个窗口里 41 个，平地居多）：照用会让起伏颠倒，改用周围旧深度的平均值（平的）
            a, b = 0.0, float(np.mean(g[..., 3][ref])) / 255.0
        d = np.clip(a * d + b, 0, 1)
        how = f"深度对齐 a={a:.2f} b={b:.2f}（样本 {int(ref.sum())}）"
    else:
        how = "周围没有旧法线深度，按窗口自身归一"
    new = np.dstack([n, (d * 255).astype(np.uint8)]).astype(np.float32)
    w = cv2.GaussianBlur(hole.astype(np.float32), (0, 0), 1.5)
    w = np.where(hole, 1.0, np.clip(w * 2, 0, 1))[..., None]
    for cy in range(Y0 // C, (Y1 - 1) // C + 1):
        for cx in range(X0 // C, (X1 - 1) // C + 1):
            bx0, by0 = max(X0, cx * C), max(Y0, cy * C)
            bx1, by1 = min(X1, (cx + 1) * C), min(Y1, (cy + 1) * C)
            ww = w[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]
            if not (ww > 0).any():
                continue
            p = os.path.join(gdir, f"{cx}_{cy}.png")
            bk = os.path.join(ROOT, "work", "fill_holes", f"{m:04d}", "g_orig", f"{cx}_{cy}.png")
            if os.path.exists(p) and not os.path.exists(bk):
                os.makedirs(os.path.dirname(bk), exist_ok=True)
                shutil.copy2(p, bk)
            blk = np.asarray(Image.open(p).convert("RGBA")).copy() if os.path.exists(p) else np.zeros((C, C, 4), np.uint8)
            if blk.shape[0] != C:
                blk = np.asarray(Image.fromarray(blk).resize((C, C), Image.BILINEAR)).copy()
            dst = blk[by0 - cy * C:by1 - cy * C, bx0 - cx * C:bx1 - cx * C].astype(np.float32)
            blk[by0 - cy * C:by1 - cy * C, bx0 - cx * C:bx1 - cx * C] = (dst * (1 - ww) + new[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0] * ww).astype(np.uint8)
            Image.fromarray(blk, "RGBA").save(p)
    return how


def main():
    import torch
    dev = "mps" if torch.backends.mps.is_available() else "cpu"
    base = os.path.join(ROOT, "work", "fill_holes")
    maps = [int(v) for v in sys.argv[1:] if v.isdigit()] or sorted(int(v) for v in os.listdir(base) if v.isdigit())
    for m in maps:
        md = os.path.join(base, f"{m:04d}")
        wins = sorted(w for w in os.listdir(md) if w.startswith("w")) if os.path.isdir(md) else []
        for w in wins:
            print(f"地图 {m} {w}: {patch_window(m, os.path.join(md, w), dev)}", flush=True)


if __name__ == "__main__":
    main()
