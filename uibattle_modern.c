/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// uibattle_modern.c：现代风格战斗面板（SDLPAL_MODERN_UI=1 且高清层可用时打开；否则完全是原版界面）。
//
// 只改「怎么画、怎么选」，指令与战斗逻辑全用原版：
//   左下竖排指令列表：攻击 / 仙术 / 合击（能用时才出现）/ 道具 / 防御 / 逃跑 / 其他，上下键选择；
//   道具 → 原版「使用 / 投掷」子菜单；其他 → 原版杂项菜单（围攻、状态等）。原版各快捷键照旧可用。
//   底部状态卡：头像、名字、等级、体力 / 真气数字和渐变条。
//
// 全部画在高清界面层（video_gpu_hd.inc 的 VIDEO_HDUI_*）：独立的高清 RGBA 画布，真半透明、细线、任意
// 字号，坐标按 1280x800 设计；不碰原版 320x200 画面（第一版画在原版像素格上，字只能 16 像素高、边框粗、
// 颜色受调色板限制，用户评价「好丑」）。指令图标是透明占位精灵（PAL_ModernIconRLE）对应的高清图，
// 由 tools/ui_icons.py 生成；头像用界面精灵里头像帧对应的高清图。
//

#include "main.h"
#include "uibattle_modern.h"

// 配色（0xRRGGBBAA）。2026-12-11 起面板是国风羊皮纸（ui/panel9.png，与对话框同料），字用墨色、强调用朱砂；
// 素材缺失时退回旧的深蓝面板（C_BG_*），字色也随之退回（PAL_ModernInkMode）。
#define C_BG_TOP      0x1B2540E0u
#define C_BG_BOTTOM   0x0C1120ECu
#define C_FRAME       0xCDB68AE6u
#define C_INNER       0xFFFFFF20u
static BOOL g_fInk = FALSE;      // 当前面板是羊皮纸（墨色字）
#define C_GOLD        (g_fInk ? 0x8A3A22FFu : 0xCDB68AE6u)     // 标签、标题：朱砂 / 金
#define C_GOLD_SOFT   (g_fInk ? 0x6A4A2A70u : 0xCDB68A66u)
#define C_TEXT        (g_fInk ? 0x2A2017FFu : 0xF0EEE6FFu)     // 正文：墨 / 白
#define C_TEXT_DIM    (g_fInk ? 0x9A8A70FFu : 0x7C7E86FFu)
#define C_SEL_L       (g_fInk ? 0x9A2A1A40u : 0x4F86D6C0u)     // 选中行：朱砂淡染 / 蓝
#define C_SEL_R       (g_fInk ? 0x9A2A1A00u : 0x4F86D600u)
#define C_SEL_LINE    (g_fInk ? 0x9A2A1AC0u : 0x9CC4FFB0u)
#define C_SEP         (g_fInk ? 0x5A462830u : 0xFFFFFF16u)
#define C_LOW         (g_fInk ? 0xB0281CFFu : 0xFF8C78FFu)     // 体力告急
#define C_COST        (g_fInk ? 0x2A4A7AFFu : 0xB8D8FFFFu)     // 仙术耗真气
#define C_DESC        (g_fInk ? 0x3A2C1EFFu : 0xE8DCC0FFu)     // 说明文字
#define C_WELL        (g_fInk ? 0x5A402030u : 0x00000060u)     // 头像、图片底
#define SH            (!g_fInk)                                 // 墨字不加任何阴影 / 高光（用户：压印高光像重影、看花眼）；白字：黑影
#define C_RULE_END    (g_fInk ? 0x6A4A2A00u : 0xCDB68A10u)     // 分隔线渐隐端

static BOOL  g_fModernInit = FALSE;
static BOOL  g_fModern = FALSE;
static int   g_iModernSel = 0;

BOOL
PAL_ModernUI(
	VOID
)
{
	if (!g_fModernInit)
	{
		const char *s = SDL_getenv("SDLPAL_MODERN_UI");
		g_fModern = (s != NULL) ? (s[0] != '\0' && s[0] != '0') : VIDEO_HD_AutoPack();   // 自动找到美术包（手机）就默认开
		g_fModernInit = TRUE;
	}
	return g_fModern && VIDEO_HDUI_Available();
}

LPBYTE
PAL_ModernDigitRLE(
	int d
)
/*++
  墨色数字的透明占位精灵（0–9 是 6x8，10 = 斜杠 5x8，与原版数字精灵同尺寸）。高清层按指纹换成墨色衬线数字
  （tools/make_ink_digits.py 照此计算）。各个的区别只在前两行跳过段的切法：第 0 行先跳 d%5+1，第 1 行先跳 d/5+1。
--*/
{
	static LPBYTE cache[11];
	int           y, w = (d == 10) ? 5 : 6, h = 8, a0 = d % 5 + 1, a1 = d / 5 + 1;
	LPBYTE        p, q;
	if (d < 0 || d > 10) return NULL;
	if (cache[d] != NULL) return cache[d];
	p = q = (LPBYTE)UTIL_calloc(4 + 4 + h, 1);
	*q++ = (BYTE)w; *q++ = 0;
	*q++ = (BYTE)h; *q++ = 0;
	*q++ = (BYTE)(0x80 + a0); *q++ = (BYTE)(0x80 + w - a0);
	*q++ = (BYTE)(0x80 + a1); *q++ = (BYTE)(0x80 + w - a1);
	for (y = 2; y < h; y++) *q++ = (BYTE)(0x80 + w);
	cache[d] = p;
	return p;
}

LPBYTE
PAL_ModernIconRLE(
	int iIcon
)
/*++
  第 iIcon 个图标的透明占位精灵（12x12，全透明）。各图标的区别只在第一行跳过段的切法：
  先跳 iIcon+1 个像素、再跳剩下的，后面每行整行跳过。字节不同，指纹就不同（tools/ui_icons.py 照此计算）。
--*/
{
	static LPBYTE cache[16];
	int           y, w = 12, h = 12;
	LPBYTE        p, q;

	if (iIcon < 0 || iIcon >= 16)
	{
		return NULL;
	}
	if (cache[iIcon] != NULL)
	{
		return cache[iIcon];
	}
	p = q = (LPBYTE)UTIL_calloc(4 + 2 + h, 1);
	*q++ = (BYTE)w; *q++ = 0;
	*q++ = (BYTE)h; *q++ = 0;
	*q++ = (BYTE)(0x80 + iIcon + 1);
	*q++ = (BYTE)(0x80 + w - iIcon - 1);
	for (y = 1; y < h; y++)
	{
		*q++ = (BYTE)(0x80 + w);
	}
	cache[iIcon] = p;
	return p;
}

static VOID
PAL_ModernPanelBg(
	int x,
	int y,
	int w,
	int h
)
/*++
  面板底：国风羊皮纸九宫格（与对话框同料）；素材缺失时退回深蓝半透明渐变 + 金色细边。
--*/
{
	g_fInk = VIDEO_HDUI_Panel(x, y, w, h, SDL_min(40, SDL_min(w, h) / 3));
	if (g_fInk) return;
	VIDEO_HDUI_Rect(x, y, w, h, C_BG_TOP, C_BG_BOTTOM, TRUE, 10);
	VIDEO_HDUI_Frame(x, y, w, h, C_FRAME, 10, 2);
	VIDEO_HDUI_Frame(x + 5, y + 5, w - 10, h - 10, C_INNER, 6, 1);
}

static VOID
PAL_ModernRowHighlight(
	int x,
	int y,
	int w,
	int h
)
{
	VIDEO_HDUI_Rect(x, y, w, h, C_SEL_L, C_SEL_R, FALSE, 4);
	VIDEO_HDUI_Rect(x, y + h - 2, w, 2, C_SEL_LINE, C_SEL_R, FALSE, 0);
}

static int g_iListTouch = -1;

static VOID
PAL_ModernListTouch(
	int k
)
{
	g_iListTouch = k;
}

INT
PAL_ModernListTakeTouch(
	VOID
)
/*++
  竖排列表（战斗子菜单）上一次被点中的行，取一次就清掉；没点过返回 -1。
--*/
{
	int k = g_iListTouch;
	g_iListTouch = -1;
	return k;
}

VOID
PAL_ModernList(
	int           x,
	int           yBottom,
	int           w,
	LPCWSTR      *rgText,
	const BOOL   *rgfValid,
	int           n,
	int           iSel,
	BOOL          fCursor
)
/*++
  通用竖排列表（子菜单用）：底边对齐 yBottom。iSel < 0 表示不高亮。
--*/
{
	const int rowH = 44, pad = 14;
	int       h = n * rowH + pad * 2, y0 = yBottom - h, k;

	VIDEO_HDUI_SetBottom(TRUE);   // 战斗底部面板一族：满屏画布时贴屏幕底边
	PAL_ModernPanelBg(x, y0, w, h);
	for (k = 0; k < n; k++)
	{
		int ry = y0 + pad + k * rowH;
		if (rgfValid == NULL || rgfValid[k]) PAL_TouchTargetAdd(x, ry, w, rowH, PAL_ModernListTouch, k);   // 点哪行选哪行
		if (k == iSel)
		{
			PAL_ModernRowHighlight(x + 10, ry + 2, w - 20, rowH - 4);
			if (fCursor)
			{
				VIDEO_HDUI_ImageRLE(PAL_ModernIconRLE(7), x - 22, ry + 4, 36, 36);
			}
		}
		VIDEO_HDUI_Text(rgText[k], x + 26, ry + 7, 28, (rgfValid == NULL || rgfValid[k]) ? C_TEXT : C_TEXT_DIM, SH, 0);
	}
	VIDEO_HDUI_SetBottom(FALSE);
}

static const struct
{
	LPCWSTR text;
	int     icon;
} g_rgModernRows[kModernRowCount] =
{
	{ L"攻击", 0 },
	{ L"仙术", 1 },
	{ L"合击", 2 },
	{ L"道具", 3 },
	{ L"防御", 4 },
	{ L"逃跑", 5 },
	{ L"其他", 6 },
};

static VOID
PAL_ModernBattleTouch(
	int row
)
/*++
  触屏点到战斗指令：选中并确认。
--*/
{
	g_iModernSel = row;                          // 点一下就选中并确认
	g_InputState.dwKeyPress |= PAL_TouchKey();
}

INT
PAL_ModernBattleMenu(
	const BOOL rgfValid[kModernRowCount],
	BOOL       fShowCoop,
	BOOL       fInput
)
/*++
  画指令列表，fInput 时处理上下键。返回当前选中的行（MODERNROW 值）。
  不可用的行灰显、选不中；合击只在 fShowCoop 时出现。
--*/
{
	const int x = 40, w = 290, rowH = 46, pad = 16;
	int       rows[kModernRowCount], n = 0, i, k, cur = 0, h, y0;

	for (i = 0; i < kModernRowCount; i++)
	{
		if (i == kModernRowCoop && !fShowCoop)
		{
			continue;
		}
		rows[n++] = i;
	}
	if (!rgfValid[g_iModernSel] || (g_iModernSel == kModernRowCoop && !fShowCoop))
	{
		g_iModernSel = kModernRowAttack;
	}
	for (k = 0; k < n; k++)
	{
		if (rows[k] == g_iModernSel)
		{
			cur = k;
		}
	}
	if (fInput)
	{
		if (g_InputState.dwKeyPress & kKeyUp)
		{
			do { cur = (cur + n - 1) % n; } while (!rgfValid[rows[cur]]);
		}
		else if (g_InputState.dwKeyPress & kKeyDown)
		{
			do { cur = (cur + 1) % n; } while (!rgfValid[rows[cur]]);
		}
		g_iModernSel = rows[cur];
	}

	h = n * rowH + pad * 2;
	y0 = 772 - h;
	VIDEO_HDUI_SetBottom(TRUE);   // 满屏画布时贴屏幕底边
	PAL_ModernPanelBg(x, y0, w, h);
	if (fInput) PAL_TouchTargetsClear();
	for (k = 0; k < n; k++)
	{
		int row = rows[k], ry = y0 + pad + k * rowH;
		if (fInput && rgfValid[row]) PAL_TouchTargetAdd(x, ry, w, rowH, PAL_ModernBattleTouch, row);
		if (k > 0)
		{
			VIDEO_HDUI_Rect(x + 22, ry, w - 44, 1, C_SEP, C_SEP, FALSE, 0);
		}
		if (k == cur)
		{
			PAL_ModernRowHighlight(x + 10, ry + 3, w - 20, rowH - 6);
			if (fInput)
			{
				VIDEO_HDUI_ImageRLE(PAL_ModernIconRLE(7), x - 24, ry + 5, 38, 38);
			}
		}
		VIDEO_HDUI_ImageRLE(PAL_ModernIconRLE(g_rgModernRows[row].icon), x + 26, ry + 8, 30, 30);
		VIDEO_HDUI_Text(g_rgModernRows[row].text, x + 72, ry + 8, 30, rgfValid[row] ? C_TEXT : C_TEXT_DIM, SH, 0);
	}
	VIDEO_HDUI_SetBottom(FALSE);
	return g_iModernSel;
}

VOID
PAL_ModernPlayerCard(
	int  iIndex,
	int  nPlayers,
	WORD wPlayerRole
)
/*++
  底部状态卡：头像、名字、修行（等级）、体力 / 真气数字和进度条。
  2026-12-11 国风细化：标签用原版叫法（体力 / 真气 / 修行），朱砂小字；数字衬线体（界面字形里的西文数字）；
  进度条是铜边漆槽 + 朱红 / 青碧质感填充（VIDEO_HDUI_Bar，素材缺失时退回渐变条）。
--*/
{
	const int  areaX = 360, areaW = 900, gap = 12, h = 156, y = 616;
	int        w = SDL_min(330, (areaW - gap * (nPlayers - 1)) / nPlayers);
	int        x = areaX + iIndex * (w + gap);
	BOOL       fFace = (w >= 280);
	int        tx = x + (fFace ? 112 : 20), bw, fill;
	WORD       hp = gpGlobals->g.PlayerRoles.rgwHP[wPlayerRole];
	WORD       mhp = gpGlobals->g.PlayerRoles.rgwMaxHP[wPlayerRole];
	WORD       mp = gpGlobals->g.PlayerRoles.rgwMP[wPlayerRole];
	WORD       mmp = gpGlobals->g.PlayerRoles.rgwMaxMP[wPlayerRole];
	BOOL       fLow = (mhp && hp * 4 < mhp);
	WCHAR      buf[32];
	int        r;

	VIDEO_HDUI_SetBottom(TRUE);   // 满屏画布时贴屏幕底边
	PAL_ModernPanelBg(x, y, w, h);
	if (fFace)
	{
		VIDEO_HDUI_Rect(x + 16, y + 18, 84, 84, C_WELL, C_WELL, TRUE, 6);
		VIDEO_HDUI_ImageRLE(PAL_SpriteGetFrame(gpSpriteUI, SPRITENUM_PLAYERFACE_FIRST + wPlayerRole), x + 17, y + 19, 82, 82);
		VIDEO_HDUI_Frame(x + 16, y + 18, 84, 84, C_GOLD_SOFT, 6, 1);
	}
	bw = x + w - 20 - tx;

	// 名字 + 修行
	VIDEO_HDUI_Text(PAL_GetWord(gpGlobals->g.PlayerRoles.rgwName[wPlayerRole]), tx, y + 12, 30, C_TEXT, SH, 0);
	PAL_swprintf(buf, sizeof(buf) / sizeof(WCHAR), L"%d", gpGlobals->g.PlayerRoles.rgwLevel[wPlayerRole]);
	r = VIDEO_HDUI_Text(buf, x + w - 20, y + 14, 28, C_TEXT, SH, 2);
	VIDEO_HDUI_Text(L"修行", x + w - 26 - r, y + 20, 20, C_GOLD, SH, 2);
	VIDEO_HDUI_Rect(tx, y + 50, bw, 1, C_GOLD_SOFT, C_RULE_END, FALSE, 0);

	// 体力
	VIDEO_HDUI_Text(L"体力", tx, y + 58, 20, C_GOLD, SH, 0);
	PAL_swprintf(buf, sizeof(buf) / sizeof(WCHAR), L"%d/%d", hp, mhp);
	VIDEO_HDUI_Text(buf, x + w - 20, y + 54, 26, fLow ? C_LOW : C_TEXT, SH, 2);
	if (!VIDEO_HDUI_Bar(tx - 2, y + 82, bw + 4, 15, hp, mhp, "bar_hp.png"))
	{
		VIDEO_HDUI_Rect(tx, y + 90, bw, 8, 0x00000099u, 0x00000099u, FALSE, 3);
		fill = mhp ? bw * hp / mhp : 0;
		if (fill > 0) VIDEO_HDUI_Rect(tx, y + 90, fill, 8, fLow ? 0xE0503CFFu : 0x58C860FFu, fLow ? 0xF29A50FFu : 0xC6E870FFu, FALSE, 3);
	}

	// 真气
	VIDEO_HDUI_Text(L"真气", tx, y + 102, 20, C_GOLD, SH, 0);
	PAL_swprintf(buf, sizeof(buf) / sizeof(WCHAR), L"%d/%d", mp, mmp);
	VIDEO_HDUI_Text(buf, x + w - 20, y + 98, 26, C_TEXT, SH, 2);
	if (!VIDEO_HDUI_Bar(tx - 2, y + 126, bw + 4, 15, mp, mmp, "bar_mp.png"))
	{
		VIDEO_HDUI_Rect(tx, y + 136, bw, 8, 0x00000099u, 0x00000099u, FALSE, 3);
		fill = mmp ? bw * mp / mmp : 0;
		if (fill > 0) VIDEO_HDUI_Rect(tx, y + 136, fill, 8, 0x3E7CE0FFu, 0x78C8F8FFu, FALSE, 3);
	}
	VIDEO_HDUI_SetBottom(FALSE);
}

static BYTE
PAL_ModernColor(
	int r,
	int g,
	int b
)
{
	SDL_Color *pal = PAL_GetPalette(gpGlobals->wNumPalette, gpGlobals->fNightPalette);
	int        i, best = 0, bd = 0x7FFFFFFF;
	if (pal == NULL) return 0x0F;
	for (i = 1; i < 256; i++)
	{
		int dr = pal[i].r - r, dg = pal[i].g - g, db = pal[i].b - b;
		int d = dr * dr * 3 + dg * dg * 4 + db * db * 2;
		if (d < bd) { bd = d; best = i; }
	}
	return (BYTE)best;
}

static LPBYTE
PAL_ModernSolidRLE(
	int w,
	int h
)
{
	static struct { int w, h; LPBYTE p; } cache[16];
	static int n = 0;
	int        i, y;
	LPBYTE     p, q;
	for (i = 0; i < n; i++)
	{
		if (cache[i].w == w && cache[i].h == h) return cache[i].p;
	}
	p = q = (LPBYTE)UTIL_calloc(4 + h * (w + w / 0x7F + 1), 1);
	*q++ = (BYTE)(w & 0xFF); *q++ = (BYTE)(w >> 8);
	*q++ = (BYTE)(h & 0xFF); *q++ = (BYTE)(h >> 8);
	for (y = 0; y < h; y++)
	{
		int left = w;
		while (left > 0)
		{
			int run = SDL_min(left, 0x7F);
			*q++ = (BYTE)run;
			memset(q, 0x01, run);
			q += run;
			left -= run;
		}
	}
	if (n < 16) { cache[n].w = w; cache[n].h = h; cache[n].p = p; n++; }
	return p;
}

//
// 国风菜单框里的字：框是羊皮纸，原版浅色字看不清，改成墨色。记下当前画着的框（原版 320x200 坐标），
// PAL_DrawTextUnescape 画字前问一下这个位置在不在框里。画场景 / 进战斗 / 整屏画图时清空，关框时去掉。
//
static SDL_Rect g_rgInkBox[24];
static int      g_nInkBox = 0;

VOID
PAL_ModernInkBoxAdd(
	int x, int y, int w, int h
)
{
	int i;
	for (i = 0; i < g_nInkBox; i++)
	{
		if (g_rgInkBox[i].x == x && g_rgInkBox[i].y == y && g_rgInkBox[i].w == w && g_rgInkBox[i].h == h) return;
	}
	if (g_nInkBox == 24) { memmove(g_rgInkBox, g_rgInkBox + 1, sizeof(SDL_Rect) * 23); g_nInkBox--; }
	g_rgInkBox[g_nInkBox].x = x; g_rgInkBox[g_nInkBox].y = y; g_rgInkBox[g_nInkBox].w = w; g_rgInkBox[g_nInkBox].h = h;
	g_nInkBox++;
}

VOID
PAL_ModernInkBoxRemove(
	int x, int y, int w, int h
)
{
	int i, j = 0;
	for (i = 0; i < g_nInkBox; i++)
	{
		const SDL_Rect *r = &g_rgInkBox[i];
		if (r->x >= x && r->y >= y && r->x + r->w <= x + w && r->y + r->h <= y + h) continue;   // 被关掉的框
		g_rgInkBox[j++] = *r;
	}
	g_nInkBox = j;
}

VOID
PAL_ModernInkBoxClear(
	VOID
)
{
	g_nInkBox = 0;
}

BOOL
PAL_ModernInkText(
	int    x,
	int    y,
	BYTE  *pbColor,
	BOOL  *pfShadow
)
/*++
  (x, y) 在国风框里：把字色换成墨色系（调色板里最接近的颜色），去掉阴影，返回 TRUE。
--*/
{
	int  i;
	BYTE c = *pbColor;
	for (i = g_nInkBox - 1; i >= 0; i--)
	{
		const SDL_Rect *r = &g_rgInkBox[i];
		if (x >= r->x && y >= r->y && x < r->x + r->w && y < r->y + r->h) break;
	}
	if (i < 0) return FALSE;
	if (c >= MENUITEM_COLOR_SELECTED_FIRST && c < MENUITEM_COLOR_SELECTED_FIRST + MENUITEM_COLOR_SELECTED_TOTALNUM)
		*pbColor = PAL_ModernColor(150, 40, 24);           // 选中：朱砂
	else if (c == MENUITEM_COLOR_CONFIRMED)
		*pbColor = PAL_ModernColor(150, 40, 24);
	else if (c == MENUITEM_COLOR_INACTIVE)
		*pbColor = PAL_ModernColor(150, 135, 112);          // 不可选：淡墨
	else if (c == MENUITEM_COLOR_SELECTED_INACTIVE)
		*pbColor = PAL_ModernColor(176, 112, 92);
	else if (c == MENUITEM_COLOR_EQUIPPEDITEM)
		*pbColor = PAL_ModernColor(40, 74, 122);            // 已装备：靛青
	else
		*pbColor = PAL_ModernColor(42, 32, 23);             // 其余：墨
	*pfShadow = FALSE;
	return TRUE;
}

VOID
PAL_ModernBox(
	int x,
	int y,
	int w,
	int h
)
/*++
  通用对话框（法术、道具列表等）的现代画法。框里的字画在原版层上，而高清界面层盖在最上面，
  所以底不能画在界面层上（会把字盖住）：用原版「阴影」画法压暗三遍当半透明底，再描一圈细边。
--*/
{
	LPBYTE   p;
	SDL_Rect r;
	BYTE     c = PAL_ModernColor(205, 182, 138);
	int      k;
	if (w <= 4 || h <= 4) return;
	p = PAL_ModernSolidRLE(w, h);
	//
	// 国风（2026-12-11）：这张占位块在高清层换成按框尺寸现拼的羊皮纸面板（与对话框同料），框里的字改墨色
	// （PAL_ModernInkText）。面板素材缺失时走下面的旧画法（压暗三遍当半透明底 + 细边）。
	//
	if (VIDEO_HD_RegisterPanelRLE(p))
	{
		PAL_RLEBlitToSurface(p, gpScreen, PAL_XY(x, y));
		PAL_ModernInkBoxAdd(x, y, w, h);
		return;
	}
	for (k = 0; k < 3; k++) PAL_RLEBlitToSurfaceWithShadow(p, gpScreen, PAL_XY(x, y), TRUE);
	r.x = x + 1; r.y = y; r.w = w - 2; r.h = 1; VIDEO_FillRect(gpScreen, &r, c);
	r.y = y + h - 1; VIDEO_FillRect(gpScreen, &r, c);
	r.x = x; r.y = y + 1; r.w = 1; r.h = h - 2; VIDEO_FillRect(gpScreen, &r, c);
	r.x = x + w - 1; VIDEO_FillRect(gpScreen, &r, c);
}

static VOID (*g_pfnGridTouch)(int) = NULL;
static int    g_iGridTouchBase = 0;

VOID
PAL_ModernGridMenu(
	LPCWSTR       lpszTitle,
	LPCWSTR       lpszInfo,
	LPCWSTR      *rgName,
	const BYTE   *rgState,      // 0 可用，1 不可用
	const int    *rgAmount,     // 数量（<=1 不显示），可为 NULL
	int           n,
	int           iSel,         // 本页里选中的序号，<0 无
	int           nCols,
	LPCBITMAPRLE  lpPicture,    // 右侧大图（道具图），可为 NULL
	LPCWSTR      *rgDesc,       // 选中项的说明（按行，可含 NULL 空行）
	int           nDesc
)
/*++
  战斗里的法术 / 道具列表（高清界面层）：标题 + 右侧信息 + 网格 + 选中高亮 + 光标 + 数量 + 道具图。
  选择逻辑仍是原版的，这里只画本页。
--*/
{
	const int x = 150, y = 60, w = 980, rowH = 50, descH = 38;
	int       rows = (n + nCols - 1) / nCols, h, gx, gw, cw, i, gridH;
	WCHAR     buf[16];

	if (rows < 1) rows = 1;
	gridH = rows * rowH;
	if (lpPicture && gridH < 150) gridH = 150;
	h = 80 + gridH + 24 + (nDesc > 0 ? 18 + nDesc * descH : 0);
	PAL_ModernPanelBg(x, y, w, h);
	if (lpszTitle) VIDEO_HDUI_Text(lpszTitle, x + 30, y + 20, 30, C_GOLD, SH, 0);
	if (lpszInfo) VIDEO_HDUI_Text(lpszInfo, x + w - 30, y + 20, 28, C_TEXT, SH, 2);
	VIDEO_HDUI_Rect(x + 22, y + 66, w - 44, 1, C_GOLD_SOFT, C_RULE_END, FALSE, 0);

	gx = x + 24;
	gw = w - 48 - (lpPicture ? 170 : 0);
	cw = gw / nCols;
	PAL_TouchTargetsClear();
	for (i = 0; i < n; i++)
	{
		int cx = gx + (i % nCols) * cw, cy = y + 78 + (i / nCols) * rowH;
		BOOL fOff = rgState && rgState[i];
		if (g_pfnGridTouch) PAL_TouchTargetAdd(cx, cy, cw, rowH, g_pfnGridTouch, g_iGridTouchBase + i);
		if (i == iSel)
		{
			PAL_ModernRowHighlight(cx + 4, cy + 3, cw - 10, rowH - 6);
			VIDEO_HDUI_ImageRLE(PAL_ModernIconRLE(7), cx - 18, cy + 7, 34, 34);
		}
		VIDEO_HDUI_Text(rgName[i], cx + 22, cy + 10, 28, fOff ? C_TEXT_DIM : C_TEXT, SH, 0);
		if (rgAmount && rgAmount[i] > 1)
		{
			PAL_swprintf(buf, sizeof(buf) / sizeof(WCHAR), L"x%d", rgAmount[i]);
			VIDEO_HDUI_Text(buf, cx + cw - 18, cy + 14, 22, fOff ? C_TEXT_DIM : C_COST, SH, 2);
		}
	}
	if (nDesc > 0)
	{
		int dy = y + 80 + gridH + 14;
		VIDEO_HDUI_Rect(x + 22, dy, w - 44, 1, C_GOLD_SOFT, C_RULE_END, FALSE, 0);
		for (i = 0; i < nDesc; i++)
		{
			if (rgDesc[i]) VIDEO_HDUI_Text(rgDesc[i], x + 34, dy + 14 + i * descH, 26, C_DESC, SH, 0);
		}
	}
	g_pfnGridTouch = NULL;
	if (lpPicture)
	{
		int px = x + w - 170, py = y + 82;
		VIDEO_HDUI_Rect(px, py, 146, 146, C_WELL, C_WELL, TRUE, 8);
		VIDEO_HDUI_Frame(px, py, 146, 146, C_GOLD_SOFT, 8, 1);
		VIDEO_HDUI_ImageRLE(lpPicture, px + 9, py + 9, 128, 128);
	}
}

//
// ---------------------------------------------------------------------------------------------------------------
// 现代对话框（2026-12-11 用户样张）：底部羊皮纸面板 + 名字标签 + 压在面板上的大头像 + 墨色文字 + 翻页箭头，
// 画在高清界面层。逐字出现、停顿、换色这些原版行为不变（text.c 照常走 TEXT_DisplayText，只是不画进原版层）。
// ---------------------------------------------------------------------------------------------------------------
//

#define DLG_X        150
#define DLG_Y        586
#define DLG_W        980
#define DLG_H        200
#define DLG_LINES    4
#define DLG_MAXCH    48

#include "dialog_faces.h"

static struct
{
	BOOL   fShown;
	int    iFace;
	int    iFaceOpen;        // 对话开场指令给的头像（换人说话时按说话人改 iFace，开场头像留作参照）
	BYTE   bLoc;
	WCHAR  szTitle[32];
	WCHAR  rgLine[DLG_LINES][DLG_MAXCH + 1];
	BYTE   rgColor[DLG_LINES][DLG_MAXCH];
	int    nLine;            // 当前在写的行（-1 = 还没开始写）
} g_Dlg;

static Uint32
PAL_ModernInk(
	BYTE bColor
)
{
	// 原版字色是调色板编号（text.c 的 FONT_COLOR_*）：0x8D 青、0x1A 红、0x17 暗红、0x2D 黄；其余用墨色
	switch (bColor)
	{
	case 0x8D:  return 0x1F5F6AFFu;
	case 0x1A:
	case 0x17:  return 0x9A2020FFu;
	case 0x2D:  return 0x8A6410FFu;
	default:    return 0x2A2017FFu;
	}
}

VOID
PAL_ModernDialogStart(
	int   iFace,
	BYTE  bLoc
)
{
	SDL_memset(&g_Dlg, 0, sizeof(g_Dlg));
	g_Dlg.iFace = iFace;
	g_Dlg.iFaceOpen = iFace;
	g_Dlg.bLoc = bLoc;
	g_Dlg.nLine = -1;
}

VOID
PAL_ModernDialogTitle(
	LPCWSTR lpszTitle
)
{
	int n = 0;
	for (; lpszTitle[n] && n < 31; n++) g_Dlg.szTitle[n] = lpszTitle[n];
	// 标签里不要末尾的冒号
	while (n > 0 && (g_Dlg.szTitle[n - 1] == 0xff1a || g_Dlg.szTitle[n - 1] == 0x2236 || g_Dlg.szTitle[n - 1] == ':')) n--;
	g_Dlg.szTitle[n] = 0;

	//
	// 头像跟着说话人走（2026-12-12 用户真机：中年人说话却显示李逍遥头像）。剧本只在对话开场给一个头像，之后同一个框里
	// 换人说话只插「名字：」一行。开场有头像时：说话人用过开场头像（含主角的表情头像、同一人的别称）就保持开场头像，
	// 否则换成说话人自己的默认头像，路人没有头像就不显示。表由 tools/gen_dialog_faces.py 从剧本学出（dialog_faces.h）。
	//
	if (g_Dlg.iFaceOpen > 0)
	{
		int i, k, face = 0;
		for (i = 0; i < (int)(sizeof(g_rgDialogFaces) / sizeof(g_rgDialogFaces[0])); i++)
		{
			const unsigned short *nm = g_rgDialogFaces[i].name;
			for (k = 0; nm[k] && (unsigned short)g_Dlg.szTitle[k] == nm[k]; k++) {}
			if (nm[k] == 0 && g_Dlg.szTitle[k] == 0)
			{
				face = g_rgDialogFaces[i].faces[0];
				for (k = 0; g_rgDialogFaces[i].faces[k]; k++)
				{
					if (g_rgDialogFaces[i].faces[k] == g_Dlg.iFaceOpen) face = g_Dlg.iFaceOpen;
				}
				break;
			}
		}
		g_Dlg.iFace = face;
	}
}

VOID
PAL_ModernDialogNewLine(
	VOID
)
{
	if (g_Dlg.nLine < DLG_LINES - 1) g_Dlg.nLine++;
	g_Dlg.rgLine[g_Dlg.nLine][0] = 0;
}

VOID
PAL_ModernDialogPage(
	VOID
)
/*++
  翻页 / 一段说完：清掉正文、把面板收起（下一行字出来时再画）。头像和名字保留到下次开始对话。
--*/
{
	int i;
	for (i = 0; i < DLG_LINES; i++) g_Dlg.rgLine[i][0] = 0;
	g_Dlg.nLine = -1;
	if (g_Dlg.fShown)
	{
		g_Dlg.fShown = FALSE;
		VIDEO_HDUI_SetOverlay(FALSE);
		VIDEO_UpdateScreen(NULL);
	}
}

VOID
PAL_ModernDialogDraw(
	int iArrow       // <0 不画翻页箭头；否则是箭头上下浮动的相位
)
{
	PAL_LARGE BYTE buf[PAL_RLEBUFSIZE];
	int   tx = DLG_X + 64, i, j;
	BOOL  fFace = FALSE, fRight = (g_Dlg.bLoc == kDialogLower);

	VIDEO_HDUI_Begin();
	VIDEO_HDUI_SetBottom(TRUE);   // 满屏画布时对话框贴屏幕底边，左右居中
	VIDEO_HDUI_ImageFile("dialog_panel.png", DLG_X, DLG_Y, DLG_W, DLG_H);

	if (g_Dlg.iFace > 0 && PAL_MKFReadChunk(buf, PAL_RLEBUFSIZE, g_Dlg.iFace, gpGlobals->f.fpRGM) > 0)
	{
		int fw = PAL_RLEGetWidth((LPCBITMAPRLE)buf), fh = PAL_RLEGetHeight((LPCBITMAPRLE)buf);
		int h = 272, w = fh > 0 ? fw * h / fh : h;
		int px = fRight ? DLG_X + DLG_W - w - 10 : DLG_X + 10;
		VIDEO_HDUI_FaceRLE((LPCBITMAPRLE)buf, px + w / 2, DLG_Y + DLG_H - 4, h);
		fFace = TRUE;
		if (!fRight) tx = DLG_X + 10 + w + 26;
	}

	if (g_Dlg.szTitle[0])
	{
		int tw = VIDEO_HDUI_TextWidth(g_Dlg.szTitle, 26) + 56, tyy = DLG_Y - 22;
		VIDEO_HDUI_Rect(tx - 10, tyy, tw, 42, 0x3A4048F2u, 0x22272EF2u, TRUE, 6);
		VIDEO_HDUI_Frame(tx - 10, tyy, tw, 42, 0xC8B488E0u, 6, 2);
		VIDEO_HDUI_Frame(tx - 6, tyy + 4, tw - 8, 34, 0xC8B48850u, 4, 1);
		VIDEO_HDUI_Text(g_Dlg.szTitle, tx + 18, tyy + 7, 26, 0xF2E8D2FFu, FALSE, 0);
	}

	for (i = 0; i < DLG_LINES; i++)
	{
		int x = tx + 8, y = DLG_Y + 32 + i * 40;
		for (j = 0; g_Dlg.rgLine[i][j]; j++)
		{
			WCHAR c[2] = { g_Dlg.rgLine[i][j], 0 };
			VIDEO_HDUI_Text(c, x, y, 31, PAL_ModernInk(g_Dlg.rgColor[i][j]), FALSE, 0);
			x += VIDEO_HDUI_TextWidth(c, 31);
		}
	}

	if (iArrow >= 0)
	{
		int ax = fRight && fFace ? DLG_X + DLG_W - 270 : DLG_X + DLG_W - 52;
		int ay = DLG_Y + DLG_H - 40 + ((iArrow % 4) < 2 ? 0 : 3), k;
		for (k = 0; k < 10; k++)
		{
			VIDEO_HDUI_Rect(ax + k, ay + k, 20 - 2 * k, 1, 0x3A2E22E0u, 0x3A2E22E0u, FALSE, 0);
		}
	}

	VIDEO_HDUI_SetBottom(FALSE);
	if (!g_Dlg.fShown)
	{
		g_Dlg.fShown = TRUE;
		VIDEO_HDUI_SetOverlay(TRUE);
	}
	(void)fFace;
}

VOID
PAL_ModernDialogPutChar(
	WCHAR  c,
	BYTE   bColor
)
{
	int i, n;
	if (g_Dlg.nLine < 0) PAL_ModernDialogNewLine();
	i = g_Dlg.nLine;
	n = (int)wcslen(g_Dlg.rgLine[i]);
	if (n >= DLG_MAXCH) return;
	g_Dlg.rgLine[i][n] = c;
	g_Dlg.rgLine[i][n + 1] = 0;
	g_Dlg.rgColor[i][n] = bColor;
}

VOID
PAL_ModernDialogEnd(
	VOID
)
{
	PAL_ModernDialogPage();
	g_Dlg.szTitle[0] = 0;
	g_Dlg.iFace = 0;
}

//
// ---------------------------------------------------------------------------------------------------------------
// 触屏点选（2026-12-11 原生触屏）：现代界面画列表项时登记矩形（设计坐标）和回调，轻点时 input.c 调 PAL_TouchHitTest。
// 生命周期（2026-12-11 修）：每个菜单每次重画前先清空再登记当前项；场景 / 战斗场景重画时清空（菜单都关了）。
// 原先靠「登记 300 毫秒后失效」+ 只追加不清空：菜单停着不重画、或表加满后新项加不进去，点击就全失效，
// 只能先滑动移高亮再点（真机反馈）。
// ---------------------------------------------------------------------------------------------------------------
//
#define MAX_TOUCH_TARGETS 96
static struct
{
	int    x, y, w, h, arg;
	VOID (*fn)(int);
} g_Tgt[MAX_TOUCH_TARGETS];
static int    g_nTgt = 0;
static Uint64 g_qwTouchClick = 0;        // 上次点中的时刻

VOID
PAL_TouchTargetsClear(
	VOID
)
{
	g_nTgt = 0;
}

VOID
PAL_TouchTargetAdd(
	int    x,
	int    y,
	int    w,
	int    h,
	VOID (*fn)(int),
	int    arg
)
{
	int x0, y0, x1, y1;
	if (g_nTgt >= MAX_TOUCH_TARGETS || fn == NULL) return;
	VIDEO_HDUI_ToCanvas(x, y, &x0, &y0);              // 登记时就换成画布像素（贴底等设置以画图时为准）
	VIDEO_HDUI_ToCanvas(x + w, y + h, &x1, &y1);
	g_Tgt[g_nTgt].x = x0; g_Tgt[g_nTgt].y = y0; g_Tgt[g_nTgt].w = x1 - x0; g_Tgt[g_nTgt].h = y1 - y0;
	g_Tgt[g_nTgt].fn = fn; g_Tgt[g_nTgt].arg = arg;
	g_nTgt++;
}

static int  g_iTargetPick = -1;
static BOOL g_fTouchHover = FALSE;       // 最近一次回调是鼠标移过，不是点

DWORD
PAL_TouchKey(
	VOID
)
{
	return g_fTouchHover ? 0 : kKeySearch;
}

BOOL
PAL_TouchTargetsShown(
	VOID
)
{
	return g_nTgt > 0;
}

VOID
PAL_TouchTargetPick(
	int i
)
/*++
  通用点选回调：记下点中的序号，由调用方用 PAL_TouchTargetTake 取（战斗里选敌人 / 选我方用）。
--*/
{
	g_iTargetPick = i;
}

BOOL
PAL_TouchTargetTake(
	int *pi
)
{
	if (g_iTargetPick < 0) return FALSE;
	*pi = g_iTargetPick;
	g_iTargetPick = -1;
	return TRUE;
}

BOOL
PAL_TouchHitTest(
	float nx,
	float ny
)
{
	int    x, y, i;
	VIDEO_HDUI_FromWindow(nx, ny, &x, &y);
	for (i = g_nTgt - 1; i >= 0; i--)
	{
		if (x >= g_Tgt[i].x && x < g_Tgt[i].x + g_Tgt[i].w && y >= g_Tgt[i].y && y < g_Tgt[i].y + g_Tgt[i].h)
		{
			g_iListTouch = g_iTargetPick = -1;     // 之前移过还没取走的不算数
			g_fTouchHover = FALSE;
			g_qwTouchClick = SDL_GetTicks();
			g_Tgt[i].fn(g_Tgt[i].arg);
			return TRUE;
		}
	}
	return FALSE;
}

VOID
PAL_TouchHover(
	float nx,
	float ny
)
/*++
  鼠标移过（没按键）：换到另一项上时调它的回调，但 PAL_TouchKey 返回 0，只移高亮、不确认。
--*/
{
	static VOID (*s_fn)(int) = NULL;
	static int    s_arg = -1;
	int           x, y, i;

	if (SDL_GetTicks() - g_qwTouchClick < 150) return;      // 刚点过：等菜单把那一下处理完
	VIDEO_HDUI_FromWindow(nx, ny, &x, &y);
	for (i = g_nTgt - 1; i >= 0; i--)
	{
		if (x >= g_Tgt[i].x && x < g_Tgt[i].x + g_Tgt[i].w && y >= g_Tgt[i].y && y < g_Tgt[i].y + g_Tgt[i].h) break;
	}
	if (i < 0)
	{
		if (g_nTgt > 0) s_fn = NULL;
		return;
	}
	if (g_Tgt[i].fn == s_fn && g_Tgt[i].arg == s_arg) return;
	s_fn = g_Tgt[i].fn;
	s_arg = g_Tgt[i].arg;
	g_fTouchHover = TRUE;
	s_fn(s_arg);
}


VOID
PAL_ModernGridMenuSetTouch(
	VOID (*fn)(int),
	int    base
)
{
	g_pfnGridTouch = fn;
	g_iGridTouchBase = base;
}
