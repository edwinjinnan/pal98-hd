#!/usr/bin/env python3
"""一张地图的全流程（八方旅人味儿）：规划区域 → 重绘（小区域一次画，大区域两级画）→ 默认灯光配置。
深度/法线另由 tools/gbuffer.py 在 .venv-ml 里算（见 batch_maps.sh）。

规划：
- 拼出整张地图，去掉「大片填充」地块：同一地块占底层 40% 以上、且自身颜色离散度小（天空、黑色空地、沙地、
  林冠）。这些地块是设计成无缝平铺的，另行按内容画一张可平铺的高清地块替换（引擎按位置找不到时退回按内容找）。
  其余（包括占比不大的草地等）全部整景画。
- 剩下的有内容像素按连通区域分块（客栈里每个房间单独一块），每块取外接矩形外扩 8 像素。
- 外接矩形不超过约 1.5 屏（700x440）就一次画（repaint_map.py），否则两级画（repaint_bigmap.py --overview）。
- 静态道具：所有用到这张地图的场景里的单帧可见物件，一起画进去。

用法: produce_map.py <地图号> <包目录> [--dry] [--reuse]
"""
import argparse
import json
import os
import struct
import subprocess
import sys

import numpy as np
from scipy import ndimage

sys.path.insert(0, os.path.dirname(__file__))
from collections import Counter  # noqa: E402

from palfmt import read_palettes, rle_decode  # noqa: E402
from palmap import placements, render  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = os.path.join(ROOT, ".venv", "bin", "python")

STYLE = (
    "Redraw it in the HD-2D style of Octopath Traveler and Triangle Strategy: it looks like a richly detailed 3D "
    "miniature diorama with realistic materials (aged wood with fine grain, stone, roof tiles, plaster, cloth, "
    "plants, earth, water), crisp clean edges and fine detail. Use SOFT, EVEN natural lighting with gentle ambient "
    "occlusion only: no strong directional sunbeams, no light shafts and no bright cast light patches (lighting is "
    "added later by the game engine). Keep EXACTLY the same layout: every wall, floor edge, path, doorway, building, "
    "tree, rock and piece of furniture at the same position, size, shape and isometric angle, with the same colour "
    "scheme. Do not add, remove or move anything. No characters, no text. Anything pure black stays pure flat black.")
ROOM = "This is a crop of a map from a 1990s 2D isometric Chinese fantasy RPG, seen from the fixed isometric camera. "


def scenes_of(m):
    sc = open(os.path.join(ROOT, "dump", "sss_scenes.bin"), "rb").read()
    return [i + 1 for i in range(len(sc) // 8 - 1) if struct.unpack_from("<H", sc, i * 8)[0] == m]


def plan(m):
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
    img = render(m, pal)
    pl, frames = placements(m)
    base = [p for p in pl if p[0] == 0]
    cnt = Counter(p[7] for p in base)
    flat = set()
    for key, v in cnt.items():
        if v > 0.40 * len(base):
            idx = next(p[6] for p in base if p[7] == key)
            t = rle_decode(frames[idx])
            if t is not None and t[t >= 0].size and pal[t[t >= 0]].std(0).max() < 18:
                flat.add(key)
    H, W = img.shape[:2]
    mask = np.zeros((H, W), bool)
    for layer, x, y, h, px, py, idx, key in pl:
        if key in flat and layer == 0:
            continue
        t = rle_decode(frames[idx])
        if t is None:
            continue
        th, tw = t.shape
        x0, y0 = max(0, px), max(0, py)
        x1, y1 = min(W, px + tw), min(H, py + th)
        if x1 <= x0 or y1 <= y0:
            continue
        sub = t[y0 - py:y1 - py, x0 - px:x1 - px] >= 0
        mask[y0:y1, x0:x1] |= sub
    lum = img[..., :3].max(-1)
    mask &= lum > 6                                   # 纯黑的不算内容
    mask = ndimage.binary_closing(mask, iterations=6)
    lab, n = ndimage.label(ndimage.binary_dilation(mask, iterations=10))
    regions = []
    for sl in ndimage.find_objects(lab):
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        if (y1 - y0) * (x1 - x0) < 64 * 40:
            continue
        x0, y0 = max(0, x0 - 8), max(0, y0 - 8)
        x1, y1 = min(W, x1 + 8), min(H, y1 + 8)
        regions.append((x0, y0, x1, y1))
    return regions, len(flat), mask, flat


def fill_mask(m, crop=None):
    """原版里「是填充地块、上层没盖东西」的像素（1 倍布尔；crop=(x0,y0,x1,y1) 地图像素）。tools/align.py black_holes 用。"""
    _, _, _, flat = plan(m)
    pl, frames = placements(m)
    H, W = 128 * 16 + 8, 64 * 32 + 16
    fill = np.zeros((H, W), bool)
    cover = np.zeros((H, W), bool)
    for layer, x, y, h, px, py, idx, key in pl:
        t = rle_decode(frames[idx])
        if t is None:
            continue
        th, tw = t.shape
        y0, x0 = max(py, 0), max(px, 0)
        y1, x1 = min(py + th, H), min(px + tw, W)
        if y1 <= y0 or x1 <= x0:
            continue
        vis = t[y0 - py:y1 - py, x0 - px:x1 - px] >= 0
        if layer == 0:
            fill[y0:y1, x0:x1][vis] = key in flat
        else:
            cover[y0:y1, x0:x1] |= vis
    fill &= ~cover
    if crop is not None:
        x0, y0, x1, y1 = crop
        fill = fill[y0:y1, x0:x1]
    return fill


def fill_tiles(m, pack, flat, S=4, CH=512):
    from PIL import Image
    if not flat:
        return 0
    pl, frames = placements(m)
    mdir = os.path.join(pack, "map", f"{m:04d}")
    cache = {}

    def chunk(cx, cy):
        if (cx, cy) not in cache:
            p = os.path.join(mdir, f"{cx}_{cy}.png")
            cache[(cx, cy)] = np.asarray(Image.open(p).convert("RGBA")) if os.path.exists(p) else None
        return cache[(cx, cy)]

    done = 0
    for key in flat:
        inst = [p for p in pl if p[7] == key and p[0] == 0]
        t = rle_decode(frames[inst[0][6]])
        th, tw = t.shape
        best = None
        for layer, x, y, h, px, py, idx, k in inst:
            X0, Y0 = px * S, py * S
            if X0 < 0 or Y0 < 0:
                continue
            X1, Y1 = X0 + tw * S, Y0 + th * S
            ok = True
            tile = np.zeros((th * S, tw * S, 4), np.uint8)
            for cy in range(Y0 // CH, (Y1 - 1) // CH + 1):
                for cx in range(X0 // CH, (X1 - 1) // CH + 1):
                    c = chunk(cx, cy)
                    if c is None:
                        ok = False
                        break
                    bx0, by0 = max(X0, cx * CH), max(Y0, cy * CH)
                    bx1, by1 = min(X1, (cx + 1) * CH), min(Y1, (cy + 1) * CH)
                    tile[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0] = c[by0 - cy * CH:by1 - cy * CH, bx0 - cx * CH:bx1 - cx * CH]
                if not ok:
                    break
            if ok and tile[..., 3].min() == 255:
                best = tile
                break
        if best is not None:
            # 指纹混入地图号存（引擎 VIDEO_GPU_HDPrepare 同样混法），免得不同地图的同一块填充地块互相串
            mixed = key ^ ((0x9E3779B97F4A7C15 * (m + 1)) & 0xFFFFFFFFFFFFFFFF)
            Image.fromarray(best, "RGBA").save(os.path.join(pack, f"{mixed:016x}.png"))
            done += 1
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("map", type=int)
    ap.add_argument("pack")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--reuse", action="store_true")
    a = ap.parse_args()
    regions, nflat, mask, flat = plan(a.map)
    scenes = scenes_of(a.map)
    jobs = []
    for (x0, y0, x1, y1) in regions:
        w, h = x1 - x0, y1 - y0
        work = f"work/maps/{a.map:04d}_{x0}_{y0}"
        if w <= 700 and h <= 440:
            cmd = [PY, "tools/repaint_map.py", str(a.map), f"{x0},{y0},{x1},{y1}", a.pack, work, "--prompt", ROOM + STYLE]
            for sc in scenes[:1]:
                cmd += ["--scene", str(sc)]
            kind = "single"
            calls = 1
        else:
            cmd = [PY, "tools/repaint_bigmap.py", str(a.map), f"{x0},{y0},{x1},{y1}", a.pack, work, "--overview",
                   "--desc", "Redraw in the HD-2D miniature-diorama style of Octopath Traveler, with soft even natural "
                             "lighting, no sunbeams or cast light patches (lighting is added later)."]
            os.makedirs(os.path.join(ROOT, work), exist_ok=True)
            mp = os.path.join(ROOT, work, "mask.png")
            from PIL import Image
            Image.fromarray((mask[y0:y1, x0:x1] * 255).astype(np.uint8)).save(mp)
            cmd += ["--mask", mp]
            kind = "two-level"
            nx = max(1, int(np.ceil((w - 120) / 420)))
            ny = max(1, int(np.ceil((h - 80) / 260)))
            calls = 1 + nx * ny
        # 总是复用已画好的块：工作目录按区域命名，中断后重跑不会重复调用 AI
        cmd.append("--reuse")
        jobs.append({"region": [x0, y0, x1, y1], "kind": kind, "calls": calls, "cmd": cmd, "work": work})
    total = sum(j["calls"] for j in jobs)
    print(f"地图 {a.map}: 纯色填充地块 {nflat} 种，区域 {len(jobs)} 个，估计 AI 调用 {total} 次，场景 {scenes[:6]}")
    if a.dry:
        for j in jobs:
            print("  ", j["kind"], j["region"], j["calls"])
        return
    os.makedirs(os.path.join(ROOT, "work", "maps"), exist_ok=True)
    results = []
    for j in jobs:
        r = subprocess.run(j["cmd"], cwd=ROOT, capture_output=True, text=True)
        tail = (r.stdout.strip().splitlines() or ["(无输出)"])[-1]
        results.append({"region": j["region"], "ok": r.returncode == 0, "out": tail,
                        "err": r.stderr.strip().splitlines()[-1] if r.returncode and r.stderr.strip() else ""})
        print(("OK " if r.returncode == 0 else "ERR"), j["region"], tail, flush=True)
    # 大片填充地块（沙地、天空、林冠……）：从已画好的区域里挑一处完整落在画里的实例，按内容存成高清地块；
    # 引擎按位置找不到（这块没画）时退回按内容找，整片填充就用它平铺，和画好的区域无缝衔接
    nfill = fill_tiles(a.map, a.pack, flat)
    print(f"填充地块高清版 {nfill}/{len(flat)}", flush=True)

    # 默认灯光：白天景深 + 辉光；夜里整体压暗偏蓝（点光源以后按画里亮处自动加）
    lp = os.path.join(a.pack, "map", f"{a.map:04d}", "lights.txt")
    if not os.path.exists(lp):
        os.makedirs(os.path.dirname(lp), exist_ok=True)
        open(lp, "w").write("day.ambient 1.0 1.0 1.0\nday.key -0.5 0.6 0.6 0.10\nday.dof 22\nday.bloom 0.6\n"
                            "night.ambient 0.42 0.46 0.66\nnight.dof 22\nnight.bloom 0.9\n")
    json.dump({"map": a.map, "jobs": [{k: v for k, v in j.items() if k != "cmd"} for j in jobs], "results": results},
              open(os.path.join(ROOT, "work", "maps", f"{a.map:04d}.json"), "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
