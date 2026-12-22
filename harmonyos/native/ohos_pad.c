/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// Copyright (c) 2011-2026, SDLPAL development team.
// All rights reserved.
//
// This file is part of SDLPAL.
//
// SDLPAL is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3
// as published by the Free Software Foundation.
//
// harmonyos/native/ohos_pad.c：鸿蒙的游戏手柄（2026-12-22）。
//
// SDL 的鸿蒙后端还没有手柄驱动，这里直接用系统的 Game Controller Kit（API 21 起，手机 / 平板 / PC 都有）。
// 库在运行时再找（dlopen），老系统没有它也照常能玩。系统在自己的线程里回调，这里只记当前状态，
// 引擎每次取事件时来读（input.c PAL_PadUpdate）。
//

#include "main.h"
#include "ohos_pad.h"
#include <dlfcn.h>
#include <hilog/log.h>
#include <GameControllerKit/game_pad.h>
#include <GameControllerKit/game_device.h>

#define PAD_DOMAIN 0x0098
#define PAD_TAG    "pal98hd"
#define PAD_LOG(...) OH_LOG_Print(LOG_APP, LOG_INFO, PAD_DOMAIN, PAD_TAG, __VA_ARGS__)

static SDL_AtomicInt g_iButtons;
static SDL_AtomicInt g_iKeys;         // 有的系统 / 手柄把按键当键盘事件发给界面层，从那边转过来的
static SDL_AtomicInt g_iPressed;      // 上次读过以后按下过的：按得很快、两次读之间就松开了也不会漏
static SDL_AtomicInt g_iLX, g_iLY, g_iDX, g_iDY, g_iLT, g_iRT;    // 千分之一

typedef GameController_ErrorCode (*PFN_REGBUTTON)(GamePad_ButtonInputMonitorCallback);
typedef GameController_ErrorCode (*PFN_REGAXIS)(GamePad_AxisInputMonitorCallback);
typedef GameController_ErrorCode (*PFN_REGDEVICE)(GameDevice_DeviceMonitorCallback);
typedef GameController_ErrorCode (*PFN_ACTION)(const struct GamePad_ButtonEvent *, GamePad_Button_ActionType *);
typedef GameController_ErrorCode (*PFN_AXIS)(const struct GamePad_AxisEvent *, double *);

static PFN_ACTION pfnAction;
static PFN_AXIS   pfnX, pfnY, pfnZ, pfnRZ, pfnHatX, pfnHatY, pfnBrake, pfnGas;

static void
Pad_Change(
   SDL_AtomicInt *p,
   int            bit,
   int            fDown
)
{
   int old;
   do
   {
      old = SDL_GetAtomicInt(p);
   } while (!SDL_CompareAndSwapAtomicInt(p, old, fDown ? (old | bit) : (old & ~bit)));
   if (fDown && !(old & bit) && p != &g_iPressed)
   {
      // 同一下按键系统可能两条路都报：另一条已经按着就不再算一次
      if (!(SDL_GetAtomicInt(p == &g_iKeys ? &g_iButtons : &g_iKeys) & bit)) Pad_Change(&g_iPressed, bit, 1);
   }
}

static void
Pad_Set(
   const struct GamePad_ButtonEvent *e,
   Uint32                            bit
)
{
   GamePad_Button_ActionType action = UP;
   if (pfnAction(e, &action) != GAME_CONTROLLER_SUCCESS) return;
   Pad_Change(&g_iButtons, (int)bit, action == DOWN);
}

#define PAD_BUTTON(name, bit) static void Pad_On##name(const struct GamePad_ButtonEvent *e) { Pad_Set(e, bit); }
PAD_BUTTON(ButtonA, kPadA)
PAD_BUTTON(ButtonB, kPadB)
PAD_BUTTON(ButtonX, kPadX)
PAD_BUTTON(ButtonY, kPadY)
PAD_BUTTON(LeftShoulder, kPadL1)
PAD_BUTTON(RightShoulder, kPadR1)
PAD_BUTTON(LeftTrigger, kPadL2)
PAD_BUTTON(RightTrigger, kPadR2)
PAD_BUTTON(ButtonMenu, kPadStart)
PAD_BUTTON(ButtonHome, kPadSelect)
PAD_BUTTON(LeftThumbstick, kPadL3)
PAD_BUTTON(Dpad_UpButton, kPadUp)
PAD_BUTTON(Dpad_DownButton, kPadDown)
PAD_BUTTON(Dpad_LeftButton, kPadLeft)
PAD_BUTTON(Dpad_RightButton, kPadRight)

static void
Pad_Store(
   PFN_AXIS                        pfn,
   const struct GamePad_AxisEvent *e,
   SDL_AtomicInt                  *p
)
{
   double v = 0.0;
   if (pfn != NULL && pfn(e, &v) == GAME_CONTROLLER_SUCCESS) SDL_SetAtomicInt(p, (int)(SDL_clamp(v, -1.0, 1.0) * 1000.0));
}

static void Pad_OnStick(const struct GamePad_AxisEvent *e) { Pad_Store(pfnX, e, &g_iLX); Pad_Store(pfnY, e, &g_iLY); }
static void Pad_OnHat(const struct GamePad_AxisEvent *e) { Pad_Store(pfnHatX, e, &g_iDX); Pad_Store(pfnHatY, e, &g_iDY); }
static void Pad_OnLT(const struct GamePad_AxisEvent *e) { Pad_Store(pfnBrake, e, &g_iLT); }
static void Pad_OnRT(const struct GamePad_AxisEvent *e) { Pad_Store(pfnGas, e, &g_iRT); }

static void
Pad_OnDevice(
   const struct GameDevice_DeviceEvent *e
)
{
   //
   // 接上、断开都从没按键开始：断开时按着的键不会再收到松开
   //
   SDL_SetAtomicInt(&g_iButtons, 0); SDL_SetAtomicInt(&g_iKeys, 0);
   SDL_SetAtomicInt(&g_iLX, 0); SDL_SetAtomicInt(&g_iLY, 0);
   SDL_SetAtomicInt(&g_iDX, 0); SDL_SetAtomicInt(&g_iDY, 0);
   SDL_SetAtomicInt(&g_iLT, 0); SDL_SetAtomicInt(&g_iRT, 0);
   PAD_LOG("pad: device changed");
}

__attribute__((visibility("default"))) void
UTIL_OHOSPadKey(
   int  code,
   int  fDown
)
/*++
  界面层收到的手柄按键（系统键码 2301 起；Index.ets 经 libpalinstall.so 转来，SDL 会把这些键码丢掉）。
--*/
{
   static const struct { int code; int pad; } rgKey[] =
   {
      { 2301, kPadA }, { 2302, kPadB }, { 2304, kPadX }, { 2305, kPadY }, { 2307, kPadL1 }, { 2308, kPadR1 },
      { 2309, kPadL2 }, { 2310, kPadR2 }, { 2311, kPadSelect }, { 2312, kPadStart }, { 2314, kPadL3 },
   };
   int i;
   for (i = 0; i < (int)SDL_arraysize(rgKey); i++)
   {
      if (rgKey[i].code == code) Pad_Change(&g_iKeys, rgKey[i].pad, fDown);
   }
}

VOID
UTIL_OHOSPadInit(
   VOID
)
{
   static const struct { const char *name; GamePad_ButtonInputMonitorCallback fn; } buttons[] =
   {
      { "ButtonA", Pad_OnButtonA }, { "ButtonB", Pad_OnButtonB }, { "ButtonX", Pad_OnButtonX }, { "ButtonY", Pad_OnButtonY },
      { "LeftShoulder", Pad_OnLeftShoulder }, { "RightShoulder", Pad_OnRightShoulder },
      { "LeftTrigger", Pad_OnLeftTrigger }, { "RightTrigger", Pad_OnRightTrigger },
      { "ButtonMenu", Pad_OnButtonMenu }, { "ButtonHome", Pad_OnButtonHome }, { "LeftThumbstick", Pad_OnLeftThumbstick },
      { "Dpad_UpButton", Pad_OnDpad_UpButton }, { "Dpad_DownButton", Pad_OnDpad_DownButton },
      { "Dpad_LeftButton", Pad_OnDpad_LeftButton }, { "Dpad_RightButton", Pad_OnDpad_RightButton },
   };
   static const struct { const char *name; GamePad_AxisInputMonitorCallback fn; } axes[] =
   {
      { "LeftThumbstick", Pad_OnStick }, { "Dpad", Pad_OnHat }, { "LeftTrigger", Pad_OnLT }, { "RightTrigger", Pad_OnRT },
   };
   void         *lib = dlopen("libohgame_controller.z.so", RTLD_NOW);
   PFN_REGDEVICE pfnDevice;
   char          name[96];
   int           i, n = 0;

   if (lib == NULL)
   {
      PAD_LOG("pad: no Game Controller Kit on this system");
      return;
   }
   pfnAction = (PFN_ACTION)dlsym(lib, "OH_GamePad_ButtonEvent_GetButtonAction");
   pfnX = (PFN_AXIS)dlsym(lib, "OH_GamePad_AxisEvent_GetXAxisValue");
   pfnY = (PFN_AXIS)dlsym(lib, "OH_GamePad_AxisEvent_GetYAxisValue");
   pfnHatX = (PFN_AXIS)dlsym(lib, "OH_GamePad_AxisEvent_GetHatXAxisValue");
   pfnHatY = (PFN_AXIS)dlsym(lib, "OH_GamePad_AxisEvent_GetHatYAxisValue");
   pfnBrake = (PFN_AXIS)dlsym(lib, "OH_GamePad_AxisEvent_GetBrakeAxisValue");
   pfnGas = (PFN_AXIS)dlsym(lib, "OH_GamePad_AxisEvent_GetGasAxisValue");
   if (pfnAction == NULL) return;

   pfnDevice = (PFN_REGDEVICE)dlsym(lib, "OH_GameDevice_RegisterDeviceMonitor");
   if (pfnDevice != NULL) pfnDevice(Pad_OnDevice);
   for (i = 0; i < (int)SDL_arraysize(buttons); i++)
   {
      PFN_REGBUTTON pfn;
      SDL_snprintf(name, sizeof(name), "OH_GamePad_%s_RegisterButtonInputMonitor", buttons[i].name);
      pfn = (PFN_REGBUTTON)dlsym(lib, name);
      if (pfn != NULL && pfn(buttons[i].fn) == GAME_CONTROLLER_SUCCESS) n++;
   }
   for (i = 0; i < (int)SDL_arraysize(axes); i++)
   {
      PFN_REGAXIS pfn;
      SDL_snprintf(name, sizeof(name), "OH_GamePad_%s_RegisterAxisInputMonitor", axes[i].name);
      pfn = (PFN_REGAXIS)dlsym(lib, name);
      if (pfn != NULL && pfn(axes[i].fn) == GAME_CONTROLLER_SUCCESS) n++;
   }
   PAD_LOG("pad: %{public}d of %{public}d inputs registered", n, (int)(SDL_arraysize(buttons) + SDL_arraysize(axes)));
}

Uint32
UTIL_OHOSPadRead(
   Uint32 *puPressed,
   float  *px,
   float  *py
)
/*++
  puPressed：上次读过以后按下过的键（取走就清掉）。
  现在按着的键（kPad…），左摇杆 -1..1（右、下为正）。十字键和扳机不管系统按「键」还是按「轴」报，都算成键。
--*/
{
   Uint32 b = (Uint32)(SDL_GetAtomicInt(&g_iButtons) | SDL_GetAtomicInt(&g_iKeys));
   int    dx = SDL_GetAtomicInt(&g_iDX), dy = SDL_GetAtomicInt(&g_iDY);
   if (dx < -500) b |= kPadLeft; else if (dx > 500) b |= kPadRight;
   if (dy < -500) b |= kPadUp; else if (dy > 500) b |= kPadDown;
   if (SDL_GetAtomicInt(&g_iLT) > 500) b |= kPadL2;
   if (SDL_GetAtomicInt(&g_iRT) > 500) b |= kPadR2;
   *puPressed = (Uint32)SDL_SetAtomicInt(&g_iPressed, 0);
   *px = SDL_GetAtomicInt(&g_iLX) / 1000.0f;
   *py = SDL_GetAtomicInt(&g_iLY) / 1000.0f;
   return b;
}
