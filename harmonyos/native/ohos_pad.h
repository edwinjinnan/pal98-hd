// 鸿蒙的游戏手柄（ohos_pad.c）。
#ifndef OHOS_PAD_H
#define OHOS_PAD_H

enum
{
   kPadUp     = 1 << 0,
   kPadDown   = 1 << 1,
   kPadLeft   = 1 << 2,
   kPadRight  = 1 << 3,
   kPadA      = 1 << 4,
   kPadB      = 1 << 5,
   kPadX      = 1 << 6,
   kPadY      = 1 << 7,
   kPadL1     = 1 << 8,
   kPadR1     = 1 << 9,
   kPadL2     = 1 << 10,
   kPadR2     = 1 << 11,
   kPadStart  = 1 << 12,
   kPadSelect = 1 << 13,
   kPadL3     = 1 << 14,
};

VOID
UTIL_OHOSPadInit(
   VOID
);

Uint32
UTIL_OHOSPadRead(
   Uint32 *puPressed,
   float  *px,
   float  *py
);

#endif
