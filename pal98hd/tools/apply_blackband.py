#!/usr/bin/env python3
"""单次重绘地图区域：把「对齐补边带里、原版是空」的像素填黑（2026-12-11，消悬空屋脊）。确定性做法，不靠多轮重跑：
work/maps/<区域>/ai_x4.png = 旧方法输出，ai_x4_v3.png = 新方法输出（= 旧输出 + 补边带空处填黑）。
填黑位置 = 新输出全黑且旧输出不黑；只改地图上仍等于旧输出的像素（相邻区域、手修不动）。之后 ai_x4.png 换成新输出。
核验：新旧输出除填黑处外逐像素相同，否则报错不改这一块。用法：apply_blackband.py"""
import glob, json, os, shutil, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CH = 512
tot = bad = regions = 0
for p in sorted(glob.glob(os.path.join(ROOT, "work/maps/[0-9]*.json"))):
    r = json.load(open(p))
    for j in r["jobs"]:
        if j["kind"] != "single":
            continue
        wd = os.path.join(ROOT, j["work"])
        a, b = os.path.join(wd, "ai_x4.png"), os.path.join(wd, "ai_x4_v3.png")
        if not (os.path.exists(a) and os.path.exists(b)):
            continue
        old = np.asarray(Image.open(a).convert("RGB")); new = np.asarray(Image.open(b).convert("RGB"))
        blk = (new == 0).all(-1) & (old != 0).any(-1)
        other = ((old != new).any(-1) & ~blk).sum()
        if other:
            print("核验失败，跳过", j["work"], "非填黑差异像素", int(other)); bad += 1; continue
        if blk.any():
            x0, y0 = j["region"][0] * 4, j["region"][1] * 4
            H, W = old.shape[:2]
            mdir = os.path.join(ROOT, "pack/hd2d/map", f"{r['map']:04d}")
            n = 0
            for cy in range(y0 // CH, (y0 + H - 1) // CH + 1):
                for cx in range(x0 // CH, (x0 + W - 1) // CH + 1):
                    cp = os.path.join(mdir, f"{cx}_{cy}.png")
                    if not os.path.exists(cp):
                        continue
                    c = np.asarray(Image.open(cp).convert("RGBA")).copy()
                    bx0, by0 = max(x0, cx * CH), max(y0, cy * CH); bx1, by1 = min(x0 + W, (cx + 1) * CH), min(y0 + H, (cy + 1) * CH)
                    dst = c[by0 - cy * CH:by1 - cy * CH, bx0 - cx * CH:bx1 - cx * CH]
                    o = old[by0 - y0:by1 - y0, bx0 - x0:bx1 - x0]; m = blk[by0 - y0:by1 - y0, bx0 - x0:bx1 - x0]
                    sel = m & (dst[..., :3] == o).all(-1)
                    if sel.any():
                        dst[sel, :3] = 0; n += int(sel.sum())
                        Image.fromarray(c).save(cp)
            tot += n; regions += 1 if n else 0
        shutil.copy2(b, a)
print("填黑区域", regions, "像素", tot, "核验失败", bad)
