#!/usr/bin/env python3
"""一次性修复（2026-12-11）：单次重绘的地图区域里，有 99 块当初用了局部光流对齐，墙和地板被拧成波浪。
repaint_map.py 已去掉光流；这里对 work/flow_regions.json 里的区域复用已画好的 AI 原图（--reuse）重新对齐写回，
只替换仍归该区域的像素。之后删 g.done，跑 gbuffer --all 重算这些区域的深度/法线。旧文件备份在 work/mapfix/flow_backup/。"""
import json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from produce_map import scenes_of, PY  # noqa: E402


def one(w):
    wd = os.path.join(ROOT, "work", "maps", w)
    r = json.load(open(os.path.join(wd, "report.json")))
    a = r["align"]
    if "after_flow" not in a or a["after_flow"] >= a["after_affine"]:
        return w, "已是无光流结果，跳过"
    b = os.path.join(ROOT, "work", "mapfix", "flow_backup", w)
    os.makedirs(b, exist_ok=True)
    for f in os.listdir(wd):
        if f.startswith("ai_x4") or f == "report.json":
            shutil.copy2(os.path.join(wd, f), b)
    m, c = r["map"], r["crop"]
    cmd = [PY, "tools/repaint_map.py", str(m), ",".join(map(str, c)), "pack/hd2d", wd, "--reuse"]
    sc = scenes_of(m)
    if sc:
        cmd += ["--scene", str(sc[0])]
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if p.returncode == 0 and os.path.exists(os.path.join(wd, "g.done")):
        os.remove(os.path.join(wd, "g.done"))
    return w, (p.stdout.strip().splitlines() or [p.stderr.strip()[-200:]])[-1]


if __name__ == "__main__":
    regs = json.load(open(os.path.join(ROOT, "work", "flow_regions.json")))
    with ThreadPoolExecutor(6) as ex:
        for w, line in ex.map(one, regs):
            print(w, line, flush=True)
