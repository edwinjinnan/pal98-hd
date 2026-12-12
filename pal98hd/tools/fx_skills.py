#!/usr/bin/env python3
"""按规则生成逐技能动效表 pack/hd2d/fx/skills.txt（2026-12-11）。
数据来自原版 DATA.MKF #4（法术）、SSS.MKF #2（对象）、WORD_chs.txt（名字）。
分档规则（只看原版数据，不靠人工）：
  辅助：类型 4/5（对我方用）或元素 7  → 只调色
  大招：召唤（类型 9）或基础伤害 ≥ 280 → 蓄力压暗、推镜、速度线、强闪白强震、顿帧
  重招：基础伤害 150–279            → 压暗、调色、闪白、震屏
  普通：其余有伤害的                  → 轻调色、轻闪白、轻震
  特殊（伤害 0 或 ≥ 60000 的状态类）  → 轻调色，不震
已有 fx/skills.txt 里标了「手调」的行保留不覆盖。
用法：fx_skills.py [美术包目录=pack/hd2d]"""
import os
import re
import struct
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
G = os.path.join(ROOT, "game", "PAL", "PAL98")

# 元素颜色：0 无（剑气/内力）1 风 2 雷 3 冰水 4 火 5 土 6 毒 7 辅助
COLOR = {0: (0.75, 0.85, 1.0), 1: (0.6, 1.0, 0.75), 2: (0.78, 0.72, 1.0), 3: (0.55, 0.85, 1.0),
         4: (1.0, 0.55, 0.25), 5: (0.95, 0.75, 0.4), 6: (0.72, 0.45, 0.9), 7: (1.0, 0.92, 0.6)}
TIER = {
    "辅助": dict(dim=0.0, zoom=0.0, lines=0.0, flash=0.0, shake=0.0, tint=0.18, hitstop=0),
    "特殊": dict(dim=0.15, zoom=0.0, lines=0.0, flash=0.0, shake=0.0, tint=0.2, hitstop=0),
    "普通": dict(dim=0.0, zoom=0.0, lines=0.0, flash=0.12, shake=0.25, tint=0.12, hitstop=0),
    "重招": dict(dim=0.3, zoom=0.0, lines=0.0, flash=0.3, shake=0.5, tint=0.2, hitstop=50),
    "大招": dict(dim=0.55, zoom=0.07, lines=1.0, flash=0.55, shake=0.85, tint=0.28, hitstop=100),
}


def mkf(p):
    d = open(p, "rb").read()
    n = struct.unpack_from("<I", d, 0)[0] // 4
    o = [struct.unpack_from("<I", d, 4 * i)[0] for i in range(n)]
    return [d[o[i]:o[i + 1]] for i in range(n - 1)]


def tier(t, dmg, elem):
    if t in (4, 5) or elem == 7:
        return "辅助"
    if t == 9 or (dmg >= 280 and dmg < 60000):
        return "大招"
    if dmg == 0 or dmg >= 60000:
        return "特殊"
    if dmg >= 150:
        return "重招"
    return "普通"


def main(art):
    D, S = mkf(os.path.join(G, "Data.mkf")), mkf(os.path.join(G, "Sss.mkf"))
    W = {}
    for line in open(os.path.join(G, "WORD_chs.txt"), encoding="utf-16").read().splitlines():
        m = re.match(r"\s*(\d+):(.*)", line)
        if m:
            W[int(m.group(1))] = m.group(2).strip()
    O = [struct.unpack_from("<7H", S[2], i * 14) for i in range(len(S[2]) // 14)]
    M = [struct.unpack_from("<16H", D[4], i * 32) for i in range(len(D[4]) // 32)]
    names = {}
    for i in range(0x127, 0x18E):
        if i < len(O) and O[i][0] < len(M):
            names.setdefault(O[i][0], W.get(i, "?"))
    out = os.path.join(art, "fx", "skills.txt")
    keep = {}
    if os.path.exists(out):
        for line in open(out, encoding="utf-8"):
            m = re.match(r"magic (\d+) ", line)
            if m and "手调" in line:
                keep[int(m.group(1))] = line.rstrip("\n")
    lines = ["# 逐技能动效表，tools/fx_skills.py 按规则生成；行尾注释写「手调」的行重新生成时保留。",
             "# 键：dim 压暗 zoom 推镜 lines 速度线 flash 闪白 shake 震屏 tint 调色 color 元素色 hitstop 顿帧毫秒"]
    count = {}
    for mn in sorted(names):
        if mn in keep:
            lines.append(keep[mn])
            continue
        v = M[mn]
        t, dmg, elem = v[1], v[13], v[14]
        k = tier(t, dmg, elem)
        count[k] = count.get(k, 0) + 1
        p = TIER[k]
        c = COLOR.get(elem, COLOR[0])
        lines.append(f"magic {mn} dim={p['dim']} zoom={p['zoom']} lines={p['lines']} flash={p['flash']} "
                     f"shake={p['shake']} tint={p['tint']} color={c[0]},{c[1]},{c[2]} hitstop={p['hitstop']}"
                     f"  # {names[mn]} {k}（类型 {t} 伤害 {dmg} 元素 {elem}）")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(out, "共", len(names), "个法术", count, "保留手调", len(keep))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "pack", "hd2d"))
