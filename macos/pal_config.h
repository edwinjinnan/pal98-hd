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
// macos/pal_config.h: macOS specific header.
//            @Author: Lou Yihua <louyihua@21cn.com>, 2017.
//

#ifndef PAL_CONFIG_H
# define PAL_CONFIG_H

# ifndef PAL_HAS_JOYSTICKS
#  define PAL_HAS_JOYSTICKS    1
# endif

# if SDL_MAJOR_VERSION == 1 && SDL_MINOR_VERSION <= 2
#  define PAL_HAS_SDLCD         1
# endif

// 游戏文件、高清美术、存档都在 ~/Library/Application Support/Pal98HD，由资源包导入（2026-12-22，macos/hdinstall.m）
# define PAL_PREFIX            UTIL_BasePath()
# define PAL_SAVE_PREFIX       UTIL_SavePath()
# define PAL_CONFIG_PREFIX     UTIL_SavePath()
# define PAL_HD_ART_PREFIX     UTIL_HDArtPath()
# define PAL_HAS_PLATFORM_IMAGE 1
# define PAL_DEFAULT_LOGFILE   "sdlpal.log"         // 默认写日志（save/sdlpal.log，每次启动清空），同安卓和 Windows
#ifdef __cplusplus
extern "C" {
#endif
const char *UTIL_BasePath(void);
const char *UTIL_SavePath(void);
const char *UTIL_HDArtPath(void);
#ifdef __cplusplus
}
#endif

# define PAL_HAS_SCENE_SIZE    1                   // 画布按 UTIL_SceneSize（util.mm）的可用区域算

# define PAL_DEFAULT_WINDOW_WIDTH   1280
# define PAL_DEFAULT_WINDOW_HEIGHT  800

# if SDL_VERSION_ATLEAST(2,0,0)
#  define PAL_VIDEO_INIT_FLAGS  (SDL_WINDOW_SHOWN | SDL_WINDOW_RESIZABLE | (gConfig.fFullScreen ? SDL_WINDOW_FULLSCREEN_DESKTOP : 0) | SDL_WINDOW_ALLOW_HIGHDPI)
# else
#  define PAL_VIDEO_INIT_FLAGS  (SDL_HWSURFACE | SDL_RESIZABLE | (gConfig.fFullScreen ? SDL_FULLSCREEN : 0))
# endif

# define PAL_SDL_INIT_FLAGS	(SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_CDROM | SDL_INIT_NOPARACHUTE | SDL_INIT_JOYSTICK)

# define PAL_PLATFORM         NULL
# define PAL_CREDIT           NULL
# define PAL_PORTYEAR         NULL

#ifndef PAL_HAS_NATIVEMIDI
#define PAL_HAS_NATIVEMIDI  1
#endif

#define PAL_HAS_MOUSE 0

#define PAL_HAS_CONFIG_PAGE 0

#define PAL_FILESYSTEM_IGNORE_CASE 1

#define PAL_HAS_PLATFORM_SPECIFIC_UTILS 1
#define PAL_HAS_PLATFORM_STARTUP        1

#if SDL_VERSION_ATLEAST(2,0,0)
# define PAL_HAS_GLSL 1
#endif

#include <sys/time.h>

#endif
