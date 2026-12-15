#!/usr/bin/env python3
"""单文件 IPA 用的压缩资料包（2026-12-12，用户：「一个 IPA 和一个游戏资料包就是全部需要的东西」，选「首次启动转换一次」方案）。
输出 out/release/payload/，Xcode 工程把两个目录原样拷进 App 包：
  game/       原版游戏文件 + 中文文本 + 默认配置 sdlpal.cfg.default（App 首次启动拷到 Documents）
  hd2d_pack/  压缩美术包：
    map/NNNN/x_y.avif        地图整景图（母版 PNG → AVIF q65；装机时转 JPEG q85，最终 PSNR 与现发行包 JPEG q75 持平，
                             实测 35.3 vs 35.4）；x_y.a.png 透明度、lights.txt 原样
    map/NNNN/g/x_y.webp      法线深度（发行包 128² PNG → WebP 无损，引擎直接读）
    <指纹>.webp              精灵 / 头像（母版 PNG → WebP q95，透明度无损，引擎直接读）
    rng/NNNN/frames.mp4、avi/N/frames.mp4   过场帧序列（母版 JPEG → HEVC，装机时逐帧转回 JPEG q85）；plate 文件原样
    ui/ glyphs* fx/          原样（引擎直接读）
    manifest.json            版本号 + 每段过场的帧数（装机校验用）+ 文件数
装机转换见 sdlpal/ios/SDLPal/SDLPal/PALInstaller.m。
用法：build_release.py [--jobs 16] [--only map|sprite|g|video|copy]"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MASTER = os.path.join(ROOT, "pack", "hd2d")
DIST = os.path.join(ROOT, "pack", "hd2d_c")
STAGE = os.path.join(ROOT, "work", "ios_stage")
OUT = os.path.join(ROOT, "out", "release", "payload")
PACK = os.path.join(OUT, "hd2d_pack")
AVIF_Q, WEBP_Q, CRF = "65", "95", "20"
SKIP_GAME = {"hd2d", "sdlpal.cfg", "sdlpal.log", "hd_settings.txt", "dtest", "placeholder"}


def newer(src, dst):
    return not os.path.exists(dst) or os.path.getmtime(src) > os.path.getmtime(dst)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(cmd) + "\n" + r.stderr[-500:])


def enc_map(args):
    src, dst = args
    if newer(src, dst):
        tmp = dst + ".tmp.avif"
        run(["avifenc", "-q", AVIF_Q, "-s", "6", "-j", "1", "--ignore-icc", src, tmp])
        os.replace(tmp, dst)
    return 1


def enc_webp(args):
    src, dst, lossless = args
    if newer(src, dst):
        tmp = dst + ".tmp.webp"
        if lossless:
            run(["cwebp", "-quiet", "-lossless", "-z", "6", "-exact", src, "-o", tmp])
        else:
            run(["cwebp", "-quiet", "-q", WEBP_Q, "-alpha_q", "100", "-exact", src, "-o", tmp])
        os.replace(tmp, dst)
    return 1


def enc_video(args):
    src_dir, dst, n = args
    if not os.path.exists(dst) or any(os.path.getmtime(os.path.join(src_dir, f"{i:04d}.jpg")) > os.path.getmtime(dst)
                                      for i in range(n)):
        tmp = dst + ".tmp.mp4"
        run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", "15", "-i", os.path.join(src_dir, "%04d.jpg"),
             "-frames:v", str(n), "-c:v", "libx265", "-crf", CRF, "-preset", "slow", "-tag:v", "hvc1",
             "-pix_fmt", "yuv420p", "-x265-params", "log-level=error", "-fps_mode", "passthrough", tmp])
        got = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                              "stream=nb_read_frames", "-of", "csv=p=0", tmp], capture_output=True, text=True).stdout.strip()
        if int(got or 0) != n:
            raise RuntimeError(f"{src_dir}: 帧数 {got} ≠ {n}")
        os.replace(tmp, dst)
    return n


def frames(d):
    fs = sorted(f for f in os.listdir(d) if len(f) == 8 and f.endswith(".jpg") and f[:4].isdigit())
    n = len(fs)
    assert fs == [f"{i:04d}.jpg" for i in range(n)], d + " 帧号不连续"
    return n


def main():
    a = sys.argv[1:]
    jobs = int(a[a.index("--jobs") + 1]) if "--jobs" in a else os.cpu_count()
    only = a[a.index("--only") + 1] if "--only" in a else None
    os.makedirs(PACK, exist_ok=True)
    man = {"files": {}, "videos": {}}
    ex = ProcessPoolExecutor(jobs)

    # 1. 原版游戏文件
    if only in (None, "copy"):
        g = os.path.join(OUT, "game")
        os.makedirs(g, exist_ok=True)
        for f in os.listdir(STAGE):
            if f in SKIP_GAME or f.endswith(".rpg"):
                continue
            s, d = os.path.join(STAGE, f), os.path.join(g, f)
            if os.path.isdir(s):
                shutil.copytree(s, d, dirs_exist_ok=True)
            elif newer(s, d):
                shutil.copy2(s, d)
        shutil.copy2(os.path.join(STAGE, "sdlpal.cfg"), os.path.join(g, "sdlpal.cfg.default"))
        # 界面、字形、特效、灯光、透明度：原样
        for f in os.listdir(DIST):
            s = os.path.join(DIST, f)
            if f in ("ui", "fx") or f.startswith("glyphs"):
                d = os.path.join(PACK, f)
                (shutil.copytree(s, d, dirs_exist_ok=True) if os.path.isdir(s) else shutil.copy2(s, d))
        for m in os.listdir(os.path.join(DIST, "map")):
            sd, dd = os.path.join(DIST, "map", m), os.path.join(PACK, "map", m)
            os.makedirs(dd, exist_ok=True)
            for f in os.listdir(sd):
                if f == "lights.txt" or f.endswith(".a.png"):
                    shutil.copy2(os.path.join(sd, f), os.path.join(dd, f))
            # 块变成全不透明后 pack_compress 会删掉 <块>.a.png，这里也要删，否则发行包留着旧透明度，
            # iOS（装机按 .a.png 取透明度）把这块当透明、退回原版（2026-12-15 补画后 307 块）
            for f in os.listdir(dd):
                if f.endswith(".a.png") and not os.path.exists(os.path.join(sd, f)):
                    os.remove(os.path.join(dd, f))
        for kind in ("rng", "avi"):
            for seg in os.listdir(os.path.join(DIST, kind)):
                for f in os.listdir(os.path.join(DIST, kind, seg)):
                    if f.startswith("plate"):
                        os.makedirs(os.path.join(PACK, kind, seg), exist_ok=True)
                        shutil.copy2(os.path.join(DIST, kind, seg, f), os.path.join(PACK, kind, seg, f))
        print("原样拷贝完成", flush=True)

    # 2. 地图整景图 → AVIF
    if only in (None, "map"):
        js = []
        for m in sorted(os.listdir(os.path.join(MASTER, "map"))):
            sd = os.path.join(MASTER, "map", m)
            if not os.path.isdir(sd):
                continue
            os.makedirs(os.path.join(PACK, "map", m), exist_ok=True)
            for f in os.listdir(sd):
                if f.endswith(".png") and "_" in f and f.count(".") == 1:
                    js.append((os.path.join(sd, f), os.path.join(PACK, "map", m, f[:-4] + ".avif")))
        n = sum(ex.map(enc_map, js, chunksize=32))
        print("地图块", n, flush=True)

    # 3. 精灵 → WebP 有损；法线深度 → WebP 无损
    if only in (None, "sprite"):
        # 精灵 <指纹>.png 和满屏插画的扩画宽版 <指纹>_wide.png（主菜单、战斗背景；2026-12-12 第一版漏了 _wide，
        # 手机上主菜单两侧变成拉长的条纹）。<指纹>.ai.png 是工具备份，引擎不读，不打包
        js = [(os.path.join(MASTER, f), os.path.join(PACK, f[:-4] + ".webp"), False)
              for f in os.listdir(MASTER) if f.endswith(".png") and (len(f) == 20 or (len(f) == 25 and f.endswith("_wide.png")))]
        missing = [f for f in os.listdir(DIST) if os.path.isfile(os.path.join(DIST, f)) and f.endswith(".png")
                   and not f.endswith(".ai.png") and not f.startswith("glyphs")
                   and not (len(f) == 20 or (len(f) == 25 and f.endswith("_wide.png")))]
        if missing:
            raise SystemExit(f"发行包根目录有没归类的图，先确认引擎用不用：{missing[:10]}")
        print("精灵", sum(ex.map(enc_webp, js, chunksize=32)), flush=True)
    if only in (None, "g"):
        js = []
        for m in os.listdir(os.path.join(DIST, "map")):
            sd = os.path.join(DIST, "map", m, "g")
            if os.path.isdir(sd):
                os.makedirs(os.path.join(PACK, "map", m, "g"), exist_ok=True)
                js += [(os.path.join(sd, f), os.path.join(PACK, "map", m, "g", f[:-4] + ".webp"), True)
                       for f in os.listdir(sd) if f.endswith(".png")]
        print("法线深度", sum(ex.map(enc_webp, js, chunksize=64)), flush=True)

    # 4. 过场帧 → HEVC
    if only in (None, "video"):
        js = []
        for kind in ("rng", "avi"):
            for seg in sorted(os.listdir(os.path.join(MASTER, kind))):
                sd = os.path.join(MASTER, kind, seg)
                n = frames(sd)
                os.makedirs(os.path.join(PACK, kind, seg), exist_ok=True)
                js.append((sd, os.path.join(PACK, kind, seg, "frames.mp4"), n))
                man["videos"][f"{kind}/{seg}"] = n
        print("过场帧", sum(ex.map(enc_video, js)), flush=True)

    if only is None:
        cnt = {}
        for dp, dn, fn in os.walk(PACK):
            for f in fn:
                if not f.endswith(".tmp.avif") and not f.endswith(".tmp.webp") and f != "manifest.json":
                    ext = f.rsplit(".", 1)[-1]
                    cnt[ext] = cnt.get(ext, 0) + 1
        man["files"] = cnt
        # 文件清单：手机上直接按清单干活，不用开头再把 8 万多个文件挨个列一遍（2026-12-12 用户：开头卡在 0% 很久）
        lst = {"dirs": [], "images": [], "video_files": [], "plain": []}
        for dp, dn, fn in os.walk(PACK):
            rel = os.path.relpath(dp, PACK)
            if rel != ".":
                lst["dirs"].append(rel)
            for f in fn:
                r = f if rel == "." else f"{rel}/{f}"
                if f == "manifest.json" or ".tmp." in f:
                    continue
                lst["images" if f.endswith(".avif") else "video_files" if f.endswith("frames.mp4") else "plain"].append(r)
        man.update(lst)
        hs = hashlib.sha1()
        for dp, dn, fn in sorted(os.walk(PACK)):
            for f in sorted(fn):
                if f != "manifest.json":
                    hs.update(f"{os.path.relpath(os.path.join(dp, f), PACK)}:{os.path.getsize(os.path.join(dp, f))}\n".encode())
        h = hs.hexdigest()[:12]                     # 任何文件增删、大小变化都会换版本，手机上重新转换
        man["version"] = h
        json.dump(man, open(os.path.join(PACK, "manifest.json"), "w"), ensure_ascii=False, indent=1)
        print("版本", h, cnt, flush=True)


if __name__ == "__main__":
    main()
