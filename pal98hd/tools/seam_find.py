#!/usr/bin/env python3
"""找高清地图里的直线接缝（2026-12-15，用户：接缝也修掉，别留尾巴）。不看来源（补画窗口、当初分块出图、对齐重采样都可能留缝），直接看图：
横缝 = 某两行高清像素之间，沿 x 连续 ≥ RUN 像素，跨行亮度差（96 像素滑动平均）> 相邻几行的跨行差 × RATIO 且 > MIN_D，
而原版同一位置（按 4 倍缩回）没有这样的横边（原版跨行差 < ORIG_D）——原版有边的是画面本来的边（屋檐、台阶），不算。竖缝同理（转置）。
透明边缘 ±8 像素不算。
输出：<out>/<图>.png 1 倍蒙版（值 2 = 接缝两侧各 SPREAD 原版像素），给 tools/fill_quilt.py 用；--preview 写 1/2 尺寸标红预览。
用法：seam_find.py <地图号>... --out <目录> [--merge <已有蒙版目录>] [--preview <目录>] [--jobs N]"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from fill_quilt import load_map, PACK, S  # noqa: E402
from palfmt import read_palettes  # noqa: E402
from palmap import render  # noqa: E402

AVG, RUN, RATIO, MIN_D, ORIG_D, SPREAD = 96, 160, 3.0, 7.0, 10.0, 6


def rows_score(L, A):
    """L: HxW 亮度。返回 HxW bool：第 y 行与 y-1 行之间是横缝（标在 y 行）。"""
    d = np.zeros_like(L)
    d[1:] = np.abs(L[1:] - L[:-1])
    k = np.ones((1, AVG), np.float32) / AVG
    dm = cv2.filter2D(d, -1, k, borderType=cv2.BORDER_REFLECT)
    nb = [np.roll(dm, s, 0) for s in (-4, -3, -2, 2, 3, 4)]
    nm = np.median(np.stack(nb), 0)
    hit = (dm > MIN_D) & (dm > nm * RATIO)
    hit &= A
    return hit


def runs(hit, n):
    """只留沿 x 连续 ≥ n 的段。"""
    h = hit.astype(np.uint8)
    op = cv2.morphologyEx(h, cv2.MORPH_OPEN, np.ones((1, n), np.uint8))
    return op.astype(bool)


def one(m, outdir, merge, prev):
    pal = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())[0]
    o = render(m, pal)
    H1, W1 = o.shape[:2]
    lo = np.where(o[..., 3] > 0, o[..., :3].max(-1), 0).astype(np.float32)
    img = load_map(os.path.join(PACK, "map", f"{m:04d}"), H1 * S, W1 * S)
    L = img[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    A = cv2.erode((img[..., 3] >= 250).astype(np.uint8), np.ones((17, 17), np.uint8)).astype(bool)
    # 原版的横边、竖边（1 倍，跨行/跨列差 24 像素平均），放大到高清坐标
    def orig_edges(lo_):
        d = np.zeros_like(lo_)
        d[1:] = np.abs(lo_[1:] - lo_[:-1])
        d = cv2.blur(d, (24, 1))
        e = cv2.dilate((d > ORIG_D).astype(np.uint8), np.ones((5, 3), np.uint8)).astype(bool)   # 上下各 2 原版像素容差
        return np.repeat(np.repeat(e, S, 0), S, 1)
    eh = orig_edges(lo)
    ev = orig_edges(lo.T.copy()).T
    hz = runs(rows_score(L, A) & ~eh, RUN)
    vt = runs(rows_score(L.T.copy(), A.T.copy()) & ~ev.T, RUN).T
    seam = hz | vt
    s1 = seam.reshape(H1, S, W1, S).any((1, 3))
    k = cv2.dilate(s1.astype(np.uint8), np.ones((2 * SPREAD + 1, 2 * SPREAD + 1), np.uint8)).astype(bool)
    kind = np.zeros((H1, W1), np.uint8)
    if merge:
        p = os.path.join(merge, f"{m:04d}.png")
        if os.path.exists(p):
            kind[np.asarray(Image.open(p)) == 2] = 2
    kind[k] = 2
    os.makedirs(outdir, exist_ok=True)
    Image.fromarray(kind).save(os.path.join(outdir, f"{m:04d}.png"))
    if prev:
        os.makedirs(prev, exist_ok=True)
        v = img[::2, ::2, :3].copy()
        sm = cv2.dilate(seam.astype(np.uint8), np.ones((5, 5), np.uint8))[::2, ::2].astype(bool)
        v[sm] = (255, 0, 0)
        Image.fromarray(v).save(os.path.join(prev, f"{m:04d}.png"))
    return m, int(hz.any(1).sum()), int(vt.any(0).sum()), int(s1.sum())


def main():
    a = sys.argv[1:]
    get = lambda k: a[a.index(k) + 1] if k in a else None  # noqa: E731
    outdir, merge, prev = get("--out"), get("--merge"), get("--preview")
    jobs = int(get("--jobs") or 4)
    maps = [int(v) for i, v in enumerate(a) if v.isdigit() and not (i and a[i - 1].startswith("--"))]
    with ProcessPoolExecutor(jobs) as ex:
        for m, nh, nv, npx in ex.map(one, maps, [outdir] * len(maps), [merge] * len(maps), [prev] * len(maps)):
            print(f"地图 {m}: 横缝 {nh} 行、竖缝 {nv} 列，接缝像素（1 倍）{npx}", flush=True)


if __name__ == "__main__":
    main()
