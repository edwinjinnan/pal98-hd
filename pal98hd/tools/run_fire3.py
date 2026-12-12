#!/usr/bin/env python3
"""技能特效第三轮（2026-12-11，按 work/fire/rev2_<NNNN>.json）。
二轮复查：最严重的是 solid 套浅色、半透明部分（光柱、残影、阴影）带品红边或发粉——底色和特效本身颜色太近，
软边抠图也分不开。本轮每套按原版颜色自动选底色：品红 / 绿 / 蓝里离这套颜色最远的那个。
另外「每批格子里重演整段动画」仍在，本轮每批最多 2 帧。
步骤：accept —— 二轮被拒但候选画对的批放行（复用 fx2_ 目录）；redo —— bad + redo 重画，过半整套重画。
用法：run_fire3.py accept|redo <套号...>"""
import glob
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import read_palettes, rle_decode, sprite_frames  # noqa: E402
from run_fire import frames  # noqa: E402
from run_fire2 import GLOW, HEAD, SOLID, desc, ref_png  # noqa: E402

PY = os.path.join(ROOT, ".venv", "bin", "python")
KEYS = {"magenta": (255, 0, 255), "green": (0, 255, 0), "blue": (0, 0, 255)}
PAL, _ = read_palettes(open(os.path.join(ROOT, "dump", "pat", "0000.bin"), "rb").read())


def pick_key(n):
    """原版这套用到的颜色里，离底色最近的 5% 分位距离最大的那个底色。"""
    px = []
    for f in sprite_frames(open(os.path.join(ROOT, "dump", "fire", f"{n:04d}.bin"), "rb").read()) or []:
        im = rle_decode(f)
        if im is not None:
            px.append(PAL[im[im >= 0]].astype(np.float32))
    px = np.concatenate(px)
    best = max(KEYS, key=lambda k: np.percentile(np.linalg.norm(px - np.array(KEYS[k], np.float32), axis=1), 5))
    return best


def rev2(n):
    p = os.path.join(ROOT, "work", "fire", f"rev2_{n:04d}.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def accept(n):
    d, r = desc(n), rev2(n)
    if r is None:
        return ""
    out = []
    for b in sorted(set(int(x) for x in r.get("accept_batches", []))):
        w = os.path.join(ROOT, "work", f"fx2_{n:04d}_{b}")
        if not os.path.exists(os.path.join(w, "report.json")):
            continue
        rep = json.load(open(os.path.join(w, "report.json")))
        spec = [x["frame"] + "-" + x["frame"].split("#")[1] for x in rep]
        cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", w, *spec, "--reuse", "--accept", "--prompt", "x",
               "--key", "black" if d["mode"] == "glow" else "magenta"]
        if d["mode"] == "solid":
            cmd += ["--no-colorfix", "--soft"]
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        out.append(f"fire:{n} 二轮批{b} 放行: " + (res.stdout.strip().splitlines() or [res.stderr.strip()[-200:]])[-1])
    return "\n".join(out)


def redo(n):
    d, r = desc(n), rev2(n)
    if d.get("mode") == "skip" or r is None:
        return ""
    fs = frames(n)
    bad = set(int(k) for k in r.get("bad", {})) | set(int(k) for k in r.get("redo", []))
    if not bad:
        return ""
    whole = len(bad) * 2 >= len(fs)
    todo = fs if whole else [f for f in fs if f[0] in bad]
    ok = set(int(x) for x in r.get("ok", []))
    ok_keys = [] if whole else [k for i, k, _ in fs if i in ok]
    key = "black" if d["mode"] == "glow" else pick_key(n)
    ref = ref_png(n, d, ok_keys, os.path.join(ROOT, "work", f"fx3_{n:04d}_ref.png")) if ok_keys else None
    bs = [todo[i:i + 2] for i in range(0, len(todo), 2)]
    notes = r.get("bad", {})

    def run(t):
        b, batch = t
        bg = {"black": "pure black", "magenta": "flat magenta", "green": "flat green", "blue": "flat blue"}[key]
        p = HEAD.format(k=len(batch), bg=bg, desc=d["desc"]) + (GLOW if d["mode"] == "glow" else SOLID)
        if key in ("green", "blue"):
            p = p.replace("flat magenta #FF00FF", f"flat {key} {'#00FF00' if key == 'green' else '#0000FF'}")
            p = p.replace("must not be pink or magenta", f"must not take on any {key} tint")
        fixes = [f"sprite #{i}: {notes[str(i)]}" for i, _, _ in batch if str(i) in notes]
        if fixes:
            p += "\nMistakes in the previous attempt that must be fixed: " + "; ".join(fixes)
        if ref:
            p += "\nThe other image shows other frames of this same effect already redrawn correctly: match their colours and style."
        w = os.path.join(ROOT, "work", f"fx3_{n:04d}_{b}")
        cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", w, *[f"fire:{n}#{i}-{i}" for i, _, _ in batch],
               "--prompt", p, "--key", key]
        if d["mode"] == "solid":
            cmd += ["--no-colorfix", "--soft"]
        if ref:
            cmd += ["--ref", ref]
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        return f"fire:{n} 批{b} 底色{key}{'（整套）' if whole else ''}: " + \
            (res.stdout.strip().splitlines() or [res.stderr.strip()[-200:]])[-1]

    with ThreadPoolExecutor(4) as ex:
        return "\n".join(ex.map(run, list(enumerate(bs))))


if __name__ == "__main__":
    mode, ns = sys.argv[1], [int(x) for x in sys.argv[2:]]
    with ThreadPoolExecutor(1 if mode == "accept" else 3) as ex:
        for res in ex.map(accept if mode == "accept" else redo, ns):
            if res:
                print(res, flush=True)
