#!/usr/bin/env python3
"""技能特效序列帧（FIRE.MKF）高清重画（2026-12-11）。
每套的方式和描述在 work/fire/<NNNN>.json（mode: glow 黑底发光 / solid 品红底实体 / skip，desc 英文描述）。
帧大（中位约 140x145 原版像素，最大整屏），按面积分批：每批总面积不超过约 16 万原版像素、最多 8 帧，
顺序不变；先画第一批，其余批带第一批的结果当参考图并行画，保证同一套颜色风格一致。
用法：run_fire.py <套号...>"""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import rle_decode, rle_key, sprite_frames  # noqa: E402

PY = os.path.join(ROOT, ".venv", "bin", "python")
GLOW = ("This sheet shows {n} frame(s) of one spell-effect animation from a 1990s Chinese fantasy RPG battle, on a pure "
        "black background, laid out in a grid in playback order. Redraw every frame as a high-quality modern HD-2D game "
        "visual effect: crisp, luminous, finely detailed energy with bright cores and coloured glow, smooth gradients, "
        "fine sparks where fitting, no pixelation, no blur smear.\n\nEffect: {desc}\n\nKeep each frame's shape, size, "
        "position and progression exactly as in its original frame (same silhouette and extent, frame by frame), so the "
        "animation plays the same. Pure black #000000 background everywhere outside the effect; no ground, no scenery, "
        "no text, no characters unless described.")
SOLID = ("This sheet shows {n} frame(s) of one spell-effect animation from a 1990s Chinese fantasy RPG battle, on a flat "
         "magenta background, laid out in a grid in playback order. Redraw every frame as a finely painted modern HD-2D "
         "game sprite: detailed textures, clean outlines, soft cel shading, sharp edges, no pixelation, no blur.\n\n"
         "Effect: {desc}\n\nKeep each frame's shape, size, position and progression exactly as in its original frame "
         "(same silhouette and extent), so the animation plays the same. Background pure flat magenta #FF00FF; no "
         "ground, no scenery, no text. Neutral lighting, no pink cast.")


def frames(n):
    fr = sprite_frames(open(os.path.join(ROOT, "dump", "fire", f"{n:04d}.bin"), "rb").read()) or []
    out, seen = [], set()
    for i, f in enumerate(fr):
        im = rle_decode(f)
        k = rle_key(f)
        if im is None or not (im >= 0).any() or k in seen:
            continue
        seen.add(k)
        out.append((i, k, im.shape[0] * im.shape[1]))
    return out


def batches(fs):
    out, cur, area = [], [], 0
    for f in fs:
        if cur and (area + f[2] > 160000 or len(cur) >= 8):
            out.append(cur)
            cur, area = [], 0
        cur.append(f)
        area += f[2]
    if cur:
        out.append(cur)
    return out


def run(n, d, batch, tag, ref=None):
    p = (GLOW if d["mode"] == "glow" else SOLID).format(n=len(batch), desc=d["desc"])
    if ref:
        p += ("\nThe other image shows earlier frames of this same effect already redrawn correctly: keep exactly the "
              "same colours, style and level of detail.")
    work = os.path.join(ROOT, "work", f"fx_{n:04d}_{tag}")
    cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", work, *[f"fire:{n}#{i}-{i}" for i, _, _ in batch],
           "--prompt", p, "--key", "black" if d["mode"] == "glow" else "magenta"]
    if ref:
        cmd += ["--ref", ref]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return f"fire:{n} 批{tag}: " + (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:]])[-1]


def ref_png(n, d, batch, out):
    ims = [Image.open(p).convert("RGBA") for p in
           (os.path.join(ROOT, "pack", "hd2d", f"{k:016x}.png") for _, k, _ in batch[:4]) if os.path.exists(p)]
    if not ims:
        return None
    for im in ims:
        im.thumbnail((512, 512))
    W = sum(im.width for im in ims) + 20 * (len(ims) + 1)
    H = max(im.height for im in ims) + 40
    s = Image.new("RGBA", (W, H), (0, 0, 0, 255) if d["mode"] == "glow" else (255, 0, 255, 255))
    x = 20
    for im in ims:
        s.alpha_composite(im, (x, 20))
        x += im.width + 20
    s.convert("RGB").save(out)
    return out


def one(n):
    p = os.path.join(ROOT, "work", "fire", f"{n:04d}.json")
    if not os.path.exists(p):
        return f"fire:{n} 没有描述，跳过"
    d = json.load(open(p, encoding="utf-8"))
    if d.get("mode") == "skip":
        return f"fire:{n} skip（{d.get('note', '')}）"
    bs = batches(frames(n))
    out = [run(n, d, bs[0], 0)]
    ref = ref_png(n, d, bs[0], os.path.join(ROOT, "work", f"fx_{n:04d}_ref.png"))
    with ThreadPoolExecutor(4) as ex:
        out += list(ex.map(lambda t: run(n, d, t[1], t[0], ref), list(enumerate(bs))[1:]))
    return "\n".join(out)


if __name__ == "__main__":
    ns = [int(x) for x in sys.argv[1:]]
    with ThreadPoolExecutor(3) as ex:
        for r in ex.map(one, ns):
            print(r, flush=True)
