#!/usr/bin/env python3
"""Q 版人物第二轮修帧（2026-12-11）：按 work/qfix/rev_<NNNN>.json 的人工复查结果，
1) accept：被质量门误拒、候选画对的帧，复用上一轮候选图人工放行（--reuse --accept，不再调画图接口）；
2) bad + redo：按原分组重画。根因修复：上一轮朝右的组拿朝左的第一组当参考图，AI 照抄了朝向
   （28 套 #9–11 全画成朝左下）。这次参考图取本套复查合格的帧，朝向和要画的组相反就水平镜像，
   提示里再写明朝向；复查员指出的错误逐条写进提示。
用法：run_qfix2.py accept|redo <块号...>"""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from run_qfix import PY, frames_of, prompt  # noqa: E402
from palfmt import rle_key  # noqa: E402


def load(n):
    d = json.load(open(os.path.join(ROOT, "work", "qfix", f"{n:04d}.json"), encoding="utf-8"))
    r = json.load(open(os.path.join(ROOT, "work", "qfix", f"rev_{n:04d}.json"), encoding="utf-8"))
    idx = sorted(int(k) for k in d["frames"])
    groups = [idx[i:i + 3] for i in range(0, len(idx), 3)]
    return d, r, groups


def side(text):
    t = text.lower()
    r = ("lower-right" in t) or ("upper-right" in t) or ("facing right" in t)
    l = ("lower-left" in t) or ("upper-left" in t) or ("facing left" in t)
    return "R" if r and not l else "L" if l and not r else None


def accept(n):
    d, r, groups = load(n)
    acc = set(int(x) for x in r.get("accept", []))
    out = []
    for g, frames in enumerate(groups):
        if not acc & set(frames):
            continue
        keys, p = prompt(n, d, frames)
        spec = [f"mgo:{n}#{i}-{i}" for i in keys]
        work = os.path.join(ROOT, "work", f"qf_{n:04d}_{g}")
        res = subprocess.run([PY, "tools/repaint_sprites.py", "pack/hd2d", work, *spec, "--free", "--prompt", p,
                              "--reuse", "--accept"], cwd=ROOT, capture_output=True, text=True)
        out.append(f"mgo:{n} 组{g} 放行 {sorted(acc & set(frames))}: " +
                   (res.stdout.strip().splitlines() or [res.stderr.strip()[-200:]])[-1])
    return "\n".join(out)


def ref_image(n, d, ok, want, out):
    fr = frames_of(n)
    pick = [i for i in ok if side(d["frames"].get(str(i), "")) == want][:3]
    flip = False
    if not pick:
        pick = [i for i in ok if side(d["frames"].get(str(i), "")) in ("L", "R")][:3]
        flip = bool(pick) and want is not None
    if not pick:
        pick = ok[:3]
    ims = []
    for i in pick:
        p = os.path.join(ROOT, "pack", "hd2d", f"{rle_key(fr[i]):016x}.png")
        if os.path.exists(p):
            im = Image.open(p).convert("RGBA")
            ims.append(im.transpose(Image.FLIP_LEFT_RIGHT) if flip else im)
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


def redo(n):
    d, r, groups = load(n)
    bad = {int(k): v for k, v in r.get("bad", {}).items()}
    for k in r.get("redo", []):
        bad.setdefault(int(k), "上一轮候选也画错了")
    ok = sorted(int(x) for x in r.get("ok", []))
    out = []
    for g, frames in enumerate(groups):
        todo = [i for i in frames if i in bad]
        if not todo:
            continue
        want = side(" ".join(d["frames"].get(str(i), "") for i in todo))
        keys, p = prompt(n, d, todo)
        if not keys:
            continue
        if want == "R":
            p += ("\n- IMPORTANT FACING: these sprites face toward the RIGHT side of the image (lower-right or "
                  "upper-right as described). Do not draw them facing left.")
        elif want == "L":
            p += "\n- IMPORTANT FACING: these sprites face toward the LEFT side of the image, as described."
        p += "\n- Mistakes in the previous attempt that must be fixed: " + "; ".join(
            f"sprite #{i}: {bad[i]}" for i in todo)
        work = os.path.join(ROOT, "work", f"qf2_{n:04d}_{g}")
        os.makedirs(work, exist_ok=True)
        ref = ref_image(n, d, ok, want, os.path.join(work, "ref.png"))
        cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", work, *[f"mgo:{n}#{i}-{i}" for i in keys],
               "--free", "--prompt", p]
        if ref:
            cmd += ["--ref", ref]
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        out.append(f"mgo:{n} 组{g} 重画 {todo}: " + (res.stdout.strip().splitlines() or [res.stderr.strip()[-200:]])[-1])
    return "\n".join(out)


if __name__ == "__main__":
    mode, ns = sys.argv[1], [int(x) for x in sys.argv[2:]]
    fn = accept if mode == "accept" else redo
    with ThreadPoolExecutor(1 if mode == "accept" else 6) as ex:
        for res in ex.map(fn, ns):
            if res:
                print(res, flush=True)
