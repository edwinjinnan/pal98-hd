"""把 RNG 过场动画逐帧解成 PNG（对照 SDLPAL rngplay.c 的 PAL_RNGDecodeFrame 写的）。

输入：dump/rng/<段号>/<帧号>.bin（mkfdump zsub 已解压的帧数据）
输出：dump/rng_png/<段号>/<帧号>.png，RGB 320x200

每帧是相对上一帧的差分：只写它改的像素，其余保留上一帧。像素按「对」（2 个）为单位：
  00/13 结束；02 跳 1 对；03 n 跳 n+1 对；04 w 跳 w+1 对（w 16 位）；
  06..0a 依次写 1..5 对字面像素（源码用 switch 贯穿实现）；
  0b n 写 n+1 对字面；0c w 写 w+1 对字面；
  0d..10 把后面 1 对重复 2..5 次；11 n 重复 n+1 次；12 w 重复 w+1 次。
其它字节引擎直接忽略，这里也忽略。越过 320x200 的像素丢弃（引擎的 y<200 判断）。

调色板：每段播放时用哪套调色板由脚本/引擎决定（见 PALETTE 表的出处注释），
可用 --pal 段号=调色板号 覆盖。
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from palfmt import read_palettes  # noqa: E402

W, H = 320, 200
N = W * H

# 每段的调色板编号。出处：
#   3 → 2、7 → 6：脚本 SSS 第 4 块里紧挨 0x0036(设动画) 的 0x008B(换调色板)
#   6 → 3：main.c PAL_TrademarkScreen 的 PAL_SetPalette(3)
#   10 → 8、11 → 0：ending.c PAL_EndingScreen
#   其余：脚本附近没有换调色板指令，按场景调色板 0 处理（总览图肉眼看颜色正常；8 段是否该用 6 未定）
PALETTE = {0: 0, 1: 0, 2: 0, 3: 2, 4: 0, 5: 0, 6: 3, 7: 6, 8: 0, 9: 0, 10: 8, 11: 0}


def decode_frame(rng, screen):
    """把一帧差分数据写进 screen（长 64000 的 uint8 数组，原地修改）。"""
    ptr, dst, L = 0, 0, len(rng)

    def put(px):  # 写一段像素，越界部分丢弃
        nonlocal dst
        n = len(px)
        end = min(dst + n, N)
        if end > dst:
            screen[dst:end] = np.frombuffer(px[:end - dst], dtype=np.uint8)
        dst += n

    while ptr < L:
        d = rng[ptr]
        ptr += 1
        if d in (0x00, 0x13):
            return
        elif d == 0x02:
            dst += 2
        elif d == 0x03:
            dst += (rng[ptr] + 1) * 2
            ptr += 1
        elif d == 0x04:
            dst += ((rng[ptr] | rng[ptr + 1] << 8) + 1) * 2
            ptr += 2
        elif 0x06 <= d <= 0x0a:
            n = (d - 0x05) * 2
            put(rng[ptr:ptr + n])
            ptr += n
        elif d == 0x0b:
            n = (rng[ptr] + 1) * 2
            ptr += 1
            put(rng[ptr:ptr + n])
            ptr += n
        elif d == 0x0c:
            n = ((rng[ptr] | rng[ptr + 1] << 8) + 1) * 2
            ptr += 2
            put(rng[ptr:ptr + n])
            ptr += n
        elif 0x0d <= d <= 0x10:
            put(rng[ptr:ptr + 2] * (d - 0x0b))
            ptr += 2
        elif d == 0x11:
            n = rng[ptr] + 1
            ptr += 1
            put(rng[ptr:ptr + 2] * n)
            ptr += 2
        elif d == 0x12:
            n = (rng[ptr] | rng[ptr + 1] << 8) + 1
            ptr += 2
            put(rng[ptr:ptr + 2] * n)
            ptr += 2


def decode_segment(src_dir):
    """逐帧解一段，产出 (帧号, 320x200 调色板编号图)。从全黑开始，与引擎从 0 帧播放一致。"""
    screen = np.zeros(N, dtype=np.uint8)
    names = sorted(f for f in os.listdir(src_dir) if f.endswith(".bin"))
    for name in names:
        decode_frame(open(os.path.join(src_dir, name), "rb").read(), screen)
        yield int(name[:-4]), screen.reshape(H, W).copy()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default="dump/rng")
    ap.add_argument("--out", default="dump/rng_png")
    ap.add_argument("--pat", default="dump/pat")
    ap.add_argument("--seg", type=int, nargs="*", help="只解这些段（默认全部）")
    ap.add_argument("--pal", nargs="*", default=[], help="覆盖调色板，如 5=1")
    a = ap.parse_args()
    pal_of = dict(PALETTE)
    for kv in a.pal:
        k, v = kv.split("=")
        pal_of[int(k)] = int(v)
    segs = a.seg if a.seg else sorted(int(d) for d in os.listdir(a.src) if d.isdigit())
    for s in segs:
        pal, _ = read_palettes(open(os.path.join(a.pat, "%04d.bin" % pal_of.get(s, 0)), "rb").read())
        od = os.path.join(a.out, "%04d" % s)
        os.makedirs(od, exist_ok=True)
        n = 0
        for f, idx in decode_segment(os.path.join(a.src, "%04d" % s)):
            Image.fromarray(pal[idx], "RGB").save(os.path.join(od, "%04d.png" % f))
            n += 1
        print("段 %d：%d 帧，调色板 %d → %s" % (s, n, pal_of.get(s, 0), od))


if __name__ == "__main__":
    main()
