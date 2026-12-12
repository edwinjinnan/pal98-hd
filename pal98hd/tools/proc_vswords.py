#!/usr/bin/env python3
"""特效套 0021（万剑诀）程序化高清：竖直下落的剑。
每把剑在原版里是 2 像素宽的一列：顶上奶色剑首、青褐相间的缠柄、5 像素宽的粉色护手、下面白色剑刃（长短不一）。
按护手（颜色 240,216,200 + 右邻 220,180,160）找剑，往上收柄、往下收刃，矢量画高清剑；
剩下的（褐色残影、地上的斜影、碎点）用 smooth_fx 的平滑放大，叠在剑下面。位置时序与原版一致。
用法：proc_vswords.py [套号=21] [--preview]"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes, rle_decode, rle_key, sprite_frames  # noqa: E402
from smooth_fx import smooth  # noqa: E402

S, SS = 4, 4
PAL, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
GUARD_L, GUARD_R = (240, 216, 200), (220, 180, 160)
HILT = {(0, 40, 24), (72, 52, 32), (52, 80, 88), (88, 88, 88), (100, 64, 36), (52, 40, 28)}
POMMEL = {(188, 180, 152), (160, 148, 120)}
BLADE = {(184, 184, 184), (168, 168, 168), (200, 200, 200), (136, 136, 136)}


def col(rgb, y, x):
    h, w = rgb.shape[:2]
    if 0 <= y < h and 0 <= x < w:
        return tuple(int(v) for v in rgb[y, x])
    return None


def parse(idx):
    h, w = idx.shape
    rgb = np.full((h, w, 3), -1, np.int32)
    rgb[idx >= 0] = PAL[idx[idx >= 0]]
    used = np.zeros((h, w), bool)
    swords = []
    for y in range(h):
        for x in range(w - 1):
            if col(rgb, y, x) != GUARD_L or col(rgb, y, x + 1) != GUARD_R:
                continue
            # 柄
            top = y
            while top - 1 >= 0 and col(rgb, top - 1, x) in HILT and col(rgb, top - 1, x + 1) in HILT:
                top -= 1
            pommel = top - 1 >= 0 and col(rgb, top - 1, x) in POMMEL
            # 刃
            bot = y
            while bot + 1 < h and col(rgb, bot + 1, x) in BLADE and col(rgb, bot + 1, x + 1) in BLADE:
                bot += 1
            clipped_bottom = bot + 1 >= h
            swords.append(dict(x=x, y=y, top=top, pommel=pommel, bot=bot, clip=clipped_bottom))
            used[top:y, x:x + 2] = True
            if pommel:
                used[top - 1, x:x + 2] = True
            used[y + 1:bot + 1, x:x + 2] = True
            for xx in range(x - 2, x + 4):
                if 0 <= xx < w and idx[y, xx] >= 0:
                    used[y, xx] = True
    return swords, used


def draw_swords(swords, shape):
    h, w = shape
    k = S * SS
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def R(x0, y0, x1, y1, c):
        d.rectangle([x0 * k, y0 * k, x1 * k - 1, y1 * k - 1], fill=c + (255,))

    for s in swords:
        x, y, top, bot = s["x"], s["y"], s["top"], s["bot"]
        cx = x + 1.0
        # 刃：左亮右暗，中脊细亮线，刃尖收尖
        if bot > y:
            y0, y1 = y + 1, bot + 1
            tip = 0 if s["clip"] else min(1.6, (y1 - y0) * 0.5)
            hw = 0.92
            d.polygon([(( cx - hw) * k, y0 * k), (cx * k, y0 * k), (cx * k, y1 * k), ((cx - hw) * k, (y1 - tip) * k)],
                      fill=(236, 240, 246, 255))
            d.polygon([(cx * k, y0 * k), ((cx + hw) * k, y0 * k), ((cx + hw) * k, (y1 - tip) * k), (cx * k, y1 * k)],
                      fill=(150, 156, 168, 255))
            d.line([((cx - 0.05) * k, (y0 + 0.4) * k), ((cx - 0.05) * k, (y1 - tip - 0.2) * k)],
                   fill=(255, 255, 255, 255), width=max(1, int(0.22 * k)))
            # 血槽阴影
            d.line([((cx + 0.3) * k, (y0 + 0.6) * k), ((cx + 0.3) * k, (y1 - tip - 0.6) * k)],
                   fill=(120, 126, 140, 255), width=max(1, int(0.14 * k)))
        # 柄：深青底 + 斜缠褐绳
        if y > top:
            R(cx - 0.78, top, cx + 0.78, y, (18, 46, 48))
            for t in np.arange(top + 0.25, y, 0.9):
                d.line([((cx - 0.78) * k, (t + 0.5) * k), ((cx + 0.78) * k, t * k)], fill=(118, 78, 44, 255),
                       width=max(1, int(0.3 * k)))
        # 剑首
        if s["pommel"]:
            pc = (cx * k, (top - 0.45) * k)
            r = 0.85 * k
            d.ellipse([pc[0] - r, pc[1] - r * 0.8, pc[0] + r, pc[1] + r * 0.8], fill=(206, 194, 160, 255))
            d.ellipse([pc[0] - r * 0.45 - r * 0.2, pc[1] - r * 0.5, pc[0] + r * 0.1, pc[1]], fill=(250, 244, 220, 255))
        # 护手：粉金色横条，两头圆
        gy0, gy1 = y + 0.08, y + 0.95
        d.rounded_rectangle([(cx - 2.6) * k, gy0 * k, (cx + 2.6) * k, gy1 * k], radius=int(0.42 * k), fill=(206, 164, 140, 255))
        d.rounded_rectangle([(cx - 2.4) * k, gy0 * k, (cx + 2.4) * k, (gy0 + 0.42) * k], radius=int(0.2 * k),
                            fill=(250, 226, 208, 255))
    return im.resize((w * S, h * S), Image.LANCZOS)


def residual(rest):
    """剩下的像素：深色（地上斜影）平滑放大；其余（褐色残影、碎点）做成竖直运动模糊的半透明拖影。"""
    import cv2
    h, w = rest.shape
    out = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    if not (rest >= 0).any():
        return out
    lum = np.full(rest.shape, 255.0)
    lum[rest >= 0] = PAL[rest[rest >= 0]].mean(1)
    dark = rest.copy()
    dark[lum >= 62] = -1
    trail = rest.copy()
    trail[lum < 62] = -1
    if (trail >= 0).any():
        t = smooth(trail).astype(np.float32)
        a = t[..., 3:] / 255.0
        pre = t[..., :3] * a
        k = (int(S * 6) | 1, int(S * 0.6) | 1)
        pre = cv2.GaussianBlur(pre, (k[1], k[0]), sigmaX=S * 0.25, sigmaY=S * 1.6)
        aa = cv2.GaussianBlur(a[..., 0], (k[1], k[0]), sigmaX=S * 0.25, sigmaY=S * 1.6)
        rgb = pre / np.maximum(aa[..., None], 1e-4)
        tr = np.dstack([np.clip(rgb, 0, 255), np.clip(aa * 0.78, 0, 1) * 255]).astype(np.uint8)
        out.alpha_composite(Image.fromarray(tr))
    if (dark >= 0).any():
        dk = smooth(dark).astype(np.float32)
        dk[..., 3] *= 0.85
        out.alpha_composite(Image.fromarray(dk.astype(np.uint8)))
    return out


def run(n=21, preview=False):
    fr = sprite_frames(open(os.path.join(ROOT, "dump", "fire", f"{n:04d}.bin"), "rb").read())
    wd = os.path.join(ROOT, "work", "fire", f"proc{n}")
    os.makedirs(wd, exist_ok=True)
    seen = set()
    tot = 0
    for i, f in enumerate(fr):
        idx = rle_decode(f)
        k = rle_key(f)
        if idx is None or not (idx >= 0).any() or k in seen:
            continue
        seen.add(k)
        sw, used = parse(idx)
        rest = idx.copy()
        rest[used] = -1
        base = residual(rest)
        base.alpha_composite(draw_swords(sw, idx.shape))
        base.save(os.path.join(wd, f"hd{i:02d}.png"))
        if not preview:
            base.save(os.path.join(ROOT, "pack", "hd2d", f"{k:016x}.png"))
        tot += 1
        print(f"帧 {i}: 剑 {len(sw)}，剩余像素 {(rest >= 0).sum()} / {(idx >= 0).sum()}")
    print(f"fire:{n} 程序化 {tot} 帧" + ("（只预览）" if preview else ""))


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if x.isdigit()]
    run(int(a[0]) if a else 21, "--preview" in sys.argv)
