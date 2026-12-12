#!/usr/bin/env python3
"""修正被「校色取错轮廓」压暗的已入包高清帧（2026-12-11）。
repaint_sprites 的颜色保真曾按 AI 的轮廓取原版平均色，把轮廓外的 0 号黑色算进去，触发校色的帧被整体压暗
（敌人 abc 1/8/44/115/136 约只剩一半亮度）。这里对触发过校色、且高清亮度不到原版 0.8 的帧，把 Lab 均值平移到
原版（按原版自己的轮廓算），不改细节。原图备份到 work/fix_dark_backup/。用法：fix_dark.py [--dry]"""
import glob
import json
import os
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes, rle_decode, sprite_frames, to_rgba  # noqa: E402

pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
dry = "--dry" in sys.argv
bak = os.path.join(ROOT, "work", "fix_dark_backup")
os.makedirs(bak, exist_ok=True)
seen, fixed = set(), []
for rp in glob.glob(os.path.join(ROOT, "work", "*", "report.json")):
    try:
        rep = json.load(open(rp))
    except Exception:  # noqa: BLE001
        continue
    if not isinstance(rep, list):
        continue
    for r in rep:
        if not isinstance(r, dict) or not r.get("color_fixed") or r.get("rejected") or r["key"] in seen:
            continue
        seen.add(r["key"])
        p = os.path.join(ROOT, "pack", "hd2d", f"{r['key']}.png")
        if not os.path.exists(p):
            continue
        c, rest = r["frame"].split(":")
        n, i = rest.split("#")
        buf = open(os.path.join(ROOT, "dump", c, f"{int(n):04d}.bin"), "rb").read()
        frs = [buf] if c in ("ball", "rgm") else (sprite_frames(buf) or [])
        if int(i) >= len(frs):
            continue
        im = rle_decode(frs[int(i)])
        if im is None:
            continue
        o = to_rgba(im, pal)
        om = o[..., 3] > 0
        h = np.asarray(Image.open(p).convert("RGBA"))
        hm = h[..., 3] > 128
        if om.sum() < 20 or hm.sum() < 20:
            continue
        ratio = h[hm][:, :3].mean() / max(o[om][:, :3].astype(float).mean(), 1)
        if ratio >= 0.8:
            continue
        lo = cv2.cvtColor(o[..., :3].astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
        lh = cv2.cvtColor(h[..., :3].copy(), cv2.COLOR_RGB2LAB).astype(np.float32)
        lh[hm] += lo[om].mean(0) - lh[hm].mean(0)
        rgb = cv2.cvtColor(np.clip(lh, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)
        out = np.dstack([rgb, h[..., 3]])
        fixed.append((r["frame"], round(float(ratio), 2)))
        if not dry:
            if not os.path.exists(os.path.join(bak, f"{r['key']}.png")):
                Image.fromarray(h, "RGBA").save(os.path.join(bak, f"{r['key']}.png"))
            Image.fromarray(out.astype(np.uint8), "RGBA").save(p)
print("修正帧数", len(fixed))
from collections import Counter
print(Counter(f.split(":")[0] for f, _ in fixed))
