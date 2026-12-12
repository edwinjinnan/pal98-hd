#!/usr/bin/env python3
"""李逍遥各套高清总览：首行行走套（基准），之后每套一行：原版 | 高清 交替。用法：lxy_sheet.py 输出.png 块号..."""
import os, sys, numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(__file__))
from palfmt import sprite_frames, rle_key, rle_decode, read_palettes
R = os.path.join(os.path.dirname(__file__), "..")
PAL, _ = read_palettes(open(os.path.join(R, "dump/pat/0000.bin"), "rb").read())
rows = []
for n in [2] + [int(x) for x in sys.argv[2:]]:
    fr = sprite_frames(open(os.path.join(R, f"dump/mgo/{n:04d}.bin"), "rb").read())
    cells = []
    for i, f in enumerate(fr):
        p = os.path.join(R, "pack/hd2d", f"{rle_key(f):016x}.png")
        a = Image.open(p).convert("RGBA") if os.path.exists(p) else Image.new("RGBA", (40, 40), (150, 0, 0, 255))
        a = a.resize((a.width * 3 // 5, a.height * 3 // 5))
        c = Image.new("RGB", (a.width, a.height + 14), (70, 70, 70)); c.paste(a, (0, 14), a)
        ImageDraw.Draw(c).text((2, 1), f"{n}#{i}", fill=(255, 255, 0)); cells.append(c)
    rows.append(cells)
lines = []
for cells in rows:
    cur, w = [], 0
    for c in cells:
        if w + c.width > 1800: lines.append(cur); cur, w = [], 0
        cur.append(c); w += c.width + 6
    lines.append(cur)
S = Image.new("RGB", (1800, sum(max(c.height for c in l) + 6 for l in lines)), (15, 15, 15)); y = 0
for l in lines:
    x = 0
    for c in l: S.paste(c, (x, y)); x += c.width + 6
    y += max(c.height for c in l) + 6
S.save(sys.argv[1]); print(S.size)
