#!/usr/bin/env python3
"""过场高清帧「新增闪烁」检查：原版相邻两帧在某像素（及周围 1 像素）没变，高清帧在对应 4x4 块里却变了（亮度差 > 12），
就算新增闪烁。输出每段这种像素占画面的比例（逐帧平均）和最多的一帧。树叶闪烁（2026-12-11 用户发现）这类问题用它量。
用法：rng_flicker.py 段号..."""
import os, sys
import numpy as np, cv2
from PIL import Image
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from rng_decode import decode_segment
for s in map(int, sys.argv[1:]):
    fr = dict(decode_segment(os.path.join(ROOT, "dump", "rng", f"{s:04d}"))); ks = sorted(fr)
    d = os.path.join(ROOT, "pack", "hd2d", "rng", f"{s:04d}")
    prev = None; vals = []
    for a, b in zip(ks, ks[1:]):
        same = cv2.erode((fr[a] == fr[b]).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0   # 原版这里及周围都没变
        hb = np.asarray(Image.open(os.path.join(d, f"{b:04d}.jpg")).convert("L"), np.float32)
        ha = prev if prev is not None else np.asarray(Image.open(os.path.join(d, f"{a:04d}.jpg")).convert("L"), np.float32)
        prev = hb
        ch = cv2.resize((np.abs(hb - ha) > 12).astype(np.float32), (320, 200), interpolation=cv2.INTER_AREA) > 0.25
        vals.append((ch & same).mean())
    v = np.array(vals)
    print(f"段 {s}: 新增闪烁像素 平均 {v.mean()*100:.3f}%  最多一帧 {v.max()*100:.2f}%（第 {ks[1+int(v.argmax())]} 帧）")
