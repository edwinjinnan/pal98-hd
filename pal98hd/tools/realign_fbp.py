#!/usr/bin/env python3
"""一次性修复（2026-12-11）：repaint_fbp.py 当初对齐时带局部光流，可能把战斗背景、插画拧弯（同地图「融化」问题）。
对 work/fbp<N>（战斗背景，调色板 0）和 work/fbp_art/<N>（插画，调色板见 work/fbp_art.tsv）复用已画好的 AI 原图，
只做整体仿射重新对齐，和包里现有高清图比：差别大的就是当初用了光流（或后来又修过字）。
用法：realign_fbp.py [--write] [号...]（不带 --write 只报告；--write 写回，旧图备份到 work/mapfix/fbp_backup/）"""
import os, shutil, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from align import align  # noqa: E402
from palfmt import fnv_key, read_palettes  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
S = 4


def jobs():
    pals = {}
    for line in open(os.path.join(ROOT, "work", "fbp_art.tsv"), encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if len(f) >= 2 and f[0].isdigit():
            pals[int(f[0])] = int(f[1])
    out = []
    for n in range(6, 60):
        if os.path.exists(os.path.join(ROOT, "work", f"fbp{n}", "ai.png")):
            out.append((n, 0, os.path.join(ROOT, "work", f"fbp{n}")))
    for n, p in sorted(pals.items()):
        if n == 2:      # 主菜单首图已由 title_wide.py 整幅重画
            continue
        w = os.path.join(ROOT, "work", "fbp_art", str(n))
        if os.path.exists(os.path.join(w, "ai.png")):
            out.append((n, p, w))
    return out


def one(n, p, w):
    raw = open(os.path.join(ROOT, "dump", "fbp", f"{n:04d}.bin"), "rb").read()
    key = fnv_key(raw)
    pal, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", f"{p:04d}.bin"), "rb").read())
    rgb = pal[np.frombuffer(raw, np.uint8).reshape(200, 320)]
    cw, ch = 1536, 1024
    k = min(cw / 320, ch / 200)
    bw, bh = int(320 * k), int(200 * k)
    ox, oy = (cw - bw) // 2, (ch - bh) // 2
    ai = Image.open(os.path.join(w, "ai.png")).convert("RGB").resize((cw, ch), Image.LANCZOS)
    hd = ai.crop((ox, oy, ox + bw, oy + bh)).resize((320 * S, 200 * S), Image.LANCZOS)
    # 只做整体仿射、不做局部光流（光流把地图墙面拧成波浪）；在 AI 整张画布上位移，空位取画布上真画的内容（不贴错位条）
    f = 320 * S / bw
    canvas = np.asarray(ai.resize((round(cw * f), round(ch * f)), Image.LANCZOS))
    new, rep = align(np.repeat(np.repeat(rgb, S, 0), S, 1), np.asarray(hd), flow=False, full=(canvas, ox * f, oy * f))
    path = os.path.join(ROOT, "pack", "hd2d", f"{key:016x}.png")
    cur = np.asarray(Image.open(path).convert("RGB")).astype(int)
    diff = np.abs(cur - new.astype(int)).max(-1)
    return key, path, new, float((diff > 24).mean()), rep


if __name__ == "__main__":
    write = "--write" in sys.argv
    only = {int(x) for x in sys.argv[1:] if x.isdigit()}
    for n, p, w in jobs():
        if only and n not in only:
            continue
        key, path, new, frac, rep = one(n, p, w)
        line = f"FBP {n:3d} 调色板 {p}：与现有高清图差 >24 的像素占 {frac:.1%}"
        if write:
            b = os.path.join(ROOT, "work", "mapfix", "fbp_backup")
            os.makedirs(b, exist_ok=True)
            if not os.path.exists(os.path.join(b, os.path.basename(path))):
                shutil.copy2(path, b)
            aip = path[:-4] + ".ai.png"     # 题诗插画：<指纹>.png 是盖过原版笔画的，AI 版在 .ai.png，写那里再重跑 fix_art_text.py
            if os.path.exists(aip):
                Image.fromarray(new).save(aip)
                line += " -> 已写回 .ai.png（需重跑 fix_art_text.py）"
            else:
                Image.fromarray(new).save(path)
                line += " -> 已写回"
        print(line, flush=True)
