"""色键抠图：边缘半透明 + 反算底色（去品红/去绿边）。
2026-12-11 头像紫边和锯齿边：原来是「离底色 > 阈值就算前景」的二值抠图，边缘一格一格、半混合的品红像素被当成不透明前景留下。
做法（两色混合模型）：边缘带里每个像素取最近的内部前景色 F，观测色 I = a·F + (1-a)·K，
a = (I-K)·(F-K) / |F-K|²。深色头发和浅色衣服都按各自的本色算，不会把半混合的深色像素当成不透明。"""
import numpy as np
from scipy import ndimage


def key_matte(rgb, key, core, band=3):
    """rgb: HxWx3 float（AI 原色），key: 底色，core: 二值前景（定出大致范围）。返回 (alpha 0..1, 颜色)。"""
    key = np.asarray(key, np.float32)
    zone = ndimage.binary_dilation(core, iterations=band)
    inner = ndimage.binary_erosion(core, iterations=band)
    if not inner.any():
        inner = core
    _, (iy, ix) = ndimage.distance_transform_edt(~inner, return_indices=True)
    F = rgb[iy, ix]
    FK = F - key
    IK = rgb - key
    den = np.maximum((FK * FK).sum(-1), 1.0)
    a = np.clip((IK * FK).sum(-1) / den, 0.0, 1.0)
    a = np.where(zone, a, 0.0)
    a = np.where(inner, 1.0, a)
    a[a < 0.08] = 0.0
    # 边缘颜色：反算底色，算出的颜色离本色太远（噪声）就退回本色
    safe = np.maximum(a, 0.08)[..., None]
    C = np.clip(key + IK / safe, 0, 255)
    # 只取反算结果的明暗，色相用最近本色 F：反算在本色估得不准时会冒出绿/紫杂色
    lc = C.mean(-1, keepdims=True)
    lf = np.maximum(F.mean(-1, keepdims=True), 1.0)
    C = np.clip(F * np.clip(lc / lf, 0.6, 1.4), 0, 255)
    out = np.where((a < 1.0)[..., None], C, rgb)
    # 第二遍：散开的发丝夹着底色，离透明区较远（> band）也会带色。离透明区 30 像素内、颜色明确是
    # 「中性色（黑发、白发、灰）+ 底色」混出来的，按混合方程直接解出透明度和本色亮度：
    #   品红底 K=(255,0,255)，本色 (f,f,f)：g = a·f，min(r,b) = a·f + (1-a)·255  →  a = 1-(min(r,b)-g)/255，f = g/a
    #   绿底 K=(0,255,0)：min(r,b) = a·f，g = a·f + (1-a)·255  →  a = 1-(g-max(r,b))/255，f = max(r,b)/a
    # 深色发丝混品红是暗紫、白发混品红是浅粉，都能解（2026-12-11 白发老仙人粉边）
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    if key[1] < 128:      # 品红底
        mag = np.minimum(r, b) - g
        tinted = (np.abs(r - b) < 0.15 * np.maximum(np.maximum(r, b), 1)) & (mag > 25)
        a2 = np.clip(1.0 - mag / 255.0, 0.0, 1.0)
        f = np.clip(g / np.maximum(a2, 0.08), 0, 255)
    else:                 # 绿底
        mag = g - np.maximum(r, b)
        tinted = (np.abs(r - b) < 0.15 * np.maximum(np.maximum(r, b), 1) + 8) & (mag > 25)
        a2 = np.clip(1.0 - mag / 255.0, 0.0, 1.0)
        f = np.clip(np.maximum(r, b) / np.maximum(a2, 0.08), 0, 255)
    near = ndimage.distance_transform_edt(a > 0.5) <= 30
    t = tinted & near & (a > 0)
    if t.any():
        a = np.where(t, np.minimum(a, a2), a)
        out = np.where(t[..., None], np.repeat(f[..., None], 3, axis=-1), out)
        a[a < 0.08] = 0.0
    return a, out
