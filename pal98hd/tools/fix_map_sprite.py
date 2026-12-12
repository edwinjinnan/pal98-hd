#!/usr/bin/env python3
"""地图整景图里画坏的小物件（2026-12-11：地图 223 的蓝色斑点蘑菇、红蘑菇被画成蓝 / 红方块）：
  1. 原版里按颜色找出物件（连通块 ≥ 40 像素，闭运算 + 填洞）；
  2. 高清图上这些地方（以及高清图里同色的方块）用 OpenCV 修补（周围地面纹理填进来）；
  3. 物件按精灵的做法单独重画：原版物件像素放在品红底上送 AI，色键抠出来；
  4. 按原位贴回整景图块（带一点接地阴影）。
用法：fix_map_sprite.py <地图号> <x0,y0,x1,y1> <blue|red> <工作目录> --prompt 文本 [--reuse]"""
import argparse
import io
import os
import sys

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import palmap  # noqa: E402
from imgapi import edit  # noqa: E402
from keymatte import key_matte  # noqa: E402
from palfmt import read_palettes  # noqa: E402

S, CHUNK = 4, 512
MAGENTA = (255, 0, 255)


def pick(rgb, rule):
    r, g, b = [rgb[..., i].astype(int) for i in range(3)]
    if rule == "blue":
        return (b > r + 30) & (b > g + 50)
    return (r > g + 80) & (r > b + 60)


def load_hd(mdir, X0, Y0, X1, Y1):
    hd = np.zeros((Y1 - Y0, X1 - X0, 4), np.uint8)
    for cy in range(Y0 // CHUNK, (Y1 - 1) // CHUNK + 1):
        for cx in range(X0 // CHUNK, (X1 - 1) // CHUNK + 1):
            p = os.path.join(mdir, f"{cx}_{cy}.png")
            if not os.path.exists(p):
                continue
            blk = np.asarray(Image.open(p).convert("RGBA"))
            bx0, by0 = max(X0, cx * CHUNK), max(Y0, cy * CHUNK)
            bx1, by1 = min(X1, (cx + 1) * CHUNK), min(Y1, (cy + 1) * CHUNK)
            hd[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0] = blk[by0 - cy * CHUNK:by1 - cy * CHUNK, bx0 - cx * CHUNK:bx1 - cx * CHUNK]
    return hd


def save_hd(mdir, X0, Y0, X1, Y1, out):
    for cy in range(Y0 // CHUNK, (Y1 - 1) // CHUNK + 1):
        for cx in range(X0 // CHUNK, (X1 - 1) // CHUNK + 1):
            p = os.path.join(mdir, f"{cx}_{cy}.png")
            if not os.path.exists(p):
                continue
            blk = np.asarray(Image.open(p).convert("RGBA")).copy()
            bx0, by0 = max(X0, cx * CHUNK), max(Y0, cy * CHUNK)
            bx1, by1 = min(X1, (cx + 1) * CHUNK), min(Y1, (cy + 1) * CHUNK)
            blk[by0 - cy * CHUNK:by1 - cy * CHUNK, bx0 - cx * CHUNK:bx1 - cx * CHUNK, :3] = out[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0, :3]
            Image.fromarray(blk).save(p)


def clone_fill(img, bad):
    """仿制图章：每个坏块从附近一处好的地面整块搬过来（选边缘最接上的位移），羽化接缝。比 inpaint 不糊。"""
    out = img.astype(np.float32).copy()
    lab, n = ndimage.label(bad)
    H, W = bad.shape
    for i in range(1, n + 1):
        m = lab == i
        ys, xs = np.nonzero(m)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        ring = (cv2.dilate(m.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0) & ~bad
        ry, rx = np.nonzero(ring)
        best = None
        for r in (60, 90, 120, 160):
            for ang in np.linspace(0, 2 * np.pi, 16, endpoint=False):
                dx, dy = int(r * np.cos(ang)), int(r * np.sin(ang))
                if y0 + dy < 0 or y1 + dy > H or x0 + dx < 0 or x1 + dx > W:
                    continue
                if bad[ys + dy, xs + dx].any():
                    continue
                err = np.abs(img[ry + dy, rx + dx].astype(np.float32) - img[ry, rx].astype(np.float32)).mean()
                if best is None or err < best[0]:
                    best = (err, dx, dy)
        if best is None:
            continue
        _, dx, dy = best
        wgt = cv2.GaussianBlur(cv2.dilate(m.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(np.float32), (0, 0), 3)
        wgt = np.clip(wgt * 1.3, 0, 1)
        sh = np.roll(np.roll(img.astype(np.float32), -dy, 0), -dx, 1)
        out = out * (1 - wgt[..., None]) + sh * wgt[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("map", type=int)
    ap.add_argument("rect")
    ap.add_argument("rule")
    ap.add_argument("work")
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--reuse", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    x0, y0, x1, y1 = map(int, a.rect.split(","))
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
    orig = palmap.render(a.map, pal, crop=(x0, y0, x1, y1))
    sel = pick(orig[..., :3], a.rule) & (orig[..., 3] > 0)
    lab, n = ndimage.label(ndimage.binary_closing(sel, np.ones((3, 3)), iterations=2))
    M = np.zeros_like(sel)
    for i in range(1, n + 1):
        if (lab == i).sum() >= 40:
            M |= lab == i
    M = ndimage.binary_fill_holes(M)
    # 斑点蘑菇的深色斑、菌柄也算进来：物件范围内再外扩 1 像素取原版不透明像素
    M = ndimage.binary_dilation(M, iterations=1) & (orig[..., 3] > 0)
    print(f"物件像素 {int(M.sum())}，块数 {ndimage.label(M)[1]}")
    h, w = M.shape
    # AI：原版物件在品红底上
    spr = np.zeros((h, w, 3), np.uint8)
    spr[:] = MAGENTA
    spr[M] = orig[M][:, :3]
    k = min(1024 / w, 1024 / h)
    bw, bh = int(w * k), int(h * k)
    ox, oy = (1024 - bw) // 2, (1024 - bh) // 2
    canvas = Image.new("RGB", (1024, 1024), MAGENTA)
    canvas.paste(Image.fromarray(spr).resize((bw, bh), Image.NEAREST), (ox, oy))
    canvas.save(os.path.join(a.work, "to_ai.png"))
    ai_path = os.path.join(a.work, "ai.png")
    if not (a.reuse and os.path.exists(ai_path)):
        b = io.BytesIO()
        canvas.save(b, "PNG")
        open(ai_path, "wb").write(edit(b.getvalue(), a.prompt, "1024x1024"))
    ai = Image.open(ai_path).convert("RGB").resize((1024, 1024), Image.LANCZOS).crop((ox, oy, ox + bw, oy + bh))
    ai = np.asarray(ai.resize((w * S, h * S), Image.LANCZOS)).astype(np.float32)
    core = cv2.resize(M.astype(np.uint8), (w * S, h * S), interpolation=cv2.INTER_NEAREST) > 0
    alpha, col = key_matte(ai, MAGENTA, core, band=4)
    # 高清：修补掉原来画坏的地方（物件范围外扩 + 高清图里同色像素）
    mdir = os.path.join(ROOT, "pack", "hd2d", "map", f"{a.map:04d}")
    X0, Y0, X1, Y1 = x0 * S, y0 * S, x1 * S, y1 * S
    hd = load_hd(mdir, X0, Y0, X1, Y1)
    # 高清整景图和原版在局部可能差几十像素（AI 对齐误差）：物件跟着高清图里画坏的那块走（质心对齐）
    hdsel = pick(hd[..., :3], a.rule) & (cv2.dilate(core.astype(np.uint8), np.ones((161, 161), np.uint8)) > 0)
    if hdsel.sum() > core.sum() * 0.3:
        cy0, cx0 = np.argwhere(core).mean(0)
        cy1, cx1 = np.argwhere(hdsel).mean(0)
        dy, dx = int(round(cy1 - cy0)), int(round(cx1 - cx0))
        print(f"物件按高清图位置平移 ({dx},{dy}) 高清像素")
        alpha = np.roll(np.roll(alpha, dy, 0), dx, 1)
        col = np.roll(np.roll(col, dy, 0), dx, 1)
        core = np.roll(np.roll(core, dy, 0), dx, 1)
    bad = cv2.dilate(core.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    bad |= cv2.dilate(pick(hd[..., :3], a.rule).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    fixed = clone_fill(hd[..., :3], bad)
    # 接地阴影：物件轮廓往右下偏一点、模糊、压暗
    sh = cv2.GaussianBlur(np.roll(np.roll(alpha, 6, 0), 4, 1).astype(np.float32), (0, 0), 5) * 0.45
    base = fixed.astype(np.float32) * (1 - sh[..., None])
    out = base * (1 - alpha[..., None]) + col * alpha[..., None]
    res = hd.copy()
    res[..., :3] = np.clip(out, 0, 255).astype(np.uint8)
    Image.fromarray(res).save(os.path.join(a.work, "result.png"))
    Image.fromarray(hd).save(os.path.join(a.work, "before.png"))
    save_hd(mdir, X0, Y0, X1, Y1, res)
    print("已写回")


if __name__ == "__main__":
    main()
