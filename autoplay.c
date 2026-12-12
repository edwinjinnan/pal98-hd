/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// autoplay.c: 无人值守跑游戏，供高清重制的自动截图与回归验证使用。
//
// 全部由环境变量驱动，不设就完全不起作用：
//
//   SDLPAL_AUTO_SLOT=<n>        跳过开场商标/片头和主菜单，直接读第 n 个存档；0 = 新游戏。
//   SDLPAL_AUTO_KEYS=<键>@<间隔毫秒>[,<起始毫秒>,<结束毫秒>][;<下一条>...]
//                               在时间窗内每隔一段时间按一次键（search/menu/up/down/left/right），
//                               用来自动翻过对话、在战斗里出招。最多 12 条，用分号隔开。
//                               键名 tab 模拟 Tab（切换高清 / 原版画面）。
//   SDLPAL_AUTO_REC=<起始ms>:<结束ms>[:<间隔ms>]  时间窗内连续截图 r0000.bmp…（默认 67ms ≈ 15 帧/秒，录视频用）。
//   SDLPAL_AUTO_SHOTS=<毫秒>:<文件>[;<毫秒>:<文件>...]
//                               到点截取玩家看到的整帧（高清开启时是高清帧），存为 BMP。
//   SDLPAL_AUTO_BATTLE=<毫秒>:<敌人队伍号>[:<战斗背景号>]
//                               到点在主循环里直接进入一场战斗（背景号是 FBP.MKF 的块号）。
//   SDLPAL_AUTO_ITEMS=<物品号>:<数量>[,...]
//                               进入自动战斗前往包里放这些物品（新游戏是空包，测道具菜单用）。
//   SDLPAL_AUTO_MAGIC=<法术对象号>[,...]
//                               进入自动战斗前教第一个队员这些法术、血蓝加满、开自动战斗（测技能动效用）。
//   SDLPAL_AUTO_TOUGH=1         进入自动战斗前把全队血加满到 9999（不开自动战斗），测战斗里手动操作用。
//   SDLPAL_AUTO_SCENE=<毫秒>:<场景号>:<x>:<y>
//                               到点直接切到某场景（不跑进场景脚本，免得演过场），画面左上角放在地图 (x, y)。
//                               自动截图看各地图光影用。
//   SDLPAL_AUTO_RNG=<毫秒>:<段号>[:<调色板>]
//                               到点播一段过场动画（RNG.MKF），测过场满屏铺底用。
//   SDLPAL_AUTO_AVI=<毫秒>:<文件名>  到点播一段 AVI（如 3.avi），测 AVI 满屏用。
//   SDLPAL_AUTO_SHOP=<毫秒>:<商店号>  到点打开商店购买界面（给 5000 文钱），测商店界面用。
//   SDLPAL_AUTO_FADE=<毫秒>:<文件>  到点淡出到黑（PAL_FadeOut，切场景同款），黑着重画一帧截图存 <文件>，再淡入。
//                               测「淡出后高清层闪出场景」用：这一帧应当全黑。
//   SDLPAL_AUTO_QUIT=<毫秒>     到点退出。
//
// 时间从进入主游戏（读档完成前）算起，用 SDL_GetTicks()。
//

#include "main.h"

#define AUTO_MAX_SHOTS 32
#define AUTO_MAX_KEYS  48
#define AUTO_KEY_TAB   0x80000000u   // 不是游戏键：模拟 Tab，切换高清 / 原版画面
#define AUTO_KEY_CRT   0x40000000u   // 模拟 C 键：开关复古 CRT 滤镜

static struct
{
	BOOL   fInit;
	BOOL   fActive;
	Uint64 qwStart;
	int    iSlot;
	int    nKeys;
	struct { DWORD dwKey; Uint64 qwEvery, qwFrom, qwTo, qwNext; BOOL fHeld; } rgKeys[AUTO_MAX_KEYS];
	int    nShots, iNextShot;
	Uint64 rgShotAt[AUTO_MAX_SHOTS];
	char   rgszShot[AUTO_MAX_SHOTS][PAL_MAX_PATH];
	Uint64 qwBattleAt;
	int    iBattleTeam;
	int    iBattleField;
	BOOL   fBattleDue;
	Uint64 qwQuitAt;
} gAuto;

static DWORD
PAL_AutoKeyFromName(
	const char *name
)
{
	if (SDL_strncasecmp(name, "tab", 3) == 0) return AUTO_KEY_TAB;
	if (SDL_strncasecmp(name, "crt", 3) == 0) return AUTO_KEY_CRT;
	if (SDL_strncasecmp(name, "search", 6) == 0) return kKeySearch;
	if (SDL_strncasecmp(name, "menu", 4) == 0) return kKeyMenu;
	if (SDL_strncasecmp(name, "up", 2) == 0) return kKeyUp;
	if (SDL_strncasecmp(name, "down", 4) == 0) return kKeyDown;
	if (SDL_strncasecmp(name, "left", 4) == 0) return kKeyLeft;
	if (SDL_strncasecmp(name, "right", 5) == 0) return kKeyRight;
	return kKeyNone;
}

static VOID
PAL_AutoInit(
	VOID
)
{
	const char *s;

	if (gAuto.fInit) return;
	gAuto.fInit = TRUE;
	gAuto.iSlot = -1;

	if ((s = SDL_getenv("SDLPAL_AUTO_SLOT")) != NULL && *s)
	{
		gAuto.iSlot = SDL_atoi(s);
		gAuto.fActive = TRUE;
	}

	if ((s = SDL_getenv("SDLPAL_AUTO_KEYS")) != NULL && *s)
	{
		const char *p = s;
		while (*p && gAuto.nKeys < AUTO_MAX_KEYS)
		{
			const char *at = SDL_strchr(p, '@'), *end = SDL_strchr(p, ';');
			DWORD       key = PAL_AutoKeyFromName(p);
			if (end == NULL) end = p + SDL_strlen(p);
			if (at != NULL && at < end && key != kKeyNone)
			{
				unsigned long every = 0, from = 0, to = 0;
				int n = SDL_sscanf(at + 1, "%lu,%lu,%lu", &every, &from, &to);
				gAuto.rgKeys[gAuto.nKeys].dwKey = key;
				gAuto.rgKeys[gAuto.nKeys].qwEvery = every ? every : 300;
				gAuto.rgKeys[gAuto.nKeys].qwFrom = (n >= 2) ? from : 0;
				gAuto.rgKeys[gAuto.nKeys].qwTo = (n >= 3) ? to : (Uint64)-1;
				gAuto.rgKeys[gAuto.nKeys].qwNext = gAuto.rgKeys[gAuto.nKeys].qwFrom;
				gAuto.nKeys++;
				gAuto.fActive = TRUE;
			}
			p = *end ? end + 1 : end;
		}
	}

	if ((s = SDL_getenv("SDLPAL_AUTO_SHOTS")) != NULL && *s)
	{
		const char *p = s;
		while (*p && gAuto.nShots < AUTO_MAX_SHOTS)
		{
			const char *colon = SDL_strchr(p, ':'), *end = SDL_strchr(p, ';');
			size_t len;
			if (colon == NULL) break;
			if (end == NULL) end = p + SDL_strlen(p);
			gAuto.rgShotAt[gAuto.nShots] = SDL_strtoull(p, NULL, 10);
			len = SDL_min((size_t)(end - colon - 1), (size_t)PAL_MAX_PATH - 1);
			SDL_memcpy(gAuto.rgszShot[gAuto.nShots], colon + 1, len);
			gAuto.rgszShot[gAuto.nShots][len] = '\0';
			gAuto.nShots++;
			p = *end ? end + 1 : end;
		}
		gAuto.fActive = TRUE;
	}

	if ((s = SDL_getenv("SDLPAL_AUTO_BATTLE")) != NULL && *s)
	{
		unsigned long at = 0; int team = 0, field = -1;
		if (SDL_sscanf(s, "%lu:%d:%d", &at, &team, &field) >= 2)
		{
			gAuto.qwBattleAt = at;
			gAuto.iBattleTeam = team;
			gAuto.iBattleField = field;
			gAuto.fActive = TRUE;
		}
	}

	if ((s = SDL_getenv("SDLPAL_AUTO_QUIT")) != NULL && *s)
	{
		gAuto.qwQuitAt = SDL_strtoull(s, NULL, 10);
		gAuto.fActive = TRUE;
	}

	gAuto.qwStart = SDL_GetTicks();
}

BOOL
PAL_AutoSkipIntro(
	VOID
)
{
	PAL_AutoInit();
	return gAuto.iSlot >= 0;
}

INT
PAL_AutoSlot(
	VOID
)
/*++
  返回要读的存档号（0 = 新游戏）；没设 SDLPAL_AUTO_SLOT 返回 -1。计时从这里重新开始。
--*/
{
	PAL_AutoInit();
	gAuto.qwStart = SDL_GetTicks();
	return gAuto.iSlot;
}

VOID
PAL_AutoTick(
	VOID
)
/*++
  每次处理输入事件时调用：到点按键、截图、退出。
--*/
{
	Uint64 now;

	PAL_AutoInit();
	if (!gAuto.fActive) return;

	now = SDL_GetTicks() - gAuto.qwStart;

	{
		int k;
		for (k = 0; k < gAuto.nKeys; k++)
		{
			if (now >= gAuto.rgKeys[k].qwNext && now <= gAuto.rgKeys[k].qwTo)
			{
				if (gAuto.rgKeys[k].dwKey == AUTO_KEY_TAB)
					VIDEO_HD_SetShown(!VIDEO_HD_Shown());
				else if (gAuto.rgKeys[k].dwKey == AUTO_KEY_CRT)
					VIDEO_HD_SetCRT(!VIDEO_HD_CRT());
				else
					g_InputState.dwKeyPress |= gAuto.rgKeys[k].dwKey;
				gAuto.rgKeys[k].qwNext = now + gAuto.rgKeys[k].qwEvery;
			}
			//
			// 方向键在时间窗内同时算「按住」（原版八卦菜单读的是按住的方向，不是单次按键）；窗口一过就松开
			//
			{
				DWORD key = gAuto.rgKeys[k].dwKey;
				PALDIRECTION d = (key & kKeyLeft) ? kDirWest : (key & kKeyRight) ? kDirEast :
					(key & kKeyUp) ? kDirNorth : (key & kKeyDown) ? kDirSouth : kDirUnknown;
				if (d != kDirUnknown)
				{
					if (now >= gAuto.rgKeys[k].qwFrom && now <= gAuto.rgKeys[k].qwTo)
					{
						g_InputState.dir = d;
						gAuto.rgKeys[k].fHeld = TRUE;
					}
					else if (gAuto.rgKeys[k].fHeld)
					{
						g_InputState.dir = kDirUnknown;
						gAuto.rgKeys[k].fHeld = FALSE;
					}
				}
			}
		}
	}

	{
		static BOOL fShopDone = FALSE;
		const char *sh = SDL_getenv("SDLPAL_AUTO_SHOP");
		int ms = 0, store = 0;
		if (!fShopDone && sh && SDL_sscanf(sh, "%d:%d", &ms, &store) == 2 && now >= (Uint64)ms)
		{
			fShopDone = TRUE;
			gpGlobals->dwCash = 5000;
			UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] %llu ms: shop %d\n", (unsigned long long)now, store);
			PAL_BuyMenu((WORD)store);
			UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] shop done\n");
		}
	}
	{
		static BOOL fAviDone = FALSE;
		const char *av = SDL_getenv("SDLPAL_AUTO_AVI");
		int ms = 0;
		char name[32] = { 0 };
		if (!fAviDone && av && SDL_sscanf(av, "%d:%31s", &ms, name) == 2 && now >= (Uint64)ms)
		{
			fAviDone = TRUE;
			UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] %llu ms: avi %s\n", (unsigned long long)now, name);
			PAL_PlayAVI(name);
			UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] avi %s done\n", name);
		}
	}
	{
		static BOOL fFadeDone = FALSE;
		const char *fd = SDL_getenv("SDLPAL_AUTO_FADE");
		int ms = 0; char file[PAL_MAX_PATH];
		if (!fFadeDone && fd && SDL_sscanf(fd, "%d:%255s", &ms, file) == 2 && now >= (Uint64)ms)
		{
			fFadeDone = TRUE;
			PAL_FadeOut(1);
			VIDEO_CaptureNextFrame(file);
			VIDEO_UpdateScreen(NULL);
			UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] %llu ms: faded out, captured %s\n", (unsigned long long)now, file);
			PAL_FadeIn(gpGlobals->wNumPalette, gpGlobals->fNightPalette, 1);
		}
	}
	{
		static BOOL fRngDone = FALSE;
		const char *rg = SDL_getenv("SDLPAL_AUTO_RNG");
		int ms = 0, num = 0, pal = -1;
		if (!fRngDone && rg && SDL_sscanf(rg, "%d:%d:%d", &ms, &num, &pal) >= 2 && now >= (Uint64)ms)
		{
			fRngDone = TRUE;
			UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] %llu ms: rng %d palette %d\n", (unsigned long long)now, num, pal);
			if (pal >= 0) PAL_SetPalette(pal, FALSE);
			PAL_RNGPlay(num, 0, -1, 16);
			UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] rng %d done\n", num);
		}
	}

	while (gAuto.iNextShot < gAuto.nShots && now >= gAuto.rgShotAt[gAuto.iNextShot])
	{
		VIDEO_CaptureNextFrame(gAuto.rgszShot[gAuto.iNextShot]);
		UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] %llu ms: capture %s\n",
			(unsigned long long)now, gAuto.rgszShot[gAuto.iNextShot]);
		gAuto.iNextShot++;
	}

	{
		//
		// SDLPAL_AUTO_REC=<起始ms>:<结束ms>:<间隔ms>：时间窗内每隔一段截一帧 r0000.bmp、r0001.bmp…（2026-12-12 录宣传视频；
		// AUTO_SHOTS 最多 32 张，录不了连续画面）
		//
		static Uint64 qwNext = 0; static int iFrame = 0;
		const char *rc = SDL_getenv("SDLPAL_AUTO_REC");
		unsigned long a0 = 0, a1 = 0, step = 67;
		if (rc && SDL_sscanf(rc, "%lu:%lu:%lu", &a0, &a1, &step) >= 2 && now >= a0 && now < a1 && now >= qwNext)
		{
			if (qwNext == 0) qwNext = a0;
			VIDEO_CaptureNextFrame(PAL_va(0, "r%04d.bmp", iFrame++));
			qwNext += step;
			while (qwNext <= now) qwNext += step;     // 落后了就跳帧，不连拍
		}
	}

	{
		static BOOL fSceneDone = FALSE;
		const char *sc = SDL_getenv("SDLPAL_AUTO_SCENE");
		int ms = 0, scene = 0, x = 0, y = 0;
		if (!fSceneDone && sc && SDL_sscanf(sc, "%d:%d:%d:%d", &ms, &scene, &x, &y) == 4 && now >= (Uint64)ms)
		{
			fSceneDone = TRUE;
			gpGlobals->wNumScene = (WORD)scene;
			gpGlobals->wLayer = 0;
			gpGlobals->fEnteringScene = FALSE;   // 不跑进场景脚本（新游戏的开场对话、各场景的过场）
			gpGlobals->viewport = PAL_XY(x, y);
			PAL_SetLoadFlags(kLoadScene);
			{   // 跳场景时也放 SDLPAL_AUTO_ITEMS（测场景里的道具菜单用）
				const char *it = SDL_getenv("SDLPAL_AUTO_ITEMS");
				while (it && *it)
				{
					int id = 0, cnt = 1;
					if (SDL_sscanf(it, "%d:%d", &id, &cnt) >= 1 && id > 0) PAL_AddItemToInventory((WORD)id, cnt);
					it = SDL_strchr(it, ',');
					if (it) it++;
				}
			}
			UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] %llu ms: scene %d at %d,%d\n", (unsigned long long)now, scene, x, y);
		}
	}

	if (gAuto.qwBattleAt != 0 && now >= gAuto.qwBattleAt)
	{
		gAuto.qwBattleAt = 0;
		gAuto.fBattleDue = TRUE;
	}

	if (gAuto.qwQuitAt != 0 && now >= gAuto.qwQuitAt)
	{
		UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] %llu ms: quit\n", (unsigned long long)now);
		PAL_Shutdown(0);
	}
}

INT
PAL_AutoTakeBattle(
	VOID
)
/*++
  主循环里调用：到点了返回要打的敌人队伍号（只返回一次），否则 -1。
--*/
{
	if (!gAuto.fBattleDue) return -1;
	gAuto.fBattleDue = FALSE;
	if (gAuto.iBattleField >= 0)
	{
		gpGlobals->wNumBattleField = (WORD)gAuto.iBattleField;
	}
	{
		const char *s = SDL_getenv("SDLPAL_AUTO_ITEMS");
		while (s && *s)
		{
			int id = 0, n = 1;
			if (SDL_sscanf(s, "%d:%d", &id, &n) >= 1 && id > 0) PAL_AddItemToInventory((WORD)id, n);
			s = SDL_strchr(s, ',');
			if (s) s++;
		}
	}
	{
		//
		// 测技能动效：教第一个队员这些法术（对象号），血蓝加满到 9999 免得一招被秒，打开自动战斗
		// （自动战斗每回合用当前蓝够的最强法术）。
		//
		const char *s = SDL_getenv("SDLPAL_AUTO_MAGIC");
		if (s && *s)
		{
			WORD role = gpGlobals->rgParty[0].wPlayerRole;
			while (s && *s)
			{
				int id = 0;
				if (SDL_sscanf(s, "%d", &id) == 1 && id > 0) PAL_AddMagic(role, (WORD)id);
				s = SDL_strchr(s, ',');
				if (s) s++;
			}
			gpGlobals->g.PlayerRoles.rgwMaxHP[role] = gpGlobals->g.PlayerRoles.rgwHP[role] = 9999;
			gpGlobals->g.PlayerRoles.rgwMaxMP[role] = gpGlobals->g.PlayerRoles.rgwMP[role] = 9999;
			gpGlobals->fAutoBattle = TRUE;
			UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] magic test: role %d HP %d MP %d\n", role, gpGlobals->g.PlayerRoles.rgwHP[role], gpGlobals->g.PlayerRoles.rgwMP[role]);
		}
	}
	if (SDL_getenv("SDLPAL_AUTO_TOUGH"))
	{
		//
		// 测战斗里手动操作（触屏选目标等）：全队血加满到 9999 免得被秒，但不开自动战斗。
		//
		int k;
		for (k = 0; k <= gpGlobals->wMaxPartyMemberIndex; k++)
		{
			WORD role = gpGlobals->rgParty[k].wPlayerRole;
			gpGlobals->g.PlayerRoles.rgwMaxHP[role] = gpGlobals->g.PlayerRoles.rgwHP[role] = 9999;
		}
	}
	UTIL_LogOutput(LOGLEVEL_WARNING, "[AUTO] %llu ms: battle, enemy team %d\n",
		(unsigned long long)(SDL_GetTicks() - gAuto.qwStart), gAuto.iBattleTeam);
	return gAuto.iBattleTeam;
}
