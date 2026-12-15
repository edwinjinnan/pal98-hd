#!/usr/bin/env python3
"""去掉地图整景图边缘的「拉丝」带（2026-12-14）。
根因：2026-12-11 晚 map_rewarp.py 旧版写回用 cv2.BORDER_REPLICATE：输出像素 p 取输入 A·(p + field(p))，取样点落在
输入画布外时被夹到画布边上，于是挪空的边被「边缘那一行/列像素」拉伸填满，成了竖条纹（顶边）/ 横条纹（左边）。
之后 map_rewarp 改成挪空处留透明（引擎对这些地块用原版像素），但当时已写回的 1 81 100 147 156 195 六张图没重做。

做法：不重做对齐（之后还有别的修正叠在上面，如 147 的局部偏移），而是把「当时从画布外取样」的区域算出来设成透明：
1. 重扭前的原块在 work/rewarp/<图>/（map_rewarp 只备份一次），现块在 pack/hd2d/map/<图>/。
2. 两边缩到 1/8，在离边 ≥ 2048 高清像素的内部用 ECC 求仿射（排除拉伸带本身干扰）；OpenCV 给的是 原 → 现，取逆。
   相关 < 0.9 当作对不上，不动。
3. 现块每个像素按这个仿射映到原块坐标；落在原块画布 [0, nx·512) × [0, ny·512) 之外的，就是当时拉伸出来的。
   局部位移场限 ±16 原版像素（=64 高清像素），所以边界再往里多收 MARGIN 高清像素，宁可多退一点原版地块，不留条纹。
不按「相邻像素是否几乎相同」判：有旋转时拉伸像素不是严格复制，阈值怎么取都有图漏判或误伤（147 大片平坦红地）。
用法：destreak.py 图号... [--dry]（只报仿射与透明像素数，写 work/destreak/<图>_mask.png 预览）。现块先备份到 work/destreak/<图>/。"""
import os
import re
import shutil
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
C = 512
MH, MW = (128 * 16 + 8) * 4, (64 * 32 + 16) * 4     # 地图实际范围（高清像素）
MARGIN = 64                                         # 局部位移场上限（16 原版像素）
K = 8                                               # 求仿射时的缩小倍数


def load(d):
    fs = [f for f in os.listdir(d) if re.fullmatch(r"\d+_\d+\.png", f)]
    xy = [tuple(map(int, f[:-4].split("_"))) for f in fs]
    nx, ny = max(x for x, _ in xy) + 1, max(y for _, y in xy) + 1
    full = np.zeros((ny * C, nx * C, 4), np.uint8)
    for f, (x, y) in zip(fs, xy):
        full[y * C:(y + 1) * C, x * C:(x + 1) * C] = np.asarray(Image.open(os.path.join(d, f)).convert("RGBA"))
    return full, xy, nx, ny


def gray_small(full):
    g = cv2.cvtColor(full[..., :3], cv2.COLOR_RGB2GRAY)
    return cv2.resize(g, (g.shape[1] // K, g.shape[0] // K), interpolation=cv2.INTER_AREA).astype(np.float32)


def main():
    dry = "--dry" in sys.argv
    for m in [int(a) for a in sys.argv[1:] if a.isdigit()]:
        d = os.path.join(ROOT, "pack", "hd2d", "map", f"{m:04d}")
        src_d = os.path.join(ROOT, "work", "rewarp", f"{m:04d}")
        cur, xy, cnx, cny = load(d)
        src, _, snx, sny = load(src_d)
        gc, gs = gray_small(cur), gray_small(src)
        h = max(gc.shape[0], gs.shape[0]); w = max(gc.shape[1], gs.shape[1])
        gc = cv2.copyMakeBorder(gc, 0, h - gc.shape[0], 0, w - gc.shape[1], cv2.BORDER_CONSTANT)
        gs = cv2.copyMakeBorder(gs, 0, h - gs.shape[0], 0, w - gs.shape[1], cv2.BORDER_CONSTANT)
        inner = np.zeros((h, w), np.uint8)
        e = 2048 // K
        inner[e:min(MH // K, h) - e, e:min(MW // K, w) - e] = 1
        inner &= (cur[::K, ::K, 3][:h, :w] > 128).astype(np.uint8) if cur.shape[0] // K >= h else inner
        # 初值：SIFT 特征匹配 + RANSAC 仿射（原 → 现）；位移大时 ECC 从单位阵出发够不着（81 100 147 156）
        init = np.eye(2, 3, dtype=np.float32)
        sift = cv2.SIFT_create(8000)
        k1, d1 = sift.detectAndCompute(gs.astype(np.uint8), inner)
        k2, d2 = sift.detectAndCompute(gc.astype(np.uint8), None)
        if d1 is not None and d2 is not None:
            good = [a for a, b in cv2.BFMatcher().knnMatch(d1, d2, k=2) if a.distance < 0.75 * b.distance]
            if len(good) >= 20:
                M0, inl = cv2.estimateAffine2D(np.float32([k1[g.queryIdx].pt for g in good]),
                                               np.float32([k2[g.trainIdx].pt for g in good]),
                                               method=cv2.RANSAC, ransacReprojThreshold=3)
                if M0 is not None:
                    init = M0.astype(np.float32)
        crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 300, 1e-6)
        cc = None
        for blur in (5, 9, 15):           # 不收敛就加大模糊再试
            try:
                cc, warp = cv2.findTransformECC(gs, gc, init.copy(), cv2.MOTION_AFFINE, crit, inner, blur)
                break
            except cv2.error:
                continue
        if cc is None or cc < 0.9:
            print(f"地图 {m}: ECC 对不上（相关 {cc}），不动", flush=True)
            continue
        # OpenCV 的 warp：原块坐标 → 现块坐标（gc(warp·x) ≈ gs(x)）；取逆得 现 → 原，换算到高清像素
        A = cv2.invertAffineTransform(warp).astype(np.float64)
        A[:, 2] *= K
        H, W = cur.shape[:2]
        ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
        sx = A[0, 0] * xs + A[0, 1] * ys + A[0, 2]
        sy = A[1, 0] * xs + A[1, 1] * ys + A[1, 2]
        out = (sx < MARGIN) | (sy < MARGIN) | (sx >= snx * C - MARGIN) | (sy >= sny * C - MARGIN)
        out[MH:, :] = False
        out[:, MW:] = False
        mask = out & (cur[..., 3] > 128)
        print(f"地图 {m}: ECC 相关 {cc:.3f}；仿射 现→原 [[{A[0,0]:.4f},{A[0,1]:.4f},{A[0,2]:.0f}],[{A[1,0]:.4f},{A[1,1]:.4f},{A[1,2]:.0f}]]"
              f"；原画布 {snx}x{sny} 块；设透明 {mask.sum()} 像素（地图范围内的 {mask.sum() / (MH * MW):.1%}）", flush=True)
        os.makedirs(os.path.join(ROOT, "work", "destreak"), exist_ok=True)
        prev = cur[::8, ::8, :3].copy()
        mm = mask[::8, ::8]
        prev[mm] = (prev[mm] * 0.3 + np.array([255, 0, 255]) * 0.7).astype(np.uint8)
        Image.fromarray(prev).save(os.path.join(ROOT, "work", "destreak", f"{m:04d}_mask.png"))
        if dry:
            continue
        bk = os.path.join(ROOT, "work", "destreak", f"{m:04d}")
        if not os.path.isdir(bk):
            shutil.copytree(d, bk)
        n = 0
        for x, y in xy:
            sub = mask[y * C:(y + 1) * C, x * C:(x + 1) * C]
            if not sub.any():
                continue
            blk = cur[y * C:(y + 1) * C, x * C:(x + 1) * C].copy()
            blk[sub, 3] = 0
            Image.fromarray(blk, "RGBA").save(os.path.join(d, f"{x}_{y}.png"))
            n += 1
        print(f"  写回 {n} 块（备份 {bk}）", flush=True)


if __name__ == "__main__":
    main()
