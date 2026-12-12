#!/usr/bin/env python3
"""全部地图区域按新对齐重跑（2026-12-11）：align.py 改为在 AI 整张画布上位移（挪空的边取画布上真画的内容），
之前用「没挪的原像素」补边，那一条错位，是墙角上方悬空屋脊等碎块的来源。复用已画好的 AI 图（--reuse，不调 AI），
写回只替换本区域仍拥有的像素（手修、相邻区域不动）。跑完删 g.done，之后 gbuffer --all 重算深度/法线。
用法：realign_all_maps.py [single|big|all]（环境变量 REALIGN_LEGACY=1：只复算旧方法输出存进工作目录，不写地图）
同一张地图的区域按 work/maps/<号>.json 里的顺序串行（单次、两级混在一起按原顺序），不同地图并行。"""
import glob, json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from produce_map import scenes_of, PY  # noqa: E402


def jobs(kind):
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "work", "maps", "[0-9]*.json"))):
        r = json.load(open(p))
        for j in r.get("jobs", []):
            wd = os.path.join(ROOT, j["work"])
            x0, y0, x1, y1 = j["region"]
            if j["kind"] == "single" and kind in ("single", "all") and os.path.exists(os.path.join(wd, "ai.png")):
                cmd = [PY, "tools/repaint_map.py", str(r["map"]), f"{x0},{y0},{x1},{y1}", "pack/hd2d", wd, "--reuse"]
                sc = scenes_of(r["map"])
                if sc:
                    cmd += ["--scene", str(sc[0])]
                out.append((wd, cmd))
            elif j["kind"] != "single" and kind in ("big", "all") and os.path.exists(os.path.join(wd, "hd_x4.png")):
                cmd = [PY, "tools/repaint_bigmap.py", str(r["map"]), f"{x0},{y0},{x1},{y1}", "pack/hd2d", wd, "--overview", "--reuse"]
                if os.path.exists(os.path.join(wd, "mask.png")):
                    cmd += ["--mask", os.path.join(wd, "mask.png")]
                out.append((wd, cmd))
    return out


def run(job):
    wd, cmd = job
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if p.returncode == 0 and os.path.exists(os.path.join(wd, "g.done")):
        os.remove(os.path.join(wd, "g.done"))
    return os.path.basename(wd), p.returncode, (p.stdout.strip().splitlines() or [p.stderr.strip()[-300:]])[-1]


def run_map(group):
    # 同一张地图的区域会读写同一批整景图块：必须一块一块按当初顺序跑（并行会读到半写的文件、互相覆盖）
    return [run(j) for j in group]


if __name__ == "__main__":
    kind = sys.argv[1] if len(sys.argv) > 1 else "all"
    js = jobs(kind)
    # 跳过「上次输出已基本不在地图上」的区域（own_ratio.py：有内容像素里仍相同的 < 50%）：被单独重画的房间
    # （卧室 = work/room_bed2）或被后画的大区域整个盖住。照跑会把这块的新输出混进别人的画里。
    orp = os.path.join(ROOT, "work", "mapfix", "own_ratio.json")
    if os.path.exists(orp) and os.environ.get("REALIGN_LEGACY") != "1":
        orr = json.load(open(orp))
        skip = {os.path.join(ROOT, w) for w, x in orr.items() if x is not None and x < 0.5}
        print("跳过", sum(wd in skip for wd, _ in js), flush=True)
        js = [(wd, c) for wd, c in js if wd not in skip]
    groups = {}
    for wd, cmd in js:
        groups.setdefault(cmd[2], []).append((wd, cmd))     # cmd[2] = 地图号
    print("区域", len(js), "地图", len(groups), flush=True)
    with ThreadPoolExecutor(6) as ex:
        for res in ex.map(run_map, groups.values()):
            for w, rc, line in res:
                print(("OK  " if rc == 0 else "FAIL") + f" {w}: {line}", flush=True)
