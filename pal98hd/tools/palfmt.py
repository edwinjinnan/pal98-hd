"""仙剑98 图像格式解码（对照 SDLPAL palcommon.c / palette.c 的实现写的）。

- 精灵（sprite）：开头是 WORD 偏移表，帧数 = word[0] - 1（PAL_SpriteGetNumFrames）；
  第 i 帧在 word[i]*2 处（PAL_SpriteGetFrame，含 0x18444 截断特例）。
- RLE 位图：可选 02 00 00 00 头；宽、高各一个 WORD；随后字节 T：
  T&0x80 且 T<=0x80+宽 → 跳过 T-0x80 个透明像素；否则后面跟 T 个像素。
- FBP：320x200 原始调色板编号。
- 调色板：PAT 每块 256*3 字节 6 位色（×4）；块长 1536 时后半是夜晚调色板。
"""
import struct
import numpy as np

TRANSPARENT = -1


def sprite_frames(buf):
    """返回精灵里每帧 RLE 数据的切片列表；不是合法精灵返回 None。"""
    if len(buf) < 2:
        return None
    count = buf[0] | buf[1] << 8
    n = count - 1
    if n <= 0 or count * 2 > len(buf):
        return None
    out = []
    for i in range(n):
        off = (buf[2 * i] | buf[2 * i + 1] << 8) << 1
        if off == 0x18444:
            off &= 0xFFFF
        if off >= len(buf):
            return None
        out.append(buf[off:])
    # 引擎的 PAL_SpriteGetFrame 允许取到第 count-1 帧（源码注释「Hack for broken sprites like the
    # Bloody-Mouth Bug」）：有些精灵把最后一帧藏在这个槽里（如前期敌人的攻击帧）。只有它是一张完整的位图、
    # 并且正好写到文件末尾（最多 1 字节补齐）才算真帧；不满足的是垃圾数据，引擎也不会用到
    off = (buf[2 * n] | buf[2 * n + 1] << 8) << 1
    if off == 0x18444:
        off &= 0xFFFF
    end = _rle_end(buf, off)
    if end is not None and 0 <= len(buf) - end <= 1:
        out.append(buf[off:])
    return out


def _rle_end(buf, off):
    """从 off 起的一张 RLE 位图在 buf 里结束的位置；不是合法位图返回 None。"""
    if off + 4 > len(buf):
        return None
    q = off + 4 if buf[off:off + 4] == b"\x02\x00\x00\x00" else off
    if q + 4 > len(buf):
        return None
    w, h = struct.unpack_from("<HH", buf, q)
    if w == 0 or h == 0 or w > 640 or h > 480:
        return None
    total, i, p = w * h, 0, q + 4
    while i < total:
        if p >= len(buf):
            return None
        t = buf[p]
        p += 1
        if t & 0x80 and t <= 0x80 + w:
            i += t - 0x80
        else:
            i += t
            p += t
    return p if p <= len(buf) else None


def rle_decode(buf):
    """解 RLE 位图 → (h,w) int16 数组，透明为 -1；格式不对返回 None。"""
    if len(buf) >= 4 and buf[:4] == b"\x02\x00\x00\x00":
        buf = buf[4:]
    if len(buf) < 4:
        return None
    w, h = struct.unpack_from("<HH", buf)
    if w == 0 or h == 0 or w > 640 or h > 480:
        return None
    total = w * h
    img = np.full(total, TRANSPARENT, dtype=np.int16)
    i, p = 0, 4
    while i < total:
        if p >= len(buf):
            return None
        t = buf[p]
        p += 1
        if t & 0x80 and t <= 0x80 + w:
            i += t - 0x80
        else:
            seg = buf[p:p + t]
            if len(seg) < t:
                return None
            n = min(t, total - i)
            img[i:i + n] = np.frombuffer(seg[:n], dtype=np.uint8)
            i += t
            p += t
    return img.reshape(h, w)


def read_palettes(pat_chunk):
    """→ (白天调色板, 夜晚调色板或 None)，各为 (256,3) uint8。"""
    a = np.frombuffer(pat_chunk, dtype=np.uint8)
    day = (a[:768].reshape(256, 3).astype(np.uint16) * 4).clip(0, 255).astype(np.uint8)
    night = None
    if len(a) >= 1536:
        night = (a[768:1536].reshape(256, 3).astype(np.uint16) * 4).clip(0, 255).astype(np.uint8)
    return day, night


def to_rgba(idx, pal):
    """调色板编号图 → RGBA（透明 -1 → alpha 0）。"""
    h, w = idx.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    m = idx >= 0
    rgba[m, :3] = pal[idx[m]]
    rgba[m, 3] = 255
    return rgba


FNV_OFFSET = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3


def fnv_key(data):
    """与引擎 VIDEO_GPU_HDHash 相同：FNV-1a 64，最低位置 1。"""
    h = FNV_OFFSET
    for b in data:
        h = ((h ^ b) * FNV_PRIME) & 0xFFFFFFFFFFFFFFFF
    return h | 1


def rle_bytes(buf):
    """RLE 位图从宽高开始到像素结束的字节（去掉可选 02 00 00 00 头），即引擎算指纹的范围。"""
    if len(buf) >= 4 and buf[:4] == b"\x02\x00\x00\x00":
        buf = buf[4:]
    w, h = struct.unpack_from("<HH", buf)
    total, i, p = w * h, 0, 4
    while i < total:
        t = buf[p]
        p += 1
        if t & 0x80 and t <= 0x80 + w:
            i += t - 0x80
        else:
            p += t
            i += t
    return bytes(buf[:p])


def rle_key(buf):
    return fnv_key(rle_bytes(buf))
