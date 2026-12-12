#!/usr/bin/env python3
"""过场动画（RNG）超分：本机已有的 RealESRGAN_x4plus 权重（~/Archive/visual-lab-2026-08-21/RealESRGAN_x4plus.pth）
+ 自写 RRDBNet 结构（与 basicsr 同名同构，按 strict 加载校验），在 .venv-ml 的 torch（Apple GPU / MPS）上逐帧 4 倍放大：
320x200 → 1280x800，正好是高清层 4 倍。RNG 帧是增量画的，静止部分逐帧像素相同，放大结果也逐帧相同，不会闪。
输入 dump/rng_png/<段>/<帧>.png（tools/rng_decode.py 解出的整帧），输出 pack/hd2d/rng/<段4位>/<帧4位>.jpg（JPEG 省体积）。
用法：.venv-ml/bin/python tools/rng_sr.py <段...> [--frames a-b] [--out 目录]"""
import glob
import os
import sys
import time

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WEIGHTS = os.path.expanduser("~/Archive/visual-lab-2026-08-21/RealESRGAN_x4plus.pth")


class RDB(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        self.conv1 = nn.Conv2d(nf, gc, 3, 1, 1)
        self.conv2 = nn.Conv2d(nf + gc, gc, 3, 1, 1)
        self.conv3 = nn.Conv2d(nf + 2 * gc, gc, 3, 1, 1)
        self.conv4 = nn.Conv2d(nf + 3 * gc, gc, 3, 1, 1)
        self.conv5 = nn.Conv2d(nf + 4 * gc, nf, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, True)

    def forward(self, x):
        x1 = self.lrelu(self.conv1(x))
        x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
        x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
        x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
        x5 = self.conv5(torch.cat((x, x1, x2, x3, x4), 1))
        return x5 * 0.2 + x


class RRDB(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        self.rdb1, self.rdb2, self.rdb3 = RDB(nf, gc), RDB(nf, gc), RDB(nf, gc)

    def forward(self, x):
        return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x


class RRDBNet(nn.Module):
    def __init__(self, nb=23, nf=64, gc=32):
        super().__init__()
        self.conv_first = nn.Conv2d(3, nf, 3, 1, 1)
        self.body = nn.Sequential(*[RRDB(nf, gc) for _ in range(nb)])
        self.conv_body = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up1 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up2 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_hr = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_last = nn.Conv2d(nf, 3, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, True)

    def forward(self, x):
        feat = self.conv_first(x)
        feat = feat + self.conv_body(self.body(feat))
        feat = self.lrelu(self.conv_up1(F.interpolate(feat, scale_factor=2, mode="nearest")))
        feat = self.lrelu(self.conv_up2(F.interpolate(feat, scale_factor=2, mode="nearest")))
        return self.conv_last(self.lrelu(self.conv_hr(feat)))


def load_model(dev):
    sd = torch.load(WEIGHTS, map_location="cpu", weights_only=True)
    sd = sd.get("params_ema", sd.get("params", sd))
    m = RRDBNet()
    m.load_state_dict(sd, strict=True)
    return m.eval().to(dev)


def main():
    segs = [int(a) for a in sys.argv[1:] if a.isdigit()]
    rng = None
    if "--frames" in sys.argv:
        a, b = sys.argv[sys.argv.index("--frames") + 1].split("-")
        rng = range(int(a), int(b) + 1)
    out_root = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, "pack", "hd2d", "rng")
    dev = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    m = load_model(dev)
    for s in segs:
        fs = sorted(glob.glob(os.path.join(ROOT, "dump", "rng_png", f"{s:04d}", "*.png")))
        od = os.path.join(out_root, f"{s:04d}")
        os.makedirs(od, exist_ok=True)
        t0 = time.time()
        n = 0
        for f in fs:
            fi = int(os.path.splitext(os.path.basename(f))[0])
            if rng is not None and fi not in rng:
                continue
            x = np.asarray(Image.open(f).convert("RGB")).astype(np.float32) / 255.0
            with torch.no_grad():
                y = m(torch.from_numpy(x).permute(2, 0, 1)[None].to(dev))
            y = y[0].clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255
            # 低频校正：RealESRGAN 把原版的抖动纹理当噪点抹平，暗场景整体偏暗约 20%。
            # 用「原版放大后的模糊」减「超分结果的模糊」补回去：局部亮度、颜色和原版一致，细节保留超分的。
            ref = cv2.resize((x * 255).astype(np.float32), (y.shape[1], y.shape[0]), interpolation=cv2.INTER_CUBIC)
            y = y + cv2.GaussianBlur(ref, (0, 0), 10) - cv2.GaussianBlur(y, (0, 0), 10)
            y = np.clip(y + 0.5, 0, 255).astype(np.uint8)
            Image.fromarray(y).save(os.path.join(od, f"{fi:04d}.jpg"), quality=92)
            n += 1
        print(f"段 {s}: {n} 帧，{time.time() - t0:.0f} 秒 -> {od}")


if __name__ == "__main__":
    main()
