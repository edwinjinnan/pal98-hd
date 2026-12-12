#!/usr/bin/env python3
"""片尾插画题诗修正（2026-12-11）：AI 重画会写错字（「消受」写成「清受」、「美人恩」写成「美人思」）。
做法：在题诗框里把 AI 写的浅色笔画抹掉（cv2.inpaint），再把原版题诗笔画放大 4 倍、平滑后盖上去——字一定对。
用法：fix_art_text.py（处理下表的图；原 AI 版备份为 <指纹>.ai.png）"""
import os
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import fnv_key, read_palettes  # noqa: E402

# FBP 号：题诗框（原版坐标 x0, y0, x1, y1）
BOXES = {60: (0, 8, 118, 190), 62: (222, 0, 320, 125), 64: (226, 0, 320, 115), 66: (0, 0, 112, 190),
         1: (86, 4, 270, 142)}
# 深色字（浅底上的深字，状态页标签「頭戴」「靈力」…）：笔画按「比背景暗多少」取
DARK = {1}
# 框内不是字的地方（原版坐标）：60 的月亮、62 的荷花
EXCLUDE = {60: [(88, 0, 140, 34)], 62: [(222, 80, 262, 125)]}
S = 4


def fix(n, box):
    raw = open(os.path.join(ROOT, "dump", "fbp", f"{n:04d}.bin"), "rb").read()
    key = fnv_key(raw)
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
    o = pal[np.frombuffer(raw, np.uint8).reshape(200, 320)].astype(np.float32)
    p = os.path.join(ROOT, "pack", "hd2d", f"{key:016x}.png")
    bak = os.path.join(ROOT, "pack", "hd2d", f"{key:016x}.ai.png")
    if not os.path.exists(bak):
        os.replace(p, bak)
    hd = np.asarray(Image.open(bak).convert("RGB")).astype(np.uint8).copy()
    x0, y0, x1, y1 = box
    # 原版题诗笔画：框内偏白、低饱和
    from scipy import ndimage
    lum, sat = o.mean(-1), o.max(-1) - o.min(-1)
    # 笔画 = 比周围背景亮得多、低饱和；按亮出多少给软透明度（原版笔画边缘本来就是过渡色，不能用一刀切阈值）
    bg = ndimage.median_filter(lum, size=11)
    t = np.clip(((bg - lum) if n in DARK else (lum - bg)) - 14, 0, None) / 80.0
    t = np.clip(t, 0, 1) * ((sat < 55) | (n in DARK))
    box_m = np.zeros((200, 320), bool)
    box_m[y0:y1, x0:x1] = True
    for ex in EXCLUDE.get(n, []):
        box_m[ex[1]:ex[3], ex[0]:ex[2]] = False
    t = t * box_m
    mo = t > 0.3
    col = o[mo].mean(0) if mo.any() else np.array([240, 240, 235], np.float32)
    # AI 写的笔画：框内偏白、低饱和，外扩几像素后抹掉
    h = hd.astype(np.float32)
    hl, hs = h.mean(-1), h.max(-1) - h.min(-1)
    mh = np.zeros(hd.shape[:2], np.uint8)
    region = (slice(y0 * S, y1 * S), slice(x0 * S, x1 * S))
    hbg = cv2.medianBlur(hl.astype(np.uint8), 31).astype(np.float32)
    bm = np.repeat(np.repeat(box_m, S, 0), S, 1)
    ai_stroke = (hl < hbg - 25) if n in DARK else ((hl > hbg + 25) & (hs < 70))
    mh[bm] = (ai_stroke[bm]).astype(np.uint8) * 255
    # 只抹原版笔画附近（外扩 14 个高清像素）的浅色笔画：AI 写的字位置和原版接近；离字远的白花、浮云不动
    near = cv2.dilate((np.repeat(np.repeat(mo, S, 0), S, 1)).astype(np.uint8) * 255, np.ones((29, 29), np.uint8)) > 0
    mh[~near] = 0
    mh = cv2.dilate(mh, np.ones((7, 7), np.uint8))
    clean = cv2.inpaint(hd, mh, 7, cv2.INPAINT_TELEA)
    # 原版笔画放大 4 倍并平滑成软边
    a = np.asarray(Image.fromarray((t * 255).astype(np.uint8)).resize((320 * S, 200 * S), Image.BICUBIC)).astype(np.float32) / 255
    a = np.clip((a - 0.2) / 0.45, 0, 1)
    a = a * a * (3 - 2 * a)                   # 平滑收边，笔画边缘清楚又不锯齿
    # 笔画外一圈淡淡的暗影，字压在白花、亮雾上也看得清
    sh = cv2.GaussianBlur(cv2.dilate(a, np.ones((5, 5), np.uint8)), (0, 0), 2.5) * (0 if n in DARK else 1)
    base = clean.astype(np.float32) * (1 - 0.45 * sh[..., None])
    out = base * (1 - a[..., None]) + col[None, None, :] * a[..., None]
    Image.fromarray(out.clip(0, 255).astype(np.uint8)).save(p)
    Image.fromarray(out.clip(0, 255).astype(np.uint8)).crop((x0 * S, y0 * S, x1 * S, y1 * S)).save(
        os.path.join(ROOT, "work", "fbp_art", str(n), "text_fixed.png"))
    return f"FBP {n}: 题诗已换成原版笔画（{int(mo.sum())} 个原版像素）"


if __name__ == "__main__":
    only = [int(x) for x in sys.argv[1:]]
    for n, b in BOXES.items():
        if only and n not in only:
            continue
        print(fix(n, b))
