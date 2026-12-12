#!/usr/bin/env python3
"""Q 版人物修帧收尾（2026-12-11，三轮重画 + 三轮复查后）：
1) 三轮复查里候选画对、被质量门误拒的帧放行（复用 qf3_ 目录的 AI 图）；
2) 场景/特效类套（问题都是位置、截边、半透明，重画治不了）整套退回原版像素；
3) 明显坏掉的单帧（一帧里塞了多格图）退回原版像素。
移出包的高清帧备份到 work/qfix/fallback_backup/。"""
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import rle_key, sprite_frames  # noqa: E402

PY = os.path.join(ROOT, ".venv", "bin", "python")
SETS = [259, 260, 264, 450, 585, 613, 614, 631, 632, 635, 529, 503, 489, 516]
FRAMES = {37: [3], 257: [15], 599: [3], 600: [3], 580: [3]}


def accept():
    import glob
    for p in sorted(glob.glob(os.path.join(ROOT, "work", "qfix", "rev3_*.json"))):
        n = int(p[-9:-5])
        if n in SETS:
            continue
        acc = set(int(x) for x in json.load(open(p)).get("accept", []))
        for w in sorted(glob.glob(os.path.join(ROOT, "work", f"qf3_{n:04d}_*"))):
            rp = os.path.join(w, "report.json")
            if not acc or not os.path.exists(rp):
                continue
            rep = json.load(open(rp))
            fr = [int(x["frame"].split("#")[1]) for x in rep]
            if not acc & set(fr):
                continue
            spec = [x["frame"] + "-" + x["frame"].split("#")[1] for x in rep]
            free = "贴轮廓" not in open(os.path.join(ROOT, "work", "qfix", "redo3.log")).read().split(f"mgo:{n} ")[1][:12] \
                if f"mgo:{n} " in open(os.path.join(ROOT, "work", "qfix", "redo3.log")).read() else True
            cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", w, *spec, "--reuse", "--accept", "--prompt", "x"]
            if free:
                cmd.append("--free")
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            print(f"mgo:{n} {os.path.basename(w)} 放行 {sorted(acc & set(fr))}: " +
                  (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:]])[-1])


def fallback():
    bak = os.path.join(ROOT, "work", "qfix", "fallback_backup")
    os.makedirs(bak, exist_ok=True)
    tot = 0
    for n in SETS + list(FRAMES):
        fr = sprite_frames(open(os.path.join(ROOT, "dump", "mgo", f"{n:04d}.bin"), "rb").read()) or []
        for i, x in enumerate(fr):
            if n in FRAMES and i not in FRAMES[n]:
                continue
            p = os.path.join(ROOT, "pack", "hd2d", f"{rle_key(x):016x}.png")
            if os.path.exists(p):
                os.replace(p, os.path.join(bak, f"{n:04d}_{i:02d}_{rle_key(x):016x}.png"))
                tot += 1
    json.dump({"sets": SETS, "frames": {str(k): v for k, v in FRAMES.items()}},
              open(os.path.join(ROOT, "work", "qfix", "final_fallback.json"), "w"), indent=1)
    print("移出包的高清帧", tot)


if __name__ == "__main__":
    accept()
    fallback()
