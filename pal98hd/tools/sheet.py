#!/usr/bin/env python3
"""把某类素材的若干块按原版调色板渲染成联系表，用来肉眼核对解码。
用法: sheet.py <类别> <块号,块号..> <输出.png> [调色板号=0] [放大=3]
"""
import os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from palfmt import read_palettes, rle_decode, sprite_frames, to_rgba
cat, ids, out = sys.argv[1], [int(x) for x in sys.argv[2].split(",")], sys.argv[3]
paln = int(sys.argv[4]) if len(sys.argv) > 4 else 0
sc = int(sys.argv[5]) if len(sys.argv) > 5 else 3
pal, _ = read_palettes(open(f"dump/pat/{paln:04d}.bin", "rb").read())
imgs = []
for i in ids:
    buf = open(f"dump/{cat}/{i:04d}.bin", "rb").read()
    if cat == "fbp":
        imgs.append(to_rgba(np.frombuffer(buf, np.uint8).astype(np.int16).reshape(200, 320), pal)); continue
    frames = [buf] if cat in ("rgm", "ball") else sprite_frames(buf)
    for fr in (frames or [])[:40]:
        d = rle_decode(fr)
        if d is not None: imgs.append(to_rgba(d, pal))
W = 1200 // sc; x = y = rowh = 0; placed = []
for im in imgs:
    h, w = im.shape[:2]
    if x + w > W: x, y, rowh = 0, y + rowh + 2, 0
    placed.append((x, y, im)); x += w + 2; rowh = max(rowh, h)
H = y + rowh
canvas = Image.new("RGBA", (W, H), (60, 60, 70, 255))
for x, y, im in placed:
    t = Image.fromarray(im, "RGBA"); canvas.alpha_composite(t, (x, y))
canvas.resize((W * sc, H * sc), Image.NEAREST).save(out)
print(out, len(imgs), "帧")
