#!/usr/bin/env python3
"""对话头像补头顶（2026-12-11 用户：对话框里阿姨的头没显示全）。
原版 RGM 头像在头顶处被画框齐刷刷切掉（原版头像贴着屏幕上沿，看不出来；现代对话框里头像在屏幕中部，就露出来）。
做法：高清头像放在加高的画布底部（上面 30% 留品红），让 AI 只补出被切掉的头顶和头发；再用 ECC 把 AI 结果对齐回原图，
原图区域一律用原高清像素，只取上面新补的部分，接缝处 16 像素渐变。结果存 pack/hd2d/ui/face/<键>.png（对话框优先用它）。
用法：outpaint_faces.py [块号... | ui:<帧>...]（不给就全部 rgm；ui:48–52 是界面里的小头像）"""
import glob
import io
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from imgapi import edit  # noqa: E402
from palfmt import rle_key  # noqa: E402

MAG = np.array([255, 0, 255], np.float32)
PROMPT = (
    "This is a character portrait (head and shoulders) from a Chinese wuxia RPG, on a flat magenta background. The "
    "top of the head is cut off by the old image frame: a straight horizontal cut through the hair. Complete the "
    "missing top of the head upward into the empty magenta area above: the full natural rounded top of the skull "
    "and the complete hairstyle (bun, ponytail, hair tie, hair ornaments) consistent with what is visible, in exactly "
    "the same painting style, lighting and colours. Do NOT change anything that is already painted: same face, same "
    "position, same size. Keep the background pure flat magenta #FF00FF. No text.")


# 个别角色补头顶时要说清头上是什么（2026-12-11 用户：阿奴的发髻去掉）
EXTRA = {}
EXTRA_UI = {"ui:51": " IMPORTANT: she wears an ornate red and gold Miao headdress with dangling gold and red beads; complete "
                     "only the top of this headdress.",
            "ui:52": " IMPORTANT: she wears a tall cylindrical Miao headdress (round beige woven cap with red bands and white "
                     "feather tufts); complete only the flat top rim of this cap. Do NOT add any hair bun above it."}
for _n in range(27, 33):
    EXTRA[_n] = (
        " IMPORTANT: she wears a tall cylindrical Miao headdress (a round cap of beige woven fabric with red "
        "geometric bands, white feather tufts on both sides and strings of pearls). The part cut off at the top is "
        "the top of this headdress, not her hair. Complete only the top rim of the headdress as a neat flat-topped "
        "round cap in the same fabric. Do NOT add any hair bun, topknot, hairpin, jewel or hair above the headdress.")


def one(n):
    # n 是 RGM 块号（对话头像）；或「ui:<帧>」= 界面精灵 DATA.MKF #9 的帧（战斗 / 菜单里的小头像，48–52）
    if isinstance(n, str) and n.startswith("ui:"):
        from palfmt import sprite_frames
        fi = int(n[3:])
        key = f"{rle_key(sprite_frames(open(os.path.join(ROOT, 'dump', 'data', '0009.bin'), 'rb').read())[fi]):016x}"
        tag = f"ui{fi}"
    else:
        src = os.path.join(ROOT, "dump", "rgm", f"{n:04d}.bin")
        key = f"{rle_key(open(src, 'rb').read()):016x}"
        tag = f"{n:04d}"
    hd_path = os.path.join(ROOT, "pack", "hd2d", f"{key}.png")
    out_path = os.path.join(ROOT, "pack", "hd2d", "ui", "face", f"{key}.png")
    work = os.path.join(ROOT, "work", "faces_top", tag)
    if not os.path.exists(hd_path):
        return n, "无高清头像"
    os.makedirs(work, exist_ok=True)
    hd = np.asarray(Image.open(hd_path).convert("RGBA")).astype(np.float32)
    h, w = hd.shape[:2]
    top = int(round(h * 0.30))
    H = h + top
    pad = int(round(w * 0.12))
    W = w + 2 * pad
    canvas = np.zeros((H, W, 3), np.float32) + MAG
    a = hd[..., 3:4] / 255.0
    canvas[top:, pad:pad + w] = hd[..., :3] * a + MAG * (1 - a)
    # 送 AI：等比放进 1024x1024
    S = 1024
    k = S / max(H, W)
    bw, bh = int(W * k), int(H * k)
    ox, oy = (S - bw) // 2, (S - bh) // 2
    send = np.zeros((S, S, 3), np.float32) + MAG
    send[oy:oy + bh, ox:ox + bw] = cv2.resize(canvas, (bw, bh), interpolation=cv2.INTER_AREA)
    ai_path = os.path.join(work, "ai.png")
    if not os.path.exists(ai_path):
        buf = io.BytesIO()
        Image.fromarray(send.astype(np.uint8)).save(buf, "PNG")
        Image.fromarray(send.astype(np.uint8)).save(os.path.join(work, "to_ai.png"))
        open(ai_path, "wb").write(edit(buf.getvalue(), PROMPT + EXTRA.get(n, EXTRA_UI.get(n, "")), f"{S}x{S}"))
    ai = np.asarray(Image.open(ai_path).convert("RGB").resize((S, S), Image.LANCZOS)).astype(np.float32)
    ai = cv2.resize(ai[oy:oy + bh, ox:ox + bw], (W, H), interpolation=cv2.INTER_LANCZOS4)
    # ECC：用原图区域（下部）把 AI 结果仿射对齐回画布坐标
    ref = cv2.cvtColor(canvas.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    mov = cv2.cvtColor(ai.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    msk = np.zeros((H, W), np.uint8)
    msk[top:, pad:pad + w] = (hd[..., 3] > 128).astype(np.uint8)
    M = np.eye(2, 3, dtype=np.float32)
    try:
        _, M = cv2.findTransformECC(ref, mov, M, cv2.MOTION_AFFINE,
                                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-5), msk, 5)
        ai = cv2.warpAffine(ai, M, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 0, 255))
    except cv2.error:
        pass
    # AI 部分用色键半透明抠图（tools/keymatte.py），边缘不留品红
    from keymatte import key_matte
    core = np.linalg.norm(ai - MAG, axis=-1) > 110
    am, acol = key_matte(ai, MAG, core)
    out = np.zeros((H, W, 4), np.float32)
    out[..., :3] = acol
    out[..., 3] = am * 255
    # 原图有内容（不透明）的地方用原图像素，其余（新补的头顶、原图透明处）用 AI；原图上沿 16 像素内渐变过渡
    orig = np.zeros((H, W, 4), np.float32)
    orig[top:, pad:pad + w] = hd
    ramp = np.clip((np.arange(H, dtype=np.float32) - top) / 16.0, 0, 1)[:, None]
    wo = (orig[..., 3] / 255.0) * ramp
    res = np.zeros((H, W, 4), np.float32)
    res[..., :3] = orig[..., :3] * wo[..., None] + out[..., :3] * (1 - wo[..., None])
    res[..., 3] = np.maximum(orig[..., 3] * wo, out[..., 3])
    img = Image.fromarray(np.clip(res, 0, 255).astype(np.uint8), "RGBA")
    img = img.crop(img.getbbox())
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    img.save(out_path)
    return n, f"补出头顶 {top} 像素，写 ui/face/{key}.png"


if __name__ == "__main__":
    ids = [x if x.startswith("ui:") else int(x) for x in sys.argv[1:]] or sorted(int(os.path.basename(p)[:4]) for p in glob.glob(
        os.path.join(ROOT, "dump", "rgm", "*.bin")))
    def safe(n):
        try:
            return one(n)
        except Exception as e:      # 一张失败不能拖垮整批
            return n, f"失败：{type(e).__name__}: {e}"
    with ThreadPoolExecutor(6) as ex:
        for n, msg in ex.map(safe, ids):
            print(n, msg, flush=True)
