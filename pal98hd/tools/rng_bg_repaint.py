#!/usr/bin/env python3
"""过场动画（RNG）省钱高清化：固定背景交给 GPT 照原画重画一张高清大图，每帧只把「动的东西」（人物、剑光、地面裂痕、
闪烁的点）从该帧超分图里抠出来叠回去。背景不再是超分的糊图，又不用逐帧重画（逐帧重画会闪）。

原理：RNG 是在第 0 帧上逐帧改像素的动画。镜头不动的段，一帧里和第 0 帧不同的像素就是「动的东西」
（段 1 每帧最多 6.5%）。第 0 帧本身是干净背景（还没有人物出场）。

步骤（段 s）：
1. 干净宽背景：现有宽底板 plate.jpg（1920x960）中间 1280x800 换成第 0 帧超分图 → 参考图。
2. GPT 照参考图重画（压成 1536x1024 送进去，回来再拉回 1920x960），ECC 仿射对齐回参考图。→ work/rng_bg/<段>/plate_hd.png
3. 每帧：原版编号图与第 0 帧不同的像素 → 蒙版（膨胀 1 像素，放大 4 倍，羽化）；
   帧 = 新底板中间部分 ×(1−蒙版) + 该帧超分图 ×蒙版。覆盖 pack/hd2d/rng/<段>/<帧>.jpg，plate.jpg 换成新底板。
   原文件先备份到 work/rng_bg/<段>/backup/（只备份一次）。
用法：rng_bg_repaint.py 段号 [--reuse] [--base 帧号]（--reuse：已有 GPT 图就不重画，只重新合成）
环境：先 . ~/pal98-hd/.imgenv && export IMG_KEY IMG_URL"""
import io
import os
import shutil
import sys

import cv2
from scipy import ndimage
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from align import align  # noqa: E402
from imgapi import DEFAULT_MODEL, edit  # noqa: E402
from rng_decode import decode_segment  # noqa: E402

W, H, X0, Y0 = 1920, 960, 320, 80      # 宽底板尺寸与安全区（1280x800）在其中的位置，与 rng_plates.py 相同
PROMPT = ("Repaint this picture as a high-resolution, finely detailed hand-painted background for a 2D fantasy RPG "
          "cutscene, in the style of a modern HD-2D game: rich texture, crisp detail, soft painterly lighting. "
          "This is a faithful remake: keep exactly the same composition, layout, perspective and colours — every "
          "rock, tree, bush, crack, mountain, cloud, star and the moon stay in the same place with the same shape "
          "and size. Any people or creatures in the picture stay exactly as they are, same pose and place. "
          "Only add detail and quality. Do not add or remove anything; no text, no border.")


def figure_layer(seg, frames, base=0):
    """高清人物层（tools/rng_fig.py 抽姿势、repaint_sprites.py rngpose 重画，结果在 work/rng_fig/<段>/hd1/）。
    返回 {帧号: (原版人物蒙版 200x320 bool, 高清人物 RGBA, 高清 x, 高清 y, 挡在人前面的特效像素 200x320 bool)}；没做人物重画的段返回空。
    人物单独出现的帧直接查 frames.json；和特效混在一起的帧，在上一帧位置附近逐个姿势按像素比对，
    人物身体像素相同的比例 ≥ 0.6 才算找到（找不到的帧人物仍用超分图）。
    高清人物只保留「身体」：原版姿势里的紫色特效像素（旋转拖影、脚下紫气）不算身体，留给超分图，
    否则 AI 会把它们画成黑色块（2026-12-11 段 1 实测）。"""
    import json
    fd = os.path.join(ROOT, "work", "rng_fig", f"{seg:04d}")
    hdd = os.path.join(fd, "hd1")
    if not os.path.isdir(hdd):
        return {}
    from palfmt import read_palettes
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", f"{PALS.get(seg, 0):04d}.bin"), "rb").read())
    pal = pal.astype(np.int16)
    poses = json.load(open(os.path.join(fd, "poses.json")))
    known = {int(k): v for k, v in json.load(open(os.path.join(fd, "frames.json"))).items()}
    lib = []
    for k in range(len(poses)):
        idx = np.load(os.path.join(fd, f"pose_{k:03d}.npy"))
        op = idx >= 0
        rgb = pal[np.clip(idx, 0, 255)]
        purple = (rgb[..., 2] > rgb[..., 1] + 40) & (rgb[..., 0] > rgb[..., 1] + 10)
        body = op & ~purple
        p = os.path.join(hdd, f"{k:016x}.png")
        hdimg = np.asarray(Image.open(p).convert("RGBA")).copy() if os.path.exists(p) else None
        if hdimg is not None:
            # 身体蒙版放大到高清尺寸、外扩 2 个原版像素、羽化，乘到高清人物的透明度上
            bm = cv2.dilate(body.astype(np.uint8), np.ones((5, 5), np.uint8))
            bm = cv2.resize(bm.astype(np.float32), (hdimg.shape[1], hdimg.shape[0]), interpolation=cv2.INTER_NEAREST)
            bm = cv2.GaussianBlur(bm, (0, 0), 2.0)
            hdimg[..., 3] = (hdimg[..., 3].astype(np.float32) * bm).astype(np.uint8)
        lib.append((idx, op, body, hdimg))
    out, prev = {}, None
    for f in sorted(frames):
        fi = frames[f]
        hit, hold = None, None
        frgb = pal[fi]
        # 这一帧的特效色像素（紫色光带、很亮的白光、蓝色剑光）：挡在人前面的部分比对时不算，合成时再盖回人上面
        effF = (((frgb[..., 2] > frgb[..., 1] + 40) & (frgb[..., 0] > frgb[..., 1] + 10))
                | (frgb.sum(-1) > 600) | (frgb[..., 2] > frgb[..., 0] + 90))
        if f in known:
            hit = (known[f]["pose"], known[f]["x"], known[f]["y"])
        elif prev is not None:
            best = (0.0, None)
            px, py = prev
            R = 6
            nb = [known[g] for g in (f - 1, f + 1) if g in known]
            if len(nb) == 2:
                # 前后帧都认出了人：人飞得快（段 1 开头一帧 15 像素），以前后两帧位置的中点为中心、放大范围找
                px, py = (nb[0]["x"] + nb[1]["x"]) // 2, (nb[0]["y"] + nb[1]["y"]) // 2
                R = 12
            for k, (idx, op, body, hdimg) in enumerate(lib):
                if hdimg is None or body.sum() < 50:
                    continue
                h, w = idx.shape
                for dy in range(-R, R + 1):
                    for dx in range(-R, R + 1):
                        x, y = px + dx, py + dy
                        if x < 0 or y < 0 or x + w > 320 or y + h > 200:
                            continue
                        vis = body & ~effF[y:y + h, x:x + w]
                        nv = vis.sum()
                        if nv < 0.4 * body.sum():
                            continue
                        r = (fi[y:y + h, x:x + w][vis] == idx[vis]).sum() / nv
                        if r > best[0]:
                            best = (r, (k, x, y))
            # 前后都认出了人的短缺口（1–2 帧）门槛放低到 0.4：否则人物每隔几帧在高清和超分之间切一次，一闪一闪
            # （2026-12-11 段 1 第 26/30/34/38/42 帧）。长缺口（人被大团特效吞没）仍要 0.6，免得把人画到光团上面
            gap = (f - 1 in known or f - 2 in known) and (f + 1 in known or f + 2 in known)
            if best[0] >= (0.4 if gap else 0.6):
                hit = best[1]
            elif len(nb) == 2:
                # 单帧缺口、姿势库里没有：沿用上一帧的姿势放在前后中点。这一帧原版人物所在的整块区域（前后两帧人物框的并集）
                # 都不取超分图，免得原版人物和高清人物叠出重影
                k0 = nb[0]["pose"]
                hit = (k0, px, py)
                hold = []
                for v in nb:
                    ph, pw = lib[v["pose"]][0].shape
                    hold.append((v["x"], v["y"], v["x"] + pw, v["y"] + ph))
        if hit is None:
            continue
        k, x, y = hit
        idx, op, body, hdimg = lib[k]
        if hdimg is None:
            continue
        prev = (x, y)
        h, w = idx.shape
        m = np.zeros((200, 320), bool)
        if hold:
            x0 = max(min(b[0] for b in hold) - 2, 0); y0 = max(min(b[1] for b in hold) - 2, 0)
            x1 = min(max(b[2] for b in hold) + 2, 320); y1 = min(max(b[3] for b in hold) + 2, 200)
            m[y0:y1, x0:x1] = fi[y0:y1, x0:x1] != frames[base][y0:y1, x0:x1]
        m[y:y + h, x:x + w] |= cv2.dilate(body.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        front = np.zeros((200, 320), bool)
        front[y:y + h, x:x + w] = body & effF[y:y + h, x:x + w]
        m &= ~front
        # 高清人物图比原版姿势框大（AI 可以出界一点）：按中心对齐放回
        hh, hw = hdimg.shape[:2]
        out[f] = (m, hdimg, x * 4 + (w * 4 - hw) // 2, y * 4 + (h * 4 - hh) // 2, front)
    return out


PALS = {3: 2, 6: 3, 7: 6, 10: 8}           # 段 → 调色板（rng_decode.py 的 PALETTE，其余段 0）


def shift(a, dx, dy, fill):
    """整体平移：out[y, x] = a[y + dy, x + dx]，移出范围的地方填 fill。返回 (结果, 有效蒙版)。"""
    h, w = a.shape[:2]
    out = np.full_like(a, fill)
    valid = np.zeros((h, w), bool)
    ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
    xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
    out[yd, xd] = a[ys, xs]
    valid[yd, xd] = True
    return out, valid


def repaint(ref, ai_path, reuse, desc):
    """GPT 照参考图重画（压成 1536x1024 送、拉回原尺寸）→ 仿射对齐 → 低频明暗色调锁回原画。"""
    h, w = ref.shape[:2]
    if not (reuse and os.path.exists(ai_path)):
        b = io.BytesIO()
        Image.fromarray(ref).resize((1536, 1024), Image.LANCZOS).save(b, "PNG")
        open(ai_path, "wb").write(edit(b.getvalue(), PROMPT + (" " + desc if desc else ""), "1536x1024", DEFAULT_MODEL))
    ai = np.asarray(Image.open(ai_path).convert("RGB").resize((w, h), Image.LANCZOS))
    hd, rep = align(ref, ai, flow=False)
    # 明暗色调锁回原画：GPT 常把夜景画亮、画成白天色调；只要它加的细节，低频（大块明暗、颜色）用原画的。
    # 不锁的话，每帧从超分图抠回来的裂痕、人物边缘在亮背景上是一块块暗斑（2026-12-11 段 1 实测）。
    s = 16.0
    hdf, rf = hd.astype(np.float32), ref.astype(np.float32)
    hd = np.clip(hdf + cv2.GaussianBlur(rf, (0, 0), s) - cv2.GaussianBlur(hdf, (0, 0), s) + 0.5, 0, 255).astype(np.uint8)
    print("  对齐", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in rep.items()})
    return hd


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("seg", type=int)
    ap.add_argument("--reuse", action="store_true", help="已有 GPT 图就不重画，只重新合成")
    ap.add_argument("--base", type=int, default=0,
                    help="干净背景用第几帧（默认 0）。段 0 第 0 帧人已经站在画面里，最后一帧人掉进洞、画面空了，用 64")
    ap.add_argument("--shots", default=None,
                    help="分镜头：起-止:基准帧,…（如段 4「0-21:0,22-40:22」），每个镜头各自重画一张背景")
    ap.add_argument("--noplate", action="store_true",
                    help="不做宽底板：只重画 1280x800 的帧画面，plate.jpg 不动/不写。镜头在动的段（引擎放大裁边）、"
                         "段 8（底板是纯黑）用")
    ap.add_argument("--track", action="store_true",
                    help="镜头有平移（段 3、7）：每帧相对基准帧的整像素位移用相位相关估计，背景跟着移")
    ap.add_argument("--desc", default="", help="接在提示词后的画面说明")
    a = ap.parse_args()
    seg = a.seg
    pd = os.path.join(ROOT, "pack", "hd2d", "rng", f"{seg:04d}")
    wd = os.path.join(ROOT, "work", "rng_bg", f"{seg:04d}")
    bk = os.path.join(wd, "backup")
    os.makedirs(wd, exist_ok=True)
    if not os.path.isdir(bk):
        shutil.copytree(pd, bk)
    from palfmt import read_palettes
    pal = read_palettes(open(os.path.join(ROOT, "dump", "pat", f"{PALS.get(seg, 0):04d}.bin"), "rb").read())[0]
    pal16 = pal.astype(np.int16)
    frames = dict(decode_segment(os.path.join(ROOT, "dump", "rng", f"{seg:04d}")))
    allk = sorted(frames)
    if a.shots:
        shots = []
        for part in a.shots.split(","):
            r, b_ = part.split(":")
            s0, s1 = map(int, r.split("-"))
            shots.append((s0, s1, int(b_)))
    else:
        shots = [(allk[0], allk[-1], a.base)]
    plate_mode = not a.noplate and os.path.exists(os.path.join(bk, "plate.jpg"))
    k3 = np.ones((3, 3), np.uint8)
    n, area = 0, []
    for s0, s1, base in shots:
        ks = [k for k in allk if s0 <= k <= s1]
        f0 = np.asarray(Image.open(os.path.join(bk, f"{base:04d}.jpg")).convert("RGB"))
        ai_path = os.path.join(wd, "ai.png" if len(shots) == 1 else f"ai_{base:04d}.png")
        if plate_mode:
            # 1. 干净宽背景（参考图）：宽底板中间换成基准帧超分图
            ref = np.asarray(Image.open(os.path.join(bk, "plate.jpg")).convert("RGB")).copy()
            ref[Y0:Y0 + 800, X0:X0 + 1280] = f0
            hd = repaint(ref, ai_path, a.reuse, a.desc)
            Image.fromarray(hd).save(os.path.join(wd, "plate_hd.png"))
            bg = hd[Y0:Y0 + 800, X0:X0 + 1280].astype(np.float32)
        else:
            hd = repaint(f0.copy(), ai_path, a.reuse, a.desc)
            Image.fromarray(hd).save(os.path.join(wd, f"bg_{base:04d}.png"))
            bg = hd.astype(np.float32)
        idx0 = frames[base]
        # 镜头位移（原版像素，整数）：帧 f 的 (x+dx, y+dy) 对应基准帧的 (x, y)
        offs = {k: (0, 0) for k in ks}
        if a.track:
            g0 = cv2.cvtColor(pal[idx0], cv2.COLOR_RGB2GRAY).astype(np.float32)
            for k in ks:
                (dx, dy), _ = cv2.phaseCorrelate(g0, cv2.cvtColor(pal[frames[k]], cv2.COLOR_RGB2GRAY).astype(np.float32))
                offs[k] = (int(round(dx)), int(round(dy)))
            print(f"  镜头位移范围 x {min(o[0] for o in offs.values())}..{max(o[0] for o in offs.values())} "
                  f"y {min(o[1] for o in offs.values())}..{max(o[1] for o in offs.values())}")
        # 对齐到基准帧坐标的编号图（移出画面的地方 -1）
        alig = {}
        for k in ks:
            dx, dy = offs[k]
            alig[k] = shift(frames[k].astype(np.int16), dx, dy, -1)[0]
        figs = figure_layer(seg, frames, base) if not a.track else {}
        toggles = np.zeros(idx0.shape, np.int32)      # 每个像素整段里相邻帧之间变了几次
        back = np.zeros(idx0.shape, np.int32)         # 第一次变化之后，又回到基准帧颜色的帧数
        after = np.zeros(idx0.shape, np.int32)        # 第一次变化之后的帧数
        seen = np.zeros(idx0.shape, bool)
        for a_, b_ in zip(ks, ks[1:]):
            toggles += alig[a_] != alig[b_]
        for k_ in ks:
            same = alig[k_] == idx0
            seen |= ~same
            after += seen
            back += seen & same
        noisy = (toggles >= 6) & (back >= 0.3 * np.maximum(after, 1))
        for f in ks:
            src = os.path.join(bk, f"{f:04d}.jpg")
            if not os.path.exists(src):
                continue
            cur = alig[f]
            m = (cur != idx0).astype(np.uint8)
            # 去零星噪点：原版树叶、草丛每帧有零散一两个像素在变（编码噪声，不是动作；段 1 右侧树每帧平均 123 个，
            # 90% 的点 ≤ 3 像素）。把它们从超分图抠回来，GPT 画的叶子上就一闪一闪（2026-12-11 用户发现）。
            # 判据一：变化前后每个颜色通道差 < 28，且这个像素整段翻动 ≥ 6 次、从第一次变化起有 ≥ 30% 的帧又回到原色
            # （裂痕是一点点长出来的，也会变好几次，但长出来以后就不再回到原色；只看色差时门槛 20 裂痕区少 29% 像素，
            # 只看翻动次数时第 410 帧裂痕的红边被抹掉）。判据二：挨得近的算一团（外扩 1 像素再连通），一团不到 12 个不算
            g1 = pal16[np.clip(cur, 0, 255)]
            small = (np.abs(pal16[idx0] - g1).max(-1) < 28) & noisy & (cur >= 0)
            m[small] = 0
            lab, nl = ndimage.label(cv2.dilate(m, k3), structure=np.ones((3, 3)))
            if nl:
                cnt = ndimage.sum(m, lab, range(1, nl + 1))
                m[np.isin(lab, np.nonzero(cnt < 12)[0] + 1)] = 0
            m[cur < 0] = 1                                # 镜头移出来的边：基准帧里没有，只能用超分图
            fig = figs.get(f)
            if fig is not None:
                m[fig[0]] = 0                     # 原版人物所在的像素不再取超分图，交给高清人物（盖不到的露底板）
            # 先闭运算补上点状纹理之间的空隙再外扩：裂痕在原版是一片稀疏的暗点，直接放大羽化，点之间漏出 GPT 画的地面，
            # 裂痕被冲淡、红边没了（2026-12-11 段 1 第 410 帧）。补成整片后从超分图整块取
            m = cv2.dilate(cv2.morphologyEx(m, cv2.MORPH_CLOSE, k3), k3)
            area.append(m.mean())
            mm = cv2.resize(m.astype(np.float32), (1280, 800), interpolation=cv2.INTER_NEAREST)
            mm = cv2.GaussianBlur(mm, (0, 0), 2.0)[..., None]
            sr_raw = np.asarray(Image.open(src).convert("RGB")).astype(np.float32)
            dx, dy = offs[f]
            sr = shift(sr_raw, 4 * dx, 4 * dy, 0)[0] if (dx or dy) else sr_raw
            out = bg * (1 - mm) + sr * mm
            if fig is not None:
                _, rgba, hx, hy, front = fig
                h, w = rgba.shape[:2]
                x0, y0, x1, y1 = max(hx, 0), max(hy, 0), min(hx + w, 1280), min(hy + h, 800)
                if x1 > x0 and y1 > y0:
                    part = rgba[y0 - hy:y1 - hy, x0 - hx:x1 - hx].astype(np.float32)
                    al = part[..., 3:] / 255.0
                    out[y0:y1, x0:x1] = out[y0:y1, x0:x1] * (1 - al) + part[..., :3] * al
                if front.any():
                    # 原版里挡在人前面的光带、剑光盖回到高清人物上面
                    fm = cv2.resize(front.astype(np.float32), (1280, 800), interpolation=cv2.INTER_NEAREST)
                    fm = cv2.GaussianBlur(fm, (0, 0), 1.5)[..., None]
                    out = out * (1 - fm) + sr * fm
            if dx or dy:
                # 从基准帧坐标移回该帧坐标；移出来的空边用该帧超分图
                out, v = shift(out, -4 * dx, -4 * dy, 0)
                out[~v] = sr_raw[~v]
            Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8)).save(os.path.join(pd, f"{f:04d}.jpg"), quality=92)
            n += 1
        if plate_mode:
            Image.fromarray(hd).save(os.path.join(pd, "plate.jpg"), quality=92)
    print(f"段 {seg}: 合成 {n} 帧，动的部分平均占 {np.mean(area) * 100:.1f}%、最多 {np.max(area) * 100:.1f}%"
          + (f"，新底板 -> {pd}/plate.jpg" if plate_mode else "（无宽底板）"))


if __name__ == "__main__":
    main()
