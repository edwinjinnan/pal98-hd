#!/usr/bin/env python3
"""scan_strays.py 报告的逐个核对图：每个疑似碎块一格（左原版、右高清，碎块框品红），按地图号排。用法：stray_sheet.py 报告.json 输出前缀"""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(__file__))
import palmap  # noqa: E402
from palfmt import read_palettes  # noqa: E402
from fix_map_sprite import load_hd  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PAL, _ = read_palettes(open(os.path.join(ROOT, "dump/pat/0000.bin"), "rb").read())
r = json.load(open(sys.argv[1])); cells = []
for m in sorted(r, key=int):
    mdir = os.path.join(ROOT, "pack/hd2d/map", f"{int(m):04d}")
    img = None
    for i, s in enumerate(r[m]):
        cx, cy = s["x"] + s["w"] // 2, s["y"] + s["h"] // 2
        x0, y0 = max(0, cx - 60), max(0, cy - 40); x1, y1 = x0 + 120, y0 + 80
        o = Image.fromarray(palmap.render(int(m), PAL, crop=(x0, y0, x1, y1))[..., :3]).resize((240, 160), Image.NEAREST)
        h = Image.fromarray(load_hd(mdir, x0 * 4, y0 * 4, x1 * 4, y1 * 4)[..., :3]).resize((240, 160))
        d = ImageDraw.Draw(h); bx, by = (s["x"] - x0) * 2, (s["y"] - y0) * 2
        d.rectangle([bx - 2, by - 2, bx + s["w"] * 2 + 2, by + s["h"] * 2 + 2], outline=(255, 0, 255))
        c = Image.new("RGB", (490, 176), (30, 30, 30)); c.paste(o, (0, 16)); c.paste(h, (250, 16))
        ImageDraw.Draw(c).text((2, 2), f"{int(m)}#{i} ({s['x']},{s['y']}) a={s['area']}", fill=(255, 255, 0)); cells.append(c)
for p in range(0, len(cells), 24):
    G = Image.new("RGB", (3 * 490, 8 * 176))
    for i, c in enumerate(cells[p:p + 24]):
        G.paste(c, ((i % 3) * 490, (i // 3) * 176))
    G.save(f"{sys.argv[2]}{p // 24}.png")
print(len(cells))
