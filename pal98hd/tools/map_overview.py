#!/usr/bin/env python3
"""全部高清地图缩略总览（每张 300 宽，带地图号），找扭曲、碎块等明显问题用。用法：map_overview.py 输出目录 [美术包=pack/hd2d]"""
import glob, os, sys
from concurrent.futures import ProcessPoolExecutor
from PIL import Image, ImageDraw


def thumb(d):
    fs = glob.glob(d + "/*.png")
    if not fs:
        return None
    xy = [tuple(map(int, os.path.basename(f)[:-4].split("_"))) for f in fs]
    mx = min(x for x, y in xy); my = min(y for x, y in xy)
    W = (max(x for x, y in xy) - mx + 1) * 48; H = (max(y for x, y in xy) - my + 1) * 48
    im = Image.new("RGB", (W, H))
    for f, (x, y) in zip(fs, xy):
        im.paste(Image.open(f).convert("RGB").resize((48, 48)), ((x - mx) * 48, (y - my) * 48))
    im = im.crop(im.getbbox() or (0, 0, W, H)); im.thumbnail((300, 300))
    c = Image.new("RGB", (300, 314), (25, 25, 25)); c.paste(im, ((300 - im.width) // 2, 14 + (300 - im.height) // 2))
    ImageDraw.Draw(c).text((3, 1), os.path.basename(d), fill=(255, 255, 0))
    return c


if __name__ == "__main__":
    out = sys.argv[1]; pack = sys.argv[2] if len(sys.argv) > 2 else "pack/hd2d"
    os.makedirs(out, exist_ok=True)
    ds = sorted(glob.glob(pack + "/map/[0-9]*"))
    with ProcessPoolExecutor(8) as ex:
        cs = [c for c in ex.map(thumb, ds) if c]
    for p in range(0, len(cs), 48):
        G = Image.new("RGB", (8 * 300, 6 * 314))
        for i, c in enumerate(cs[p:p + 48]):
            G.paste(c, ((i % 8) * 300, (i // 8) * 314))
        G.resize((1800, 1413)).save(f"{out}/sheet{p // 48}.png")
    print(len(cs))
