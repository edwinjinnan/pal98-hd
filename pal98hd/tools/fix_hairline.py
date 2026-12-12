#!/usr/bin/env python3
"""抹掉整幅图上下沿的细横线（2026-12-11）：送 AI 的画布有黑边（16:10 放进 3:2），AI 会把黑边边界画成一道 1–3 像素的
细线，对齐后落进画面上下沿。只在上下各 EDGE 行里找：某一行比上下各 3 行的插值暗或亮 > 15（亮度）、且上下两侧本身相近
（差 < 8，排除两块区域的分界、树枝石沿这类真边缘），连续（容 6 像素断点）≥ 150 像素的水平段；这些像素用上下邻行线性插值替换。其余像素不动。
用法：fix_hairline.py <FBP 号>...（题诗插画改 <指纹>.ai.png 后需再跑 fix_art_text.py；原图备份到 work/mapfix/hairline_backup/）"""
import os, shutil, sys
import numpy as np
from PIL import Image
from scipy import ndimage
sys.path.insert(0, os.path.dirname(__file__))
from palfmt import fnv_key  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EDGE, D, TH, RUN, GAP, SIDE = 70, 3, 15.0, 150, 6, 8.0


def fix(path):
    a = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    H = a.shape[0]
    lum = a.mean(-1)
    out = a.copy(); n = 0
    for r in list(range(D, EDGE)) + list(range(H - EDGE, H - D)):
        interp = (lum[r - D] + lum[r + D]) / 2
        m = (np.abs(lum[r] - interp) > TH) & (np.abs(lum[r - D] - lum[r + D]) < SIDE)
        m = ndimage.binary_closing(m, np.ones(GAP))
        lab, k = ndimage.label(m)
        if not k:
            continue
        sz = ndimage.sum(m, lab, range(1, k + 1))
        keep = np.isin(lab, np.nonzero(sz >= RUN)[0] + 1)
        if keep.any():
            for dr in (-1, 0, 1):        # 线有 1–3 像素粗：本行及上下一行在这些列上一起插值
                rr = r + dr
                t = (rr - (r - D)) / (2 * D)
                out[rr, keep] = a[r - D, keep] * (1 - t) + a[r + D, keep] * t
            n += int(keep.sum())
    return out, n


if __name__ == "__main__":
    for n in map(int, sys.argv[1:]):
        k = fnv_key(open(os.path.join(ROOT, "dump", "fbp", f"{n:04d}.bin"), "rb").read())
        p = os.path.join(ROOT, "pack", "hd2d", f"{k:016x}.png")
        if os.path.exists(p[:-4] + ".ai.png"):
            p = p[:-4] + ".ai.png"
        out, cnt = fix(p)
        if cnt:
            b = os.path.join(ROOT, "work", "mapfix", "hairline_backup"); os.makedirs(b, exist_ok=True)
            shutil.copy2(p, os.path.join(b, os.path.basename(p)))
            Image.fromarray(out.clip(0, 255).astype(np.uint8)).save(p)
        print(f"FBP {n}: 抹掉细线像素 {cnt}" + ("（改的是 .ai.png）" if p.endswith(".ai.png") else ""))
