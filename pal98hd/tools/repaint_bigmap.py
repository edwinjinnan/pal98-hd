#!/usr/bin/env python3
"""大地图分块重绘：一张地图超过一次能画好的大小时，切成有重叠的块，按行列顺序逐块画。

接缝怎么处理：
1. 画下一块时，把已经画好的相邻部分（重叠区）缩小后贴进送 AI 的图里，提示 AI「这部分已画好，照它的画风
   接着画」，这样色调、光照、笔触沿着已画部分延续（外扩续画）；
2. 写回时在重叠带里找「新旧两块差别最小」的一条切割线（纹理拼接常用的最小误差切割，动态规划），
   线这边用旧块、那边用新块，线两侧只羽化几个像素——避免整条重叠带半透明叠加出重影。
每块画完同样做整体仿射对齐（tools/align.py）。结果写进 <包>/map/<地图号>/ 的整景图块（与 repaint_map.py 同格式）。

两级画法（--overview）：先把整个区域缩小画一张「总图」，定下每处画什么、什么颜色；再逐块以总图为底只加细节。
各块底子相同，重叠区内容几乎一致，切割线落在细节上看不出来（单级逐块画时两块各自发挥，接缝明显）。

用法: repaint_bigmap.py <地图号> <x0,y0,x1,y1> <包目录> <工作目录> [--tile 540,340] [--overlap 120,80] [--desc 文本] [--reuse]
"""
import argparse
import io
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from align import align, black_holes  # noqa: E402
from produce_map import fill_mask  # noqa: E402
from imgapi import DEFAULT_MODEL, edit  # noqa: E402
from palfmt import read_palettes  # noqa: E402
from palmap import render  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
CHUNK = 512

PROMPT = (
    "This is a crop of an outdoor map from a 1990s 2D isometric Chinese fantasy RPG, seen from the fixed "
    "isometric camera. {desc} Redraw it as a high-resolution, modern, richly detailed hand-painted 2D game "
    "background, like a premium remastered edition: every material with real texture, natural lighting, gentle "
    "ambient occlusion, crisp clean edges. Keep EXACTLY the same layout: every path, wall, fence, tree, rock, "
    "building and edge at the same position, size, shape and isometric angle, with the same colour scheme. "
    "Do not add, remove or move anything. No characters, no text."
)
REFINE = (
    "This is a crop of a painted background from a 2D isometric Chinese fantasy RPG remaster. {desc} Redraw it at "
    "much higher detail and sharpness: fine grass blades, leaves, soil grains, pebbles, wood grain and stone texture, "
    "crisp clean edges. Keep EVERYTHING exactly where it is with the same colours, brightness and lighting: do not "
    "change the layout, do not add, remove or move anything. No characters, no text."
)
CONTEXT = (" Some areas near the edges are ALREADY repainted in the final high-resolution style: keep those areas "
           "exactly as they are and continue the same painting style, colours and lighting seamlessly into the rest.")


def min_cut(diff, axis):
    """diff: 重叠带里新旧差 (h, w)。axis=1：找一条从上到下的竖切线；返回每行切点列号。axis=0 转置处理。"""
    d = diff if axis == 1 else diff.T
    h, w = d.shape
    cost = d.copy()
    for y in range(1, h):
        left = np.r_[np.inf, cost[y - 1, :-1]]
        right = np.r_[cost[y - 1, 1:], np.inf]
        cost[y] += np.minimum(np.minimum(left, cost[y - 1]), right)
    path = np.zeros(h, int)
    path[-1] = int(np.argmin(cost[-1]))
    for y in range(h - 2, -1, -1):
        x = path[y + 1]
        lo, hi = max(0, x - 1), min(w, x + 2)
        path[y] = lo + int(np.argmin(cost[y, lo:hi]))
    return path


def new_weight(old, new, done, S, feather=6):
    """新块的权重图：已画区里按最小误差切割分界，切线外侧（远离已画边）为 1；未画区为 1。"""
    h, w = done.shape
    wgt = np.ones((h, w), np.float32)
    if not done.any():
        return wgt
    diff = np.abs(old.astype(np.float32) - new.astype(np.float32)).mean(-1)
    diff = cv2_blur(diff)
    cols = np.where(done.all(0))[0]           # 整列都已画：左侧重叠带
    rows = np.where(done.all(1))[0]           # 整行都已画：上侧重叠带
    xs = np.arange(w)[None, :]
    ys = np.arange(h)[:, None]
    if len(cols) and cols[0] == 0:
        band = cols[-1] + 1
        cut = min_cut(diff[:, :band], 1)
        wgt = np.minimum(wgt, np.clip((xs - cut[:, None]) / feather + 0.5, 0, 1))
    if len(rows) and rows[0] == 0:
        band = rows[-1] + 1
        cut = min_cut(diff[:band, :], 0)
        wgt = np.minimum(wgt, np.clip((ys - cut[None, :]) / feather + 0.5, 0, 1))
    return np.where(done, wgt, 1.0).astype(np.float32)


def cv2_blur(x):
    import cv2
    return cv2.GaussianBlur(x, (0, 0), 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("map", type=int)
    ap.add_argument("region")
    ap.add_argument("pack")
    ap.add_argument("work")
    ap.add_argument("--tile", default="540,340")
    ap.add_argument("--overlap", default="120,80")
    ap.add_argument("--desc", default="")
    ap.add_argument("--scale", type=int, default=4)
    ap.add_argument("--palette", type=int, default=0)
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--mask", default="", help="内容掩码 PNG（区域大小，白 = 有内容）；内容少于 5%% 的块跳过不画")
    ap.add_argument("--overview", action="store_true", help="两级画法：先画总图，再以总图为底逐块加细节")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    a = ap.parse_args()
    S = a.scale
    rx0, ry0, rx1, ry1 = map(int, a.region.split(","))
    TW, TH = map(int, a.tile.split(","))
    OW, OH = map(int, a.overlap.split(","))
    os.makedirs(a.work, exist_ok=True)
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", f"{a.palette:04d}.bin"), "rb").read())

    W, H = rx1 - rx0, ry1 - ry0
    orig = render(a.map, pal, crop=(rx0, ry0, rx1, ry1))
    rgb1 = orig[..., :3].copy()
    rgb1[orig[..., 3] == 0] = 0
    base4 = None
    if a.overview:
        # 总图：整个区域一次画（AI 画布 1536x1024），对齐后放大到 S 倍做各块底子
        # 画布比例跟着区域走：近方形的整图塞进 1536x1024，两侧各留一大条黑边，AI 会把黑边也画满、整幅重新构图，
        # 总图整体放大、挪位（2026-12-11 地图 1 放大 4%、偏 50 原版像素，22 张图同病）
        r0 = W / H
        cw0, ch0 = (1024, 1024) if 0.8 < r0 < 1.25 else ((1536, 1024) if r0 >= 1.25 else (1024, 1536))
        k0 = min(cw0 / W, ch0 / H)
        bw0, bh0 = int(W * k0), int(H * k0)
        ox0, oy0 = (cw0 - bw0) // 2, (ch0 - bh0) // 2
        ov_path = os.path.join(a.work, "overview.png")
        if not (a.reuse and os.path.exists(ov_path)):
            cv = Image.new("RGB", (cw0, ch0), (0, 0, 0))
            cv.paste(Image.fromarray(rgb1).resize((bw0, bh0), Image.NEAREST), (ox0, oy0))
            buf = io.BytesIO()
            cv.save(buf, "PNG")
            open(ov_path, "wb").write(edit(buf.getvalue(), PROMPT.format(desc=a.desc), f"{cw0}x{ch0}", a.model))
        ovf = Image.open(ov_path).convert("RGB").resize((cw0, ch0), Image.LANCZOS)
        ov = ovf.crop((ox0, oy0, ox0 + bw0, oy0 + bh0)).resize((W * S, H * S), Image.LANCZOS)
        fx, fy = W * S / bw0, H * S / bh0       # 在整张画布上位移，挪空的边取画布上真画的内容（见 align.py full）
        ovc = np.asarray(ovf.resize((round(cw0 * fx), round(ch0 * fy)), Image.LANCZOS))
        legacy = os.environ.get("REALIGN_LEGACY") == "1"   # 只复算旧方法输出（见 repaint_map.py）
        base4, orep = align(np.repeat(np.repeat(rgb1, S, 0), S, 1), np.asarray(ov), flow=False, full=None)  # 两级大区域不做空处填黑：总图边带一改会经低频锁定、接缝选线扩散到整块（地图 3 实测 19% 像素变）
        # 总图再按原版布局校正一次（整体仿射 + 平滑局部场，tools/map_rewarp.fit）：align 只做整体仿射，
        # 总图放大加局部挪位时它对不回来，而后面各块都以总图为底，总图一歪全图跟着歪
        from map_rewarp import apply_hd, fit
        import cv2
        hd1 = cv2.resize(base4, (W, H), interpolation=cv2.INTER_AREA)
        A_, F_, b_, a1_, a2_, n_ = fit(rgb1, orig[..., 3], hd1)
        b_ = 99.0 if b_ is None else b_       # map_rewarp.grid_score 匹配不上返回 None（未知，2026-12-12 起）
        if min(a1_, a2_) < b_ - 0.3:
            base4 = apply_hd(base4, A_, F_, S)
        print(f"  总图按原版校正：逐格残差 {b_:.2f} → {min(a1_, a2_):.2f}（{'采用' if min(a1_, a2_) < b_ - 0.3 else '不用'}；"
              f"缩放 {A_[0,0]:.3f},{A_[1,1]:.3f} 平移 {A_[0,2]:.1f},{A_[1,2]:.1f}）", file=sys.stderr)
        Image.fromarray(base4).save(os.path.join(a.work, "overview_x4.png"))
        print(f"  总图 轮廓误差 {orep['before']:.2f}→{orep['after_affine']:.2f}", file=sys.stderr)
    hd = np.zeros((H * S, W * S, 3), np.float32)
    wsum = np.zeros((H * S, W * S), np.float32)          # 已写入的权重（0 = 未画）

    xs = list(range(0, max(1, W - OW), TW - OW))
    ys = list(range(0, max(1, H - OH), TH - OH))
    report = []
    cw, ch = 1536, 1024
    cmask = np.asarray(Image.open(a.mask).convert("L")) > 127 if a.mask else None
    for ty in ys:
        for tx in xs:
            x0, y0 = tx, ty
            x1, y1 = min(W, x0 + TW), min(H, y0 + TH)
            if cmask is not None and cmask[y0:y1, x0:x1].mean() < 0.05:
                continue
            w, h = x1 - x0, y1 - y0
            tag = f"{x0 + rx0}_{y0 + ry0}"
            k = min(cw / w, ch / h)
            bw, bh = int(w * k), int(h * k)
            ox, oy = (cw - bw) // 2, (ch - bh) // 2

            # 送 AI 的图：两级画法用总图；否则原图放大，已画部分（权重>0）用高清结果缩小后覆盖
            done = wsum[y0 * S:y1 * S, x0 * S:x1 * S] > 0
            if base4 is not None:
                base = Image.fromarray(base4[y0 * S:y1 * S, x0 * S:x1 * S]).resize((bw, bh), Image.LANCZOS)
                has_ctx = False
            else:
                base = Image.fromarray(rgb1[y0:y1, x0:x1]).resize((bw, bh), Image.NEAREST)
                has_ctx = bool(done.any())
            if has_ctx:
                prev = Image.fromarray(np.clip(hd[y0 * S:y1 * S, x0 * S:x1 * S] /
                                               np.maximum(wsum[y0 * S:y1 * S, x0 * S:x1 * S], 1e-6)[..., None],
                                               0, 255).astype(np.uint8)).resize((bw, bh), Image.LANCZOS)
                mask = Image.fromarray((done * 255).astype(np.uint8)).resize((bw, bh), Image.NEAREST)
                base.paste(prev, (0, 0), mask)
            canvas = Image.new("RGB", (cw, ch), (0, 0, 0))
            canvas.paste(base, (ox, oy))
            ai_path = os.path.join(a.work, f"ai_{tag}.png")
            ok_img = False
            if a.reuse and os.path.exists(ai_path):
                try:
                    Image.open(ai_path).verify()
                    ok_img = True
                except Exception:      # 上次中断时没写完的图，重画
                    ok_img = False
            if not ok_img:
                buf = io.BytesIO()
                canvas.save(buf, "PNG")
                canvas.save(os.path.join(a.work, f"in_{tag}.png"))
                prompt = (REFINE if base4 is not None else PROMPT).format(desc=a.desc) + (CONTEXT if has_ctx else "")
                open(ai_path, "wb").write(edit(buf.getvalue(), prompt, f"{cw}x{ch}", a.model))
            aif = Image.open(ai_path).convert("RGB").resize((cw, ch), Image.LANCZOS)
            ai = aif.crop((ox, oy, ox + bw, oy + bh)).resize((w * S, h * S), Image.LANCZOS)
            # 各块对齐到原版布局（不是对齐到总图：总图哪怕只偏一点，对齐到它就把偏差带进每一块）
            ref = np.repeat(np.repeat(rgb1[y0:y1, x0:x1], S, 0), S, 1)
            fx, fy = w * S / bw, h * S / bh
            aic = np.asarray(aif.resize((round(cw * fx), round(ch * fy)), Image.LANCZOS))
            got, arep = align(ref, np.asarray(ai), flow=False, full=None)
            if base4 is not None:
                # 低频锁到总图：颜色与明暗取总图、细节取本块——各块在接缝两侧整体色调完全连续
                import cv2
                g = got.astype(np.float32)
                b = base4[y0 * S:y1 * S, x0 * S:x1 * S].astype(np.float32)
                got = np.clip(cv2.GaussianBlur(b, (0, 0), 12) + g - cv2.GaussianBlur(g, (0, 0), 12), 0, 255)

            # 写回：重叠带里按最小误差切割线分界
            region = hd[y0 * S:y1 * S, x0 * S:x1 * S]
            wold = wsum[y0 * S:y1 * S, x0 * S:x1 * S]
            cur = np.where(wold[..., None] > 0, region / np.maximum(wold, 1e-6)[..., None], 0)
            wnew = new_weight(cur, got, wold > 0, S)
            mix = np.where(wold[..., None] > 0, cur * (1 - wnew[..., None]) + got * wnew[..., None], got)
            hd[y0 * S:y1 * S, x0 * S:x1 * S] = mix
            wsum[y0 * S:y1 * S, x0 * S:x1 * S] = 1
            report.append({"tile": tag, "context": has_ctx, "align": round(arep["before"], 2),
                           "aligned": round(min(arep["after_affine"], arep.get("after_flow", 99)), 2)})
            print(f"  块 {tag}: 续画={has_ctx} 轮廓误差 {report[-1]['align']}→{report[-1]['aligned']}", file=sys.stderr)

    out = np.clip(hd, 0, 255).astype(np.uint8)
    if os.environ.get("REALIGN_LEGACY") == "1":
        Image.fromarray(out).save(os.path.join(a.work, f"hd_x{S}.png"))
        print(f"地图 {a.map} 区域 {a.region}: 旧方法输出已复算")
        return
    # 重跑时只替换「仍归本区域」的像素（整景图块里和上次本区域输出逐像素相同处），同 repaint_map.py
    old_path = os.path.join(a.work, f"hd_x{S}.png")
    old = np.asarray(Image.open(old_path).convert("RGB")) if os.path.exists(old_path) else None
    if old is not None and old.shape != out.shape:
        old = None
    Image.fromarray(out).save(old_path)
    mdir = os.path.join(a.pack, "map", f"{a.map:04d}")
    os.makedirs(mdir, exist_ok=True)
    painted = wsum > 0
    holes = black_holes(out, rgb1, S, fill_mask(a.map, (rx0, ry0, rx1, ry1)))
    X0, Y0 = rx0 * S, ry0 * S
    X1, Y1 = X0 + W * S, Y0 + H * S
    n = 0
    for cy in range(Y0 // CHUNK, (Y1 - 1) // CHUNK + 1):
        for cx in range(X0 // CHUNK, (X1 - 1) // CHUNK + 1):
            path = os.path.join(mdir, f"{cx}_{cy}.png")
            blk = np.asarray(Image.open(path).convert("RGBA")).copy() if os.path.exists(path) \
                else np.zeros((CHUNK, CHUNK, 4), np.uint8)
            bx0, by0 = max(X0, cx * CHUNK), max(Y0, cy * CHUNK)
            bx1, by1 = min(X1, (cx + 1) * CHUNK), min(Y1, (cy + 1) * CHUNK)
            dst = blk[by0 - cy * CHUNK:by1 - cy * CHUNK, bx0 - cx * CHUNK:bx1 - cx * CHUNK]
            new = out[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]
            own = np.ones(new.shape[:2], bool) if old is None else \
                (dst[..., :3] == old[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]).all(-1) & (dst[..., 3] == 255)
            # 只写画过的地方（wsum > 0）；画了但纯黑、原版这里看得见的也不写成不透明（2026-12-14：跳过的块原来整片写成不透明黑）
            own &= painted[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]
            hole = holes[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]
            dst[own & ~hole, :3] = new[own & ~hole]
            dst[own & ~hole, 3] = 255
            dst[own & hole, 3] = 0
            Image.fromarray(blk, "RGBA").save(path)
            n += 1
    json.dump(report, open(os.path.join(a.work, "report.json"), "w"), ensure_ascii=False, indent=1)
    print(f"地图 {a.map} 区域 {a.region}: {len(report)} 块，写入 {n} 个整景图块")


if __name__ == "__main__":
    main()
