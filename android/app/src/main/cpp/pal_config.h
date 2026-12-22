/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// Copyright (c) 2009-2011, Wei Mingzhi <whistler_wmz@users.sf.net>.
// Copyright (c) 2011-2026, SDLPAL development team.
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
// android/pal_config.h: Android specific header.
//              @Author: Lou Yihua <louyihua@21cn.com>, 2017.
//

#ifndef PAL_CONFIG_H
# define PAL_CONFIG_H

# define PAL_PREFIX            UTIL_BasePath()
# define PAL_SAVE_PREFIX       UTIL_ConfigPath()   // 高清重制：存档、配置放 <外部私有目录>/save/，游戏文件目录可以只读
# define PAL_CONFIG_PREFIX     UTIL_ConfigPath()
# define PAL_HD_ART_PREFIX     UTIL_HDArtPath()    // 首次启动转换好的美术包（<资源根>/hd2d_pack），没装好是空串
# define PAL_DEFAULT_LOGFILE   "sdlpal.log"         // 默认写日志（存档目录 save/sdlpal.log，每次启动清空）：网友反馈问题时可以发过来
# define PAL_HAS_PLATFORM_IMAGE 1                  // WebP 走系统 AImageDecoder（android_jni.cpp）
#ifdef __cplusplus
extern "C"
#endif
const char *UTIL_HDArtPath(void);
# define PAL_HAS_TOUCH         1
# define PAL_DEFAULT_WINDOW_WIDTH   320
# define PAL_DEFAULT_WINDOW_HEIGHT  200
# define PAL_DEFAULT_TEXTURE_WIDTH   1280
# define PAL_DEFAULT_TEXTURE_HEIGHT  800

# if SDL_VERSION_ATLEAST(2,0,0)
#  define PAL_VIDEO_INIT_FLAGS  (SDL_WINDOW_SHOWN | SDL_WINDOW_FULLSCREEN)
# else
#  define PAL_VIDEO_INIT_FLAGS  (SDL_HWSURFACE | SDL_FULLSCREEN)
# endif

# define PAL_SDL_INIT_FLAGS	(SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_CDROM | SDL_INIT_NOPARACHUTE | SDL_INIT_JOYSTICK)

# define PAL_PLATFORM         "Android"
# define PAL_CREDIT           "Rikku2000"
# define PAL_PORTYEAR         "2013"

#define PAL_HAS_NATIVEMIDI  1

#define PAL_HAS_CONFIG_PAGE 1

// Android external storage is not always case-insensitive: whether it
// case-folds depends on the device/ROM filesystem. Keep the
// case-insensitive directory-scan fallback in UTIL_GetFullPathName()
// enabled so resource packs shipping e.g. "Fbp.mkf" still resolve when
// the engine opens "fbp.mkf" on case-sensitive storage.
#define PAL_FILESYSTEM_IGNORE_CASE 0

#define PAL_HAS_JOYSTICKS 1

# define PAL_IS_VALID_JOYSTICK(s)  (strcmp((s), "Android Accelerometer") != 0)

PAL_C_LINKAGE_BEGIN

LPCSTR
UTIL_BasePath(
   VOID
);

LPCSTR
UTIL_SavePath(
   VOID
);

LPCSTR
UTIL_ConfigPath(
   VOID
);

PAL_C_LINKAGE_END

#define PAL_HAS_GLSL 1
#define PLATFORM_DEFAULT_SAMPLERATE 48000

#endif
