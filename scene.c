/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// Copyright (c) 2009-2011, Wei Mingzhi <whistler_wmz@users.sf.net>.
// Copyright (c) 2011-2026, SDLPAL development team.
// All rights reserved.
//
// This file is part of SDLPAL.
//
// SDLPAL is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License, version 3
// as published by the Free Software Foundation.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <http://www.gnu.org/licenses/>.
//
// Portions based on PALx Project by palxex.
// Copyright (c) 2006, Pal Lockheart <palxex@gmail.com>.
//

#include "main.h"

#define MAX_SPRITE_TO_DRAW         2048

//
// 高清层上的超框精灵（Q 版大头、发髻、脚下影子画出了原版帧）最多四周各多出这么多原版像素。
// 找「挡在精灵前面的地块」时按这个范围外扩，超出原版帧的部分也会被屋檐、栅栏正确挡住。
// 多找到的地块本来就在底图上、按自己的深度重画一遍，原版画面不变；只在高清层开着时外扩。
// tools/repaint_sprites.py 输出超框图时按同一个上限截（HD_SPRITE_MARGIN）。
//
#define HD_SPRITE_MARGIN           16

typedef struct tagSPRITE_TO_DRAW
{
   LPCBITMAPRLE     lpSpriteFrame; // pointer to the frame bitmap
   PAL_POS          pos;           // position on the scene
   int              iLayer;        // logical layer
   int              iSubX, iSubY;  // 高清层上再挪这么多高清像素（<= 0，地图插帧用）
} SPRITE_TO_DRAW;

//
// 正在补画的这一帧，各个东西不足一个原版像素的偏移（高清像素，-(倍数-1)..0）。不在补画时全是 0。
//
#define INTERP_MAX_EVENTS   1024
static struct
{
   int      camX, camY;            // 地图地块
   int      rgParty[MAX_PLAYABLE_PLAYER_ROLES][2];
   int      iEvtFirst, nEvt;
   int      rgEvt[INTERP_MAX_EVENTS][2];
} s_sub;
static int s_iSubX, s_iSubY;       // PAL_AddSpriteToDraw 正在加的精灵用的偏移

static SPRITE_TO_DRAW    g_rgSpriteToDraw[MAX_SPRITE_TO_DRAW];
static int               g_nSpriteToDraw;

static VOID
PAL_AddSpriteToDraw(
   LPCBITMAPRLE     lpSpriteFrame,
   int              x,
   int              y,
   int              iLayer
)
/*++
   Purpose:

     Add a sprite to our list of drawing.

   Parameters:

     [IN]  lpSpriteFrame - the bitmap of the sprite frame.

     [IN]  x - the X coordinate on the screen.

     [IN]  y - the Y coordinate on the screen.

     [IN]  iLayer - the layer of the sprite.

   Return value:

     None.

--*/
{
   assert(g_nSpriteToDraw < MAX_SPRITE_TO_DRAW);
   if (g_nSpriteToDraw >= MAX_SPRITE_TO_DRAW)
   {
      return;
   }

   g_rgSpriteToDraw[g_nSpriteToDraw].lpSpriteFrame = lpSpriteFrame;
   g_rgSpriteToDraw[g_nSpriteToDraw].pos = PAL_XY(x, y);
   g_rgSpriteToDraw[g_nSpriteToDraw].iLayer = iLayer;
   g_rgSpriteToDraw[g_nSpriteToDraw].iSubX = s_iSubX;
   g_rgSpriteToDraw[g_nSpriteToDraw].iSubY = s_iSubY;

   g_nSpriteToDraw++;
}

//
// 高清图漏画、原版会挡人的地块（2026-12-21）：原版这里是家具，高清图画成了地板，遮挡却还在，
// 人走过去下半身就被「看不见的家具」切掉。看高清画面时这些地块不再挡人。
//
static const struct { WORD wMap; BYTE x, y, h; } g_rgNoCover[] =
{
   { 12, 23, 72, 0 }, { 12, 22, 72, 1 }, { 12, 22, 73, 0 }, { 12, 21, 73, 1 }, { 12, 21, 74, 0 }, { 12, 20, 74, 1 },   // 李家客栈厨房靠墙的长案板
};

static BOOL
PAL_TileNeverCovers(
   int   x,
   int   y,
   int   h
)
{
   int i;
   if (!VIDEO_HD_Shown() || PAL_GetCurrentMap() == NULL) return FALSE;
   for (i = 0; i < (int)(sizeof(g_rgNoCover) / sizeof(g_rgNoCover[0])); i++)
   {
      if (g_rgNoCover[i].wMap == PAL_GetCurrentMap()->iMapNum && g_rgNoCover[i].x == x &&
         g_rgNoCover[i].y == y && g_rgNoCover[i].h == h) return TRUE;
   }
   return FALSE;
}

static VOID
PAL_CalcCoverTiles(
   SPRITE_TO_DRAW         *lpSpriteToDraw
)
/*++
   Purpose:

     Calculate all the tiles which may cover the specified sprite. Add the tiles
     into our list as well.

   Parameters:

     [IN]  lpSpriteToDraw - pointer to SPRITE_TO_DRAW struct.

   Return value:

     None.

--*/
{
   int             x, y, i, l, iTileHeight;
   LPCBITMAPRLE    lpTile;

   const int       sx = PAL_X(gpGlobals->viewport) + PAL_X(lpSpriteToDraw->pos) - lpSpriteToDraw->iLayer/2;
   const int       sy = PAL_Y(gpGlobals->viewport) + PAL_Y(lpSpriteToDraw->pos) - lpSpriteToDraw->iLayer;
   const int       sh = ((sx % 32) ? 1 : 0);

   const int       m = VIDEO_HD_Shown() ? HD_SPRITE_MARGIN : 0;
   const int       width = PAL_RLEGetWidth(lpSpriteToDraw->lpSpriteFrame) + 2 * m;
   const int       height = PAL_RLEGetHeight(lpSpriteToDraw->lpSpriteFrame) + m;

   int             dx = 0;
   int             dy = 0;
   int             dh = 0;

   s_iSubX = s_sub.camX;   // 挡在前面的地块跟着地图走
   s_iSubY = s_sub.camY;

   //
   // Loop through all the tiles in the area of the sprite.
   //
   for (y = (sy - height - 15) / 16; y <= (sy + m) / 16; y++)
   {
      for (x = (sx - width / 2) / 32; x <= (sx + width / 2) / 32; x++)
      {
         for (i = ((x == (sx - width / 2) / 32) ? 0 : 3); i < 5; i++)
         {
            //
            // Scan tiles in the following form (* = to scan):
            //
            // . . . * * * . . .
            //  . . . * * . . . .
            //
            switch (i)
            {
               case 0:
                  dx = x;
                  dy = y;
                  dh = sh;
                  break;

               case 1:
                  dx = x - 1;
                  break;

               case 2:
                  dx = (sh ? x : (x - 1));
                  dy = (sh ? (y + 1) : y);
                  dh = 1 - sh;
                  break;

               case 3:
                  dx = x + 1;
                  dy = y;
                  dh = sh;
                  break;

               case 4:
                  dx = (sh ? (x + 1) : x);
                  dy = (sh ? (y + 1) : y);
                  dh = 1 - sh;
                  break;
            }

            for (l = 0; l < 2; l++)
            {
               lpTile = PAL_MapGetTileBitmap(dx, dy, dh, l, PAL_GetCurrentMap());
               iTileHeight = (signed char)PAL_MapGetTileHeight(dx, dy, dh, l, PAL_GetCurrentMap());

               //
               // Check if this tile may cover the sprites
               //
               if (lpTile != NULL && iTileHeight > 0 && (dy + iTileHeight) * 16 + dh * 8 >= sy &&
                  !PAL_TileNeverCovers(dx, dy, dh))
               {
                  //
                  // This tile may cover the sprite
                  //
                  PAL_AddSpriteToDraw(lpTile,
                     dx * 32 + dh * 16 - 16 - PAL_X(gpGlobals->viewport),
                     dy * 16 + dh * 8 + 7 + l + iTileHeight * 8 - PAL_Y(gpGlobals->viewport),
                     iTileHeight * 8 + l);
               }
            }
         }
      }
   }
}

static VOID
PAL_SceneDrawSprites(
   VOID
)
/*++
   Purpose:

     Draw all the sprites to scene.

   Parameters:

     None.

   Return value:

     None.

--*/
{
   int i, x, y, vy;

   g_nSpriteToDraw = 0;

   //
   // Put all the sprites to be drawn into our array.
   //

   //
   // Players
   //
   for (i = 0; i <= (short)gpGlobals->wMaxPartyMemberIndex + gpGlobals->nFollower; i++)
   {
      LPCBITMAPRLE lpBitmap =
         PAL_SpriteGetFrame(PAL_GetPlayerSprite((BYTE)i), gpGlobals->rgParty[i].wFrame);

      if (lpBitmap == NULL)
      {
         continue;
      }

      //
      // Add it to our array
      //
      s_iSubX = (i < MAX_PLAYABLE_PLAYER_ROLES) ? s_sub.rgParty[i][0] : 0;
      s_iSubY = (i < MAX_PLAYABLE_PLAYER_ROLES) ? s_sub.rgParty[i][1] : 0;
      PAL_AddSpriteToDraw(lpBitmap,
         gpGlobals->rgParty[i].x - PAL_RLEGetWidth(lpBitmap) / 2,
         gpGlobals->rgParty[i].y + gpGlobals->wLayer + 10,
         gpGlobals->wLayer + 6);

      //
      // Calculate covering tiles on the map
      //
      PAL_CalcCoverTiles(&g_rgSpriteToDraw[g_nSpriteToDraw - 1]);
   }

   //
   // Event Objects (Monsters/NPCs/others)
   //
   for (i = gpGlobals->g.rgScene[gpGlobals->wNumScene - 1].wEventObjectIndex;
      i < gpGlobals->g.rgScene[gpGlobals->wNumScene].wEventObjectIndex; i++)
   {
      LPCBITMAPRLE     lpFrame;
      LPCSPRITE        lpSprite;

      LPEVENTOBJECT    lpEvtObj = &(gpGlobals->g.lprgEventObject[i]);

      int              iFrame;

      if (lpEvtObj->sState == kObjStateHidden || lpEvtObj->sVanishTime > 0 ||
         lpEvtObj->sState < 0)
      {
         continue;
      }

      //
      // Get the sprite
      //
      lpSprite = PAL_GetEventObjectSprite((WORD)i + 1);
      if (lpSprite == NULL)
      {
         continue;
      }

      iFrame = lpEvtObj->wCurrentFrameNum;
      if (lpEvtObj->nSpriteFrames == 3)
      {
         //
         // walking character
         //
         if (iFrame == 2)
         {
            iFrame = 0;
         }

         if (iFrame == 3)
         {
            iFrame = 2;
         }
      }

      lpFrame = PAL_SpriteGetFrame(lpSprite,
         lpEvtObj->wDirection * lpEvtObj->nSpriteFrames + iFrame);

      if (lpFrame == NULL)
      {
         continue;
      }

      //
      // Calculate the coordinate and check if outside the screen
      //
      x = (SHORT)lpEvtObj->x - PAL_X(gpGlobals->viewport);
      x -= PAL_RLEGetWidth(lpFrame) / 2;

      if (x >= g_iCanvasW - g_iSafeX || x < -g_iSafeX - (int)PAL_RLEGetWidth(lpFrame))
      {
         //
         // outside the screen; skip it
         //
         continue;
      }

      y = (SHORT)lpEvtObj->y - PAL_Y(gpGlobals->viewport);
      y += lpEvtObj->sLayer * 8 + 9;

      vy = y - PAL_RLEGetHeight(lpFrame) - lpEvtObj->sLayer * 8 + 2;
      if (vy >= g_iCanvasH - g_iSafeY || vy < -g_iSafeY - (int)PAL_RLEGetHeight(lpFrame))
      {
         //
         // outside the screen; skip it
         //
         continue;
      }

      //
      // Add it into the array
      //
      s_iSubX = (i >= s_sub.iEvtFirst && i < s_sub.iEvtFirst + s_sub.nEvt) ? s_sub.rgEvt[i - s_sub.iEvtFirst][0] : 0;
      s_iSubY = (i >= s_sub.iEvtFirst && i < s_sub.iEvtFirst + s_sub.nEvt) ? s_sub.rgEvt[i - s_sub.iEvtFirst][1] : 0;
      PAL_AddSpriteToDraw(lpFrame, x, y, lpEvtObj->sLayer * 8 + 2);

      //
      // Calculate covering map tiles
      //
      PAL_CalcCoverTiles(&g_rgSpriteToDraw[g_nSpriteToDraw - 1]);
   }

   //
   // All sprites are now in our array; sort them by their vertical positions.
   //
   for (x = 0; x < g_nSpriteToDraw - 1; x++)
   {
      SPRITE_TO_DRAW           tmp;
      BOOL                     fSwap = FALSE;

      for (y = 0; y < g_nSpriteToDraw - 1 - x; y++)
      {
         if (PAL_Y(g_rgSpriteToDraw[y].pos) > PAL_Y(g_rgSpriteToDraw[y + 1].pos))
         {
            fSwap = TRUE;

            tmp = g_rgSpriteToDraw[y];
            g_rgSpriteToDraw[y] = g_rgSpriteToDraw[y + 1];
            g_rgSpriteToDraw[y + 1] = tmp;
         }
      }

      if (!fSwap)
      {
         break;
      }
   }

   //
   // Draw all the sprites to the screen.
   //
   for (i = 0; i < g_nSpriteToDraw; i++)
   {
      SPRITE_TO_DRAW *p = &g_rgSpriteToDraw[i];

      x = PAL_X(p->pos);
      y = PAL_Y(p->pos) - PAL_RLEGetHeight(p->lpSpriteFrame) - p->iLayer;

      VIDEO_HD_SetSubpixel(p->iSubX, p->iSubY);
      PAL_RLEBlitToSurface(p->lpSpriteFrame, gpScreen, PAL_XY(x, y));
   }
   VIDEO_HD_SetSubpixel(0, 0);
}

VOID
PAL_ApplyWave(
   SDL_Surface         *lpSurface
)
/*++
   Purpose:

     Apply screen waving effect when needed.

   Parameters:

     [OUT] lpSurface - the surface to be proceed.

   Return value:

     None.

--*/
{
   int                  wave[32];
   int                  i, a, b;
   static int           index = 0;
   LPBYTE               p;
   BYTE                 buf[1024];   // 一行（画布宽，VIDEO_ChooseCanvas 限制在 1024 以内）
   const int            w = lpSurface->w;

   gpGlobals->wScreenWave += gpGlobals->sWaveProgression;

   if (gpGlobals->wScreenWave == 0 || gpGlobals->wScreenWave >= 256)
   {
      //
      // No need to wave the screen
      //
      gpGlobals->wScreenWave = 0;
      gpGlobals->sWaveProgression = 0;
      return;
   }

   //
   // Calculate the waving offsets.
   //
   a = 0;
   b = 60 + 8;

   for (i = 0; i < 16; i++)
   {
      b -= 8;
      a += b;

      //
      // 后 16 行向反方向平移：按行宽取模的平移，宽度就是表面宽度（满屏画布不一定是 320）
      //
      wave[i] = a * gpGlobals->wScreenWave / 256;
      wave[i + 16] = w - wave[i];
   }

   if (VIDEO_GPU_ApplyWave(lpSurface, wave, index))
   {
      index = (index + 1) % 32;
      return;
   }

   //
   // Apply the effect.
   // WARNING: only works with 8-bit surface at most 1024 wide.
   //
   a = index;
   p = (LPBYTE)(lpSurface->pixels);

   //
   // Loop through all lines in the screen buffer.
   //
   for (i = 0; i < lpSurface->h; i++)
   {
      b = wave[a];

      if (b > 0 && b < w && w <= (int)sizeof(buf))
      {
         //
         // Do a shift on the current line with the calculated offset.
         //
         memcpy(buf, p, b);
         memmove(p, &p[b], w - b);
         memcpy(&p[w - b], buf, b);
      }

      a = (a + 1) % 32;
      p += lpSurface->pitch;
   }

   index = (index + 1) % 32;
}

VOID
PAL_MakeScene(
   VOID
)
/*++
   Purpose:

     Draw the scene of the current frame to the screen. Both the map and
     the sprites are handled here.

   Parameters:

     None.

   Return value:

     None.

--*/
{
   SDL_Rect                rect;
   PAL_ModernInkBoxClear();   // 场景重画：之前的国风框都没了
   PAL_TouchTargetsClear();   // 触屏点选目标：重画场景时之前的菜单都关了

   //
   // Step 1: Draw the complete map, for both of the layers.
   //
   // 满屏画布：地图铺满整个画布，取图矩形从视口往左上让出安全区的偏移；按画布坐标画（原点 0）。
   // 人物、事件对象照旧按视口算安全区坐标，经绘制入口加原点后落在同一张图上。
   //
   rect.x = PAL_X(gpGlobals->viewport) - g_iSafeX;
   rect.y = PAL_Y(gpGlobals->viewport) - g_iSafeY;
   rect.w = g_iCanvasW;
   rect.h = g_iCanvasH;

   if (PAL_GetCurrentMap() != NULL)
   {
      VIDEO_GPU_SetMapContext(PAL_GetCurrentMap()->iMapNum, PAL_GetCurrentMap()->pTileSprite,
         PAL_GetCurrentMap()->iTileSpriteSize, gpScreen, rect.x, rect.y);
   }
   VIDEO_HD_SetCameraSubpixel(-s_sub.camX, -s_sub.camY);
   VIDEO_HD_SetSubpixel(s_sub.camX, s_sub.camY);
   PAL_PushOrigin(0, 0);
   PAL_MapBlitToSurface(PAL_GetCurrentMap(), gpScreen, &rect, 0);
   PAL_MapBlitToSurface(PAL_GetCurrentMap(), gpScreen, &rect, 1);
   PAL_PopOrigin();
   VIDEO_HD_SetSubpixel(0, 0);

   //
   // Step 2: Apply screen waving effects.
   //
   PAL_ApplyWave(gpScreen);

   //
   // Step 3: Draw all the sprites.
   //
   PAL_SceneDrawSprites();
   VIDEO_GPU_SetMapContext(-1, NULL, 0, NULL, 0, 0);   // 地块画完，别让之后的绘制误认成地块

#if PAL_DEBUG_SHOW_SEARCH_TRIGGER_RANGE
   //
   // Display the effective search trigger range
   //
   PAL_ShowSearchTriggerRange();
#endif

   //
   // Check if we need to fade in.
   //
   if (gpGlobals->fNeedToFadeIn)
   {
      VIDEO_UpdateScreen(NULL);
      PAL_FadeIn(gpGlobals->wNumPalette, gpGlobals->fNightPalette, 1);
      gpGlobals->fNeedToFadeIn = FALSE;
   }
}

//
// 地图 60 帧插帧（2026-12-12）。
// 游戏逻辑仍是每秒 10 帧：每帧人物、镜头一步跳 16 x 8 像素，看着一顿一顿。这里不改逻辑和脚本节奏，
// 只在两帧之间的等待里按时间补画中间位置：显示比逻辑晚一帧，从上一帧的位置平滑走到这一帧的位置。
// 只有「画完场景就上屏、接着等下一帧」的地方（PAL_ShowScene 的调用处）参与；其间别处画了东西上屏
// （对话框、菜单、战斗）就立刻停（video.c VIDEO_UpdateScreen 清 g_fInterpActive）。
// 补画时临时把镜头、队员、事件对象的坐标改成插值，画完上屏再还原，游戏状态不受影响。
//
#define INTERP_MAX_STEP     48       // 一帧位移超过这么多原版像素算瞬移（切镜头、传送），不插值
#define INTERP_JITTER       20       // 逻辑帧时刻差这么多毫秒以内当作准点
#define INTERP_TICK_MS      16       // 不知道屏幕刷新率时的补画间隔（约 60 帧）

typedef struct tagINTERPSTATE
{
   BOOL   fValid;
   WORD   wScene;
   int    iMap;
   int    vx, vy;
   int    nParty;
   int    px[MAX_PLAYABLE_PLAYER_ROLES], py[MAX_PLAYABLE_PLAYER_ROLES];
   int    iEvtFirst, nEvt;
   int    ex[INTERP_MAX_EVENTS], ey[INTERP_MAX_EVENTS];
} INTERPSTATE;

BOOL               g_fInterpActive = FALSE;     // 正在两帧之间补画
BOOL               g_fInterpInternal = FALSE;   // 补画自己的上屏（VIDEO_UpdateScreen 不当作「别处画了东西」）
static INTERPSTATE s_interpPrev, s_interpCur, s_interpSave;
static Uint64      s_qwInterpShow, s_qwInterpPrevShow, s_qwInterpTick;
static int         s_iInterpSpan;               // 上一帧到这一帧的间隔（毫秒），补画按它走完一步
static Uint64      s_qwInterpStart;             // 这一步开始的时刻（匀速排的，不是实际画的时刻）
static BOOL        s_fInterpChain = FALSE;      // 上一次 PAL_ShowScene 也在插帧：这一步接着它走
static int         s_iInterpCost = 0;           // 补一帧的平均耗时（毫秒）
static BOOL        s_fInterpDirty = FALSE;      // 画布上是补画的画面（不是真实状态）
static int         s_iInterpEnabled = -1;       // -1 未读设置；SDLPAL_INTERP=0 关掉（对比测试用）

static BOOL
PAL_InterpEnabled(
   VOID
)
{
   if (s_iInterpEnabled < 0)
   {
      const char *e = SDL_getenv("SDLPAL_INTERP");
      s_iInterpEnabled = (e != NULL && e[0] == '0') ? 0 : 1;
   }
   return s_iInterpEnabled;
}

static VOID
PAL_InterpCapture(
   INTERPSTATE *p
)
{
   int i;

   p->fValid = FALSE;
   p->nParty = p->nEvt = 0;
   if (gpGlobals->wNumScene == 0 || gpGlobals->wNumScene >= MAX_SCENES) return;
   p->wScene = gpGlobals->wNumScene;
   p->iMap = (PAL_GetCurrentMap() != NULL) ? PAL_GetCurrentMap()->iMapNum : -1;
   p->vx = PAL_X(gpGlobals->viewport);
   p->vy = PAL_Y(gpGlobals->viewport);
   p->nParty = SDL_min((int)gpGlobals->wMaxPartyMemberIndex + gpGlobals->nFollower + 1, MAX_PLAYABLE_PLAYER_ROLES);
   for (i = 0; i < p->nParty; i++)
   {
      p->px[i] = gpGlobals->rgParty[i].x;
      p->py[i] = gpGlobals->rgParty[i].y;
   }
   p->iEvtFirst = gpGlobals->g.rgScene[gpGlobals->wNumScene - 1].wEventObjectIndex;
   p->nEvt = gpGlobals->g.rgScene[gpGlobals->wNumScene].wEventObjectIndex - p->iEvtFirst;
   p->fValid = (p->nEvt >= 0 && p->nEvt <= INTERP_MAX_EVENTS);
   if (!p->fValid)
   {
      p->nEvt = 0;
   }
   for (i = 0; i < p->nEvt; i++)
   {
      p->ex[i] = gpGlobals->g.lprgEventObject[p->iEvtFirst + i].x;
      p->ey[i] = gpGlobals->g.lprgEventObject[p->iEvtFirst + i].y;
   }
}

static VOID
PAL_InterpApply(
   const INTERPSTATE *p
)
{
   int i;

   gpGlobals->viewport = PAL_XY(p->vx, p->vy);
   for (i = 0; i < p->nParty; i++)
   {
      gpGlobals->rgParty[i].x = (SHORT)p->px[i];
      gpGlobals->rgParty[i].y = (SHORT)p->py[i];
   }
   for (i = 0; i < p->nEvt; i++)
   {
      gpGlobals->g.lprgEventObject[p->iEvtFirst + i].x = (WORD)p->ex[i];
      gpGlobals->g.lprgEventObject[p->iEvtFirst + i].y = (WORD)p->ey[i];
   }
}

static int
PAL_InterpLerp(
   int a,
   int b,
   int num,
   int den,
   int s
)
/*++
  a→b 的 num/den 处，结果放大 s 倍（高清像素）。
--*/
{
   if (abs(b - a) > INTERP_MAX_STEP) return b * s;
   return a * s + ((b - a) * s * num + (b > a ? den / 2 : -den / 2)) / den;
}

static int
PAL_InterpCeil(
   int  v,
   int  s,
   int *piSub
)
/*++
  高清像素坐标 v 拆成「原版像素（向上取整）+ 往左上挪的高清像素（-(s-1)..0）」。
--*/
{
   int q = v >= 0 ? (v + s - 1) / s : -(-v / s);
   *piSub = v - q * s;
   return q;
}

static VOID
PAL_InterpRender(
   int num,
   int den
)
/*++
  按 prev→cur 的 num/den 处补画一帧上屏，画完把游戏状态还原（画布留着补画的画面，s_fInterpDirty）。
--*/
{
   static INTERPSTATE  mid;
   const int           s = VIDEO_HD_Scale();
   int                 i, cx, cy;

   PAL_InterpCapture(&s_interpSave);
   mid = s_interpCur;
   //
   // 位置按高清像素算：镜头取整到原版像素（向下），多出来的部分让地图、人物各自往左上挪。
   // 人物按「在屏幕上的位置」取整，不跟镜头的零头一起抖。
   //
   memset(&s_sub, 0, sizeof(s_sub));
   cx = PAL_InterpLerp(s_interpPrev.vx, s_interpCur.vx, num, den, s);
   cy = PAL_InterpLerp(s_interpPrev.vy, s_interpCur.vy, num, den, s);
   mid.vx = -PAL_InterpCeil(-cx, s, &s_sub.camX);
   mid.vy = -PAL_InterpCeil(-cy, s, &s_sub.camY);
   for (i = 0; i < mid.nParty && i < s_interpPrev.nParty; i++)
   {
      mid.px[i] = PAL_InterpCeil(PAL_InterpLerp(s_interpPrev.px[i], s_interpCur.px[i], num, den, s), s, &s_sub.rgParty[i][0]);
      mid.py[i] = PAL_InterpCeil(PAL_InterpLerp(s_interpPrev.py[i], s_interpCur.py[i], num, den, s), s, &s_sub.rgParty[i][1]);
   }
   s_sub.iEvtFirst = mid.iEvtFirst;
   s_sub.nEvt = mid.nEvt;
   for (i = 0; i < mid.nEvt; i++)
   {
      mid.ex[i] = mid.vx + PAL_InterpCeil(PAL_InterpLerp(s_interpPrev.ex[i], s_interpCur.ex[i], num, den, s) - cx, s, &s_sub.rgEvt[i][0]);
      mid.ey[i] = mid.vy + PAL_InterpCeil(PAL_InterpLerp(s_interpPrev.ey[i], s_interpCur.ey[i], num, den, s) - cy, s, &s_sub.rgEvt[i][1]);
   }

   PAL_InterpApply(&mid);
   PAL_MakeScene();
   g_fInterpInternal = TRUE;
   VIDEO_UpdateScreen(NULL);
   g_fInterpInternal = FALSE;
   memset(&s_sub, 0, sizeof(s_sub));
   PAL_InterpApply(&s_interpSave);
   s_fInterpDirty = TRUE;
}

VOID
PAL_ShowScene(
   VOID
)
/*++
  画当前场景并上屏（代替「PAL_MakeScene(); VIDEO_UpdateScreen(NULL);」，之后调用方照旧等一帧）。
  能插帧时上屏的是上一帧的位置，接下来的等待里（PAL_InterpTick）平滑走到这一帧。
--*/
{
   BOOL  fFade = gpGlobals->fNeedToFadeIn;
   BOOL  fCan, fMoved = FALSE;
   BOOL  fWas = g_fInterpActive || s_fInterpChain;
   Uint64 now, due;
   int   i;

   now = SDL_GetTicks();

   s_interpPrev = s_interpCur;
   PAL_InterpCapture(&s_interpCur);
   s_qwInterpPrevShow = s_qwInterpShow;
   s_qwInterpShow = now;
   s_iInterpSpan = (int)(s_qwInterpShow - s_qwInterpPrevShow);

   fCan = PAL_InterpEnabled() && !fFade && s_interpPrev.fValid && s_interpCur.fValid &&
      s_interpPrev.wScene == s_interpCur.wScene && s_interpPrev.iMap == s_interpCur.iMap &&
      s_interpPrev.iEvtFirst == s_interpCur.iEvtFirst && s_interpPrev.nEvt == s_interpCur.nEvt &&
      s_iInterpSpan >= 30 && s_iInterpSpan <= 250 &&
      gpGlobals->wScreenWave == 0 && gpGlobals->sWaveProgression == 0 && !VIDEO_IsShaking() &&
      abs(s_interpCur.vx - s_interpPrev.vx) <= INTERP_MAX_STEP && abs(s_interpCur.vy - s_interpPrev.vy) <= INTERP_MAX_STEP;

   if (fCan)
   {
      fMoved = (s_interpCur.vx != s_interpPrev.vx || s_interpCur.vy != s_interpPrev.vy);
      for (i = 0; !fMoved && i < s_interpCur.nParty && i < s_interpPrev.nParty; i++)
      {
         fMoved = (s_interpCur.px[i] != s_interpPrev.px[i] || s_interpCur.py[i] != s_interpPrev.py[i]);
      }
      for (i = 0; !fMoved && i < s_interpCur.nEvt; i++)
      {
         fMoved = (s_interpCur.ex[i] != s_interpPrev.ex[i] || s_interpCur.ey[i] != s_interpPrev.ey[i]);
      }
   }

   if (!fCan || !fMoved)
   {
      PAL_MakeScene();
      VIDEO_UpdateScreen(NULL);
      g_fInterpActive = FALSE;
      s_fInterpChain = FALSE;
      return;
   }

   //
   // 匀速（2026-12-21）：逻辑帧名义上 100 毫秒一步，实际来的时刻前后差几毫秒到十几毫秒。按实际间隔走，
   // 每一步的速度都不一样，看着一顿一顿；接着上一步的预定时刻排，差得不多就当它准点。
   //
   if (abs(s_iInterpSpan - FRAME_TIME) <= INTERP_JITTER) s_iInterpSpan = FRAME_TIME;
   due = s_qwInterpStart + s_iInterpSpan;
   s_qwInterpStart = (fWas && now + INTERP_JITTER >= due && now <= due + INTERP_JITTER) ? due : now;
   s_fInterpChain = TRUE;

   //
   // 先上屏这一步开头的位置（接着上一段补画的终点），再把画布画回真实状态，后面接着画对话框、菜单都对。
   //
   PAL_InterpRender(now > s_qwInterpStart ? (int)(now - s_qwInterpStart) : 0, s_iInterpSpan);
   PAL_MakeScene();
   s_fInterpDirty = FALSE;
   s_qwInterpTick = now;
   g_fInterpActive = TRUE;
}

static int
PAL_InterpTickMS(
   VOID
)
/*++
  两次补画至少隔多久（毫秒）。出帧本来就等屏幕刷新：刷新率不超过 90 赫兹时几乎不用自己等，每次刷新补一帧，
  间隔最匀；更高的刷新率隔一次刷新补一帧（120 赫兹 = 60 帧），省电。
--*/
{
#if SDL_VERSION_ATLEAST(3,0,0)
   extern SDL_Window *gpWindow;
   static Uint64 s_qwChecked = 0;
   static int    s_iTick = INTERP_TICK_MS;
   Uint64        now = SDL_GetTicks();

   if (s_qwChecked == 0 || now - s_qwChecked > 2000)      // 换屏、省电模式会变，隔两秒看一次
   {
      const SDL_DisplayMode *pMode = gpWindow ? SDL_GetCurrentDisplayMode(SDL_GetDisplayForWindow(gpWindow)) : NULL;
      float                  hz = pMode ? pMode->refresh_rate : 0.0f;
      s_qwChecked = now;
      s_iTick = (hz < 20.0f) ? INTERP_TICK_MS : (hz <= 91.0f) ? 3 : (int)(2000.0f / hz) - 3;
   }
   return s_iTick;
#else
   return INTERP_TICK_MS;
#endif
}

VOID
PAL_InterpTick(
   VOID
)
{
   Uint64 now;
   int    t;

   if (!g_fInterpActive) return;
   now = SDL_GetTicks();
   if (now - s_qwInterpTick < (Uint64)PAL_InterpTickMS()) return;
   s_qwInterpTick = now;

   //
   // 不补画到终点：下一帧上屏的就是这一帧的位置（PAL_ShowScene 先上屏上一帧位置），补到终点会和它重复一帧。
   // 逻辑帧来晚了（超过一个间隔），就停在最后补画的位置等它。
   //
   t = now > s_qwInterpStart ? (int)(now - s_qwInterpStart) : 0;
   if (t >= s_iInterpSpan)
   {
      g_fInterpActive = FALSE;
      return;
   }
   //
   // 补一帧要花的时间会拖到下一个逻辑帧，就不补了：插帧只能让画面更顺，不能让游戏变慢（慢手机上自动少补几帧）。
   //
   // 晚十毫秒以内没关系：主循环按预定时刻排下一帧，会自己追回来；太早停，每一步末尾就空一拍（2026-12-21）。
   //
   if (t + s_iInterpCost >= s_iInterpSpan + 10)
   {
      return;
   }
   PAL_InterpRender(t, s_iInterpSpan);
   t = (int)(SDL_GetTicks() - now);
   s_iInterpCost = (s_iInterpCost * 3 + t + 3) / 4;   // 最近几次补帧的平均耗时（毫秒）
}

VOID
PAL_InterpSettle(
   VOID
)
/*++
  等待结束：画布若还是补画的画面，画回真实状态（不上屏），后面的绘制都基于真实画面。
--*/
{
   if (!s_fInterpDirty) return;
   s_fInterpDirty = FALSE;
   PAL_MakeScene();
}

BOOL
PAL_CheckObstacle(
    PAL_POS         pos,
    BOOL            fCheckEventObjects,
    WORD            wSelfObject
)
{
    return PAL_CheckObstacleWithRange(pos, fCheckEventObjects, wSelfObject, FALSE);
}

BOOL
PAL_CheckObstacleWithRange(
    PAL_POS         pos,
    BOOL            fCheckEventObjects,
    WORD            wSelfObject,
    BOOL			fCheckRange
)
/*++
   Purpose:

     Check if the specified location has obstacle or not.

   Parameters:

     [IN]  pos - the position to check.

     [IN]  fCheckEventObjects - TRUE if check for event objects, FALSE if only
           check for the map.

     [IN]  wSelfObject - the event object which will be skipped.

     [IN]  fCheckRange - whether need to check range.

   Return value:

     TRUE if the location is obstacle, FALSE if not.

--*/
{
   int x, y, h, xr, yr;
   int blockX = PAL_X(gpGlobals->partyoffset)/32, blockY = PAL_Y(gpGlobals->partyoffset)/16;

   //
   // Check if the map tile at the specified position is blocking
   //
   x = PAL_X(pos) / 32;
   y = PAL_Y(pos) / 16;
   h = 0;

   //
   // Avoid walk out of range, look out of map
   //
   if( fCheckRange )
   if (x < blockX || x >= 2048/32 - blockX -1 || y < blockY || y >= 2048 - blockY -1 )
   {
      return TRUE;
   }

   xr = PAL_X(pos) % 32;
   yr = PAL_Y(pos) % 16;

   if (xr + yr * 2 >= 16)
   {
      if (xr + yr * 2 >= 48)
      {
         x++;
         y++;
      }
      else if (32 - xr + yr * 2 < 16)
      {
         x++;
      }
      else if (32 - xr + yr * 2 < 48)
      {
         h = 1;
      }
      else
      {
         y++;
      }
   }

   if (PAL_MapTileIsBlocked(x, y, h, PAL_GetCurrentMap()))
   {
      return TRUE;
   }

   if (fCheckEventObjects)
   {
      //
      // Loop through all event objects in the current scene
      //
      int i;
      for (i = gpGlobals->g.rgScene[gpGlobals->wNumScene - 1].wEventObjectIndex;
         i < gpGlobals->g.rgScene[gpGlobals->wNumScene].wEventObjectIndex; i++)
      {
         LPEVENTOBJECT p = &(gpGlobals->g.lprgEventObject[i]);
         if (i == wSelfObject - 1)
         {
            //
            // Skip myself
            //
            continue;
         }

         //
         // Is this object a blocking one?
         //
         if (p->sState >= kObjStateBlocker)
         {
            //
            // Check for collision
            //
            if (abs(p->x - PAL_X(pos)) + abs(p->y - PAL_Y(pos)) * 2 < 16)
            {
               return TRUE;
            }
         }
      }
   }

   return FALSE;
}

VOID
PAL_UpdatePartyGestures(
   BOOL             fWalking
)
/*++
   Purpose:

     Update the gestures of all the party members.

   Parameters:

     [IN]  fWalking - whether the party is walking or not.

   Return value:

     None.

--*/
{
   static int       s_iThisStepFrame = 0;
   int              iStepFrameFollower = 0, iStepFrameLeader = 0;
   int              i;

   if (fWalking)
   {
      //
      // Update the gesture for party leader
      //
      s_iThisStepFrame = (s_iThisStepFrame + 1) % 4;
      if (s_iThisStepFrame & 1)
      {
         iStepFrameLeader = (s_iThisStepFrame + 1) / 2;
         iStepFrameFollower = 3 - iStepFrameLeader;
      }
      else
      {
         iStepFrameLeader = 0;
         iStepFrameFollower = 0;
      }

      gpGlobals->rgParty[0].x = PAL_X(gpGlobals->partyoffset);
      gpGlobals->rgParty[0].y = PAL_Y(gpGlobals->partyoffset);

      if (gpGlobals->g.PlayerRoles.rgwWalkFrames[gpGlobals->rgParty[0].wPlayerRole] == 4)
      {
         gpGlobals->rgParty[0].wFrame = gpGlobals->wPartyDirection * 4 + s_iThisStepFrame;
      }
      else
      {
         gpGlobals->rgParty[0].wFrame = gpGlobals->wPartyDirection * 3 + iStepFrameLeader;
      }

      //
      // Update the gestures and positions for other party members
      //
      for (i = 1; i <= (short)gpGlobals->wMaxPartyMemberIndex; i++)
      {
         gpGlobals->rgParty[i].x = gpGlobals->rgTrail[1].x - PAL_X(gpGlobals->viewport);
         gpGlobals->rgParty[i].y = gpGlobals->rgTrail[1].y - PAL_Y(gpGlobals->viewport);

         if (i == 2)
         {
            gpGlobals->rgParty[i].x +=
               (gpGlobals->rgTrail[1].wDirection == kDirEast || gpGlobals->rgTrail[1].wDirection == kDirWest) ? -16 : 16;
            gpGlobals->rgParty[i].y += 8;
         }
         else
         {
            gpGlobals->rgParty[i].x +=
               ((gpGlobals->rgTrail[1].wDirection == kDirWest || gpGlobals->rgTrail[1].wDirection == kDirSouth) ? 16 : -16);
            gpGlobals->rgParty[i].y +=
               ((gpGlobals->rgTrail[1].wDirection == kDirWest || gpGlobals->rgTrail[1].wDirection == kDirNorth) ? 8 : -8);
         }

         //
         // Adjust the position if there is obstacle
         //
         if (PAL_CheckObstacleWithRange(PAL_XY(gpGlobals->rgParty[i].x + PAL_X(gpGlobals->viewport),
            gpGlobals->rgParty[i].y + PAL_Y(gpGlobals->viewport)), TRUE, 0, TRUE))
         {
            gpGlobals->rgParty[i].x = gpGlobals->rgTrail[1].x - PAL_X(gpGlobals->viewport);
            gpGlobals->rgParty[i].y = gpGlobals->rgTrail[1].y - PAL_Y(gpGlobals->viewport);
         }

         //
         // Update gesture for this party member
         //
         if (gpGlobals->g.PlayerRoles.rgwWalkFrames[gpGlobals->rgParty[i].wPlayerRole] == 4)
         {
            gpGlobals->rgParty[i].wFrame = gpGlobals->rgTrail[2].wDirection * 4 + s_iThisStepFrame;
         }
         else
         {
            gpGlobals->rgParty[i].wFrame = gpGlobals->rgTrail[2].wDirection * 3 + iStepFrameLeader;
         }
      }

      for (i = 1; i <= gpGlobals->nFollower; i++)
      {
         //
         // Update the position and gesture for the follower
         //
         gpGlobals->rgParty[gpGlobals->wMaxPartyMemberIndex + i].x =
            gpGlobals->rgTrail[2+i].x - PAL_X(gpGlobals->viewport);
         gpGlobals->rgParty[gpGlobals->wMaxPartyMemberIndex + i].y =
            gpGlobals->rgTrail[2+i].y - PAL_Y(gpGlobals->viewport);
         gpGlobals->rgParty[gpGlobals->wMaxPartyMemberIndex + i].wFrame =
            gpGlobals->rgTrail[2+i].wDirection * 3 + iStepFrameFollower;
      }
   }
   else
   {
      //
      // Player is not moved. Use the "standing" gesture instead of "walking" one.
      //
      i = gpGlobals->g.PlayerRoles.rgwWalkFrames[gpGlobals->rgParty[0].wPlayerRole];
      if (i == 0)
      {
         i = 3;
      }
      gpGlobals->rgParty[0].wFrame = gpGlobals->wPartyDirection * i;

      for (i = 1; i <= (short)gpGlobals->wMaxPartyMemberIndex; i++)
      {
         int f = gpGlobals->g.PlayerRoles.rgwWalkFrames[gpGlobals->rgParty[i].wPlayerRole];
         if (f == 0)
         {
            f = 3;
         }
         gpGlobals->rgParty[i].wFrame = gpGlobals->rgTrail[2].wDirection * f;
      }

      for (i = 1; i <= gpGlobals->nFollower; i++)
      {
         gpGlobals->rgParty[gpGlobals->wMaxPartyMemberIndex + i].wFrame =
            gpGlobals->rgTrail[2+i].wDirection * 3;
      }

      s_iThisStepFrame &= 2;
      s_iThisStepFrame ^= 2;
   }
}

VOID
PAL_UpdateParty(
   VOID
)
/*++
   Purpose:

     Update the location and walking gesture of all the party members.

   Parameters:

     None.

   Return value:

     None.

--*/
{
   int              xSource, ySource, xTarget, yTarget, xOffset, yOffset, i;

   //
   // Has user pressed one of the arrow keys?
   //
   if (g_InputState.dir != kDirUnknown)
   {
      xOffset = ((g_InputState.dir == kDirWest || g_InputState.dir == kDirSouth) ? -16 : 16);
      yOffset = ((g_InputState.dir == kDirWest || g_InputState.dir == kDirNorth) ? -8 : 8);

      xSource = PAL_X(gpGlobals->viewport) + PAL_X(gpGlobals->partyoffset);
      ySource = PAL_Y(gpGlobals->viewport) + PAL_Y(gpGlobals->partyoffset);

      xTarget = xSource + xOffset;
      yTarget = ySource + yOffset;

      gpGlobals->wPartyDirection = g_InputState.dir;

      //
      // Check for obstacles on the destination location
      //
      //
      // 金手指「穿墙」（2026-12-12）：不看地图阻挡和人物，只守住地图边缘（和 PAL_CheckObstacleWithRange 的边缘判定一致）
      //
      BOOL fBlocked;
      if (gCheat.fNoClip)
      {
         int bx = PAL_X(gpGlobals->partyoffset) / 32, by = PAL_Y(gpGlobals->partyoffset) / 16;
         int tx = xTarget / 32, ty = yTarget / 16;
         fBlocked = (tx < bx || tx >= 2048 / 32 - bx - 1 || ty < by || ty >= 2048 - by - 1);
      }
      else
      {
         fBlocked = PAL_CheckObstacleWithRange(PAL_XY(xTarget, yTarget), TRUE, 0, TRUE);
      }
      if (!fBlocked)
      {
         //
         // Player will actually be moved. Store trail.
         //
         for (i = 3; i >= 0; i--)
         {
            gpGlobals->rgTrail[i + 1] = gpGlobals->rgTrail[i];
         }

         gpGlobals->rgTrail[0].wDirection = g_InputState.dir;
         gpGlobals->rgTrail[0].x = xSource;
         gpGlobals->rgTrail[0].y = ySource;

         //
         // Move the viewport
         //
         gpGlobals->viewport =
            PAL_XY(PAL_X(gpGlobals->viewport) + xOffset, PAL_Y(gpGlobals->viewport) + yOffset);

         //
         // Update gestures
         //
         PAL_UpdatePartyGestures(TRUE);

         return; // don't go further
      }
   }

   PAL_UpdatePartyGestures(FALSE);
}

VOID
PAL_NPCWalkOneStep(
   WORD          wEventObjectID,
   INT           iSpeed
)
/*++
  Purpose:

    Move and animate the specified event object (NPC).

  Parameters:

    [IN]  wEventObjectID - the event object to move.

    [IN]  iSpeed - speed of the movement.

  Return value:

    None.

--*/
{
   LPEVENTOBJECT        p;

   //
   // Check for invalid parameters
   //
   if (wEventObjectID == 0 || wEventObjectID > gpGlobals->g.nEventObject)
   {
      return;
   }

   p = &(gpGlobals->g.lprgEventObject[wEventObjectID - 1]);

   //
   // Move the event object by the specified direction
   //
   p->x += ((p->wDirection == kDirWest || p->wDirection == kDirSouth) ? -2 : 2) * iSpeed;
   p->y += ((p->wDirection == kDirWest || p->wDirection == kDirNorth) ? -1 : 1) * iSpeed;

   //
   // Update the gesture
   //
   if (p->nSpriteFrames > 0)
   {
      p->wCurrentFrameNum++;
      p->wCurrentFrameNum %= (p->nSpriteFrames == 3 ? 4 : p->nSpriteFrames);
   }
   else if (p->nSpriteFramesAuto > 0)
   {
      p->wCurrentFrameNum++;
      p->wCurrentFrameNum %= p->nSpriteFramesAuto;
   }
}
