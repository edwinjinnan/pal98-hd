#!/usr/bin/env python3
"""带细鞭 / 剑光弧线的敌人：去掉细线后走 repaint_sprites 的整套图集 + 对位管线（tools/repaint_whip.py 单帧画法对位不上，弃用）。
身体（开运算去掉 ≤2 像素宽的线）当作精灵帧送 repaint_sprites（文件名仍用原帧指纹），先写到临时包目录；
过了质量门的帧再把细线用 smooth_fx 平滑放大叠上去，写进正式美术包。整套有一帧没过就整套不写。
用法：repaint_body.py <临时包目录> <工作目录> abc:<号> [repaint_sprites 的其他参数...]"""
import glob
import os
import sys

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import repaint_sprites as R  # noqa: E402
from repaint_whip import split  # noqa: E402
from smooth_fx import smooth  # noqa: E402

_load = R.load_frames
LINES = {}


def load_body(spec):
    out = []
    n = int(spec.split(":")[1].split("#")[0])
    for name, key, img in _load(spec):
        body, lines = split(img, n)
        b = img.copy()
        b[~body] = -1
        li = img.copy()
        li[~lines] = -1
        LINES[key] = li
        out.append((name, key, b))
    return out


R.load_frames = load_body


def main():
    tmp, work, spec = sys.argv[1], sys.argv[2], sys.argv[3]
    sys.argv = [sys.argv[0], tmp, work, spec] + sys.argv[4:]
    R.main()
    keys = [k for _, k, _ in _load(spec)]
    got = [k for k in keys if os.path.exists(os.path.join(tmp, f"{k:016x}.png"))]
    print(f"{spec}: 身体过门 {len(got)}/{len(keys)}")
    if len(got) != len(keys):
        print(f"{spec}: 有帧没过，不写正式包")
        return
    for k in keys:
        body = Image.open(os.path.join(tmp, f"{k:016x}.png")).convert("RGBA")
        li = LINES[k]
        if (li >= 0).any():
            body.alpha_composite(Image.fromarray(smooth(li)))
        body.save(os.path.join(work, f"final_{k:016x}.png"))
        if "--write" in os.environ.get("BODY_WRITE", ""):
            body.save(os.path.join(ROOT, "pack", "hd2d", f"{k:016x}.png"))
    print(f"{spec}: 合成完成 -> {work}/final_*.png")


if __name__ == "__main__":
    main()
