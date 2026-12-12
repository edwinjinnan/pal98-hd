#!/usr/bin/env python3
"""场景 Q 版人物按逐帧描述重画（2026-12-11：核对出 119 套背影露脸、画错人、道具丢失）。
描述在 work/qfix/<NNNN>.json（who / not / frames）。每套按帧序每 3 帧一组（大致一个方向一组）：
先画第一组，其余组带上第一组画好的高清帧当参考图（--ref）并行画，保证同一个人。
用法：run_qfix.py <前缀> <块号...>"""
import io
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import rle_decode, rle_key, sprite_frames  # noqa: E402
from repaint_sprites import layout  # noqa: E402

PY = os.path.join(ROOT, ".venv", "bin", "python")

BASE = (
    "This sheet shows {n} sprite(s) of the same subject from a field map of a 1990s Chinese fantasy RPG (seen from "
    "above at an oblique angle), on a flat magenta background, placed {where}. Redraw each sprite as a finely painted "
    "modern HD-2D style sprite: a PERSON becomes a finely painted CHIBI character about 3 heads tall (big head, small "
    "body, clean anime face, crisp outlines, detailed hair, clothing folds and accessories, soft cel shading, sharp "
    "edges, not blurry, not pixelated); animals, monsters, objects and effects keep their own shape and proportions "
    "with the same fine painted detail.\n\nSubject: {who}\n\nWhat each sprite shows:\n{frames}\n\n"
    "Strict requirements:\n"
    "- Keep each sprite's facing direction exactly as described. In a back view we see only the back of the head and "
    "the back of the body: never show eyes, face or chest in a back view.\n"
    "- Keep the pose, action, held items and number of people/creatures exactly as described.\n"
    "- {not}\n"
    "- Same design and colours in every sprite. Each sprite stays where it is, feet or base on the same spot, fitting "
    "inside the original sprite's area. Keep small soft dark grey shadows under feet.\n"
    "- No text unless described. Background pure flat magenta #FF00FF. Neutral white lighting, no pink cast."
)


def frames_of(n):
    return sprite_frames(open(os.path.join(ROOT, "dump", "mgo", f"{n:04d}.bin"), "rb").read()) or []


def positions(n, idx):
    fr = frames_of(n)
    items, keys, seen = [], [], set()
    for i in idx:
        img = rle_decode(fr[i])
        k = rle_key(fr[i])
        if img is None or not (img >= 0).any() or k in seen:
            continue
        seen.add(k)
        items.append((f"mgo:{n}#{i}", k, img))
        keys.append(i)
    if not items:
        return [], [], ""
    W, H, places = layout(items, 1.5)
    xs = sorted({x for x, _ in places})
    ys = sorted({y for _, y in places})
    names = []
    for x, y in places:
        c, r = xs.index(x), ys.index(y)
        if len(xs) == 1 and len(ys) == 1:
            names.append("The sprite")
        elif len(ys) == 1:
            names.append(["Left", "Middle", "Right", "Fourth"][c] + " sprite" if len(xs) <= 4 else f"Sprite {c + 1} from the left")
        elif len(xs) == 1:
            names.append(["Top", "Middle", "Bottom", "Fourth"][r] + " sprite")
        else:
            names.append(f"Row {r + 1}, column {c + 1} sprite")
    where = ("as one sprite" if len(keys) == 1 else "side by side in one row, left to right" if len(ys) == 1 else
             "stacked in one column, top to bottom; keep them stacked" if len(xs) == 1 else "in a grid, rows top to bottom")
    return keys, names, where


def prompt(n, d, idx):
    keys, names, where = positions(n, idx)
    fd = d["frames"]
    body = "\n".join(f"- {names[k]}: {fd.get(str(i), '')}" for k, i in enumerate(keys))
    return keys, BASE.format(n=len(keys), where=where, who=d["who"], frames=body, not_=d.get("not", ""),
                             **{"not": d.get("not", "") or "Do not change who or what the subject is."})


def run_group(n, d, idx, work, ref=None):
    keys, p = prompt(n, d, idx)
    if not keys:
        return None
    spec = [f"mgo:{n}#{i}-{i}" for i in keys]
    cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", work, *spec, "--free", "--prompt", p]
    if ref:
        cmd += ["--ref", ref]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:]])[-1]


def ref_png(n, keys, out):
    """第一组画好的高清帧拼成一张参考图（品红底）。"""
    fr = frames_of(n)
    ims = []
    for i in keys:
        p = os.path.join(ROOT, "pack", "hd2d", f"{rle_key(fr[i]):016x}.png")
        if os.path.exists(p):
            ims.append(Image.open(p).convert("RGBA"))
    if not ims:
        return None
    W = sum(im.width for im in ims) + 20 * (len(ims) + 1)
    H = max(im.height for im in ims) + 40
    s = Image.new("RGBA", (W, H), (255, 0, 255, 255))
    x = 20
    for im in ims:
        s.alpha_composite(im, (x, 20))
        x += im.width + 20
    s.convert("RGB").save(out)
    return out


def one(prefix, n):
    d = json.load(open(os.path.join(ROOT, "work", "qfix", f"{n:04d}.json"), encoding="utf-8"))
    idx = sorted(int(k) for k in d["frames"])
    groups = [idx[i:i + 3] for i in range(0, len(idx), 3)]
    out = [f"mgo:{n} 组1: " + str(run_group(n, d, groups[0], os.path.join(ROOT, "work", f"{prefix}_{n:04d}_0")))]
    ref = ref_png(n, groups[0], os.path.join(ROOT, "work", f"{prefix}_{n:04d}_ref.png"))
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda g: run_group(n, d, g[1], os.path.join(ROOT, "work", f"{prefix}_{n:04d}_{g[0]}"), ref),
                          list(enumerate(groups))[1:]))
    out += [f"mgo:{n} 组{k + 2}: {r}" for k, r in enumerate(res)]
    return "\n".join(out)


if __name__ == "__main__":
    prefix = sys.argv[1]
    ns = [int(x) for x in sys.argv[2:]]
    with ThreadPoolExecutor(3) as ex:
        for r in ex.map(lambda n: one(prefix, n), ns):
            print(r, flush=True)
