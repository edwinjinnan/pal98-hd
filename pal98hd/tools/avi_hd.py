#!/usr/bin/env python3
"""视频过场（AVI）省钱高清化，与 tools/rng_bg_repaint.py 同一思路：镜头不动的镜头，背景交给 GPT 照原画重画一张，
每帧只把「动的东西」从该帧超分图里抠回来；镜头在动的帧整帧用超分图。
AVI 是 MS Video 1 编码的真彩帧（288x180，15 帧/秒），不像 RNG 有调色板编号：「动」= 与基准帧任一颜色通道差 > 24。
步骤：
1. ffmpeg 拆帧 → work/avi_hd/<名>/src/<帧>.png（帧号从 0 起，与引擎 PAL_PlayAVI 的帧序号一致）
2. RealESRGAN 4 倍超分（tools/rng_sr.py 的模型与低频校正）→ work/avi_hd/<名>/sr/<帧>.jpg（1152x720）
3. 每个镜头：基准帧超分图 → GPT 重画 + 对齐 + 低频色调锁回（rng_bg_repaint.repaint）→ 逐帧合成
4. 输出 pack/hd2d/avi/<名>/<帧>.jpg（引擎 video_gpu.c VIDEO_HD_AVIFrame 读，盖满画布比例居中裁）
用法：avi_hd.py <AVI 文件> --shots 起-止:基准,…  [--reuse]
  不在任何镜头里的帧（镜头在动）整帧用超分图。环境：先 . ~/pal98-hd/.imgenv && export IMG_KEY IMG_URL"""
import argparse
import glob
import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from rng_bg_repaint import repaint  # noqa: E402

T = 24          # 颜色通道差超过它算「动了」（MS Video 1 压缩噪声在 10 以内）


def sr_all(src, dst):
    """超分（.venv-ml 里跑 torch）。已有的帧跳过。"""
    todo = [f for f in sorted(glob.glob(os.path.join(src, "*.png")))
            if not os.path.exists(os.path.join(dst, os.path.basename(f)[:-4] + ".jpg"))]
    if not todo:
        return
    code = f"""
import sys, os, numpy as np, cv2, torch
sys.path.insert(0, {os.path.join(ROOT, 'tools')!r})
from rng_sr import load_model
from PIL import Image
dev = torch.device('mps' if torch.backends.mps.is_available() else 'cpu')
m = load_model(dev)
for f in {todo!r}:
    x = np.asarray(Image.open(f).convert('RGB')).astype(np.float32) / 255.0
    with torch.no_grad():
        y = m(torch.from_numpy(x).permute(2, 0, 1)[None].to(dev))
    y = y[0].clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255
    ref = cv2.resize((x * 255).astype(np.float32), (y.shape[1], y.shape[0]), interpolation=cv2.INTER_CUBIC)
    y = y + cv2.GaussianBlur(ref, (0, 0), 10) - cv2.GaussianBlur(y, (0, 0), 10)
    Image.fromarray(np.clip(y + 0.5, 0, 255).astype(np.uint8)).save(
        os.path.join({dst!r}, os.path.basename(f)[:-4] + '.jpg'), quality=92)
"""
    subprocess.run([os.path.join(ROOT, ".venv-ml", "bin", "python"), "-c", code], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("avi")
    ap.add_argument("--shots", required=True)
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--desc", default="")
    a = ap.parse_args()
    name = os.path.splitext(os.path.basename(a.avi))[0].lower()
    wd = os.path.join(ROOT, "work", "avi_hd", name)
    src, srd = os.path.join(wd, "src"), os.path.join(wd, "sr")
    od = os.path.join(ROOT, "pack", "hd2d", "avi", name)
    for d in (src, srd, od):
        os.makedirs(d, exist_ok=True)
    if not glob.glob(os.path.join(src, "*.png")):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.avi, "-start_number", "0",
                        os.path.join(src, "%04d.png")], check=True)
    sr_all(src, srd)
    ks = sorted(int(os.path.basename(f)[:-4]) for f in glob.glob(os.path.join(src, "*.png")))
    lo = {k: np.asarray(Image.open(os.path.join(src, f"{k:04d}.png")).convert("RGB")).astype(np.int16) for k in ks}
    h, w = lo[ks[0]].shape[:2]
    S = 4
    shots = []
    for part in a.shots.split(","):
        r, b_ = part.split(":")
        s0, s1 = map(int, r.split("-"))
        shots.append((s0, s1, int(b_)))
    k3 = np.ones((3, 3), np.uint8)
    done, area = set(), []
    for s0, s1, base in shots:
        fs = [k for k in ks if s0 <= k <= s1]
        f0 = np.asarray(Image.open(os.path.join(srd, f"{base:04d}.jpg")).convert("RGB"))
        hd = repaint(f0.copy(), os.path.join(wd, f"ai_{base:04d}.png"), a.reuse, a.desc)
        Image.fromarray(hd).save(os.path.join(wd, f"bg_{base:04d}.png"))
        bg = hd.astype(np.float32)
        b0 = lo[base]
        # 噪点（与 rng_bg_repaint 同判据）：整段来回翻动 ≥ 6 次，且第一次变化后 ≥ 30% 的帧又回到基准色
        toggles = np.zeros((h, w), np.int32)
        back = np.zeros((h, w), np.int32)
        after = np.zeros((h, w), np.int32)
        seen = np.zeros((h, w), bool)
        for x_, y_ in zip(fs, fs[1:]):
            toggles += np.abs(lo[x_] - lo[y_]).max(-1) > T
        for k in fs:
            same = np.abs(lo[k] - b0).max(-1) <= T
            seen |= ~same
            after += seen
            back += seen & same
        noisy = (toggles >= 6) & (back >= 0.3 * np.maximum(after, 1))
        for f in fs:
            d = np.abs(lo[f] - b0).max(-1)
            m = (d > T).astype(np.uint8)
            m[(d < 28 + T) & noisy] = 0
            lab, nl = ndimage.label(cv2.dilate(m, k3), structure=np.ones((3, 3)))
            if nl:
                cnt = ndimage.sum(m, lab, range(1, nl + 1))
                m[np.isin(lab, np.nonzero(cnt < 12)[0] + 1)] = 0
            m = cv2.dilate(cv2.morphologyEx(m, cv2.MORPH_CLOSE, k3), k3)
            area.append(m.mean())
            mm = cv2.resize(m.astype(np.float32), (w * S, h * S), interpolation=cv2.INTER_NEAREST)
            mm = cv2.GaussianBlur(mm, (0, 0), 2.0)[..., None]
            sr = np.asarray(Image.open(os.path.join(srd, f"{f:04d}.jpg")).convert("RGB")).astype(np.float32)
            out = bg * (1 - mm) + sr * mm
            Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8)).save(os.path.join(od, f"{f:04d}.jpg"), quality=92)
            done.add(f)
    rest = [k for k in ks if k not in done]
    for f in rest:                                        # 镜头在动的帧：整帧超分图
        Image.open(os.path.join(srd, f"{f:04d}.jpg")).save(os.path.join(od, f"{f:04d}.jpg"), quality=92)
    print(f"{name}: {len(ks)} 帧（重画背景的镜头 {len(done)} 帧，动的部分平均占 {np.mean(area) * 100:.1f}%；"
          f"整帧超分 {len(rest)} 帧）-> {od}")


if __name__ == "__main__":
    main()
