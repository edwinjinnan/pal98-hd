#!/usr/bin/env python3
"""扫全部高清地图里「孤立碎块」：AI 在房间/场景外多画出来、和主体不相连的东西（客栈大堂墙角上方飘着的半截墙）。
在原版分辨率（高清缩 1/4）上，按高清亮度 > 12 求连通块（暗色地面纹理在这个阈值下和地面连成一片，不会单独成块），满足：
  - 面积 100–2500 原版像素（续画出来的大片地形、水面和主体相连，不算）；
  - 外面一圈（8 像素宽）≥60% 是纯黑（亮度 ≤4，AI 画的空背景）：悬在黑里，只有一边挨着墙（暗色草地、石缝、水面里的纹理被纹理包着，不算）；
  - 落在原版有内容处的部分 ≤ 20%（原版是空的地方多出来的东西）。
  - 不挨地图边（8 像素内）：边上被截断的树叶、台阶是正常内容。
用法：scan_strays.py 报告.json [地图号...]           只扫描、写报告
      scan_strays.py --fix 报告.json [--skip 地图#序号,...]  按报告把碎块涂黑（人工核对后用；原块备份到 work/mapfix/stray_backup/）"""
import glob, json, os, shutil, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from PIL import Image
from scipy import ndimage
sys.path.insert(0, os.path.dirname(__file__))
import palmap  # noqa: E402
from palfmt import read_palettes  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
S, CH, LUM, MAXA, MINA, FRAC, RING, RINGBLACK = 4, 512, 12, 2500, 100, 0.2, 8, 0.6
C1 = CH // S


def scan(args):
    m, fix = args[:2]
    allow = args[2] if len(args) > 2 else None   # --fix 时：只涂报告里人工核对过、没被 --skip 的块（按左上角 x,y 认）
    PAL, _ = read_palettes(open(os.path.join(ROOT, "dump/pat/0000.bin"), "rb").read())
    img = palmap.render(m, PAL)
    H, W = img.shape[:2]
    content = (img[..., 3] > 0) & (img[..., :3].max(-1) >= 8)
    empty = ~content
    mdir = os.path.join(ROOT, "pack/hd2d/map", f"{m:04d}")
    lum = np.zeros((H, W), np.uint8)
    paths = {}
    for p in glob.glob(mdir + "/*_*.png"):
        cx, cy = map(int, os.path.basename(p)[:-4].split("_"))
        if cy * C1 >= H or cx * C1 >= W:
            continue
        a = np.asarray(Image.open(p).convert("RGB").resize((C1, C1), Image.BOX)).max(-1)
        h, w = min(C1, H - cy * C1), min(C1, W - cx * C1)
        lum[cy * C1:cy * C1 + h, cx * C1:cx * C1 + w] = a[:h, :w]
        paths[(cx, cy)] = p
    bright = lum > LUM
    lab, k = ndimage.label(bright, structure=np.ones((3, 3)))
    if not k:
        return m, []
    idx = np.arange(1, k + 1)
    area = ndimage.sum(bright, lab, idx)
    oncontent = ndimage.sum(bright & content, lab, idx)
    sel = []
    for j in idx[(area <= MAXA) & (area >= MINA) & (oncontent <= FRAC * area)]:
        ys, xs = np.nonzero(lab == j)
        if xs.min() < 8 or ys.min() < 8 or xs.max() >= W - 8 or ys.max() >= H - 8 or xs.max() >= 2040 or ys.max() >= 2040:
            continue
        y0, x0 = max(0, ys.min() - RING), max(0, xs.min() - RING)
        c = lab[y0:ys.max() + RING + 1, x0:xs.max() + RING + 1] == j
        ring = ndimage.binary_dilation(c, iterations=RING) & ~c
        if (lum[y0:y0 + c.shape[0], x0:x0 + c.shape[1]][ring] <= 4).mean() >= RINGBLACK:
            sel.append(j)
    sel = np.array(sel, int)
    found = []
    for j in sel:
        ys, xs = np.nonzero(lab == j)
        found.append({"x": int(xs.min()), "y": int(ys.min()), "w": int(np.ptp(xs) + 1), "h": int(np.ptp(ys) + 1), "area": int(area[j - 1])})
    if fix and allow is not None:
        sel = np.array([j for j, f in zip(sel, found) if (f["x"], f["y"]) in allow], int)
        found = [f for f in found if (f["x"], f["y"]) in allow]
    if fix and len(sel):
        kill1 = ndimage.binary_dilation(np.isin(lab, sel), iterations=2) & empty
        for (cx, cy), p in paths.items():
            kk = kill1[cy * C1:(cy + 1) * C1, cx * C1:(cx + 1) * C1]
            if not kk.any():
                continue
            full = np.zeros((C1, C1), bool); full[:kk.shape[0], :kk.shape[1]] = kk
            k4 = np.repeat(np.repeat(full, S, 0), S, 1)
            b = os.path.join(ROOT, "work/mapfix/stray_backup", f"{m:04d}")
            os.makedirs(b, exist_ok=True)
            if not os.path.exists(os.path.join(b, os.path.basename(p))):
                shutil.copy2(p, b)
            blk = np.asarray(Image.open(p).convert("RGBA")).copy()
            blk[k4, :3] = 0
            Image.fromarray(blk).save(p)
    return m, found


if __name__ == "__main__":
    if sys.argv[1] == "--fix":
        rep = json.load(open(sys.argv[2]))
        skip = set(sys.argv[sys.argv.index("--skip") + 1].split(",")) if "--skip" in sys.argv else set()
        jobs = []
        for m, v in rep.items():
            allow = {(f["x"], f["y"]) for i, f in enumerate(v) if f"{int(m)}#{i}" not in skip}
            if allow:
                jobs.append((int(m), True, allow))
        with ProcessPoolExecutor(8) as ex:
            done = list(ex.map(scan, jobs))
        print("涂黑", sum(len(f) for _, f in done), "块，", len(done), "张地图")
        sys.exit(0)
    only = [int(x) for x in sys.argv[2:] if x.isdigit()]
    maps = only or sorted(int(os.path.basename(d)) for d in glob.glob(os.path.join(ROOT, "pack/hd2d/map/[0-9]*")))
    with ProcessPoolExecutor(8) as ex:
        res = {m: f for m, f in ex.map(scan, [(m, False) for m in maps]) if f}
    json.dump(res, open(sys.argv[1], "w"), indent=1)
    print("地图", len(maps), "有孤立碎块的地图", len(res), "块", sum(len(v) for v in res.values()))
