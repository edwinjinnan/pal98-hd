#!/usr/bin/env python3
"""批量重绘：按类别排好任务，6 路并行调用 repaint_*.py。已有 AI 原图的任务用 --reuse 不再调 AI，可断点续跑。

用法: batch.py fbp|rgm|abc [--jobs 6] [--dry]
  fbp: 战斗背景 FBP 6–58（59 以后是结局插画和字幕，字会被画花，不做；0–2 是界面）
  rgm: 全部头像，按块号顺序每 6 张一组（同一角色的表情相邻）
  abc: 全部敌人，按套分组，每组凑到约 24 帧
日志: work/batch_<类别>.log
"""
import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from palfmt import sprite_frames  # noqa: E402

PY = os.path.join(ROOT, ".venv", "bin", "python")
PACK = os.path.join(ROOT, "pack", "hd")

MONSTER = ("Fantasy RPG battle monsters and opponents from a 1990s Chinese wuxia/xianxia game, seen from an oblique "
           "top-down angle; keep each creature's exact shape, colours and markings.")


def nonempty(cat):
    d = os.path.join(ROOT, "dump", cat)
    return [int(f[:4]) for f in sorted(os.listdir(d)) if os.path.getsize(os.path.join(d, f)) > 0]


def jobs_fbp():
    out = []
    for n in range(6, 59):
        p = os.path.join(ROOT, "dump", "fbp", f"{n:04d}.bin")
        if os.path.exists(p) and os.path.getsize(p) == 64000:
            out.append([PY, "tools/repaint_fbp.py", PACK, f"work/fbp{n}", str(n)])
    return out


def jobs_rgm():
    ids = nonempty("rgm")
    return [[PY, "tools/repaint_sprites.py", PACK, f"work/rgm_{g[0]}", *[f"rgm:{i}" for i in g], "--portrait"]
            for g in (ids[i:i + 6] for i in range(0, len(ids), 6))]


def jobs_abc():
    groups, cur, n = [], [], 0
    for i in nonempty("abc"):
        fr = sprite_frames(open(os.path.join(ROOT, "dump", "abc", f"{i:04d}.bin"), "rb").read()) or []
        if cur and n + len(fr) > 24:
            groups.append(cur)
            cur, n = [], 0
        cur.append(i)
        n += len(fr)
    if cur:
        groups.append(cur)
    # 每组按图集顺序写上敌人名字（DATA/SSS 里查出来的，dump/abc_names.json）：原图小而暗，
    # 不告诉 AI 是什么，它会把黑狒狒画成灰老鼠、黑蜘蛛画成棕蜘蛛
    import json
    names = json.load(open(os.path.join(ROOT, "dump", "abc_names.json"), encoding="utf-8"))
    out = []
    for g in groups:
        parts = []
        for i in g:
            n = len(sprite_frames(open(os.path.join(ROOT, "dump", "abc", f"{i:04d}.bin"), "rb").read()) or [])
            nm = "/".join(names.get(str(i), ["unknown creature"]))
            parts.append(f"{nm} ({n} frames)")
        desc = MONSTER + " The sheet shows, in reading order (left to right, top to bottom): " + "; ".join(parts) + \
            ". Each name is the creature's Chinese name: draw that creature."
        out.append([PY, "tools/repaint_sprites.py", PACK, f"work/abc_{g[0]}", *[f"abc:{i}" for i in g], "--desc", desc])
    return out


FIELD = ("Sprites from the game's field maps: people in traditional Chinese clothing, animals, and small objects or "
         "props, seen from the fixed isometric camera. Keep each sprite's exact identity, pose, facing, outfit and colours.")
DONE_MGO = {2, 193, 21, 627, 628, 55}   # 样板间已做、已认可


def jobs_mgo():
    groups, cur, n = [], [], 0
    for i in nonempty("mgo"):
        if i in DONE_MGO:
            continue
        fr = sprite_frames(open(os.path.join(ROOT, "dump", "mgo", f"{i:04d}.bin"), "rb").read())
        if not fr:
            continue
        if cur and n + len(fr) > 24:
            groups.append(cur)
            cur, n = [], 0
        cur.append(i)
        n += len(fr)
    if cur:
        groups.append(cur)
    return [[PY, "tools/repaint_sprites.py", PACK, f"work/mgo_{g[0]}", *[f"mgo:{i}" for i in g], "--desc", FIELD]
            for g in groups]


def jobs_retry(kind):
    """把各组里被质量门拒绝的帧所属的套，按每组最多 8 帧重新分组（帧少 → 每帧画得更大）。"""
    import json
    import glob
    specs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "work", f"{kind}_*", "report.json"))):
        if "_retry" in p:
            continue
        for r in json.load(open(p)):
            sp = r["frame"].split("#")[0]
            if r.get("rejected") and sp not in specs:
                specs.append(sp)
    groups, cur, n = [], [], 0
    for sp in specs:
        c, i = sp.split(":")
        k = len(sprite_frames(open(os.path.join(ROOT, "dump", c, f"{int(i):04d}.bin"), "rb").read()) or [1])
        if cur and n + k > 8:
            groups.append(cur)
            cur, n = [], 0
        cur.append(sp)
        n += k
    if cur:
        groups.append(cur)
    import json as _j
    names = _j.load(open(os.path.join(ROOT, "dump", "abc_names.json"), encoding="utf-8")) if kind == "abc" else {}
    out = []
    for g in groups:
        if kind == "abc":
            desc = MONSTER + " The sheet shows, in reading order: " + "; ".join(
                "/".join(names.get(sp.split(":")[1], ["creature"])) for sp in g) + ". Draw every frame, including the small ones."
        else:
            desc = FIELD + " Draw every frame, including the small ones."
        out.append([PY, "tools/repaint_sprites.py", PACK, f"work/{kind}_retry_{g[0].replace(':', '')}", *g, "--desc", desc])
    return out


# ---- 八方旅人味儿（2026-12-11 用户定稿）：新包 pack/hd2d ----
PACK2 = os.path.join(ROOT, "pack", "hd2d")
CHIBI = ("This is a sprite sheet of sprites from a 1990s Chinese fantasy RPG, on a flat magenta background. Redraw "
         "EVERY sprite in the style of modern HD-2D RPG sprites: every PERSON becomes a finely painted CHIBI character "
         "about 3 heads tall with a big head and small body, cute clean anime face with clear eyes, crisp dark outlines, "
         "finely detailed hair, clothing folds and accessories, soft cel shading, sharp edges (not blurry, not blocky "
         "pixels). Animals, monsters, objects and effects keep their own shape and proportions but get the same fine "
         "painted detail. Each sprite stays exactly where the original sprite is in the sheet, feet or base on the same "
         "spot, fitting inside the original sprite's area, with the same facing direction, pose and action, the same "
         "outfit and colours. Keep small dark grey shadows under feet. Do not add, remove or move sprites. Keep the "
         "background pure flat magenta #FF00FF. Use neutral white lighting with no pink or magenta colour cast.")
PROP = ("This is a sprite sheet of small objects and props from a 1990s isometric Chinese fantasy RPG, on a flat magenta "
        "background. Redraw every sprite in the style of modern HD-2D RPG props: finely painted, realistic materials "
        "(wood grain, metal, cloth, stone, ceramic), soft lighting, crisp clean edges, like a detailed miniature. Keep "
        "EVERY sprite at exactly the same position, size, silhouette, angle and colour scheme. Do not add, remove or "
        "move anything. Keep the background pure flat magenta #FF00FF.")
DONE_Q = {2, 193, 21, 627, 628, 55}


def _group(specs, cap):
    groups, cur, n = [], [], 0
    for sp in specs:
        c, i = sp.split(":")
        k = len(sprite_frames(open(os.path.join(ROOT, "dump", c, f"{int(i):04d}.bin"), "rb").read()) or [1])
        if cur and n + k > cap:
            groups.append(cur)
            cur, n = [], 0
        cur.append(sp)
        n += k
    if cur:
        groups.append(cur)
    return groups


def _mgo_sets(char):
    out = []
    for i in nonempty("mgo"):
        if i in DONE_Q:
            continue
        fr = sprite_frames(open(os.path.join(ROOT, "dump", "mgo", f"{i:04d}.bin"), "rb").read())
        if not fr:
            continue
        if (len(fr) >= 3) == char:
            out.append(f"mgo:{i}")
    return out


def _q_jobs(kind, specs, cap):
    jobs = []
    for g in _group(specs, cap):
        tag = g[0].replace(":", "")
        if kind == "q_prop":
            jobs.append([PY, "tools/repaint_sprites.py", PACK2, f"work/{kind}_{tag}", *g, "--prompt", PROP])
        else:
            jobs.append([PY, "tools/repaint_sprites.py", PACK2, f"work/{kind}_{tag}", *g, "--free", "--prompt", CHIBI])
    return jobs


def jobs_abc8():
    """敌人重画：每组 ≤8 帧（24 帧一组时每只怪在画布上太小，细节糊），写进新包，带敌人名字。"""
    import json
    names = json.load(open(os.path.join(ROOT, "dump", "abc_names.json"), encoding="utf-8"))
    skip = {3, 4, 26}            # 样板间已用 6 帧小图集画好
    specs = [f"abc:{i}" for i in nonempty("abc") if i not in skip]
    out = []
    for g in _group(specs, 8):
        desc = MONSTER + " The sheet shows, in reading order: " + "; ".join(
            "/".join(names.get(sp.split(":")[1], ["creature"])) for sp in g) + \
            ". Each name is the creature's Chinese name: draw that creature with fine, sharp detail."
        out.append([PY, "tools/repaint_sprites.py", PACK2, f"work/abc8_{g[0].replace(':', '')}", *g, "--desc", desc])
    return out


def jobs_abch():
    """补画 13 只前期敌人藏在精灵最后一槽里的攻击帧（palfmt 以前漏读）：整套连同新帧一起画，每组 ≤4 套。"""
    import json
    names = json.load(open(os.path.join(ROOT, "dump", "abc_names.json"), encoding="utf-8"))
    specs = [f"abc:{i}" for i in (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 45, 46, 47)]
    return [[PY, "tools/repaint_sprites.py", PACK2, f"work/abch_{g[0].replace(':', '')}", *g, "--desc",
             MONSTER + " The sheet shows, in reading order: " + "; ".join(
                 "/".join(names.get(sp.split(':')[1]) or ["creature"]) for sp in g) +
             ". Each name is the creature's Chinese name: draw that creature with fine, sharp detail."]
            for g in _group(specs, 4)]


def jobs_f2():
    """战斗中的我方人物：用户 2026-12-11 定——不用 Q 版，原汁原味比例的高清精画（同样本间 spr_f0 的做法）。"""
    out = []
    for g in _group([f"f:{i}" for i in nonempty("f")], 8):
        out.append([PY, "tools/repaint_sprites.py", PACK2, f"work/f2_{g[0].replace(':', '')}", *g, "--desc",
                    "Battle poses of the hero party (Li Xiaoyao, Zhao Ling'er, Lin Yueru, Anu and others) from the "
                    "1990s Chinese RPG: keep their original normal body proportions (NOT chibi), finely painted, "
                    "keep every weapon (swords, whips, staffs) and every pose exactly; dark grey shadows under the feet."])
    return out


def jobs_q(kind):
    if kind == "q_char":
        return _q_jobs(kind, _mgo_sets(True), 24)
    if kind == "q_prop":
        return _q_jobs(kind, _mgo_sets(False), 24)
    if kind == "q_f":
        return _q_jobs(kind, [f"f:{i}" for i in nonempty("f")], 24)
    raise SystemExit(kind)


def jobs_q_retry(kind):
    """被质量门整套拒绝的，按每组 ≤8 帧重画。"""
    import json
    import glob
    specs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "work", f"{kind}_*", "report.json"))):
        if "_retry" in p:
            continue
        for r in json.load(open(p)):
            sp = r["frame"].split("#")[0]
            if r.get("rejected") and sp not in specs:
                specs.append(sp)
    return [j[:3] + [j[3].replace(f"work/{kind}_", f"work/{kind}_retry_")] + j[4:] for j in _q_jobs(kind, specs, 8)]


def jobs_q_retry_specs(kind):
    import json
    import glob
    specs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "work", f"{kind}_*", "report.json"))):
        if "_retry" in p:
            continue
        for r in json.load(open(p)):
            sp = r["frame"].split("#")[0]
            if r.get("rejected") and sp not in specs:
                specs.append(sp)
    names = json.load(open(os.path.join(ROOT, "dump", "abc_names.json"), encoding="utf-8"))
    return [[PY, "tools/repaint_sprites.py", PACK2, f"work/{kind}_{g[0].replace(':', '')}", *g, "--desc",
             MONSTER + " The sheet shows: " + "; ".join("/".join(names.get(sp.split(':')[1], ["creature"])) for sp in g)]
            for g in _group(specs, 4)]


def run(cmd, log):
    work = cmd[4] if "repaint_fbp" in cmd[1] else cmd[3]
    if os.path.exists(os.path.join(ROOT, work, "ai.png")):
        cmd = cmd + ["--reuse"]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    line = (r.stdout.strip().splitlines() or ["(无输出)"])[-1]
    msg = f"{'OK ' if r.returncode == 0 else 'ERR'} {work}: {line}"
    if r.returncode != 0:
        msg += "\n    " + r.stderr.strip().splitlines()[-1] if r.stderr.strip() else ""
    with open(log, "a") as f:
        f.write(msg + "\n")
    return r.returncode == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["fbp", "rgm", "abc", "abc_retry", "mgo", "mgo_retry", "q_char", "q_prop", "q_f", "q_char_retry", "q_prop_retry", "q_f_retry", "abc8", "abc8_retry", "f2", "abch"])
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    jobs = {"fbp": jobs_fbp, "rgm": jobs_rgm, "abc": jobs_abc, "abc_retry": lambda: jobs_retry("abc"), "mgo": jobs_mgo, "mgo_retry": lambda: jobs_retry("mgo"),
            "q_char": lambda: jobs_q("q_char"), "q_prop": lambda: jobs_q("q_prop"), "q_f": lambda: jobs_q("q_f"),
            "q_char_retry": lambda: jobs_q_retry("q_char"), "q_prop_retry": lambda: jobs_q_retry("q_prop"),
            "q_f_retry": lambda: jobs_q_retry("q_f"), "abc8": jobs_abc8, "f2": jobs_f2, "abch": jobs_abch,
            "abc8_retry": lambda: [j[:3] + [j[3].replace("work/abc8_", "work/abc8_retry_")] + j[4:]
                                   for j in jobs_q_retry_specs("abc8")]}[a.kind]()
    print(f"{a.kind}: {len(jobs)} 个任务")
    if a.dry:
        for j in jobs[:3]:
            print(" ", " ".join(j[1:]))
        return
    log = os.path.join(ROOT, "work", f"batch_{a.kind}.log")
    with ThreadPoolExecutor(a.jobs) as ex:
        ok = sum(ex.map(lambda c: run(c, log), jobs))
    print(f"{a.kind}: 成功 {ok}/{len(jobs)}，日志 {log}")


if __name__ == "__main__":
    main()
