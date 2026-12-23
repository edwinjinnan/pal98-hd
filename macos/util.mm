/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// Copyright (c) 2009-2011, Wei Mingzhi <whistler_wmz@users.sf.net>.
// Copyright (c) 2011-2024, SDLPAL development team.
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


#include <Foundation/Foundation.h>
#include <AppKit/AppKit.h>
#include "common.h"
#include "palcfg.h"
#include "util.h"
#include "../ios/SDLPal/SDLPal/PALImageIO.inc"      // UTIL_PlatformLoadImage

extern "C" void HD_InstallOnStartup(void);          // hdinstall.m

//
// 目录都在 ~/Library/Application Support/Pal98HD（2026-12-22）：App 本身是签名封好的，不能往里写；放别处也不会被玩家误删。
//
static NSString *SupportDir(NSString *sub)
{
    return [[NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES) objectAtIndex:0]
            stringByAppendingPathComponent:[@"Pal98HD" stringByAppendingPathComponent:sub]];
}

extern "C" LPCSTR
UTIL_BasePath(
   VOID
)
{
    static char buf[4096] = "";
    if (buf[0] == '\0')
        SDL_snprintf(buf, sizeof(buf), "%s/", [SupportDir(@"game") UTF8String]);
    return buf;
}

extern "C" LPCSTR
UTIL_SavePath(
   VOID
)
{
    static char buf[4096] = "";
    if (buf[0] == '\0')
    {
        NSString *dir = SupportDir(@"save");
        [[NSFileManager defaultManager] createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:nil];
        SDL_snprintf(buf, sizeof(buf), "%s/", [dir UTF8String]);
    }
    return buf;
}

extern "C" const char *
UTIL_HDArtPath(
   void
)
{
    static char buf[4096] = "";
    NSString *dir = SupportDir(@"hd2d");
    buf[0] = '\0';
    if ([[NSFileManager defaultManager] fileExistsAtPath:[dir stringByAppendingPathComponent:@".installed"]])
        SDL_strlcpy(buf, [dir UTF8String], sizeof(buf));
    return buf;
}

BOOL
UTIL_GetScreenSize(
                   DWORD *pdwScreenWidth,
                   DWORD *pdwScreenHeight
                   )
{
    return (pdwScreenWidth && pdwScreenHeight && *pdwScreenWidth && *pdwScreenHeight);
}

BOOL
UTIL_IsAbsolutePath(
                    LPCSTR  lpszFileName
                    )
{
    return lpszFileName && lpszFileName[0] == '/';
}

extern "C" BOOL
UTIL_SceneSize(double *pw, double *ph)
/*++
  全屏时游戏实际能用的区域：主屏幕去掉刘海那一条。窗口模式返回 FALSE（按窗口大小算）。
--*/
{
    NSScreen *s = [[NSScreen screens] firstObject];
    if (!gConfig.fFullScreen || s == nil) return FALSE;
    *pw = s.frame.size.width;
    *ph = s.frame.size.height - s.safeAreaInsets.top;
    return *pw > 0 && *ph > 0;
}

static void LogCallBack(LOGLEVEL, const char* str, const char*)
{
    NSLog(@"%s",str);
}

BOOL isUnitTesting() {
    NSDictionary *env = [NSProcessInfo processInfo].environment;
    return env[@"XCTestConfigurationFilePath"] != nil;
}

INT UTIL_Platform_Startup(
	int argc,
	char* argv[]
)
{
    if (isUnitTesting()) return -1;
    HD_InstallOnStartup();
    return 0;
}

INT
UTIL_Platform_Init(
                   int argc,
                   char* argv[]
                   )
{
    UTIL_LogAddOutputCallback(LogCallBack, PAL_DEFAULT_LOGLEVEL);
    gConfig.fLaunchSetting = FALSE;
    return 0;
}

VOID
UTIL_Platform_Quit(
                   VOID
                   )
{
}
