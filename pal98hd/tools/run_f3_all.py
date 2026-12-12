#!/usr/bin/env python3
"""按套批量重画我方战斗形象：每套按帧号两两一组（run_f3.sh），3 套同时跑。用法：run_f3_all.py <前缀> <套号...>"""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import battle_prompts  # noqa: E402


def run(n, prefix):
    fr = sorted(battle_prompts.frames_of(n))
    pairs = [f"{fr[i]}-{fr[i + 1]}" if i + 1 < len(fr) and fr[i + 1] == fr[i] + 1 else f"{fr[i]}-{fr[i]}"
             for i in range(0, len(fr), 2)]
    # 不连号的帧（如 f8 的 0、3…）不能写成 a-b 区间，逐帧单独画
    fixed = []
    for i in range(0, len(fr), 2):
        if i + 1 < len(fr) and fr[i + 1] == fr[i] + 1:
            fixed.append(f"{fr[i]}-{fr[i + 1]}")
        else:
            fixed.append(f"{fr[i]}-{fr[i]}")
            if i + 1 < len(fr):
                fixed.append(f"{fr[i + 1]}-{fr[i + 1]}")
    r = subprocess.run(["bash", "tools/run_f3.sh", str(n), *fixed], cwd=ROOT, capture_output=True, text=True,
                       env={**os.environ, "PREFIX": prefix})
    return r.stdout.strip()


if __name__ == "__main__":
    prefix = sys.argv[1]
    sets = [int(x) for x in sys.argv[2:]]
    with ThreadPoolExecutor(3) as ex:
        for out in ex.map(lambda n: run(n, prefix), sets):
            print(out, flush=True)
