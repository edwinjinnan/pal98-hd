#!/usr/bin/env python3
"""国风面板九宫格素材（2026-12-11）：从对话框面板 ui/dialog_panel.png 取料，拼成 ui/panel9.png，引擎按九宫格拉伸
（四角不变形）。整片底铺同一张纸纹（没有拼块明暗差）；四角用左上角祥云（镜像到其余三角，保证对称）；四边只取外侧
边框窄带（左边带镜像给右边，上边带取不含中间祥云和山水的一段）。版式：角 C 像素、中段 E 像素，整图 (2C+E)²。"""
import os
import numpy as np
from PIL import Image, ImageFilter
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
C, E, BAND = 130, 300, 28
d = Image.open(os.path.join(ROOT, "pack/hd2d/ui/dialog_panel.png")).convert("RGBA")
W, H = d.size
N = 2 * C + E
paper = d.crop((300, 70, 900, 290)).resize((N, N), Image.LANCZOS)        # 纸纹：中左部，无山水、无暗角
out = paper.copy()
# 边框带：左（镜像给右）、上（翻转给下，下边带在原图里本来就在下沿）
left = d.crop((0, C, BAND + 12, H - C)).resize((BAND + 12, N), Image.LANCZOS)
top = d.crop((200, 0, 800, BAND + 12)).resize((N, BAND + 12), Image.LANCZOS)
bot = d.crop((200, H - BAND - 12, 800, H)).resize((N, BAND + 12), Image.LANCZOS)
def feather(img, axis):                       # 内侧 12 像素渐隐到纸纹
    a = np.asarray(img).astype(np.float32).copy()
    n = a.shape[axis]; ramp = np.clip((n - 1 - np.arange(n)) / 12.0, 0, 1)
    a[..., 3] *= ramp[None, :] if axis == 1 else ramp[:, None]
    return Image.fromarray(a.astype(np.uint8))
lf = feather(left, 1); out.alpha_composite(lf, (0, 0)); out.alpha_composite(lf.transpose(Image.FLIP_LEFT_RIGHT), (N - lf.width, 0))
tf = feather(top, 0); out.alpha_composite(tf, (0, 0))
bf = feather(bot.transpose(Image.FLIP_TOP_BOTTOM), 0).transpose(Image.FLIP_TOP_BOTTOM); out.alpha_composite(bf, (0, N - bf.height))
# 四角：左上角整块，按「与纸色的差」做软蒙版（只取祥云与边框，不取角上纸面），镜像到四角
corner = d.crop((0, 0, C, C))
ca = np.asarray(corner).astype(np.float32)
pc = np.asarray(paper).astype(np.float32)[C:2 * C, C:2 * C, :3].reshape(-1, 3).mean(0)
diff = np.abs(ca[..., :3] - pc).sum(-1)
m = np.clip((diff - 40) / 60, 0, 1)
yy, xx = np.mgrid[0:C, 0:C]
m = np.maximum(m, ((xx < BAND) | (yy < BAND)).astype(np.float32))      # 外侧边框带整段保留
mi = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.2))
ca[..., 3] = ca[..., 3] * np.asarray(mi) / 255
cc = Image.fromarray(ca.astype(np.uint8))
for fx, fy in ((0, 0), (1, 0), (0, 1), (1, 1)):
    t = cc
    if fx: t = t.transpose(Image.FLIP_LEFT_RIGHT)
    if fy: t = t.transpose(Image.FLIP_TOP_BOTTOM)
    out.alpha_composite(t, (N - C if fx else 0, N - C if fy else 0))
out.save(os.path.join(ROOT, "pack/hd2d/ui/panel9.png"))
print(out.size)
