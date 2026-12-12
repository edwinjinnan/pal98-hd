#!/usr/bin/env python3
"""对话框面板素材（2026-12-11 用户给的样张：做旧羊皮纸、云纹边角、深色细边框）。
画一张品红底、中间灰色占位框的底图给 AI，让它只在框里画面板，再裁出来抠底，存 pack/hd2d/ui/dialog_panel.png。
面板在界面层（1280x800 设计坐标）里画成 980x180，素材按 2 倍存（1960x360）保证清晰。"""
import io
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from imgapi import edit  # noqa: E402

W, H = 1536, 1024
PW = 1440
PH = round(PW * 180 / 980)
X0, Y0 = (W - PW) // 2, (H - PH) // 2

PROMPT = (
    "Paint a single ornate dialogue box for a premium remastered 1990s Chinese wuxia RPG, exactly filling the grey "
    "rectangle (same position and size; the rectangle is the outer edge of the box). The box is a sheet of aged "
    "cream-ivory parchment / rice paper with very subtle fibre texture and soft vignette, a faint pale ink-wash "
    "landscape of distant mountains and clouds barely visible at the right third. A thin dark brown-bronze double "
    "border runs around the edge, with small Chinese auspicious cloud-scroll (xiangyun) ornaments at the four "
    "corners and a tiny ornament at the middle of the top and bottom edges. Flat, front-facing, no perspective, no "
    "shadow outside the box. Absolutely no text, no letters, no characters, no people, no icons inside. Everything "
    "outside the rectangle stays pure flat magenta #FF00FF.")


def main():
    work = os.path.join(ROOT, "work", "dialog_ui")
    guide = Image.new("RGB", (W, H), (255, 0, 255))
    ImageDraw.Draw(guide).rectangle([X0, Y0, X0 + PW - 1, Y0 + PH - 1], fill=(150, 150, 150))
    guide.save(os.path.join(work, "guide.png"))
    ai_path = os.path.join(work, "ai.png")
    if not os.path.exists(ai_path):
        buf = io.BytesIO()
        guide.save(buf, "PNG")
        open(ai_path, "wb").write(edit(buf.getvalue(), PROMPT, f"{W}x{H}"))
    ai = np.asarray(Image.open(ai_path).convert("RGB").resize((W, H), Image.LANCZOS)).astype(np.float32)
    # 找面板实际外框：离品红足够远的像素的包围盒（AI 可能略有偏移）
    fg = np.linalg.norm(ai - np.array([255, 0, 255], np.float32), axis=-1) > 120
    ys, xs = np.where(fg)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    print("面板外框", x0, y0, x1, y1, "（期望", X0, Y0, X0 + PW, Y0 + PH, "）")
    crop = ai[y0:y1, x0:x1]
    a = fg[y0:y1, x0:x1].astype(np.float32)
    rgba = np.dstack([crop, a * 255]).clip(0, 255).astype(np.uint8)
    Image.fromarray(rgba, "RGBA").resize((1960, 360), Image.LANCZOS).save(
        os.path.join(ROOT, "pack", "hd2d", "ui", "dialog_panel.png"))
    print("写出 pack/hd2d/ui/dialog_panel.png")


if __name__ == "__main__":
    main()
