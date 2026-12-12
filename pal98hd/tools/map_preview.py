#!/usr/bin/env python3
"""把一张地图的高清分块（pack/hd2d/map/<NNNN>/<cx>_<cy>.png，512 像素一块）拼成整图并缩小，看图和自动布光用。
用法：map_preview.py <地图号> [缩小倍数=8] [输出]"""
import glob
import os
import re
import sys

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def compose(m, shrink=8):
    d = os.path.join(ROOT, "pack", "hd2d", "map", f"{m:04d}")
    tiles = {}
    for p in glob.glob(os.path.join(d, "*.png")):
        mm = re.match(r"(\d+)_(\d+)\.png$", os.path.basename(p))
        if mm:
            tiles[(int(mm.group(1)), int(mm.group(2)))] = p
    if not tiles:
        return None
    cw = max(x for x, _ in tiles) + 1
    ch = max(y for _, y in tiles) + 1
    t = 512 // shrink
    img = Image.new("RGB", (cw * t, ch * t), (0, 0, 0))
    for (x, y), p in tiles.items():
        img.paste(Image.open(p).convert("RGB").resize((t, t), Image.BILINEAR), (x * t, y * t))
    return img


if __name__ == "__main__":
    m = int(sys.argv[1])
    s = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(ROOT, "check", f"map_{m:04d}.png")
    im = compose(m, s)
    if im is None:
        sys.exit("没有分块")
    im.save(out)
    print(out, im.size)
