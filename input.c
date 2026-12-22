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
#include <math.h>
#if defined(PAL_OHOS_PAD) && PAL_OHOS_PAD
#include "ohos_pad.h"
#endif

volatile PALINPUTSTATE   g_InputState;
#if PAL_HAS_JOYSTICKS
static SDL_Joystick     *g_pJoy = NULL;
#endif

#if !SDL_VERSION_ATLEAST(2,0,0)
# define SDLK_KP_1     SDLK_KP1
# define SDLK_KP_2     SDLK_KP2
# define SDLK_KP_3     SDLK_KP3
# define SDLK_KP_4     SDLK_KP4
# define SDLK_KP_5     SDLK_KP5
# define SDLK_KP_6     SDLK_KP6
# define SDLK_KP_7     SDLK_KP7
# define SDLK_KP_8     SDLK_KP8
# define SDLK_KP_9     SDLK_KP9
# define SDLK_KP_0     SDLK_KP0

# define SDL_JoystickNameForIndex    SDL_JoystickName
# define SDL_GetKeyboardState        SDL_GetKeyState
# define SDL_GetScancodeFromKey(x)   (x)
#endif

BOOL                     g_fUseJoystick = TRUE;

static void _default_init_filter() {}
static int _default_input_event_filter(const SDL_Event *event, volatile PALINPUTSTATE *state) { return 0; }
static void _default_input_shutdown_filter() {}

static void (*input_init_filter)() = _default_init_filter;
static int (*input_event_filter)(const SDL_Event *, volatile PALINPUTSTATE *) = _default_input_event_filter;
static void (*input_shutdown_filter)() = _default_input_shutdown_filter;

static const int g_KeyMap[][2] = {
   { SDLK_UP,        kKeyUp },
   { SDLK_KP_8,      kKeyUp },
   { SDLK_DOWN,      kKeyDown },
   { SDLK_KP_2,      kKeyDown },
   { SDLK_LEFT,      kKeyLeft },
   { SDLK_KP_4,      kKeyLeft },
   { SDLK_RIGHT,     kKeyRight },
   { SDLK_KP_6,      kKeyRight },
   { SDLK_ESCAPE,    kKeyMenu },
   { SDLK_INSERT,    kKeyMenu },
   { SDLK_LALT,      kKeyMenu },
   { SDLK_RALT,      kKeyMenu },
   { SDLK_KP_0,      kKeyMenu },
   { SDLK_RETURN,    kKeySearch },
   { SDLK_SPACE,     kKeySearch },
   { SDLK_KP_ENTER,  kKeySearch },
   { SDLK_LCTRL,     kKeySearch },
   { SDLK_PAGEUP,    kKeyPgUp },
   { SDLK_KP_9,      kKeyPgUp },
   { SDLK_PAGEDOWN,  kKeyPgDn },
   { SDLK_KP_3,      kKeyPgDn },
   { SDLK_HOME,      kKeyHome },
   { SDLK_KP_7,      kKeyHome },
   { SDLK_END,       kKeyEnd },
   { SDLK_KP_1,      kKeyEnd },
   { SDLK_r,         kKeyRepeat },
   { SDLK_a,         kKeyAuto },
   { SDLK_d,         kKeyDefend },
   { SDLK_e,         kKeyUseItem },
   { SDLK_w,         kKeyThrowItem },
   { SDLK_q,         kKeyFlee },
   { SDLK_f,         kKeyForce },
   { SDLK_s,         kKeyStatus }
#if defined(PAL_WASD) && PAL_WASD
   ,
   { SDLK_C,         kKeyStatus },          // W / A / S / D 在战斗外是方向键，状态和装备另外给两个键
   { SDLK_V,         kKeyThrowItem }
#endif
};

#if defined(PAL_OHOS_PAD) && PAL_OHOS_PAD
//
// 手柄（2026-12-22，鸿蒙）。十字键和左摇杆并进方向键（同一套按下 / 松开 / 连按），所以系统要是把十字键同时
// 当键盘方向键发过来，也不会动两下。其余的键：
//   A = 确认 / 调查，B = 返回 / 菜单，START = 菜单，SELECT（主页键）= 状态
//   地图上：X = 使用物品，Y = 仙术，L2 = 装备，R2 = 状态；列表里：L1 / R1 = 翻页
//   战斗中：X = 重复上次，Y = 自动选招，L1 = 防御，R1 = 自动战斗，L2 = 投掷，R2 = 使用物品
//
static struct
{
   Uint32   uDown;            // 上次读到的
   int      iStick;           // 左摇杆正按着哪个方向键（kPadUp / Down / Left / Right），0 = 没推
} g_Pad;

static VOID
PAL_PadUpdate(
   VOID
)
{
   static const struct { Uint32 pad; int map, battle; } rgButton[] =
   {
      { kPadA,      kKeySearch,    kKeySearch },
      { kPadB,      kKeyMenu,      kKeyMenu },
      { kPadStart,  kKeyMenu,      kKeyMenu },
      { kPadSelect, kKeyStatus,    kKeyStatus },
      { kPadX,      kKeyUseItem,   kKeyRepeat },
      { kPadY,      kKeyForce,     kKeyForce },
      { kPadL1,     kKeyPgUp,      kKeyPgUp | kKeyDefend },
      { kPadR1,     kKeyPgDn,      kKeyPgDn | kKeyAuto },
      { kPadL2,     kKeyThrowItem, kKeyThrowItem },
      { kPadR2,     kKeyStatus,    kKeyUseItem },
   };
   static BOOL fInit = FALSE, fSteering = FALSE;
   float       x = 0.0f, y = 0.0f, len;
   Uint32      now, pressed;
   int         i;

   if (!fInit)
   {
      fInit = TRUE;
      UTIL_OHOSPadInit();
   }
   now = UTIL_OHOSPadRead(&pressed, &x, &y);
   pressed |= now & ~g_Pad.uDown;          // 扳机按轴报的没有「按下」事件
   for (i = 0; i < (int)SDL_arraysize(rgButton); i++)
   {
      if (pressed & rgButton[i].pad)
      {
         g_InputState.dwKeyPress |= (gpGlobals != NULL && gpGlobals->fInBattle) ? rgButton[i].battle : rgButton[i].map;
      }
   }
   g_Pad.uDown = now;

   //
   // 左摇杆 → 方向键。上 / 右 / 下 / 左 和键盘一致（上 = 往右上走……），斜推就是那个斜方向；
   // 分界处留 10 度余量，推在两个方向中间时不会来回跳
   //
   len = SDL_sqrtf(x * x + y * y);
   if (len < (g_Pad.iStick ? 0.30f : 0.40f))
   {
      g_Pad.iStick = 0;
   }
   else
   {
      static const int rgDir[4] = { kPadUp, kPadRight, kPadDown, kPadLeft };
      float a = SDL_atan2f(y, x) * 57.29578f + 105.0f;       // 上键的范围：-105 度 .. -15 度
      int   k;
      if (a < 0.0f) a += 360.0f;
      if (a >= 360.0f) a -= 360.0f;
      k = SDL_clamp((int)(a / 90.0f), 0, 3);
      if (g_Pad.iStick != 0 && g_Pad.iStick != rgDir[k])
      {
         float in = a - k * 90.0f;
         if (in < 10.0f && g_Pad.iStick == rgDir[(k + 3) % 4]) k = (k + 3) % 4;
         else if (in > 80.0f && g_Pad.iStick == rgDir[(k + 1) % 4]) k = (k + 1) % 4;
      }
      g_Pad.iStick = rgDir[k];
   }
   if (g_Pad.iStick != 0)
   {
      fSteering = TRUE;
      g_InputState.fSteer = TRUE;
      g_InputState.flSteerX = x;
      g_InputState.flSteerY = y;
   }
   else if (fSteering)
   {
      fSteering = FALSE;
      g_InputState.fSteer = FALSE;
   }
}

static BOOL
PAL_PadArrow(
   int   key
)
{
   Uint32 b = g_Pad.uDown | (Uint32)g_Pad.iStick;
   return ((key & kKeyUp) && (b & kPadUp)) || ((key & kKeyDown) && (b & kPadDown)) ||
      ((key & kKeyLeft) && (b & kPadLeft)) || ((key & kKeyRight) && (b & kPadRight));
}
#endif

#if PAL_HAS_JOYSTICKS
static VOID
PAL_DetectJoystick(
    VOID
)
/*++
  Purpose:

    Detect the joystick.

  Parameters:

    None.

  Return value:

    None.

--*/
{
#if SDL_VERSION_ATLEAST(3,0,0)
    int numjoysticks;
    SDL_JoystickID* joysticks = SDL_GetJoysticks(&numjoysticks);
    if (numjoysticks > 0 && g_fUseJoystick)
    {
        int i;
        for (i = 0; i < numjoysticks; i++)
        {
            SDL_JoystickID instance_id = joysticks[i];
            if (PAL_IS_VALID_JOYSTICK(SDL_GetJoystickNameForID(instance_id)))
            {
                g_pJoy = SDL_OpenJoystick(instance_id);
                break;
            }
        }
        UTIL_LogOutput(LOGLEVEL_DEBUG, "PAL_DetectJoystick: %d joysticks found; choose %s\n", numjoysticks, SDL_GetJoystickName(g_pJoy));
        UTIL_LogOutput(LOGLEVEL_DEBUG, "This joystick has %d axes, %d hats, %d balls, and %d buttons\n",
            SDL_GetNumJoystickAxes(g_pJoy), SDL_GetNumJoystickHats(g_pJoy),
            SDL_GetNumJoystickBalls(g_pJoy), SDL_GetNumJoystickButtons(g_pJoy));
    }
#else
    if (SDL_NumJoysticks() > 0 && g_fUseJoystick)
    {
        int i;
        for (i = 0; i < SDL_NumJoysticks(); i++)
        {
            if (PAL_IS_VALID_JOYSTICK(SDL_JoystickNameForIndex(i)))
            {
                g_pJoy = SDL_JoystickOpen(i);
                break;
            }
        }

        if (g_pJoy != NULL)
        {
            //
            //! CANNOT BE DISABLED OR HOTPLUG STOPS WORK
            //
            SDL_JoystickEventState(SDL_ENABLE);
        }
    }
#endif
    else
    {
        g_pJoy = NULL;
    }
}
#endif

static INT
PAL_GetCurrDirection(
   VOID
)
/*++
  Purpose:

    Get the current walking direction.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   INT i, iCurrDir = kDirSouth;

   for (i = 1; i < sizeof(g_InputState.dwKeyOrder) / sizeof(g_InputState.dwKeyOrder[0]); i++)
      if (g_InputState.dwKeyOrder[iCurrDir] < g_InputState.dwKeyOrder[i]) iCurrDir = i;

   if (!g_InputState.dwKeyOrder[iCurrDir]) iCurrDir = kDirUnknown;

   return iCurrDir;
}

static VOID
PAL_KeyDown(
   INT         key,
   BOOL        fRepeat
)
/*++
  Purpose:

    Called when user pressed a key.

  Parameters:

    [IN]  key - keycode of the pressed key.

  Return value:

    None.

--*/
{
   INT iCurrDir = kDirUnknown;

   if (!fRepeat)
   {
      if (key & kKeyDown)
      {
         iCurrDir = kDirSouth;
      }
      else if (key & kKeyLeft)
      {
         iCurrDir = kDirWest;
      }
      else if (key & kKeyUp)
      {
         iCurrDir = kDirNorth;
      }
      else if (key & kKeyRight)
      {
         iCurrDir = kDirEast;
      }

      if (iCurrDir != kDirUnknown)
      {
         g_InputState.dwKeyMaxCount++;
         g_InputState.dwKeyOrder[iCurrDir] = g_InputState.dwKeyMaxCount;
         g_InputState.dir = PAL_GetCurrDirection();
      }
   }

   g_InputState.dwKeyPress |= key;
}

static VOID
PAL_KeyUp(
   INT         key
)
/*++
  Purpose:

    Called when user released a key.

  Parameters:

    [IN]  key - keycode of the released key.

  Return value:

    None.

--*/
{
   INT iCurrDir = kDirUnknown;

   if (key & kKeyDown)
   {
      iCurrDir = kDirSouth;
   }
   else if (key & kKeyLeft)
   {
      iCurrDir = kDirWest;
   }
   else if (key & kKeyUp)
   {
      iCurrDir = kDirNorth;
   }
   else if (key & kKeyRight)
   {
      iCurrDir = kDirEast;
   }

   if (iCurrDir != kDirUnknown)
   {
      g_InputState.dwKeyOrder[iCurrDir] = 0;
      iCurrDir = PAL_GetCurrDirection();
      g_InputState.dwKeyMaxCount = (iCurrDir == kDirUnknown) ? 0 : g_InputState.dwKeyOrder[iCurrDir];
      g_InputState.dir = iCurrDir;
   }
}

static VOID
PAL_UpdateKeyboardState(
   VOID
)
/*++
  Purpose:

    Poll & update keyboard state.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   static DWORD   rgdwKeyLastTime[sizeof(g_KeyMap) / sizeof(g_KeyMap[0])] = {0};
   static int     rgiKeyPressed[sizeof(g_KeyMap) / sizeof(g_KeyMap[0])] = {0};    // 按下时当成了哪个键
   LPCBYTE        keyState = (LPCBYTE)SDL_GetKeyboardState(NULL);
   int            i;
   DWORD          dwCurrentTime = SDL_GetTicks();
#if SDL_VERSION_ATLEAST(3,0,0)
   SDL_Keymod     mod;
#endif

   for (i = 0; i < sizeof(g_KeyMap) / sizeof(g_KeyMap[0]); i++)
   {
#if SDL_VERSION_ATLEAST(3,0,0)
      BOOL fDown = keyState[SDL_GetScancodeFromKey(g_KeyMap[i][0], &mod)];
#if defined(PAL_OHOS_PAD) && PAL_OHOS_PAD
      if (g_KeyMap[i][0] == SDLK_UP || g_KeyMap[i][0] == SDLK_DOWN || g_KeyMap[i][0] == SDLK_LEFT || g_KeyMap[i][0] == SDLK_RIGHT)
      {
         fDown = fDown || PAL_PadArrow(g_KeyMap[i][1]);
      }
#endif
      if (fDown)
#else
      if (keyState[SDL_GetScancodeFromKey(g_KeyMap[i][0])])
#endif
      {
         if (dwCurrentTime > rgdwKeyLastTime[i])
         {
            if (rgdwKeyLastTime[i] == 0)
            {
               rgiKeyPressed[i] = g_KeyMap[i][1];
#if defined(PAL_WASD) && PAL_WASD
               if (gpGlobals != NULL && !gpGlobals->fInBattle)
               {
                  switch (g_KeyMap[i][0])
                  {
                  case SDLK_w: rgiKeyPressed[i] = kKeyUp; break;
                  case SDLK_a: rgiKeyPressed[i] = kKeyLeft; break;
                  case SDLK_s: rgiKeyPressed[i] = kKeyDown; break;
                  case SDLK_d: rgiKeyPressed[i] = kKeyRight; break;
                  }
               }
#endif
            }
            PAL_KeyDown(rgiKeyPressed[i], (rgdwKeyLastTime[i] != 0));
#if defined(PAL_ARROW_REPEAT) && PAL_ARROW_REPEAT
            if (rgiKeyPressed[i] & (kKeyUp | kKeyDown | kKeyLeft | kKeyRight | kKeyPgUp | kKeyPgDn))
            {
               rgdwKeyLastTime[i] = dwCurrentTime + (rgdwKeyLastTime[i] == 0 ? 400 : 120);      // 长列表按住就一直翻
            }
            else
#endif
            if (gConfig.fEnableKeyRepeat)
            {
               rgdwKeyLastTime[i] = dwCurrentTime + (rgdwKeyLastTime[i] == 0 ? 200 : 75);
            }
            else
            {
               rgdwKeyLastTime[i] = 0xFFFFFFFF;
            }
         }
      }
      else
      {
         if (rgdwKeyLastTime[i] != 0)
         {
            PAL_KeyUp(rgiKeyPressed[i]);
            rgdwKeyLastTime[i] = 0;
         }
      }
   }
}

static VOID
PAL_KeyboardEventFilter(
#if SDL_VERSION_ATLEAST(3,0,0)
   const SDL_Event       *lpEvent3
#else
   const SDL_Event       *lpEvent
#endif
)
/*++
  Purpose:

    Handle keyboard events.

  Parameters:

    [IN]  lpEvent - pointer to the event.

  Return value:

    None.

--*/
{
#if SDL_VERSION_ATLEAST(3,0,0)
   typedef struct {
       SDL_Keycode sym;
       Uint16 mod;
   }FAKE_KEYSYM;
   typedef struct {
       FAKE_KEYSYM keysym;
   }FAKE_KEY;
   typedef struct {
       Uint32 type;
       FAKE_KEY key;
   }Fake_Event;
   Fake_Event event = { lpEvent3->type, {lpEvent3->key.key, lpEvent3->key.mod} };
   Fake_Event *lpEvent = &event;
#endif
   if (lpEvent->type == SDL_KEYDOWN)
   {
      //
      // Pressed a key
      //
      if (lpEvent->key.keysym.mod & KMOD_ALT)
      {
         if (lpEvent->key.keysym.sym == SDLK_RETURN)
         {
            //
            // Pressed Alt+Enter (toggle fullscreen)...
            //
            VIDEO_ToggleFullscreen();
            return;
         }
         else if (lpEvent->key.keysym.sym == SDLK_F4)
         {
            //
            // Pressed Alt+F4 (Exit program)...
            //
            PAL_Shutdown(0);
         }
      }
      else if (lpEvent->key.keysym.sym == SDLK_p)
      {
         VIDEO_SaveScreenshot();
      }
#if !defined(PAL_NO_CRT_KEY) || !PAL_NO_CRT_KEY
      else if (lpEvent->key.keysym.sym == SDLK_C && VIDEO_HD_Available())
      {
         //
         // C：开关复古 CRT 滤镜
         //
         VIDEO_HD_SetCRT(!VIDEO_HD_CRT());
      }
#endif
      else if (lpEvent->key.keysym.sym == SDLK_TAB && VIDEO_HD_Available())
      {
         //
         // Tab：局内切换高清 / 原版画面
         //
         VIDEO_HD_SetShown(!VIDEO_HD_Shown());
      }
#if PAL_HAS_GLSL
      else if (lpEvent->key.keysym.sym == SDLK_z)
      {
         Filter_StepParamSlot(1);
      }
      else if (lpEvent->key.keysym.sym == SDLK_x)
      {
         Filter_StepParamSlot(-1);
      }
      else if (lpEvent->key.keysym.sym == SDLK_COMMA)
      {
         Filter_StepCurrentParam(1);
      }
      else if (lpEvent->key.keysym.sym == SDLK_PERIOD)
      {
         Filter_StepCurrentParam(-1);
      }
#endif
   }
}

static VOID
PAL_MouseEventFilter(
   const SDL_Event *lpEvent
)
/*++
  Purpose:

    Handle mouse events.

  Parameters:

    [IN]  lpEvent - pointer to the event.

  Return value:

    None.

--*/
{
#if PAL_HAS_MOUSE
   static short hitTest = 0; // Double click detect;   
   const SDL_VideoInfo *vi;

   double       screenWidth, gridWidth;
   double       screenHeight, gridHeight;
   double       mx, my;
   double       thumbx;
   double       thumby;
   INT          gridIndex;
   BOOL         isLeftMouseDBClick = FALSE;
   BOOL         isLeftMouseClick = FALSE;
   BOOL         isRightMouseClick = FALSE;
   static INT   lastReleaseButtonTime, lastPressButtonTime, betweenTime;
   static INT   lastPressx = 0;
   static INT   lastPressy = 0;
   static INT   lastReleasex = 0;
   static INT   lastReleasey = 0;

   if (lpEvent->type!= SDL_MOUSEBUTTONDOWN && lpEvent->type != SDL_MOUSEBUTTONUP)
      return;
#if PAL_HAS_TOUCH && SDL_VERSION_ATLEAST(3,0,0)
   //
   // SDL3 默认把触摸同时合成成鼠标事件；触屏由 PAL_ModernTouch 处理，合成的鼠标点击（九宫格方向 / 清方向）要忽略，
   // 否则会把拖动行走设好的方向清掉
   //
   if (lpEvent->button.which == SDL_TOUCH_MOUSEID)
      return;
#endif

   vi = SDL_GetVideoInfo();
   screenWidth = vi->current_w;
   screenHeight = vi->current_h;
   gridWidth = screenWidth / 3;
   gridHeight = screenHeight / 3;
   mx = lpEvent->button.x;
   my = lpEvent->button.y;
   thumbx = ceil(mx / gridWidth);
   thumby = floor(my / gridHeight);
   gridIndex = thumbx + thumby * 3 - 1;
   
   switch (lpEvent->type)
   {
   case SDL_MOUSEBUTTONDOWN:
      lastPressButtonTime = SDL_GetTicks();
      lastPressx = lpEvent->button.x;
      lastPressy = lpEvent->button.y;
      switch (gridIndex)
      {
      case 2:
         g_InputState.prevdir = g_InputState.dir;
         g_InputState.dir = kDirNorth;
         break;
      case 6:
         g_InputState.prevdir = g_InputState.dir;
         g_InputState.dir = kDirSouth;
         break;
      case 0:
         g_InputState.prevdir = g_InputState.dir;
         g_InputState.dir = kDirWest;
         break;
      case 8:
         g_InputState.prevdir = g_InputState.dir;
         g_InputState.dir = kDirEast;
         break;
      case 1:
        //g_InputState.prevdir = g_InputState.dir;
        //g_InputState.dir = kDirNorth;
         g_InputState.dwKeyPress |= kKeyUp;
         break;
      case 7:
        //g_InputState.prevdir = g_InputState.dir;
        //g_InputState.dir = kDirSouth; 
         g_InputState.dwKeyPress |= kKeyDown;
         break;
      case 3:
        //g_InputState.prevdir = g_InputState.dir;
        //g_InputState.dir = kDirWest;
        g_InputState.dwKeyPress |= kKeyLeft;
         break;
      case 5:
         //g_InputState.prevdir = g_InputState.dir;
         //g_InputState.dir = kDirEast;
         g_InputState.dwKeyPress |= kKeyRight;
         break;
      }
      break;
   case SDL_MOUSEBUTTONUP:
      lastReleaseButtonTime = SDL_GetTicks();
      lastReleasex = lpEvent->button.x;
      lastReleasey = lpEvent->button.y;
      hitTest ++;
      if (abs(lastPressx - lastReleasex) < 25 &&
                     abs(lastPressy - lastReleasey) < 25)
      {
        betweenTime = lastReleaseButtonTime - lastPressButtonTime;
        if (betweenTime >500)
        {
           isRightMouseClick = TRUE;
        }
        else if (betweenTime >=0)
        {
           if((betweenTime < 100) && (hitTest >= 2))
           {
              isLeftMouseClick = TRUE;
                hitTest = 0;  
           }
           else
           {  
              isLeftMouseClick = TRUE;
              if(betweenTime > 100)
              {
                 hitTest = 0;
              }
              
           }
        }
      }
      switch (gridIndex)
      {
      case 2:
        if( isLeftMouseDBClick )
       {
          AUDIO_IncreaseVolume();
          break;
       }
      case 6:
      case 0:
        if( isLeftMouseDBClick )
       {
          AUDIO_DecreaseVolume();
          break;
       }
      case 7:
         if (isRightMouseClick) //repeat attack
         {
            g_InputState.dwKeyPress |= kKeyRepeat;
            break;
         }
      case 8:
         g_InputState.dir = kDirUnknown;
         g_InputState.prevdir = kDirUnknown;
         break;
      case 1:
        if( isRightMouseClick )
       {
          g_InputState.dwKeyPress |= kKeyForce;
       }
        break;
      case 3:
        if( isRightMouseClick )
       {
          g_InputState.dwKeyPress |= kKeyAuto;
       }
        break;
      case 5:
        if( isRightMouseClick )
       {
          g_InputState.dwKeyPress |= kKeyDefend;
       }
       break;
      case 4:
      if (isRightMouseClick) // menu
      {
         g_InputState.dwKeyPress |= kKeyMenu;
      }
      else if (isLeftMouseClick) // search
      {
         g_InputState.dwKeyPress |= kKeySearch;
      }
      
        break;
      }
      break;
   }
#endif
}

static VOID
PAL_JoystickEventFilter(
   const SDL_Event       *lpEvent
)
/*++
  Purpose:

    Handle joystick events.

  Parameters:

    [IN]  lpEvent - pointer to the event.

  Return value:

    None.

--*/
{
#if PAL_HAS_JOYSTICKS
   switch (lpEvent->type)
   {
#if SDL_VERSION_ATLEAST(2,0,0)
   case SDL_JOYDEVICEADDED:
   case SDL_JOYDEVICEREMOVED:
       PAL_DetectJoystick();
       break;
#endif
   case SDL_JOYAXISMOTION:
      //
      // Moved an axis on joystick
      //
      g_InputState.joystickNeedUpdate = TRUE;
      switch (lpEvent->jaxis.axis)
      {
      case 0:
         //
         // X axis
         //
         if (lpEvent->jaxis.value > 3200)
         {
            g_InputState.axisX = 1;
         }
         else if (lpEvent->jaxis.value < -3200)
         {
            g_InputState.axisX = -1;
         }
         else
         {
            g_InputState.axisX = 0;
         }
         break;

      case 1:
         //
         // Y axis
         //
         if (lpEvent->jaxis.value > 3200)
         {
            g_InputState.axisY = 1;
         }
         else if (lpEvent->jaxis.value < -3200)
         {
            g_InputState.axisY = -1;
         }
         else
         {
            g_InputState.axisY = 0;
         }
         break;
      }
      break;

   case SDL_JOYHATMOTION:
   {
       static int lastKeyMask = 0;
       int newKeyMask = 0;

       switch (lpEvent->jhat.value)
       {
       case SDL_HAT_LEFT:       newKeyMask = kKeyLeft; break;
       case SDL_HAT_LEFTUP:     newKeyMask = kKeyLeft | kKeyUp; break;
       case SDL_HAT_UP:         newKeyMask = kKeyUp; break;
       case SDL_HAT_RIGHTUP:    newKeyMask = kKeyRight | kKeyUp; break;
       case SDL_HAT_RIGHT:      newKeyMask = kKeyRight; break;
       case SDL_HAT_RIGHTDOWN:  newKeyMask = kKeyRight | kKeyDown; break;
       case SDL_HAT_DOWN:       newKeyMask = kKeyDown; break;
       case SDL_HAT_LEFTDOWN:   newKeyMask = kKeyLeft | kKeyDown; break;
       case SDL_HAT_CENTERED:   newKeyMask = 0; break;
       }

       int releaseMask = lastKeyMask & ~newKeyMask;
       int pressMask = newKeyMask & ~lastKeyMask;

       static const int keys[] = { kKeyUp, kKeyDown, kKeyLeft, kKeyRight };
       for (int i = 0; i < 4; i++) {
           if (releaseMask & keys[i]) PAL_KeyUp(keys[i]);
           if (pressMask & keys[i])   PAL_KeyDown(keys[i], FALSE);
       }

       lastKeyMask = newKeyMask;

       g_InputState.prevdir = g_InputState.dir;
       break;
   }

   case SDL_JOYBUTTONDOWN:
      //
      // Pressed the joystick button
      //
      switch (lpEvent->jbutton.button & 1)
      {
      case 0:
         g_InputState.dwKeyPress |= kKeyMenu;
         break;

      case 1:
         g_InputState.dwKeyPress |= kKeySearch;
         break;
      }
      break;
   }
#endif
}

#if PAL_HAS_JOYSTICKS

static VOID
PAL_UpdateJoyStickState(
VOID
)
/*++
 Purpose:
 
 Poll & update joystick state.
 
 Parameters:
 
 None.
 
 Return value:
 
 None.
 
 --*/
{
   static PALDIRECTION lastAxisDir = kDirUnknown;
   int newDir = kDirUnknown;

   static const int dirToKey[] = {
      [kDirEast] = kKeyRight,
      [kDirWest] = kKeyLeft,
      [kDirSouth] = kKeyDown,
      [kDirNorth] = kKeyUp
   };

   if( g_InputState.axisX == 1 && g_InputState.axisY >= 0 )
   {
      newDir = kDirEast;
   }
   else if( g_InputState.axisX == -1 && g_InputState.axisY <= 0 )
   {
      newDir = kDirWest;
   }
   else if( g_InputState.axisY == 1 && g_InputState.axisX <= 0 )
   {
      newDir = kDirSouth;
   }
   else if( g_InputState.axisY == -1 && g_InputState.axisX >= 0 )
   {
      newDir = kDirNorth;
   }

   if (newDir != lastAxisDir) {
      if (lastAxisDir != kDirUnknown) {
         g_InputState.dwKeyPress &= ~dirToKey[lastAxisDir];
      }
      if (newDir != kDirUnknown) {
         g_InputState.dwKeyPress |= dirToKey[newDir];
      }
      g_InputState.prevdir = g_InputState.dir;
      g_InputState.dir = newDir;
      lastAxisDir = newDir;
   }
   // Uncomment to enable joystick hold-to-scroll in menus.
   //else if (newDir != kDirUnknown) {
   //   g_InputState.dwKeyPress |= dirToKey[newDir];
   //}
}

#endif

#if PAL_HAS_TOUCH

#define  TOUCH_NONE    0
#define  TOUCH_UP      1
#define  TOUCH_DOWN    2
#define  TOUCH_LEFT    3
#define  TOUCH_RIGHT   4
#define  TOUCH_BUTTON1 5
#define  TOUCH_BUTTON2 6
#define  TOUCH_BUTTON3 7
#define  TOUCH_BUTTON4 8

static float gfTouchXMin = 0.0f;
static float gfTouchXMax = 1.0f;
static float gfTouchYMin = 0.0f;
static float gfTouchYMax = 1.0f;

static SDL_TouchID gFinger1 = -1, gFinger2 = -1;
static DWORD g_dwFinger1Time = 0, g_dwFinger2Time = 0;
static int g_iPrevTouch1 = TOUCH_NONE;
static int g_iPrevTouch2 = TOUCH_NONE;

VOID
PAL_SetTouchBounds(
   DWORD dwScreenWidth,
   DWORD dwScreenHeight,
   SDL_Rect renderRect
)
{
   gfTouchXMin = (float)renderRect.x / dwScreenWidth;
   gfTouchXMax = (float)(renderRect.x + renderRect.w) / dwScreenWidth;
   gfTouchYMin = (float)renderRect.y / dwScreenHeight;
   gfTouchYMax = (float)(renderRect.y + renderRect.h) / dwScreenHeight;
}

static int
PAL_GetTouchArea(
   float X,
   float Y
)
{
   if (X < gfTouchXMin || X > gfTouchXMax || Y < 0.5f || Y > gfTouchYMax)
   {
      //
      // Upper area or cropped area
      //
      return TOUCH_NONE;
   }
   else
   {
      X = (X - gfTouchXMin) / (gfTouchXMax - gfTouchXMin);
	  Y = (Y - gfTouchYMin) / (gfTouchYMax - gfTouchYMin);
   }

   if (X < 1.0f / 3)
   {
      if (Y - 0.5f < (1.0f / 6 - fabsf(X - 1.0f / 3 / 2)) * (0.5f / (1.0f / 3)))
      {
         return TOUCH_UP;
      }
      else if (Y - 0.75f > fabsf(X - 1.0f / 3 / 2) * (0.5f / (1.0f / 3)))
      {
         return TOUCH_DOWN;
      }
      else if (X < 1.0f / 3 / 2 && fabsf(Y - 0.75f) < 0.25f - X * (0.5f / (1.0f / 3)))
      {
         return TOUCH_LEFT;
      }
      else
      {
         return TOUCH_RIGHT;
      }
   }
   else if (X > 1.0f - 1.0f / 3)
   {
      if (X < 1.0f - (1.0f / 3 / 2))
      {
         if (Y < 0.75f)
         {
            return TOUCH_BUTTON1;
         }
         else
         {
            return TOUCH_BUTTON3;
         }
      }
      else
      {
         if (Y < 0.75f)
         {
            return TOUCH_BUTTON2;
         }
         else
         {
            return TOUCH_BUTTON4;
         }
      }
   }
   else 
   {
      return TOUCH_NONE;
   }
}

static VOID
PAL_SetTouchAction(
   int area
)
{
   switch (area)
   {
   case TOUCH_UP:
      g_InputState.dir = kDirNorth;
      g_InputState.dwKeyPress |= kKeyUp;
      break;

   case TOUCH_DOWN:
      g_InputState.dir = kDirSouth;
      g_InputState.dwKeyPress |= kKeyDown;
      break;

   case TOUCH_LEFT:
      g_InputState.dir = kDirWest;
      g_InputState.dwKeyPress |= kKeyLeft;
      break;

   case TOUCH_RIGHT:
      g_InputState.dir = kDirEast;
      g_InputState.dwKeyPress |= kKeyRight;
      break;

   case TOUCH_BUTTON1:
      g_InputState.dwKeyPress |= kKeyForce;
      break;

   case TOUCH_BUTTON2:
      g_InputState.dwKeyPress |= kKeyMenu;
      break;

   case TOUCH_BUTTON3:
      if (gpGlobals->fInBattle)
      {
         g_InputState.dwKeyPress |= kKeyRepeat;
      }
      else
      {
         g_InputState.dwKeyPress |= kKeyUseItem;
      }
      break;

   case TOUCH_BUTTON4:
      g_InputState.dwKeyPress |= kKeySearch;
      break;
   }
}

static VOID
PAL_UnsetTouchAction(
  int area
)
{
   switch (area)
   {
   case TOUCH_UP:
   case TOUCH_DOWN:
   case TOUCH_LEFT:
   case TOUCH_RIGHT:
      g_InputState.dir = kDirUnknown;
      break;
   }
}

static VOID
PAL_TouchRepeatCheck(
   VOID
)
{
   if (!gConfig.fEnableKeyRepeat)
   {
      return;
   }
   if (gFinger1 != -1 && SDL_GetTicks() > g_dwFinger1Time)
   {
      PAL_UnsetTouchAction(g_iPrevTouch1);
      PAL_SetTouchAction(g_iPrevTouch1);
      g_dwFinger1Time = SDL_GetTicks() + 120;
   }

   if (gFinger2 != -1 && SDL_GetTicks() > g_dwFinger2Time)
   {
      PAL_UnsetTouchAction(g_iPrevTouch2);
      PAL_SetTouchAction(g_iPrevTouch2);
      g_dwFinger2Time = SDL_GetTicks() + 120;
   }
}

#endif

#if PAL_HAS_TOUCH && SDL_VERSION_ATLEAST(3,0,0)
//
// 原生触屏（2026-12-11，替代老的「屏幕分区 = 虚拟方向键 + 四个按钮」）：
//   - 按住拖动：从按下点到手指的方向 → 行走方向（按等距斜角分四象限：右上 = 北、右下 = 东、左下 = 南、左上 = 西），
//     松手停；同一次拖动每走过一段距离再按屏幕轴向发一次上 / 下 / 左 / 右键（菜单里滑动换选项）。
//     行走只看 dir、菜单只看按键，所以两样同时给，不用分场合。
//   - 轻点（没怎么动、不到 0.4 秒）：确认 / 调查 / 对话下一句（kKeySearch）。
//   - 点右上角菜单钮：菜单 / 返回（kKeyMenu）。
//     2026-12-12 去掉「两指轻点 = 菜单」：手掌 / 另一只手轻擦屏幕再正常点一下就会弹菜单（用户真机反馈误触）。
//     第二根手指仍会让这次点按不算轻点、也不算拖动，避免误触发确认。
//   - 现代列表（道具、仙术）和战斗指令：点到哪一项就直接选中并确认（见 PAL_TouchHitTest）。
// 坐标是窗口归一化 0..1；画面铺满窗口，按窗口高度量距离。
//
#define MT_DEAD      0.035f     // 判为拖动的最小距离（窗口高度的比例）
#define MT_STEP      0.07f      // 菜单里每滑这么远发一次方向键
#define MT_TAP_MS    400
#define MT_MENU_X    0.90f      // 右上角菜单钮范围
#define MT_MENU_Y    0.16f

static struct
{
   SDL_FingerID   id, id2;
   float          x0, y0, sx, sy, x, y;
   Uint64         t0;
   BOOL           fDrag, fTwo, fMenuBtn;
} g_MT = { 0, 0 };

extern SDL_Window *gpWindow;

static float
PAL_MTAspect(
   VOID
)
{
   int w = 16, h = 10;
   if (gpWindow) SDL_GetWindowSize(gpWindow, &w, &h);
   return (h > 0) ? (float)w / h : 1.6f;
}

//
// 窗口归一化坐标 → 画面（视口）归一化坐标。画面铺满窗口时两者一样；窗口比例刚变、画布还没换时
// 画面四周有黑边，菜单钮和列表项都画在画面里，判定要跟着画面走。
//
static VOID
PAL_MTToView(
   float  x,
   float  y,
   float *px,
   float *py
)
{
   float w = gfTouchXMax - gfTouchXMin, h = gfTouchYMax - gfTouchYMin;
   *px = (w > 0.01f) ? (x - gfTouchXMin) / w : x;
   *py = (h > 0.01f) ? (y - gfTouchYMin) / h : y;
}

static BOOL
PAL_MTOnMenuButton(
   float  vx,
   float  vy,
   float  slack
)
{
   // 按钮大小按画面高度算：画面越方，占的宽度比例越大（VIDEO_MakeTouchMenuButton，左缘在离右边 0.135 倍高处）
   float a = (float)g_iCanvasW / g_iCanvasH;
   return vx > SDL_min(MT_MENU_X, 1.0f - 0.16f / a) - slack && vy < MT_MENU_Y + slack;
}

static VOID
PAL_ModernTouch(
   const SDL_Event *e
)
{
   float a = PAL_MTAspect(), vx, vy;
   PAL_MTToView(e->tfinger.x, e->tfinger.y, &vx, &vy);
   switch (e->type)
   {
   case SDL_EVENT_FINGER_DOWN:
#if defined(PAL_OHOS_MOUSE) && PAL_OHOS_MOUSE
      UTIL_OHOSNoteTouch();      // 鸿蒙 PC：摸到触摸屏就显示菜单钮
#endif
      if (g_MT.id == 0)
      {
         g_MT.id = e->tfinger.fingerID;
         g_MT.x0 = g_MT.sx = g_MT.x = e->tfinger.x;
         g_MT.y0 = g_MT.sy = g_MT.y = e->tfinger.y;
         g_MT.t0 = SDL_GetTicks();
         g_MT.fDrag = g_MT.fTwo = FALSE;
         g_MT.fMenuBtn = PAL_MTOnMenuButton(vx, vy, 0.0f);
      }
      else if (g_MT.id2 == 0 && !g_MT.fDrag)
      {
         g_MT.id2 = e->tfinger.fingerID;
         g_MT.fTwo = TRUE;
      }
      break;

   case SDL_EVENT_FINGER_MOTION:
      if (e->tfinger.fingerID == g_MT.id && !g_MT.fMenuBtn)
      {
         float dx = (e->tfinger.x - g_MT.x0) * a, dy = e->tfinger.y - g_MT.y0;
         g_MT.x = e->tfinger.x;
         g_MT.y = e->tfinger.y;
         if (!g_MT.fDrag && dx * dx + dy * dy > MT_DEAD * MT_DEAD && !g_MT.fTwo)
         {
            g_MT.fDrag = TRUE;
         }
         if (g_MT.fDrag)
         {
            float sdx = (e->tfinger.x - g_MT.sx) * a, sdy = e->tfinger.y - g_MT.sy;
            // 行走方向：按斜角四象限
            if (dx * dx + dy * dy > MT_DEAD * MT_DEAD)
            {
               g_InputState.dir = (dx >= 0) ? ((dy < 0) ? kDirNorth : kDirEast) : ((dy < 0) ? kDirWest : kDirSouth);
#if defined(PAL_CLICK_MOVE) && PAL_CLICK_MOVE
               g_InputState.fSteer = TRUE;
               g_InputState.flSteerX = dx;
               g_InputState.flSteerY = dy;
#endif
            }
            // 菜单：按轴向，每滑一段发一次键
            if (sdx * sdx + sdy * sdy > MT_STEP * MT_STEP)
            {
               if (SDL_fabsf(sdy) >= SDL_fabsf(sdx))
                  g_InputState.dwKeyPress |= (sdy < 0) ? kKeyUp : kKeyDown;
               else
                  g_InputState.dwKeyPress |= (sdx < 0) ? kKeyLeft : kKeyRight;
               g_MT.sx = e->tfinger.x;
               g_MT.sy = e->tfinger.y;
            }
         }
      }
      break;

   case SDL_EVENT_FINGER_UP:
   case SDL_EVENT_FINGER_CANCELED:
      if (e->tfinger.fingerID == g_MT.id2)
      {
         g_MT.id2 = 0;
         break;
      }
      if (e->tfinger.fingerID != g_MT.id) break;
      if (e->type == SDL_EVENT_FINGER_UP)
      {
         if (g_MT.fMenuBtn && !g_MT.fTwo && PAL_MTOnMenuButton(vx, vy, 0.04f))
         {
            g_InputState.dwKeyPress |= kKeyMenu;
         }
         else if (!g_MT.fTwo && !g_MT.fDrag && SDL_GetTicks() - g_MT.t0 < MT_TAP_MS)
         {
            if (!PAL_TouchHitTest(vx, vy)
#if defined(PAL_CLICK_MOVE) && PAL_CLICK_MOVE
               && !PAL_ClickMoveTo(vx, vy, FALSE)
#endif
               )
            {
               g_InputState.dwKeyPress |= kKeySearch;
            }
         }
      }
      g_InputState.dir = kDirUnknown;
#if defined(PAL_CLICK_MOVE) && PAL_CLICK_MOVE
      g_InputState.fSteer = FALSE;
#endif
      g_MT.id = 0;
      g_MT.fDrag = g_MT.fTwo = g_MT.fMenuBtn = FALSE;
      break;
   }
}
#endif

static VOID
PAL_TouchEventFilter(
#if SDL_VERSION_ATLEAST(3,0,0)
   const SDL_Event       *lpEvent3
#else
   const SDL_Event       *lpEvent
#endif
)
/*++
  Purpose:

    Handle touch events.

  Parameters:

    [IN]  lpEvent - pointer to the event.

  Return value:

    None.

--*/
{
#if PAL_HAS_TOUCH
#if SDL_VERSION_ATLEAST(3,0,0)
   typedef struct {
       float x,y;
       Uint64 fingerId;
   }FAKE_TFINGER;
   typedef struct {
       Uint32 type;
       FAKE_TFINGER tfinger;
   }Fake_Event;
   Fake_Event event = { lpEvent3->type, {lpEvent3->tfinger.x, lpEvent3->tfinger.y, lpEvent3->tfinger.fingerID} };
   Fake_Event *lpEvent = &event;
   PAL_ModernTouch(lpEvent3);
   return;
#endif
   switch (lpEvent->type)
   {
   case SDL_FINGERDOWN:
     if (gFinger1 == -1)
     {
        int area = PAL_GetTouchArea(lpEvent->tfinger.x, lpEvent->tfinger.y);
        gFinger1 = lpEvent->tfinger.fingerId;
        g_iPrevTouch1 = area;
        PAL_SetTouchAction(area);
        g_dwFinger1Time = SDL_GetTicks() + 500;
     }
     else if (gFinger2 == -1)
     {
        int area = PAL_GetTouchArea(lpEvent->tfinger.x, lpEvent->tfinger.y);
        gFinger2 = lpEvent->tfinger.fingerId;
        g_iPrevTouch2 = area;
        PAL_SetTouchAction(area);
        g_dwFinger2Time = SDL_GetTicks() + 500;
     }
     break;

   case SDL_FINGERUP:
     if (lpEvent->tfinger.fingerId == gFinger1)
     {
        PAL_UnsetTouchAction(g_iPrevTouch1);
        gFinger1 = -1;
        g_iPrevTouch1 = TOUCH_NONE;
     }
     else if (lpEvent->tfinger.fingerId == gFinger2)
     {
        PAL_UnsetTouchAction(g_iPrevTouch2);
        gFinger2 = -1;
        g_iPrevTouch2 = TOUCH_NONE;
     }
     break;

   case SDL_FINGERMOTION:
      if (lpEvent->tfinger.fingerId == gFinger1)
      {
         int area = PAL_GetTouchArea(lpEvent->tfinger.x, lpEvent->tfinger.y);
         if (g_iPrevTouch1 != area && area != TOUCH_NONE)
         {
            PAL_UnsetTouchAction(g_iPrevTouch1);
            g_iPrevTouch1 = area;
            PAL_SetTouchAction(area);
            g_dwFinger1Time = SDL_GetTicks() + 500;
         }
      }
      else if (lpEvent->tfinger.fingerId == gFinger2)
      {
         int area = PAL_GetTouchArea(lpEvent->tfinger.x, lpEvent->tfinger.y);
         if (g_iPrevTouch2 != area && area != TOUCH_NONE)
         {
            PAL_UnsetTouchAction(g_iPrevTouch2);
            g_iPrevTouch2 = area;
            PAL_SetTouchAction(area);
            g_dwFinger2Time = SDL_GetTicks() + 500;
         }
      }
      break;
   }
#endif
}

#if SDL_VERSION_ATLEAST(2,0,0)
static VOID
PAL_SetAppInBackground(
   BOOL                   fBackground
)
{
   g_bRenderPaused = fBackground;
   g_bAppInBackground = fBackground;

   if (!fBackground)
   {
      VIDEO_UpdateScreen(NULL);
   }
}
#endif

#if SDL_VERSION_ATLEAST(3,0,0)
static bool SDLCALL
PAL_AppEventWatch(
   void                  *lpUserData,
   SDL_Event             *lpEvent
)
/*++
  Purpose:

    SDL 3 never queues the events about going to the background and coming back. They
    only reach event watchers, during the call that notices them. On iOS and Android
    that is SDL_PumpEvents() on the thread running the game, as with any queued event.

  Parameters:

    [IN]  lpUserData - not used.

    [IN]  lpEvent - pointer to the event.

  Return value:

    Always true; the return value of an event watcher is ignored.

--*/
{
   if (lpEvent->type == SDL_EVENT_WILL_ENTER_BACKGROUND)
   {
      PAL_SetAppInBackground(TRUE);
   }
   else if (lpEvent->type == SDL_EVENT_DID_ENTER_FOREGROUND)
   {
      PAL_SetAppInBackground(FALSE);
   }
   return true;
}
#endif

#if defined(PAL_OHOS_MOUSE) && PAL_OHOS_MOUSE && SDL_VERSION_ATLEAST(3,0,0)
//
// 鸿蒙 PC（2in1）的鼠标（2026-12-13）。原版九宫格鼠标在高清满屏画布上对不上，所以单独处理：
//   - 在地图上左键点一下：自动寻路走过去；点人物 / 物品就走到跟前调查；点主角自己 = 调查面前（play.c PAL_ClickMove）。
//   - 其它地方左键轻点（没怎么动、不到 0.25 秒）：和触屏轻点一样——点到现代列表 / 战斗指令就直接选中确认（PAL_TouchHitTest），
//     否则 = 确认 / 调查 / 下一句。
//   - 按住左键：朝光标走，会绕开障碍，松开停。
//   - 移到菜单、列表、敌人上：跟着高亮，不用先按方向键。菜单开着时点空白处不算确认。
//   - 右键 / 侧键「后退」：菜单 / 返回。滚轮：上 / 下（菜单换项；地图上不管，免得打断自动走）。
// 触屏合成出来的鼠标事件（which == SDL_TOUCH_MOUSEID）不处理，由 PAL_ModernTouch 管。
//
#define OM_HOLD_MS   250

static struct
{
   BOOL     fDown, fWalk;
   float    x0, y0;
   Uint64   t0;
} g_OM;

static VOID
PAL_OHOSMouseDir(
   float nx,
   float ny
)
{
   float vx, vy;
   PAL_MTToView(nx, ny, &vx, &vy);
   PAL_ClickMoveTo(vx, vy, TRUE);
}

static VOID
PAL_OHOSMouseEventFilter(
   const SDL_Event *e
)
{
   int w = 1, h = 1;
   float nx, ny;
   if (gpWindow) SDL_GetWindowSize(gpWindow, &w, &h);
   if (w <= 0 || h <= 0) return;
   switch (e->type)
   {
   case SDL_EVENT_MOUSE_BUTTON_DOWN:
      if (e->button.which == SDL_TOUCH_MOUSEID) return;
      nx = e->button.x / w; ny = e->button.y / h;
      if (e->button.button == SDL_BUTTON_LEFT)
      {
         g_OM.fDown = TRUE;
         g_OM.fWalk = FALSE;
         g_OM.x0 = nx; g_OM.y0 = ny;
         g_OM.t0 = SDL_GetTicks();
      }
      else if (e->button.button == SDL_BUTTON_RIGHT || e->button.button == SDL_BUTTON_X1)
      {
         g_InputState.dwKeyPress |= kKeyMenu;
      }
      break;

   case SDL_EVENT_MOUSE_MOTION:
      if (e->motion.which == SDL_TOUCH_MOUSEID) return;
      nx = e->motion.x / w; ny = e->motion.y / h;
      if (!g_OM.fDown)
      {
         float vx, vy;
         PAL_MTToView(nx, ny, &vx, &vy);
         PAL_TouchHover(vx, vy);
         return;
      }
      if (!g_OM.fWalk)
      {
         float dx = (nx - g_OM.x0) * PAL_MTAspect(), dy = ny - g_OM.y0;
         if (dx * dx + dy * dy > MT_DEAD * MT_DEAD) g_OM.fWalk = TRUE;
      }
      if (g_OM.fWalk) PAL_OHOSMouseDir(nx, ny);
      break;

   case SDL_EVENT_MOUSE_BUTTON_UP:
      if (e->button.which == SDL_TOUCH_MOUSEID || e->button.button != SDL_BUTTON_LEFT || !g_OM.fDown) return;
      nx = e->button.x / w; ny = e->button.y / h;
      if (!g_OM.fWalk && SDL_GetTicks() - g_OM.t0 < OM_HOLD_MS)
      {
         float vx, vy;
         PAL_MTToView(nx, ny, &vx, &vy);
         if (UTIL_OHOSTouchUI() && PAL_MTOnMenuButton(vx, vy, 0.0f))
            g_InputState.dwKeyPress |= kKeyMenu;
         else if (!PAL_TouchHitTest(vx, vy) && !PAL_ClickMoveTo(vx, vy, FALSE) && !PAL_TouchTargetsShown())
            g_InputState.dwKeyPress |= kKeySearch;
      }
      if (g_OM.fWalk || SDL_GetTicks() - g_OM.t0 >= OM_HOLD_MS) PAL_ClickMoveRelease();
      g_OM.fDown = g_OM.fWalk = FALSE;
      break;

   case SDL_EVENT_MOUSE_WHEEL:
      if (e->wheel.which == SDL_TOUCH_MOUSEID || PAL_ClickMoveOnMap()) return;
      if (e->wheel.y > 0) g_InputState.dwKeyPress |= kKeyUp;
      else if (e->wheel.y < 0) g_InputState.dwKeyPress |= kKeyDown;
      break;
   }
}

VOID
PAL_OHOSMouseTick(
   VOID
)
{
   //
   // 按住不动超过 0.25 秒也算「走」：朝光标走（光标位置每帧取一次）
   //
   if (g_OM.fDown && !g_OM.fWalk && SDL_GetTicks() - g_OM.t0 >= OM_HOLD_MS)
   {
      float mx, my;
      int w = 1, h = 1;
      SDL_GetMouseState(&mx, &my);
      if (gpWindow) SDL_GetWindowSize(gpWindow, &w, &h);
      if (w > 0 && h > 0) PAL_OHOSMouseDir(mx / w, my / h);
   }
}
#endif

static int SDLCALL
PAL_EventFilter(
   const SDL_Event       *lpEvent
)

/*++
  Purpose:

    SDL event filter function. A filter to process all events.

  Parameters:

    [IN]  lpEvent - pointer to the event.

  Return value:

    1 = the event will be added to the internal queue.
    0 = the event will be dropped from the queue.

--*/
{
   switch (lpEvent->type)
   {
#if SDL_VERSION_ATLEAST(2,0,0)
# if SDL_VERSION_ATLEAST(3,0,0)
   case SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED:
       VIDEO_Resize(lpEvent->window.data1, lpEvent->window.data2);
       break;
#else
   case SDL_WINDOWEVENT:
      if (lpEvent->window.event == SDL_WINDOWEVENT_SIZE_CHANGED)
      {
         //
         // resized the window
         //
         VIDEO_Resize(lpEvent->window.data1, lpEvent->window.data2);
      }
      break;

   case SDL_APP_WILLENTERBACKGROUND:
      PAL_SetAppInBackground(TRUE);
      break;

   case SDL_APP_DIDENTERFOREGROUND:
      PAL_SetAppInBackground(FALSE);
      break;
#endif
#else
   case SDL_VIDEORESIZE:
      //
      // resized the window
      //
      VIDEO_Resize(lpEvent->resize.w, lpEvent->resize.h);
      break;
#endif

   case SDL_QUIT:
      //
      // clicked on the close button of the window. Quit immediately.
      //
      PAL_Shutdown(0);
   }

   PAL_KeyboardEventFilter(lpEvent);
   PAL_MouseEventFilter(lpEvent);
#if defined(PAL_OHOS_MOUSE) && PAL_OHOS_MOUSE && SDL_VERSION_ATLEAST(3,0,0)
   PAL_OHOSMouseEventFilter(lpEvent);
#endif
   PAL_JoystickEventFilter(lpEvent);
   PAL_TouchEventFilter(lpEvent);

   //
   // All events are handled here; don't put anything to the internal queue
   //
   return 0;
}

VOID
PAL_ClearKeyState(
   VOID
)
/*++
  Purpose:

    Clear the record of pressed keys.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   g_InputState.dwKeyPress = 0;
}

VOID
PAL_InitInput(
   VOID
)
/*++
  Purpose:

    Initialize the input subsystem.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   memset((void *)&g_InputState, 0, sizeof(g_InputState));
   g_InputState.dir = kDirUnknown;
   g_InputState.prevdir = kDirUnknown;

   //
   // Check for joystick
   // MUST FOR PLATFORMS THAT DOES NOT SUPPORT JOYSTICKS HOTPLUG
   //
#if PAL_HAS_JOYSTICKS
   PAL_DetectJoystick();
#endif

   input_init_filter();

#if SDL_VERSION_ATLEAST(3,0,0)
   SDL_AddEventWatch(PAL_AppEventWatch, NULL);
#endif
}

VOID
PAL_ShutdownInput(
   VOID
)
/*++
  Purpose:

    Shutdown the input subsystem.

  Parameters:

    None.

  Return value:

    None.

--*/
{
#if SDL_VERSION_ATLEAST(3,0,0)
   SDL_RemoveEventWatch(PAL_AppEventWatch, NULL);
#endif

#if PAL_HAS_JOYSTICKS
   if (g_pJoy != NULL)
   {
      SDL_JoystickClose(g_pJoy);
      g_pJoy = NULL;
   }
#endif
   input_shutdown_filter();
}

static int
PAL_PollEvent(
   SDL_Event *event
)
/*++
  Purpose:

    Poll and process one event.

  Parameters:

    [OUT] event - Events polled from SDL.

  Return value:

    Return value of PAL_PollEvent.

--*/
{
   SDL_Event evt;

   int ret = SDL_PollEvent(&evt);
   if (ret != 0 && !input_event_filter(&evt, &g_InputState))
   {
      PAL_EventFilter(&evt);
   }

   if (event != NULL)
   {
      *event = evt;
   }

   return ret;
}

VOID
PAL_ProcessEvent(
   VOID
)
/*++
  Purpose:

    Process all events.

  Parameters:

    None.

  Return value:

    None.

--*/
{
#if PAL_HAS_JOYSTICKS
   g_InputState.joystickNeedUpdate = FALSE;
#endif
   while (PAL_PollEvent(NULL));

   //
   // The game waits here while it is in the background, without drawing anything. That also
   // keeps work for the GPU from piling up, as none of it can be submitted from there.
   //
   while (g_bAppInBackground)
   {
      SDL_Delay(50);
      while (PAL_PollEvent(NULL));
   }

#if defined(PAL_OHOS_PAD) && PAL_OHOS_PAD
   PAL_PadUpdate();
#endif
   PAL_UpdateKeyboardState();
#if PAL_HAS_JOYSTICKS
   if(g_InputState.joystickNeedUpdate)
      PAL_UpdateJoyStickState();
#endif
#if PAL_HAS_TOUCH
   PAL_TouchRepeatCheck();
#endif
#if defined(PAL_OHOS_MOUSE) && PAL_OHOS_MOUSE && SDL_VERSION_ATLEAST(3,0,0)
   PAL_OHOSMouseTick();
#endif

   PAL_AutoTick();
   VIDEO_PumpShake();
}

VOID
PAL_RegisterInputFilter(
   void (*init_filter)(),
   int (*event_filter)(const SDL_Event *, volatile PALINPUTSTATE *),
   void (*shutdown_filter)()
)
/*++
  Purpose:

    Register caller-defined input event filter.

  Parameters:

    [IN] init_filter - Filter that will be called inside PAL_InitInput
	[IN] event_filter - Filter that will be called inside PAL_PollEvent, 
	                    return non-zero value from this filter disables
						further internal event processing.
	[IN] shutdown_filter - Filter that will be called inside PAL_ShutdownInput

	Passing NULL to either parameter means the caller does not provide such filter.

  Return value:

    None.

--*/
{
	if (init_filter)
		input_init_filter = init_filter;
	if (event_filter)
		input_event_filter = event_filter;
	if (shutdown_filter)
		input_shutdown_filter = shutdown_filter;
}
