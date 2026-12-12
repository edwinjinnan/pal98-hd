#!/usr/bin/env python3
"""室内地图的窗候选核对图：每个候选裁一块（带周围环境、编号），拼成一张，给人/视觉判断「是不是挂在墙上的窗、在哪面墙」。
用法：window_sheet.py <地图号...>  → check/win/<NNNN>.png 与 work/lights/<NNNN>_cands.json"""
import json
import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from auto_lights import analyse  # noqa: E402
from map_preview import compose  # noqa: E402


def sheet(m):
    res = analyse(m)
    if res is None or res[0] != "interior":
        return None
    wins = res[2]
    img = compose(m, 2)                      # 2 倍
    cells = []
    for i, (cx, cy, w, h, side) in enumerate(wins):
        r = int(max(w, h) * 1.6 + 30)
        box = (int((cx - r) * 2), int((cy - r) * 2), int((cx + r) * 2), int((cy + r) * 2))
        c = img.crop(box).resize((260, 260))
        d = ImageDraw.Draw(c)
        k = 260 / (box[2] - box[0])
        x0, y0 = (cx - w / 2) * 2 - box[0], (cy - h / 2) * 2 - box[1]
        d.rectangle([x0 * k, y0 * k, (x0 + w * 2) * k, (y0 + h * 2) * k], outline=(255, 255, 0), width=2)
        d.rectangle([0, 0, 34, 22], fill=(0, 0, 0))
        d.text((4, 4), str(i), fill=(255, 255, 0))
        cells.append(c)
    if not cells:
        return None
    cols = 4
    s = Image.new("RGB", (cols * 266, ((len(cells) + cols - 1) // cols) * 266), (30, 30, 30))
    for i, c in enumerate(cells):
        s.paste(c, ((i % cols) * 266, (i // cols) * 266))
    os.makedirs(os.path.join(ROOT, "check", "win"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "work", "lights"), exist_ok=True)
    out = os.path.join(ROOT, "check", "win", f"{m:04d}.png")
    s.save(out)
    json.dump([{"i": i, "cx": cx, "cy": cy, "w": w, "h": h} for i, (cx, cy, w, h, _) in enumerate(wins)],
              open(os.path.join(ROOT, "work", "lights", f"{m:04d}_cands.json"), "w"))
    return out, len(cells)


if __name__ == "__main__":
    for a in sys.argv[1:]:
        print(a, sheet(int(a)))
