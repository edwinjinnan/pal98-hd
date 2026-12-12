#!/usr/bin/env python3
"""仙剑地图：按 SDLPAL map.c 的排布把一张地图的地块拼成整图，并给出每个地块实例的位置与指纹。

地图块（MAP.MKF 解压）是 Tiles[128][64][2] 个 DWORD；地块图在 GOP.MKF 同号块（精灵）。
(x, y, h) 处地块左上角的地图像素坐标 = (x*32 + h*16 - 16, y*16 + h*8 - 8)。
底层编号 = (d & 0xFF) | ((d >> 4) & 0x100)；上层取 d >> 16 同样算再减 1（为 -1 即无）。
"""
import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from palfmt import rle_decode, rle_key, sprite_frames  # noqa: E402

DUMP = os.path.join(os.path.dirname(__file__), "..", "dump")


def scene_map(scene):
    """场景号（1 起，同 gpGlobals->wNumScene）→ 地图号。"""
    sss1 = open(os.path.join(DUMP, "sss_scenes.bin"), "rb").read() if os.path.exists(
        os.path.join(DUMP, "sss_scenes.bin")) else None
    if sss1 is None:
        raise SystemExit("缺 dump/sss_scenes.bin")
    return struct.unpack_from("<H", sss1, (scene - 1) * 8)[0]


def load_map(n):
    tiles = np.frombuffer(open(os.path.join(DUMP, "map", f"{n:04d}.bin"), "rb").read(), "<u4").reshape(128, 64, 2)
    frames = sprite_frames(open(os.path.join(DUMP, "gop", f"{n:04d}.bin"), "rb").read())
    return tiles, frames


def placements(n):
    """→ [(层, x, y, h, 地图像素X, 地图像素Y, 帧号, 指纹)]，按游戏绘制顺序（底层先、上层后）。"""
    tiles, frames = load_map(n)
    out = []
    for layer in (0, 1):
        for y in range(128):
            for h in (0, 1):
                for x in range(64):
                    d = int(tiles[y, x, h])
                    if layer == 1:
                        d >>= 16
                    idx = (d & 0xFF) | ((d >> 4) & 0x100)
                    if layer == 1:
                        idx -= 1
                        if idx < 0:
                            continue
                    if idx >= len(frames):
                        continue
                    out.append((layer, x, y, h, x * 32 + h * 16 - 16, y * 16 + h * 8 - 8, idx, rle_key(frames[idx])))
    return out, frames


def render(n, pal, layers=(0, 1), crop=None):
    """拼整张地图（RGBA）。crop=(x0,y0,x1,y1) 地图像素。"""
    pl, frames = placements(n)
    x0, y0, x1, y1 = crop or (0, 0, 64 * 32 + 16, 128 * 16 + 8)
    img = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
    cache = {}
    for layer, x, y, h, px, py, idx, key in pl:
        if layer not in layers:
            continue
        if idx not in cache:
            cache[idx] = rle_decode(frames[idx])
        t = cache[idx]
        th, tw = t.shape
        ax, ay = px - x0, py - y0
        if ax + tw <= 0 or ay + th <= 0 or ax >= img.shape[1] or ay >= img.shape[0]:
            continue
        sx0, sy0 = max(0, -ax), max(0, -ay)
        sx1, sy1 = min(tw, img.shape[1] - ax), min(th, img.shape[0] - ay)
        sub = t[sy0:sy1, sx0:sx1]
        m = sub >= 0
        dst = img[ay + sy0:ay + sy1, ax + sx0:ax + sx1]
        dst[m, :3] = pal[sub[m]]
        dst[m, 3] = 255
    return img
