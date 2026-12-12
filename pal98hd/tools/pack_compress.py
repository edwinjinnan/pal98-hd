#!/usr/bin/env python3
"""发行用美术包压缩（2026-12-11）：原始包 pack/hd2d 是工作母版（无损，后续修图都改它），这里生成发行包。
为什么原包 17G：地图整景图按 4 倍全量存成无损 PNG（3.7 万块 512²，平均 373K），而 AI 画的内容本身只有约 3 倍细节
（缩到 3/4 再放大回来 PSNR 52.9），无损存放大出来的平滑像素很浪费；法线深度块又是 3.3G。
做法：
  - 地图颜色块 → JPEG q88（实测平均 55K，PSNR 45.5，肉眼无损）；有透明的另存 <块>.a.png 灰度透明度；
  - 法线深度块 → 缩到 128²（1/4 边长）PNG，引擎读入时双线性放大（打光本来平滑）；
  - 其余（精灵、头像、界面、过场 jpg、灯光表）硬链接过去，不占额外空间。
引擎两种格式都认（video_gpu_hd.inc VIDEO_GPU_HDLoadChunkFile）。可重复运行，只处理比目标新的文件。
用法：pack_compress.py [源=pack/hd2d] [目标=pack/hd2d_c]"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
G_SIZE = 128
Q = 88


def newer(src, dst):
    return not os.path.exists(dst) or os.path.getmtime(src) > os.path.getmtime(dst)


def do_chunk(args):
    src, dst_base = args
    if not newer(src, dst_base + ".jpg"):
        return 0
    im = Image.open(src)
    rgba = np.asarray(im.convert("RGBA"))
    Image.fromarray(rgba[..., :3]).save(dst_base + ".jpg", quality=Q)
    a = rgba[..., 3]
    ap = dst_base + ".a.png"
    if a.min() < 255:
        Image.fromarray(a).save(ap, optimize=True)
    elif os.path.exists(ap):
        os.remove(ap)
    return 1


def do_g(args):
    src, dst = args
    if not newer(src, dst):
        return 0
    Image.open(src).convert("RGBA").resize((G_SIZE, G_SIZE), Image.BOX).save(dst, optimize=True)
    return 1


def main():
    src = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "pack", "hd2d"))
    dst = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "pack", "hd2d_c"))
    chunks, gs, links = [], [], 0
    for dp, dns, fns in os.walk(src):
        rel = os.path.relpath(dp, src)
        od = os.path.join(dst, rel)
        os.makedirs(od, exist_ok=True)
        parts = rel.split(os.sep)
        for fn in fns:
            s = os.path.join(dp, fn)
            if parts[0] == "map" and len(parts) == 2 and fn.endswith(".png"):
                chunks.append((s, os.path.join(od, fn[:-4])))
            elif parts[0] == "map" and len(parts) == 3 and parts[2] == "g" and fn.endswith(".png"):
                gs.append((s, os.path.join(od, fn)))
            else:
                d = os.path.join(od, fn)
                if os.path.exists(d) and os.stat(d).st_ino == os.stat(s).st_ino:
                    continue
                if os.path.exists(d):
                    os.remove(d)
                os.link(s, d)
                links += 1
    with ProcessPoolExecutor(8) as ex:
        nc = sum(ex.map(do_chunk, chunks, chunksize=64))
        ng = sum(ex.map(do_g, gs, chunksize=64))
    print(f"地图颜色块 {len(chunks)}（本次转 {nc}），法线深度块 {len(gs)}（本次转 {ng}），硬链接 {links} 个文件 -> {dst}")


if __name__ == "__main__":
    main()
