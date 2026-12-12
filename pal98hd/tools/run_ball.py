#!/usr/bin/env python3
"""物品图标高清重画（BALL.MKF，251 个，约 47x48 原版像素，2026-12-11）。
每次 9 个，提示词按图集里的位置列出每个图标对应的物品名（来自 SSS 对象表 + WORD），AI 才认得出是什么东西。
贴原版轮廓模式（不加 --free），品红底。用法：run_ball.py [起始号 结束号]"""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import rle_decode, rle_key  # noqa: E402
from repaint_sprites import layout  # noqa: E402

PY = os.path.join(ROOT, ".venv", "bin", "python")
NAMES = json.load(open(os.path.join(ROOT, "work", "ball_names.json"), encoding="utf-8"))
P = ("This sheet shows {n} separate item icons from the inventory of a 1990s Chinese fantasy RPG, on a flat magenta "
     "background, {where}. Redraw each icon IN PLACE as a finely painted modern HD game item icon: the same object, "
     "same silhouette, size, position, angle and colours as its original - keep light-coloured things light (white, "
     "cream, pale yellow, pale jade stay that bright; never darken an item), keep every part inside the original "
     "icon's bounds (nothing longer, larger or cut off), with real material detail (metal, wood, "
     "cloth, paper, jade, herbs, food), soft studio lighting, crisp clean edges, no pixelation, no blur, no text, no "
     "frame or background plate. Draw exactly {n} icons, nothing in the empty space.\n\nWhat each icon is:\n{items}\n\n"
     "Background pure flat magenta #FF00FF. Neutral lighting, no pink cast.")


def icon(n):
    raw = open(os.path.join(ROOT, "dump", "ball", f"{n:04d}.bin"), "rb").read()
    im = rle_decode(raw)
    return (raw, im) if im is not None and (im >= 0).any() else None


def run(ns, redo=False):
    items = []
    for n in ns:
        r = icon(n)
        if r and (REDO or not os.path.exists(os.path.join(ROOT, "pack", "hd2d", f"{rle_key(r[0]):016x}.png"))):
            items.append((f"ball:{n}", rle_key(r[0]), r[1], n))
    if not items:
        return ""
    W, H, places = layout([(a, b, c) for a, b, c, _ in items], 1.5)
    xs, ys = sorted({x for x, _ in places}), sorted({y for _, y in places})
    lines = []
    for (_, _, _, n), (x, y) in zip(items, places):
        nm = "、".join(NAMES.get(str(n), [])) or "an item (identify it from its shape)"
        lines.append(f"- Row {ys.index(y) + 1}, column {xs.index(x) + 1}: {nm}")
    where = "laid out in a grid, rows top to bottom, columns left to right" if len(ys) > 1 else "in one row, left to right"
    prompt = P.format(n=len(items), where=where, items="\n".join(lines))
    work = os.path.join(ROOT, "work", f"ball{'2' if REDO else ''}_{ns[0]:04d}")
    r = subprocess.run([PY, "tools/repaint_sprites.py", "pack/hd2d", work, *[a for a, _, _, _ in items], "--prompt", prompt,
                        "--match-color"],
                       cwd=ROOT, capture_output=True, text=True)
    return f"ball {ns[0]}–{ns[-1]}: " + (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:]])[-1]


REDO = False

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--redo":
        # 复查不合格 + 没高清的图标重画：python run_ball.py --redo 4 5 18 ...
        REDO = True
        ids = [int(x) for x in sys.argv[2:]]
        groups = [ids[i:i + 9] for i in range(0, len(ids), 9)]
    else:
        a, b = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 251)
        groups = [list(range(i, min(i + 9, b + 1))) for i in range(a, b + 1, 9)]
    with ThreadPoolExecutor(4) as ex:
        for res in ex.map(run, groups):
            if res:
                print(res, flush=True)
