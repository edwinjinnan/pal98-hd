#!/usr/bin/env python3
"""李逍遥各动作套统一形象（2026-12-11）：用户发现开场他在两种 Q 版造型之间来回切——行走套（mgo 2）和动作套
（627 比划、193 跪倒等）是各自独立让 AI 画的，脸型发色都不同。这里拿行走套四个朝向的高清帧做参考图，
按 work/lxy/<NNNN>.json 的逐帧描述把他的单人动作套全部重画（--free Q 版，与行走套同款）。
用法：run_lxy.py <块号...>（先备份到 work/lxy/backup/）"""
import json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from palfmt import rle_key, sprite_frames  # noqa: E402
from run_qfix import PY, BASE, positions  # noqa: E402

W = os.path.join(ROOT, "work", "lxy")
LOCK = os.environ.get("LXY_LOCK") == "1"   # 贴原版轮廓模式（飞跃、翻滚这类大幅动作，Q 版大头会超出帧边被截）


def frames_of(n):
    return sprite_frames(open(os.path.join(ROOT, "dump", "mgo", f"{n:04d}.bin"), "rb").read()) or []


def hd(f):
    return os.path.join(ROOT, "pack", "hd2d", f"{rle_key(f):016x}.png")


def ref_sheet():
    out = os.path.join(W, "ref_0002.png")
    fr = frames_of(2)
    ims = [Image.open(hd(fr[i])).convert("RGBA") for i in (0, 3, 6, 9)]
    s = Image.new("RGBA", (sum(i.width for i in ims) + 20 * 5, max(i.height for i in ims) + 40), (255, 0, 255, 255))
    x = 20
    for im in ims:
        s.alpha_composite(im, (x, 20)); x += im.width + 20
    s.convert("RGB").save(out)
    return out


def backup(n):
    b = os.path.join(W, "backup")
    os.makedirs(b, exist_ok=True)
    for f in frames_of(n):
        p = hd(f)
        if os.path.exists(p) and not os.path.exists(os.path.join(b, os.path.basename(p))):
            shutil.copy2(p, b)


def run(n, g, keys, ref):
    d = json.load(open(os.path.join(W, f"{n:04d}.json"), encoding="utf-8"))
    ks, names, where = positions(n, keys)
    body = "\n".join(f"- {names[k]}: {d['frames'].get(str(i), '')}" for k, i in enumerate(ks))
    p = BASE.format(n=len(ks), where=where, who=d["who"], frames=body, **{"not": d["not"]})
    work = os.path.join(W, f"g_{n:04d}_{g}" + ("_lock" if LOCK else ""))
    cmd = [PY, "tools/repaint_sprites.py", "pack/hd2d", work, *[f"mgo:{n}#{i}-{i}" for i in ks], *([] if LOCK else ["--free"]),
           "--prompt", p, "--ref", ref]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return n, g, (r.stdout.strip().splitlines() or [r.stderr.strip()[-300:]])[-1]


if __name__ == "__main__":
    ref = ref_sheet()
    jobs = []
    for n in map(int, sys.argv[1:]):
        backup(n)
        idx = sorted(int(k) for k in json.load(open(os.path.join(W, f"{n:04d}.json")))["frames"])
        for g in range(0, len(idx), 4):
            jobs.append((n, g // 4, idx[g:g + 4]))
    with ThreadPoolExecutor(6) as ex:
        for n, g, line in ex.map(lambda j: run(*j, ref), jobs):
            print(f"{n:04d} g{g}: {line}", flush=True)
