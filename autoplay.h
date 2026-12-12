/* autoplay.h: 无人值守跑游戏（见 autoplay.c 顶部说明）。 */
#ifndef AUTOPLAY_H
#define AUTOPLAY_H

#include "common.h"

PAL_C_LINKAGE_BEGIN

BOOL PAL_AutoSkipIntro(VOID);
INT  PAL_AutoSlot(VOID);
VOID PAL_AutoTick(VOID);
INT  PAL_AutoTakeBattle(VOID);

PAL_C_LINKAGE_END

#endif
