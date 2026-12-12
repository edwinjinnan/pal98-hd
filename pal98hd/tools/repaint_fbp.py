#!/usr/bin/env python3
"""整幅画（FBP.MKF：战斗背景、插画）重绘：整张送 AI → 缩放到 320S x 200S → 写进高清美术包
（文件名 = 引擎同款指纹：64000 个调色板索引的 FNV-1a）。

用法: repaint_fbp.py <包目录> <工作目录> <FBP块号> [--desc 画面说明] [--scale 4] [--reuse]
"""
import argparse
import io
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from align import align  # noqa: E402
from imgapi import DEFAULT_MODEL, edit  # noqa: E402
from palfmt import fnv_key, read_palettes  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")

PROMPT = (
    "This is a full-screen battle background from a 1990s 2D Chinese fantasy RPG, seen from a high oblique "
    "camera angle. {desc} Redraw it as a high-resolution, modern, richly detailed hand-painted 2D game "
    "background, like a premium remastered edition: every material (plants, earth, stone, wood, water, snow, "
    "fabric) with real texture, natural lighting matching the original mood, gentle ambient occlusion, crisp clean details. Keep EXACTLY the same "
    "composition: every path, patch of ground, plant, rock and edge at the same position, size and shape, with "
    "the same camera angle and the same colour scheme. Do not add, remove or move anything. Keep any people or "
    "creatures already in the picture exactly where they are (redraw them in the same style), and do not add new ones. "
    "Keep any existing written characters as they are. No frame."
)
# 插画（片尾、开场、主菜单底图）用的提示词（2026-12-11）
PROMPT_ART = (
    "This is a full-screen painted illustration from the cut-scenes of a 1990s Chinese fantasy RPG. {desc} Redraw it "
    "as a high-resolution, finely painted modern illustration of the same scene, like the art book of a premium "
    "remaster: refined faces, hair, fabric and lighting, rich but faithful colours, crisp clean details, no pixels. "
    "Keep EXACTLY the same composition: every person, object and shape at the same position, size, pose and colour; "
    "the same faces and expressions. Do not add or remove anything. Any Chinese calligraphy text in the picture must "
    "stay exactly the same characters, in the same place, same size and colour. No frame, no signature."
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pack")
    ap.add_argument("work")
    ap.add_argument("fbp", type=int)
    ap.add_argument("--desc", default="")
    ap.add_argument("--art", action="store_true", help="插画提示词（片尾插画、开场山水、主菜单底图），不是战斗背景")
    ap.add_argument("--scale", type=int, default=4)
    ap.add_argument("--palette", type=int, default=0)
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    a = ap.parse_args()
    S = a.scale
    os.makedirs(a.pack, exist_ok=True)
    os.makedirs(a.work, exist_ok=True)
    raw = open(os.path.join(ROOT, "dump", "fbp", f"{a.fbp:04d}.bin"), "rb").read()
    assert len(raw) == 64000
    key = fnv_key(raw)
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", f"{a.palette:04d}.bin"), "rb").read())
    rgb = pal[np.frombuffer(raw, np.uint8).reshape(200, 320)]
    Image.fromarray(rgb).save(os.path.join(a.work, "orig_x1.png"))

    cw, ch = 1536, 1024
    k = min(cw / 320, ch / 200)
    bw, bh = int(320 * k), int(200 * k)
    ox, oy = (cw - bw) // 2, (ch - bh) // 2
    canvas = Image.new("RGB", (cw, ch), (0, 0, 0))
    canvas.paste(Image.fromarray(rgb).resize((bw, bh), Image.NEAREST), (ox, oy))
    ai_path = os.path.join(a.work, "ai.png")
    if not (a.reuse and os.path.exists(ai_path)):
        buf = io.BytesIO()
        canvas.save(buf, "PNG")
        open(ai_path, "wb").write(edit(buf.getvalue(), (PROMPT_ART if a.art else PROMPT).format(desc=a.desc), f"{cw}x{ch}", a.model))
    ai = Image.open(ai_path).convert("RGB").resize((cw, ch), Image.LANCZOS)
    hd = ai.crop((ox, oy, ox + bw, oy + bh)).resize((320 * S, 200 * S), Image.LANCZOS)
    # 只做整体仿射、不做局部光流（光流把地图墙面拧成波浪）；在 AI 整张画布上位移，空位取画布上真画的内容（不贴错位条）
    f = 320 * S / bw
    canvas = np.asarray(ai.resize((round(cw * f), round(ch * f)), Image.LANCZOS))
    hdarr, arep = align(np.repeat(np.repeat(rgb, S, 0), S, 1), np.asarray(hd), flow=False, full=(canvas, ox * f, oy * f))
    hd = Image.fromarray(hdarr)
    print(f"  对齐误差 {arep['before']:.2f} → {min(arep['after_affine'], arep.get('after_flow', 99)):.2f} 像素")
    hd.save(os.path.join(a.pack, f"{key:016x}.png"))
    cmp = Image.new("RGB", (320 * S, 400 * S + 8))
    cmp.paste(Image.fromarray(rgb).resize((320 * S, 200 * S), Image.NEAREST), (0, 0))
    cmp.paste(hd, (0, 200 * S + 8))
    cmp.save(os.path.join(a.work, "cmp.png"))
    print(f"FBP {a.fbp} -> {key:016x}.png ({320 * S}x{200 * S})")


if __name__ == "__main__":
    main()
