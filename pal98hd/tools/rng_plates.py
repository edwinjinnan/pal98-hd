#!/usr/bin/env python3
"""过场动画真满屏：镜头不动的段（0 1 2 6 8 10，边缘整段基本不变）做一张「宽底板」——拿该段中间一帧的超分图
（1280x800）放在 1920x960 画布中间，AI 带蒙版往四周续画（锁中间），再用 seam_wide.compose 的最小误差接缝合成。
输出 pack/hd2d/rng/<段>/plate.jpg（1920x960）+ plate_mask.png（灰度，255 = 底板盖住帧，0 = 用帧；只在原帧矩形外和
边内 16 像素的切割带里非 0）。引擎每帧：底板铺满画布 → 帧贴安全区 → 按蒙版把底板盖回来（video_gpu.c VIDEO_HD_RNGFrame）。
镜头在动的段不做底板，引擎改成「放大铺满裁边」。
用法：rng_plates.py [段...]（默认 0 1 2 6 8 10）[--reuse]"""
import io
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import seam_wide as SW  # noqa: E402
from imgapi import DEFAULT_MODEL, edit  # noqa: E402

PROMPT = ("This is a frame of a pre-rendered cutscene from a 1990s Chinese fantasy RPG, upscaled, placed in the middle "
          "of a wider canvas; the flat grey areas around it are empty. Extend the picture naturally into all the empty grey "
          "areas so the whole canvas is one continuous image: continue the scenery, sky, ground, walls and lighting exactly "
          "in the same rendering style, colours and perspective. Keep the middle picture unchanged. Do not add any new "
          "people, creatures, text, frame, border or vignette.")
SEGS = [0, 1, 2, 6, 8, 10]


def one(s, reuse):
    d = os.path.join(ROOT, "pack", "hd2d", "rng", f"{s:04d}")
    fs = sorted(f for f in os.listdir(d) if f[:4].isdigit())
    mid = fs[len(fs) // 2]
    hd = Image.open(os.path.join(d, mid)).convert("RGB")
    work = os.path.join(ROOT, "work", "rng_plate", f"{s:04d}")
    os.makedirs(work, exist_ok=True)
    W, H, X0, Y0 = 1920, 960, 320, 80
    cw, ch = 1536, 1024
    k = min(cw / W, ch / H)
    bw, bh = int(W * k), int(H * k)
    ox, oy = (cw - bw) // 2, (ch - bh) // 2
    canvas = Image.new("RGB", (cw, ch), (128, 128, 128))
    canvas.paste(hd.resize((int(1280 * k), int(800 * k)), Image.LANCZOS), (ox + int(X0 * k), oy + int(Y0 * k)))
    ai_path = os.path.join(work, "ai.png")
    if not (reuse and os.path.exists(ai_path)):
        b = io.BytesIO()
        canvas.save(b, "PNG")
        mk = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        mk.paste(Image.new("RGBA", (int(1280 * k), int(800 * k)), (0, 0, 0, 255)), (ox + int(X0 * k), oy + int(Y0 * k)))
        mb = io.BytesIO()
        mk.save(mb, "PNG")
        try:
            open(ai_path, "wb").write(edit(b.getvalue(), PROMPT, f"{cw}x{ch}", DEFAULT_MODEL, mask=mb.getvalue()))
        except BaseException as e:  # noqa: BLE001
            return f"段 {s}: 画图失败 {e}"
    ai = Image.open(ai_path).convert("RGB").resize((cw, ch), Image.LANCZOS).crop((ox, oy, ox + bw, oy + bh))
    big = np.asarray(ai.resize((W, H), Image.LANCZOS)).astype(np.float32)
    hda = np.asarray(hd).astype(np.float32)
    big = SW.prepare(big, hda)
    res, wh, err = SW.compose(big, hda)
    Image.fromarray(res).save(os.path.join(d, "plate.jpg"), quality=90)
    Image.fromarray(np.clip((1 - wh) * 255 + 0.5, 0, 255).astype(np.uint8)).save(os.path.join(d, "plate_mask.png"), optimize=True)
    Image.fromarray(res).resize((960, 480)).save(os.path.join(work, "half.png"))
    return f"段 {s}: 底板 -> {d}/plate.jpg（取第 {mid} 帧）"


if __name__ == "__main__":
    segs = [int(a) for a in sys.argv[1:] if a.isdigit()] or SEGS
    reuse = "--reuse" in sys.argv
    with ThreadPoolExecutor(3) as ex:
        for r in ex.map(lambda s: one(s, reuse), segs):
            print(r, flush=True)
# 段 6（软星商标）、8（灵儿特写）原版是纯黑底，AI 会给黑底添上宫殿城墙：这两段底板直接用纯黑（2026-12-11 一次性生成，见 HANDOFF）。
