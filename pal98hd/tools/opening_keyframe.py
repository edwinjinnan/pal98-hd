#!/usr/bin/env python3
"""开场重制：按原版开场 2.AVI 某一时刻的构图，让 GPT 画一张高清电影感首帧（16:9），给 Seedance 做图生视频的首帧。
人物参考用重制版里已画好的李逍遥 / 赵灵儿头像（补过头顶的 ui/face 版）。
用法：opening_keyframe.py <镜头名> <原片秒数> <提示词文件> [--refs lxy,linger] [--out 路径]"""
import argparse, io, os, subprocess, sys
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from imgapi import DEFAULT_MODEL, edit  # noqa: E402
from palfmt import rle_key  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
AVI = os.path.join(ROOT, "work", "ios_stage", "2.AVI")
REF = {"lxy": 1, "linger": 11}
STYLE = (" Style: a modern high-end cinematic CG remake of a classic 1995 Chinese wuxia RPG opening (Chinese Paladin / "
         "仙剑奇侠传): photoreal Chinese landscape painting atmosphere, soft volumetric light, rich detail, film grain, "
         "16:9 widescreen composition filling the entire frame. Keep the same composition, camera angle, layout and "
         "colour mood as the input frame from the original 1995 opening. No text, no subtitles, no watermark, no border.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name"); ap.add_argument("t", type=float); ap.add_argument("prompt")
    ap.add_argument("--refs", default=""); ap.add_argument("--out", default="")
    a = ap.parse_args()
    out = a.out or os.path.join(ROOT, "work", "opening", f"kf_{a.name}.png")
    src = os.path.join(ROOT, "work", "opening", f"src_{a.name}.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(a.t), "-i", AVI, "-frames:v", "1", src], check=True)
    im = Image.open(src).convert("RGB")
    cw, ch = 1536, 1024                       # AI 画布 3:2；原片 1.6:1 放进 16:9 区域居中，上下留给 AI 补满
    canvas = Image.new("RGB", (cw, ch), (0, 0, 0))
    fh = cw * 9 // 16; fy = (ch - fh) // 2
    k = max(cw / im.width, fh / im.height)
    big = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    canvas.paste(big.crop(((big.width - cw) // 2, (big.height - fh) // 2, (big.width - cw) // 2 + cw, (big.height - fh) // 2 + fh)), (0, fy))
    buf = io.BytesIO(); canvas.save(buf, "PNG")
    refs = []
    for r in filter(None, a.refs.split(",")):
        k2 = f"{rle_key(open(os.path.join(ROOT, 'dump', 'rgm', f'{REF[r]:04d}.bin'), 'rb').read()):016x}"
        b = io.BytesIO(); Image.open(os.path.join(ROOT, "pack", "hd2d", "ui", "face", f"{k2}.png")).convert("RGB").save(b, "PNG"); refs.append(b.getvalue())
    prompt = open(a.prompt, encoding="utf-8").read().strip() + STYLE
    if refs:
        prompt += " The extra images are the characters' official portraits in this remake: match their faces, hair and clothes."
    data = edit(buf.getvalue(), prompt, f"{cw}x{ch}", DEFAULT_MODEL, refs=tuple(refs))
    ai = Image.open(io.BytesIO(data)).convert("RGB").resize((cw, ch), Image.LANCZOS)
    ai.crop((0, fy, cw, fy + fh)).save(out)
    print("->", out)


if __name__ == "__main__":
    main()
