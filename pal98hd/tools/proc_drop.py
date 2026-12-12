#!/usr/bin/env python3
"""「从天而降」类特效（0017 泰山压顶 的山、0038 镇天鼎 的钟）：AI 物体 + 程序化阴影。
AI 重画时物体画得很好，但地上的阴影（原版用 193/225 两色棋盘格抖动假装半透明）被画成褐橙色、带品红边，整套退回过。
做法：
  - 物体只用末帧（落地那帧）的 AI 图；中间下落帧在原版里正好是末帧整体平移（像素 100% 相同），
    就把 AI 末帧按同样位移摆过去 → 每帧同一张画，不闪；
  - 阴影：按抖动密度把阴影像素从物体里分出来，平滑放大成半透明深色椭圆；
  - 对不上平移的零星帧（只露一条边）用平滑放大。
用法：proc_drop.py <套号...>"""
import glob
import os
import sys

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import rle_decode, rle_key, sprite_frames  # noqa: E402
from smooth_fx import smooth  # noqa: E402

S = 4
SH = [193, 225]


def split(im):
    op = im >= 0
    sh = np.isin(im, SH)
    k = np.ones((5, 5), np.float32)
    frac = cv2.filter2D(sh.astype(np.float32), -1, k) / np.maximum(cv2.filter2D(op.astype(np.float32), -1, k), 1)
    shadow = sh & (frac > 0.8)
    return shadow, op & ~shadow


def shift_match(a, amask, F):
    ys, xs = np.nonzero(amask)
    H, W = F.shape
    best = None
    for dy in range(-H, H):
        for dx in range(-W, W):
            yy, xx = ys + dy, xs + dx
            ok = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
            if ok.mean() < 0.6:
                continue
            eq = (F[yy[ok], xx[ok]] == a[ys[ok], xs[ok]]).mean()
            if best is None or eq > best[0]:
                best = (eq, dx, dy)
                if eq == 1.0:
                    return best
    return best


def shadow_layer(shadow):
    h, w = shadow.shape
    if not shadow.any():
        return np.zeros((h * S, w * S, 4), np.uint8)
    m = cv2.resize(shadow.astype(np.float32), (w * S, h * S), interpolation=cv2.INTER_CUBIC)
    m = cv2.GaussianBlur(m, (0, 0), S * 0.9)
    a = np.clip((m - 0.35) * 2.2, 0, 1) * 0.62
    out = np.zeros((h * S, w * S, 4), np.uint8)
    out[..., :3] = (18, 20, 10)
    out[..., 3] = (a * 255).astype(np.uint8)
    return out


def run(n):
    fr = sprite_frames(open(os.path.join(ROOT, "dump", "fire", f"{n:04d}.bin"), "rb").read())
    ims = [rle_decode(f) for f in fr]
    keys = [rle_key(f) for f in fr]
    last = len(ims) - 1
    F = ims[last]
    Fs, Fo = split(F)
    bk = glob.glob(os.path.join(ROOT, "work", "fire", "retreat_backup", f"{n:04d}_{last:02d}_*.png"))
    ai = np.asarray(Image.open(bk[0]).convert("RGBA")).astype(np.float32)
    h, w = F.shape
    # 末帧物体：AI 透明度 × 原版物体范围（放大、外扩 1.5 原版像素、羽化），去掉 AI 画的阴影和杂边
    om = cv2.resize(Fo.astype(np.uint8), (w * S, h * S), interpolation=cv2.INTER_NEAREST)
    om = cv2.dilate(om, np.ones((7, 7), np.uint8)).astype(np.float32)
    om = cv2.GaussianBlur(om, (0, 0), 2.0)
    obj = ai.copy()
    obj[..., 3] *= np.clip(om, 0, 1)
    wd = os.path.join(ROOT, "work", "fire", f"drop{n:04d}")
    os.makedirs(wd, exist_ok=True)
    seen = set()
    for i, im in enumerate(ims):
        if im is None or not (im >= 0).any() or keys[i] in seen:
            continue
        seen.add(keys[i])
        sh, ob = split(im)
        canvas = Image.fromarray(shadow_layer(sh))
        how = "阴影"
        if ob.any():
            if i == last:
                canvas.alpha_composite(Image.fromarray(obj.astype(np.uint8)))
                how += "+AI物体"
            else:
                m = shift_match(im, ob, F) if ob.sum() >= 30 else None
                if m and m[0] == 1.0:
                    _, dx, dy = m
                    lay = np.zeros_like(obj)
                    # 帧 i 的像素 (y,x) = 末帧 (y+dy, x+dx) → 高清整体平移 (-dx*S, -dy*S)
                    M = np.float32([[1, 0, -dx * S], [0, 1, -dy * S]])
                    lay = cv2.warpAffine(obj, M, (w * S, h * S), flags=cv2.INTER_NEAREST, borderValue=(0, 0, 0, 0))
                    # 末帧外面的部分（平移后没有 AI 来源）：原版像素平滑放大垫底
                    yy, xx = np.nonzero(ob)
                    out = ~((yy + dy >= 0) & (yy + dy < h) & (xx + dx >= 0) & (xx + dx < w))
                    if out.any():
                        rest = np.full_like(im, -1)
                        rest[yy[out], xx[out]] = im[yy[out], xx[out]]
                        bki = glob.glob(os.path.join(ROOT, "work", "fire", "retreat_backup", f"{n:04d}_{i:02d}_*.png"))
                        if bki:
                            # 这帧当初单独 AI 画过：画外那块用它（同是高清），按原版范围裁
                            rm = cv2.resize((rest >= 0).astype(np.uint8), (w * S, h * S), interpolation=cv2.INTER_NEAREST)
                            rm = cv2.GaussianBlur(cv2.dilate(rm, np.ones((5, 5), np.uint8)).astype(np.float32), (0, 0), 1.5)
                            b = np.asarray(Image.open(bki[0]).convert("RGBA")).astype(np.float32)
                            b[..., 3] *= np.clip(rm, 0, 1)
                            canvas.alpha_composite(Image.fromarray(b.astype(np.uint8)))
                        else:
                            canvas.alpha_composite(Image.fromarray(smooth(rest)))
                    canvas.alpha_composite(Image.fromarray(lay.astype(np.uint8)))
                    how += f"+AI物体平移({dx},{dy})" + (f"+边外{out.sum()}像素平滑" if out.any() else "")
                else:
                    rest = im.copy()
                    rest[~ob] = -1
                    canvas.alpha_composite(Image.fromarray(smooth(rest)))
                    how += "+平滑物体"
        canvas.save(os.path.join(wd, f"{i:02d}.png"))
        canvas.save(os.path.join(ROOT, "pack", "hd2d", f"{keys[i]:016x}.png"))
        print(f"fire:{n} 帧 {i}: {how}")


if __name__ == "__main__":
    for a in sys.argv[1:]:
        run(int(a))
