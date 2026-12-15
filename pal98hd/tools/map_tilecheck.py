#!/usr/bin/env python3
"""按引擎的逻辑逐像素判定「游戏里实际画出来的是什么」（2026-12-14，用户反馈仙灵岛外地图大块黑）。
引擎（2026-12-14 起，sdlpal/video_gpu_hd.inc VIDEO_GPU_HDMapChunkSlot + shaders/gpu_hd/sprite_hd.frag）：
  地图地块按原版轮廓画；轮廓内每个像素：整景图这里不透明 → 整景图；否则这块有「填充地块高清版」（按内容指纹找，
  <包>/<指纹^地图号混合>.png，tools/produce_map.py fill_tiles）→ 填充高清版；否则 → 原版像素。上层地块盖住下层。
这里在 1 倍分辨率上算（整景图 4×4 块平均透明度 < 128 算透明、平均颜色最大 < 14 算纯黑），分类：
  HD / FILL  正常
  ORIG       显示原版像素、且原版这里明显有颜色（3×3 平滑亮度 > 40）——高清画面里混着像素画（坏）
  BLACKFILL  整景图纯黑、原版这里是明显有颜色的填充地块（大片水面、平地、雪原画成黑）（坏）
  DARK       上面两种、但原版本身暗（亮度 20–40，暗色虚空、深渊）：看不出，只报数（2026-12-14 起不算坏）
  BLACK      整景图纯黑、原版这里亮（> 40）但不是填充地块（墙外、坑边：多是 AI 的取舍，只报数，不算坏）
用法：map_tilecheck.py [地图号...]（默认全部）[--pack 目录] [--mask 输出目录]（每张图写蒙版 PNG：1 倍，1=BLACKFILL 2=ORIG 3=BLACK 4=DARK）
结果单位：原版像素。"""
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes, rle_decode  # noqa: E402
from palmap import placements  # noqa: E402

S, C = 4, 512
H, W = 128 * 16 + 8, 64 * 32 + 16
BAD = ("BLACKFILL", "ORIG")


def check(m, pack, maskdir=None):
    from produce_map import plan
    pal = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())[0]
    _, _, _, flat = plan(m)
    pl, frames = placements(m)
    mdir = os.path.join(pack, "map", f"{m:04d}")
    # 整景图缩到 1 倍：透明 / 纯黑
    alpha = np.zeros((H, W), np.float32)
    dark = np.zeros((H, W), bool)
    for f in os.listdir(mdir):
        if not (f.endswith(".png") and f.count(".") == 1 and "_" in f):
            continue
        cx, cy = map(int, f[:-4].split("_"))
        a = np.asarray(Image.open(os.path.join(mdir, f)).convert("RGBA")).astype(np.float32)
        a = a.reshape(C // S, S, C // S, S, 4).mean((1, 3))
        y0, x0 = cy * (C // S), cx * (C // S)
        h, w = min(C // S, H - y0), min(C // S, W - x0)
        if h <= 0 or w <= 0:
            continue
        alpha[y0:y0 + h, x0:x0 + w] = a[:h, :w, 3]
        dark[y0:y0 + h, x0:x0 + w] = a[:h, :w, :3].max(-1) < 14
    hdop = alpha >= 128
    fills = set()
    for key in flat:
        mixed = key ^ ((0x9E3779B97F4A7C15 * (m + 1)) & 0xFFFFFFFFFFFFFFFF)
        p = os.path.join(pack, f"{mixed:016x}.png")
        if os.path.exists(p):
            a = np.asarray(Image.open(p).convert("RGBA"))
            op = a[..., 3] > 128
            if op.any() and a[..., :3][op].max() >= 14:
                fills.add(key)
    # 逐地块按绘制顺序铺：每个像素记来源（0 无、1 整景、2 填充、3 原版）、原版亮度、是否填充地块
    src = np.zeros((H, W), np.uint8)
    lum = np.zeros((H, W), np.uint8)
    isfill = np.zeros((H, W), bool)
    dec = {}
    for layer, x, y, h, px, py, idx, key in pl:
        if idx not in dec:
            t = rle_decode(frames[idx])
            dec[idx] = (t, pal[np.maximum(t, 0)].max(-1).astype(np.uint8) if t is not None else None)
        t, tl = dec[idx]
        if t is None:
            continue
        th, tw = t.shape
        y0, x0 = max(py, 0), max(px, 0)
        y1, x1 = min(py + th, H), min(px + tw, W)
        if y1 <= y0 or x1 <= x0:
            continue
        vis = t[y0 - py:y1 - py, x0 - px:x1 - px] >= 0
        s_ = np.where(hdop[y0:y1, x0:x1], 1, 2 if key in fills else 3).astype(np.uint8)
        src[y0:y1, x0:x1][vis] = s_[vis]
        lum[y0:y1, x0:x1][vis] = tl[y0 - py:y1 - py, x0 - px:x1 - px][vis]
        isfill[y0:y1, x0:x1][vis] = key in flat
    import cv2
    vis = cv2.blur(lum.astype(np.float32), (3, 3)) > 40     # 原版这里明显有颜色（3×3 平滑，抹掉点阵）
    kind = np.zeros((H, W), np.uint8)
    blk = (src == 1) & dark
    kind[(src == 3) & (lum > 20) & ~vis] = 4                # 暗处露出原版（原版本身暗，看不出）
    kind[blk & isfill & (lum > 20) & ~vis] = 4              # 暗色虚空画成黑（原版本身暗，看不出）
    kind[(src == 3) & vis] = 2
    kind[blk & isfill & vis] = 1
    kind[blk & ~isfill & (lum > 40)] = 3
    cnt = Counter({"HD": int(((src == 1) & (kind == 0)).sum()), "FILL": int((src == 2).sum()),
                   "ORIG": int((kind == 2).sum()), "BLACKFILL": int((kind == 1).sum()), "BLACK": int((kind == 3).sum()),
                   "DARK": int((kind == 4).sum())})
    if maskdir:
        os.makedirs(maskdir, exist_ok=True)
        Image.fromarray(kind).save(os.path.join(maskdir, f"{m:04d}.png"))
    return m, cnt


def main():
    a = sys.argv[1:]
    pack = a[a.index("--pack") + 1] if "--pack" in a else os.path.join(ROOT, "pack", "hd2d")
    maskdir = a[a.index("--mask") + 1] if "--mask" in a else None
    maps = [int(v) for v in a if v.isdigit()] or sorted(int(v) for v in os.listdir(os.path.join(pack, "map")) if v.isdigit())
    tot = Counter()
    rows = []
    with ProcessPoolExecutor(8) as ex:
        for m, cnt in ex.map(check, maps, [pack] * len(maps), [maskdir] * len(maps)):
            tot += cnt
            nb = sum(cnt[k] for k in BAD)
            if nb:
                rows.append((nb, m, cnt))
    for nb, m, cnt in sorted(rows, reverse=True):
        print(f"地图 {m}: 坏像素 {nb}（原版 {cnt['ORIG']}、填充处纯黑 {cnt['BLACKFILL']}）；墙外等纯黑 {cnt['BLACK']}；暗处 {cnt['DARK']}；"
              f"整景 {cnt['HD']} 填充 {cnt['FILL']}")
    print(f"扫描 {len(maps)} 张；合计（原版像素）{dict(tot)}；有坏像素的图 {len(rows)} 张")


if __name__ == "__main__":
    main()
