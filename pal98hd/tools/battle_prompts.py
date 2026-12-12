"""战斗中我方人物（F.MKF）的逐帧重画提示词。

2026-12-11 用户要求：准确描述图像实际内容 + 明确要求。经验（详见 HANDOFF 15–17）：
- 视角逐套写明：多数是「从右肩后上方看的背面」，看不到脸；也有正面（f14、f15）、侧面（f17）、物件（f11）。
- 每帧写清：在做什么、哪只手拿什么、武器/头发/飘带朝哪、两只脚各在哪；容易画错的写「不要画成……」。
- 原版像素图本身画错的（如林月如 #9 右臂横跨背上）不照抄，写成解剖上合理、轮廓不变的姿势。
- 底色：紫衣角色用绿底（紫色亮部离品红太近）；带绿/青色的用品红底（绿底去溢色会洗灰）。
逐帧描述在 work/desc/f<套号>.json（{帧号: 描述}），林月如在本文件里。
"""
import json
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

BACK = ("every sprite is seen from BEHIND the character, from above and behind the right shoulder (a back "
        "three-quarter view). The character faces AWAY from the viewer, toward the upper-left of the image, where the "
        "enemies are. We see the back of the head and the back of the body. The face is NOT visible (at most a thin "
        "sliver of cheek or the edge of an ear) unless a sprite's own description says the head turns. Never turn "
        "the head or the body toward the viewer.")
HUMAN = ("- Exactly one person in each sprite, with exactly two arms, two hands, two legs and two feet, anatomically "
         "correct, every joint bending the natural way. If the low-resolution original looks anatomically impossible, "
         "draw the closest natural pose with the same outline instead of copying the mistake.")

SETS = {
    0: dict(key="magenta", camera=BACK, body=HUMAN, who=(
        "Li Xiaoyao, a young swordsman. Black hair tied in a short ponytail with a small white hair tie; a "
        "sleeveless beige/tan cloth vest over a white long-sleeved shirt, a black sash at the waist with a short "
        "black apron panel, loose light grey trousers, dark brown boots. He holds a straight sword with a silver "
        "blade in his right hand.")),
    1: dict(key="magenta", camera=BACK, body=HUMAN, who=(
        "Zhao Ling'er, a slender young woman. Very long straight black hair, parted into TWO long separate strands "
        "that hang from the back of her head down to her thighs or knees, decorated with blue ribbons; a short-sleeved blue and white top, white trousers, white shoes with small red accents. She fights "
        "with two short silver daggers with green hilts and red tassels.")),
    2: dict(key="green", camera=BACK, body=HUMAN, who=(
        "Lin Yueru, a young swordswoman. Very long straight black hair tied high into a single ponytail that hangs "
        "down to her waist; small green earrings. Purple top with short white sleeves at the shoulders, purple tunic "
        "flaps reaching mid-thigh with a thin gold belt and a purple sash, loose white trousers gathered at the calf, "
        "purple boots. All her purple clothing is one even violet-purple colour (not navy blue, no blotches or "
        "patches of another colour). She holds a straight double-edged Chinese sword (jian) with a silver blade in "
        "her right hand.")),
    3: dict(key="magenta", camera=BACK, body=HUMAN, who=(
        "A young priestess with long straight black hair and a thin gold headband with small dangling ornaments; a "
        "long deep-red robe reaching the ground with gold trim, a dark blue under-dress visible when she lunges, "
        "purple shoes. She holds a tall wooden staff whose top is carved as a coiling green snake.")),
    4: dict(key="magenta", camera=BACK, body=HUMAN, who=(
        "Anu, a lively young Miao girl. A large round red head wrap with a brown-and-white fringed top and a long red "
        "ribbon hanging down her back, over black hair; a pale blue-grey short top with green trim, a dark brown "
        "cloth around the waist over a pleated skirt that reaches her mid-thigh and always covers her hips and "
        "bottom (modest, nothing revealing), bare arms and bare legs, silver bangles. She "
        "fights with a long wooden staff forked at the top.")),
    5: dict(key="magenta", camera=BACK, body=(
        "- Exactly one creature in each sprite: the upper body of a woman (head, torso, exactly two arms and two "
        "hands) joined at the waist to ONE long snake tail (no legs), anatomically coherent."), who=(
        "A snake-tailed goddess: the upper body of a woman with bare skin and wild spiky dark-red hair, and below "
        "the waist a long dark green-teal scaled snake tail with light brown belly scales; in most sprites the tail "
        "coils on the ground.")),
    6: dict(key="green", camera=BACK, body=HUMAN, who=(
        "Lin Yueru with her whip: very long straight black hair tied high into a single ponytail; purple top with "
        "short white sleeves, purple tunic flaps with a thin gold belt, loose white trousers, purple boots. All her "
        "purple clothing is one even violet-purple colour. She holds a long thin dark leather whip, in her right "
        "hand unless a sprite's description says otherwise.")),
    7: dict(key="magenta", camera=BACK, body=HUMAN, who=(
        "Anu, a lively young Miao girl. A large round red head wrap with a brown-and-white fringed top and a long red "
        "ribbon hanging down her back, over black hair; a pale blue-grey short top with green trim, a dark brown "
        "cloth around the waist over a pleated skirt that reaches her mid-thigh and always covers her hips and "
        "bottom (modest, nothing revealing), bare arms and bare legs, silver bangles. She "
        "fights with a small curved silver blade with a dark brown handle.")),
    8: dict(key="magenta", camera=BACK, body=HUMAN, who=(
        "A Miao woman: a red cap with a white-and-brown trimmed rim and a red braid hanging at the back right; a long "
        "dark-red robe with wide light grey-brown sleeves whose cuffs are blue with red and black stripes, a blue "
        "waist sash, black and blue bands at the hem, blue-and-brown striped leg wraps at the ankles, blue shoes. "
        "She fights with her bare hands (spell gestures).")),
    9: dict(key="magenta", camera=BACK, body=HUMAN, who=(
        "A young woman with short black hair (no headband) with a small tuft sticking up on top and short wisps at "
        "the sides, in a long deep-red robe reaching the ground with a white rim around the collar on her back, a "
        "small blue bodice visible at the chest when she turns, white trousers and white shoes visible when she "
        "lunges. She holds a tall wooden staff whose top is carved as a coiling green "
        "snake.")),
    10: dict(key="magenta", camera=("every sprite is seen from the FRONT and slightly above: his chest and belly face "
        "the viewer, his body turned a little to the left, his head lowered so his face is in the shadow of the "
        "helmet brim."), body=HUMAN, who=(
        "A huge muscular general summoned in battle: bronze-brown bare muscular arms and chest, a horned bronze "
        "helmet, a red sash and red cloth around the waist, dark baggy trousers, boots, a long flowing silver-grey "
        "scarf around his shoulders. He wields a long pole-arm with a curved crescent blade (guandao).")),
    11: dict(key="magenta", camera="each sprite shows the same flying sword lying diagonally, seen from above.",
             body="- Exactly one sword in each sprite, no hands, no person.", who=(
        "A long straight Chinese sword flying by itself (a magic flying sword): broad silver blade with a dark "
        "engraved central groove, a short cross-guard and a hilt. Over the frames it materialises: the first frames "
        "are a flat solid cream-white silhouette of the sword with no detail and no halo, then it gradually gains "
        "steel colour and detail until the last frame is a fully detailed dark steel blade.")),
    12: dict(key="magenta", camera=("every sprite is seen from BEHIND, slightly above: we see her back and her "
        "very long hair; her face is not visible."), body=("- Exactly one woman in each sprite, anatomically "
        "coherent, hidden mostly by her long hair and robes."), who=(
        "A goddess seen from behind: extremely long straight pale blue-grey hair flowing down her back to the "
        "ground, layered pale beige and white flowing robes and sleeves, thin dark ribbons trailing on the ground, "
        "a touch of blue at her waist. Thin loose strands of the same blue-grey hair spread out on the ground.")),
    13: dict(key="magenta", camera=BACK, body=HUMAN, who=(
        "A giant bald strongman seen from behind: dark bronze-brown muscular bare back and arms, gold wrist cuffs, a "
        "gold belt, a dark studded armour skirt, dark baggy trousers and studded boots; a short black beard shows "
        "when he turns his head. In some sprites he lifts a huge craggy grey-green mountain rock above his head, with "
        "a golden-yellow paper seal written in red and white carved characters on it.")),
    14: dict(key="magenta", camera=("every sprite is seen from the FRONT-right: we see her face, she floats in the "
        "air."), body=HUMAN, who=(
        "A flying fairy maiden: black hair in an elegant bun with a gold hairpin, a beige and white layered dress "
        "with a red inner bodice, a long pale-blue trailing skirt that flows like water, thin blue-white silk "
        "ribbons swirling around her. She swings a large green plantain-leaf fan on a long handle.")),
    15: dict(key="magenta", camera=("every sprite is seen from the FRONT, slightly above: we see his face."),
             body=HUMAN, who=(
        "A fat bald strongman (no beard, at most light stubble): open white sleeveless jacket over a bare round belly, "
        "blue-grey baggy trousers, white cloth boots. He lifts a huge round brown boulder and smashes it on the "
        "ground into rubble.")),
    16: dict(key="magenta", camera=BACK, body=HUMAN, who=(
        "A muscular wild warrior seen from behind: dark brown bare muscular back, black hair with a gold circlet "
        "and gold ornaments, a dark armoured belt with gold trim over a pale blue pleated kilt, gold anklets, bare "
        "feet. Like a thunder god, he holds a small golden chisel in his left hand and swings a small golden hammer "
        "with his right hand.")),
    17: dict(key="magenta", camera=("every sprite is seen from the side (he faces LEFT, in profile)."),
             body=HUMAN, who=(
        "An old immortal sage: long flowing white hair tied with a red cord at the back of the head, a white hair "
        "ribbon streaming behind him, a short white beard, a voluminous white and pale grey robe with wide sleeves "
        "that ripple in the wind, bare hands.")),
    18: dict(key="magenta", camera=("seen from behind and above in some sprites and from the side-rear (facing "
        "LEFT, back hunched) in others, exactly as each sprite's description says; his face is never shown from the "
        "front."), body=HUMAN, who=(
        "A wild ape-like man seen from behind: lean reddish-tan bare body, a mane of spiky red hair, a ragged "
        "brown loincloth, a long thin red tail, bare feet. In some sprites a glowing yellow-white energy ball "
        "gathers in front of him.")),
}

FRAMES = {
    2: {
        0: "Battle-ready stance: standing in a wide stance, left foot forward toward the upper-left, right leg behind; "
           "right arm extended down and out to the right holding the sword, blade pointing to the upper right; left "
           "arm bent with the hand near her left hip; ponytail hanging straight down her back.",
        1: "Hurt, kneeling: dropped low onto her knees, upper body bent forward toward the left, head bowed down so the "
           "ponytail falls over the left side toward the ground; one foot stretched out behind her to the right along "
           "the ground; her hands are down in front of her, hidden by her body.",
        2: "Knocked out, LYING ON HER SIDE ON THE GROUND (not standing, not bent over, not kneeling, not crawling). "
           "Her whole body lies flat along the ground, stretched horizontally from her head at the far left to her feet "
           "at the right. Her head rests on the ground at the far left, face hidden, and her very long black hair is "
           "spread out on the ground around and below her head. Her purple top and her white hips lie on the ground in "
           "the middle. Her upper leg is bent at the knee so that its lower leg and purple boot point down toward the "
           "bottom of the image, resting on the ground; her other leg lies stretched out straight toward the lower "
           "right, its boot at the far right. Her arms lie limp against her body. Her dark shadow lies on the ground "
           "along the upper-right side of her body.",
        3: "Guard with raised sword: a slim figure in a deep, wide lunge seen from behind. Her LEFT leg is stretched "
           "straight out diagonally to the lower-left with the foot far away at the bottom-left; her RIGHT leg is bent "
           "under her on the right with that foot directly below her body. Her upper body is upright and turned away "
           "from the viewer. Both hands hold the sword at chest height in front of her left shoulder, the blade pointing "
           "straight up, slightly tilted to the left. The long ponytail swings out sideways to the LEFT in a curve at "
           "waist height, crossing behind her hands; it does NOT hang straight down. The tunic flaps are narrow and "
           "close to the body.",
        4: "Horizontal slash: lunging toward the left with the body twisted, the sword swept horizontally to the left "
           "at waist height; the ponytail and a purple sash stream horizontally to the left; front foot far to the "
           "left, back foot to the right.",
        5: "Casting: standing, left forearm raised with the hand up at shoulder height beside her head, making a hand "
           "sign; right hand holds the sword low at her right side with the blade pointing to the upper right; "
           "ponytail hanging down her back.",
        6: "Pointing: left arm stretched straight out to the upper-left, pointing at the enemy; right hand holds the "
           "sword low at her right side with the blade pointing to the upper right; ponytail hanging down her back.",
        7: "Ready to strike: right arm bent and raised so the sword hilt is near her right shoulder and the blade points "
           "to the upper right; left arm bent in front of her chest; ponytail hanging down her back.",
        8: "Leaping attack: airborne, body leaning far forward to the left, almost horizontal; left arm stretched "
           "straight out to the left, right arm stretched out to the right holding the sword pointing to the upper "
           "right; the ponytail streams horizontally to the right; one leg trails down and back; a purple sash curls "
           "behind her. Her shadow is on the ground below, separate from her.",
        9: "Low lunge with a sword sweep, leaning far forward to the LEFT: her torso tilts forward about 45 degrees "
           "toward the upper-left and her head is low at the far left. We look down at the top and back of her head; "
           "her face is turned down and away and is NOT visible. She grips the sword hilt with BOTH hands at the left "
           "side of her waist. Anatomy seen from behind: her right arm goes FORWARD from her right shoulder, in FRONT of "
           "her body, so only her right shoulder and upper arm are visible and the forearm is hidden behind her torso; "
           "both hands appear at the left side of her waist. Do NOT draw any arm lying across her back. The middle of "
           "the blade is hidden behind her hips, and only the tip end of the blade sticks out horizontally past her "
           "right hip. Her front (left) leg is stretched straight out diagonally to the lower-left with the boot far "
           "away at the bottom-left; her back (right) leg is bent at the knee on the right with the shin going down to "
           "the boot. The ponytail flies straight up from the back of her head in a tall S-shaped curl; a purple sash "
           "flies up in a curve from her right hip.",
    },
}

BASE = (
    "This sheet shows {n} battle sprites of the same subject from a 1990s Chinese fantasy RPG, on a flat magenta "
    "background, placed {where}. Redraw each sprite as high-resolution, finely hand-painted 2D game "
    "art with normal adult body proportions (NOT chibi, NOT big-headed).\n\n"
    "Subject: {who}\n\n"
    "Camera: {camera}\n\n"
    "What each sprite shows:\n{frames}\n\n"
    "Strict requirements:\n"
    "{body}\n"
    "- Copy each sprite's pose exactly: the same position of the head, torso, limbs, the same weapon at the same "
    "angle, the same hair, cloth and ribbon shapes. Keep the same silhouette, size and position in the sheet.\n"
    "- The same design and colours in every sprite.\n"
    "- Keep the small soft dark grey shadow on the ground in the same place and shape.\n"
    "- No text, no extra objects, no glow or effects unless a sprite's description mentions them. Background pure "
    "flat magenta #FF00FF."
)

def frames_of(n_set):
    if n_set in FRAMES:
        return FRAMES[n_set]
    p = os.path.join(ROOT, "work", "desc", f"f{n_set}.json")
    return {int(k): v for k, v in json.load(open(p, encoding="utf-8")).items()}


def _positions(n_set, frames):
    """按 repaint_sprites.layout 的真实排版给每帧一个位置名。大帧会上下摆，不能一律写成左右
    （2026-12-11 神将、飞剑写成左右，AI 把上下两帧改成左右并排，整组错位被拒）。同内容的帧只占一个格子。"""
    import sys
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from repaint_sprites import layout, load_frames
    items, keys, seen = [], [], set()
    for i in frames:
        f = load_frames(f"f:{n_set}#{i}-{i}")[0]
        if f[1] in seen:
            continue
        seen.add(f[1])
        items.append(f)
        keys.append(i)
    W, H, places = layout(items, 1.5)
    xs = sorted({x for x, _ in places})
    ys = sorted({y for _, y in places})
    cols, rows = len(xs), len(ys)
    names = []
    for x, y in places:
        c, r = xs.index(x), ys.index(y)
        if cols == 1 and rows == 1:
            names.append("The sprite")
        elif rows == 1:
            names.append(["Left sprite", "Middle sprite", "Right sprite"][c] if cols == 3 else ["Left sprite", "Right sprite"][c])
        elif cols == 1:
            names.append(["Top sprite", "Middle sprite", "Bottom sprite"][r] if rows == 3 else ["Top sprite", "Bottom sprite"][r])
        else:
            names.append(("Top" if r == 0 else "Bottom") + "-" + ("left" if c == 0 else "right") + " sprite")
    if cols == 1 and rows == 1:
        where = "one sprite"
    elif rows == 1:
        where = "side by side in one row, left to right"
    elif cols == 1:
        where = "stacked in one column, top to bottom; keep them stacked, do NOT rearrange them side by side"
    else:
        where = "in a grid"
    return keys, names, where


def prompt(n_set, frames):
    st = SETS[n_set]
    fd = frames_of(n_set)
    keys, names, where = _positions(n_set, frames)
    body = "\n".join(f"- {names[k]}: {fd[i]}" for k, i in enumerate(keys))
    return BASE.format(n=len(keys), where=where, who=st["who"], camera=st["camera"], frames=body, body=st["body"])


if __name__ == "__main__":
    import sys
    if sys.argv[1] == "key":
        print(SETS[int(sys.argv[2])]["key"])
    else:
        print(prompt(int(sys.argv[1]), [int(x) for x in sys.argv[2:]]))
