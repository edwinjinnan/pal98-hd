/* uibattle_modern.h：现代风格战斗面板（见 uibattle_modern.c 顶部说明）。 */
#ifndef UIBATTLE_MODERN_H
#define UIBATTLE_MODERN_H

#include "common.h"

PAL_C_LINKAGE_BEGIN

typedef enum tagMODERNROW
{
   kModernRowAttack = 0,
   kModernRowMagic,
   kModernRowCoop,
   kModernRowItem,
   kModernRowDefend,
   kModernRowFlee,
   kModernRowMisc,
   kModernRowCount
} MODERNROW;

BOOL   PAL_ModernUI(VOID);
INT    PAL_ModernBattleMenu(const BOOL rgfValid[kModernRowCount], BOOL fShowCoop, BOOL fInput);
VOID   PAL_ModernPlayerCard(int iIndex, int nPlayers, WORD wPlayerRole);
VOID   PAL_ModernBox(int x, int y, int w, int h);
VOID   PAL_ModernInkBoxAdd(int x, int y, int w, int h);
VOID   PAL_ModernInkBoxRemove(int x, int y, int w, int h);
VOID   PAL_ModernInkBoxClear(VOID);
BOOL   PAL_ModernInkText(int x, int y, BYTE *pbColor, BOOL *pfShadow);
VOID   PAL_ModernGridMenu(LPCWSTR lpszTitle, LPCWSTR lpszInfo, LPCWSTR *rgName, const BYTE *rgState,
                          const int *rgAmount, int n, int iSel, int nCols, LPCBITMAPRLE lpPicture,
                          LPCWSTR *rgDesc, int nDesc);
VOID   PAL_ModernDialogStart(int iFace, BYTE bLoc);
VOID   PAL_ModernDialogTitle(LPCWSTR lpszTitle);
VOID   PAL_ModernDialogNewLine(VOID);
VOID   PAL_ModernDialogPutChar(WCHAR c, BYTE bColor);
VOID   PAL_ModernDialogDraw(int iArrow);
VOID   PAL_ModernDialogPage(VOID);
VOID   PAL_ModernDialogEnd(VOID);
INT    PAL_ModernListTakeTouch(VOID);
VOID   PAL_ModernList(int x, int yBottom, int w, LPCWSTR *rgText, const BOOL *rgfValid, int n, int iSel, BOOL fCursor);
LPBYTE PAL_ModernIconRLE(int iIcon);
LPBYTE PAL_ModernDigitRLE(int d);

PAL_C_LINKAGE_END

// 触屏点选（uibattle_modern.c）
VOID   PAL_TouchTargetsClear(VOID);
VOID   PAL_TouchTargetPick(int i);
BOOL   PAL_TouchTargetTake(int *pi);
VOID   PAL_TouchTargetAdd(int x, int y, int w, int h, VOID (*fn)(int), int arg);
BOOL   PAL_TouchHitTest(float nx, float ny);
VOID   PAL_TouchHover(float nx, float ny);      // 鼠标移过：指到哪项就高亮哪项，不确认
BOOL   PAL_TouchTargetsShown(VOID);
DWORD  PAL_TouchKey(VOID);                      // 点选回调的结果当哪个键：点 = 确认，鼠标移过 = 不按键
VOID   PAL_ModernGridMenuSetTouch(VOID (*fn)(int), int base);

#endif
