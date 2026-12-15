#!/usr/bin/env python3
"""整理 tools/fix_black.py 留下的透明（2026-12-14）：同一片暗区 / 填充区只用一种来源，不让「填充高清版 / 原版」和「AI 原画」
逐像素交错成麻点（放宽近黑阈值后地图 57 暗色泥地、225 填充与非填充地块交错的虚空都出现过）。
全部在 1 倍分辨率上按区域判（整景图每 4×4 高清像素一格）：
  候选格 = 原版是填充地块且高清这一格透明或暗（平均颜色最大 < 40）；或原版平滑亮度（3×3）≤ 40 的非填充暗处且高清透明或近乎纯黑（< 20）。
  另：非填充、高清有颜色（≥ 20）却透明的格子恢复不透明（有纹理的暗色地面不能透明，否则露出原版）。
  候选格按 8 连通分片，每片投票：透明格过半 → 整片透明（引擎用填充高清版；非填充的暗处露出原版暗色）；否则整片不透明
  （透明格恢复，颜色用 AI 原画——fix_black 只改了透明度）。重复运行结果不变。
用法：despeckle.py [地图号...]（默认全部）"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
S, C = 4, 512
H1, W1 = 128 * 16 + 8, 64 * 32 + 16
PACK = os.path.join(ROOT, "pack", "hd2d")


def one(m):
    from palfmt import read_palettes
    from palmap import render
    from produce_map import fill_mask
    mdir = os.path.join(PACK, "map", f"{m:04d}")
    xy = [tuple(map(int, f[:-4].split("_"))) for f in os.listdir(mdir) if f.endswith(".png") and f.count(".") == 1 and "_" in f]
    nx, ny = max(x for x, _ in xy) + 1, max(y for _, y in xy) + 1
    full = np.zeros((ny * C, nx * C, 4), np.uint8)
    for x, y in xy:
        full[y * C:(y + 1) * C, x * C:(x + 1) * C] = np.asarray(Image.open(os.path.join(mdir, f"{x}_{y}.png")).convert("RGBA"))
    G1h, G1w = full.shape[0] // S, full.shape[1] // S
    cell = full.reshape(G1h, S, G1w, S, 4).astype(np.float32).mean((1, 3))
    transp = cell[..., 3] < 128
    dark = cell[..., :3].max(-1) < 40
    pal = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())[0]
    o = render(m, pal)
    lum = np.where(o[..., 3] > 0, o[..., :3].max(-1), 0).astype(np.float32)
    lum = cv2.blur(lum, (3, 3))
    f1 = fill_mask(m)
    fillr = np.zeros((G1h, G1w), bool)
    darkr = np.zeros((G1h, G1w), bool)
    h, w = min(G1h, H1), min(G1w, W1)
    fillr[:h, :w] = f1[:h, :w] & (lum[:h, :w] > 20)
    darkr[:h, :w] = (lum[:h, :w] > 0) & (lum[:h, :w] <= 40) & ~f1[:h, :w]
    # 非填充的暗处只认「高清近乎纯黑（< 20）的虚空」：有纹理的暗色地面（地图 55 鹅卵石）不能投成透明，否则露出原版
    vdark = cell[..., :3].max(-1) < 20
    cand = (fillr & (transp | dark)) | (darkr & (transp | vdark))
    # 非填充、高清有颜色（不近黑）却透明的格子：之前误投成透明的有纹理地面，恢复不透明
    lost = ~fillr & transp & (cell[..., :3].max(-1) >= 20)
    n, lab = cv2.connectedComponents(cand.astype(np.uint8), connectivity=8)
    tsum = np.bincount(lab.ravel(), (cand & transp).ravel().astype(np.float64), n)
    csum = np.bincount(lab.ravel(), cand.ravel().astype(np.float64), n)
    goT = tsum * 2 >= csum
    goT[0] = False
    want_t = goT[lab] & cand          # 这一格要透明
    want_o = ~goT[lab] & cand         # 这一格要不透明
    wt4 = np.repeat(np.repeat(want_t, S, 0), S, 1)
    wo4 = np.repeat(np.repeat(want_o, S, 0), S, 1)
    a = full[..., 3]
    set0 = wt4 & (a > 0)
    # 原版明显有颜色（平滑亮度 > 40）的填充地块上、高清近乎纯黑（< 14）的格子是两级画法没画的块（缺陷），不恢复
    # （2026-12-14：地图 57 的这种块和旁边 AI 画的暗地面连成一片，投成不透明，64 万像素又变回黑）
    artifact = np.zeros((G1h, G1w), bool)
    artifact[:h, :w] = f1[:h, :w] & (lum[:h, :w] > 40)
    artifact &= cell[..., :3].max(-1) < 14
    set255 = (wo4 | np.repeat(np.repeat(lost, S, 0), S, 1)) & (a < 255) & ~np.repeat(np.repeat(artifact, S, 0), S, 1)
    nch = 0
    for x, y in xy:
        s0 = set0[y * C:(y + 1) * C, x * C:(x + 1) * C]
        s1 = set255[y * C:(y + 1) * C, x * C:(x + 1) * C]
        if s0.any() or s1.any():
            blk = full[y * C:(y + 1) * C, x * C:(x + 1) * C].copy()
            blk[s0, 3] = 0
            blk[s1, 3] = 255
            Image.fromarray(blk, "RGBA").save(os.path.join(mdir, f"{x}_{y}.png"))
            nch += 1
    return m, int(set0.sum()), int(set255.sum()), nch


if __name__ == "__main__":
    maps = [int(v) for v in sys.argv[1:] if v.isdigit()] or sorted(int(v) for v in os.listdir(os.path.join(PACK, "map")) if v.isdigit())
    t0 = t1 = 0
    with ProcessPoolExecutor(4) as ex:
        for m, a0, a1, n in ex.map(one, maps):
            t0 += a0
            t1 += a1
            if n:
                print(f"地图 {m}: 改透明 {a0}、恢复不透明 {a1} 高清像素（{n} 块）", flush=True)
    print(f"共改透明 {t0}、恢复 {t1} 高清像素")
