#!/usr/bin/env python3
"""收尾：接缝带、多余物件用「样本拼贴」重做（2026-12-14，用户：接缝和灌木也修掉，别留尾巴）。
为什么不用中转站：AI 每次把整张画布重画一遍，画得比原有高清糊、位置有微小漂移；按窗口贴回，窗口边线成直缝，
大块区域成一块质感不同的软矩形（地图 81 灌木矩形、地图 1 顶边树林横缝）。泊松只能对齐颜色，对齐不了纹理。
做法（引导式图像拼贴）：要重做的区域按 48×48 高清像素的小块、步长 36 逐块填；每块在周围 ±R 高清像素里找来源块，
代价 = 与已知像素（区域外 + 已填好的）的重叠差 + λ × 与「当前画面 σ=6 模糊版」的差（保留哪里是树、哪里是草的布局）。
来源块必须整块在区域外、且是不透明高清。重叠部分线性羽化，区域外沿再羽化 2 像素。区域外一个像素不动。
区域：work/cleanup/<蒙版>/<图>.png 值 2（fill_cleanup 写的接缝带 + 物件 + 地图 81 灌木矩形），外扩 4 原版像素盖住重画时的外沿。
备份：work/fill_quilt/<图>/<cx>_<cy>.png（只备第一次）。
用法：fill_quilt.py <地图号>... --mask <蒙版目录> [--jobs N]"""
import os
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from palfmt import read_palettes  # noqa: E402
from palmap import render  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PACK = os.path.join(ROOT, "pack", "hd2d")
S, C = 4, 512
P, OV = 48, 12
STEP = P - OV
R0 = 384
GMAX = 3 * 15.0 ** 2   # 来源块和当前画面（σ=6 模糊）每像素平方差上限：超过说明附近没有同类内容
LAM = 1.0


def load_map(mdir, H, W):
    img = np.zeros((H, W, 4), np.uint8)
    for cy in range((H + C - 1) // C):
        for cx in range((W + C - 1) // C):
            p = os.path.join(mdir, f"{cx}_{cy}.png")
            if os.path.exists(p):
                b = np.asarray(Image.open(p).convert("RGBA"))
                img[cy * C:cy * C + C, cx * C:cx * C + C] = b[:H - cy * C, :W - cx * C]
    return img


def ramp(n):
    return (np.arange(n, dtype=np.float32) + 0.5) / n


def quilt(img, M, nosrc):
    """img: HxWx4 uint8（就地改 RGB），M: HxW bool 要重做处（跳过的块会从 M 里去掉）。返回改过的 bool、[拼贴块数, 跳过块数]。"""
    stats = [0, 0]
    H, W = M.shape
    rgb = img[..., :3].astype(np.float32)
    guide = cv2.GaussianBlur(rgb, (0, 0), 6)
    src_ok = (~M) & (img[..., 3] >= 250) & ~nosrc   # 原版空白处的高清（黑）不当来源（2026-12-15 地图 147 红色纹理里拼进黑方块）
    # 来源块左上角合法：整块 P×P 都在 src_ok 里
    bad = (~src_ok).astype(np.uint8)
    ii = cv2.integral(bad)
    okpos = np.zeros((H, W), bool)
    okpos[:H - P + 1, :W - P + 1] = (ii[P:, P:] - ii[:-P, P:] - ii[P:, :-P] + ii[:-P, :-P]) == 0
    known = ~M
    filled = np.zeros((H, W), bool)
    acc = np.zeros((H, W, 3), np.float32)
    wsum = np.zeros((H, W), np.float32)
    ys, xs = np.where(M)
    if not len(ys):
        return filled, stats
    y_lo, y_hi = max(0, ys.min() - OV), min(H - P, ys.max())
    x_lo, x_hi = max(0, xs.min() - OV), min(W - P, xs.max())
    wy = np.ones(P, np.float32); wy[:OV] = ramp(OV)
    wpatch = np.minimum.outer(wy, wy)   # 左、上重叠处 0→1 的羽化
    for ty in list(range(y_lo, y_hi + 1, STEP)) + ([y_hi] if (y_hi - y_lo) % STEP else []):
        for tx in list(range(x_lo, x_hi + 1, STEP)) + ([x_hi] if (x_hi - x_lo) % STEP else []):
            if not M[ty:ty + P, tx:tx + P].any():
                continue
            kn = known[ty:ty + P, tx:tx + P] | filled[ty:ty + P, tx:tx + P]
            cur = np.where(filled[ty:ty + P, tx:tx + P, None],
                           acc[ty:ty + P, tx:tx + P] / np.maximum(wsum[ty:ty + P, tx:tx + P, None], 1e-6),
                           rgb[ty:ty + P, tx:tx + P])
            # 只在附近 ±R0 找来源；找不到、或最好的来源和当前布局也差太多（GMAX），这块保持原样、当已知处理。
            # （2026-12-15 第一版找不到就把半径翻倍到全图：地图 2 草地里拼进一块水面、黑边上长出一排树墙）
            sy0, sy1 = max(0, ty - R0), min(H, ty + R0 + P)
            sx0, sx1 = max(0, tx - R0), min(W, tx + R0 + P)
            ok = okpos[sy0:sy1 - P + 1, sx0:sx1 - P + 1]
            best = None
            if ok.any():
                reg = rgb[sy0:sy1, sx0:sx1]
                cg = cv2.matchTemplate(guide[sy0:sy1, sx0:sx1], guide[ty:ty + P, tx:tx + P], cv2.TM_SQDIFF) / (P * P)
                nk = kn.sum()
                if nk > 0:
                    mk = np.repeat(kn[..., None].astype(np.float32), 3, 2)
                    ck = cv2.matchTemplate(reg, cur.astype(np.float32), cv2.TM_SQDIFF, mask=mk) / nk
                    cost = ck + LAM * cg
                else:
                    cost = cg
                cost = np.where(ok, cost, np.inf)
                j = int(np.argmin(cost))
                by, bx = divmod(j, cost.shape[1])
                if np.isfinite(cost[by, bx]) and cg[by, bx] <= GMAX:
                    best = (sy0 + by, sx0 + bx)
            if best is None:
                keep = M[ty:ty + P, tx:tx + P] & ~filled[ty:ty + P, tx:tx + P]
                known[ty:ty + P, tx:tx + P] |= keep
                M[ty:ty + P, tx:tx + P] &= ~keep
                stats[1] += 1
                continue
            stats[0] += 1
            sy, sx = best
            patch = rgb[sy:sy + P, sx:sx + P]
            w = np.where(filled[ty:ty + P, tx:tx + P], wpatch, 1.0)
            # 已填处：按羽化权重和旧值混；未填处：直接取
            a = acc[ty:ty + P, tx:tx + P]; ws = wsum[ty:ty + P, tx:tx + P]
            f = filled[ty:ty + P, tx:tx + P]
            a[f] = a[f] / ws[f, None] * (1 - w[f, None]) + patch[f] * w[f, None]
            ws[f] = 1.0
            a[~f] = patch[~f]
            ws[~f] = 1.0
            filled[ty:ty + P, tx:tx + P] |= M[ty:ty + P, tx:tx + P] | f
            # 未在 M 里的像素不算「已填」，保持原样
            filled[ty:ty + P, tx:tx + P] &= M[ty:ty + P, tx:tx + P]
    out = acc / np.maximum(wsum[..., None], 1e-6)
    wm = cv2.GaussianBlur(filled.astype(np.float32), (0, 0), 2)
    wm = np.where(filled, 1.0, np.clip(wm * 2, 0, 1))
    # 外沿羽化只往区域外 2 像素：那里用盖过它的拼贴块像素（块是整块 48×48 贴的，越出区域的部分和区域里的纹理连着）；
    # 没有块盖到的取原值。（之前用 cv2.dilate 填外沿：取 3×3 最大值，边上一圈发亮，成 1 像素亮横线）
    near = np.where((wsum > 0)[..., None], out, rgb)
    blend = rgb * (1 - wm[..., None]) + near * wm[..., None]
    chg = wm > 0
    img[..., :3][chg] = np.clip(blend[chg], 0, 255).astype(np.uint8)
    img[..., 3][filled] = 255
    return chg, stats


def run(m, maskdir):
    mdir = os.path.join(PACK, "map", f"{m:04d}")
    k = np.asarray(Image.open(os.path.join(maskdir, f"{m:04d}.png"))) == 2
    k = cv2.dilate(k.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
    H, W = k.shape[0] * S, k.shape[1] * S
    M = np.repeat(np.repeat(k, S, 0), S, 1)
    img = load_map(mdir, H, W)
    M &= img[..., 3] > 0
    # 原版黑色空白处（含外扩 2 原版像素）不拼：地图边的黑齿、虚空
    pal = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())[0]
    o = render(m, pal)
    void = cv2.dilate(((o[..., 3] == 0) | (o[..., :3].max(-1) < 20)).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    M &= ~np.repeat(np.repeat(void, S, 0), S, 1)
    # 高清里大块很暗的地方（洞窟黑区、阴影）边缘 16 高清像素内不拼：来源块带着别处黑区的边形，拼出黑缺口（地图 147）
    dark = cv2.GaussianBlur(img[..., :3].max(-1).astype(np.float32), (0, 0), 4) < 16
    M &= ~cv2.dilate(dark.astype(np.uint8), np.ones((33, 33), np.uint8)).astype(bool)
    vh = np.repeat(np.repeat(void, S, 0), S, 1)
    # 两遍：第一遍在副本上跑，只为找出「附近没有同类来源」要跳过的块（quilt 会把它们从 M 里去掉）；
    # 第二遍一开始就把它们当已知，周围的拼贴块按重叠和它们对齐——一遍做完时，跳过块左上方先拼好的块和它们对不上，成 48 像素方块马赛克（地图 2）。
    quilt(img.copy(), M, vh)
    chg, st = quilt(img, M, vh)
    bkdir = os.path.join(ROOT, "work", "fill_quilt", f"{m:04d}")
    n = 0
    for cy in range((H + C - 1) // C):
        for cx in range((W + C - 1) // C):
            if not chg[cy * C:cy * C + C, cx * C:cx * C + C].any():
                continue
            p = os.path.join(mdir, f"{cx}_{cy}.png")
            bk = os.path.join(bkdir, f"{cx}_{cy}.png")
            if os.path.exists(p) and not os.path.exists(bk):
                os.makedirs(bkdir, exist_ok=True)
                shutil.copy2(p, bk)
            blk = np.zeros((C, C, 4), np.uint8)
            sub = img[cy * C:cy * C + C, cx * C:cx * C + C]
            blk[:sub.shape[0], :sub.shape[1]] = sub
            Image.fromarray(blk, "RGBA").save(p)
            n += 1
    return m, int(M.sum()), n, st


def main():
    a = sys.argv[1:]
    maskdir = a[a.index("--mask") + 1]
    jobs = int(a[a.index("--jobs") + 1]) if "--jobs" in a else 4
    skip = {maskdir, a[a.index("--jobs") + 1] if "--jobs" in a else None}
    maps = [int(v) for v in a if v.isdigit() and v not in skip]
    with ProcessPoolExecutor(jobs) as ex:
        for m, npx, n, st in ex.map(run, maps, [maskdir] * len(maps)):
            print(f"地图 {m}: 拼贴 {npx} 高清像素（{st[0]} 小块，跳过 {st[1]} 块保持原样），写回 {n} 块", flush=True)


if __name__ == "__main__":
    main()
