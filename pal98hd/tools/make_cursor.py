#!/usr/bin/env python3
"""国风菜单光标（2026-12-11，替换白手套指头）：朱砂菱形 + 铜金描边 + 高光，左侧一截渐细的簪尾，指向右。
按 PAL_ModernIconRLE(7) 的占位精灵指纹写进高清美术包（与 tools/ui_icons.py 同一套键）。用法：make_cursor.py"""
import os, shutil, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
sys.path.insert(0, os.path.dirname(__file__))
from palfmt import fnv_key  # noqa: E402
from ui_icons import icon_rle  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
N, SS = 48, 8
big = Image.new("RGBA", (N * SS, N * SS), (0, 0, 0, 0))
d = ImageDraw.Draw(big)
s = SS
cx, cy, r = 33 * s, 24 * s, 11 * s
# 簪尾：渐细的铜金线
for i in range(60):
    t = i / 59
    x = (4 + t * 22) * s; w = (1.2 + 2.2 * t) * s
    d.ellipse([x - w, cy - w, x + w, cy + w], fill=(168, 118, 52, 255))
# 菱形：外圈深铜、中圈金、内芯朱砂
def diamond(rr, col):
    d.polygon([(cx + rr, cy), (cx, cy - rr), (cx - rr, cy), (cx, cy + rr)], fill=col)
diamond(r + 2.2 * s, (70, 40, 16, 255))
diamond(r, (222, 184, 108, 255))
diamond(r - 2.6 * s, (176, 34, 22, 255))
diamond(r - 5.5 * s, (214, 64, 40, 255))
# 高光
d.ellipse([cx - 4.5 * s, cy - 6.5 * s, cx - 0.5 * s, cy - 3.5 * s], fill=(255, 220, 190, 200))
img = big.resize((N, N), Image.LANCZOS)
key = fnv_key(bytes(icon_rle(7)))
p = os.path.join(ROOT, "pack", "hd2d", f"{key:016x}.png")
b = os.path.join(ROOT, "work", "icon2", "cursor_hand_backup.png")
if os.path.exists(p) and not os.path.exists(b):
    shutil.copy2(p, b)
img.save(p)
img.resize((192, 192), Image.NEAREST).save(os.path.join(ROOT, "work", "icon2", "cursor_preview.png"))
print("->", p)
