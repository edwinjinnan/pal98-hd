#!/usr/bin/env python3
"""过场动画（RNG）里的人物重画，第一步：抽姿势库。
RNG 帧里的人物不是游戏精灵（与 MGO/F/ABC/FIRE 5818 帧逐像素比，最好只有 38% 相同），只能从帧里抠。
「单独出现」的帧（和第 0 帧不同的像素里，最大连通块是个人形大小的块）→ 抠出人物（编号图 + 蒙版，补洞），
相同像素的去重，得到姿势库。
输出 work/rng_fig/<段>/poses.json（每个姿势：首次出现帧、位置、尺寸）、pose_<k>.png（4 倍最近邻放大的 RGBA）、
frames.json（每帧用哪个姿势、放在哪；人物和特效混在一起的帧先留空，由第二步按像素比对补）。
用法：rng_fig.py 段号 [--maxw 宽] [--maxh 高]（人形块的最大尺寸，原版像素，默认 40x64）"""
import argparse
import hashlib
import json
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes  # noqa: E402
from rng_decode import decode_segment  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("seg", type=int)
    ap.add_argument("--maxw", type=int, default=40)
    ap.add_argument("--maxh", type=int, default=64)
    ap.add_argument("--pal", type=int, default=0)
    ap.add_argument("--add", action="store_true",
                    help="追加模式：已有姿势库和已认出的帧不动（姿势编号不变，已重画的高清图照样能用），"
                         "只在还没认出人的帧里按当前规则找，新姿势接在后面编号")
    a = ap.parse_args()
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", f"{a.pal:04d}.bin"), "rb").read())
    fr = dict(decode_segment(os.path.join(ROOT, "dump", "rng", f"{a.seg:04d}")))
    i0 = fr[0]
    wd = os.path.join(ROOT, "work", "rng_fig", f"{a.seg:04d}")
    os.makedirs(wd, exist_ok=True)
    poses, keyof, frames, arrs = [], {}, {}, []
    if a.add:
        poses = json.load(open(os.path.join(wd, "poses.json")))
        frames = {int(k): v for k, v in json.load(open(os.path.join(wd, "frames.json"))).items()}
        for k in range(len(poses)):
            pi = np.load(os.path.join(wd, f"pose_{k:03d}.npy"))
            arrs.append((np.clip(pi, 0, 255).astype(np.int16), pi >= 0))
            keyof[f"old{k}"] = k
    n_old = len(poses)
    rgbpal = pal.astype(np.int16)
    for f in sorted(fr):
        if f in frames:
            continue
        # 人物 = 和第 0 帧不同的像素里，去掉特效色（紫色拖影、很亮的白光）后，人形大小、袍子色（灰青）像素最多的连通块。
        # 只取「最大的块」不行：地面裂痕、一排插地的剑常比人大（2026-12-11 段 1 有 248 帧因此没认出人）
        rgb = rgbpal[fr[f]]
        lum = rgb.sum(-1) / 3
        # 蓝色剑光（蓝远大于红）也算特效：不去掉的话剑光连在人身上，块太大认不出（2026-12-11 段 1 第 162–169、317–322 帧）
        eff = (((rgb[..., 2] > rgb[..., 1] + 40) & (rgb[..., 0] > rgb[..., 1] + 10)) | (lum > 200)
               | (rgb[..., 2] > rgb[..., 0] + 90))
        robe = (rgb[..., 1] > rgb[..., 0] + 12) & (rgb[..., 2] > rgb[..., 0] + 12) & (lum > 50) & (lum < 200)
        m = (fr[f] != i0) & ~eff
        lab, n = ndimage.label(m, structure=np.ones((3, 3)))
        if n == 0:
            continue
        objs = ndimage.find_objects(lab)
        best = None
        for c, sl in enumerate(objs, 1):
            h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
            if not (18 <= h <= a.maxh and 6 <= w <= a.maxw):
                continue
            score = int((robe[sl] & (lab[sl] == c)).sum())
            if score >= 20 and (best is None or score > best[0]):
                best = (score, c, sl)
        if best is None:
            continue
        _, c, sl = best
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        mk = ndimage.binary_fill_holes(ndimage.binary_closing(lab[sl] == c, np.ones((3, 3)), border_value=0))
        idx = np.where(mk, fr[f][sl], 0).astype(np.uint8)
        k = hashlib.md5(idx.tobytes() + mk.tobytes() + bytes(idx.shape)).hexdigest()
        if k not in keyof:
            # 近似重复（特效擦过几个像素、多抠进一两个像素）：和库里尺寸相近的姿势逐个比，
            # 错位 ±2 像素内两边轮廓并集里有 ≥ 88% 像素相同，就沿用那个姿势（位置按错位修正）
            near = None
            for j, (pidx, pmk) in enumerate(arrs):
                ph, pw = pidx.shape
                if abs(ph - h) > 3 or abs(pw - w) > 3:
                    continue
                for oy in range(-2, 3):
                    for ox in range(-2, 3):
                        H2, W2 = max(h, ph + oy) - min(0, oy), max(w, pw + ox) - min(0, ox)
                        A = np.full((H2 + 4, W2 + 4), -1, np.int16)
                        B = np.full((H2 + 4, W2 + 4), -1, np.int16)
                        ay, ax = 2 - min(0, oy), 2 - min(0, ox)
                        A[ay:ay + h, ax:ax + w] = np.where(mk, idx.astype(np.int16), -1)
                        B[ay + oy:ay + oy + ph, ax + ox:ax + ox + pw] = np.where(pmk, pidx, -1)
                        u = (A >= 0) | (B >= 0)
                        r = (A[u] == B[u]).mean()
                        if r >= 0.88 and (near is None or r > near[0]):
                            near = (r, j, ox, oy)
            if near is not None:
                _, j, ox, oy = near
                frames[f] = {"pose": j, "x": int(sl[1].start) - ox, "y": int(sl[0].start) - oy}
                continue
            arrs.append((idx.astype(np.int16), mk))
            keyof[k] = len(poses)
            poses.append({"first": f, "x": sl[1].start, "y": sl[0].start, "w": w, "h": h})
            rgba = np.zeros((h, w, 4), np.uint8)
            rgba[..., :3] = pal[idx]
            rgba[..., 3] = mk * 255
            Image.fromarray(rgba).resize((w * 4, h * 4), Image.NEAREST).save(os.path.join(wd, f"pose_{keyof[k]:03d}.png"))
            np.save(os.path.join(wd, f"pose_{keyof[k]:03d}.npy"), np.where(mk, fr[f][sl].astype(np.int16), -1))
        frames[f] = {"pose": keyof[k], "x": int(sl[1].start), "y": int(sl[0].start)}
    json.dump(poses, open(os.path.join(wd, "poses.json"), "w"), indent=0)
    json.dump(frames, open(os.path.join(wd, "frames.json"), "w"), indent=0)
    print(f"段 {a.seg}: 认出人物 {len(frames)} 帧，不同姿势 {len(poses)} 个（本次新增 {len(poses) - n_old}）-> {wd}")


if __name__ == "__main__":
    main()
