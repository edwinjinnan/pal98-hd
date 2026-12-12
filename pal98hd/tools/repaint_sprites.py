#!/usr/bin/env python3
"""精灵/头像成套重绘：一套或几套精灵的所有帧拼成一张图集（品红底）→ AI 一次画完 → 逐帧对位切回 →
写进高清美术包（文件名 = 引擎同款内容指纹，尺寸 = 原图 S 倍）。

做法与红警高清管线 repaint.py 一致：同一张图里的帧画风天然一致（解决行走动画逐帧闪烁）；不附参考图
（附了会改构图、对位变差）；AI 前景按品红抠，再与原版轮廓对位。

轮廓：最终不透明区 = AI 前景（限制在原版轮廓外扩 1 个原版像素内）∪ 原版轮廓；原版轮廓里 AI 没画到的
像素用最近的 AI 前景颜色补。这样高清图一定盖住原版轮廓，原版像素不会从边上漏出来。

用法: repaint_sprites.py <包目录> <工作目录> <类别:块号>... [--prompt 文本] [--scale 4] [--reuse]
  类别: mgo/f/abc/fire（多帧精灵）, rgm/ball（单张）
"""
import argparse
import io
import json
import math
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, os.path.dirname(__file__))
from imgapi import DEFAULT_MODEL, edit  # noqa: E402
from palfmt import read_palettes, rle_decode, rle_key, sprite_frames  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
MAGENTA = np.array([255, 0, 255], np.float32)
GREEN = np.array([0, 255, 0], np.float32)
PAD = 6
GATE = 0.55       # （旧）轮廓重合门槛，仅记录
RECALL_GATE = 0.70   # 原版轮廓被 AI 覆盖的比例低于它的帧不写高清图

PROMPT_CHAR = (
    "This is a sprite sheet of character sprites from a 1990s 2D isometric Chinese fantasy RPG (wuxia era "
    "characters in traditional Chinese clothing), on a flat magenta background. Redraw every sprite as "
    "high-resolution, modern, richly detailed hand-painted 2D game character art, like a premium remastered "
    "edition: clean anatomy, detailed faces and hair, fabric folds and stitching, soft shading, crisp clean edges. "
    "Keep EVERY sprite at exactly the same position and size in the sheet, with an identical silhouette, pose, "
    "facing direction, proportions, outfit and colour scheme, including the small dark shadow on the ground under "
    "the feet. Do not add, remove, merge or move anything. Keep the background pure flat magenta #FF00FF."
)

PROMPT_PORTRAIT = (
    "This is a sheet of dialogue portraits from a 1990s Chinese fantasy RPG (wuxia), on a flat magenta background. "
    "Redraw every portrait as a high-resolution, modern, richly detailed hand-painted illustration in a refined "
    "semi-realistic Chinese wuxia style, like a premium remastered edition: natural skin, expressive eyes, "
    "fine hair strands, fabric texture, soft painterly lighting, crisp clean edges. Keep EVERY portrait at "
    "exactly the same position, size and bust framing, with the same person, face shape, age, expression, "
    "hairstyle, clothing and colour scheme. Do not add, remove or move anything, no text, no frames. "
    "Keep the background pure flat magenta #FF00FF."
)


def load_frames(spec):
    # 「类别:块号#起-止」只取这几帧（如 data:9#48-53 是界面里的小头像）
    rng = None
    if "#" in spec:
        spec, r = spec.split("#")
        a_, b_ = (r.split("-") + [r])[:2]
        rng = range(int(a_), int(b_) + 1)
    cat, n = spec.split(":")
    if cat == "rngpose":
        # 过场动画里抠出来的人物姿势（tools/rng_fig.py 产出 work/rng_fig/<段>/pose_<k>.npy，编号图，-1 透明）。
        # 输出文件名用 pose 序号当「指纹」（只在工作目录里用，不进美术包）
        d = os.path.join(ROOT, "work", "rng_fig", f"{int(n):04d}")
        out = []
        for i in rng or range(10000):
            p = os.path.join(d, f"pose_{i:03d}.npy")
            if not os.path.exists(p):
                if rng is None:
                    break
                continue
            out.append((f"rngpose:{n}#{i}", i, np.load(p)))
        return out
    buf = open(os.path.join(ROOT, "dump", cat, f"{int(n):04d}.bin"), "rb").read()
    frames = [buf] if cat in ("rgm", "ball") else sprite_frames(buf)
    out = []
    for i, fr in enumerate(frames or []):
        if rng is not None and i not in rng:
            continue
        img = rle_decode(fr)
        if img is None or not (img >= 0).any():
            continue
        out.append((f"{spec}#{i}", rle_key(fr), img))
    return out


def layout(frames, ratio):
    cw = max(f[2].shape[1] for f in frames) + PAD
    ch = max(f[2].shape[0] for f in frames) + PAD
    n = len(frames)
    best = None
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        r = (cols * cw) / (rows * ch)
        score = abs(math.log(r / ratio))
        if best is None or score < best[0]:
            best = (score, cols, rows)
    _, cols, rows = best
    places = []
    for i, f in enumerate(frames):
        c, r = i % cols, i // cols
        h, w = f[2].shape
        # 帧在格子里底部居中（脚踩同一条线，便于 AI 理解成一组角色）
        places.append((c * cw + PAD // 2 + (cw - PAD - w) // 2, r * ch + PAD // 2 + (ch - PAD - h)))
    return cols * cw, rows * ch, places


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pack")
    ap.add_argument("work")
    ap.add_argument("specs", nargs="+")
    ap.add_argument("--prompt", default=None)
    ap.add_argument("--desc", default="", help="角色外观说明（发色、服装颜色），接在提示词后")
    ap.add_argument("--portrait", action="store_true", help="头像提示词")
    ap.add_argument("--scale", type=int, default=4)
    ap.add_argument("--free", action="store_true",
                    help="自由轮廓：不要求贴合原版轮廓（例如改成 Q 版大头小人），每帧只把脚底对齐原版脚底；"
                         "质量门看人物是否画出、高度是否合理")
    ap.add_argument("--pixel", action="store_true",
                    help="像素画模式（八方旅人式像素小人）：先用 proper-pixel-art 把 AI 图还原成它自己的像素格，"
                         "之后一律最近邻缩放，最后同一次处理的所有帧共用 24 色调色板")
    ap.add_argument("--palette", type=int, default=0)
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--ref", action="append", default=[],
                    help="参考图（PNG，可多张）：同一角色已经画对的高清帧，跟图集一起送给 AI，保证重画的帧还是同一个人")
    ap.add_argument("--accept", action="store_true",
                    help="人工看过 AI 原图、确认画得对之后才用：跳过自动质量门照样写高清图（细长武器、单帧放大"
                         "对不准时自动门会误拒）。写进报告 accepted=true")
    ap.add_argument("--key", choices=["magenta", "green", "blue", "black"], default="magenta",
                    help="底色。紫衣角色用 green：紫色亮部离品红太近，会被当成底色抠掉、被去溢色洗成藏青"
                         "（2026-12-11 林月如）。发光特效（闪电、火焰、光点）用 black：黑底，透明度取亮度、颜色按透明度"
                         "反算，边缘自然羽化，叠到场景上像发光")
    ap.add_argument("--no-colorfix", action="store_true",
                    help="不做颜色保真（把 AI 颜色均值方差拉回原版）。那一步是给角色用的；特效原版颜色暗且抽象，"
                         "拉回去会把亮红叶子、剑的残影压成褐色或黑色（2026-12-11 特效复查）")
    ap.add_argument("--match-color", action="store_true",
                    help="总是把 AI 颜色的 Lab 均值对齐到原版（只平移、不改方差），给物品图标用：AI 爱把浅色物件画深"
                         "（2026-12-11 图标复查 39/234 浅色变深）")
    ap.add_argument("--soft", action="store_true",
                    help="边缘用色键半透明抠图（同头像，tools/keymatte.py）：特效里半透明的残影、阴影不再变实心色块和品红边")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    a = ap.parse_args()
    S = a.scale
    os.makedirs(a.pack, exist_ok=True)
    os.makedirs(a.work, exist_ok=True)
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", f"{a.palette:04d}.bin"), "rb").read())
    prompt = a.prompt or (PROMPT_PORTRAIT if a.portrait else PROMPT_CHAR)
    if a.desc:
        prompt += " Character details to keep: " + a.desc
    KEY = {"green": GREEN, "blue": np.array([0, 0, 255], np.float32), "black": np.array([0, 0, 0], np.float32)}.get(a.key, MAGENTA)
    KEY_T = tuple(int(v) for v in KEY)
    if a.key == "green":
        prompt = prompt.replace("flat magenta #FF00FF", "flat green #00FF00").replace("magenta", "green")
        prompt += (" Use neutral white studio lighting: no green colour cast or rim light from the background on "
                   "hair, skin, clothes or shadows.")
    elif a.key == "blue":
        # 蓝底：给偏红、偏粉、偏黄的特效用（品红底抠它们会留粉边，2026-12-11 特效复查）
        prompt = prompt.replace("flat magenta #FF00FF", "flat blue #0000FF").replace("magenta", "blue")
        prompt += " Neutral lighting: no blue colour cast or rim light from the background."
    elif a.key == "magenta":
        prompt += (" Use neutral white studio lighting: no pink, purple or magenta colour cast or rim light from the "
                   "background on hair, skin, clothes or shadows.")

    frames = []
    seen = set()
    for spec in a.specs:
        for f in load_frames(spec):
            if f[1] not in seen:          # 同内容的帧只画一次
                seen.add(f[1])
                frames.append(f)

    # 复用旧 AI 原图时，帧列表必须和当时一模一样，否则版面错位（帧读取规则变过：2026-12-11 补了隐藏末帧）
    rep_path = os.path.join(a.work, "report.json")
    if a.reuse and os.path.exists(os.path.join(a.work, "ai.png")) and os.path.exists(rep_path):
        old_names = [r["frame"] for r in json.load(open(rep_path))]
        if old_names != [f[0] for f in frames]:
            sys.exit(f"{a.work}: 帧列表和旧 AI 原图不一致（旧 {len(old_names)} 帧，新 {len(frames)} 帧），"
                     "不能 --reuse；用钉死帧范围的规格（如 abc:4#0-0）或换新目录重画")

    # 1. 图集（1 倍，品红底）
    W, H, places = layout(frames, 1.5)
    sheet = np.zeros((H, W, 3), np.uint8)
    sheet[:] = KEY_T
    for (name, key, img), (x, y) in zip(frames, places):
        m = img >= 0
        blk = sheet[y:y + img.shape[0], x:x + img.shape[1]]
        blk[m] = pal[img[m]]
    Image.fromarray(sheet).save(os.path.join(a.work, "sheet_x1.png"))

    # 2. 送 AI
    r = W / H
    size = "1024x1024" if 0.8 < r < 1.25 else ("1536x1024" if r >= 1.25 else "1024x1536")
    cw, ch = map(int, size.split("x"))
    k = min(cw / W, ch / H)
    bw, bh = int(W * k), int(H * k)
    ox, oy = (cw - bw) // 2, (ch - bh) // 2
    canvas = Image.new("RGB", (cw, ch), KEY_T)
    canvas.paste(Image.fromarray(sheet).resize((bw, bh), Image.NEAREST), (ox, oy))
    ai_path = os.path.join(a.work, "ai.png")
    if not (a.reuse and os.path.exists(ai_path)):
        buf = io.BytesIO()
        canvas.save(buf, "PNG")
        canvas.save(os.path.join(a.work, "to_ai.png"))
        refs = tuple(open(r, "rb").read() for r in a.ref)
        if refs:
            prompt += (" The other image(s) show this same character already redrawn correctly in the final style: "
                       "keep exactly the same character design (face, hair, outfit, colours, accessories) as in them.")
        open(ai_path, "wb").write(edit(buf.getvalue(), prompt, size, a.model, refs=refs))
    rs = Image.NEAREST if a.pixel else Image.LANCZOS
    src = ai_path
    if a.pixel:
        # AI 画的本来就是像素画（一格约 6 个画布像素），上一版用平滑缩放、再按错的格子重采样把它抹糊了。
        # 这里先找出它自己的像素格、还原成真分辨率，再最近邻放大
        import subprocess
        native = os.path.join(a.work, "ai_native.png")
        subprocess.run([os.path.join(os.path.dirname(sys.executable), "ppa"), ai_path, "-o", native, "-c", "64", "-s", "1"],
                       check=True, capture_output=True)
        src = native
    ai = Image.open(src).convert("RGB").resize((cw, ch), rs)
    ai = np.asarray(ai.crop((ox, oy, ox + bw, oy + bh)).resize((W * S, H * S), rs)).astype(np.float32)

    # 3. 整体对齐：AI 常把整张图集放缩、挪位（敌人大图集实测整行错位，逐帧 ±2 原像素的搜索够不着，
    #    帧被切到别的格子里）。用前景轮廓（模糊后）做 ECC 仿射，只在重合变好时采用
    import cv2
    ref_m = np.repeat(np.repeat((sheet != KEY_T).any(-1), S, 0), S, 1).astype(np.float32)
    FG_T = 60 if a.key == "black" else 110
    ai_m = (np.linalg.norm(ai - KEY, axis=-1) > FG_T).astype(np.float32)
    k = 4
    r_s = cv2.GaussianBlur(cv2.resize(ref_m, (W * S // k, H * S // k), interpolation=cv2.INTER_AREA), (0, 0), 3)
    a_s = cv2.GaussianBlur(cv2.resize(ai_m, (W * S // k, H * S // k), interpolation=cv2.INTER_AREA), (0, 0), 3)
    M = np.eye(2, 3, dtype=np.float32)
    try:
        _, M = cv2.findTransformECC(r_s, a_s, M, cv2.MOTION_AFFINE,
                                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 300, 1e-6), None, 5)
        M[:, 2] *= k
        warped = cv2.warpAffine(ai, M, (W * S, H * S), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=KEY_T)
        wm = (np.linalg.norm(warped - KEY, axis=-1) > FG_T)
        before = (ai_m.astype(bool) & ref_m.astype(bool)).sum() / max((ai_m.astype(bool) | ref_m.astype(bool)).sum(), 1)
        after = (wm & ref_m.astype(bool)).sum() / max((wm | ref_m.astype(bool)).sum(), 1)
        if after > before:
            ai = warped
        print(f"  图集整体对齐 重合 {before:.3f} → {max(before, after):.3f}", file=sys.stderr)
    except cv2.error:
        pass

    # 品红前景：离品红足够远的像素
    dist = np.linalg.norm(ai - KEY, axis=-1)
    fg_all = dist > FG_T

    # 4. 逐帧对位与写出
    report = []
    for (name, key, img), (x, y) in zip(frames, places):
        h, w = img.shape
        m1 = img >= 0
        # 原版里镂空表现半透明的（史莱姆只画一圈轮廓）：轮廓先补洞，AI 画成实心的允许保留
        m1f = ndimage.binary_fill_holes(m1)
        M = np.repeat(np.repeat(m1, S, 0), S, 1)
        Mf = np.repeat(np.repeat(m1f, S, 0), S, 1)
        # 出界上限：离原版轮廓 3 个原版像素（按高清像素算欧氏距离）。直接放大原版轮廓再外扩会留 4x4 台阶，
        # 发梢、衣角被台阶直线切掉（2026-12-11 实拍马尾右边一道竖直台阶）；按距离算边界是圆滑的
        Md = ndimage.distance_transform_edt(~np.repeat(np.repeat(m1f, S, 0), S, 1)) <= 3 * S
        R = 2 * S
        best = (-1, 0, 0)
        X, Y = x * S, y * S
        for dy in range(-R, R + 1, 2):
            for dx in range(-R, R + 1, 2):
                y0, x0 = Y + dy, X + dx
                if y0 < 0 or x0 < 0 or y0 + h * S > H * S or x0 + w * S > W * S:
                    continue
                f = fg_all[y0:y0 + h * S, x0:x0 + w * S]
                inter = (f & Mf).sum()
                uni = (f & Md).sum() + Mf.sum() - (f & Mf).sum()
                iou = inter / max(uni, 1)
                if iou > best[0]:
                    best = (iou, dx, dy)
        iou, dx, dy = best
        y0, x0 = Y + dy, X + dx
        cell = ai[y0:y0 + h * S, x0:x0 + w * S]
        fg = fg_all[y0:y0 + h * S, x0:x0 + w * S] & Md
        if a.key == "black":
            # 发光特效：透明度 = 亮度（最大通道），颜色 = 原色 / 透明度（黑底上画的光，反算回「纯光色 + 透明度」）。
            # 允许比原版轮廓外扩 6 个原版像素（光晕），外扩最后 2 个原版像素内羽化到 0
            dist_o = ndimage.distance_transform_edt(~np.repeat(np.repeat(m1f, S, 0), S, 1))
            feather = np.clip((6 * S - dist_o) / (2 * S), 0, 1)
            al = np.clip((cell.max(-1) - 6) / 249.0, 0, 1) * feather
            col = np.clip(cell / np.maximum(al[..., None] * 255.0, 1e-3) * 255.0, 0, 255)
            col = np.where((al > 0.01)[..., None], col, 0)
            rgba = np.dstack([col, al * 255]).clip(0, 255).astype(np.uint8)
            r = max(1, S // 2)
            vis = ndimage.binary_dilation(al > 0.12, iterations=r)
            Mt = ndimage.binary_dilation(Mf, iterations=r)
            recall_tol = (vis & Mt).sum() / max(Mt.sum(), 1)
            iou_tol = (vis & Mt).sum() / max((vis | Mt).sum(), 1)
            hd_path = os.path.join(a.pack, f"{key:016x}.png")
            rejected = recall_tol < RECALL_GATE and not a.accept
            if rejected:
                if os.path.exists(hd_path):
                    os.remove(hd_path)
            else:
                Image.fromarray(rgba, "RGBA").save(hd_path)
            report.append({"rejected": bool(rejected), "frame": name, "key": f"{key:016x}", "iou": round(float(iou), 3),
                           "iou_tol": round(float(iou_tol), 3), "recall_tol": round(float(recall_tol), 3),
                           "shift": [dx, dy], "glow": True})
            continue
        # 和身体连着的部分（手里的剑、鞭）放宽到 10 个原版像素：AI 画的剑稍长、角度略偏，按 3 像素上限会被
        # 齐刷刷切掉只剩剑柄（2026-12-11 李逍遥 #8 #9）。和身体不连着的零碎仍按 3 像素切
        if not a.free:
            dist_o = ndimage.distance_transform_edt(~np.repeat(np.repeat(m1f, S, 0), S, 1))
            ext = fg_all[y0:y0 + h * S, x0:x0 + w * S] & (dist_o <= 10 * S)
            lab_e, ne = ndimage.label(ext, structure=np.ones((3, 3)))
            if ne:
                keep = np.unique(lab_e[fg & (lab_e > 0)])
                fg = fg | np.isin(lab_e, keep[keep > 0])
                Md = Md | fg
        # 质量门用「容差重合」：两边轮廓各外扩半个原版像素再算，单像素宽的腿、丝线不被误判
        r = max(1, S // 2)
        fgt = ndimage.binary_dilation(fg, iterations=r)
        Mt = ndimage.binary_dilation(Mf, iterations=r)
        iou_tol = (fgt & Mt).sum() / max((fgt | Mt).sum(), 1)
        # 覆盖率：原版轮廓有多少被 AI 画到（两边各放宽半个原版像素）。质量门看它——要拦的是 AI 漏画，
        # 出界已由 Md 限住，不该再扣分（细腿蜘蛛、丝线这类按重合度会被误拒）
        recall_tol = (fgt & Mt).sum() / max(Mt.sum(), 1)
        # 原版轮廓放大时做平滑（双三次后取 0.5），免得高清图边缘是 4x4 的台阶
        Msm = np.asarray(Image.fromarray((m1 * 255).astype(np.uint8)).resize(
            (w * S, h * S), Image.NEAREST if a.pixel else Image.BICUBIC)) > 127
        # 轮廓只用 AI 自己的前景（限制在原版轮廓外扩 1 个原版像素内），内部小洞补上。不再并上原版轮廓：
        # 引擎对有高清图的精灵已不画原版层（video_gpu.c AddInstance），高清透明处露出的是背景而不是原版像素，
        # 并上原版轮廓只会带来 4x4 台阶边（2026-12-11 用户指出「边缘没扣干净」）
        # 只补小洞（< 64 个高清像素，抠图噪点）；两腿之间这种大空隙是背景，不能补
        holes = ndimage.binary_fill_holes(fg) & ~fg
        lab_h, nh = ndimage.label(holes)
        if nh:
            sz = ndimage.sum(holes, lab_h, range(1, nh + 1))
            holes = np.isin(lab_h, 1 + np.where(sz < 64)[0])
        alpha = (fg | holes) & Md
        small_holes = alpha & ~fg
        free_bad = False
        if a.free:
            # 自由轮廓：在格子外扩一圈的范围里取 AI 画的整个人（Q 版大头会超出原版框）；
            # 太大就等比缩小塞进原版帧，脚底中点对准原版脚底中点
            m = (PAD // 2) * S
            ry0, rx0 = max(0, Y - m), max(0, X - m)
            ry1, rx1 = min(H * S, Y + h * S + m), min(W * S, X + w * S + m)
            reg = ai[ry0:ry1, rx0:rx1]
            fgc = fg_all[ry0:ry1, rx0:rx1]
            lab, nl = ndimage.label(fgc)
            if nl:
                sizes = ndimage.sum(fgc, lab, range(1, nl + 1))
                fgc = np.isin(lab, 1 + np.where(sizes >= max(sizes.max() * 0.05, 20))[0])
            ys, xs = np.where(fgc)
            oy, ox = np.where(M)
            cell = np.zeros((h * S, w * S, 3), np.float32)
            fg = np.zeros((h * S, w * S), bool)
            if len(ys) == 0:
                free_bad = True
            else:
                by0, by1, bx0, bx1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
                fig = np.dstack([reg[by0:by1, bx0:bx1], fgc[by0:by1, bx0:bx1] * 255.0]).clip(0, 255).astype(np.uint8)
                fh, fw = fig.shape[:2]
                sc = min(1.0, (h * S) / fh, (w * S) / fw)
                if sc < 1.0:
                    fig = np.asarray(Image.fromarray(fig, "RGBA").resize((max(1, int(fw * sc)), max(1, int(fh * sc))),
                                                                         Image.LANCZOS))
                    fh, fw = fig.shape[:2]
                feet_x = int(round((ox.min() + ox.max()) / 2))
                tx = int(np.clip(feet_x - fw // 2, 0, w * S - fw))
                ty = int(np.clip(oy.max() + 1 - fh, 0, h * S - fh))
                cell[ty:ty + fh, tx:tx + fw] = fig[..., :3]
                fg[ty:ty + fh, tx:tx + fw] = fig[..., 3] >= 128
                hr = (by1 - by0) / max(oy.max() - oy.min() + 1, 1)
                ar = fg.sum() / max(M.sum(), 1)
                free_bad = not (0.5 <= hr <= 1.6 and 0.3 <= ar <= 2.0)
            alpha = fg
            M = fg
        # 补洞处取最近的 AI 前景颜色（不再按原版轮廓补）
        out = cell.copy()
        M = alpha
        if not a.free and small_holes.any() and fg.any():
            fg_for_fill = fg & Md
            _, (iy, ix) = ndimage.distance_transform_edt(~fg_for_fill, return_indices=True)
            out[small_holes] = cell[iy[small_holes], ix[small_holes]]
        if False and (M & ~fg).any() and fg.any():
            _, (iy, ix) = ndimage.distance_transform_edt(~fg, return_indices=True)
            hole = M & ~fg
            out[hole] = cell[iy[hole], ix[hole]]
        # 前景边上偏品红的像素也换成最近的内部颜色（去品红杂边）
        inner = ndimage.binary_erosion(fg, iterations=2)
        if inner.any():
            _, (iy, ix) = ndimage.distance_transform_edt(~inner, return_indices=True)
            fringe = alpha & ~inner
            if a.key == "blue":
                pinkish = (out[..., 2] > out[..., 0] + 40) & (out[..., 2] > out[..., 1] + 40)   # 偏蓝杂边
            elif a.key == "green":
                pinkish = (out[..., 1] > out[..., 0] + 40) & (out[..., 1] > out[..., 2] + 40)   # 偏绿杂边
            else:
                pinkish = (out[..., 0] > out[..., 1] + 40) & (out[..., 2] > out[..., 1] + 40)
            fix = fringe & pinkish
            out[fix] = cell[iy[fix], ix[fix]]
        # 去品红溢色：品红底会染到头发、阴影和边缘。原版这里不是紫/品红色的像素，把 R、B 中
        # 高出 G 的「品红分量」去掉；边缘 6 个高清像素内一律去掉
        orig_rgb = np.repeat(np.repeat(pal[np.where(m1, img, 0)].astype(np.float32), S, 0), S, 1)
        orig_mag = np.minimum(orig_rgb[..., 0], orig_rgb[..., 2]) - orig_rgb[..., 1]
        spill = np.minimum(out[..., 0], out[..., 2]) - out[..., 1]
        edge = ~ndimage.binary_erosion(alpha, iterations=6)
        lum = out.mean(-1)
        # 暗部（阴影、黑发）最容易被品红底染成紫红：亮度 < 70 的也去溢色；紫色背心等较亮的本色不受影响
        r_, g_, b_ = out[..., 0], out[..., 1], out[..., 2]
        magenta_hue = (np.abs(r_ - b_) < 0.12 * np.maximum(r_, b_)) & (g_ < 0.35 * np.minimum(r_, b_))
        # 边缘 10 个高清像素内：凡偏紫红（R、B 都比 G 高 30 以上）而原版这里不是紫色的，一律去掉品红分量
        edge10 = ~ndimage.binary_erosion(alpha, iterations=10)
        pinkish = (r_ > g_ + 30) & (b_ > g_ + 30)
        rim = edge10 & pinkish & ((orig_mag < 20) | bool(a.free))
        k = np.where(edge | ((orig_mag < 20) & (not a.free)) | (lum < 70) | magenta_hue | rim, 1.0, 0.0) * (spill > 0)
        if a.key == "blue":
            # 蓝底：蓝不许超过红绿中较大者
            bsp = out[..., 2] - np.maximum(out[..., 0], out[..., 1])
            out[..., 2] -= np.clip(bsp, 0, None)
        elif a.key == "green":
            # 绿底：经典去绿——绿不许超过红蓝中较大者。角色没有大面积绿色（选绿底的前提）
            gsp = out[..., 1] - np.maximum(out[..., 0], out[..., 2])
            out[..., 1] -= np.clip(gsp, 0, None)
        else:
            out[..., 0] -= spill * k
            out[..., 2] -= spill * k
        # 颜色保真：AI 偶尔把角色颜色整体改掉（黑猿画成灰鼠、黑蜘蛛画成棕蜘蛛）。比较本帧 AI 与原版在
        # Lab 空间的平均色，差得离谱（ΔE>25；头像不做——新画风本身就会带来约 15 的色差）就把 AI 的颜色分布（均值、方差）拉回原版，细节保留
        import cv2
        m_o = M & alpha
        de = 0.0
        if m_o.sum() > 50:
            lab_o = cv2.cvtColor(np.clip(orig_rgb, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
            lab_a = cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
            # 各按自己的轮廓取均值：姿势和原版不完全重合时，按同一块区域比会把颜色整体拉偏（林月如 #3 变藏青）
            # 原版按原版自己的轮廓取（M 前面已被改成 AI 的轮廓：AI 图偏移或画大时会把原版轮廓外的 0 号黑色算进去，
            # 原版平均色被算得很暗，校色把浅色物件全压黑——2026-12-11 图标复查「鸡蛋画成深灰」的根因）
            Mo = np.repeat(np.repeat(m1, S, 0), S, 1)
            mo, ma = lab_o[Mo].mean(0), lab_a[alpha].mean(0)
            de = float(np.linalg.norm(mo - ma))
            if de > 25 and not a.portrait and not a.free and not a.no_colorfix:
                so, sa = lab_o[Mo].std(0) + 1, lab_a[alpha].std(0) + 1
                lab_a = (lab_a - ma) * (so / sa) + mo
                out = cv2.cvtColor(np.clip(lab_a, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)
        if a.match_color and m_o.sum() > 50:
            lab_o2 = cv2.cvtColor(np.clip(orig_rgb, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
            lab_a2 = cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
            lab_a2 += lab_o2[np.repeat(np.repeat(m1, S, 0), S, 1)].mean(0) - lab_a2[alpha].mean(0)
            out = cv2.cvtColor(np.clip(lab_a2, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)
        rgba = np.zeros((h * S, w * S, 4), np.uint8)
        if a.portrait or a.soft:
            # 头像在对话框里放得很大：边缘用色键半透明抠图 + 反算底色（tools/keymatte.py），
            # 不再是二值锯齿边和一圈品红像素（2026-12-11 用户指出女主角头像紫边、锯齿边）
            from keymatte import key_matte
            am, col = key_matte(cell.astype(np.float32), KEY, alpha)
            out = np.where((am < 1.0)[..., None], col, out)
            rgba[..., :3] = np.clip(out, 0, 255).astype(np.uint8)
            rgba[..., 3] = np.clip(am * 255, 0, 255).astype(np.uint8)
        else:
            rgba[..., :3] = np.clip(out, 0, 255).astype(np.uint8)
            rgba[..., 3] = alpha * 255
        # 质量门：轮廓重合太低（AI 漏画、整行错乱、极细的小帧）就不写高清图，引擎对这帧自动用原版像素，
        # 游戏里绝不出现画坏的帧；被拒的帧由 batch.py 换小图集重画
        hd_path = os.path.join(a.pack, f"{key:016x}.png")
        rejected = (free_bad if a.free else recall_tol < RECALL_GATE) and not a.accept
        if rejected:
            if os.path.exists(hd_path):
                os.remove(hd_path)
        else:
            Image.fromarray(rgba, "RGBA").save(hd_path)
        report.append({"rejected": bool(rejected), "frame": name, "key": f"{key:016x}", "iou": round(float(iou), 3),
                       "iou_tol": round(float(iou_tol), 3), "recall_tol": round(float(recall_tol), 3), "shift": [dx, dy],
                       "ai_missed_px": int((M & ~fg).sum()), "color_de": round(de, 1), "color_fixed": bool(de > 25 and not a.portrait and not a.free and not a.no_colorfix)})

    # 同一套精灵（一段动画）全有或全无：有一帧被拒，整套都不用高清图，免得动画里高清帧和原版帧交替闪
    bad_sets = {r["frame"].split("#")[0] for r in report if r["rejected"]}
    for r in report:
        if r["frame"].split("#")[0] in bad_sets and not r["rejected"]:
            r["rejected"] = True
            r["rejected_with_set"] = True
            p = os.path.join(a.pack, f"{r['key']}.png")
            if os.path.exists(p):
                os.remove(p)
    json.dump(report, open(os.path.join(a.work, "report.json"), "w"), ensure_ascii=False, indent=1)
    if a.pixel:
        # 同一次处理的所有帧共用一个 24 色调色板（只统计不透明像素，背景品红不参与），得到干净的色块
        keys = [r["key"] for r in report if not r["rejected"]]
        frames_px = [np.asarray(Image.open(os.path.join(a.pack, f"{k}.png"))) for k in keys]
        allpx = np.concatenate([f[f[..., 3] > 0][:, :3] for f in frames_px])
        pal_img = Image.fromarray(allpx[None].astype(np.uint8)).quantize(24, method=Image.Quantize.MEDIANCUT)
        for k, f in zip(keys, frames_px):
            q = np.asarray(Image.fromarray(f[..., :3]).quantize(palette=pal_img, dither=Image.Dither.NONE).convert("RGB"))
            Image.fromarray(np.dstack([q, f[..., 3]]).astype(np.uint8), "RGBA").save(os.path.join(a.pack, f"{k}.png"))
    ious = [r["iou"] for r in report]
    nrej = sum(r["rejected"] for r in report)
    print(f"{' '.join(a.specs)}: {len(report)} 帧；轮廓重合 均值 {np.mean(ious):.3f} 最低 {min(ious):.3f}；质量门拒绝 {nrej}")

    # 对比图：原版（最近邻放大）| 高清
    cmp_w = W * S
    cmpimg = Image.new("RGBA", (cmp_w, H * S * 2 + 8), (40, 40, 48, 255))
    cmpimg.paste(Image.fromarray(sheet).resize((W * S, H * S), Image.NEAREST), (0, 0))
    for (name, key, img), (x, y) in zip(frames, places):
        tp = os.path.join(a.pack, f"{key:016x}.png")
        if os.path.exists(tp):
            cmpimg.alpha_composite(Image.open(tp), (x * S, H * S + 8 + y * S))
    cmpimg.save(os.path.join(a.work, "cmp.png"))


if __name__ == "__main__":
    main()
