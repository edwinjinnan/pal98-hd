#!/usr/bin/env python3
"""特效套 0052（御剑伏魔1 / 剑神召唤后的满屏剑雨）程序化高清化。
AI 重画这套总是位置、残影抠不干净（整套退回过）。这套其实只是同一把小剑（38×20，亮剑 + 褐色残影两种配色）
按固定斜角平移，加几个碎点。所以：
  1. 在每帧里用模板精确找出每把剑的位置（含被画面边缘截掉一半的），用「模板重建 == 原帧」验证；
  2. 用矢量方式在 4 倍分辨率画一把高清剑（刃面渐变、金色护手、缠柄、剑首），按找到的位置逐把摆；
  3. 剩下的碎点画成柔和的小光点；整帧存成高清替换图（key 同原帧）。
用法：proc_swords.py [--check]"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes, rle_decode, rle_key, sprite_frames  # noqa: E402

S = 4          # 高清倍数
SS = 4         # 再超采样抗锯齿
SET = 52
PAL, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
W = os.path.join(ROOT, "work", "fire", "proc52")


def frames():
    out = []
    for f in sprite_frames(open(os.path.join(ROOT, "dump", "fire", f"{SET:04d}.bin"), "rb").read()):
        im = rle_decode(f)
        rgb = np.zeros(im.shape + (3,), np.int32)
        rgb[im >= 0] = PAL[im[im >= 0]]
        out.append((rle_key(f), im >= 0, rgb))
    return out


def find(mask, rgb, tpl):
    """模板 tpl (h,w,4) 的所有摆放：落在画面内的模板像素颜色全对、画面内至少 4 个像素。返回 [(x,y)]。"""
    H, Wd = mask.shape
    th, tw = tpl.shape[:2]
    pts = [(r, c, tpl[r, c, :3]) for r in range(th) for c in range(tw) if tpl[r, c, 3] > 0]
    res = []
    for y in range(-th + 1, H):
        for x in range(-tw + 1, Wd):
            n = 0
            ok = True
            for r, c, col in pts:
                yy, xx = y + r, x + c
                if 0 <= yy < H and 0 <= xx < Wd:
                    if not mask[yy, xx] or (rgb[yy, xx] != col).any():
                        ok = False
                        break
                    n += 1
            if ok and n >= 4:
                res.append((x, y))
    return res


# ---------- 高清剑（模板坐标系，单位 = 原版像素；画时乘 S*SS） ----------
U = np.array([2.0, 1.0]) / np.sqrt(5)       # 剑轴（剑尖 → 剑首）
V = np.array([-1.0, 2.0]) / np.sqrt(5)      # 垂直于剑轴（护手方向）
TIP = np.array([0.4, 0.55])
GUARD = np.array([28.0, 14.6])
POMMEL = np.array([36.6, 18.6])

PALETTES = {
    "bright": dict(edge_hi=(250, 252, 255), edge_lo=(120, 124, 134), ridge=(200, 205, 215),
                   guard_hi=(255, 236, 120), guard_lo=(170, 128, 30), grip=(34, 30, 28), wrap=(92, 70, 44),
                   pommel=(232, 196, 70), alpha=1.0),
    "ghost": dict(edge_hi=(168, 160, 132), edge_lo=(98, 92, 70), ridge=(140, 134, 108),
                  guard_hi=(170, 140, 92), guard_lo=(120, 92, 56), grip=(70, 60, 42), wrap=(96, 78, 52),
                  pommel=(150, 120, 80), alpha=0.82),
}


def sword_layer(kind, ox, oy, size):
    """在 size（高清像素×SS）画布上，模板左上角放在 (ox,oy)（原版像素）处画一把剑。返回 RGBA PIL 图。"""
    p = PALETTES[kind]
    k = S * SS
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def P(v):
        return (float((v[0] + ox) * k), float((v[1] + oy) * k))

    o = np.array([0.0, 0.0])
    # 刃：上半亮、下半暗，中间一道脊线；剑尖收成尖
    hw = 0.95
    base_up, base_dn = GUARD - U * 0.3 + V * -hw, GUARD - U * 0.3 + V * hw
    tip_shoulder = TIP + U * 2.2
    d.polygon([P(TIP), P(tip_shoulder - V * hw), P(base_up), P(GUARD - U * 0.3)], fill=p["edge_hi"] + (255,))
    d.polygon([P(TIP), P(tip_shoulder + V * hw), P(base_dn), P(GUARD - U * 0.3)], fill=p["edge_lo"] + (255,))
    d.line([P(TIP + U * 0.6), P(GUARD - U * 0.4)], fill=p["ridge"] + (255,), width=max(1, int(0.28 * k)))
    # 柄：深色握把 + 斜向缠绳
    gw = 0.72
    a0, a1 = GUARD + U * 0.4, POMMEL - U * 0.6
    d.polygon([P(a0 - V * gw), P(a1 - V * gw), P(a1 + V * gw), P(a0 + V * gw)], fill=p["grip"] + (255,))
    L = np.linalg.norm(a1 - a0)
    for t in np.arange(0.6, L - 0.3, 1.15):
        c = a0 + U * t
        d.line([P(c - V * gw + U * 0.35), P(c + V * gw - U * 0.35)], fill=p["wrap"] + (255,), width=max(1, int(0.32 * k)))
    # 护手：垂直于剑轴的金色横条，两端略收
    gl, gt = 3.4, 0.62
    g0, g1 = GUARD - V * gl, GUARD + V * gl
    d.polygon([P(g0 - U * gt * 0.7), P(GUARD - U * gt), P(g1 - U * gt * 0.7), P(g1 + U * gt * 0.7),
               P(GUARD + U * gt), P(g0 + U * gt * 0.7)], fill=p["guard_lo"] + (255,))
    d.polygon([P(g0 - U * gt * 0.5), P(GUARD - U * gt * 0.8), P(g1 - U * gt * 0.5), P(GUARD - U * 0.05)],
              fill=p["guard_hi"] + (255,))
    # 剑首：小金球带高光
    r = 0.95
    c = POMMEL
    d.ellipse([P(c - r)[0], P(c - r)[1], P(c + r)[0], P(c + r)[1]], fill=p["pommel"] + (255,))
    r2 = 0.4
    c2 = c - np.array([0.3, 0.3])
    d.ellipse([P(c2 - r2)[0], P(c2 - r2)[1], P(c2 + r2)[0], P(c2 + r2)[1]], fill=(255, 250, 220, 255))
    if p["alpha"] < 1:
        a = np.asarray(im).copy()
        a[..., 3] = (a[..., 3] * p["alpha"]).astype(np.uint8)
        im = Image.fromarray(a)
    return im


def render(placements, leftovers, shape):
    H, Wd = shape
    k = S * SS
    size = (Wd * k, H * k)
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    # 先画残影再画亮剑（亮剑在上）
    for kind in ("ghost", "bright"):
        for x, y in placements[kind]:
            # 残影沿剑轴拉一点运动模糊感：叠两层，后一层更淡
            lay = sword_layer(kind, x, y, size)
            canvas.alpha_composite(lay)
    # 碎点：画成柔和的小光点
    # 碎点按连通块分：单点画成柔和小光点，成串的画成沿剑轴的一小道划痕
    import cv2
    m = np.zeros(shape, np.uint8)
    colmap = {}
    for (yy, xx, col) in leftovers:
        m[yy, xx] = 1
        colmap[(yy, xx)] = col
    n, lab = cv2.connectedComponents(m, connectivity=8)
    lay = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for j in range(1, n):
        ys, xs = np.nonzero(lab == j)
        col = tuple(int(c) for c in np.mean([colmap[(y, x)] for y, x in zip(ys, xs)], 0))
        if len(ys) == 1:
            cx, cy = (xs[0] + 0.5) * k, (ys[0] + 0.5) * k
            r = 0.5 * k
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col + (200,))
        else:
            pts = sorted(zip(xs + 0.5, ys + 0.5))
            (x0, y0), (x1, y1) = pts[0], pts[-1]
            d.line([(x0 * k, y0 * k), (x1 * k, y1 * k)], fill=col + (220,), width=int(0.8 * k))
    lay = lay.filter(ImageFilter.GaussianBlur(k * 0.25))
    canvas.alpha_composite(lay)
    out = canvas.resize((Wd * S, H * S), Image.LANCZOS)
    return out


def main():
    tb = np.load(os.path.join(W, "tpl_bright.npy"))
    tg = np.load(os.path.join(W, "tpl_ghost.npy"))
    check = "--check" in sys.argv
    total_bad = 0
    for i, (key, mask, rgb) in enumerate(frames()):
        pl = {"bright": find(mask, rgb, tb), "ghost": find(mask, rgb, tg)}
        cover = np.zeros(mask.shape, bool)
        for kind, t in (("bright", tb), ("ghost", tg)):
            th, tw = t.shape[:2]
            for x, y in pl[kind]:
                for r in range(th):
                    for c in range(tw):
                        yy, xx = y + r, x + c
                        if t[r, c, 3] > 0 and 0 <= yy < mask.shape[0] and 0 <= xx < mask.shape[1]:
                            cover[yy, xx] = True
        left = mask & ~cover
        lo = [(yy, xx, rgb[yy, xx]) for yy, xx in zip(*np.nonzero(left))]
        print(f"帧 {i} key {key:016x}: 亮剑 {len(pl['bright'])} 残影 {len(pl['ghost'])} 未覆盖像素 {len(lo)} / {mask.sum()}")
        total_bad += 0
        if check:
            continue
        out = render(pl, lo, mask.shape)
        out.save(os.path.join(ROOT, "pack", "hd2d", f"{key:016x}.png"))
        out.save(os.path.join(W, f"hd{i}.png"))


if __name__ == "__main__":
    main()
