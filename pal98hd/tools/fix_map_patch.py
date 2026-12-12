#!/usr/bin/env python3
"""地图整景图的局部修补：只重画原版里某类颜色的物件（如蘑菇），其余高清画面不动。
整块重画（repaint_map.py）会覆盖整个矩形、和周围接缝；这里用蒙版：原版里选中颜色的像素（外扩几像素）交给 AI 在高清图上重画，
同时给 AI 原版这块（最近邻放大）当参考，画完按蒙版羽化贴回整景图块。
用法：fix_map_patch.py <地图号> <x0,y0,x1,y1 原版像素> <颜色规则 blue|red|bluered> <工作目录> --prompt 文本 [--reuse]"""
import argparse
import io
import os
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import palmap  # noqa: E402
from imgapi import edit  # noqa: E402
from palfmt import read_palettes  # noqa: E402

S, CHUNK = 4, 512


def pick(rgb, rule):
    r, g, b = [rgb[..., i].astype(int) for i in range(3)]
    blue = (b > r + 30) & (b > g + 50)
    red = (r > g + 80) & (r > b + 60)
    return {"blue": blue, "red": red, "bluered": blue | red}[rule]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("map", type=int)
    ap.add_argument("rect")
    ap.add_argument("rule")
    ap.add_argument("work")
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--grow", type=int, default=3, help="蒙版外扩（原版像素）")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    x0, y0, x1, y1 = map(int, a.rect.split(","))
    W, H = x1 - x0, y1 - y0
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
    orig = palmap.render(a.map, pal, crop=(x0, y0, x1, y1))
    sel = pick(orig[..., :3], a.rule) & (orig[..., 3] > 0)
    sel = cv2.dilate(sel.astype(np.uint8), np.ones((2 * a.grow + 1, 2 * a.grow + 1), np.uint8)) > 0
    print(f"选中原版像素 {int(sel.sum())}")
    # 高清区域
    mdir = os.path.join(ROOT, "pack", "hd2d", "map", f"{a.map:04d}")
    X0, Y0, X1, Y1 = x0 * S, y0 * S, x1 * S, y1 * S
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
    # 送 AI：1024 见方画布，高清图缩放居中
    k = min(1024 / hd.shape[1], 1024 / hd.shape[0])
    bw, bh = int(hd.shape[1] * k), int(hd.shape[0] * k)
    ox, oy = (1024 - bw) // 2, (1024 - bh) // 2
    canvas = Image.new("RGB", (1024, 1024), (0, 0, 0))
    canvas.paste(Image.fromarray(hd[..., :3]).resize((bw, bh), Image.LANCZOS), (ox, oy))
    ref = Image.new("RGB", (1024, 1024), (0, 0, 0))
    ref.paste(Image.fromarray(orig[..., :3]).resize((bw, bh), Image.NEAREST), (ox, oy))
    m = Image.new("RGBA", (1024, 1024), (0, 0, 0, 255))
    mm = Image.fromarray((sel * 255).astype(np.uint8)).resize((bw, bh), Image.NEAREST)
    ma = np.asarray(m).copy()
    sub = np.asarray(mm) > 0
    ma[oy:oy + bh, ox:ox + bw, 3][sub] = 0
    canvas.save(os.path.join(a.work, "to_ai.png"))
    ref.save(os.path.join(a.work, "ref.png"))
    Image.fromarray(ma).save(os.path.join(a.work, "mask.png"))
    ai_path = os.path.join(a.work, "ai.png")
    if not (a.reuse and os.path.exists(ai_path)):
        b1, b2, b3 = io.BytesIO(), io.BytesIO(), io.BytesIO()
        canvas.save(b1, "PNG"); ref.save(b2, "PNG"); Image.fromarray(ma).save(b3, "PNG")
        open(ai_path, "wb").write(edit(b1.getvalue(), a.prompt, "1024x1024", refs=(b2.getvalue(),), mask=b3.getvalue()))
    ai = Image.open(ai_path).convert("RGB").resize((1024, 1024), Image.LANCZOS).crop((ox, oy, ox + bw, oy + bh))
    ai = np.asarray(ai.resize((hd.shape[1], hd.shape[0]), Image.LANCZOS)).astype(np.float32)
    # 贴回：蒙版放大到高清、羽化
    w = cv2.resize(sel.astype(np.float32), (hd.shape[1], hd.shape[0]), interpolation=cv2.INTER_NEAREST)
    w = np.clip(cv2.GaussianBlur(w, (0, 0), S * 1.2) * 1.4, 0, 1)[..., None]
    out = hd.copy()
    out[..., :3] = (hd[..., :3] * (1 - w) + ai * w).astype(np.uint8)
    Image.fromarray(out).save(os.path.join(a.work, "result.png"))
    # 写回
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
    print("已写回", a.work)


if __name__ == "__main__":
    main()
