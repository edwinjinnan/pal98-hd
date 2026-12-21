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

#include "main.h"

VOID
PAL_GameUpdate(
   BOOL       fTrigger
)
/*++
  Purpose:

    The main game logic routine. Update the status of everything.

  Parameters:

    [IN]  fTrigger - whether to process trigger events or not.

  Return value:

    None.

--*/
{
   WORD            wEventObjectID, wDir;
   int             i;
   LPEVENTOBJECT   p;
   WORD            wResult;

   //
   // Check for trigger events
   //
   if (fTrigger)
   {
      //
      // Check if we are entering a new scene
      //
      if (gpGlobals->fEnteringScene)
      {
         //
         // Run the script for entering the scene
         //
         gpGlobals->fEnteringScene = FALSE;

         i = gpGlobals->wNumScene - 1;
         gpGlobals->g.rgScene[i].wScriptOnEnter = PAL_RunTriggerScript(gpGlobals->g.rgScene[i].wScriptOnEnter, 0xFFFF);

         if (gpGlobals->fEnteringScene)
         {
            //
            // Don't go further as we're switching to another scene
            //
            return;
         }

         PAL_ClearKeyState();
         PAL_MakeScene();
      }

      //
      // Loop through all event objects in the current scene
      //
      for (wEventObjectID = gpGlobals->g.rgScene[gpGlobals->wNumScene - 1].wEventObjectIndex + 1;
         wEventObjectID <= gpGlobals->g.rgScene[gpGlobals->wNumScene].wEventObjectIndex;
         wEventObjectID++)
      {
         p = &gpGlobals->g.lprgEventObject[wEventObjectID - 1];

         if (p->sVanishTime != 0)
         {
            //
            // Update the vanish time for all event objects
            //
            p->sVanishTime += ((p->sVanishTime < 0) ? 1 : -1);
            continue;
         }

         if (p->sState < 0)
         {
            //
            // 出了画面才复活。满屏画布：画面是整个画布（视口往左上让出安全区偏移，宽高 W x H）。
            // 原版 y 方向写成 + 320 是笔误，按画面高改正。
            //
            if (p->x < PAL_X(gpGlobals->viewport) - g_iSafeX ||
               p->x > PAL_X(gpGlobals->viewport) - g_iSafeX + g_iCanvasW ||
               p->y < PAL_Y(gpGlobals->viewport) - g_iSafeY ||
               p->y > PAL_Y(gpGlobals->viewport) - g_iSafeY + g_iCanvasH)
            {
               p->sState = abs(p->sState);
               p->wCurrentFrameNum = 0;
            }
         }
         else if (p->sState > 0 && p->wTriggerMode >= kTriggerTouchNear)
         {
            //
            // This event object can be triggered without manually exploring
            //
            if (abs(PAL_X(gpGlobals->viewport) + PAL_X(gpGlobals->partyoffset) - p->x) +
               abs(PAL_Y(gpGlobals->viewport) + PAL_Y(gpGlobals->partyoffset) - p->y) * 2 <
               (p->wTriggerMode - kTriggerTouchNear) * 32 + 16)
            {
               //
               // Player is in the trigger zone.
               //

               if (p->nSpriteFrames)
               {
                  //
                  // The sprite has multiple frames. Try to adjust the direction.
                  //
                  int                xOffset, yOffset;

                  p->wCurrentFrameNum = 0;

                  xOffset = PAL_X(gpGlobals->viewport) + PAL_X(gpGlobals->partyoffset) - p->x;
                  yOffset = PAL_Y(gpGlobals->viewport) + PAL_Y(gpGlobals->partyoffset) - p->y;

                  if (xOffset > 0)
                  {
                     p->wDirection = ((yOffset > 0) ? kDirEast : kDirNorth);
                  }
                  else
                  {
                     p->wDirection = ((yOffset > 0) ? kDirSouth : kDirWest);
                  }

                  //
                  // Redraw the scene
                  //
                  PAL_UpdatePartyGestures(FALSE);

                  PAL_MakeScene();
                  VIDEO_UpdateScreen(NULL);
               }

               //
               // Execute the script.
               //
#if defined(PAL_CLICK_MOVE) && PAL_CLICK_MOVE
               BOOL fLink = PAL_ClickMoveOnLink();
               PAL_ClickMoveCancel();       // 踩到剧情、出口、怪物：点击走路到此为止
#endif
               p->wTriggerScript = PAL_RunTriggerScript(p->wTriggerScript, wEventObjectID);
#if defined(PAL_CLICK_MOVE) && PAL_CLICK_MOVE
               if (fLink) PAL_ClickMoveResume();   // 路线里的楼梯走完了，接着往目的地走
#endif

               PAL_ClearKeyState();

               if (gpGlobals->fEnteringScene)
               {
                  //
                  // Don't go further on scene switching
                  //
                  return;
               }
            }
         }
      }
   }

   //
   // Run autoscript for each event objects
   //
   for (wEventObjectID = gpGlobals->g.rgScene[gpGlobals->wNumScene - 1].wEventObjectIndex + 1;
      wEventObjectID <= gpGlobals->g.rgScene[gpGlobals->wNumScene].wEventObjectIndex;
      wEventObjectID++)
   {
      p = &gpGlobals->g.lprgEventObject[wEventObjectID - 1];

      if (p->sState > 0 && p->sVanishTime == 0)
      {
         WORD wScriptEntry = p->wAutoScript;
         if (wScriptEntry != 0)
         {
            p->wAutoScript = PAL_RunAutoScript(wScriptEntry, wEventObjectID);
            if (gpGlobals->fEnteringScene)
            {
               //
               // Don't go further on scene switching
               //
               return;
            }
         }
      }

      //
      // Check if the player is in the way
      //
      if (fTrigger && p->sState >= kObjStateBlocker && p->wSpriteNum != 0 &&
         abs(p->x - PAL_X(gpGlobals->viewport) - PAL_X(gpGlobals->partyoffset)) +
         abs(p->y - PAL_Y(gpGlobals->viewport) - PAL_Y(gpGlobals->partyoffset)) * 2 <= 12)
      {
         //
         // Player is in the way, try to move a step
         //
         wDir = (p->wDirection + 1) % 4;
         for (i = 0; i < 4; i++)
         {
            int              x, y;
            PAL_POS          pos;

            x = PAL_X(gpGlobals->viewport) + PAL_X(gpGlobals->partyoffset);
            y = PAL_Y(gpGlobals->viewport) + PAL_Y(gpGlobals->partyoffset);

            x += ((wDir == kDirWest || wDir == kDirSouth) ? -16 : 16);
            y += ((wDir == kDirWest || wDir == kDirNorth) ? -8 : 8);

            pos = PAL_XY(x, y);

            if (!PAL_CheckObstacleWithRange(pos, TRUE, 0, TRUE))
            {
               //
               // move here
               //
               gpGlobals->viewport = PAL_XY(
                  PAL_X(pos) - PAL_X(gpGlobals->partyoffset),
                  PAL_Y(pos) - PAL_Y(gpGlobals->partyoffset));

               break;
            }

            wDir = (wDir + 1) % 4;
         }
      }
   }

   if (--gpGlobals->wChasespeedChangeCycles == 0)
   {
      gpGlobals->wChaseRange = 1;
   }

   gpGlobals->dwFrameNum++;
}

VOID
PAL_GameUseItem(
   VOID
)
/*++
  Purpose:

    Allow player use an item in the game.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   WORD         wObject;

   while (TRUE)
   {
      wObject = PAL_ItemSelectMenu(NULL, kItemFlagUsable);

      if (wObject == 0)
      {
         return;
      }

      if (!(gpGlobals->g.rgObject[wObject].item.wFlags & kItemFlagApplyToAll))
      {
         //
         // Select the player to use the item on
         //
         WORD     wPlayer = 0;

         while (TRUE)
         {
            wPlayer = PAL_ItemUseMenu(wObject);

            if (wPlayer == MENUITEM_VALUE_CANCELLED)
            {
               break;
            }

            //
            // Run the script
            //
            gpGlobals->g.rgObject[wObject].item.wScriptOnUse =
               PAL_RunTriggerScript(gpGlobals->g.rgObject[wObject].item.wScriptOnUse, wPlayer);

            //
            // Remove the item if the item is consuming and the script succeeded
            //
            if ((gpGlobals->g.rgObject[wObject].item.wFlags & kItemFlagConsuming) &&
               g_fScriptSuccess)
            {
               PAL_AddItemToInventory(wObject, -1);
            }
         }
      }
      else
      {
         //
         // Run the script
         //
         gpGlobals->g.rgObject[wObject].item.wScriptOnUse =
            PAL_RunTriggerScript(gpGlobals->g.rgObject[wObject].item.wScriptOnUse, 0xFFFF);

         //
         // Remove the item if the item is consuming and the script succeeded
         //
         if ((gpGlobals->g.rgObject[wObject].item.wFlags & kItemFlagConsuming) &&
            g_fScriptSuccess)
         {
            PAL_AddItemToInventory(wObject, -1);
         }

         return;
      }
   }
}

VOID
PAL_GameEquipItem(
   VOID
)
/*++
  Purpose:

    Allow player equip an item in the game.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   WORD      wObject;

   while (TRUE)
   {
      wObject = PAL_ItemSelectMenu(NULL, kItemFlagEquipable);

      if (wObject == 0)
      {
         return;
      }

      PAL_EquipItemMenu(wObject);
   }
}

static TRIGGERRANGE
PAL_SearchTriggerRangeAt(
   int      x,
   int      y,
   int      iDirection
)
/*++
  站在 (x, y) 朝 iDirection 调查时检查的 13 个点。
--*/
{
   int                xOffset, yOffset, i;
   TRIGGERRANGE       rgRange;

   if (iDirection == kDirNorth || iDirection == kDirEast)
   {
      xOffset = 16;
   }
   else
   {
      xOffset = -16;
   }

   if (iDirection == kDirEast || iDirection == kDirSouth)
   {
      yOffset = 8;
   }
   else
   {
      yOffset = -8;
   }

   rgRange.rgPos[0] = PAL_XY(x, y);

   for (i = 0; i < 4; i++)
   {
      rgRange.rgPos[i * 3 + 1] = PAL_XY(x + xOffset, y + yOffset);
      rgRange.rgPos[i * 3 + 2] = PAL_XY(x, y + yOffset * 2);
      rgRange.rgPos[i * 3 + 3] = PAL_XY(x + 2 * xOffset, y);
      x += xOffset;
      y += yOffset;
   }

   return rgRange;
}

TRIGGERRANGE
PAL_GetSearchTriggerRange(
   VOID
)
/*++
  Purpose:

    Calculate 13 checkpoint coordinates for manual event search.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   //
   // Use the party location and direction
   //
   return PAL_SearchTriggerRangeAt(PAL_X(gpGlobals->viewport) + PAL_X(gpGlobals->partyoffset),
      PAL_Y(gpGlobals->viewport) + PAL_Y(gpGlobals->partyoffset), gpGlobals->wPartyDirection);
}

static int
PAL_FindSearchObject(
   int      x,
   int      y,
   int      iDirection
)
/*++
  站在 (x, y) 朝 iDirection 按调查会碰到哪个事件对象（从 0 数），没有返回 -1。
--*/
{
   int                dx, dy, dh, i, k;
   LPEVENTOBJECT      p;
   TRIGGERRANGE       rgRange = PAL_SearchTriggerRangeAt(x, y, iDirection);

   for (i = 0; i < 13; i++)
   {
      //
      // Convert to map location
      //
      dh = ((PAL_X(rgRange.rgPos[i]) % 32) ? 1 : 0);
      dx = PAL_X(rgRange.rgPos[i]) / 32;
      dy = PAL_Y(rgRange.rgPos[i]) / 16;

      //
      // Loop through all event objects
      //
      for (k = gpGlobals->g.rgScene[gpGlobals->wNumScene - 1].wEventObjectIndex;
         k < gpGlobals->g.rgScene[gpGlobals->wNumScene].wEventObjectIndex; k++)
      {
         p = &(gpGlobals->g.lprgEventObject[k]);
         if (p->sState > 0 && p->wTriggerMode < kTriggerTouchNear && p->wTriggerMode * 6 - 4 > i &&
            dx == p->x / 32 && dy == p->y / 16 && dh == ((p->x % 32) ? 1 : 0))
         {
            return k;
         }
      }
   }
   return -1;
}

VOID
PAL_Search(
   VOID
)
/*++
  Purpose:

    Process searching trigger events.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   int                x, y, xOffset, yOffset, dx, dy, dh, ex, ey, eh, i, k, l;
   LPEVENTOBJECT      p;
   TRIGGERRANGE       rgRange;

   rgRange = PAL_GetSearchTriggerRange();

   for (i = 0; i < 13; i++)
   {
      //
      // Convert to map location
      //
      dh = ((PAL_X(rgRange.rgPos[i]) % 32) ? 1 : 0);
      dx = PAL_X(rgRange.rgPos[i]) / 32;
      dy = PAL_Y(rgRange.rgPos[i]) / 16;

      //
      // Loop through all event objects
      //
      for (k = gpGlobals->g.rgScene[gpGlobals->wNumScene - 1].wEventObjectIndex;
         k < gpGlobals->g.rgScene[gpGlobals->wNumScene].wEventObjectIndex; k++)
      {
         p = &(gpGlobals->g.lprgEventObject[k]);
         ex = p->x / 32;
         ey = p->y / 16;
         eh = ((p->x % 32) ? 1 : 0);

         if (p->sState <= 0 || p->wTriggerMode >= kTriggerTouchNear ||
            p->wTriggerMode * 6 - 4 <= i || dx != ex || dy != ey || dh != eh)
         {
            continue;
         }

         //
         // Adjust direction/gesture for party members and the event object
         //
         if (p->nSpriteFrames * 4 > p->wCurrentFrameNum)
         {
            p->wCurrentFrameNum = 0; // use standing gesture
            p->wDirection = (gpGlobals->wPartyDirection + 2) % 4; // face the party

            for (l = 0; l <= gpGlobals->wMaxPartyMemberIndex; l++)
            {
               //
               // All party members should face the event object
               //
               gpGlobals->rgParty[l].wFrame = gpGlobals->wPartyDirection * 3;
            }

            //
            // Redraw everything
            //
            PAL_MakeScene();
            VIDEO_UpdateScreen(NULL);
         }

         //
         // Execute the script
         //
         p->wTriggerScript = PAL_RunTriggerScript(p->wTriggerScript, k + 1);

         //
         // Clear inputs and delay for a short time
         //
         UTIL_Delay(50);
         PAL_ClearKeyState();

         return; // don't go further
      }
   }
}

#if defined(PAL_CLICK_MOVE) && PAL_CLICK_MOVE
//
// 点击走路（2026-12-21）：在地图上点一下，自动找一条绕开墙和家具的路走过去；点人物、箱子、柜子就走到够得着的
// 位置、转过去、自动调查。按住不放就一直朝光标走。走法和按方向键完全一样（每个逻辑帧替玩家按一次方向），
// 剧情触发、碰撞、队友跟随都不受影响。按键盘、打开菜单、踩到剧情，自动走就停。
//
// 队伍每步走 (±16, ±8)，所以位置都在 16 x 8 的格点上：格点 (gx, gy) = 地图坐标 (gx * 16 + 余数, gy * 8 + 余数)。
// 路上会踩到的触发区（出口、明雷怪物）绕着走，除非点的就是那里。
//
#define CM_W         128
#define CM_H         256
#define CM_NODES     (CM_W * CM_H)
#define CM_ZONE      100               // 踩进触发区多算这么多步
#define CM_LINK      60                // 走一次楼梯（踩上去自动走一段的地方）算这么多步
#define CM_BUCKETS   128               // 大于一步的最大代价
#define CM_DETOUR    12                // 点的地方走不到时：为了靠近一步（32）最多肯多走 128 / 12 步
#define CM_DETOUR_HOLD 45              // 按住走时：最多 128 / 45 步，再远就停在墙边，不往反方向绕
#define CM_INF       0x7FFFFFFF

static const int  g_cmDX[4] = { -1, -1, 1, 1 };       // kDirSouth, kDirWest, kDirNorth, kDirEast
static const int  g_cmDY[4] = { 1, -1, -1, 1 };

static struct
{
   BOOL     fSlide;                    // 这一帧的方向是撞墙后改的，画完要还原
   PALDIRECTION dirSlide;
   BOOL     fMapIdle;                  // 主循环正在等下一帧：这时点的是地图，不是菜单、对话
   BOOL     fActive, fHold, fAuto;     // fAuto：这一帧的方向是自动走按的
   float    fx, fy;                    // 按住时光标的位置（画布 0..1）
   WORD     wScene;
   int      tx, ty;                    // 目的地（地图坐标）
   int      iObject;                   // 要调查的事件对象（从 0 数），-1 = 只是走过去
   int      ox, oy;                    // 上次算路时它在哪
   int      iFace;                     // 到了以后朝哪边
   int      nPath, iStep, nFail;
   int      ex, ey;                    // 走完上一步应该在的位置
   BYTE     rgPath[CM_NODES];
   int      rgDist[CM_NODES];
   BYTE     rgFlag[CM_NODES];          // 1 = 算过能不能走，2 = 能走，4 = 触发区，8 = 楼梯，16 = 看不见的触发区（出口）
   int      rgLink[CM_NODES];          // 楼梯：踩上去会被带到哪个格点
   int      rgVia[CM_NODES];           // 从哪个楼梯格点过来的 + 1，0 = 自己走过来的
   BOOL     fLink;                     // 这段路的终点是楼梯，走完楼梯再接着走
   int      rgHead[CM_BUCKETS];
   int      rgPoolNode[CM_NODES * 4 + 4], rgPoolNext[CM_NODES * 4 + 4];
} g_CM;

static VOID
PAL_ClickMovePartyPos(
   int *px,
   int *py
)
{
   *px = PAL_X(gpGlobals->viewport) + PAL_X(gpGlobals->partyoffset);
   *py = PAL_Y(gpGlobals->viewport) + PAL_Y(gpGlobals->partyoffset);
}

VOID
PAL_ClickMoveCancel(
   VOID
)
{
   g_CM.fActive = g_CM.fHold = FALSE;
}

VOID
PAL_ClickMoveSetIdle(
   BOOL fIdle
)
{
   g_CM.fMapIdle = fIdle;
}

static BOOL
PAL_ClickMoveCanTouch(
   const EVENTOBJECT *p
)
{
   return p->sState > 0 && p->sVanishTime == 0 && p->wTriggerScript != 0 && p->wTriggerMode >= kTriggerTouchNear;
}

static BOOL
PAL_ClickMoveLinkOffset(
   const EVENTOBJECT *p,
   int               *pdx,
   int               *pdy
)
/*++
  楼梯这类触发区：脚本只是把队伍一步步挪一段（没有对话、换场景），返回总共挪多远。别的剧情返回 FALSE。
--*/
{
   int i, n;
   *pdx = *pdy = 0;
   for (i = p->wTriggerScript, n = 0; n < 200 && i < gpGlobals->g.nScriptEntry; i++, n++)
   {
      const SCRIPTENTRY *e = &gpGlobals->g.lprgScriptEntry[i];
      switch (e->wOperation)
      {
      case 0x0000:
         return *pdx != 0 || *pdy != 0;
      case 0x006E:                     // 队伍挪一步
         *pdx += (SHORT)e->rgwOperand[0];
         *pdy += (SHORT)e->rgwOperand[1];
         break;
      case 0x0005:                     // 重画
      case 0x0009:                     // 等几帧
      case 0x0015:                     // 朝向
      case 0x0047:                     // 音效
         break;
      default:
         return FALSE;
      }
   }
   return FALSE;
}

static BOOL
PAL_ClickMovePlan(
   VOID
)
/*++
  从队伍现在的位置算到目的地的路（按步数最短、尽量少拐弯）。走不到就去能走到的、离目的地最近的地方。
--*/
{
   int   x0, y0, rx, ry, start, goal = -1, best = CM_INF, nPool = 0, nLeft = 0, cost, i, k, n;
   int   iFirst = gpGlobals->g.rgScene[gpGlobals->wNumScene - 1].wEventObjectIndex;
   int   iLast = gpGlobals->g.rgScene[gpGlobals->wNumScene].wEventObjectIndex;
   int   iFace = -1;
   int   exitNode = -1, exitDist = 160, goalDist = CM_INF;
   const int detour = g_CM.fHold ? CM_DETOUR_HOLD : CM_DETOUR;

   PAL_ClickMovePartyPos(&x0, &y0);
   g_CM.nPath = g_CM.iStep = 0;
   if (x0 < 0 || y0 < 0 || x0 >= CM_W * 16 || y0 >= CM_H * 8) return FALSE;
   rx = x0 % 16;
   ry = y0 % 8;
   start = (y0 / 8) * CM_W + x0 / 16;

   memset(g_CM.rgFlag, 0, sizeof(g_CM.rgFlag));
   memset(g_CM.rgVia, 0, sizeof(g_CM.rgVia));
   g_CM.fLink = FALSE;
   for (i = iFirst; i < iLast; i++)
   {
      const EVENTOBJECT *p = &gpGlobals->g.lprgEventObject[i];
      int r, gx, gy, dx, dy;
      BOOL fLink, fExit;
      if (!PAL_ClickMoveCanTouch(p)) continue;
      fExit = (PAL_GetEventObjectSprite((WORD)i + 1) == NULL);     // 看不见的触发区：多半是出口、门口
      r = (p->wTriggerMode - kTriggerTouchNear) * 32 + 16;
      if (abs(p->x - g_CM.tx) + abs(p->y - g_CM.ty) * 2 < r + 16) continue;     // 点的就是它（出口、怪物）
      fLink = !g_CM.fHold && PAL_ClickMoveLinkOffset(p, &dx, &dy);
      for (gy = SDL_max(0, (p->y - r / 2) / 8 - 1); gy <= SDL_min(CM_H - 1, (p->y + r / 2) / 8 + 1); gy++)
      {
         for (gx = SDL_max(0, (p->x - r) / 16 - 1); gx <= SDL_min(CM_W - 1, (p->x + r) / 16 + 1); gx++)
         {
            if (abs(gx * 16 + rx - p->x) + abs(gy * 8 + ry - p->y) * 2 >= r) continue;
            if (fLink)
            {
               int lx = gx + dx / 16, ly = gy + dy / 8;
               if (lx >= 0 && ly >= 0 && lx < CM_W && ly < CM_H)
               {
                  g_CM.rgFlag[gy * CM_W + gx] |= 8;
                  g_CM.rgLink[gy * CM_W + gx] = ly * CM_W + lx;
                  continue;
               }
            }
            g_CM.rgFlag[gy * CM_W + gx] |= fExit ? (4 | 16) : 4;
         }
      }
   }

   for (i = 0; i < CM_NODES; i++) g_CM.rgDist[i] = CM_INF;
   for (i = 0; i < CM_BUCKETS; i++) g_CM.rgHead[i] = -1;
   g_CM.rgDist[start] = 0;
   g_CM.rgPoolNode[0] = start;
   g_CM.rgPoolNext[0] = -1;
   g_CM.rgHead[0] = 0;
   nPool = nLeft = 1;

   for (cost = 0; nLeft > 0 && iFace < 0; cost++)
   {
      while ((i = g_CM.rgHead[cost % CM_BUCKETS]) >= 0)
      {
         int gx, gy, x, y, d;
         g_CM.rgHead[cost % CM_BUCKETS] = g_CM.rgPoolNext[i];
         nLeft--;
         n = g_CM.rgPoolNode[i];
         if (g_CM.rgDist[n] != cost) continue;      // 后来找到过更近的走法
         gx = n % CM_W;
         gy = n / CM_W;
         x = gx * 16 + rx;
         y = gy * 8 + ry;
         d = abs(x - g_CM.tx) + abs(y - g_CM.ty) * 2;

         //
         // 要调查的东西：站在这里朝某个方向按调查，先碰到的就是它，就到这里为止
         //
         if (g_CM.iObject >= 0 && d < 224 && !(g_CM.rgFlag[n] & 8))
         {
            for (k = 0; k < 4; k++)
            {
               int dir = (gpGlobals->wPartyDirection + k) % 4;
               if (PAL_FindSearchObject(x, y, dir) == g_CM.iObject)
               {
                  iFace = dir;
                  goal = n;
                  break;
               }
            }
            if (iFace >= 0) break;
         }
         //
         // 走不到时去哪：离目的地越近越好，但不为了近一点绕一大圈；不踩别的触发区
         //
         if (!(g_CM.rgFlag[n] & 12) || n == start)
         {
            int score = d * 4 + cost * detour;
            if (score < best)
            {
               best = score;
               goalDist = d;
               if (iFace < 0) goal = n;
            }
         }
         else if ((g_CM.rgFlag[n] & 16) && d < exitDist)
         {
            exitDist = d;
            exitNode = n;
         }
         if ((g_CM.rgFlag[n] & 8) && n != start)
         {
            //
            // 踩上楼梯就由不得自己了，只能到另一头
            //
            int m = g_CM.rgLink[n], c = cost + CM_LINK;
            if (c < g_CM.rgDist[m] && nPool < CM_NODES * 4 + 4)
            {
               g_CM.rgDist[m] = c;
               g_CM.rgVia[m] = n + 1;
               g_CM.rgPoolNode[nPool] = m;
               g_CM.rgPoolNext[nPool] = g_CM.rgHead[c % CM_BUCKETS];
               g_CM.rgHead[c % CM_BUCKETS] = nPool++;
               nLeft++;
            }
            continue;
         }
         for (k = 0; k < 4; k++)
         {
            int nx = gx + g_cmDX[k], ny = gy + g_cmDY[k], m, c;
            if (nx < 0 || ny < 0 || nx >= CM_W || ny >= CM_H) continue;
            m = ny * CM_W + nx;
            if (!(g_CM.rgFlag[m] & 1))
            {
               g_CM.rgFlag[m] |= 1;
               if (gCheat.fNoClip || !PAL_CheckObstacleWithRange(PAL_XY(nx * 16 + rx, ny * 8 + ry), TRUE, 0, TRUE)) g_CM.rgFlag[m] |= 2;
            }
            if (!(g_CM.rgFlag[m] & 2)) continue;
            c = cost + 1 + ((g_CM.rgFlag[m] & 4) ? CM_ZONE : 0);
            if (c >= g_CM.rgDist[m] || nPool >= CM_NODES * 4 + 4) continue;
            g_CM.rgDist[m] = c;
            g_CM.rgVia[m] = 0;
            g_CM.rgPoolNode[nPool] = m;
            g_CM.rgPoolNext[nPool] = g_CM.rgHead[c % CM_BUCKETS];
            g_CM.rgHead[c % CM_BUCKETS] = nPool++;
            nLeft++;
         }
      }
   }

   //
   // 点在出口外面（地图边上、门里的黑处）：走不到那儿，但出口明显更近，就是要出去
   //
   if (iFace < 0 && g_CM.iObject < 0 && !g_CM.fHold && exitNode >= 0 && exitDist + 32 < goalDist) goal = exitNode;

   g_CM.iFace = iFace;
   if (goal < 0) return FALSE;

   //
   // 从终点往回找，能不拐弯就不拐弯；最后倒过来
   //
   k = -1;
   for (n = goal; n != start && g_CM.nPath < CM_NODES; )
   {
      int w = 1 + ((g_CM.rgFlag[n] & 4) ? CM_ZONE : 0), pick = -1;
      if (g_CM.rgVia[n] != 0)
      {
         //
         // 中间要走楼梯：这次只走到楼梯口，楼梯走完再算剩下的（PAL_ClickMoveResume）
         //
         n = g_CM.rgVia[n] - 1;
         g_CM.nPath = 0;
         g_CM.fLink = TRUE;
         k = -1;
         continue;
      }
      for (i = 0; i < 4; i++)
      {
         int px = n % CM_W - g_cmDX[i], py = n / CM_W - g_cmDY[i];
         if (px < 0 || py < 0 || px >= CM_W || py >= CM_H) continue;
         if ((g_CM.rgFlag[py * CM_W + px] & 8) && py * CM_W + px != start) continue;
         if (g_CM.rgDist[py * CM_W + px] == CM_INF || g_CM.rgDist[py * CM_W + px] + w != g_CM.rgDist[n]) continue;
         if (pick < 0 || i == k) pick = i;
      }
      if (pick < 0) return FALSE;
      g_CM.rgPath[g_CM.nPath++] = (BYTE)pick;
      n -= g_cmDY[pick] * CM_W + g_cmDX[pick];
      k = pick;
   }
   for (i = 0; i < g_CM.nPath / 2; i++)
   {
      BYTE t = g_CM.rgPath[i];
      g_CM.rgPath[i] = g_CM.rgPath[g_CM.nPath - 1 - i];
      g_CM.rgPath[g_CM.nPath - 1 - i] = t;
   }
   return TRUE;
}

static int
PAL_ClickMovePick(
   int   x,
   int   y
)
/*++
  地图坐标 (x, y) 处点中的事件对象（从 0 数），没有返回 -1。先看点没点在人物身上（几个叠着取最前面的），
  再看旁边有没有看不见的调查点（柜子、箱子这些画在地图里，没有自己的图）。
--*/
{
   int i, hit = -1, near = -1, dNear = 40;
   for (i = gpGlobals->g.rgScene[gpGlobals->wNumScene - 1].wEventObjectIndex;
      i < gpGlobals->g.rgScene[gpGlobals->wNumScene].wEventObjectIndex; i++)
   {
      const EVENTOBJECT *p = &gpGlobals->g.lprgEventObject[i];
      LPCSPRITE     lpSprite;
      LPCBITMAPRLE  lpFrame = NULL;

      if (p->sState <= 0 || p->sVanishTime != 0 || p->wTriggerScript == 0 || p->wTriggerMode == kTriggerNone) continue;
      lpSprite = PAL_GetEventObjectSprite((WORD)i + 1);
      if (lpSprite != NULL) lpFrame = PAL_SpriteGetFrame(lpSprite, p->wDirection * p->nSpriteFrames);
      if (lpFrame != NULL)
      {
         const int M = 4;
         int w = PAL_RLEGetWidth(lpFrame), h = PAL_RLEGetHeight(lpFrame);
         if (x >= p->x - w / 2 - M && x < p->x + w / 2 + M && y >= p->y + 7 - h - M && y < p->y + 7 + M &&
            (hit < 0 || p->y > gpGlobals->g.lprgEventObject[hit].y)) hit = i;
      }
      else if (p->wTriggerMode < kTriggerTouchNear)
      {
         int d = abs(p->x - x) + abs(p->y - y) * 2;
         if (d < dNear)
         {
            dNear = d;
            near = i;
         }
      }
   }
   return hit >= 0 ? hit : near;
}

BOOL
PAL_ClickMoveTo(
   float fx,
   float fy,
   BOOL  fHold
)
/*++
  Purpose:

    A click, or a held button, on the map.

  Parameters:

    [IN]  fx, fy - where, from 0 to 1 on the picture.

    [IN]  fHold - TRUE while the button is held.

  Return value:

    TRUE if it was taken. FALSE if the map is not what the player sees (a menu, a dialog).

--*/
{
   int x, y, px, py;

   if (!g_CM.fMapIdle || gpGlobals->fInBattle || gpGlobals->fEnteringScene) return FALSE;

   x = (int)(fx * g_iCanvasW) - g_iSafeX + PAL_X(gpGlobals->viewport);
   y = (int)(fy * g_iCanvasH) - g_iSafeY + PAL_Y(gpGlobals->viewport);
   PAL_ClickMovePartyPos(&px, &py);

   g_CM.fx = fx;
   g_CM.fy = fy;
   g_CM.wScene = gpGlobals->wNumScene;
   g_CM.tx = x;
   g_CM.ty = y;
   g_CM.iObject = -1;
   g_CM.nFail = 0;
   g_CM.ex = px;
   g_CM.ey = py;

   if (fHold)
   {
      g_CM.fHold = g_CM.fActive = TRUE;     // 每个逻辑帧按光标重新算（PAL_ClickMoveFrame）
      g_CM.nPath = g_CM.iStep = 0;
      return TRUE;
   }
   g_CM.fHold = FALSE;

   //
   // 点主角自己 = 调查面前（和按空格一样）
   //
   if (x >= px - 14 && x < px + 14 && y >= py - 48 && y < py + 6 && PAL_ClickMovePick(x, y) < 0)
   {
      g_CM.fActive = FALSE;
      g_InputState.dwKeyPress |= kKeySearch;
      return TRUE;
   }

   g_CM.iObject = PAL_ClickMovePick(x, y);
   if (g_CM.iObject >= 0)
   {
      const EVENTOBJECT *p = &gpGlobals->g.lprgEventObject[g_CM.iObject];
      g_CM.tx = g_CM.ox = p->x;
      g_CM.ty = g_CM.oy = p->y;
      if (p->wTriggerMode >= kTriggerTouchNear) g_CM.iObject = -1;     // 碰到就触发的：走过去就行
   }
   g_CM.fActive = PAL_ClickMovePlan();
   return TRUE;
}

BOOL
PAL_ClickMoveOnMap(
   VOID
)
{
   return g_CM.fMapIdle && !gpGlobals->fInBattle;
}

BOOL
PAL_ClickMoveOnLink(
   VOID
)
/*++
  自动走正好走到路线里的楼梯口。
--*/
{
   return g_CM.fActive && !g_CM.fHold && g_CM.fLink && g_CM.iStep >= g_CM.nPath;
}

VOID
PAL_ClickMoveResume(
   VOID
)
/*++
  楼梯走完，从现在的位置接着往原来的目的地走。
--*/
{
   if (gpGlobals->fEnteringScene || gpGlobals->fInBattle || gpGlobals->wNumScene != g_CM.wScene) return;
   PAL_ClickMovePartyPos(&g_CM.ex, &g_CM.ey);
   g_CM.nFail = 0;
   g_CM.fActive = PAL_ClickMovePlan();
}

VOID
PAL_ClickMoveRelease(
   VOID
)
{
   if (g_CM.fHold) PAL_ClickMoveCancel();
}

static VOID
PAL_ClickMoveSlide(
   VOID
)
/*++
  方向键、摇杆、手指拖动走路时撞了墙：地图是斜的，照着屏幕的上下左右推，常常一头顶住就不动了。
  还按着旁边的方向键，或者推的方向本来就在两个方向中间，就沿着墙往那边走一步。
  正对着人和物品推（推的就是那个斜方向）不算，免得走到跟前又滑开。
--*/
{
   int x, y, dir = (int)g_InputState.dir, alt = -1, i;

   g_CM.fSlide = FALSE;
   if (dir == kDirUnknown || gCheat.fNoClip || gpGlobals->fInBattle) return;
   PAL_ClickMovePartyPos(&x, &y);
   if (!PAL_CheckObstacleWithRange(PAL_XY(x + g_cmDX[dir] * 16, y + g_cmDY[dir] * 8), TRUE, 0, TRUE)) return;

   if (g_InputState.fSteer)
   {
      const float ax = SDL_fabsf(g_InputState.flSteerX), ay = SDL_fabsf(g_InputState.flSteerY);
      int a = -1, b = -1;
      if (ay < ax * 0.45f)            // 差不多朝左、朝右
      {
         a = (g_InputState.flSteerX > 0) ? kDirNorth : kDirWest;
         b = (g_InputState.flSteerX > 0) ? kDirEast : kDirSouth;
      }
      else if (ax < ay * 0.45f)       // 差不多朝上、朝下
      {
         a = (g_InputState.flSteerY > 0) ? kDirSouth : kDirWest;
         b = (g_InputState.flSteerY > 0) ? kDirEast : kDirNorth;
      }
      if (dir == a) alt = b;
      else if (dir == b) alt = a;
   }
   else
   {
      for (i = 1; i < 4; i += 2)      // 旁边两个方向（不是反方向）里还按着的
      {
         if (g_InputState.dwKeyOrder[(dir + i) % 4] != 0) alt = (dir + i) % 4;
      }
   }
   if (alt < 0 || PAL_CheckObstacleWithRange(PAL_XY(x + g_cmDX[alt] * 16, y + g_cmDY[alt] * 8), TRUE, 0, TRUE)) return;
   g_CM.fSlide = TRUE;
   g_CM.dirSlide = (PALDIRECTION)dir;
   g_InputState.dir = (PALDIRECTION)alt;
}

VOID
PAL_ClickMoveFrame(
   VOID
)
/*++
  每个逻辑帧开始前调用：自动走的话，替玩家按下这一步的方向。
--*/
{
   int x, y, dir;

   g_CM.fAuto = FALSE;
   if (!g_CM.fActive)
   {
      PAL_ClickMoveSlide();
      return;
   }

   PAL_ClickMovePartyPos(&x, &y);
   if (g_InputState.dir != kDirUnknown || g_InputState.dwKeyPress != 0 || gpGlobals->fEnteringScene ||
      gpGlobals->wNumScene != g_CM.wScene || (!g_CM.fHold && (x != g_CM.ex || y != g_CM.ey) && ++g_CM.nFail > 8))
   {
      PAL_ClickMoveCancel();
      return;
   }

   if (g_CM.fHold)
   {
      g_CM.tx = (int)(g_CM.fx * g_iCanvasW) - g_iSafeX + PAL_X(gpGlobals->viewport);
      g_CM.ty = (int)(g_CM.fy * g_iCanvasH) - g_iSafeY + PAL_Y(gpGlobals->viewport);
      if (abs(g_CM.tx - x) + abs(g_CM.ty - y) * 2 < 24 || !PAL_ClickMovePlan() || g_CM.nPath == 0) return;
      //
      // 光标跟着镜头走，每一帧都是新路：能先走步数最多的方向就先走它，不然会一直在走最短的那一段。
      // 换了顺序整条路也得走得通才换，不然走一步又得退回来，在拐角来回抖
      //
      {
         int  n[4] = { 0, 0, 0, 0 }, i, j, k = 0, cx = x, cy = y;
         BOOL fFree = TRUE;
         for (i = 0; i < g_CM.nPath; i++) n[g_CM.rgPath[i]]++;
         for (i = 1; i < 4; i++) if (n[i] > n[k]) k = i;
         for (i = 0; i < 4 && fFree; i++)
         {
            int dir = (k + i) % 4;
            for (j = 0; j < n[dir] && fFree; j++)
            {
               cx += g_cmDX[dir] * 16;
               cy += g_cmDY[dir] * 8;
               fFree = gCheat.fNoClip || !PAL_CheckObstacleWithRange(PAL_XY(cx, cy), TRUE, 0, TRUE);
            }
         }
         if (fFree) g_CM.rgPath[0] = (BYTE)k;
      }
   }
   else if (g_CM.iObject >= 0)
   {
      const EVENTOBJECT *p = &gpGlobals->g.lprgEventObject[g_CM.iObject];
      if (p->sState <= 0 || p->sVanishTime != 0)
      {
         PAL_ClickMoveCancel();
         return;
      }
      if (p->x != g_CM.ox || p->y != g_CM.oy || x != g_CM.ex || y != g_CM.ey)   // 它走开了，重新算
      {
         g_CM.tx = g_CM.ox = p->x;
         g_CM.ty = g_CM.oy = p->y;
         if (!PAL_ClickMovePlan())
         {
            PAL_ClickMoveCancel();
            return;
         }
      }
   }
   else if (x != g_CM.ex || y != g_CM.ey)
   {
      if (!PAL_ClickMovePlan())
      {
         PAL_ClickMoveCancel();
         return;
      }
   }

   if (g_CM.iStep >= g_CM.nPath)
   {
      if (g_CM.fLink && ++g_CM.nFail <= 8) return;       // 到楼梯口了，等这一帧的脚本带着走
      if (g_CM.iObject >= 0 && g_CM.iFace >= 0)
      {
         gpGlobals->wPartyDirection = (WORD)g_CM.iFace;
         g_InputState.dwKeyPress |= kKeySearch;
      }
      PAL_ClickMoveCancel();
      return;
   }

   dir = g_CM.rgPath[g_CM.iStep];
   if (!gCheat.fNoClip && PAL_CheckObstacleWithRange(PAL_XY(x + g_cmDX[dir] * 16, y + g_cmDY[dir] * 8), TRUE, 0, TRUE))
   {
      //
      // 有人挡住了：重新找路；一直不通就算了
      //
      if (++g_CM.nFail > 8 || !PAL_ClickMovePlan() || g_CM.nPath == 0)
      {
         PAL_ClickMoveCancel();
         return;
      }
      dir = g_CM.rgPath[0];
   }
   g_CM.iStep++;
   g_CM.ex = x + g_cmDX[dir] * 16;
   g_CM.ey = y + g_cmDY[dir] * 8;
   g_CM.fAuto = TRUE;
   g_InputState.dir = (PALDIRECTION)dir;
}

VOID
PAL_ClickMoveFrameEnd(
   VOID
)
/*++
  逻辑帧画完：松开自动走按的方向（玩家自己按着方向键的不动）。
--*/
{
   if (g_CM.fSlide)
   {
      g_CM.fSlide = FALSE;
      if (g_InputState.dir != kDirUnknown) g_InputState.dir = g_CM.dirSlide;      // 期间松开了就不还原
   }
   if (g_CM.fAuto)
   {
      g_CM.fAuto = FALSE;
      if (g_InputState.dwKeyMaxCount == 0) g_InputState.dir = kDirUnknown;
   }
}
#endif

VOID
PAL_StartFrame(
   VOID
)
/*++
  Purpose:

    Starts a video frame. Called once per video frame.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   //
   // Run the game logic of one frame
   //
   PAL_GameUpdate(TRUE);
   if (gpGlobals->fEnteringScene)
   {
      return;
   }

   //
   // Update the positions and gestures of party members
   //
   PAL_UpdateParty();

   //
   // Update the scene
   //
   PAL_ShowScene();

   if (g_InputState.dwKeyPress & kKeyMenu)
   {
      //
      // Show the in-game menu
      //
      PAL_InGameMenu();
   }
   else if (g_InputState.dwKeyPress & kKeyUseItem)
   {
      //
      // Show the use item menu
      //
      PAL_GameUseItem();
   }
   else if (g_InputState.dwKeyPress & kKeyThrowItem)
   {
      //
      // Show the equipment menu
      //
      PAL_GameEquipItem();
   }
   else if (g_InputState.dwKeyPress & kKeyForce)
   {
      //
      // Show the magic menu
      //
      PAL_InGameMagicMenu();
   }
   else if (g_InputState.dwKeyPress & kKeyStatus)
   {
      //
      // Show the player status
      //
      PAL_PlayerStatus();
   }
   else if (g_InputState.dwKeyPress & kKeySearch)
   {
      //
      // Process search events
      //
      PAL_Search();
   }
   else if (g_InputState.dwKeyPress & kKeyFlee)
   {
      //
      // Quit Game
      //
      PAL_QuitGame();
   }
}

static inline VOID
PAL_WaitForKeyInternal(
   WORD      wTimeOut,
   BOOL      fAllowAnyKey
)
/*++
  Purpose:

    Wait for any key.

  Parameters:

    [IN]  wTimeOut - the maximum time of the waiting. 0 = wait forever.

    [IN]  fAllowAnyKey - Whether any key are allowed. If no, only KeySearch and KeyMenu allowed.

  Return value:

    None.

--*/
{
   DWORD     dwTimeOut = SDL_GetTicks() + wTimeOut;

   PAL_ClearKeyState();

   while (wTimeOut == 0 || !SDL_TICKS_PASSED(SDL_GetTicks(), dwTimeOut))
   {
      UTIL_Delay(5);

      if (g_InputState.dwKeyPress && fAllowAnyKey
         || g_InputState.dwKeyPress & (kKeySearch | kKeyMenu))
      {
         break;
      }
   }
}

VOID
PAL_WaitForKey(
   WORD      wTimeOut
)
/*++
  Purpose:

    Wait for KeySearch and KeyMenu.

  Parameters:

    [IN]  wTimeOut - the maximum time of the waiting. 0 = wait forever.

  Return value:

    None.

--*/
{
   PAL_WaitForKeyInternal(wTimeOut, FALSE);
}

VOID
PAL_WaitForAnyKey(
   WORD      wTimeOut
)
/*++
  Purpose:

    Wait for any key.

  Parameters:

    [IN]  wTimeOut - the maximum time of the waiting. 0 = wait forever.

  Return value:

    None.

--*/
{
   PAL_WaitForKeyInternal(wTimeOut, TRUE);
}
