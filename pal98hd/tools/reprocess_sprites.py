#!/usr/bin/env python3
"""用已有 AI 原图（--reuse）按当前后处理规则重出新包 pack/hd2d 里的全部精灵，不调 AI。
先跑主批再跑重画批（重画批的结果覆盖主批里被拒的套）。q_f_*（Q 版战斗形象）已被原比例版取代，跳过。
"""
import glob
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = os.path.join(ROOT, ".venv", "bin", "python")
PACK = os.path.join(ROOT, "pack", "hd2d")


def specs_of(d):
    if os.path.basename(d) == "ui_faces":
        return ["data:9#48-53"]
    # 按报告里的帧号钉死范围：AI 原图是按当时的帧数排的版，帧读取规则变了（如补上隐藏末帧）也不能错位
    rng = {}
    for r in json.load(open(os.path.join(d, "report.json"))):
        sp, i = r["frame"].split("#")
        lo, hi = rng.get(sp, (int(i), int(i)))
        rng[sp] = (min(lo, int(i)), max(hi, int(i)))
    return [f"{sp}#{lo}-{hi}" for sp, (lo, hi) in rng.items()]


def flags_of(name):
    if name.startswith(("q_char", "chibi_")):
        return ["--free"]
    if name.startswith(("rgm_", "ui_faces")):
        return ["--portrait"]
    return []


def run(d):
    name = os.path.basename(d)
    cmd = [PY, "tools/repaint_sprites.py", PACK, d, *specs_of(d), "--reuse", *flags_of(name)]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return name, r.returncode, (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:]])[-1]


def main():
    import sys
    pats = sys.argv[1].split(",") if len(sys.argv) > 1 else \
        ["f2_*", "abc8_[!r]*", "spr_abc_slp", "q_char_[!r]*", "q_prop_[!r]*", "chibi_lxy", "chibi_dama", "rgm_*", "ui_faces"]
    main_dirs, retry_dirs = [], []
    for p in pats:
        for d in sorted(glob.glob(os.path.join(ROOT, "work", p))):
            if os.path.exists(os.path.join(d, "ai.png")) and os.path.exists(os.path.join(d, "report.json")):
                main_dirs.append(d)
    for p in (["abc8_retry_*", "abch_*", "q_prop_retry_*"] if len(sys.argv) > 1 else ["abc8_retry_*", "q_char_retry_*", "q_prop_retry_*"]):
        retry_dirs += [d for d in sorted(glob.glob(os.path.join(ROOT, "work", p)))
                       if os.path.exists(os.path.join(d, "ai.png")) and os.path.exists(os.path.join(d, "report.json"))]
    log = open(os.path.join(ROOT, "work", "reprocess.log"), "w")
    for batch in (main_dirs, retry_dirs):
        with ThreadPoolExecutor(6) as ex:
            for name, rc, out in ex.map(run, batch):
                log.write(f"{'OK ' if rc == 0 else 'ERR'} {name}: {out}\n")
                log.flush()
    print("主批", len(main_dirs), "重画批", len(retry_dirs))


if __name__ == "__main__":
    main()
