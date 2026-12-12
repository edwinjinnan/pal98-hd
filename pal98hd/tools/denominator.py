#!/usr/bin/env python3
"""统计仙剑98 全部图像素材的分母：每类多少块、多少帧、去重后多少帧、像素面积多少。
读 dump_all.sh 拆出的 dump/ 目录。不调 AI。

用法: denominator.py [dump目录] [输出.md]
"""
import hashlib
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from palfmt import rle_decode, sprite_frames  # noqa: E402

DUMP = sys.argv[1] if len(sys.argv) > 1 else "dump"
OUT = sys.argv[2] if len(sys.argv) > 2 else "denominator.md"

# 类别: (目录, 结构, 中文说明)
CATS = [
    ("mgo", "sprite", "场景精灵（人物行走、NPC、场景物件）"),
    ("gop", "sprite", "地图地块（每张地图一套）"),
    ("f", "sprite", "我方战斗形象"),
    ("abc", "sprite", "敌人战斗形象"),
    ("fire", "sprite", "法术特效"),
    ("rgm", "single", "对话头像"),
    ("ball", "single", "物品图标"),
    ("data", "sprite", "界面元素（DATA.MKF 里可解析成精灵的块）"),
    ("fbp", "fbp", "整幅画（战斗背景、开场/结局插画）"),
    ("rng", "rng", "过场动画（逐帧差分，按帧计）"),
]


def chunks(d):
    p = os.path.join(DUMP, d)
    for name in sorted(os.listdir(p)):
        yield int(name.split(".")[0]), os.path.join(p, name)


def main():
    rows = []
    global_seen = set()
    for d, kind, desc in CATS:
        n_chunk = n_frame = n_bad = area = 0
        seen = {}
        sizes = []
        for cid, path in chunks(d):
            if kind == "rng":
                subs = [f for f in os.listdir(path) if os.path.getsize(os.path.join(path, f)) > 0]
                if subs:
                    n_chunk += 1
                    n_frame += len(subs)
                continue
            buf = open(path, "rb").read()
            if not buf:
                continue
            if kind == "fbp":
                if len(buf) == 64000:
                    n_chunk += 1
                    n_frame += 1
                    area += 64000
                    h = hashlib.md5(buf).hexdigest()
                    seen.setdefault(h, 64000)
                    sizes.append((320, 200))
                else:
                    n_bad += 1
                continue
            frames = [buf] if kind == "single" else sprite_frames(buf)
            if frames is None:
                n_bad += 1
                continue
            n_chunk += 1
            for fr in frames:
                img = rle_decode(fr)
                if img is None:
                    n_bad += 1
                    continue
                n_frame += 1
                a = int((img >= 0).sum())
                area += a
                h = hashlib.md5(img.tobytes() + str(img.shape).encode()).hexdigest()
                if h not in seen:
                    seen[h] = a
                    sizes.append(img.shape[::-1])
        uniq = len(seen) if kind != "rng" else n_frame
        uniq_area = sum(seen.values())
        new_global = sum(1 for h in seen if h not in global_seen)
        global_seen.update(seen)
        med = ""
        if sizes:
            ws = sorted(w for w, _ in sizes)
            hs = sorted(h for _, h in sizes)
            med = f"{ws[len(ws)//2]}×{hs[len(hs)//2]}"
        rows.append((d, desc, n_chunk, n_frame, uniq, new_global if kind != "rng" else n_frame,
                     uniq_area, med, n_bad))
    lines = ["# 仙剑98 素材分母", "",
             "由 `tools/denominator.py` 读 `dump/` 生成，不调 AI。去重按解码后的像素逐字节比较；"
             "「跨类新增」是扣掉前面各类已出现过的相同图后剩下的。", "",
             "| 资源 | 内容 | 有效块 | 帧数 | 去重帧 | 跨类新增 | 去重后不透明像素 | 帧尺寸中位数 | 解析失败 |",
             "|---|---|---:|---:|---:|---:|---:|---|---:|"]
    for r in rows:
        lines.append("| `{}` | {} | {} | {} | {} | {} | {:,} | {} | {} |".format(*r))
    tot = [sum(r[i] for r in rows) for i in (3, 4, 5, 6)]
    lines.append("| **合计** | | | **{}** | **{}** | **{}** | **{:,}** | | |".format(*tot))
    open(OUT, "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
