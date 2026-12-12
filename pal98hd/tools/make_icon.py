#!/usr/bin/env python3
"""App 图标（2026-12-11 第二版）：用户嫌第一版只有一个「仙」字、没体现仙剑内容。拿重制版里已画好的李逍遥（插画 60）、
赵灵儿（插画 62）当参考图，按几个方向各画一张 1024 方图，存 work/icon2/<名>.png。用法：make_icon.py [名...]"""
import io, os, sys
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from imgapi import DEFAULT_MODEL, edit  # noqa: E402
from palfmt import fnv_key  # noqa: E402
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "work", "icon2")
COMMON = ("Square iOS app icon artwork for the HD remake of the classic Chinese wuxia RPG 'Chinese Paladin: Sword and Fairy' "
          "(仙剑奇侠传, 1995). Rich, refined, premium hand-painted illustration in the same style as the reference images, "
          "designed to read clearly at small sizes: one strong focal subject, simple silhouette, high contrast, full-bleed "
          "edge to edge (no white margin, no rounded-corner frame, no border, no device mockup). ")
IDEAS = {
    "pair": COMMON + "Li Xiaoyao (young swordsman, black high ponytail, beige scarf, sword on his back) and Zhao Ling'er "
            "(long black hair with blue ribbons, white and deep-blue dress) seen from behind, standing side by side on a rock "
            "above the lotus lake of Xianling Island under a huge glowing full moon, misty mountains, deep blue night. "
            "Two elegant gold calligraphy characters 仙剑 at the top. No other text.",
    "sword": COMMON + "An ancient Chinese sword planted upright in a lotus pond on Xianling Island, a long blue silk ribbon "
             "(Zhao Ling'er's hair ribbon) tied around its hilt fluttering in the wind, pink lotus flowers around, a huge full "
             "moon behind it and misty ink-wash mountains, soft moonlight, teal and deep blue palette with warm gold accents. "
             "No text.",
    "hero": COMMON + "Bust portrait of Li Xiaoyao, the young swordsman from the reference image (black spiky high ponytail, "
            "confident gentle smile, beige scarf), holding his sword raised in front of him, looking toward the viewer, "
            "with a full moon and misty ink-wash mountains behind, a few drifting lotus petals. No text.",
}


def refs():
    out = []
    for n in (60, 62):
        k = fnv_key(open(os.path.join(ROOT, "dump", "fbp", f"{n:04d}.bin"), "rb").read())
        p = os.path.join(ROOT, "pack", "hd2d", f"{k:016x}.ai.png")     # 用 AI 原版（无盖字），免得参考图里的诗字被照抄
        im = Image.open(p).convert("RGB"); b = io.BytesIO(); im.save(b, "PNG"); out.append(b.getvalue())
    return out


def one(name, rs):
    canvas = Image.new("RGB", (1024, 1024), (10, 14, 30)); b = io.BytesIO(); canvas.save(b, "PNG")
    data = edit(b.getvalue(), IDEAS[name] + " The other images show the characters as drawn in this remake: match their look.",
                "1024x1024", DEFAULT_MODEL, refs=tuple(rs))
    open(os.path.join(OUT, f"{name}.png"), "wb").write(data)
    return name


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    names = sys.argv[1:] or list(IDEAS)
    rs = refs()
    with ThreadPoolExecutor(3) as ex:
        for n in ex.map(lambda n: one(n, rs), names):
            print("->", n)
