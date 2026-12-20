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
// harmonyos/native/ohos_util.c: HarmonyOS platform utilities (paths, log, WebP, device type).
//
// 沙盒 files/ 下：game/（原版游戏文件）、hd2d/（转换好的美术包）、save/（配置、存档、日志）。
// 资源包的导入和首次转换在 ArkTS 页面 + libpalinstall.so 里做完，引擎启动时这里只认结果。
// 测试：files/save/env.txt 里每行 KEY=VALUE 设成环境变量（引擎的自动测试开关 SDLPAL_AUTO_* 等，同安卓 --es env）。
//

#include "main.h"
#include "palcfg.h"
#include "util.h"

#include <deviceinfo.h>
#include <hilog/log.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <webp/decode.h>

// 高清美术包的 PNG / JPEG：stb_image（别的平台跟着 GL 路径 video_glsl.c 编进来，鸿蒙只走 SDL_GPU）
#define SDL_STBIMAGE_IMPLEMENTATION
#include "SDL_stbimage.h"

#undef LOG_DOMAIN
#undef LOG_TAG
#define LOG_DOMAIN 0x0098
#define LOG_TAG    "pal98"

static char  g_szFiles[PAL_MAX_PATH];
static char  g_szGame[PAL_MAX_PATH];
static char  g_szSave[PAL_MAX_PATH];
static char  g_szArt[PAL_MAX_PATH];
static BOOL  g_fPC = FALSE;          // 2in1（鸿蒙 PC）
static BOOL  g_fTouched = FALSE;     // PC 上摸过触摸屏

LPCSTR UTIL_BasePath(VOID) { return g_szGame; }
LPCSTR UTIL_SavePath(VOID) { return g_szSave; }
const char *UTIL_HDArtPath(void) { return g_szArt; }

BOOL UTIL_OHOSTouchUI(VOID) { return !g_fPC || g_fTouched; }
VOID UTIL_OHOSNoteTouch(VOID) { g_fTouched = TRUE; }

VOID
UTIL_RequestPackReimport(
   VOID
)
{
   char path[PAL_MAX_PATH];
   int  fd;
   SDL_snprintf(path, sizeof(path), "%s/.reimport_ask", g_szFiles);
   fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
   if (fd >= 0) close(fd);
}

static BOOL
OHOS_FileExists(
   const char *path
)
{
   struct stat st;
   return stat(path, &st) == 0;
}

static VOID
OHOS_CopyFile(
   const char *src,
   const char *dst
)
{
   FILE *in = fopen(src, "rb"), *out;
   char buf[4096];
   size_t n;
   if (in == NULL) return;
   out = fopen(dst, "wb");
   if (out != NULL)
   {
      while ((n = fread(buf, 1, sizeof(buf), in)) > 0) fwrite(buf, 1, n, out);
      fclose(out);
   }
   fclose(in);
}

static VOID
OHOS_LoadEnvFile(
   const char *path
)
{
   FILE *fp = fopen(path, "r");
   char line[1024];
   if (fp == NULL) return;
   while (fgets(line, sizeof(line), fp) != NULL)
   {
      char *eq, *end = line + strlen(line);
      while (end > line && (end[-1] == '\n' || end[-1] == '\r' || end[-1] == ' ')) *--end = '\0';
      if (line[0] == '#' || (eq = strchr(line, '=')) == NULL || eq == line) continue;
      *eq = '\0';
      setenv(line, eq + 1, 1);
      OH_LOG_Print(LOG_APP, LOG_INFO, LOG_DOMAIN, LOG_TAG, "env %{public}s=%{public}s", line, eq + 1);
   }
   fclose(fp);
}

int
UTIL_Platform_Startup(
   int   argc,
   char *argv[]
)
{
   const char *files = SDL_GetOpenHarmonyInternalStoragePath();
   const char *dev = OH_GetDeviceType();
   char cfg[PAL_MAX_PATH], def[PAL_MAX_PATH], mark[PAL_MAX_PATH];

   SDL_strlcpy(g_szFiles, files ? files : "/data/storage/el2/base/files", sizeof(g_szFiles));
   SDL_snprintf(g_szGame, sizeof(g_szGame), "%s/game/", g_szFiles);
   SDL_snprintf(g_szSave, sizeof(g_szSave), "%s/save/", g_szFiles);
   mkdir(g_szSave, 0755);

   //
   // 美术包：转换完成（.installed）才用；没转完就先用原版画面
   //
   SDL_snprintf(mark, sizeof(mark), "%s/hd2d/.installed", g_szFiles);
   if (OHOS_FileExists(mark))
      SDL_snprintf(g_szArt, sizeof(g_szArt), "%s/hd2d", g_szFiles);
   else
      g_szArt[0] = '\0';

   //
   // 没有配置就放资源包带的默认配置（中文文本、音乐、GPU 等，在 game/sdlpal.cfg.default）
   //
   SDL_snprintf(cfg, sizeof(cfg), "%ssdlpal.cfg", g_szSave);
   SDL_snprintf(def, sizeof(def), "%ssdlpal.cfg.default", g_szGame);
   if (!OHOS_FileExists(cfg) && OHOS_FileExists(def)) OHOS_CopyFile(def, cfg);

   g_fPC = (dev != NULL && SDL_strcmp(dev, "2in1") == 0);

   SDL_snprintf(mark, sizeof(mark), "%senv.txt", g_szSave);
   OHOS_LoadEnvFile(mark);

   OH_LOG_Print(LOG_APP, LOG_INFO, LOG_DOMAIN, LOG_TAG, "startup: device %{public}s, game %{public}s, art %{public}s",
      dev ? dev : "?", g_szGame, g_szArt[0] ? g_szArt : "(none)");
   return 0;
}

static void
OHOS_Log(
   LOGLEVEL    level,
   const char *str,
   const char *_
)
{
   static const LogLevel map[] = { LOG_DEBUG, LOG_DEBUG, LOG_INFO, LOG_WARN, LOG_ERROR, LOG_FATAL };
   OH_LOG_Print(LOG_APP, map[level < 0 ? 0 : (level > 5 ? 5 : level)], LOG_DOMAIN, LOG_TAG, "%{public}s", str);
}

INT
UTIL_Platform_Init(
   int   argc,
   char *argv[]
)
{
   UTIL_LogAddOutputCallback(OHOS_Log, PAL_DEFAULT_LOGLEVEL);
   gConfig.fLaunchSetting = FALSE;
   gConfig.fUseTouchOverlay = TRUE;       // 菜单钮总是生成；PC 上没摸过触摸屏时不画（UTIL_OHOSTouchUI）
   return 0;
}

VOID
UTIL_Platform_Quit(
   VOID
)
{
}

BOOL
UTIL_GetScreenSize(
   DWORD *pdwScreenWidth,
   DWORD *pdwScreenHeight
)
{
   return FALSE;
}

BOOL
UTIL_IsAbsolutePath(
   LPCSTR lpszFileName
)
{
   return lpszFileName != NULL && lpszFileName[0] == '/';
}

SDL_Surface *
UTIL_PlatformLoadImage(
   const char *path
)
/*++
  美术包里的 WebP（精灵、法线深度）：libwebp 解成 RGBA32（不预乘）。失败返回 NULL。
--*/
{
   int fd = open(path, O_RDONLY | O_CLOEXEC);
   struct stat st;
   uint8_t *data;
   int w = 0, h = 0;
   SDL_Surface *s = NULL;

   if (fd < 0) return NULL;
   if (fstat(fd, &st) != 0 || st.st_size <= 0 || st.st_size > (64 << 20))
   {
      close(fd);
      return NULL;
   }
   data = (uint8_t *)malloc((size_t)st.st_size);
   if (data != NULL && read(fd, data, (size_t)st.st_size) == st.st_size &&
       WebPGetInfo(data, (size_t)st.st_size, &w, &h) && w > 0 && h > 0)
   {
      s = SDL_CreateSurface(w, h, SDL_PIXELFORMAT_RGBA32);
      if (s != NULL && WebPDecodeRGBAInto(data, (size_t)st.st_size, (uint8_t *)s->pixels,
                                          (size_t)s->pitch * h, s->pitch) == NULL)
      {
         SDL_DestroySurface(s);
         s = NULL;
      }
   }
   free(data);
   close(fd);
   return s;
}
