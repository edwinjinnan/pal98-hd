#!/usr/bin/env python3
"""开场重制：把各段新版视频按原版时长接起来，与原版 2.AVI 同时段上下对照（上原版、下新版；用户 2026-12-11 要求对照一律上下排），配原版音乐。
用法：opening_compare.py 输出.mp4 <段名:秒数>...（例 s1:4 s2:9 …，在 work/opening/<段名>_draft.mp4 里取）"""
import os, subprocess, sys
D = os.path.join(os.path.dirname(__file__), "..", "work", "opening")
out, segs = sys.argv[1], [a.split(":") for a in sys.argv[2:]]
total = sum(float(s) for _, s in segs)
cmd = ["ffmpeg", "-v", "error", "-y"]
fc = ""
for i, (n, s) in enumerate(segs):
    cmd += ["-i", os.path.join(D, f"{n}_draft.mp4")]
    fc += f"[{i}:v]trim=0:{s},setpts=PTS-STARTPTS,fps=24,scale=854:480[n{i}];"
k = len(segs)
cmd += ["-i", os.path.join(D, "..", "ios_stage", "2.AVI")]
fc += "".join(f"[n{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0[new];"
fc += f"[{k}:v]trim=0:{total},setpts=PTS-STARTPTS,fps=24,scale=768:480:flags=neighbor,pad=854:480:43:0[old];[old][new]vstack=inputs=2[v];"
fc += f"[{k}:a]atrim=0:{total},asetpts=PTS-STARTPTS[au]"
cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[au]", "-c:v", "libx264", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", os.path.join(D, out)]
subprocess.run(cmd, check=True)
print(out, total)
