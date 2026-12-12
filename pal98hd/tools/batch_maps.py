#!/usr/bin/env python3
"""全部地图：4 张并行跑 produce_map.py（已完成的跳过，可断点续跑），日志 work/batch_maps.log。
用法: batch_maps.py [--jobs 4] [--maps 1,2,3]
"""
import argparse
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = os.path.join(ROOT, ".venv", "bin", "python")


def done(m):
    p = os.path.join(ROOT, "work", "maps", f"{m:04d}.json")
    if not os.path.exists(p):
        return False
    r = json.load(open(p))
    return all(x["ok"] for x in r.get("results", [])) and len(r.get("results", [])) == len(r.get("jobs", []))


def run(m):
    if done(m):
        return m, "已完成，跳过"
    r = subprocess.run([PY, "tools/produce_map.py", str(m), "pack/hd2d"], cwd=ROOT, capture_output=True, text=True)
    lines = r.stdout.strip().splitlines()
    msg = f"{'OK ' if r.returncode == 0 else 'ERR'} 地图 {m}: {lines[0] if lines else ''} | " + \
          f"区域失败 {sum(1 for l in lines if l.startswith('ERR'))}"
    with open(os.path.join(ROOT, "work", "batch_maps.log"), "a") as f:
        f.write(msg + "\n")
    return m, msg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--maps", default="")
    a = ap.parse_args()
    maps = [int(x) for x in a.maps.split(",")] if a.maps else \
        [m for m in range(226) if os.path.getsize(os.path.join(ROOT, "dump", "map", f"{m:04d}.bin"))]
    with ThreadPoolExecutor(a.jobs) as ex:
        for m, msg in ex.map(run, maps):
            print(msg, flush=True)


if __name__ == "__main__":
    main()
