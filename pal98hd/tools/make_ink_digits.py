#!/usr/bin/env python3
"""国风纸面上的墨色数字（2026-12-11）：0–9（6x8）和斜杠（5x8）的高清图，按 uibattle_modern.c PAL_ModernDigitRLE()
的占位精灵字节算指纹写进美术包。字体 Baskerville SemiBold，墨色。用法：make_ink_digits.py"""
import os, sys
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(__file__))
from palfmt import fnv_key  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
S, SS, INK = 4, 8, (42, 32, 23, 255)


def digit_rle(d):
    w, h = (5 if d == 10 else 6), 8
    a0, a1 = d % 5 + 1, d // 5 + 1
    b = bytes([w, 0, h, 0, 0x80 + a0, 0x80 + w - a0, 0x80 + a1, 0x80 + w - a1]) + bytes([0x80 + w] * (h - 2))
    return b, w, h


font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Baskerville.ttc", int(9.6 * S * SS), index=4)
for d in range(11):
    rle, w, h = digit_rle(d)
    W, H = w * S * SS, h * S * SS
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    c = "/" if d == 10 else str(d)
    bb = dr.textbbox((0, 0), c, font=font)
    dr.text(((W - (bb[2] - bb[0])) // 2 - bb[0], (H - (bb[3] - bb[1])) // 2 - bb[1]), c, fill=INK, font=font)
    im = im.resize((w * S, h * S), Image.LANCZOS)
    im.save(os.path.join(ROOT, "pack", "hd2d", f"{fnv_key(rle):016x}.png"))
print("ok")
