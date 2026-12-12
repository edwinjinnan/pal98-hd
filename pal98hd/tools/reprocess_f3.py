#!/usr/bin/env python3
"""我方战斗形象：按当前后处理规则复用 AI 原图重出（不调 AI）。按前缀顺序处理，后面的覆盖前面的。
用法：reprocess_f3.py <前缀1,前缀2,...> [--skip 目录名,...]"""
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import battle_prompts  # noqa: E402

prefixes = sys.argv[1].split(",")
skip = set(sys.argv[sys.argv.index("--skip") + 1].split(",")) if "--skip" in sys.argv else set()
for pre in prefixes:
    for d in sorted(glob.glob(os.path.join(ROOT, "work", f"{pre}_f*_*"))):
        name = os.path.basename(d)
        if name in skip or not os.path.exists(os.path.join(d, "report.json")):
            continue
        rep = json.load(open(os.path.join(d, "report.json")))
        idx = [int(r["frame"].split("#")[1]) for r in rep]
        n = int(rep[0]["frame"].split("#")[0].split(":")[1])
        spec = f"f:{n}#{min(idx)}-{max(idx)}"
        r = subprocess.run([os.path.join(ROOT, ".venv", "bin", "python"), "tools/repaint_sprites.py", "pack/hd2d", d,
                            spec, "--reuse", "--prompt", "x", "--key", battle_prompts.SETS[n]["key"]],
                           cwd=ROOT, capture_output=True, text=True)
        print(name, (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:]])[-1], flush=True)
