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
// harmonyos/native/pal_config.h: HarmonyOS (phone / tablet / 2in1 PC).
//
// 一个包同时给手机、平板、PC（2in1）：
//   - 游戏文件、转换好的高清美术包都在 App 沙盒 files/ 下（导入资源包时由 ArkTS 页面 + libpalinstall.so 写好）：
//       files/game/   原版游戏文件（只读用）
//       files/hd2d/   首次转换好的高清美术包（.installed 写着资源包版本号）
//       files/save/   配置、存档、日志、金手指、画面设置
//   - 触屏：编进原生触屏（input.c PAL_ModernTouch）。手机 / 平板默认显示右上角菜单钮；
//     PC 默认不显示（键鼠为主，和 macOS 一样），PC 的触摸屏一旦被摸到就把菜单钮显示出来（ohos_util.c）。
//   - 鼠标（PC）：左键 = 点选 / 确认 / 下一句，右键 = 菜单 / 返回，滚轮 = 上下（input.c PAL_OHOSMouse）。
//

#ifndef PAL_CONFIG_H
# define PAL_CONFIG_H

# define PAL_PREFIX            UTIL_BasePath()
# define PAL_SAVE_PREFIX       UTIL_SavePath()
# define PAL_CONFIG_PREFIX     UTIL_SavePath()
# define PAL_HD_ART_PREFIX     UTIL_HDArtPath()
# define PAL_HAS_PLATFORM_IMAGE 1                  // 精灵 / 法线深度的 WebP：libwebp（ohos_util.c UTIL_PlatformLoadImage）
#ifdef __cplusplus
extern "C"
#endif
const char *UTIL_HDArtPath(void);

# define PAL_HAS_TOUCH         1
# define PAL_HAS_MOUSE         0                   // 不用老的九宫格鼠标；鸿蒙 PC 的鼠标由 PAL_OHOSMouse 处理
# define PAL_OHOS_MOUSE        1
# define PAL_OHOS_PAD          1                   // 游戏手柄（ohos_pad.c：系统的 Game Controller Kit）
# define PAL_WASD              1                   // 战斗外 W / A / S / D 也是方向键（战斗里仍是原来的键位）；C = 状态，V = 装备
# define PAL_NO_CRT_KEY        1                   // C 键不再切复古滤镜（误按一下整个画面就糊了，还会存下来）；「画面设置」里照样能开
# define PAL_HD_UPSCALE        1                   // 高清画面按屏幕物理像素重建（sgsr.frag），不直接线性放大
# define PAL_HD_SOFT_TEXT      1                   // 字和数字的边缘按字库灰度过渡，不切成硬台阶
# define PAL_HD_DIGITS         1                   // 状态、金钱、存档次数的数字用美术包里的高清数字，不放大 8 像素点阵
# define PAL_ARROW_REPEAT      1                   // 按住方向键 / 翻页键，菜单和列表一直往下翻
# define PAL_HD_CRT_RESET      1                   // 以前的版本误按 C 就一直开着复古滤镜：升级后第一次进来关掉一次
# define PAL_LIVE_CANVAS       1                   // 折叠屏展开 / 合上、分屏、拖窗口后按新比例重定画布（VIDEO_RefitCanvas）
# define PAL_CLICK_MOVE        1                   // 点地面自动寻路走过去，点人物 / 物品走到跟前调查（play.c PAL_ClickMove）
# define PAL_HD_DOF_DEFAULT    0                   // 「远近虚化」（景深）默认关：大屏上走路时虚实一直变，看着晕
# define PAL_HAS_PACK_REIMPORT 1                   // 「画面设置」里有「更换资源包」
# define PAL_DEFAULT_WINDOW_WIDTH   320
# define PAL_DEFAULT_WINDOW_HEIGHT  200
# define PAL_DEFAULT_TEXTURE_WIDTH   1280
# define PAL_DEFAULT_TEXTURE_HEIGHT  800

// 窗口就是 XComponent（手机 / 平板满屏、PC 自由窗口）；全屏 = 隐藏状态栏和导航条
# define PAL_VIDEO_INIT_FLAGS  (SDL_WINDOW_SHOWN | SDL_WINDOW_HIGH_PIXEL_DENSITY | SDL_WINDOW_RESIZABLE | (gConfig.fFullScreen ? SDL_WINDOW_FULLSCREEN : 0))

# define PAL_SDL_INIT_FLAGS	(SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_CDROM | SDL_INIT_NOPARACHUTE | SDL_INIT_JOYSTICK)

# define PAL_PLATFORM         "HarmonyOS"
# define PAL_CREDIT           "pal98-hd"
# define PAL_PORTYEAR         "2026"

# define PAL_HAS_NATIVEMIDI   0
# define PAL_HAS_CONFIG_PAGE  0
# define PAL_FILESYSTEM_IGNORE_CASE 0          // 区分大小写：包里是 Fbp.mkf 这种，引擎按目录不分大小写去找
# define PAL_HAS_JOYSTICKS    0
# define PAL_HAS_PLATFORM_SPECIFIC_UTILS 1
# define PAL_HAS_PLATFORM_STARTUP        1
# define PAL_HAS_GLSL         0                    // 只走 SDL_GPU（Vulkan）
# define PLATFORM_DEFAULT_SAMPLERATE 48000

PAL_C_LINKAGE_BEGIN

LPCSTR
UTIL_BasePath(
   VOID
);

LPCSTR
UTIL_SavePath(
   VOID
);

//
// 运行时：是否显示触屏菜单钮（手机 / 平板一直显示；PC 摸到触摸屏后才显示）。
//
BOOL
UTIL_OHOSTouchUI(
   VOID
);

VOID
UTIL_OHOSNoteTouch(
   VOID
);

//
// 「更换资源包」：留个记号，ArkTS 页面看到后弹确认框，确认就重启到导入界面。
//
VOID
UTIL_RequestPackReimport(
   VOID
);

PAL_C_LINKAGE_END

#include <sys/time.h>

#endif
