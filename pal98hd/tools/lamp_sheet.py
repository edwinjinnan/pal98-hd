#!/usr/bin/env python3
"""夜景灯光标注图（2026-12-11）：地图高清整景图按原版 1 倍、叠 64 像素网格和坐标刻度，大图切成 ≤ 1280 像素的块，
给人/视觉标出灯笼、蜡烛、火盆等光源（颜色检测误报太多，户外 88–173 个，不能自动布点）。
用法：lamp_sheet.py <地图号...> → check/lamps/<NNNN>_<块>.png；块的左上角原版坐标写在文件名对应的 json 里"""
import json
import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from map_preview import compose  # noqa: E402

TILE = 1280


def sheet(m):
    img = compose(m, 4)                       # 1 像素 = 原版地图 1 像素
    if img is None:
        return []
    out = []
    os.makedirs(os.path.join(ROOT, "check", "lamps"), exist_ok=True)
    bb = img.convert("L").point(lambda v: 255 if v > 20 else 0).getbbox()
    if bb is None:
        return []
    bx0, by0 = max(0, bb[0] - 32) // 64 * 64, max(0, bb[1] - 32) // 64 * 64       # 只看有内容的范围，对齐网格
    bx1, by1 = min(img.width, bb[2] + 32), min(img.height, bb[3] + 32)
    k = 0
    for y0 in range(by0, by1, TILE):
        for x0 in range(bx0, bx1, TILE):
            c = img.crop((x0, y0, min(bx1, x0 + TILE), min(by1, y0 + TILE)))
            if max(c.getextrema(), key=lambda e: e[1])[1] < 20:   # 全黑块
                continue
            c = c.resize((c.width * 2, c.height * 2), Image.LANCZOS)   # 放大 2 倍看清细节
            d = ImageDraw.Draw(c)
            for gx in range((x0 // 64 + 1) * 64, x0 + TILE, 64):
                X = (gx - x0) * 2
                d.line([(X, 0), (X, c.height)], fill=(0, 255, 255), width=1)
                for gy in range((y0 // 128) * 128, y0 + TILE, 128):
                    d.text((X + 2, (gy - y0) * 2 + 2), f"{gx},{gy}", fill=(255, 255, 0))
            for gy in range((y0 // 64 + 1) * 64, y0 + TILE, 64):
                Y = (gy - y0) * 2
                d.line([(0, Y), (c.width, Y)], fill=(0, 255, 255), width=1)
            p = os.path.join(ROOT, "check", "lamps", f"{m:04d}_{k}.png")
            c.save(p)
            out.append({"file": os.path.relpath(p, ROOT), "x0": x0, "y0": y0})
            k += 1
    json.dump(out, open(os.path.join(ROOT, "check", "lamps", f"{m:04d}.json"), "w"), indent=0)
    return out


if __name__ == "__main__":
    for m in map(int, sys.argv[1:]):
        print(m, len(sheet(m)))
