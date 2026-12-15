#!/usr/bin/env python3
"""修已写进美术包的「错误纯黑」（2026-12-14，用户反馈仙灵岛外地图一大块黑；根因与工具侧修法见 tools/align.py black_holes）。
1. 整景图：不透明、纯黑（RGB 最大 < 14）、而原版这里是有颜色的填充地块（tools/align.py black_holes）的成片区域（连通 ≥ 64×64 高清像素，免得碰到 AI 画里的
   暗线、阴影——一个透明像素就会让整块地块退回原版）设透明；再往外扩 3 像素收掉插值留下的暗边（只动 RGB 最大 < 60 的像素）。
   引擎对这些地块退回填充地块高清版 / 原版，剩下退回原版的由 tools/fill_holes.py 调中转站补画。
2. 填充地块高清版（tools/produce_map.py fill_tiles 取的是「第一个完全不透明的实例」，正好取到了黑区）：原版有颜色、高清版纯黑的，
   改从画过的实例里挑（整块不透明、没有纯黑像素），取颜色离所有候选中位数最近的一个。没有候选的报出来，交给补画。
改动的文件先备份到 work/blackfix/<图>/（每个文件只备份一次）。
用法：fix_black.py [地图号...]（默认全部）[--dry]；环境变量 FIX_BLACK_MIN=像素数 改最小连片（引擎逐像素退回后，填充处的零星黑点用 16 即可：透明处直接用填充地块高清版）"""
import os
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes, rle_decode  # noqa: E402
from palmap import placements, render  # noqa: E402
from align import black_holes  # noqa: E402

S, C = 4, 512
PACK = os.path.join(ROOT, "pack", "hd2d")
MIN_AREA = 64 * 64       # 默认：成片的才动（引擎 2026-12-14 前一个透明像素就让整块地块退回原版）


def backup(m, path):
    bk = os.path.join(ROOT, "work", "blackfix", f"{m:04d}", os.path.relpath(path, PACK).replace("/", "__"))
    if not os.path.exists(bk):
        os.makedirs(os.path.dirname(bk), exist_ok=True)
        shutil.copy2(path, bk)


def fix_map(m, dry):
    from produce_map import plan
    pal = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())[0]
    o = render(m, pal)
    rgb1 = o[..., :3].copy()
    rgb1[o[..., 3] == 0] = 0
    mdir = os.path.join(PACK, "map", f"{m:04d}")
    xy = [tuple(map(int, f[:-4].split("_"))) for f in os.listdir(mdir) if f.endswith(".png") and f.count(".") == 1 and "_" in f]
    nx, ny = max(x for x, _ in xy) + 1, max(y for _, y in xy) + 1
    full = np.zeros((ny * C, nx * C, 4), np.uint8)
    for x, y in xy:
        full[y * C:(y + 1) * C, x * C:(x + 1) * C] = np.asarray(Image.open(os.path.join(mdir, f"{x}_{y}.png")).convert("RGBA"))
    H, W = full.shape[:2]
    from produce_map import fill_mask
    _, _, _, flat = plan(m)
    pl, frames = placements(m)
    fill1 = fill_mask(m)
    mx = full[..., :3].max(-1)
    sub = full[..., :3][:rgb1.shape[0] * S, :rgb1.shape[1] * S]
    hole = np.zeros((H, W), bool)
    hole[:sub.shape[0], :sub.shape[1]] = black_holes(sub, rgb1, S, fill1, int(os.environ.get("FIX_BLACK_DARK", 14)))   # 补画后收零星近黑点用 24
    seen_any = np.zeros((H, W), bool)              # 原版这里「看得见」（同一判据，不看高清颜色），收暗边只在这里收
    seen_any[:sub.shape[0], :sub.shape[1]] = black_holes(np.zeros_like(sub), rgb1, S, fill1)
    hole &= full[..., 3] > 128
    n, lab, st, _ = cv2.connectedComponentsWithStats(hole.astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = st[1:, 4] >= int(os.environ.get("FIX_BLACK_MIN", MIN_AREA))
    hole = keep[lab]
    fringe = cv2.dilate(hole.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool) & (mx < 60) & (full[..., 3] > 128) & seen_any
    hole |= fringe
    nch = 0
    if hole.any() and not dry:
        for x, y in xy:
            sub = hole[y * C:(y + 1) * C, x * C:(x + 1) * C]
            if not sub.any():
                continue
            p = os.path.join(mdir, f"{x}_{y}.png")
            backup(m, p)
            blk = full[y * C:(y + 1) * C, x * C:(x + 1) * C].copy()
            blk[sub, 3] = 0
            Image.fromarray(blk, "RGBA").save(p)
            nch += 1
    elif hole.any():
        nch = sum(1 for x, y in xy if hole[y * C:(y + 1) * C, x * C:(x + 1) * C].any())
    full[hole, 3] = 0

    # 2. 填充地块高清版
    fills = []
    for key in flat:
        mixed = key ^ ((0x9E3779B97F4A7C15 * (m + 1)) & 0xFFFFFFFFFFFFFFFF)
        fp = os.path.join(PACK, f"{mixed:016x}.png")
        inst = [q for q in pl if q[7] == key and q[0] == 0]
        t = rle_decode(frames[inst[0][6]])
        th, tw = t.shape
        om = float(pal[t[t >= 0]].max(1).mean())
        cur_black = True
        if os.path.exists(fp):
            a = np.asarray(Image.open(fp).convert("RGBA"))
            op = a[..., 3] > 128
            cur_black = (not op.any()) or a[..., :3][op].max() < 14
        if not cur_black or om <= 20:
            continue
        cands = []
        for layer, x, y, h, px, py, idx, k in inst:
            X0, Y0 = px * S, py * S
            if X0 < 0 or Y0 < 0 or Y0 + th * S > H or X0 + tw * S > W:
                continue
            tile = full[Y0:Y0 + th * S, X0:X0 + tw * S]
            if tile[..., 3].min() == 255 and tile[..., :3].max(-1).min() >= 14:
                cands.append(tile)
        if not cands:
            fills.append(f"填充 {mixed:016x} 无可用实例（原版亮度 {om:.0f}）")
            continue
        means = np.array([c[..., :3].reshape(-1, 3).mean(0) for c in cands])
        best = cands[int(np.argmin(np.abs(means - np.median(means, 0)).sum(1)))]
        if not dry:
            if os.path.exists(fp):
                backup(m, fp)
            Image.fromarray(best, "RGBA").save(fp)
        fills.append(f"填充 {mixed:016x} 换成画过的实例（候选 {len(cands)}）")
    return m, int(hole.sum()), nch, fills


def main():
    a = sys.argv[1:]
    dry = "--dry" in a
    maps = [int(v) for v in a if v.isdigit()] or sorted(int(v) for v in os.listdir(os.path.join(PACK, "map")) if v.isdigit())
    tot = 0
    with ProcessPoolExecutor(4) as ex:
        for m, npx, nch, fills in ex.map(fix_map, maps, [dry] * len(maps)):
            tot += npx
            if npx or fills:
                print(f"地图 {m}: 错误纯黑 {npx} 高清像素 → 透明（{nch} 块）" + ("；" + "；".join(fills) if fills else ""), flush=True)
    print(f"{'试算' if dry else '已写'}：{len(maps)} 张，共 {tot} 高清像素")


if __name__ == "__main__":
    main()
