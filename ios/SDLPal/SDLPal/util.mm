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

#import <ImageIO/ImageIO.h>

extern "C" SDL_Surface *
UTIL_PlatformLoadImage(
   const char *path
)
/*++
  用系统 ImageIO 解码（WebP / AVIF / HEIC / JPEG / PNG），返回 RGBA32（非预乘）。失败返回 NULL。
--*/
{
   @autoreleasepool
   {
      NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path]];
      CGImageSourceRef src = CGImageSourceCreateWithURL((__bridge CFURLRef)url, NULL);
      if (src == NULL) return NULL;
      CGImageRef img = CGImageSourceCreateImageAtIndex(src, 0, NULL);
      CFRelease(src);
      if (img == NULL) return NULL;
      int w = (int)CGImageGetWidth(img), h = (int)CGImageGetHeight(img);
      SDL_Surface *s = SDL_CreateSurface(w, h, SDL_PIXELFORMAT_RGBA32);
      if (s == NULL) { CGImageRelease(img); return NULL; }
      CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
      CGContextRef ctx = CGBitmapContextCreate(s->pixels, w, h, 8, s->pitch, cs,
                                               kCGImageAlphaPremultipliedLast | kCGBitmapByteOrder32Big);
      CGColorSpaceRelease(cs);
      if (ctx == NULL) { CGImageRelease(img); SDL_DestroySurface(s); return NULL; }
      CGContextSetBlendMode(ctx, kCGBlendModeCopy);
      CGContextDrawImage(ctx, CGRectMake(0, 0, w, h), img);
      CGContextRelease(ctx);
      CGImageRelease(img);
      // CoreGraphics 只给预乘透明度：还原成直通（引擎和 stb_image 读 PNG 的结果一致）
      for (int y = 0; y < h; y++)
      {
         Uint8 *p = (Uint8 *)s->pixels + y * s->pitch;
         for (int x = 0; x < w; x++, p += 4)
         {
            if (p[3] != 0 && p[3] != 255)
            {
               p[0] = (Uint8)SDL_min(255, (p[0] * 255 + p[3] / 2) / p[3]);
               p[1] = (Uint8)SDL_min(255, (p[1] * 255 + p[3] / 2) / p[3]);
               p[2] = (Uint8)SDL_min(255, (p[2] * 255 + p[3] / 2) / p[3]);
            }
         }
      }
      return s;
   }
}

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
    CGRect bounds = [[UIScreen mainScreen] nativeBounds];
    if (*pdwScreenWidth) *pdwScreenWidth = bounds.size.width;
    if (*pdwScreenHeight) *pdwScreenHeight = bounds.size.height;
    return (pdwScreenWidth && pdwScreenHeight && *pdwScreenWidth && *pdwScreenHeight);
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
