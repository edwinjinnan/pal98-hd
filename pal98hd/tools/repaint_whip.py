#!/usr/bin/env python3
"""带细长鞭子 / 剑光弧线的敌人（abc 63 长鞭苗女、82 林月如、127 林天南）：AI 三轮都没过质量门，原因是 1–2 像素的细线
（鞭子、剑光弧）AI 画丢或画歪，轮廓对不上。这里把细线和身体分开：
  - 身体 = 不透明区做开运算（去掉 ≤2 像素宽的线）再按原轮廓长回来；细线 = 其余；
  - 身体单独送 AI（每帧一次，单个精灵，品红或绿底），色键抠出；
  - 细线用 smooth_fx 平滑放大，盖在身体上面（鞭子在身前）。
每帧检查 AI 前景盖住原版身体的比例（≥0.75 才用），整套有一帧不过就整套不写（同套高低清混着会闪）。
用法：repaint_whip.py <abc 套号> <工作目录> [--reuse]"""
import io
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from imgapi import edit  # noqa: E402
from keymatte import key_matte  # noqa: E402
from palfmt import read_palettes, rle_decode, rle_key, sprite_frames  # noqa: E402
from smooth_fx import smooth  # noqa: E402

S = 4
PAL, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())
KEYS = {"magenta": (255, 0, 255), "green": (0, 255, 0)}
WHO = {
    63: ("magenta", "a young Miao tribe woman warrior with a red headscarf and red-trimmed beige-khaki tunic and loose "
                    "trousers, cloth shoes, in a fighting pose (her long whip has been removed from this image; keep her "
                    "hands as they are, holding only the short whip handle if visible)"),
    82: ("green", "a young Chinese swordswoman (enemy in a duel): long black hair tied up with long strands, a white "
                  "blouse with purple-blue sleeves and trousers trims, purple shoes, in a dynamic whip-fighting pose "
                  "(her long red whip has been removed from this image; keep her hands as they are)"),
    127: ("magenta", "a stern middle-aged Chinese martial arts master with a black beard and a top-knot, a white robe "
                     "and trousers with a long brown-orange front apron panel, a red-gold belt, dark boots, holding a "
                     "straight sword (thin sword-light trails have been removed from this image)"),
}
PROMPT = ("This is one character sprite from a 1990s 2D isometric Chinese fantasy RPG battle, seen from the front-right "
          "at a slight top-down angle, on a flat {bg} background: {who}. Redraw it as high-resolution, modern, richly "
          "detailed hand-painted 2D game character art, like a premium remastered edition: clean anatomy, detailed "
          "face and hair, fabric folds, soft shading, crisp clean edges. Keep EXACTLY the same position, size, "
          "silhouette, pose, facing direction, proportions, outfit and colour scheme, including the small dark shadow "
          "on the ground. Exactly one person with two arms and two legs. Do not add any whip, rope, ribbon or effect "
          "lines. Keep the background pure flat {bg} {hex}.")


# 细线还要满足颜色：只有鞭子 / 剑光这类颜色才算线，细胳膊（肤色）、发丝（黑）仍算身体交给 AI 画
LINE_COLOR = {
    82: lambda c: (c[..., 1] < 90) & (c[..., 0] > c[..., 1] + 40) & (c[..., 2] < 90),      # 暗红鞭子
    63: lambda c: (c.mean(-1) > 60) & (c[..., 0] - c[..., 2] > 25),                         # 长鞭（浅土黄、深褐相间）
    127: lambda c: (c.mean(-1) > 85),                                                       # 剑身（含金色护手）、剑光弧、火花：细而亮的都算
}


OPEN = {127: 5}   # 细线宽度门槛（开运算核）：林天南的剑带反光有 3–4 像素宽


def split(idx, n=None):
    m = idx >= 0
    k = OPEN.get(n, 3)
    op = ndimage.binary_opening(m, np.ones((k, k)))
    body = ndimage.binary_dilation(op, iterations=2) & m
    if n in LINE_COLOR:
        col = np.zeros(idx.shape + (3,), np.int32)
        col[m] = PAL[idx[m]]
        thin = m & ~body
        line = thin & LINE_COLOR[n](col)
        body = m & ~line
    # 只留大块（去掉开运算后残留的小点）
    lab, nlab = ndimage.label(body)
    keep = np.zeros_like(body)
    for i in range(1, nlab + 1):
        if (lab == i).sum() >= 30:
            keep |= lab == i
    if n is not None and n in LINE_COLOR:
        # 颜色模式：只有鞭子 / 剑光颜色的才当线画；其余零碎小块（发丝尖、散点）直接丢掉，交给 AI 的身体
        return keep, line & ~keep
    return keep, m & ~keep


def do_frame(n, i, f, wd, reuse):
    idx = rle_decode(f)
    key = rle_key(f)
    body, lines = split(idx)
    kname, who = WHO[n]
    K = KEYS[kname]
    h, w = idx.shape
    spr = np.zeros((h, w, 3), np.uint8)
    spr[:] = K
    spr[body] = PAL[idx[body]]
    k = min(1024 / w, 1024 / h) * 0.8
    bw, bh = int(w * k), int(h * k)
    ox, oy = (1024 - bw) // 2, (1024 - bh) // 2
    canvas = Image.new("RGB", (1024, 1024), K)
    canvas.paste(Image.fromarray(spr).resize((bw, bh), Image.NEAREST), (ox, oy))
    ai_path = os.path.join(wd, f"{i:02d}_ai.png")
    if not (reuse and os.path.exists(ai_path)):
        b = io.BytesIO()
        canvas.save(b, "PNG")
        canvas.save(os.path.join(wd, f"{i:02d}_in.png"))
        prompt = PROMPT.format(bg=kname, who=who, hex="#FF00FF" if kname == "magenta" else "#00FF00")
        open(ai_path, "wb").write(edit(b.getvalue(), prompt, "1024x1024"))
    ai = Image.open(ai_path).convert("RGB").resize((1024, 1024), Image.LANCZOS).crop((ox, oy, ox + bw, oy + bh))
    ai = np.asarray(ai.resize((w * S, h * S), Image.LANCZOS)).astype(np.float32)
    core = cv2.resize(body.astype(np.uint8), (w * S, h * S), interpolation=cv2.INTER_NEAREST) > 0
    # 对位：AI 常把人整体挪几像素、缩放几个百分点。在原版尺度上搜缩放 + 平移，让 AI 前景和原版身体重合最多
    dist = np.linalg.norm(ai - np.array(K, np.float32), axis=-1)
    fg_raw = dist > 120
    # 先用外接框直接定缩放和平移（AI 常把人画大很多），再在附近小范围细调
    lab, nl = ndimage.label(fg_raw)
    if nl:
        big = lab == (np.argmax(np.bincount(lab.ravel())[1:]) + 1)
    else:
        big = fg_raw
    ys, xs = np.nonzero(big)
    by, bx = np.nonzero(body)
    sc0 = ((by.max() - by.min() + 1) * S) / max(ys.max() - ys.min() + 1, 1)
    small = big
    best = (-1, 1.0, 0.0, 0.0)
    for sc in sc0 * np.arange(0.92, 1.081, 0.02):
        # AI 图（高清尺寸）以外接框中心对到原版身体外接框中心
        tx = (bx.min() + bx.max() + 1) / 2 * S - (xs.min() + xs.max() + 1) / 2 * sc
        ty = (by.min() + by.max() + 1) / 2 * S - (ys.min() + ys.max() + 1) / 2 * sc
        for dy in range(-3 * S, 3 * S + 1, S // 2):
            for dx in range(-3 * S, 3 * S + 1, S // 2):
                M0 = np.float32([[sc, 0, tx + dx], [0, sc, ty + dy]])
                warped = cv2.warpAffine(small.astype(np.uint8), M0, (w * S, h * S), flags=cv2.INTER_NEAREST) > 0
                iou = (warped & core).sum() / max((warped | core).sum(), 1)
                if iou > best[0]:
                    best = (iou, sc, tx + dx, ty + dy)
    iou, sc, dx, dy = best
    M = np.float32([[sc, 0, dx], [0, sc, dy]])
    ai = cv2.warpAffine(ai, M, (w * S, h * S), flags=cv2.INTER_LINEAR, borderValue=tuple(float(v) for v in K))
    dist = np.linalg.norm(ai - np.array(K, np.float32), axis=-1)
    zone = cv2.dilate(core.astype(np.uint8), np.ones((2 * S + 1, 2 * S + 1), np.uint8)) > 0
    fg = (dist > 120) & zone
    recall = (fg & core).sum() / max(core.sum(), 1)
    alpha, col = key_matte(ai, K, fg, band=3)
    alpha = alpha * zone
    # 原版身体里 AI 没画到的地方：用最近的 AI 前景颜色补满（不留洞）
    hole = core & (alpha < 0.5)
    if hole.any() and fg.any():
        _, (iy, ix) = ndimage.distance_transform_edt(~fg, return_indices=True)
        col[hole] = col[iy[hole], ix[hole]]
        alpha[hole] = 1.0
    out = np.zeros((h * S, w * S, 4), np.float32)
    out[..., :3] = col
    out[..., 3] = alpha
    if lines.any():
        li = idx.copy()
        li[~lines] = -1
        L = smooth(li).astype(np.float32)
        la = L[..., 3:] / 255.0
        out[..., :3] = out[..., :3] * (1 - la) + L[..., :3] * la
        out[..., 3] = out[..., 3] + la[..., 0] * (1 - out[..., 3])
    rgba = np.dstack([np.clip(out[..., :3], 0, 255), np.clip(out[..., 3] * 255, 0, 255)]).astype(np.uint8)
    print(f"  帧 {i} 对位：缩放 {sc:.2f} 平移 ({dx:.0f},{dy:.0f}) 高清像素，IoU {iou:.2f}")
    return i, key, rgba, recall, int(body.sum()), int(lines.sum())


def main():
    n = int(sys.argv[1])
    wd = sys.argv[2]
    reuse = "--reuse" in sys.argv
    os.makedirs(wd, exist_ok=True)
    fr = sprite_frames(open(os.path.join(ROOT, "dump", "abc", f"{n:04d}.bin"), "rb").read())
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(lambda t: do_frame(n, t[0], t[1], wd, reuse), enumerate(fr)))
    ok = True
    for i, key, rgba, rec, nb, nl in res:
        Image.fromarray(rgba).save(os.path.join(wd, f"{i:02d}_hd.png"))
        print(f"abc:{n} 帧 {i}: 身体 {nb} 像素、细线 {nl} 像素，AI 覆盖身体 {rec:.2f}")
        ok &= rec >= 0.75
    if ok and "--write" in sys.argv:
        for i, key, rgba, rec, nb, nl in res:
            Image.fromarray(rgba).save(os.path.join(ROOT, "pack", "hd2d", f"{key:016x}.png"))
        print(f"abc:{n} 全部写入 pack")
    elif not ok:
        print(f"abc:{n} 有帧覆盖不足，未写入")


if __name__ == "__main__":
    main()
