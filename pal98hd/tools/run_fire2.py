#!/usr/bin/env python3
"""技能特效第二轮（2026-12-11，按 work/fire/rev_<NNNN>.json 人工复查）。
根因修复：
- 提示词不再讲「整段动画怎么演」（AI 会在每批格子里重演整个过程、在空格里编内容），改成「这 K 个是互不相关的单帧，
  逐个原地重画，不增不减不挪」；整段描述只作为认东西用。
- solid 关掉颜色保真（--no-colorfix，它把特效压成褐/黑），改软边抠图（--soft，半透明残影和阴影不再成实心块）。
- 每批最多 4 帧、总面积 ≤ 10 万原版像素；单帧批并到前一批。参考图取本套复查合格的帧。
步骤：rekey —— 已有 solid 批全部复用旧 AI 图按新设置重写（不调画图接口），放行批同时 --accept；
      redo   —— bad + redo 的帧重画；一套里问题帧过半就整套重画，保证风格一致。
用法：run_fire2.py rekey|redo <套号...>"""
import glob
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from run_fire import frames  # noqa: E402

PY = os.path.join(ROOT, ".venv", "bin", "python")
HEAD = ("This sheet shows exactly {k} separate sprite(s), each a single still frame cut from a spell-effect animation of a "
        "1990s Chinese fantasy RPG battle, on a {bg} background. They are NOT a story to illustrate: redraw each sprite "
        "IN PLACE as a high-definition version of that exact frame - same outline, size, position, brightness and amount "
        "of effect as that sprite shows. Draw exactly {k} sprite(s) in exactly the same places; leave all empty background "
        "empty; do not add, merge, split, move, enlarge, shrink or reorder anything; do not fade out or brighten a sprite "
        "compared with its original; no numbers, labels or frames.\n\nWhat the effect is (this describes the whole "
        "animation; each sprite shows only one moment of it, so draw only what that sprite itself shows): {desc}\n\n")
GLOW = ("Style: crisp, luminous modern HD-2D visual effect with bright cores, coloured glow, smooth gradients and fine "
        "sparks; no pixelation, no blur smear. Pure black #000000 background.")
SOLID = ("Style: finely painted modern HD-2D game sprite, detailed textures, clean outlines, soft shading, sharp edges, "
         "no pixelation. Semi-transparent trails, afterimages and ground shadows in the original stay soft and "
         "translucent-looking (lighter or darker than the object, never solid black blocks). Glowing parts must not be "
         "pink or magenta. Background pure flat magenta #FF00FF; neutral lighting, no pink cast.")


def desc(n):
    return json.load(open(os.path.join(ROOT, "work", "fire", f"{n:04d}.json"), encoding="utf-8"))


def rev(n):
    p = os.path.join(ROOT, "work", "fire", f"rev_{n:04d}.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def rekey(n):
    d, r = desc(n), rev(n)
    if d.get("mode") == "skip" or r is None:
        return ""
    acc = set(int(b) for b in r.get("accept_batches", []))
    out = []
    for w in sorted(glob.glob(os.path.join(ROOT, "work", f"fx_{n:04d}_[0-9]*"))):
        b = int(w.rsplit("_", 1)[1])
        if d["mode"] == "glow" and b not in acc:
            continue
        rep = json.load(open(os.path.join(w, "report.json")))
        spec = [x["frame"].replace("fire:", "fire:") + "-" + x["frame"].split("#")[1] for x in rep]
        cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", w, *spec, "--reuse", "--prompt", "x",
               "--key", "black" if d["mode"] == "glow" else "magenta"]
        if d["mode"] == "solid":
            cmd += ["--no-colorfix", "--soft"]
        if b in acc:
            cmd += ["--accept"]
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        out.append(f"fire:{n} 批{b} 重写{'（放行）' if b in acc else ''}: " +
                   (res.stdout.strip().splitlines() or [res.stderr.strip()[-200:]])[-1])
    return "\n".join(out)


def batches(fs):
    out, cur, area = [], [], 0
    for f in fs:
        if cur and (area + f[2] > 100000 or len(cur) >= 4):
            out.append(cur)
            cur, area = [], 0
        cur.append(f)
        area += f[2]
    if cur:
        if len(cur) == 1 and out and len(out[-1]) < 6:
            out[-1].append(cur[0])
        else:
            out.append(cur)
    return out


def ref_png(n, d, ok_keys, out):
    ims = [Image.open(p).convert("RGBA") for p in
           (os.path.join(ROOT, "pack", "hd2d", f"{k:016x}.png") for k in ok_keys[:4]) if os.path.exists(p)]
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


def redo(n):
    d, r = desc(n), rev(n)
    if d.get("mode") == "skip" or r is None:
        return ""
    fs = frames(n)
    bad = set(int(k) for k in r.get("bad", {})) | set(int(k) for k in r.get("redo", []))
    if not bad:
        return f"fire:{n} 无需重画"
    whole = len(bad) * 2 >= len(fs)
    todo = fs if whole else [f for f in fs if f[0] in bad]
    ok_keys = [] if whole else [k for i, k, _ in fs if i in set(int(x) for x in r.get("ok", []))]
    ref = ref_png(n, d, ok_keys, os.path.join(ROOT, "work", f"fx2_{n:04d}_ref.png")) if ok_keys else None
    bs = batches(todo)

    def run(t):
        b, batch = t
        p = HEAD.format(k=len(batch), bg="pure black" if d["mode"] == "glow" else "flat magenta", desc=d["desc"]) + \
            (GLOW if d["mode"] == "glow" else SOLID)
        if ref:
            p += "\nThe other image shows other frames of this same effect already redrawn correctly: match their colours and style."
        w = os.path.join(ROOT, "work", f"fx2_{n:04d}_{b}")
        cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", w, *[f"fire:{n}#{i}-{i}" for i, _, _ in batch],
               "--prompt", p, "--key", "black" if d["mode"] == "glow" else "magenta"]
        if d["mode"] == "solid":
            cmd += ["--no-colorfix", "--soft"]
        if ref:
            cmd += ["--ref", ref]
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        return f"fire:{n} 批{b}{'（整套）' if whole else ''}: " + (res.stdout.strip().splitlines() or [res.stderr.strip()[-200:]])[-1]

    with ThreadPoolExecutor(4) as ex:
        return "\n".join(ex.map(run, list(enumerate(bs))))


if __name__ == "__main__":
    mode, ns = sys.argv[1], [int(x) for x in sys.argv[2:]]
    with ThreadPoolExecutor(1 if mode == "rekey" else 3) as ex:
        for res in ex.map(rekey if mode == "rekey" else redo, ns):
            if res:
                print(res, flush=True)
