#!/usr/bin/env python3
"""去掉高清精灵帧里「从相邻格漏进来的碎块」：和主体不连通、面积 < 主体 12%、整块贴着帧的上/左/右边的连通块。
用法：drop_strays.py mgo:<块号>#<帧> ...（原图备份为 <指纹>.stray.png）"""
import os, sys, shutil, numpy as np
from PIL import Image
from scipy import ndimage
sys.path.insert(0, os.path.dirname(__file__))
from palfmt import sprite_frames, rle_key
R = os.path.join(os.path.dirname(__file__), "..")
for spec in sys.argv[1:]:
    cat, rest = spec.split(":"); n, i = map(int, rest.split("#"))
    f = sprite_frames(open(os.path.join(R, f"dump/{cat}/{n:04d}.bin"), "rb").read())[i]
    p = os.path.join(R, "pack/hd2d", f"{rle_key(f):016x}.png")
    a = np.asarray(Image.open(p).convert("RGBA")).copy()
    lab, k = ndimage.label(a[..., 3] > 24)
    if k < 2:
        print(spec, "单块，不动"); continue
    sz = ndimage.sum(np.ones_like(lab), lab, range(1, k + 1)); main = sz.max()
    H, W = lab.shape; drop = 0
    for j in range(k):
        ys, xs = np.nonzero(lab == j + 1)
        edge = ys.min() == 0 or xs.min() == 0 or xs.max() == W - 1
        if sz[j] < main * 0.12 and edge:
            a[lab == j + 1, 3] = 0; drop += int(sz[j])
    if drop:
        shutil.copy2(p, p[:-4] + ".stray.png"); Image.fromarray(a).save(p)
    print(spec, "去掉像素", drop)
