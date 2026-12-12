#!/usr/bin/env python3
"""战斗背景宽图的「最小误差接缝」合成 + AI 局部补画（2026-12-11 v5，替代 outpaint_fbp.py 里的 48 像素羽化）。

为什么：outpaint_fbp.py 把 AI 外圈和原高清图在边缘内侧 48 像素里做半透明渐变。gpt-image 不严格守蒙版，会把整张
图重画一遍：它画的中间和原图在边上对不上（灯笼、墙柱、门各自挪了几十像素，不是整体平移，整体对齐和光流变形都
试过，救不了），一渐变就叠成两层重影。

做法（compose）：
  1. 读原高清图（1280x800）和 AI 原图（与 outpaint_fbp.py 同样裁切缩放到 1920x960 画布），按中间区做每通道
     均值方差校色；再按中间区高频能量之比给 AI 图做 unsharp mask（AI 图是 1536 宽放大来的，偏软）。
  2. 低频校色：原图边缘内侧 4..16 像素一圈量「原图 - AI」色差，平滑后向外扩散并随距离衰减。
  3. 四条边各做一次动态规划找切割线：只在原图矩形内侧 BAND=16 像素带里找，代价 = AI 与原图逐像素差
     （颜色 + 梯度），沿边方向相邻位置最多挪 1 像素；线外取 AI，线内取原图，线附近 FEATHER=3 像素过渡；
     四边「取原图权重」相乘，角上自然处理。切好后沿切割线再量一次色差和局部反差之比，就近扩散到 AI 一侧，
     消掉明暗台阶和「一边清楚一边发虚」的分界。
  4. 自检：矩形内侧 16 像素以里必须逐像素等于原高清图，否则报错不写文件。

AI 局部补画（--repair）：接缝两侧物体根本对不上时（灯笼、竹篱、山被切断），把那一段矩形外侧涂灰，连同周围
  768x512 的窗口放大 2 倍送 AI 补画（窗口小、看得细，AI 重画时漂移小，补出来的东西能接上原图），结果做成整幅
  RGBA 补丁（alpha = 替换权重，补丁区沿画布边缘延伸，只有两头 8 像素羽化），叠到 AI 外圈上再重新找接缝。
  --tries N 并行试 N 次，按「补丁区接缝线上的平均误差 + 补丁两头与旧外圈的差」自动挑最好的一张留下。
  最好那张的接缝线误差若不低于不补，就放弃（--accept-any 例外：多画了重复物体这类语义问题误差量不出来，
  收下后必须人眼核对）。

用法（Python 用 ~/pal98-hd/.venv/bin/python；补画前 `. ./.imgenv && export IMG_KEY IMG_URL`）：
  seam_wide.py <FBP 号> --ai <AI 原图> [--patch 补丁.png ...] [--repair x0,y0,x1,y1 ...] [--tries 3]
               [--out 输出.png] [--half 半尺寸预览.png]
  坐标是 1920x960 画布坐标；原图矩形是 x 320..1600、y 80..880。补丁存到 work/fbp_wide/<号>/patch_*.png。
  例：seam_wide.py 24 --ai work/fbp_wide/0024/ai_v3.png --repair 1180,0,1680,96 --tries 3 --out /tmp/x.png
  不给 --out 时写入 pack/hd2d/<指纹>_wide.png（写之前自己备份旧文件），并写 work/fbp_wide/<号>/wide_half.png。
"""
import argparse
import io
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import fnv_key  # noqa: E402

WW, WH, MX, MY, S = 480, 240, 80, 20, 4      # 与 outpaint_fbp.py 一致
W, H, X0, Y0, CW, CH = WW * S, WH * S, MX * S, MY * S, 320 * S, 200 * S
BAND, FEATHER = 16, 3
BOX_W, BOX_H = 768, 512                      # 补画窗口（3:2，放大 2 倍到 1536x1024）
PROMPT_FIX = ("Fill the flat grey area so it continues the surrounding picture seamlessly: same objects, lines, "
              "style, colours and lighting. Keep everything else unchanged. No text, no frame.")
NO_PEOPLE = " Do not add people or creatures."     # 边上切到人物的那几套（--people）不加这句，让 AI 补全人身
RECT = np.zeros((H, W), bool)
RECT[Y0:Y0 + CH, X0:X0 + CW] = True


def load(n, ai_path):
    raw = open(os.path.join(ROOT, "dump", "fbp", f"{n:04d}.bin"), "rb").read()
    key = fnv_key(raw)
    hd = Image.open(os.path.join(ROOT, "pack", "hd2d", f"{key:016x}.png")).convert("RGB").resize((CW, CH), Image.LANCZOS)
    cw, ch = 1536, 1024
    k = min(cw / W, ch / H)
    bw, bh = int(W * k), int(H * k)
    ox, oy = (cw - bw) // 2, (ch - bh) // 2
    ai = Image.open(ai_path).convert("RGB").resize((cw, ch), Image.LANCZOS).crop((ox, oy, ox + bw, oy + bh))
    big = np.asarray(ai.resize((W, H), Image.LANCZOS)).astype(np.float32)
    return key, np.asarray(hd).astype(np.float32), big


def prepare(big, hd):
    """校色 + 锐度匹配 + 边缘低频校色。"""
    ctr = big[Y0:Y0 + CH, X0:X0 + CW]
    for c in range(3):
        sa, sh = ctr[..., c].std() + 1e-3, hd[..., c].std()
        big[..., c] = (big[..., c] - ctr[..., c].mean()) * (sh / sa) + hd[..., c].mean()
    hp = lambda a: a - cv2.GaussianBlur(a, (0, 0), 1.5)
    amt = float(np.clip(hp(hd).std() / max(hp(big[Y0:Y0 + CH, X0:X0 + CW]).std(), 1e-3) - 1, 0, 1.5))
    big = big + amt * hp(big)
    # 低频校色：内侧 4..16 像素一圈的色差（中值滤掉结构错位的尖峰），平滑后向外扩散、随距离衰减
    ring = np.zeros((CH, CW), bool)
    ring[4:BAND, 4:CW - 4] = ring[CH - BAND:CH - 4, 4:CW - 4] = True
    ring[4:CH - 4, 4:BAND] = ring[4:CH - 4, CW - BAND:CW - 4] = True
    d = hd - big[Y0:Y0 + CH, X0:X0 + CW]
    d = np.stack([cv2.medianBlur(np.clip(d[..., c] + 128, 0, 255).astype(np.uint8), 9).astype(np.float32) - 128
                  for c in range(3)], -1)
    diff, wgt = np.zeros((H, W, 3), np.float32), np.zeros((H, W), np.float32)
    diff[Y0:Y0 + CH, X0:X0 + CW][ring] = d[ring]
    wgt[Y0:Y0 + CH, X0:X0 + CW][ring] = 1
    off = np.clip(cv2.GaussianBlur(diff, (0, 0), 40) / np.maximum(cv2.GaussianBlur(wgt, (0, 0), 40), 1e-4)[..., None], -60, 60)
    yy, xx = np.mgrid[0:H, 0:W]
    dist = np.hypot(np.maximum(X0 - xx, 0) + np.maximum(xx - (X0 + CW - 1), 0),
                    np.maximum(Y0 - yy, 0) + np.maximum(yy - (Y0 + CH - 1), 0))
    return big + off * np.exp(-dist / 160.0)[..., None]


def dp_seam(cost):
    """cost: (L, B)，第 j 列 = 距原图边缘 j 像素。返回每个位置的切割深度（相邻最多差 1）。"""
    L, B = cost.shape
    acc = cost.copy()
    back = np.zeros((L, B), np.int8)
    for i in range(1, L):
        prev = acc[i - 1]
        cand = np.stack([np.r_[np.inf, prev[:-1]], prev, np.r_[prev[1:], np.inf]])
        a = cand.argmin(0)
        acc[i] += cand[a, np.arange(B)]
        back[i] = a - 1
    p = np.zeros(L, int)
    p[-1] = int(acc[-1].argmin())
    for i in range(L - 1, 0, -1):
        p[i - 1] = p[i] + back[i, p[i]]
    return p


def seam_error(big, hd):
    hde = cv2.copyMakeBorder(hd, Y0, H - Y0 - CH, X0, W - X0 - CW, cv2.BORDER_REFLECT_101)
    g = lambda a: cv2.GaussianBlur(cv2.cvtColor(a.clip(0, 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), 1)
    grad = lambda a: np.abs(cv2.Sobel(a, cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(a, cv2.CV_32F, 0, 1))
    return hde, np.abs(cv2.GaussianBlur(big - hde, (0, 0), 1)).sum(-1) + 0.5 * np.abs(grad(g(big)) - grad(g(hde)))


def compose(big, hd):
    """返回 (结果 uint8, 取原图权重 wh, 误差图 err)。"""
    hde, err = seam_error(big, hd)
    wh = np.ones((H, W), np.float32)
    j = np.arange(BAND)
    for side in "LRTB":   # 统一成「左边」处理：行 = 沿边方向，列 = 从边往里
        v = {"L": err, "R": err[:, ::-1], "T": err.T, "B": err[::-1].T}[side]
        e0 = {"L": X0, "R": W - X0 - CW, "T": Y0, "B": H - Y0 - CH}[side]
        p = dp_seam(v[:, e0:e0 + BAND].astype(np.float64))
        full = np.zeros(v.shape, np.float32)
        full[:, e0:e0 + BAND] = np.clip((j[None, :] - p[:, None]) / FEATHER + 0.5, 0, 1)
        full[:, e0 + BAND:] = 1
        wh *= {"L": full, "R": full[:, ::-1], "T": full.T, "B": full.T[::-1]}[side]
    # 沿切割线量色差，就近扩散到 AI 一侧并随离线距离衰减
    line = (wh > 0.2) & (wh < 0.8)
    num = cv2.GaussianBlur(np.clip(hde - big, -48, 48) * line[..., None], (0, 0), 10)
    den = cv2.GaussianBlur(line.astype(np.float32), (0, 0), 10)
    dist = cv2.distanceTransform((~line).astype(np.uint8), cv2.DIST_L2, 5)
    fall = (np.clip(den / 0.02, 0, 1) * np.exp(-dist / 120.0))[..., None]
    big = big + (num / np.maximum(den, 1e-3)[..., None]) * fall
    # 局部反差也对齐：原图边上有的地方本身发虚（半透明雾、柔焦），AI 外圈却很清楚，色差对上了仍能看出一道边。
    # 沿切割线量两边局部标准差之比，同样扩散衰减，用来缩放 AI 的局部细节（只压不抬太多）
    lo = lambda a: cv2.GaussianBlur(a, (0, 0), 6)
    sd = lambda a: np.sqrt(np.maximum(lo(a * a) - lo(a) ** 2, 0)).mean(-1)
    ratio = np.clip(sd(hde) / np.maximum(sd(big), 1.0), 0.3, 1.3)
    rn = cv2.GaussianBlur((ratio - 1) * line, (0, 0), 10) / np.maximum(den, 1e-3)
    r = 1 + rn[..., None] * fall
    mb = lo(big)
    big = mb + (big - mb) * r
    res = (big * (1 - wh[..., None]) + hde * wh[..., None]).clip(0, 255).round().astype(np.uint8)
    if not np.array_equal(res[Y0 + BAND:Y0 + CH - BAND, X0 + BAND:X0 + CW - BAND],
                          hd[BAND:CH - BAND, BAND:CW - BAND].astype(np.uint8)):
        raise SystemExit("自检失败：原图内侧区域被改动")
    return res, wh, err


def zone_mask(zone):
    """补丁区 = 框 ∩（矩形外侧 + 内侧 BAND 带）。"""
    z = np.zeros((H, W), bool)
    x0, y0, x1, y1 = zone
    z[y0:y1, x0:x1] = True
    z[Y0 + BAND:Y0 + CH - BAND, X0 + BAND:X0 + CW - BAND] = False
    return z


def ai_patch(base, zone, people=False):
    """把 zone 在矩形外侧的部分涂灰，连同周围窗口送 AI，返回整幅 RGBA 补丁（float32）。"""
    from imgapi import DEFAULT_MODEL, edit
    z = zone_mask(zone)
    cx, cy = (zone[0] + zone[2]) // 2, (zone[1] + zone[3]) // 2
    bx, by = int(np.clip(cx - BOX_W // 2, 0, W - BOX_W)), int(np.clip(cy - BOX_H // 2, 0, H - BOX_H))
    if zone[0] < bx or zone[1] < by or zone[2] > bx + BOX_W or zone[3] > by + BOX_H:
        raise SystemExit(f"补丁区 {zone} 超出 {BOX_W}x{BOX_H} 窗口")
    win = np.s_[by:by + BOX_H, bx:bx + BOX_W]
    crop, zc = base[win].copy(), z[win]
    shown = crop.copy()
    shown[zc & ~RECT[win]] = 128
    buf = io.BytesIO()
    Image.fromarray(shown).resize((1536, 1024), Image.LANCZOS).save(buf, "PNG")
    mk = np.zeros((1024, 1536, 4), np.uint8)
    mk[..., 3] = 255 - np.asarray(Image.fromarray((zc * 255).astype(np.uint8)).resize((1536, 1024), Image.NEAREST))
    mb = io.BytesIO()
    Image.fromarray(mk, "RGBA").save(mb, "PNG")
    raw = edit(buf.getvalue(), PROMPT_FIX + ("" if people else NO_PEOPLE), "1536x1024", DEFAULT_MODEL, mask=mb.getvalue())
    r = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB").resize((BOX_W, BOX_H), Image.LANCZOS)).astype(np.float32)
    keep = ~zc
    for c in range(3):    # 按窗口里非补丁区校色
        sa, sb = r[..., c][keep].std() + 1e-3, crop[..., c][keep].astype(np.float32).std()
        r[..., c] = (r[..., c] - r[..., c][keep].mean()) * (sb / sa) + crop[..., c][keep].mean()
    patch = np.zeros((H, W, 4), np.float32)
    patch[win][..., :3] = r
    alpha = cv2.GaussianBlur(z.astype(np.float32), (0, 0), 8)
    near = np.zeros((H, W), bool)             # 矩形内侧带和外侧贴边 8 像素：不羽化，全取补丁，交给接缝 DP 去切
    near[Y0 - 8:Y0 + CH + 8, X0 - 8:X0 + CW + 8] = True
    alpha[near] = np.maximum(alpha[near], z[near])
    alpha[RECT] = z[RECT]
    inwin = np.zeros((H, W), bool)
    inwin[win] = True
    alpha[~inwin] = 0
    patch[..., 3] = alpha * 255
    return patch


def apply_patch(big, patch):
    w = patch[..., 3:] / 255.0
    return big * (1 - w) + patch[..., :3] * w


def score(big, hd, patch, zone):
    """补丁区接缝线上的平均误差 + 补丁两头羽化带里补丁和旧外圈的平均差。越小越好。"""
    b2 = apply_patch(big, patch)
    _, wh, err = compose(b2, hd)
    z = zone_mask(zone)
    line = (wh > 0.2) & (wh < 0.8) & z
    a = patch[..., 3] / 255.0
    lat = (a > 0.05) & (a < 0.95) & ~RECT
    s_line = float(err[line].mean()) if line.any() else 0.0
    s_lat = float(np.abs(patch[..., :3] - big).sum(-1)[lat].mean()) if lat.any() else 0.0
    return s_line + s_lat, s_line, s_lat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("n", type=int)
    ap.add_argument("--ai", required=True)
    ap.add_argument("--patch", action="append", default=[], help="叠加已有补丁（RGBA 整幅），可多次，按顺序叠")
    ap.add_argument("--repair", action="append", default=[], help="x0,y0,x1,y1 画布坐标，AI 局部补画，可多次")
    ap.add_argument("--tries", type=int, default=3)
    ap.add_argument("--accept-any", action="store_true",
                    help="补丁接缝误差没下降也收下（用于多画了重复物体这类语义问题，接缝误差量不出来，要人眼核对）")
    ap.add_argument("--tag", default="", help="补丁文件名后缀")
    ap.add_argument("--people", action="store_true", help="补画时允许补全被边切到的人物")
    ap.add_argument("--out")
    ap.add_argument("--half")
    a = ap.parse_args()
    key, hd, big = load(a.n, a.ai)
    big = prepare(big, hd)
    for p in a.patch:
        big = apply_patch(big, np.asarray(Image.open(p).convert("RGBA")).astype(np.float32))
    wd = os.path.join(ROOT, "work", "fbp_wide", f"{a.n:04d}")
    for zs in a.repair:
        zone = tuple(int(v) for v in zs.split(","))
        base, _, _ = compose(big, hd)

        def one(_):
            try:
                pt = ai_patch(base, zone, a.people)
                return score(big, hd, pt, zone), pt
            except BaseException as e:  # noqa: BLE001  接口连续失败抛 SystemExit，不能拖垮其余几次
                print(f"  补画失败：{e}", flush=True)
                return None
        with ThreadPoolExecutor(a.tries) as ex:
            got = [g for g in ex.map(one, range(a.tries)) if g]
        if not got:
            raise SystemExit(f"FBP {a.n}: {zone} 补画全部失败")
        got.sort(key=lambda g: g[0][0])
        bare = score(big, hd, np.zeros((H, W, 4), np.float32), zone)[1]
        print(f"FBP {a.n}: 补丁 {zone} 候选得分 " + " ".join(f"{g[0][0]:.1f}({g[0][1]:.1f}+{g[0][2]:.1f})" for g in got)
              + f"；无补丁 {bare:.1f}", flush=True)
        if got[0][0][1] >= bare and not a.accept_any:      # 接缝线误差不比不补低，说明补画没接得更好，不用
            print(f"FBP {a.n}: 补丁 {zone} 接缝误差没下降，放弃", flush=True)
            continue
        pp = os.path.join(wd, f"patch_{'_'.join(map(str, zone))}{a.tag}.png")
        Image.fromarray(got[0][1].clip(0, 255).astype(np.uint8), "RGBA").save(pp)
        print(f"FBP {a.n}: 补丁 -> {os.path.relpath(pp, ROOT)}", flush=True)
        big = apply_patch(big, got[0][1])
    res, _, _ = compose(big, hd)
    out = a.out or os.path.join(ROOT, "pack", "hd2d", f"{key:016x}_wide.png")
    Image.fromarray(res).save(out)
    half = a.half or (None if a.out else os.path.join(wd, "wide_half.png"))
    if half:
        Image.fromarray(res).resize((W // 2, H // 2), Image.LANCZOS).save(half)
    print(f"FBP {a.n}: -> {out}")


if __name__ == "__main__":
    main()
