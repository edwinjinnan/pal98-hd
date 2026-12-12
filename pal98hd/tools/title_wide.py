#!/usr/bin/env python3
"""主菜单首图（FBP 2）整幅重画成宽图（2026-12-11，用户：照着原图原汁原味重画一遍、铺满画布，不要只往一边续画）。
原版 320x200 按游戏里的位置放进 480x240（2:1）的宽框正中（左右各 80、上下各 20 原版像素），整张交给 AI 重画并铺满宽框，
不锁中间。结果：<指纹>_wide.png（1920x960，满屏用）＋ 中间 320x200 部分覆盖 <指纹>.png（16:10 用，两者一致）。
旧图备份到 work/title_wide/。用法：title_wide.py [--reuse]"""
import io, os, shutil, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from imgapi import DEFAULT_MODEL, edit  # noqa: E402
from palfmt import fnv_key, read_palettes  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
S, WW, WH, MX, MY = 4, 480, 240, 80, 20
PROMPT = (
    "The picture in the middle is the title-screen illustration of a classic 1995 Chinese wuxia RPG: a still life of two "
    "brown calabash gourds and an ornate bronze Chinese sword lying on an unrolled bamboo-slip scroll covered in ink "
    "calligraphy, lit by a single warm spotlight against a pure black background. Repaint it as a premium high-resolution "
    "remastered title illustration that fills this ENTIRE wide canvas edge to edge: stay faithful to the original - the same "
    "objects, the same arrangement, size and position in the middle of the frame, the same colours, warm spotlight and "
    "dark mood - only with far more detail (wood grain of the bamboo slips, brush-ink calligraphy, gourd skin texture, "
    "engraved bronze patterns on the sword). Let the bamboo-slip scroll extend naturally to the left and right so the "
    "composition is balanced and wide, fading into darkness at the edges; the rest is deep black. No text, no logo, no frame.")


def main():
    raw = open(os.path.join(ROOT, "dump", "fbp", "0002.bin"), "rb").read()
    key = fnv_key(raw)
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
    rgb = pal[np.frombuffer(raw, np.uint8).reshape(200, 320)]
    work = os.path.join(ROOT, "work", "title_wide")
    os.makedirs(work, exist_ok=True)
    cw, ch = 1536, 1024
    fh = cw * WH // WW                       # 2:1 宽框在 AI 画布里的高（768），上下居中
    fy = (ch - fh) // 2
    k = cw / WW
    canvas = Image.new("RGB", (cw, ch), (0, 0, 0))
    canvas.paste(Image.fromarray(rgb).resize((int(320 * k), int(200 * k)), Image.NEAREST), (int(MX * k), fy + int(MY * k)))
    canvas.save(os.path.join(work, "to_ai.png"))
    ai_path = os.path.join(work, "ai.png")
    if not ("--reuse" in sys.argv and os.path.exists(ai_path)):
        buf = io.BytesIO(); canvas.save(buf, "PNG")
        open(ai_path, "wb").write(edit(buf.getvalue(), PROMPT, f"{cw}x{ch}", DEFAULT_MODEL))
    ai = Image.open(ai_path).convert("RGB").resize((cw, ch), Image.LANCZOS).crop((0, fy, cw, fy + fh))
    wide = ai.resize((WW * S, WH * S), Image.LANCZOS)
    hd_path = os.path.join(ROOT, "pack", "hd2d", f"{key:016x}.png")
    wide_path = os.path.join(ROOT, "pack", "hd2d", f"{key:016x}_wide.png")
    for p in (hd_path, wide_path):
        b = os.path.join(work, os.path.basename(p).replace(".png", ".before.png"))
        if os.path.exists(p) and not os.path.exists(b):
            shutil.copy2(p, b)
    wide.save(wide_path)
    wide.crop((MX * S, MY * S, (MX + 320) * S, (MY + 200) * S)).save(hd_path)
    wide.resize((960, 480)).save(os.path.join(work, "wide_half.png"))
    print("->", os.path.basename(wide_path), "和", os.path.basename(hd_path))


if __name__ == "__main__":
    main()
