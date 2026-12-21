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
PAL_GameMain(
   VOID
)
/*++
  Purpose:

    The game entry routine.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   DWORD       dwTime;

   //
   // Show the opening menu.
   //
   INT         iAutoSlot = PAL_AutoSlot();

   gpGlobals->bCurrentSaveSlot = (BYTE)(iAutoSlot >= 0 ? iAutoSlot : PAL_OpeningMenu());
   gpGlobals->fInMainGame = TRUE;

   //
   // Initialize game data and set the flags to load the game resources.
   //
   PAL_ReloadInNextTick(gpGlobals->bCurrentSaveSlot);

   //
   // Run the main game loop.
   //
   dwTime = SDL_GetTicks();
   while (TRUE)
   {
      //
      // Load the game resources if needed.
      //
      PAL_LoadResources();

      //
      // Clear the input state of previous frame.
      //
      PAL_ClearKeyState();

      //
      // Wait for the time of one frame. Accept input here.
      //
#if defined(PAL_CLICK_MOVE) && PAL_CLICK_MOVE
      PAL_ClickMoveSetIdle(TRUE);
      PAL_DelayUntil(dwTime);
      PAL_ClickMoveSetIdle(FALSE);
#else
      PAL_DelayUntil(dwTime);
#endif

      //
      // Set the time of the next frame.
      //
      dwTime = UTIL_NextFrameTime(dwTime, FRAME_TIME);

      //
      // 折叠屏展开 / 合上、分屏、拖窗口：这里没有别的画布大小的表面，可以换画布
      //
      if (VIDEO_RefitCanvas(FALSE))
      {
         PAL_MakeScene();
         VIDEO_UpdateScreen(NULL);
      }

      //
      // Run the main frame routine.
      //
#if defined(PAL_CLICK_MOVE) && PAL_CLICK_MOVE
      PAL_ClickMoveFrame();
      PAL_StartFrame();
      PAL_ClickMoveFrameEnd();
#else
      PAL_StartFrame();
#endif

      {
         INT iTeam = PAL_AutoTakeBattle();
         if (iTeam >= 0) PAL_StartBattle((WORD)iTeam, FALSE);
      }
   }
}
