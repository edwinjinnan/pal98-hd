#!/usr/bin/env python3
"""把 Steam 版仙剑98 的 MSG_xxx.txt / WORD_xxx.txt（UTF-16LE，「ID:内容」）
转成 SDLPAL 的 MessageFileName 格式（UTF-8，[BEGIN MESSAGE]/[BEGIN WORDS] 段）。

SDLPAL 的消息文件按「脚本里的一段对话」组织（script.c MESSAGE_GetSpan）：从一条显示对话指令
(0xFFFF) 起，后面紧跟的 0xFFFF 只要消息号连续就并入同一段，中间夹的清对话框指令 (0x008E) 记作
[CLEAR MESSAGE]；查找时按 (段首消息号, 段长) 取。脚本可能从段中间跳进来，所以每条 0xFFFF 都各生成
一段从它开始的。脚本取自 SSS.MKF 第 4 块（每条 8 字节：指令 + 3 个操作数）。

用法: steam2msg.py <MSG_chs.txt> <WORD_chs.txt> <SSS.MKF> <输出.msg>
"""
import struct
import sys


def read_table(path):
    table = {}
    with open(path, encoding="utf-16") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if not line or line.startswith(";"):
                continue
            key, sep, val = line.partition(":")
            if not sep or not key.strip().isdigit():
                continue
            table[int(key)] = val  # 重复编号时后面覆盖前面（与 Steam 文件头说明一致）
    return table


def read_scripts(sss_path):
    d = open(sss_path, "rb").read()
    o = struct.unpack_from("<6I", d, 0)
    raw = d[o[4]:o[5]]
    return [struct.unpack_from("<4H", raw, i) for i in range(0, len(raw) - 7, 8)]


def blocks(scripts):
    """照搬 MESSAGE_GetSpan：每条 0xFFFF 起一段 → {(首, 尾): [消息号或 0=清屏, ...]}。"""
    out = {}
    n = len(scripts)
    for i, (op, a0, _, _) in enumerate(scripts):
        if op != 0xFFFF:
            continue
        first = last = a0
        seq = []
        j = i
        if j + 1 < n and scripts[j + 1][0] == 0xFFFF and scripts[j + 1][1] != last + 1:
            seq = [first]
        else:
            beginning = True
            while j < n and ((scripts[j][0] == 0xFFFF and (beginning or scripts[j][1] == last + 1))
                             or scripts[j][0] == 0x008E):
                if scripts[j][0] == 0xFFFF:
                    last = scripts[j][1]
                    seq.append(last)
                else:
                    seq.append(0)
                j += 1
                beginning = False
        out.setdefault((first, last), seq)
    return out


def main(msg_path, word_path, sss_path, out_path):
    msgs = read_table(msg_path)
    words = read_table(word_path)
    out = []
    bl = blocks(read_scripts(sss_path))
    for (first, last), seq in sorted(bl.items()):
        out.append(f"[BEGIN MESSAGE] {first}")
        for m in seq:
            out.append("[CLEAR MESSAGE]" if m == 0 else msgs.get(m, ""))
        out.append(f"[END MESSAGE] {last}")
    out.append("[BEGIN WORDS]")
    out.extend(f"{k}={v}" for k, v in sorted(words.items()) if k > 0)
    out.append("[END WORDS]")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    print(f"messages={len(msgs)}, blocks={len(bl)}, words={len(words)} -> {out_path}")


if __name__ == "__main__":
    main(*sys.argv[1:5])
