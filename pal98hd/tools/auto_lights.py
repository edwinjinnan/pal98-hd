#!/usr/bin/env python3
"""按地图高清整景图自动布光，写 pack/hd2d/map/<NNNN>/lights.txt（2026-12-11 用户：其他场景的光影也补上）。
场景分三类：户外（绿/水多）——暖阳 + 斜向光束；室内——找窗：光柱 + 地上窗格光斑；洞窟/地牢——偏冷偏暗。
各类都找暖色小亮点（灯笼、蜡烛、火）当点光源，夜里更亮。坐标一律是原版地图像素。
手工调过的图（lights.txt 第一行含「手调」）不覆盖。用法：auto_lights.py <地图号...> [--dry]"""
import os
import sys

import numpy as np
from scipy import ndimage

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from map_preview import compose  # noqa: E402


def analyse(m):
    img = compose(m, 4)                       # 1 像素 = 原版地图 1 像素
    if img is None:
        return None
    a = np.asarray(img).astype(np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    lum = a.mean(-1)
    valid = lum > 12
    nv = max(valid.sum(), 1)
    green = ((g > r + 8) & (g > b) & valid).sum() / nv
    water = ((b > r + 15) & (b > g - 5) & valid).sum() / nv
    sat = (a.max(-1) - a.min(-1))
    wood = ((r > g + 20) & (g > b + 5) & (lum < 150) & valid).sum() / nv
    # 分类（样本图实测：户外 2/5/60 绿+水 0.61–0.83；室内 12/10/30 木 0.28–0.68；庭院 50 绿+水 0.12；迷宫 40 木 0.17）
    # 室内的特征是四周大片黑底（有内容的面积小，卧室 0.23、样本室内 0.08–0.25）；
    # 木色多但铺满整图的是户外街巷/墙院（67 0.39、72 0.71，子 Agent 核对时指出被误判成室内）
    content = valid.mean()
    kinds_path = os.path.join(ROOT, "work", "lights", "kinds.json")
    import json as _json
    manual = _json.load(open(kinds_path)).get(str(m)) if os.path.exists(kinds_path) else None
    if green + water > 0.25:
        kind = "outdoor"
    elif wood >= 0.25 and content < 0.30:
        kind = "interior"
    elif green + water > 0.08 or content >= 0.30:
        kind = "outdoor"
    else:
        kind = "cave"
    if manual:          # 人工看缩略图定的类别（work/lights/kinds.json），颜色统计分不清的以它为准
        kind = manual

    # 暖色小亮点：灯笼、蜡烛、火。地图是按「柔和均匀日光」画的，灯大多没点亮；户外的花、阳光点又会误报
    # （样本：户外 88–173 个、室内 0 个），所以先不自动布点光源，留空，夜景另做
    warm = np.zeros_like(valid)
    lab, n = ndimage.label(warm)
    lights = []
    if n:
        sizes = ndimage.sum(warm, lab, range(1, n + 1))
        cents = ndimage.center_of_mass(warm, lab, range(1, n + 1))
        for sz, (cy, cx) in sorted(zip(sizes, cents), reverse=True):
            if 2 <= sz <= 120 and all((cx - x) ** 2 + (cy - y) ** 2 > 40 ** 2 for x, y, _ in lights):
                lights.append((cx, cy, sz))
            if len(lights) >= 32:
                break

    # 窗：室内的窗是红褐窗框 + 细白窗棂纸，1 倍下细白线和框混成暗色检测不到；在 2 倍图上找
    #「浅色低饱和像素占一定比例、且夹着暖褐框」的块，相邻窗扇合并成一扇窗
    windows = []
    if kind == "interior":
        img2 = compose(m, 2)
        a2 = np.asarray(img2).astype(np.float32)
        l2 = a2.mean(-1)
        s2 = a2.max(-1) - a2.min(-1)
        paper = (l2 > 175) & (s2 < 75)
        frame = (a2[..., 0] > a2[..., 2] + 30) & (l2 > 50) & (l2 < 150)
        dens = ndimage.uniform_filter(paper.astype(np.float32), 9)
        dfr = ndimage.uniform_filter(frame.astype(np.float32), 9)
        cand = (dens > 0.18) & (dens < 0.75) & (dfr > 0.10)
        cand = ndimage.binary_closing(cand, iterations=4)
        lab, n = ndimage.label(cand)
        for i, sl in enumerate(ndimage.find_objects(lab), 1):
            ys, xs = sl
            h, w = (ys.stop - ys.start) / 2, (xs.stop - xs.start) / 2      # 换回 1 倍
            if not (16 <= h <= 90 and 10 <= w <= 110):
                continue
            yy, xx = np.nonzero(lab[sl] == i)
            cov = np.cov(xx, yy)[0, 1] if len(xx) > 3 else 0
            side = 1 if cov > 0 else -1
            windows.append(((xs.start + xs.stop) / 4, (ys.start + ys.stop) / 4, w, h, side))
            if len(windows) >= 16:
                break
    # 人工/视觉核对过的窗（work/lights/<NNNN>_win.json，window_sheet.py 出核对图）：只用核对过的，
    # 同一面墙上相邻的窗页合并成一扇
    vf = os.path.join(ROOT, "work", "lights", f"{m:04d}_win.json")
    cf = os.path.join(ROOT, "work", "lights", f"{m:04d}_cands.json")
    if kind == "interior" and os.path.exists(vf) and os.path.exists(cf):
        import json
        cands = {c["i"]: c for c in json.load(open(cf))}
        picked = [(cands[v["i"]], 1 if v["wall"] == "right" else -1) for v in json.load(open(vf)) if v["i"] in cands]
        groups = []
        for c, side in picked:
            box = [c["cx"] - c["w"] / 2, c["cy"] - c["h"] / 2, c["cx"] + c["w"] / 2, c["cy"] + c["h"] / 2]
            for g in groups:
                if g[4] == side and box[0] < g[2] + 12 and box[2] > g[0] - 12 and box[1] < g[3] + 12 and box[3] > g[1] - 12:
                    g[0], g[1], g[2], g[3] = min(g[0], box[0]), min(g[1], box[1]), max(g[2], box[2]), max(g[3], box[3])
                    break
            else:
                groups.append(box + [side])
        windows = [((g[0] + g[2]) / 2, (g[1] + g[3]) / 2, g[2] - g[0], g[3] - g[1], g[4]) for g in groups]
    elif kind == "interior":
        windows = []          # 没核对过的候选不用（屏风、格子门会误报）
    return kind, lights, windows, img.size


def write(m, res, dry=False):
    kind, lights, windows, size = res
    L = [f"# 自动布光（tools/auto_lights.py）：{kind}，窗 {len(windows)}（光源见 work/lights/<图号>_lamps.json）"]
    if kind == "outdoor":
        L += ["day.ambient 0.98 0.94 0.86", "day.key -0.55 0.7 0.45 0.22", "day.dof 16", "day.bloom 0.55",
              "day.rays 62 70 0.55 0.30 1.0 0.90 0.66",
              "night.ambient 0.34 0.38 0.58", "night.key -0.4 0.6 0.6 0.05", "night.dof 16", "night.bloom 0.9"]
    elif kind == "cave":
        L += ["day.ambient 0.80 0.82 0.90", "day.key -0.5 0.6 0.6 0.10", "day.dof 18", "day.bloom 0.6",
              "night.ambient 0.55 0.58 0.70", "night.dof 18", "night.bloom 0.9"]
    else:
        L += ["day.ambient 0.86 0.80 0.70", "day.key -0.5 0.6 0.6 0.12", "day.dof 22", "day.bloom 0.7",
              "night.ambient 0.30 0.34 0.52", "night.key -0.5 0.6 0.6 0.0", "night.dof 22", "night.bloom 1.0"]
    # 人工/视觉标注的光源（work/lights/<NNNN>_lamps.json，lamp_sheet.py 出标注图）：按种类给夜里的点光源。
    # 火类（火盆、篝火、灶、火把）白天也微微亮
    import json as _json
    lf = os.path.join(ROOT, "work", "lights", f"{m:04d}_lamps.json")
    # 地图是按白天画的，很多灯笼、蜡烛画成没点着（lit:false）；夜里一律当点着，白天只有点着的火类才微亮
    lamps = _json.load(open(lf)) if os.path.exists(lf) else []
    # 半径（原版像素）、颜色×强度、闪烁、白天是否微亮。2026-12-11 地图 15 夜景实拍后整体加强约 30%
    KIND = {"lantern": (125, 1.85, 0.95, 0.42, 0.06, False), "candle": (70, 1.70, 1.05, 0.58, 0.10, False),
            "oil_lamp": (85, 1.70, 1.05, 0.58, 0.08, False), "brazier": (155, 2.00, 0.90, 0.36, 0.15, True),
            "campfire": (170, 2.10, 0.88, 0.34, 0.18, True), "stove": (130, 1.95, 0.86, 0.34, 0.14, True),
            "torch": (130, 1.95, 0.94, 0.39, 0.16, True), "incense": (52, 1.30, 0.78, 0.39, 0.08, False),
            "magic": (125, 0.78, 1.04, 1.70, 0.05, True)}
    lamps = sorted(lamps, key=lambda l: -KIND.get(l.get("kind"), KIND["lantern"])[0])[:32]   # 引擎每图最多 32 盏
    for l in lamps:
        rad, cr, cg, cb, fl, day = KIND.get(l.get("kind"), KIND["lantern"])
        L.append(f"night.light {l['x']:.0f} {l['y']:.0f} 20 {rad} {cr:.2f} {cg:.2f} {cb:.2f} {fl:.2f}")
        if day and l.get("lit", True):
            L.append(f"day.light {l['x']:.0f} {l['y']:.0f} 20 {rad * 0.6:.0f} {cr * 0.22:.2f} {cg * 0.22:.2f} {cb * 0.22:.2f} {fl:.2f}")
    for cx, cy, w, h, side in windows:
        dx, dy = (-2.0, 1.0) if side > 0 else (2.0, 1.0)
        nrm = (dx * dx + dy * dy) ** 0.5
        dx, dy = dx / nrm, dy / nrm
        # 系数按卧室手调值标定（候选框比真窗矮，窗高 ≈ 1.7 倍框高）：窗下墙脚、光落地离墙的距离
        base_y = cy + h * 1.1
        reach = h * 1.5
        pcx, pcy = cx + dx * reach, base_y + dy * reach
        ux, uy = (w * 0.95, w * 0.47 * side)                              # 沿墙方向
        vx, vy = dx * h * 1.3, dy * h * 1.3                               # 沿光线方向
        ox, oy = pcx - ux / 2 - vx / 2, pcy - uy / 2 - vy / 2
        L.append(f"day.shaft {cx:.0f} {cy:.0f} {pcx:.0f} {pcy:.0f} {w * 1.0:.0f} {w * 2.4:.0f} 0.74 0.58 0.36")
        L.append(f"day.patch {ox:.0f} {oy:.0f} {ux:.0f} {uy:.0f} {vx:.0f} {vy:.0f} 2 3 1.00 0.74 0.40")
        L.append(f"night.shaft {cx:.0f} {cy:.0f} {pcx:.0f} {pcy:.0f} {w * 1.0:.0f} {w * 2.4:.0f} 0.18 0.24 0.42")
    path = os.path.join(ROOT, "pack", "hd2d", "map", f"{m:04d}", "lights.txt")
    if os.path.exists(path) and "手调" in open(path, encoding="utf-8").readline():
        return f"地图 {m}: 手调过，跳过"
    if not dry:
        open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")
    return f"地图 {m}: {kind}，灯 {len(lights)}，窗 {len(windows)}" + ("（试算，未写）" if dry else "")


if __name__ == "__main__":
    dry = "--dry" in sys.argv
    for a in sys.argv[1:]:
        if a.startswith("--"):
            continue
        m = int(a)
        res = analyse(m)
        print(write(m, res, dry) if res else f"地图 {m}: 没有高清分块")
        if dry and res:
            print("  窗：", [(round(x), round(y), w, h, s) for x, y, w, h, s in res[2]])
            print("  灯：", [(round(x), round(y), int(z)) for x, y, z in res[1]][:8])
