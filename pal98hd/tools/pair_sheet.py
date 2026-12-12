#!/usr/bin/env python3
"""精灵逐帧对照图：每帧「原版（放大 4 倍）| 高清」并排，帧号标在左上。核对 AI 重画用。
用法：pair_sheet.py <类别:块号> <输出.png> [每行几帧=4]"""
import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes, rle_decode, rle_key, sprite_frames, to_rgba  # noqa: E402


def sheet(spec, out, cols=4, bg=(118, 138, 96, 255)):
    cat, n = spec.split(":")
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
    fr = sprite_frames(open(os.path.join(ROOT, "dump", cat, f"{int(n):04d}.bin"), "rb").read()) or []
    cells = []
    for i, f in enumerate(fr):
        im = rle_decode(f)
        if im is None or not (im >= 0).any():
            continue
        o = Image.fromarray(to_rgba(im, pal)).resize((im.shape[1] * 4, im.shape[0] * 4), Image.NEAREST)
        p = os.path.join(ROOT, "pack", "hd2d", f"{rle_key(f):016x}.png")
        h = Image.open(p).convert("RGBA") if os.path.exists(p) else None
        W = o.width + (h.width if h else o.width) + 10
        H = max(o.height, h.height if h else 0) + 18
        c = Image.new("RGBA", (W, H), bg)
        c.alpha_composite(o, (0, H - o.height))
        if h:
            c.alpha_composite(h, (o.width + 10, H - h.height))
        else:
            ImageDraw.Draw(c).text((o.width + 14, 20), "NO HD", fill=(255, 60, 60, 255))
        ImageDraw.Draw(c).text((3, 2), f"#{i}", fill=(255, 255, 255, 255))
        cells.append(c)
    if not cells:
        return None
    W = max(c.width for c in cells)
    H = max(c.height for c in cells)
    s = Image.new("RGBA", (cols * (W + 6), ((len(cells) + cols - 1) // cols) * (H + 6)), (25, 25, 25, 255))
    for k, c in enumerate(cells):
        s.paste(c, ((k % cols) * (W + 6), (k // cols) * (H + 6)))
    s.convert("RGB").save(out)
    return out, len(cells)


if __name__ == "__main__":
    print(sheet(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 4))
