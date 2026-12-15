"""把 AI 重绘图对齐到原版的几何：先整体仿射（缩放/平移/轻微旋转，ECC），再逐点光流修局部偏移。

AI 会把整张图轻微放缩、挪位，还会把墙顶、书架顶画宽几个像素（李大娘「站上书架」就是这个：门口那片
地板被画成了书架顶）。只做整数平移对不准，所以这里在模糊后的灰度图上对齐——只比结构，不比纹理。

度量：原版轮廓到 AI 图最近轮廓的平均距离（像素，越小越准）。
"""
import cv2
import numpy as np
from scipy import ndimage


def _gray(rgb, sigma):
    g = cv2.cvtColor(rgb.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    return cv2.GaussianBlur(g, (0, 0), sigma)


def edges(rgb, sigma=2.0, pct=93):
    g = _gray(rgb, sigma)
    e = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    return e > np.percentile(e, pct)


def edge_distance(ref_rgb, img_rgb):
    """原版轮廓到 img 最近轮廓的平均距离。"""
    er, ei = edges(ref_rgb), edges(img_rgb)
    dt = ndimage.distance_transform_edt(~ei)
    return float(dt[er].mean())


def black_holes(hd_rgb, orig_rgb1, S, fill1, dark=14):
    """重绘输出里「纯黑、但原版这里是有颜色的填充地块」的像素（2026-12-14）：两级画法跳过的块（只有填充地块：水面、平地、雪原、
    虚空）在画布里是 0；单次画法的提示词让 AI 把屋外画成纯黑，它也会把大片雪原 / 水面画黑。写成不透明就是游戏里一大块黑
    （仙灵岛外、地图 2 水面）。这些像素写回时要留透明：引擎退回填充地块高清版平铺。
    只认填充地块：墙外、坑里这类非填充内容被 AI 画成黑是它对画面的取舍，改透明会退回一条条原版像素（2026-12-14 第一版按
    「原版亮度 > 40」判，地图 142、55、148 墙外多出几百块原版，已撤回）。
    hd_rgb：高清（S 倍）；orig_rgb1：原版（1 倍，空处为黑）；fill1：原版是填充地块的像素（1 倍布尔，produce_map.fill_mask）。"""
    seen1 = fill1 & (orig_rgb1.max(-1) > 20)
    seen = np.repeat(np.repeat(seen1, S, 0), S, 1)[:hd_rgb.shape[0], :hd_rgb.shape[1]]
    return (hd_rgb.max(-1) < dark) & seen


def align(ref_rgb, ai_rgb, flow=True, sigma=6.0, max_flow=24.0, full=None, empty_black=False):
    """ref、ai 同尺寸 RGB（uint8）。返回 (对齐后的 ai, 报告)。
    full=(画布, x0, y0)：ai 是从这张更大的 AI 画布（已缩放到与 ai 同比例）在 (x0, y0) 处裁出来的。给了就在整张画布上做位移，
    挪出来的空位取 AI 在裁切范围外真画的内容。不给时空位只能用没挪动的原像素补——那一条和旁边错位，地图上就是
    「墙角上方悬空的半截屋脊」，整幅图上就是顶上一条错开的画面（2026-12-11 查明）。"""
    h, w = ref_rgb.shape[:2]
    rep = {"before": edge_distance(ref_rgb, ai_rgb)}

    # 1. 整体仿射（ECC，在 1/4 尺寸、模糊灰度上做，再放大矩阵）
    k = 4
    rs = cv2.resize(_gray(ref_rgb, sigma), (w // k, h // k), interpolation=cv2.INTER_AREA)
    as_ = cv2.resize(_gray(ai_rgb, sigma), (w // k, h // k), interpolation=cv2.INTER_AREA)
    M = np.eye(2, 3, dtype=np.float32)
    try:
        _, M = cv2.findTransformECC(rs, as_, M, cv2.MOTION_AFFINE,
                                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6), None, 5)
    except cv2.error:
        pass
    M[:, 2] *= k
    if full is not None:
        canvas, fx0, fy0 = full
        M2 = M.copy(); M2[0, 2] += fx0; M2[1, 2] += fy0
        out = cv2.warpAffine(canvas, M2, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                             borderMode=cv2.BORDER_REPLICATE)
        # 从裁切范围外取来的那一条：原版是空（黑）的地方填黑——AI 常在房间外多画墙（地图 83 实测），
        # 原版有内容的地方才用画布上画的。整幅战斗背景/插画处处有内容，不受影响。
        valid = cv2.warpAffine(np.ones((h, w), np.uint8), M, (w, h), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0
        blackout = ~valid & (ref_rgb.max(-1) < 8)       # 判完用不用仿射再填黑（免得判断翻转）
    else:
        out = cv2.warpAffine(ai_rgb, M, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                             borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        # 平移后边上取到图外的像素用未平移的原 AI 像素补（会错位，见上；能给 full 就给）
        valid = cv2.warpAffine(np.ones((h, w), np.uint8), M, (w, h), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=0) > 0
        out[~valid] = ai_rgb[~valid]
        blackout = (~valid & (ref_rgb.max(-1) < 8)) if empty_black else None   # 用不用仿射照旧判断，判完再填黑（免得判断翻转）
    rep["affine"] = M.round(4).tolist()
    rep["after_affine"] = edge_distance(ref_rgb, out)
    if rep["after_affine"] >= rep["before"]:
        # 只在误差变小时才用（战斗背景草地纹理多，ECC 可能反而对歪）
        out = ai_rgb
        rep["affine"] = np.eye(2, 3).tolist()
        rep["after_affine"] = rep["before"]
    elif blackout is not None:
        out[blackout] = 0

    # 2. 局部光流：ref → 对齐后的 ai，在模糊灰度上算（只看结构）；位移限幅、再平滑
    if flow:
        g1 = cv2.resize(_gray(ref_rgb, sigma), (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        g2 = cv2.resize(_gray(out, sigma), (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        f = dis.calc(g1.astype(np.uint8), g2.astype(np.uint8), None)
        f = cv2.GaussianBlur(f, (0, 0), 6)
        f = cv2.resize(f, (w, h), interpolation=cv2.INTER_LINEAR) * 2
        mag = np.hypot(f[..., 0], f[..., 1])
        f *= np.minimum(1.0, max_flow / np.maximum(mag, 1e-6))[..., None]
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        warped = cv2.remap(out, gx + f[..., 0], gy + f[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        d = edge_distance(ref_rgb, warped)
        rep["after_flow"] = d
        rep["flow_max_px"] = float(mag.max())
        if d < rep["after_affine"]:
            out = warped
    return out, rep
