#!/usr/bin/env python3
"""战斗背景扩画成宽图（2026-12-11 自适应满屏）：原高清战斗背景（320x200 原版像素 → 1280x800）放在中间，
AI 向四周续画成 480x240 原版像素（1920x960），左右各多 80、上下各多 20 原版像素，够 iPhone（左右各 57）
和 iPad 4:3（上下各 20）。中间一律保留原高清图，只用 AI 画的外圈，接缝 48 像素渐变。
输出 pack/hd2d/<指纹>_wide.png，引擎满屏时优先用它（没有就边缘延伸）。用法：outpaint_fbp.py <FBP 号...>"""
import io
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from imgapi import DEFAULT_MODEL, edit  # noqa: E402
from palfmt import fnv_key  # noqa: E402

WW, WH, MX, MY, S = 480, 240, 80, 20, 4
PROMPT = ("This is a painted HD-2D battle background of a Chinese fantasy RPG (a ground area seen from above at an "
          "oblique angle), placed in the middle of a wider canvas; the flat grey areas around it are empty. Extend the "
          "scene naturally into all the empty grey areas so the whole canvas is one continuous background: continue the "
          "ground, paths, plants, rocks, water, walls and lighting exactly in the same painting style, perspective, "
          "colours and level of detail. Keep the middle picture unchanged. No characters, no creatures, no text, no "
          "frame or border, no vignette.")


PROMPT_ART = ("This is a painted full-screen illustration from a Chinese fantasy RPG, placed in the middle of a wider "
              "canvas; the flat grey areas around it are empty. Extend the picture naturally into all the empty grey "
              "areas so the whole canvas is one continuous painting: continue the sky, landscape, water, plants and "
              "background in exactly the same painting style, colours and lighting. Keep the middle picture unchanged. "
              "Do not add any new people, creatures, text or calligraphy, no frame, no border, no vignette.")
ART = {2, 3, 4, 60, 62, 64, 66, 71, 72, 73, 74, 75, 77}
# 界面底板（菜单、状态页的木板）：只续木板本身，不要画成挂在风景前的一块板
PROMPT_UI = ("Extend this wooden board texture to fill the whole image: the grey areas become more of the same "
             "wood surface with the same grain and colour, seamless. Plain bare wood only in the grey areas: no paper, no notes, no slips, no scenery, no objects, no text.")
UI = {0, 1}
# 主菜单底图（FBP 2，葫芦和剑放在竹简上，纯黑背景）：只把被画面边缘截断的竹简续完整，背景保持纯黑，不加任何景物
PROMPT_DARK = ("This is a still-life painting on a pure black background placed in the middle of a wider canvas; the flat grey "
               "areas around it are empty. Fill the grey areas with the SAME PURE BLACK background. Only where the bamboo-slip "
               "scroll touches the edge of the middle picture, continue the scroll naturally a little so it is not cut off, with "
               "the same lighting falling off into darkness. Do not add any scenery, sky, trees, buildings, objects or text.")
DARK = {2}


def one(n):
    raw = open(os.path.join(ROOT, "dump", "fbp", f"{n:04d}.bin"), "rb").read()
    if len(raw) != 64000:
        return f"FBP {n}: 不是整幅背景，跳过"
    key = fnv_key(raw)
    src = os.path.join(ROOT, "pack", "hd2d", f"{key:016x}.png")
    out = os.path.join(ROOT, "pack", "hd2d", f"{key:016x}_wide.png")
    if not os.path.exists(src):
        return f"FBP {n}: 没有高清图，跳过"
    if os.path.exists(out) and "--redo" not in sys.argv:
        return f"FBP {n}: 已有宽图"
    hd = Image.open(src).convert("RGB").resize((320 * S, 200 * S), Image.LANCZOS)
    W, H = WW * S, WH * S
    cw, ch = 1536, 1024
    k = min(cw / W, ch / H)
    bw, bh = int(W * k), int(H * k)
    ox, oy = (cw - bw) // 2, (ch - bh) // 2
    canvas = Image.new("RGB", (cw, ch), (128, 128, 128))
    canvas.paste(hd.resize((int(320 * S * k), int(200 * S * k)), Image.LANCZOS),
                 (ox + int(MX * S * k), oy + int(MY * S * k)))
    work = os.path.join(ROOT, "work", "fbp_wide", f"{n:04d}")
    os.makedirs(work, exist_ok=True)
    canvas.save(os.path.join(work, "to_ai.png"))
    ai_path = os.path.join(work, "ai.png")
    if os.path.exists(ai_path) and os.path.getsize(ai_path) < 1000:   # 上次中断留下的空文件
        os.remove(ai_path)
    if not os.path.exists(ai_path):
        buf = io.BytesIO()
        canvas.save(buf, "PNG")
        try:
            # 蒙版锁住中间原图（不透明 = 保持），只让 AI 画四周（复查：不锁时 AI 会挪动、放大、改画中间，接缝对不上）
            mk = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            mk.paste(Image.new("RGBA", (int(320 * S * k), int(200 * S * k)), (0, 0, 0, 255)),
                     (ox + int(MX * S * k), oy + int(MY * S * k)))
            mb = io.BytesIO()
            mk.save(mb, "PNG")
            open(ai_path, "wb").write(edit(buf.getvalue(), PROMPT_DARK if n in DARK else (PROMPT_UI if n in UI else (PROMPT_ART if n in ART else PROMPT)), f"{cw}x{ch}", DEFAULT_MODEL,
                                           mask=mb.getvalue()))
        except BaseException as e:  # noqa: BLE001  imgapi 连续失败抛 SystemExit，不能让一套失败停掉整批
            return f"FBP {n}: 画图失败 {e}"
    ai = Image.open(ai_path).convert("RGB").resize((cw, ch), Image.LANCZOS).crop((ox, oy, ox + bw, oy + bh))
    big = np.asarray(ai.resize((W, H), Image.LANCZOS)).astype(np.float32)
    X0, Y0 = MX * S, MY * S
    hda = np.asarray(hd).astype(np.float32)
    # 第一版没锁中间：AI 会挪动、放大中间原图，接缝重影；加过「事后对齐 + 校色」，但锁了中间（蒙版）之后对齐反而
    # 平移出边缘缺口、补洞补成拉丝糊边（二轮复查 29 套）。现在中间由蒙版锁住，AI 图直接用，不对齐不校色
    # 蒙版不是逐像素锁死：AI 会微调中间靠边的部分、整体亮度也略偏。中间已对齐，所以按中间重叠区做颜色匹配
    # （每通道均值方差，不做位移），再用 48 像素宽带过渡（对齐了就不会出重影）
    ctr = big[Y0:Y0 + 200 * S, X0:X0 + 320 * S]
    for c in range(3):
        sa, sh = ctr[..., c].std() + 1e-3, hda[..., c].std()
        big[..., c] = (big[..., c] - ctr[..., c].mean()) * (sh / sa) + hda[..., c].mean()
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.minimum.reduce([xx - X0, X0 + 320 * S - 1 - xx, yy - Y0, Y0 + 200 * S - 1 - yy]).astype(np.float32)
    m = np.clip(d / 48.0, 0, 1)
    full = big.copy()
    full[Y0:Y0 + 200 * S, X0:X0 + 320 * S] = np.asarray(hd).astype(np.float32)
    res = big * (1 - m[..., None]) + full * m[..., None]
    Image.fromarray(res.clip(0, 255).astype(np.uint8)).save(out)
    Image.fromarray(res.clip(0, 255).astype(np.uint8)).resize((W // 2, H // 2)).save(os.path.join(work, "wide_half.png"))
    return f"FBP {n}: -> {os.path.basename(out)}"


if __name__ == "__main__":
    ns = [int(x) for x in sys.argv[1:] if x != "--redo"]
    with ThreadPoolExecutor(3) as ex:
        for r in ex.map(one, ns):
            print(r, flush=True)
