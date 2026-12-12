#!/usr/bin/env python3
"""Q 版人物第三轮修帧（2026-12-11，按 work/qfix/rev2_<NNNN>.json）。
二轮复查指出的机制问题：--free 模式删掉面积 < 主体 5% 的分离色块（茶壶、火星、圆环、掉地上的杖），
并把过大的 AI 图等比缩进原帧（下沉的平台被压扁、钓鱼场景错位）；半透明残影混进品红。
本轮：问题属于位置/大小/道具/截边/下沉的套改用「贴原版轮廓」模式（不加 --free，同战斗精灵）；
涉及残影、渐隐、水花、半透明的加 --soft 软边抠图；单帧组并到相邻问题帧。问题帧过半的套整套重画。
用法：run_qfix3.py accept|redo <块号...>"""
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from run_qfix import PY, prompt  # noqa: E402
from run_qfix2 import ref_image, side  # noqa: E402

LOCK = re.compile("位置|大小|缩|放大|变大|变小|截|道具|平台|浮漂|茶壶|勺|火苗|火星|圆环|碎环|杖|水花|下沉|压扁|偏移|拼|鱼|场景|残片|多画|多出|丢")
SOFT = re.compile("残影|渐隐|半透明|洋红|粉紫|水花|透明")


def load(n):
    d = json.load(open(os.path.join(ROOT, "work", "qfix", f"{n:04d}.json"), encoding="utf-8"))
    r = json.load(open(os.path.join(ROOT, "work", "qfix", f"rev2_{n:04d}.json"), encoding="utf-8"))
    idx = sorted(int(k) for k in d["frames"])
    return d, r, idx


def accept(n):
    d, r, idx = load(n)
    acc = set(int(x) for x in r.get("accept", []))
    groups = [idx[i:i + 3] for i in range(0, len(idx), 3)]
    out = []
    for g, frames in enumerate(groups):
        w = os.path.join(ROOT, "work", f"qf2_{n:04d}_{g}")
        if not acc & set(frames) or not os.path.exists(os.path.join(w, "report.json")):
            continue
        rep = json.load(open(os.path.join(w, "report.json")))
        spec = [x["frame"] + "-" + x["frame"].split("#")[1] for x in rep]
        res = subprocess.run([PY, "tools/repaint_sprites.py", "pack/hd2d", w, *spec, "--free", "--prompt", "x",
                              "--reuse", "--accept"], cwd=ROOT, capture_output=True, text=True)
        out.append(f"mgo:{n} 组{g} 放行: " + (res.stdout.strip().splitlines() or [res.stderr.strip()[-200:]])[-1])
    return "\n".join(out)


def redo(n):
    d, r, idx = load(n)
    bad = {int(k): v for k, v in r.get("bad", {}).items()}
    for k in r.get("redo", []):
        bad.setdefault(int(k), "上一轮候选也画错了或生成失败")
    if not bad:
        return ""
    notes = " ".join(bad.values())
    locked = bool(LOCK.search(notes))
    soft = bool(SOFT.search(notes))
    whole = len(bad) * 2 >= len(idx)
    todo = idx if whole else sorted(bad)
    ok = [] if whole else sorted(int(x) for x in r.get("ok", []))
    # 按原来的 3 帧一组分组，只留要画的；单帧组并到相邻组
    groups = [[i for i in idx[k:k + 3] if i in todo] for k in range(0, len(idx), 3)]
    groups = [g for g in groups if g]
    merged = []
    for g in groups:
        if merged and (len(g) == 1 or len(merged[-1]) == 1) and len(merged[-1]) + len(g) <= 4:
            merged[-1] += g
        else:
            merged.append(g)
    out = []
    for gi, frames in enumerate(merged):
        want = side(" ".join(d["frames"].get(str(i), "") for i in frames))
        keys, p = prompt(n, d, frames)
        if not keys:
            continue
        if locked:
            p += ("\n- Keep every object exactly where the original sprite has it, at the same size; parts that are cut "
                  "off or hidden in the original (sinking into the ground, leaving the frame) stay cut off. Keep small "
                  "separate items (props on the ground, sparks, rings, splashes).")
        if soft:
            p += ("\n- Translucent afterimages, fading figures and splashes: draw them as pale grey or the object's own "
                  "colours, lighter and softer; never pink, purple or magenta.")
        if want == "R":
            p += "\n- IMPORTANT FACING: these sprites face toward the RIGHT side of the image."
        elif want == "L":
            p += "\n- IMPORTANT FACING: these sprites face toward the LEFT side of the image."
        p += "\n- Mistakes in the previous attempts that must be fixed: " + "; ".join(
            f"sprite #{i}: {bad[i]}" for i in frames if i in bad)
        w = os.path.join(ROOT, "work", f"qf3_{n:04d}_{gi}")
        os.makedirs(w, exist_ok=True)
        ref = ref_image(n, d, ok, want, os.path.join(w, "ref.png")) if ok else None
        cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", w, *[f"mgo:{n}#{i}-{i}" for i in keys], "--prompt", p]
        if not locked:
            cmd.append("--free")
        if soft:
            cmd.append("--soft")
        if ref:
            cmd += ["--ref", ref]
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        out.append(f"mgo:{n} 组{gi} {'贴轮廓' if locked else '自由'}{'+软边' if soft else ''}{'（整套）' if whole else ''} "
                   f"{frames}: " + (res.stdout.strip().splitlines() or [res.stderr.strip()[-200:]])[-1])
    return "\n".join(out)


if __name__ == "__main__":
    mode, ns = sys.argv[1], [int(x) for x in sys.argv[2:]]
    fn = accept if mode == "accept" else redo
    with ThreadPoolExecutor(1 if mode == "accept" else 6) as ex:
        for res in ex.map(fn, ns):
            if res:
                print(res, flush=True)
