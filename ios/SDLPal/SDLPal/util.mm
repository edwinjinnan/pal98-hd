/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// Copyright (c) 2009-2011, Wei Mingzhi <whistler_wmz@users.sf.net>.
// Copyright (c) 2011-2024, SDLPAL development team.
// All rights reserved.
//
// This file is part of SDLPAL.
//
// SDLPAL is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3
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
#include <UIKit/UIKit.h>
#include "common.h"
#include "palcfg.h"
#include "util.h"

static char *runningPath = NULL;

LPCSTR
UTIL_BasePath(
   VOID
)
{
   static char buf[4096] = "";

   if (buf[0] == '\0')
   {
#ifdef CYDIA
      char *p = SDL_GetBasePath();
      if (p != NULL)
      {
         strcpy(buf, p);
         free(p);
      }
#else
      // 游戏文件：资源包导入后在 Application Support/game（2026-12-12 App 与资源包分开）；
      // 其次 App 包里的 game/（单文件 IPA 时期）；都没有就照旧读 Documents（手动拷数据的老装法）
      NSString *game = [[NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES) objectAtIndex:0]
                        stringByAppendingPathComponent:@"game"];
      if (![[NSFileManager defaultManager] fileExistsAtPath:[game stringByAppendingPathComponent:@"Sss.mkf"]])
         game = [[[NSBundle mainBundle] resourcePath] stringByAppendingPathComponent:@"game"];
      if ([[NSFileManager defaultManager] fileExistsAtPath:[game stringByAppendingPathComponent:@"Sss.mkf"]])
      {
         strcpy(buf, [[game stringByAppendingString:@"/"] UTF8String]);
      }
      else
      {
         NSArray *paths = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES);
         NSString *documentsDirectory = [[paths objectAtIndex:0] stringByAppendingString:@"/"];
         strcpy(buf, [documentsDirectory UTF8String]);
      }
#endif
   }

   return buf;
}

extern "C" const char *
UTIL_HDArtPath(
   void
)
/*++
  首次启动转换好的美术包目录（PALInstaller 写，完成标记 .installed）。没装好返回空串，引擎再按老位置找。
--*/
{
   static char buf[4096] = "";
   NSString *dir = [[NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES) objectAtIndex:0]
                    stringByAppendingPathComponent:@"hd2d"];
   if ([[NSFileManager defaultManager] fileExistsAtPath:[dir stringByAppendingPathComponent:@".installed"]])
      strcpy(buf, [dir UTF8String]);
   else
      buf[0] = '\0';
   return buf;
}

#include "PALImageIO.inc"      // UTIL_PlatformLoadImage

LPCSTR
UTIL_SavePath(
   VOID
)
{
   static char buf[4096] = "";

   if (buf[0] == '\0')
   {
      NSArray *paths = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES);
      NSString *documentsDirectory = [[paths objectAtIndex:0] stringByAppendingString:@"/"];
      strcpy(buf, [documentsDirectory UTF8String]);
   }

   return buf;
}

LPCSTR
UTIL_CachePath(
   VOID
)
{
   static char buf[4096] = "";

   if (buf[0] == '\0')
   {
      NSArray *paths = NSSearchPathForDirectoriesInDomains(NSCachesDirectory, NSUserDomainMask, YES);
      NSString *documentsDirectory = [[paths objectAtIndex:0] stringByAppendingString:@"/"];
      strcpy(buf, [documentsDirectory UTF8String]);
   }

   return buf;
}

BOOL
UTIL_GetScreenSize(
                   DWORD *pdwScreenWidth,
                   DWORD *pdwScreenHeight
                   )
{
    // 场景模式（2026-12-12）：游戏窗口总是铺满所在场景，大小随 iPhone Duo 折叠 / iPad 调窗口而变，没有固定的「屏幕大小」。
    // 不再读主屏幕：返回 FALSE，配置用默认窗口尺寸；SDL 在 iOS 上照样按场景大小建全屏窗口，画布按显示器比例定（video.c）
    (void)pdwScreenWidth; (void)pdwScreenHeight;
    return FALSE;
}

BOOL
UTIL_IsAbsolutePath(
                    LPCSTR  lpszFileName
                    )
{
    return FALSE;
}

INT
UTIL_Platform_Init(
                   int argc,
                   char* argv[]
                   )
{
    UTIL_LogAddOutputCallback([](LOGLEVEL, const char* str, const char*)->void {
        NSLog(@"%s",str);
    }, PAL_DEFAULT_LOGLEVEL);
    gConfig.fLaunchSetting = NO;
    runningPath = strdup(PAL_va(0,"%s/running", UTIL_CachePath()));
    FILE *fp = fopen(runningPath, "w");
    if (fp) fclose(fp);
    return 0;
}

VOID
UTIL_Platform_Quit(
                   VOID
                   )
{
    unlink(runningPath);
    free(runningPath);
}
