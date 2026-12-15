#!/usr/bin/env python3
"""地图整景重绘：把一块地图区域按游戏排布拼成整图 → AI 整张重绘 → 对齐、放大到 S 倍 →
写进这张地图的高清整景图（<包>/map/<地图号4位>/<列>_<行>.png，512 像素见方，高清像素坐标）。

引擎画地块时按「地图号 + 地图像素位置」从整景图里裁，轮廓用原版地块的，所以这里只管把画对准原位。
为什么不逐块画、也不按地块内容存：仙剑的墙和地板是同一小块地块到处重复，整景画出来每处都不一样，
按内容存只能挑一处去替所有地方，会出现重复的墙板和错位（第一轮实拍 out/t3/cmp_a.png）。

静态道具（--scene）：场景里单帧、可见的物件精灵（如盖住密道口的地板）一起画进整景图、一起重绘，
再按原版轮廓从重绘图里切出来，按内容指纹写成高清精灵——这样它和周围地板出自同一张画，颜色严丝合缝。
物件精灵左上角的地图像素坐标 = (物件 x − 宽/2, 物件 y + 7 − 高)（scene.c PAL_SceneDrawSprites）。

用法: repaint_map.py <地图号> <x0,y0,x1,y1> <包目录> <工作目录> [--scene 场景号] [--scale 4] [--reuse] [--prompt 文本]
"""
import argparse
import io
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from align import align, black_holes  # noqa: E402
from produce_map import fill_mask  # noqa: E402
from imgapi import DEFAULT_MODEL, edit  # noqa: E402
from palfmt import read_palettes, rle_decode, rle_key, sprite_frames  # noqa: E402
import struct
from palmap import render  # noqa: E402

CHUNK = 512

PROMPT = (
    "This is a crop of an interior map from a 1990s 2D isometric Chinese fantasy RPG: a small wooden bedroom "
    "in an old Chinese country inn (wooden plank floor, dark wood-panelled walls, red lattice windows and doors, "
    "a bed, bookshelves, a chest of drawers, a potted plant, hanging scroll paintings, a low go-board table, "
    "chairs and a writing desk), seen from the fixed isometric camera. "
    "Redraw it as a high-resolution, modern, richly detailed hand-painted 2D game background, like a premium "
    "remastered edition: fine wood grain, lacquered wood, woven bamboo and paper textures, soft warm indoor "
    "lighting with gentle ambient occlusion, crisp clean edges. "
    "Keep EXACTLY the same layout: every wall, floor edge, doorway and piece of furniture at the same position, "
    "size, shape and isometric angle, with the same colour scheme. Do not add, remove or move anything. "
    "No characters, no text. Everything outside the room stays pure flat black #000000."
)


def scene_props(scene, root):
    """场景里单帧、可见的物件精灵 → [(指纹, 地图X, 地图Y, 索引图)]。"""
    dump = os.path.join(root, "dump")
    sc = open(os.path.join(dump, "sss_scenes.bin"), "rb").read()
    ev = open(os.path.join(dump, "sss_events.bin"), "rb").read()
    first = struct.unpack_from("<4H", sc, (scene - 1) * 8)[3]
    last = struct.unpack_from("<4H", sc, scene * 8)[3]
    out = []
    for i in range(first, last):
        f = struct.unpack_from("<hHHhHHhHHHHH", ev, i * 32)
        x, y, state, spr, nfr = f[1], f[2], f[6], f[8], f[9]
        if spr == 0 or state <= 0:
            continue
        frames = sprite_frames(open(os.path.join(dump, "mgo", f"{spr:04d}.bin"), "rb").read()) or []
        if len(frames) != 1:
            continue
        img = rle_decode(frames[0])
        h, w = img.shape
        out.append((rle_key(frames[0]), x - w // 2, y + 7 - h, img))
    return out


def pick_size(w, h):
    r = w / h
    return "1024x1024" if 0.8 < r < 1.25 else ("1536x1024" if r >= 1.25 else "1024x1536")


def edges(gray):
    gx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    gy = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    return gx + gy


def best_shift(ref, img, r):
    """整数平移 (dx, dy)：让 img 平移后与 ref 的边缘最重合。"""
    best, arg = -1e18, (0, 0)
    h, w = ref.shape
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            a = ref[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)]
            b = img[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
            s = float((a * b).sum()) / a.size
            if s > best:
                best, arg = s, (dx, dy)
    return arg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("map", type=int)
    ap.add_argument("crop")
    ap.add_argument("pack")
    ap.add_argument("work")
    ap.add_argument("--scene", type=int, default=0, help="把这个场景的静态道具一起画")
    ap.add_argument("--scale", type=int, default=4)
    ap.add_argument("--palette", type=int, default=0)
    ap.add_argument("--reuse", action="store_true", help="工作目录里已有 AI 原图就不再调用")
    ap.add_argument("--prompt", default=PROMPT)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    a = ap.parse_args()
    S = a.scale
    x0, y0, x1, y1 = map(int, a.crop.split(","))
    W, H = x1 - x0, y1 - y0
    os.makedirs(a.work, exist_ok=True)
    root = os.path.join(os.path.dirname(__file__), "..")
    pal, _ = read_palettes(open(os.path.join(root, "dump", "pat", f"{a.palette:04d}.bin"), "rb").read())

    # 1. 原图（1 倍）
    room = render(a.map, pal, crop=(x0, y0, x1, y1))
    props = scene_props(a.scene, root) if a.scene else []
    for key, mx, my, img in props:
        ax, ay = mx - x0, my - y0
        h, w = img.shape
        if ax < 0 or ay < 0 or ax + w > W or ay + h > H:
            continue
        m = img >= 0
        blk = room[ay:ay + h, ax:ax + w]
        blk[m, :3] = pal[img[m]]
        blk[m, 3] = 255
    rgb1 = room[..., :3].copy()
    rgb1[room[..., 3] == 0] = 0
    Image.fromarray(rgb1).save(os.path.join(a.work, "orig_x1.png"))

    # 2. 送 AI 的画布：最近邻放大后居中
    size = pick_size(W, H)
    cw, ch = map(int, size.split("x"))
    k = min(cw / W, ch / H)
    bw, bh = int(W * k), int(H * k)
    ox, oy = (cw - bw) // 2, (ch - bh) // 2
    canvas = Image.new("RGB", (cw, ch), (0, 0, 0))
    canvas.paste(Image.fromarray(rgb1).resize((bw, bh), Image.NEAREST), (ox, oy))
    ai_path = os.path.join(a.work, "ai.png")
    if not (a.reuse and os.path.exists(ai_path)):
        buf = io.BytesIO()
        canvas.save(buf, "PNG")
        canvas.save(os.path.join(a.work, "to_ai.png"))
        open(ai_path, "wb").write(edit(buf.getvalue(), a.prompt, size, a.model))

    # 3. 对齐：AI 会把整张图放缩、挪位（卧室实测竖直偏了 35 个高清像素，李大娘因此「站上书架」）。
    #    先按画布位置裁回、放大到 S 倍，再整体仿射对齐到原版几何（tools/align.py）。
    #    不做局部光流（2026-12-11）：光流场平滑不够，相邻点各推各的（最多 24 高清像素），墙、地板纹被拧成波浪
    #    （厨房「融化」），换来的轮廓误差只小 0.2–1 个像素；大地图分块画本来就不用光流。
    full = Image.open(ai_path).convert("RGB").resize((cw, ch), Image.LANCZOS)
    ai = full.crop((ox, oy, ox + bw, oy + bh)).resize((W * S, H * S), Image.LANCZOS)
    ref4 = np.repeat(np.repeat(rgb1, S, 0), S, 1)
    # 在 AI 整张画布上位移：挪空的边取画布上真画的内容，不再用没挪的原像素补（那一条错位，就是「墙角上方悬空的屋脊」）
    fx, fy = W * S / bw, H * S / bh
    canvas = np.asarray(full.resize((round(cw * fx), round(ch * fy)), Image.LANCZOS))
    legacy = os.environ.get("REALIGN_LEGACY") == "1"   # 只复算旧方法（不传整张画布）的输出存进工作目录，不写地图——给重跑当「上次输出」比对基准
    hd, arep = align(ref4, np.asarray(ai), flow=False, full=None, empty_black=not legacy)
    if legacy:
        Image.fromarray(hd).save(os.path.join(a.work, f"ai_x{S}.png"))
        print(f"地图 {a.map} 区域 {a.crop}: 旧方法输出已复算")
        return
    # 重跑时只替换「仍归本区域」的像素：整景图块里和上次本区域输出逐像素相同的地方。矩形和别的区域重叠的部分
    # （大区域里的小岛等）、写入后又手修过的地方（暗道洞口等）都不动。
    old_path = os.path.join(a.work, f"ai_x{S}.png")
    old = np.asarray(Image.open(old_path).convert("RGB")) if os.path.exists(old_path) else None
    if old is not None and old.shape != hd.shape:
        old = None
    Image.fromarray(hd).save(old_path)
    dx, dy = arep["affine"][0][2], arep["affine"][1][2]

    # 4. 写进整景图块（已有的块合并：本区域覆盖，区域外保留）
    mdir = os.path.join(a.pack, "map", f"{a.map:04d}")
    os.makedirs(mdir, exist_ok=True)
    X0, Y0 = x0 * S, y0 * S
    X1, Y1 = X0 + W * S, Y0 + H * S
    holes = black_holes(hd, rgb1, S, fill_mask(a.map, (x0, y0, x1, y1)))
    n = 0
    for cy in range(Y0 // CHUNK, (Y1 - 1) // CHUNK + 1):
        for cx in range(X0 // CHUNK, (X1 - 1) // CHUNK + 1):
            path = os.path.join(mdir, f"{cx}_{cy}.png")
            blk = np.asarray(Image.open(path).convert("RGBA")).copy() if os.path.exists(path) \
                else np.zeros((CHUNK, CHUNK, 4), np.uint8)
            bx0, by0 = max(X0, cx * CHUNK), max(Y0, cy * CHUNK)
            bx1, by1 = min(X1, (cx + 1) * CHUNK), min(Y1, (cy + 1) * CHUNK)
            dst = blk[by0 - cy * CHUNK:by1 - cy * CHUNK, bx0 - cx * CHUNK:bx1 - cx * CHUNK]
            new = hd[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]
            if old is None:
                own = np.ones(new.shape[:2], bool)
            else:
                own = (dst[..., :3] == old[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]).all(-1) & (dst[..., 3] == 255)
            hole = holes[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]   # 纯黑但原版看得见：留透明（tools/align.py black_holes）
            dst[own & ~hole, :3] = new[own & ~hole]
            dst[own & ~hole, 3] = 255
            dst[own & hole, 3] = 0
            Image.fromarray(blk, "RGBA").save(path)
            n += 1
    # 5. 静态道具：按原版轮廓从重绘图里切出来
    os.makedirs(a.pack, exist_ok=True)
    nprops = 0
    for key, mx, my, img in props:
        ax, ay = mx - x0, my - y0
        h, w = img.shape
        if ax < 0 or ay < 0 or ax + w > W or ay + h > H:
            continue
        rgba = np.zeros((h * S, w * S, 4), np.uint8)
        rgba[..., :3] = hd[ay * S:(ay + h) * S, ax * S:(ax + w) * S]
        rgba[..., 3] = np.repeat(np.repeat(img >= 0, S, 0), S, 1) * 255
        Image.fromarray(rgba, "RGBA").save(os.path.join(a.pack, f"{key:016x}.png"))
        nprops += 1
    rep = {"map": a.map, "align": arep, "props": nprops, "crop": [x0, y0, x1, y1], "scale": S, "shift_canvas_px": [dx, dy], "chunks": n}
    json.dump(rep, open(os.path.join(a.work, "report.json"), "w"), ensure_ascii=False, indent=1)
    print(f"地图 {a.map} 区域 {a.crop}: 对齐误差 {arep['before']:.2f}→{min(arep['after_affine'], arep.get('after_flow', 99)):.2f} 像素，平移 ({dx:.0f},{dy:.0f})，写入 {n} 个整景图块 -> {mdir}")


if __name__ == "__main__":
    main()
