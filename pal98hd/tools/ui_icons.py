#!/usr/bin/env python3
"""现代战斗面板的指令图标：AI 在品红底上画一排图标 → 按前景切开 → 缩放进 12x12 原版像素（4 倍 = 48x48）
→ 按引擎占位精灵的指纹存进高清美术包。占位精灵字节与 uibattle_modern.c PAL_ModernIconRLE() 完全一致。

用法: ui_icons.py <包目录> <工作目录> [--reuse]
"""
import io
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, os.path.dirname(__file__))
from imgapi import edit  # noqa: E402
from palfmt import fnv_key  # noqa: E402

ICONS = ["a short straight sword pointing up-right (attack)",
         "a swirling magic spiral with sparkles (spells)",
         "two small people side by side (combo attack)",
         "a tied cloth pouch bag (items)",
         "a round shield (defend)",
         "a running person (flee)",
         "a rolled scroll (other options)",
         "a white gloved hand pointing to the right (menu cursor)"]
SIZE = 12


def icon_rle(i, w=SIZE, h=SIZE):
    b = bytes([w, 0, h, 0, 0x80 + i + 1, 0x80 + w - i - 1]) + bytes([0x80 + w] * (h - 1))
    return b


def main():
    pack, work = sys.argv[1], sys.argv[2]
    reuse = "--reuse" in sys.argv
    os.makedirs(work, exist_ok=True)
    os.makedirs(pack, exist_ok=True)
    ai_path = os.path.join(work, "ai.png")
    if not (reuse and os.path.exists(ai_path)):
        canvas = Image.new("RGB", (1536, 1024), (255, 0, 255))
        buf = io.BytesIO()
        canvas.save(buf, "PNG")
        prompt = ("On a flat pure magenta #FF00FF background, draw a single row of 8 separate game UI menu icons, evenly "
                  "spaced from left to right, each about 140 pixels tall, in the clean elegant style of the Octopath "
                  "Traveler battle menu: off-white and pale silver icons with a thin dark outline and a very subtle "
                  "soft inner shading, simple readable silhouettes, no text, no frames, no background shapes. "
                  "In order from left to right: " + "; ".join(f"{k + 1}) {d}" for k, d in enumerate(ICONS)) +
                  ". Keep everything else pure flat magenta.")
        open(ai_path, "wb").write(edit(buf.getvalue(), prompt, "1536x1024"))
    ai = np.asarray(Image.open(ai_path).convert("RGB")).astype(np.float32)
    fg = np.linalg.norm(ai - np.array([255, 0, 255]), axis=-1) > 120
    lab, n = ndimage.label(ndimage.binary_dilation(fg, iterations=6))
    objs = [(sl, int((lab[sl] > 0).sum())) for sl in ndimage.find_objects(lab)]
    objs = [o for o in objs if o[1] > 800]
    objs.sort(key=lambda o: o[0][1].start)
    if len(objs) != len(ICONS):
        raise SystemExit(f"切出 {len(objs)} 个图标，应为 {len(ICONS)}，看 {ai_path}")
    S = 4
    sheet = Image.new("RGBA", (len(ICONS) * 60, 60), (30, 34, 48, 255))
    for i, (sl, _) in enumerate(objs):
        rgb = ai[sl]
        a = fg[sl]
        # 去品红溢色
        spill = np.minimum(rgb[..., 0], rgb[..., 2]) - rgb[..., 1]
        rgb[..., 0] -= np.clip(spill, 0, None)
        rgb[..., 2] -= np.clip(spill, 0, None)
        im = Image.fromarray(np.dstack([np.clip(rgb, 0, 255), a * 255]).astype(np.uint8), "RGBA")
        side = SIZE * S
        k = (side - 4) / max(im.size)
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
        out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        out.alpha_composite(im, ((side - im.width) // 2, (side - im.height) // 2))
        key = fnv_key(icon_rle(i))
        out.save(os.path.join(pack, f"{key:016x}.png"))
        sheet.alpha_composite(out, (i * 60 + 6, 6))
        print(f"图标 {i} {ICONS[i][:24]} -> {key:016x}.png")
    sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST).save(os.path.join(work, "sheet.png"))


if __name__ == "__main__":
    main()
