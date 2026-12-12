#!/usr/bin/env python3
"""各地图区域「上次输出里有内容的像素，地图上仍逐像素相同」的比例。低于一半 = 这块已被别的东西整体取代
（单独重画过的房间、后画的大区域），重跑时跳过。用法：own_ratio.py 输出.json"""
import glob, json, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from fix_map_sprite import load_hd  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def one(args):
    m, j = args
    f = "ai_x4.png" if j["kind"] == "single" else "hd_x4.png"
    p = os.path.join(ROOT, j["work"], f)
    if not os.path.exists(p):
        return j["work"], None
    old = np.asarray(Image.open(p).convert("RGB"))
    x0, y0 = j["region"][:2]; H, W = old.shape[:2]
    cur = load_hd(os.path.join(ROOT, "pack/hd2d/map", f"{m:04d}"), x0 * 4, y0 * 4, x0 * 4 + W, y0 * 4 + H)[..., :3]
    content = old.max(-1) > 20
    return j["work"], float(((cur == old).all(-1) & content).sum() / max(content.sum(), 1))


if __name__ == "__main__":
    js = []
    for p in glob.glob(os.path.join(ROOT, "work/maps/[0-9]*.json")):
        r = json.load(open(p))
        js += [(r["map"], j) for j in r["jobs"]]
    with ProcessPoolExecutor(8) as ex:
        res = dict(ex.map(one, js))
    json.dump(res, open(sys.argv[1], "w"), indent=1)
    v = [x for x in res.values() if x is not None]
    print("区域", len(v), "≥0.98:", sum(x >= 0.98 for x in v), "0.5–0.98:", sum(0.5 <= x < 0.98 for x in v), "<0.5:", sum(x < 0.5 for x in v))
    for w, x in sorted(res.items(), key=lambda t: t[1] if t[1] is not None else -1):
        if x is not None and x < 0.98:
            print(round(x, 3), w)
