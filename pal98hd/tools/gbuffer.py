#!/usr/bin/env python3
"""给地图整景重绘图估深度与法线（用 .venv-ml 运行）：
  深度：Depth Anything V2 Small（Apache-2.0）
  法线：Marigold normals v1-1（Apache-2.0）
输出写进整景图同样的块格：<包>/map/<地图号>/g/<列>_<行>.png，RGBA = 法线 xyz（*0.5+0.5）+ 深度（255 = 最近）。

用法: .venv-ml/bin/python tools/gbuffer.py <整景图 ai_x4.png> <地图号> <x0,y0>（区域左上角，原版地图像素）<包目录> [--scale 4]
      .venv-ml/bin/python tools/gbuffer.py --all <包目录>   批量：扫 work/maps/*.json 里所有区域，模型只加载一次，已算过的跳过
"""
import argparse
import os

import numpy as np
import torch
from PIL import Image

CHUNK = 512


MODELS = {}


def models(dev):
    if not MODELS:
        from transformers import pipeline
        from diffusers import MarigoldNormalsPipeline
        MODELS["d"] = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=dev)
        MODELS["n"] = MarigoldNormalsPipeline.from_pretrained("prs-eth/marigold-normals-v1-1", variant="fp16",
                                                              torch_dtype=torch.float16).to(dev)
    return MODELS["d"], MODELS["n"]


def main():
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "--all":
        import glob
        import json
        pack = sys.argv[2]
        root = os.path.join(os.path.dirname(__file__), "..")
        for p in sorted(glob.glob(os.path.join(root, "work", "maps", "*.json"))):
            r = json.load(open(p))
            for j in r.get("jobs", []):
                wd = os.path.join(root, j["work"])
                img = os.path.join(wd, "ai_x4.png" if j["kind"] == "single" else "hd_x4.png")
                if not os.path.exists(img) or os.path.exists(os.path.join(wd, "g.done")):
                    continue
                x0, y0 = j["region"][0], j["region"][1]
                one(img, r["map"], (x0, y0), pack, 4)
                open(os.path.join(wd, "g.done"), "w").write("ok")
                print("深度/法线", r["map"], j["region"], flush=True)
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("map", type=int)
    ap.add_argument("origin")
    ap.add_argument("pack")
    ap.add_argument("--scale", type=int, default=4)
    a = ap.parse_args()
    one(a.image, a.map, tuple(map(int, a.origin.split(","))), a.pack, a.scale)


def one(image, mapno, origin, pack, scale):
    class A:
        pass
    a = A()
    a.image, a.map, a.pack, a.scale = image, mapno, pack, scale
    a.origin = f"{origin[0]},{origin[1]}"
    dev = "mps" if torch.backends.mps.is_available() else "cpu"
    img = Image.open(a.image).convert("RGB")
    W, H = img.size
    dpipe, npipe = models(dev)
    depth = np.asarray(dpipe(img)["predicted_depth"].squeeze().float().cpu().numpy())
    depth = np.asarray(Image.fromarray(depth).resize((W, H), Image.BICUBIC))
    d = (depth - depth.min()) / max(depth.max() - depth.min(), 1e-6)     # 1 = 近（DA 输出视差，越大越近）

    out = npipe(img, num_inference_steps=4, ensemble_size=1, processing_resolution=768)
    n = out.prediction[0]                                                 # (H', W', 3)，[-1,1]
    n = np.asarray(Image.fromarray(((n * 0.5 + 0.5) * 255).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC))

    g = np.dstack([n, (d * 255).astype(np.uint8)])
    base = os.path.splitext(a.image)[0]
    # 重算时只替换「仍归本区域」的像素（和上次本区域输出逐像素相同处），同 repaint_map.py
    old = None
    if os.path.exists(base + "_normal.png") and os.path.exists(base + "_depth.png"):
        old = np.dstack([np.asarray(Image.open(base + "_normal.png").convert("RGB")),
                         np.asarray(Image.open(base + "_depth.png").convert("L"))])
        if old.shape != g.shape:
            old = None
    Image.fromarray(g[..., :3]).save(base + "_normal.png")
    Image.fromarray(g[..., 3]).save(base + "_depth.png")

    x0, y0 = map(int, a.origin.split(","))
    S = a.scale
    X0, Y0 = x0 * S, y0 * S
    X1, Y1 = X0 + W, Y0 + H
    gdir = os.path.join(a.pack, "map", f"{a.map:04d}", "g")
    os.makedirs(gdir, exist_ok=True)
    nchunk = 0
    for cy in range(Y0 // CHUNK, (Y1 - 1) // CHUNK + 1):
        for cx in range(X0 // CHUNK, (X1 - 1) // CHUNK + 1):
            path = os.path.join(gdir, f"{cx}_{cy}.png")
            blk = np.asarray(Image.open(path).convert("RGBA")).copy() if os.path.exists(path) \
                else np.dstack([np.full((CHUNK, CHUNK, 2), 128, np.uint8), np.full((CHUNK, CHUNK, 1), 255, np.uint8),
                                np.zeros((CHUNK, CHUNK, 1), np.uint8)])
            bx0, by0 = max(X0, cx * CHUNK), max(Y0, cy * CHUNK)
            bx1, by1 = min(X1, (cx + 1) * CHUNK), min(Y1, (cy + 1) * CHUNK)
            dst = blk[by0 - cy * CHUNK:by1 - cy * CHUNK, bx0 - cx * CHUNK:bx1 - cx * CHUNK]
            new = g[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]
            own = np.ones(new.shape[:2], bool) if old is None else \
                (dst == old[by0 - Y0:by1 - Y0, bx0 - X0:bx1 - X0]).all(-1)
            dst[own] = new[own]
            Image.fromarray(blk, "RGBA").save(path)
            nchunk += 1
    print(f"深度/法线 {W}x{H} -> {nchunk} 块 {gdir}")


if __name__ == "__main__":
    main()
