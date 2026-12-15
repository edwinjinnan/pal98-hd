#!/usr/bin/env python3
"""调中转站补画地图上「高清画面里露出原版像素 / 填充处纯黑」的地方（2026-12-14，用户：需要画图就调用中转站，
绝不能让视觉上有重大瑕疵、不能让人在原版可走的地方卡住）。
要补的像素 = tools/map_tilecheck.py 蒙版里的 ORIG（原版像素露出）+ BLACKFILL（填充地块处纯黑）。
做法（每张图，窗口按行列顺序，后画的窗口能看到先画的结果）：
  1. 窗口 360×240 原版像素（AI 画布 1536×1024），重叠 48；窗口里要补的 < 64 原版像素跳过（单块地块约 256 像素，按比例门槛会漏）。
  2. 送 AI 的图：已有高清处用高清，要补处用原版最近邻放大、按「原版→高清」每通道均值 / 标准差对齐换成高清色调（给 AI 看布局）；蒙版只开要补处（外扩 3 原版像素）；
     第二张参考图是这一片原版（最近邻放大）。提示：只画蒙版里，照原版布局（路、水、墙、树的位置不动），接上周围画风。
  3. AI 结果缩回窗口高清尺寸，泊松融合（seamlessClone）后只写蒙版内（羽化 3 高清像素），透明度写满。原块先备份到 work/fill_holes/<图>/。
  每个窗口的送图 / 结果存 work/fill_holes/<图>/w<x>_<y>/，--reuse 时已有 ai.png 不再调用。
用法：fill_holes.py <地图号>... [--mask 目录（默认 work/pixcheck/p1）] [--dry] [--reuse] [--jobs 6]
环境变量：FILL_MODE=clean 收尾模式（tools/fill_cleanup.py 的接缝 / 多余物件蒙版，提示词要求两侧接上、空地不加东西，窗口存 cleanw…）"""
import io
import os
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes  # noqa: E402
from palmap import render  # noqa: E402

S, C = 4, 512
H1, W1 = 128 * 16 + 8, 64 * 32 + 16
WW, WH, OV = 360, 240, 48
CW, CH = 1536, 1024
PACK = os.path.join(ROOT, "pack", "hd2d")
PROMPT = ("Image 1 is part of a hand-painted HD-2D map (isometric fantasy RPG, Octopath Traveler style) with some areas still "
          "showing a blurry low-detail colour guide. Repaint ONLY the masked area in full HD detail so it continues the surrounding "
          "HD painting seamlessly (same style, colours, brightness, lighting, texture scale) - take the colours from the HD painting "
          "around it, not from image 2. Image 2 is the original low-resolution version of exactly the "
          "same area: follow its layout exactly - every path, water edge, wall, cliff, tree and object stays at the same position, "
          "size and shape, so walkable ground stays clearly walkable. Do not add new objects, characters or text. "
          "Keep everything outside the mask unchanged.")
PROMPT_CLEAN = ("Image 1 is part of a hand-painted HD-2D map (isometric fantasy RPG, Octopath Traveler style). The masked strips "
                "cross visible seams where two separately painted parts meet, or cover small objects that should not be there. "
                "Repaint ONLY the masked area so the painting on both sides continues through it seamlessly: same style, colours, "
                "brightness, texture scale, and any trees, paths or edges crossing the strip continue naturally. Image 2 is the original "
                "low-resolution version of exactly the same area: follow its layout. Where image 2 shows plain open ground, paint plain "
                "open ground only - no bushes, rocks, flowers, props or any other objects. No characters or text. "
                "Keep everything outside the mask unchanged.")


def windows(mask):
    ys, xs = np.where(mask)
    if not len(ys):
        return []
    out = []
    for y0 in range(max(0, ys.min() - 8), ys.max() + 1, WH - OV):
        for x0 in range(max(0, xs.min() - 8), xs.max() + 1, WW - OV):
            x0c, y0c = min(x0, W1 - WW), min(y0, H1 - WH)
            sub = mask[y0c:y0c + WH, x0c:x0c + WW]
            if sub.sum() >= 64 and (x0c, y0c) not in out:
                out.append((x0c, y0c))
    return out


def load_hd(mdir, X0, Y0, X1, Y1):
    hd = np.zeros((Y1 - Y0, X1 - X0, 4), np.uint8)
    for cy in range(Y0 // C, (Y1 - 1) // C + 1):
        for cx in range(X0 // C, (X1 - 1) // C + 1):
            p = os.path.join(mdir, f"{cx}_{cy}.png")
            if not os.path.exists(p):
                continue
            b = np.asarray(Image.open(p).convert("RGBA"))
            bx0, by0 = max(X0, cx * C), max(Y0, cy * C)
            bx1, by1 = min(X1, (cx + 1) * C), min(Y1, (cy + 1) * C)
            hd[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0] = b[by0 - cy * C:by1 - cy * C, bx0 - cx * C:bx1 - cx * C]
    return hd


def save_hd(m, mdir, X0, Y0, out, wmask):
    for cy in range(Y0 // C, (Y0 + out.shape[0] - 1) // C + 1):
        for cx in range(X0 // C, (X0 + out.shape[1] - 1) // C + 1):
            bx0, by0 = max(X0, cx * C), max(Y0, cy * C)
            bx1, by1 = min(X0 + out.shape[1], (cx + 1) * C), min(Y0 + out.shape[0], (cy + 1) * C)
            sub = wmask[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]
            if not (sub > 0).any():
                continue
            p = os.path.join(mdir, f"{cx}_{cy}.png")
            bk = os.path.join(ROOT, "work", "fill_holes", f"{m:04d}", "orig", f"{cx}_{cy}.png")
            if os.path.exists(p) and not os.path.exists(bk):
                os.makedirs(os.path.dirname(bk), exist_ok=True)
                shutil.copy2(p, bk)
            blk = np.asarray(Image.open(p).convert("RGBA")).copy() if os.path.exists(p) else np.zeros((C, C, 4), np.uint8)
            dst = blk[by0 - cy * C:by1 - cy * C, bx0 - cx * C:bx1 - cx * C]
            new = out[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0].astype(np.float32)
            w = sub[..., None]
            dst[..., :3] = (dst[..., :3] * (1 - w) + new * w).astype(np.uint8)
            dst[..., 3] = np.maximum(dst[..., 3], (sub >= 0.5) * 255).astype(np.uint8)
            Image.fromarray(blk, "RGBA").save(p)


def color_fit(orig, hd, sel):
    """原版颜色 → 高清颜色：每个通道按均值、标准差对齐（只挪色调、保留原版的纹理起伏）。用 sel 处两边都有的像素算。
    不用最小二乘仿射：AI 画的纹理和原版点阵不相关，拟合会把起伏压平，AI 照着一片平色画出没纹理的平涂（2026-12-14 试画）。"""
    if sel.sum() < 2000:
        return None
    o = orig[sel].astype(np.float32)
    h = hd[sel].astype(np.float32)
    return o.mean(0), o.std(0) + 1.0, h.mean(0), h.std(0) + 1.0


def color_apply(M, img):
    om, os_, hm, hs = M
    return np.clip((img.astype(np.float32) - om) / os_ * hs + hm, 0, 255).astype(np.uint8)


def poisson(ai, dst, mask):
    """AI 结果的蒙版部分按泊松融合贴进 dst（边界颜色、明暗跟周围接上）。"""
    pad = 8
    sp = cv2.copyMakeBorder(ai, pad, pad, pad, pad, cv2.BORDER_REFLECT)
    dp = cv2.copyMakeBorder(dst, pad, pad, pad, pad, cv2.BORDER_REFLECT)
    mp = cv2.copyMakeBorder((mask * 255).astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    x, y, w, h = cv2.boundingRect(mp)
    try:
        res = cv2.seamlessClone(sp, dp, mp, (x + w // 2, y + h // 2), cv2.NORMAL_CLONE)
    except cv2.error:
        return ai
    return res[pad:-pad, pad:-pad]


def run_map(m, maskdir, dry, reuse):
    from imgapi import edit
    pal = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())[0]
    o = render(m, pal)
    rgb1 = o[..., :3].copy()
    rgb1[o[..., 3] == 0] = 0
    kind = np.asarray(Image.open(os.path.join(maskdir, f"{m:04d}.png")))
    need = (kind == 2) if os.environ.get("FILL_ONLY_ORIG") == "1" else ((kind == 1) | (kind == 2))   # FILL_ONLY_ORIG=1：只补露出原版处
    wins = windows(need)
    if dry:
        return m, len(wins), int(need.sum()), []
    mdir = os.path.join(PACK, "map", f"{m:04d}")
    log = []
    done = np.zeros_like(need)
    # 全图颜色映射（原版 → 高清）：窗口里样本不够时用它。要补处的原版先换成高清的色调再给 AI 看布局，
    # 否则 AI 照原版的颜色画（2026-12-14 试画地图 1：补出来的草地是原版的暗橄榄绿，和周围亮绿高清一条直缝）
    hd1 = np.zeros((H1, W1, 4), np.float32)
    for f in os.listdir(mdir):
        if f.endswith(".png") and f.count(".") == 1 and "_" in f:
            cx, cy = map(int, f[:-4].split("_"))
            a_ = np.asarray(Image.open(os.path.join(mdir, f)).convert("RGBA")).astype(np.float32).reshape(C // S, S, C // S, S, 4).mean((1, 3))
            y0_, x0_ = cy * (C // S), cx * (C // S)
            hh, ww = min(C // S, H1 - y0_), min(C // S, W1 - x0_)
            if hh > 0 and ww > 0:
                hd1[y0_:y0_ + hh, x0_:x0_ + ww] = a_[:hh, :ww]
    Mmap = color_fit(rgb1, hd1[..., :3].astype(np.uint8), (kind == 0) & (hd1[..., 3] >= 250) & (rgb1.max(-1) > 20))
    for x0, y0 in wins[:int(os.environ.get("FILL_MAX_WIN", len(wins)))]:   # FILL_MAX_WIN：试画前几个窗口
        sub = need[y0:y0 + WH, x0:x0 + WW] & ~done[y0:y0 + WH, x0:x0 + WW]
        if sub.sum() < 64:
            continue
        wd = os.path.join(ROOT, "work", "fill_holes", f"{m:04d}", (os.environ.get("FILL_MODE", "") + "w") + f"{x0}_{y0}")   # 收尾模式窗口另存 cleanw…
        os.makedirs(wd, exist_ok=True)
        X0, Y0 = x0 * S, y0 * S
        hd = load_hd(mdir, X0, Y0, X0 + WW * S, Y0 + WH * S)
        o4 = np.repeat(np.repeat(rgb1[y0:y0 + WH, x0:x0 + WW], S, 0), S, 1)
        grow = cv2.dilate(sub.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
        g4 = np.repeat(np.repeat(grow, S, 0), S, 1)
        hd1w = hd1[y0:y0 + WH, x0:x0 + WW]
        Mw = color_fit(rgb1[y0:y0 + WH, x0:x0 + WW], hd1w[..., :3].astype(np.uint8),
                       (kind[y0:y0 + WH, x0:x0 + WW] == 0) & (hd1w[..., 3] >= 250) & (rgb1[y0:y0 + WH, x0:x0 + WW].max(-1) > 20))
        M = Mw if Mw is not None else Mmap
        o4c = color_apply(M, o4) if M is not None else o4
        base = np.where((hd[..., 3:] >= 128) & ~g4[..., None], hd[..., :3], o4c)
        canvas = Image.fromarray(base.astype(np.uint8)).resize((CW, CH), Image.LANCZOS)
        ref = Image.fromarray(o4.astype(np.uint8)).resize((CW, CH), Image.NEAREST)
        ma = np.zeros((CH, CW, 4), np.uint8)
        ma[..., 3] = 255
        ma[np.asarray(Image.fromarray(grow.astype(np.uint8) * 255).resize((CW, CH), Image.NEAREST)) > 0, 3] = 0
        canvas.save(os.path.join(wd, "to_ai.png"))
        ref.save(os.path.join(wd, "ref.png"))
        Image.fromarray(ma).save(os.path.join(wd, "mask.png"))
        ai_path = os.path.join(wd, "ai.png")
        if not (reuse and os.path.exists(ai_path)):
            b1, b2, b3 = io.BytesIO(), io.BytesIO(), io.BytesIO()
            canvas.save(b1, "PNG"); ref.save(b2, "PNG"); Image.fromarray(ma).save(b3, "PNG")
            try:
                img = edit(b1.getvalue(), PROMPT_CLEAN if os.environ.get("FILL_MODE") == "clean" else PROMPT,
                           f"{CW}x{CH}", refs=(b2.getvalue(),), mask=b3.getvalue())
                open(ai_path, "wb").write(img)   # 先拿到图再开文件：先开文件会在失败时留下 0 字节 ai.png，--reuse 会误当已画
            except (Exception, SystemExit) as e:   # imgapi 连续失败抛 SystemExit（2026-12-14 中转站 500 时整个进程退出）
                log.append(f"w{x0}_{y0} AI 失败：{str(e)[:120]}")
                continue
        ai = np.asarray(Image.open(ai_path).convert("RGB").resize((WW * S, WH * S), Image.LANCZOS))
        # 泊松的边界值：蒙版碰到窗口边线时，边线外是「原版放大图」(base 在 g4 里取 o4c)，会把整块拉成原版的暗色、
        # 边线处一条直缝（2026-12-14 地图 81 灌木矩形被窗口 0/312 切开：左块发暗、右边一条暗竖带）。
        # 窗口边线 4 高清像素内的蒙版处改用 AI 自己的颜色当边界，由相邻窗口再接上它。
        edge = np.zeros(g4.shape, bool)
        edge[:4], edge[-4:], edge[:, :4], edge[:, -4:] = True, True, True, True
        ai = poisson(ai, np.where((g4 & edge)[..., None], ai, base).astype(np.uint8), g4)
        # 写回权重：要补处 1，往已有高清里羽化 3 高清像素（颜色已经泊松融合过）
        w = cv2.GaussianBlur(g4.astype(np.float32), (0, 0), 1.5)
        w = np.where(g4, 1.0, np.clip(w * 2, 0, 1)).astype(np.float32)
        save_hd(m, mdir, X0, Y0, ai, w)
        done[y0:y0 + WH, x0:x0 + WW] |= grow
        log.append(f"w{x0}_{y0} 补 {int(sub.sum())} 像素")
    return m, len(wins), int(need.sum()), log


def main():
    a = sys.argv[1:]
    maskdir = a[a.index("--mask") + 1] if "--mask" in a else os.path.join(ROOT, "work", "pixcheck", "p1")
    jobs = int(a[a.index("--jobs") + 1]) if "--jobs" in a else 6
    dry, reuse = "--dry" in a, "--reuse" in a
    skip = {a[a.index(k) + 1] for k in ("--mask", "--jobs") if k in a}
    maps = [int(v) for v in a if v.isdigit() and v not in skip]
    tw = 0
    with ProcessPoolExecutor(jobs) as ex:
        for m, nw, npx, log in ex.map(run_map, maps, [maskdir] * len(maps), [dry] * len(maps), [reuse] * len(maps)):
            tw += nw
            print(f"地图 {m}: 要补 {npx} 原版像素，窗口 {nw}" + ("" if dry else "；" + "；".join(log[-3:]) + f"（共 {len(log)} 条）"), flush=True)
    print(f"{'试算' if dry else '完成'}：{len(maps)} 张，窗口 {tw}")


if __name__ == "__main__":
    main()
