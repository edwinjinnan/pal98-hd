#!/usr/bin/env python3
"""高清字形：把消息文件、单词表里用到的每个字，用矢量字体按 S 倍渲染成一张字形图集，写进高清美术包：
  <包>/glyphs.png   灰度（白字，亮度即覆盖度）
  <包>/glyphs.tsv   每行：字形键(十六进制) x y 宽 高（高清像素）

字形键与引擎相同（font.c）：16 点阵字 = Unicode 码位；8x8 小字 = 码位 | 0x10000（这里不做，照原版画）。
原版每个字占 16x16（全角）或 8x16（半角，font_width 为 8）；高清版占 16S x 16S 或 8S x 16S，
字形在格子里水平居中、按原版的字面位置垂直放置。

用法: make_glyphs.py <包目录> <消息文件.msg> [--scale 4] [--font 路径] [--index 序号]
"""
import argparse
import math
import os
import re
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.join(os.path.dirname(__file__), "..")


def is_full_width(code):
    """原版字宽（font.c 运行时填 font_width）：码位 < 0x100 的来自 iso_font，半角 8 像素；其余中文点阵全角 16 像素。"""
    return code >= 0x100


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pack")
    ap.add_argument("msgfile")
    ap.add_argument("--scale", type=int, default=4)
    ap.add_argument("--font", default="/System/Library/Fonts/Supplemental/Songti.ttc")
    ap.add_argument("--index", type=int, default=6, help="TTC 里的字体序号（6 = Songti SC Regular）")
    ap.add_argument("--size", type=float, default=0.94, help="字号占格子高度的比例")
    ap.add_argument("--cell", type=int, default=0, help="格子边长（像素），0 = 16×倍数（游戏正文用）；界面字用 48")
    ap.add_argument("--name", default="glyphs", help="输出文件名前缀（界面字用 glyphs_ui）")
    ap.add_argument("--extra", default="", help="额外要收录的字")
    ap.add_argument("--latin-font", default="", help="西文和数字（码位 < 0x100）改用这个字体（界面字：Baskerville，宋体的数字单薄）")
    ap.add_argument("--latin-index", type=int, default=0)
    a = ap.parse_args()
    S = a.scale
    cell = a.cell or 16 * S

    text = open(a.msgfile, encoding="utf-8").read()
    text += a.extra + "".join(chr(c) for c in range(0x20, 0x7F))
    chars = sorted({c for c in text if ord(c) >= 0x20 and ord(c) < 0x10000 and c not in "\n\r"})
    font = ImageFont.truetype(a.font, int(cell * a.size), index=a.index)
    ascent, descent = font.getmetrics()
    lfont = ImageFont.truetype(a.latin_font, int(cell * a.size), index=a.latin_index) if a.latin_font else None

    n = len(chars)
    cols = 64
    rows = math.ceil(n / cols)
    sheet = Image.new("L", (cols * cell, rows * cell), 0)
    lines = []
    for i, c in enumerate(chars):
        code = ord(c)
        full = is_full_width(code)
        w = cell if full else cell // 2
        x0, y0 = (i % cols) * cell, (i // cols) * cell
        g = Image.new("L", (w, cell), 0)
        d = ImageDraw.Draw(g)
        f = lfont if (lfont is not None and code < 0x100) else font
        bbox = d.textbbox((0, 0), c, font=f)
        gw = bbox[2] - bbox[0]
        # 水平居中；垂直：字体的 em 框放进格子（上下均分余量）。西文换字体时按中文字体的基线对齐
        ox = (w - gw) // 2 - bbox[0]
        oy = (cell - (ascent + descent)) // 2
        if f is not font:
            oy += ascent - f.getmetrics()[0]
        d.text((ox, oy), c, fill=255, font=f)
        sheet.paste(g, (x0, y0))
        lines.append(f"{code:x}\t{x0}\t{y0}\t{w}\t{cell}")
    os.makedirs(a.pack, exist_ok=True)
    sheet.save(os.path.join(a.pack, f"{a.name}.png"))
    open(os.path.join(a.pack, f"{a.name}.tsv"), "w").write("\n".join(lines) + "\n")
    print(f"{n} 个字 -> {a.pack}/{a.name}.png ({sheet.width}x{sheet.height})")


if __name__ == "__main__":
    main()
