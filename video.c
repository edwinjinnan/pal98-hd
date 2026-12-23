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
#include <float.h>
#include "main.h"

// Screen buffer
SDL_Surface              *gpScreen           = NULL;

// Backup screen buffer
SDL_Surface              *gpScreenBak        = NULL;

// The global palette
static SDL_Palette       *gpPalette          = NULL;

#if SDL_VERSION_ATLEAST(2,0,0)
SDL_Window               *gpWindow           = NULL;
SDL_Renderer      *gpRenderer         = NULL;
SDL_Texture       *gpTexture          = NULL;
SDL_Texture       *gpTouchOverlay     = NULL;
static BOOL        s_fTouchOverlayFull = FALSE;   // 触屏层是右上角菜单钮（铺满整个窗口画），不是老的方向键图
SDL_Rect           gOverlayRect;
SDL_Rect           gTextureRect;

static struct RenderBackend {
    void (*Init)();
    void (*Setup)();
    SDL_Texture *(*CreateTexture)(int width, int height);
    void (*RenderCopy)();
} gRenderBackend;
#else
#undef PAL_HAS_GLSL
#endif

// The real screen surface
SDL_Surface       *gpScreenReal       = NULL;

// 自适应满屏：画布尺寸与安全区位置（见 video.h）。启动时定好；16:10 为 320x200、安全区在 (0, 0)。
int g_iCanvasW = PAL_SAFE_WIDTH, g_iCanvasH = PAL_SAFE_HEIGHT;
int g_iSafeX = 0, g_iSafeY = 0;
static Uint64 s_qwVideoFrame = 0;   // 最近一次视频（AVI）帧直接上屏的时间

#define MAX_ORIGINS 8
static int g_rgOrigin[MAX_ORIGINS][2];
static int g_nOrigin = 0;               // 栈空时原点就是安全区左上角

VOID
PAL_PushOrigin(
   int x,
   int y
)
{
   if (g_nOrigin < MAX_ORIGINS)
   {
      g_rgOrigin[g_nOrigin][0] = x;
      g_rgOrigin[g_nOrigin][1] = y;
   }
   g_nOrigin++;
}

VOID
PAL_PopOrigin(
   VOID
)
{
   if (g_nOrigin > 0) g_nOrigin--;
}

int
PAL_OriginX(
   VOID
)
{
   return (g_nOrigin > 0) ? g_rgOrigin[SDL_min(g_nOrigin, MAX_ORIGINS) - 1][0] : g_iSafeX;
}

int
PAL_OriginY(
   VOID
)
{
   return (g_nOrigin > 0) ? g_rgOrigin[SDL_min(g_nOrigin, MAX_ORIGINS) - 1][1] : g_iSafeY;
}

BOOL
VIDEO_IsCanvasSurface(
   const SDL_Surface *lpSurface
)
/*++
  画布尺寸的表面（屏幕、备份屏幕、战斗缓冲、按屏幕建的临时表面）：坐标按安全区给，要加原点。
--*/
{
   return lpSurface != NULL && lpSurface->w == g_iCanvasW && lpSurface->h == g_iCanvasH;
}

DWORD
VIDEO_OriginPos(
   const SDL_Surface *lpSurface,
   DWORD              pos
)
{
   if (VIDEO_IsCanvasSurface(lpSurface) && (PAL_OriginX() != 0 || PAL_OriginY() != 0))
   {
      return PAL_XY(PAL_X(pos) + PAL_OriginX(), PAL_Y(pos) + PAL_OriginY());
   }
   return pos;
}

static const SDL_Rect *
VIDEO_OriginRect(
   const SDL_Surface *lpSurface,
   const SDL_Rect    *lpRect,
   SDL_Rect          *lpBuf
)
/*++
  画到/取自画布尺寸表面的矩形加上原点；别的表面、NULL（整面）原样返回。
--*/
{
   if (lpRect == NULL || !VIDEO_IsCanvasSurface(lpSurface) || (PAL_OriginX() == 0 && PAL_OriginY() == 0))
   {
      return lpRect;
   }
   *lpBuf = *lpRect;
   lpBuf->x += PAL_OriginX();
   lpBuf->y += PAL_OriginY();
   return lpBuf;
}

VOID
VIDEO_FillOutsideSafeArea(
   SDL_Surface    *lpSurface,
   BYTE            bColor
)
/*++
  把安全区以外的部分填成一种颜色（过场、片尾、开场「四周黑」）。画布就是安全区时什么也不做。
--*/
{
   SDL_Rect rgBand[4];
   int      i, sx = g_iSafeX, sy = g_iSafeY;

   if (!VIDEO_IsCanvasSurface(lpSurface) || (g_iCanvasW == PAL_SAFE_WIDTH && g_iCanvasH == PAL_SAFE_HEIGHT))
   {
      return;
   }
   rgBand[0].x = 0; rgBand[0].y = 0; rgBand[0].w = g_iCanvasW; rgBand[0].h = sy;
   rgBand[1].x = 0; rgBand[1].y = sy + PAL_SAFE_HEIGHT; rgBand[1].w = g_iCanvasW; rgBand[1].h = g_iCanvasH - sy - PAL_SAFE_HEIGHT;
   rgBand[2].x = 0; rgBand[2].y = sy; rgBand[2].w = sx; rgBand[2].h = PAL_SAFE_HEIGHT;
   rgBand[3].x = sx + PAL_SAFE_WIDTH; rgBand[3].y = sy; rgBand[3].w = g_iCanvasW - sx - PAL_SAFE_WIDTH; rgBand[3].h = PAL_SAFE_HEIGHT;
   PAL_PushOrigin(0, 0);
   for (i = 0; i < 4; i++)
   {
      if (rgBand[i].w > 0 && rgBand[i].h > 0)
      {
         VIDEO_FillRect(lpSurface, &rgBand[i], bColor);
      }
   }
   PAL_PopOrigin();
}

static VOID
VIDEO_ChooseCanvas(
   VOID
)
/*++
  按屏幕比例定画布：W = max(320, round(200 x 屏宽 / 屏高))，H = max(200, round(320 x 屏高 / 屏宽))，取偶数。
  屏幕比例取自窗口大小（全屏时取桌面分辨率）；环境变量 SDLPAL_ASPECT=宽:高 强制指定（测试用，
  非全屏时窗口宽度也按它改）。
--*/
{
   double      sw = gConfig.dwScreenWidth, sh = gConfig.dwScreenHeight;
   const char *pszAspect = SDL_getenv("SDLPAL_ASPECT");
   double      aw = 0, ah = 0;

   if (pszAspect != NULL && SDL_sscanf(pszAspect, "%lf:%lf", &aw, &ah) == 2 && aw > 0 && ah > 0)   // 可写小数，如 19.5:9
   {
      sw = aw;
      sh = ah;
      if (!gConfig.fFullScreen && gConfig.dwScreenHeight > 0)
      {
         gConfig.dwScreenWidth = (DWORD)((double)gConfig.dwScreenHeight * aw / ah + 0.5);
      }
   }
#if SDL_VERSION_ATLEAST(3,0,0)
   else if (gConfig.fFullScreen)
   {
      const SDL_DisplayMode *pMode = SDL_GetDesktopDisplayMode(SDL_GetPrimaryDisplay());
      if (pMode != NULL && pMode->w > 0 && pMode->h > 0)
      {
         sw = pMode->w;
         sh = pMode->h;
      }
   }
#endif

#if defined(SDL_PLATFORM_IOS) || defined(PAL_HAS_SCENE_SIZE)
   {
      //
      // Mac 全屏（PAL_HAS_SCENE_SIZE，2026-12-22）：带刘海的屏幕，全屏窗口在刘海下面，比整屏矮一条，按整屏算左右会有黑边。
      // iOS 场景模式（2026-12-12）：按游戏所在场景的大小定比例。iPhone Duo 的「主屏幕」是外屏，内屏打开时用它算会差出黑边
      //
      extern BOOL UTIL_SceneSize(double *pw, double *ph);
      double scw, sch;
      if (pszAspect == NULL && UTIL_SceneSize(&scw, &sch)) { sw = scw; sh = sch; }
   }
#endif
#if defined(SDL_PLATFORM_IOS) || defined(SDL_PLATFORM_ANDROID) || defined(SDL_PLATFORM_OPENHARMONY)
   //
   // 手机 / 平板只横屏玩：启动时系统可能还报竖屏尺寸（iPhone 390x844），按横屏算画布
   //
   if (sh > sw)
   {
      double t = sw; sw = sh; sh = t;
   }
#endif
   if (sw > 0 && sh > 0)
   {
      g_iCanvasW = SDL_max(PAL_SAFE_WIDTH, 2 * (int)SDL_floor(PAL_SAFE_HEIGHT * sw / sh / 2.0 + 0.5));
      g_iCanvasH = SDL_max(PAL_SAFE_HEIGHT, 2 * (int)SDL_floor(PAL_SAFE_WIDTH * sh / sw / 2.0 + 0.5));
      g_iCanvasW = SDL_min(g_iCanvasW, 1024);   // 极端比例封顶（约 5:1）；整行缓冲按 1024 留
      g_iCanvasH = SDL_min(g_iCanvasH, 1024);
   }
   g_iSafeX = (g_iCanvasW - PAL_SAFE_WIDTH) / 2;
   g_iSafeY = (g_iCanvasH - PAL_SAFE_HEIGHT) / 2;
   UTIL_LogOutput(LOGLEVEL_WARNING, "[WS] canvas %dx%d, safe area at %d,%d (screen %.0fx%.0f)\n",
      g_iCanvasW, g_iCanvasH, g_iSafeX, g_iSafeY, sw, sh);
}

#if PAL_HAS_SDL_GPU && SDL_VERSION_ATLEAST(3,0,0)
static SDL_Surface *
VIDEO_MakeTouchMenuButton(
   int          ww,
   int          wh
)
/*++
  右上角菜单钮的图，按 ww:wh 生成（GPU 路径 = 画布比例，铺满视口不变形；SDL 渲染器 = 窗口比例）。
--*/
{
   int          W, H, x, y;
   float        cx, cy, r;
   SDL_Surface *p;
   if (ww <= 0 || wh <= 0) { ww = 16; wh = 10; }
   H = 480; W = (int)(H * (float)ww / wh + 0.5f);
   p = SDL_CreateSurface(W, H, SDL_PIXELFORMAT_RGBA32);
   if (p == NULL) return NULL;
   SDL_memset(p->pixels, 0, p->pitch * H);
   r = H * 0.045f; cx = W - r * 2.0f; cy = r * 2.0f;
   for (y = 0; y < H * 0.2f; y++)
   {
      Uint8 *row = (Uint8 *)p->pixels + y * p->pitch;
      for (x = (int)(W * 0.8f); x < W; x++)
      {
         float dx = x + 0.5f - cx, dy = y + 0.5f - cy, d = SDL_sqrtf(dx * dx + dy * dy);
         float disk = SDL_clamp(r - d + 0.5f, 0.0f, 1.0f);                 // 圆底
         float ring = SDL_clamp(1.2f - SDL_fabsf(d - r + 0.8f), 0.0f, 1.0f); // 金色细边
         float bars = 0;
         int   k;
         for (k = -1; k <= 1; k++)                                          // 三道横线
         {
            float by = cy + k * r * 0.36f;
            if (SDL_fabsf(dx) < r * 0.48f) bars = SDL_max(bars, SDL_clamp(r * 0.07f - SDL_fabsf(y + 0.5f - by) + 0.5f, 0.0f, 1.0f));
         }
         {
            float a = disk * 0.55f;
            float cr = 20, cg = 22, cb = 34;
            cr = cr * (1 - ring) + 205 * ring; cg = cg * (1 - ring) + 182 * ring; cb = cb * (1 - ring) + 138 * ring;
            cr = cr * (1 - bars) + 240 * bars; cg = cg * (1 - bars) + 228 * bars; cb = cb * (1 - bars) + 200 * bars;
            a = SDL_max(a, SDL_max(ring * disk, bars) * 0.9f);
            row[x * 4 + 0] = (Uint8)cr; row[x * 4 + 1] = (Uint8)cg; row[x * 4 + 2] = (Uint8)cb; row[x * 4 + 3] = (Uint8)(a * 255);
         }
      }
   }
   return p;
}
#endif

static VOID
VIDEO_ResetCanvas(
   VOID
)
/*++
  不走 GPU（SDL 渲染器、软件）时画布固定 320x200，和原版一样。
--*/
{
   g_iCanvasW = PAL_SAFE_WIDTH;
   g_iCanvasH = PAL_SAFE_HEIGHT;
   g_iSafeX = g_iSafeY = 0;
}

volatile BOOL g_bRenderPaused = FALSE;

// Menus also set g_bRenderPaused while they draw, so that alone does not mean this.
volatile BOOL g_bAppInBackground = FALSE;

static BOOL bScaleScreen = PAL_SCALE_SCREEN;

// Shake times and level
static WORD               g_wShakeTime       = 0;
static WORD               g_wShakeLevel      = 0;

#if PAL_HAS_GLSL
#include "video_glsl.h"
#endif

#if PAL_HAS_SDL_GPU
static BOOL gfUseGPU = FALSE;
#else
#define gfUseGPU FALSE
#endif

#if SDL_VERSION_ATLEAST(3,0,0)
SDL_ScaleMode VIDEO_GetScaleMode() {
    static SDL_ScaleMode scaleMode = -1;
    if (scaleMode == -1) {
        if (gConfig.pszScaleQuality == NULL)
            scaleMode = SDL_SCALEMODE_NEAREST;
        else
            scaleMode = SDL_atoi(gConfig.pszScaleQuality);
    }
    return scaleMode;
}
#endif

#if SDL_VERSION_ATLEAST(2, 0, 0)
void VIDEO_SetupTouchArea(int window_w, int window_h, int draw_w, int draw_h)
{
	gOverlayRect.x = (window_w - draw_w) / 2;
	gOverlayRect.y = (window_h - draw_h) / 2;
	gOverlayRect.w = draw_w;
	gOverlayRect.h = draw_h;
#if PAL_HAS_TOUCH
	PAL_SetTouchBounds(window_w, window_h, gOverlayRect);
#endif
}

#if !SDL_VERSION_ATLEAST(3, 0, 0)
#define SDL_SoftStretch SDL_UpperBlit
#endif
static SDL_Texture *VIDEO_CreateTexture(int width, int height)
{
    SDL_Texture* texture = NULL;
	int texture_width, texture_height;
	double ratio = (double)width / (double)height;
	ratio *= 1.6f * (double)gConfig.dwTextureHeight / (float)gConfig.dwTextureWidth;
	//
	// Check whether to keep the aspect ratio
	//
	if (gConfig.fKeepAspectRatio && fabs(ratio - 1.6f) > FLT_EPSILON)
	{
		if (ratio > 1.6f)
		{
			texture_height = 200;
			texture_width = (int)(200 * ratio) & ~0x3;
			ratio = (float)height / 200.0f;
		}
		else
		{
			texture_width = 320;
			texture_height = (int)(320 / ratio) & ~0x3;
			ratio = (float)width / 320.0f;
		}

		WORD w = (WORD)(ratio * 320.0f) & ~0x3;
		WORD h = (WORD)(ratio * 200.0f) & ~0x3;
		gTextureRect.x = (texture_width - 320) / 2;
		gTextureRect.y = (texture_height - 200) / 2;
		gTextureRect.w = 320; gTextureRect.h = 200;
		
		VIDEO_SetupTouchArea(width,height,w,h);
	}
	else
	{
		texture_width = 320;
		texture_height = 200;
		gTextureRect.x = gTextureRect.y = 0;
		gTextureRect.w = 320; gTextureRect.h = 200;
		
		VIDEO_SetupTouchArea(width,height,width,height);
	}

	//
	// Create texture for screen.
	//
	texture = SDL_CreateTexture(gpRenderer, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING, texture_width, texture_height);
#if SDL_VERSION_ATLEAST(3,0,0) && SDL_MINOR_VERSION < 3
    SDL_SetTextureScaleMode(texture, VIDEO_GetScaleMode());
#endif
    return texture;
}
#endif

void NullFunc() {}

//
// Everything that reaches the player's screen goes through these two functions. The
// SDL_GPU backend keeps palette indices where gpScreenReal would hold RGB pixels.
//
static VOID
VIDEO_BlitToScreenReal(
   SDL_Surface    *lpSrc,
   SDL_Rect       *lpSrcRect,
   SDL_Rect       *lpDstRect
)
{
#if PAL_HAS_SDL_GPU
   if (gfUseGPU)
   {
      VIDEO_GPU_WriteScreen(lpSrc, lpSrcRect, lpDstRect);
      return;
   }
#endif
   SDL_SoftStretch(lpSrc, lpSrcRect, gpScreenReal, lpDstRect);
}

static VOID
VIDEO_FillScreenRealBlack(
   SDL_Rect       *lpRect
)
{
#if PAL_HAS_SDL_GPU
   if (gfUseGPU)
   {
      VIDEO_GPU_SetBlackBand(lpRect);
      return;
   }
#endif
   SDL_FillRect(gpScreenReal, lpRect, 0);
}

#if PAL_HAS_SDL_GPU
static VOID
VIDEO_GPU_SetupTouchArea(
   int             iWidth,
   int             iHeight
)
{
   SDL_Rect viewport = VIDEO_GPU_CalcViewport(iWidth, iHeight);
   VIDEO_SetupTouchArea(iWidth, iHeight, viewport.w, viewport.h);
}
#endif

INT
VIDEO_Startup(
   VOID
)
/*++
  Purpose:

    Initialze the video subsystem.

  Parameters:

    None.

  Return value:

    0 = success, -1 = fail to create the screen surface,
    -2 = fail to create screen buffer.

--*/
{
	extern SDL_Surface* STBIMG_Load(const char* file);
	extern char *dirname(char *path);
#if APPIMAGE
	SDL_Surface *surf = STBIMG_Load( PAL_va(0, "%s%s", dirname(dirname(dirname(gExecutablePath))), "/usr/share/icons/hicolor/256x256/apps/sdlpal.png" ) );
#endif

#if SDL_VERSION_ATLEAST(2,0,0)
   int render_w, render_h;

   gRenderBackend.Init = NullFunc;
   gRenderBackend.Setup = NullFunc;
   gRenderBackend.CreateTexture = VIDEO_CreateTexture;
   gRenderBackend.RenderCopy = VIDEO_RenderCopy;

#if PAL_HAS_GLSL
   if( gConfig.fEnableGLSL) {
	   gRenderBackend.Init = VIDEO_GLSL_Init;
	   gRenderBackend.Setup = VIDEO_GLSL_Setup;
	   gRenderBackend.CreateTexture = VIDEO_GLSL_CreateTexture;
	   gRenderBackend.RenderCopy = VIDEO_GLSL_RenderCopy;
   }
#endif
	
   gRenderBackend.Init();

#if PAL_HAS_SDL_GPU
   //
   // The GLSL backend is built on OpenGL, so it keeps using the SDL renderer. So does
   // any system where SDL_GPU cannot start.
   //
   // 满屏画布只在 GPU 路径上有：GPU 的纹理按画布尺寸建，所以先定画布。
   //
   if (gConfig.fEnableGPU && !gConfig.fEnableGLSL && bScaleScreen)
   {
      VIDEO_ChooseCanvas();
   }
   gfUseGPU = gConfig.fEnableGPU && !gConfig.fEnableGLSL && bScaleScreen && VIDEO_GPU_Init();
   if (!gfUseGPU)
   {
      VIDEO_ResetCanvas();
   }
#endif

   //
   // Before we can render anything, we need a window and a renderer.
   //
   if (gpWindow == NULL)
#if SDL_VERSION_ATLEAST(3,0,0)
#if defined(SDL_PLATFORM_IOS)
       SDL_SetHint(SDL_HINT_IOS_HIDE_HOME_INDICATOR, "2");   // 手机：底部横条变淡、第一下滑动不触发回桌面
#endif
       gpWindow = SDL_CreateWindow("Pal", gConfig.dwScreenWidth, gConfig.dwScreenHeight, PAL_VIDEO_INIT_FLAGS);
   //TODO: Figure Whether Borderless Support Needed?
#else
       gpWindow = SDL_CreateWindow("Pal", SDL_WINDOWPOS_UNDEFINED, SDL_WINDOWPOS_UNDEFINED,
                               gConfig.dwScreenWidth, gConfig.dwScreenHeight, PAL_VIDEO_INIT_FLAGS);
#endif

   if (gpWindow == NULL)
   {
      UTIL_LogOutput(LOGLEVEL_ERROR, "SDL_CreateWindow failed: %s\n", SDL_GetError());
      return -1;
   }

# if APPIMAGE
	if(surf){
		SDL_SetWindowIcon(gpWindow, surf);
	}
# endif

#if PAL_HAS_SDL_GPU
   if (gfUseGPU && VIDEO_GPU_ClaimWindow(gpWindow))
   {
      gpScreen = VIDEO_GPU_CreateSurface(g_iCanvasW, g_iCanvasH);
      gpScreenBak = VIDEO_GPU_CreateSurface(g_iCanvasW, g_iCanvasH);

      if (gpScreen != NULL && gpScreenBak != NULL)
      {
         gRenderBackend.RenderCopy = VIDEO_GPU_Present;
      }
      else
      {
         //
         // Without these there is nothing to draw on, so the SDL renderer takes over.
         //
         VIDEO_GPU_Shutdown();
         SDL_FreeSurface(gpScreen);
         SDL_FreeSurface(gpScreenBak);
         gpScreen = gpScreenBak = NULL;
         gfUseGPU = FALSE;
      }
   }
   else
   {
      gfUseGPU = FALSE;
   }
   if (!gfUseGPU)
   {
      VIDEO_ResetCanvas();
   }

   //
   // 装了高清包却开不起高清（手机图形接口不支持）：提示一次，别让玩家以为包没装好（2026-12-12 网友反馈安卓没有高清、没有画面设置）
   //
   if (VIDEO_HD_ArtPresent() && !(gfUseGPU && VIDEO_HD_Available()))
   {
      FILE *fp = gConfig.pszSavePath ? UTIL_OpenFileAtPathForMode(gConfig.pszSavePath, "hd_unsupported.txt", "r") : NULL;
      UTIL_LogOutput(LOGLEVEL_WARNING, "[HD] art pack installed but HD layer is off (GPU %s)\n", gfUseGPU ? "on" : "unavailable");
      if (fp != NULL)
      {
         fclose(fp);
      }
      else if (SDL_getenv("SDLPAL_AUTO_SLOT") == NULL)
      {
         fp = UTIL_OpenFileForMode("hd_unsupported.txt", "w");
         if (fp) { fputs("shown\n", fp); fclose(fp); }
         SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_INFORMATION, "仙剑98高清",
#ifdef _WIN32
            "这台电脑的显卡不支持高清画面需要的图形功能（Direct3D 12 或 Vulkan），已自动改用原版画面，游戏可以正常玩，存档不受影响。\n更新显卡驱动后可能就好了。\n\n"
#else
            "你的手机不支持高清画面需要的图形功能（Vulkan），已自动改用原版画面，游戏可以正常玩，存档不受影响。\n\n"
#endif
            "这条提示只出现一次。", gpWindow);
      }
   }
#endif

   if (!gfUseGPU)
   {
#if SDL_VERSION_ATLEAST(3,0,0)
      gpRenderer = SDL_CreateRenderer(gpWindow, NULL);
      UTIL_LogOutput(LOGLEVEL_DEBUG, "renderer backend:%s\n", SDL_GetRendererName(gpRenderer));
      UTIL_LogOutput(LOGLEVEL_DEBUG, "Trying to enable VRR\n");
      if (SDL_SetRenderVSync(gpRenderer, SDL_RENDERER_VSYNC_ADAPTIVE) != SDL_OK) {
         UTIL_LogOutput(LOGLEVEL_DEBUG, "Failed, fallback to vsync\n");
         SDL_SetRenderVSync(gpRenderer, 1);
      }
      else {
         UTIL_LogOutput(LOGLEVEL_DEBUG, "Got VRR works\n");
      }
#else
      gpRenderer = SDL_CreateRenderer(gpWindow, -1, SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC);
#endif

#if SDL_VERSION_ATLEAST(3,3,0)
      SDL_SetDefaultTextureScaleMode(gpRenderer, VIDEO_GetScaleMode());
#endif

      gRenderBackend.Setup();

      if (gpRenderer == NULL)
      {
         return -1;
      }
   }

#if defined (__IOS__)
   SDL_GL_SetAttribute(SDL_GL_DEPTH_SIZE, 0);
   SDL_GL_SetAttribute(SDL_GL_RETAINED_BACKING, 1);
#endif

   //
   // Create the screen buffer and the backup screen buffer.
   //
#if PAL_HAS_SDL_GPU
   if (gfUseGPU)
   {
      //
      // The screen is on the GPU, and this one only says what size it is.
      //
      gpScreenReal = SDL_CreateRGBSurfaceFrom(NULL, g_iCanvasW, g_iCanvasH, 32, g_iCanvasW * 4,
                                              0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000);
   }
   else
#endif
   {
      gpScreen = SDL_CreateRGBSurface(SDL_SWSURFACE, 320, 200, 8, 0, 0, 0, 0);
      gpScreenBak = SDL_CreateRGBSurface(SDL_SWSURFACE, 320, 200, 8, 0, 0, 0, 0);
      gpScreenReal = SDL_CreateRGBSurface(SDL_SWSURFACE, 320, 200, 32,
                                          0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000);
   }

   //
   // Create texture for screen.
   //
#if PAL_HAS_SDL_GPU
   if (gfUseGPU)
   {
      SDL_GetWindowSizeInPixels(gpWindow, &render_w, &render_h);
      VIDEO_GPU_SetupTouchArea(render_w, render_h);
   }
   else
#endif
   {
      SDL_GetRendererOutputSize(gpRenderer, &render_w, &render_h);
#if SDL_MAJOR_VERSION<3
      if(!gConfig.fEnableGLSL)
         SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, gConfig.pszScaleQuality);
#endif
      gpTexture = gRenderBackend.CreateTexture(render_w, render_h);
#if SDL_MAJOR_VERSION<3
      SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, "0");
#endif
   }

   //
   // Create palette object
   //
   gpPalette = SDL_AllocPalette(256);

   //
   // Failed?
   //
   if (gpScreen == NULL || gpScreenBak == NULL || gpScreenReal == NULL || (!gfUseGPU && gpTexture == NULL) || gpPalette == NULL)
   {
      VIDEO_Shutdown();
      return -2;
   }

   //
   // Create texture for overlay.
   //
   if (gConfig.fUseTouchOverlay)
   {
      extern const unsigned char bmpData[];
      extern unsigned int bmpLen;

      void *bmp = UTIL_malloc(bmpLen);
      YJ1_Decompress(bmpData, bmp, bmpLen);
      SDL_Surface *overlay = SDL_LoadBMP_RW(SDL_RWFromConstMem(bmp, bmpLen), 1);
      free(bmp);

      if (overlay != NULL)
      {
#if SDL_VERSION_ATLEAST(3,0,0)
         SDL_SetSurfaceColorKey(overlay, true, SDL_MapRGB(SDL_GetPixelFormatDetails(overlay->format), gpPalette, 255, 0, 255));
#else
         SDL_SetColorKey(overlay, SDL_RLEACCEL, SDL_MapRGB(overlay->format, 255, 0, 255));
#endif
#if PAL_HAS_SDL_GPU
         SDL_Surface *pBtnSw = NULL;
         if (gfUseGPU)
         {
            //
            // 原生触屏（input.c PAL_ModernTouch）不用老的虚拟方向键图：只画右上角一个圆形菜单钮
            // （三道横线），位置和触屏判定区一致（窗口右侧 10%、上方 16% 内）。按窗口比例生成，铺满视口不变形。
            //
            SDL_Surface *pBtn = VIDEO_MakeTouchMenuButton(g_iCanvasW, g_iCanvasH);
            VIDEO_GPU_SetOverlay(pBtn ? pBtn : overlay, pBtn ? 255 : TOUCHOVERLAY_ALPHAMOD);
            if (pBtn) SDL_DestroySurface(pBtn);
         }
         else if ((pBtnSw = VIDEO_MakeTouchMenuButton(SDL_max(render_w, render_h), SDL_min(render_w, render_h))) != NULL)
         {
            //
            // 开不起 GPU（手机不支持高清）时同样只画右上角菜单钮：触屏输入一直是原生触屏（PAL_ModernTouch），
            // 老的方向键 + 四按钮图上的按钮已经不起作用（2026-12-12 网友反馈安卓能走能对话、呼不出菜单）。
            // 按钮图按窗口比例生成，铺满整个窗口画，位置和触屏判定区一致。
            //
            gpTouchOverlay = SDL_CreateTextureFromSurface(gpRenderer, pBtnSw);
            SDL_SetTextureBlendMode(gpTouchOverlay, SDL_BLENDMODE_BLEND);
            SDL_DestroySurface(pBtnSw);
            s_fTouchOverlayFull = TRUE;
         }
         else
#endif
         {
#if SDL_MAJOR_VERSION<3
            SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, gConfig.pszScaleQuality);
#endif
            gpTouchOverlay = SDL_CreateTextureFromSurface(gpRenderer, overlay);
#if SDL_VERSION_ATLEAST(3,0,0) && SDL_MINOR_VERSION < 3
            SDL_SetTextureScaleMode(gpTouchOverlay, VIDEO_GetScaleMode());
#endif
#if SDL_MAJOR_VERSION<3
            SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, "0");
#endif
            SDL_SetTextureAlphaMod(gpTouchOverlay, TOUCHOVERLAY_ALPHAMOD );
         }
         SDL_FreeSurface(overlay);
      }
   }
# if PAL_HAS_GLSL
	// notice: power of 2
#  define PIXELS 1
	// We need a total empty texture in case of not using touch overlay.
	// Or GL runtime will pick the previous texture - the main screen itself
	// and reuse it - that makes color seems overexposed
	else if( gConfig.fEnableGLSL )
	{
		BYTE pixels[4*PIXELS*PIXELS];
		memset(pixels, 0, sizeof(pixels));
		SDL_Surface *temp = SDL_CreateRGBSurfaceFrom(pixels, PIXELS, PIXELS, 32, 4*PIXELS, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000);
		gpTouchOverlay = SDL_CreateTextureFromSurface(gpRenderer, temp);
		SDL_FreeSurface(temp);
	}
# endif
#else

# if APPIMAGE
	if(surf){
		SDL_WM_SetIcon(surf, NULL);
	}
# endif

   //
   // Create the screen surface.
   //
   gpScreenReal = SDL_SetVideoMode(gConfig.dwScreenWidth, gConfig.dwScreenHeight, 8, PAL_VIDEO_INIT_FLAGS);

   if (gpScreenReal == NULL)
   {
      //
      // Fall back to 640x480 software mode.
      //
      gpScreenReal = SDL_SetVideoMode(640, 480, 8,
         SDL_SWSURFACE | (gConfig.fFullScreen ? SDL_FULLSCREEN : 0));
   }

   //
   // Still fail?
   //
   if (gpScreenReal == NULL)
   {
      return -1;
   }

   gpPalette = gpScreenReal->format->palette;

   //
   // Create the screen buffer and the backup screen buffer.
   //
   gpScreen = SDL_CreateRGBSurface(gpScreenReal->flags & ~SDL_HWSURFACE, 320, 200, 8,
      gpScreenReal->format->Rmask, gpScreenReal->format->Gmask,
      gpScreenReal->format->Bmask, gpScreenReal->format->Amask);

   gpScreenBak = SDL_CreateRGBSurface(gpScreenReal->flags & ~SDL_HWSURFACE, 320, 200, 8,
      gpScreenReal->format->Rmask, gpScreenReal->format->Gmask,
      gpScreenReal->format->Bmask, gpScreenReal->format->Amask);

   //
   // Failed?
   //
   if (gpScreen == NULL || gpScreenBak == NULL)
   {
      VIDEO_Shutdown();
      return -2;
   }

   if (gConfig.fFullScreen)
   {
      SDL_ShowCursor(FALSE);
   }

#endif

#if APPIMAGE
	if(surf)
		SDL_FreeSurface(surf);
#endif

   //
   // 画布是按屏幕比例定的；窗口建好后才知道真实大小（分屏、小窗、折叠屏），还没画任何东西，不一致就现在改
   //
   VIDEO_RefitCanvas(TRUE);

   return 0;
}

BOOL
VIDEO_RefitCanvas(
   BOOL            fNow
)
/*++
  Purpose:

    窗口比例变了（折叠屏展开 / 合上、分屏、拖窗口）：按新比例重定满屏画布，重建画布大小的表面和纹理。

    只能在没有别的画布大小的表面时做（战斗背景、对话框之类都按旧尺寸建好了），所以只在大地图主循环
    和标题菜单开头调用；战斗、菜单里先等比缩放留黑边，回到大地图再改。有这样的表面时什么也不做。

  Parameters:

    [IN]  fNow - TRUE = 马上改；FALSE = 等窗口大小稳定 1/4 秒再改（展开动画、拖窗口时尺寸一直在变）。

  Return value:

    画布变了返回 TRUE：内容没有了，调用方要整屏重画。

--*/
{
#if defined(PAL_LIVE_CANVAS) && PAL_LIVE_CANVAS && PAL_HAS_SDL_GPU && SDL_VERSION_ATLEAST(3,0,0)
   static int    s_iWaitW = 0, s_iWaitH = 0;
   static Uint64 s_qwWait = 0;
   int           w = 0, h = 0, cw, ch;
   SDL_Surface  *pScreen, *pBak, *pReal, *pBtn;

   if (!gfUseGPU || gpWindow == NULL || g_bAppInBackground || SDL_getenv("SDLPAL_ASPECT") != NULL) return FALSE;
   if (!SDL_GetWindowSizeInPixels(gpWindow, &w, &h) || w < 200 || h < 200) return FALSE;
   if (fNow && h > w) return FALSE;      // 启动时系统可能还报竖屏尺寸，转过来以后主循环再看

   //
   // 比 4:5 还瘦高的窗口按 4:5 算，其余留黑边
   //
   cw = SDL_min(1024, SDL_max(PAL_SAFE_WIDTH, 2 * (int)SDL_floor(PAL_SAFE_HEIGHT * (double)w / h / 2.0 + 0.5)));
   ch = SDL_min(400, SDL_max(PAL_SAFE_HEIGHT, 2 * (int)SDL_floor(PAL_SAFE_WIDTH * (double)h / w / 2.0 + 0.5)));
   if (cw == g_iCanvasW && ch == g_iCanvasH)
   {
      s_iWaitW = s_iWaitH = 0;
      return FALSE;
   }
   if (!fNow)
   {
      if (w != s_iWaitW || h != s_iWaitH)
      {
         s_iWaitW = w;
         s_iWaitH = h;
         s_qwWait = SDL_GetTicks();
         return FALSE;
      }
      if (SDL_GetTicks() < s_qwWait + 250) return FALSE;
   }
   if (VIDEO_GPU_CanvasSurfaces() != 2) return FALSE;     // 除了 gpScreen、gpScreenBak 还有别的

   pScreen = VIDEO_GPU_CreateSurface(cw, ch);
   pBak = VIDEO_GPU_CreateSurface(cw, ch);
   pReal = SDL_CreateRGBSurfaceFrom(NULL, cw, ch, 32, cw * 4, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000);
   if (pScreen == NULL || pBak == NULL || pReal == NULL || !VIDEO_GPU_ResizeCanvas(cw, ch))
   {
      UTIL_LogOutput(LOGLEVEL_ERROR, "[WS] canvas %dx%d could not be created\n", cw, ch);
      if (pScreen) VIDEO_FreeSurface(pScreen);
      if (pBak) VIDEO_FreeSurface(pBak);
      if (pReal) SDL_DestroySurface(pReal);
      s_qwWait = SDL_GetTicks() + 5000;                   // 别每帧都试
      return FALSE;
   }
   VIDEO_FreeSurface(gpScreen);
   VIDEO_FreeSurface(gpScreenBak);
   SDL_DestroySurface(gpScreenReal);
   gpScreen = pScreen;
   gpScreenBak = pBak;
   gpScreenReal = pReal;
   SDL_SetSurfacePalette(gpScreen, gpPalette);
   SDL_SetSurfacePalette(gpScreenBak, gpPalette);

   g_iCanvasW = cw;
   g_iCanvasH = ch;
   g_iSafeX = (cw - PAL_SAFE_WIDTH) / 2;
   g_iSafeY = (ch - PAL_SAFE_HEIGHT) / 2;
   s_iWaitW = s_iWaitH = 0;

   VIDEO_GPU_SetupTouchArea(w, h);
   if (gConfig.fUseTouchOverlay && (pBtn = VIDEO_MakeTouchMenuButton(cw, ch)) != NULL)
   {
      VIDEO_GPU_SetOverlay(pBtn, 255);
      SDL_DestroySurface(pBtn);
   }
   UTIL_LogOutput(LOGLEVEL_WARNING, "[WS] canvas refit %dx%d (window %dx%d)\n", cw, ch, w, h);
   return TRUE;
#else
   return FALSE;
#endif
}

VOID
VIDEO_Shutdown(
   VOID
)
/*++
  Purpose:

    Shutdown the video subsystem.

  Parameters:

    None.

  Return value:

    None.

--*/
{
#if PAL_HAS_GLSL
    // since gConfig is cleared already we'd to detect on side effects
	if( gRenderBackend.Init == VIDEO_GLSL_Init ) {
		VIDEO_GLSL_Destroy();
	}
#endif

#if PAL_HAS_SDL_GPU
   //
   // The window must not be destroyed while the GPU device still owns it.
   //
   if (gfUseGPU)
   {
      VIDEO_GPU_Shutdown();
      gfUseGPU = FALSE;
   }
#endif

   if (gpScreen != NULL)
   {
      SDL_FreeSurface(gpScreen);
   }
   gpScreen = NULL;

   if (gpScreenBak != NULL)
   {
      SDL_FreeSurface(gpScreenBak);
   }
   gpScreenBak = NULL;

#if SDL_VERSION_ATLEAST(2,0,0)

   if (gpTouchOverlay)
   {
      SDL_DestroyTexture(gpTouchOverlay);
   }
   gpTouchOverlay = NULL;

   if (gpTexture)
   {
	  SDL_DestroyTexture(gpTexture);
   }
   gpTexture = NULL;

   if (gpRenderer)
   {
      SDL_DestroyRenderer(gpRenderer);
   }
   gpRenderer = NULL;

   if (gpWindow)
   {
      SDL_DestroyWindow(gpWindow);
   }
   gpWindow = NULL;

   if (gpPalette)
   {
      SDL_FreePalette(gpPalette);
   }
#endif
   gpPalette = NULL;

   if (gpScreenReal != NULL)
   {
      SDL_FreeSurface(gpScreenReal);
   }
   gpScreenReal = NULL;
}

#if SDL_VERSION_ATLEAST(2,0,0)
VOID
VIDEO_RenderCopy(
   VOID
)
{
	void *texture_pixels;
	int texture_pitch;

	SDL_LockTexture(gpTexture, NULL, &texture_pixels, &texture_pitch);
	memset(texture_pixels, 0, gTextureRect.y * texture_pitch);
	uint8_t *pixels = (uint8_t *)texture_pixels + gTextureRect.y * texture_pitch;
	uint8_t *src = (uint8_t *)gpScreenReal->pixels;
	int left_pitch = gTextureRect.x << 2;
	int right_pitch = texture_pitch - ((gTextureRect.x + gTextureRect.w) << 2);
	for (int y = 0; y < gTextureRect.h; y++, src += gpScreenReal->pitch)
	{
		memset(pixels, 0, left_pitch); pixels += left_pitch;
		memcpy(pixels, src, 320 << 2); pixels += 320 << 2;
		memset(pixels, 0, right_pitch); pixels += right_pitch;
	}
	memset(pixels, 0, gTextureRect.y * texture_pitch);
	SDL_UnlockTexture(gpTexture);

	SDL_RenderClear(gpRenderer);
	SDL_RenderCopy(gpRenderer, gpTexture, NULL, NULL);
	if (gConfig.fUseTouchOverlay)
	{
#if SDL_VERSION_ATLEAST(3,0,0)
        SDL_FRect fOverlayRect = { gOverlayRect.x, gOverlayRect.y, gOverlayRect.w, gOverlayRect.h };
        SDL_RenderTexture(gpRenderer, gpTouchOverlay, NULL, s_fTouchOverlayFull ? NULL : &fOverlayRect);
#else
		SDL_RenderCopy(gpRenderer, gpTouchOverlay, NULL, &gOverlayRect);
#endif
	}
	SDL_RenderPresent(gpRenderer);
}
#endif

#if SDL_VERSION_ATLEAST(2,0,0)
static VOID
VIDEO_ShowFrame(
   VOID
)
{
   //
   // Rendering from the background gets an iOS app terminated. PAL_ProcessEvent() holds
   // the game there, and coming back redraws the screen, so this frame is not missed.
   //
   if (!g_bAppInBackground)
   {
      gRenderBackend.RenderCopy();
   }
}
#endif

BOOL
VIDEO_IsShaking(
   VOID
)
{
   return g_wShakeTime != 0;
}

VOID
VIDEO_UpdateScreen(
   const SDL_Rect  *lpRect
)
/*++
  Purpose:

    Update the screen area specified by lpRect.

  Parameters:

    [IN]  lpRect - Screen area to update.

  Return value:

    None.

--*/
{
   SDL_Rect        srcrect, dstrect, originRect;
   short           offset = 240 - 200;
   short           screenRealHeight = gpScreenReal->h;
   short           screenRealY = 0;
   BOOL            fHDShake = FALSE;

   extern BOOL g_fInterpActive, g_fInterpInternal;
   if (!g_fInterpInternal) g_fInterpActive = FALSE;   // 别处画了东西上屏（对话框、菜单、战斗……）：停止地图插帧

   lpRect = VIDEO_OriginRect(gpScreen, lpRect, &originRect);   // 安全区坐标 -> 画布坐标

#if SDL_VERSION_ATLEAST(2,0,0)
   if (g_bRenderPaused)
   {
	   return;
   }
#endif

   //
   // Lock surface if needed
   //
   if (SDL_MUSTLOCK(gpScreenReal))
   {
      if (SDL_LockSurface(gpScreenReal) < 0)
         return;
   }

   if (!bScaleScreen)
   {
      screenRealHeight -= offset;
      screenRealY = offset / 2;
   }

#if PAL_HAS_SDL_GPU
   //
   // 高清画面下不用原版那种整屏上下错位：改成给高清层加震屏能量（随机方向、逐渐衰减，界面不跟着晃），
   // 力度受「特效强度」控制，关掉就不震。原版画面照原版。
   //
   if (lpRect == NULL && g_wShakeTime != 0 && gfUseGPU && VIDEO_HD_Shown())
   {
      VIDEO_HD_Shake(SDL_min(1.0f, 0.2f + 0.2f * g_wShakeLevel));
      g_wShakeTime--;
      fHDShake = TRUE;
   }
#endif

   if (lpRect != NULL)
   {
      dstrect.x = (SHORT)((INT)(lpRect->x) * gpScreenReal->w / gpScreen->w);
      dstrect.y = (SHORT)((INT)(screenRealY + lpRect->y) * screenRealHeight / gpScreen->h);
      dstrect.w = (WORD)((DWORD)(lpRect->w) * gpScreenReal->w / gpScreen->w);
      dstrect.h = (WORD)((DWORD)(lpRect->h) * screenRealHeight / gpScreen->h);

      VIDEO_BlitToScreenReal(gpScreen, (SDL_Rect *)lpRect, &dstrect);
   }
   else if (g_wShakeTime != 0 && !fHDShake)
   {
      //
      // Shake the screen
      //
      srcrect.x = 0;
      srcrect.y = 0;
      srcrect.w = gpScreen->w;
      srcrect.h = gpScreen->h - g_wShakeLevel;

      dstrect.x = 0;
      dstrect.y = screenRealY;
      dstrect.w = gpScreen->w * gpScreenReal->w / gpScreen->w;
      dstrect.h = (gpScreen->h - g_wShakeLevel) * screenRealHeight / gpScreen->h;

      if (g_wShakeTime & 1)
      {
         srcrect.y = g_wShakeLevel;
      }
      else
      {
         dstrect.y = (screenRealY + g_wShakeLevel) * screenRealHeight / gpScreen->h;
      }

      VIDEO_BlitToScreenReal(gpScreen, &srcrect, &dstrect);

      if (g_wShakeTime & 1)
      {
         dstrect.y = (screenRealY + screenRealHeight - g_wShakeLevel) * screenRealHeight / gpScreen->h;
      }
      else
      {
         dstrect.y = screenRealY;
      }

      dstrect.h = g_wShakeLevel * screenRealHeight / gpScreen->h;

      VIDEO_FillScreenRealBlack(&dstrect);

#if SDL_MAJOR_VERSION == 1 && SDL_MINOR_VERSION <= 2
      dstrect.x = dstrect.y = 0;
      dstrect.w = gpScreenReal->w;
      dstrect.h = gpScreenReal->h;
#endif
      g_wShakeTime--;
   }
   else
   {
      dstrect.x = 0;
      dstrect.y = screenRealY;
      dstrect.w = gpScreenReal->w;
      dstrect.h = screenRealHeight;

      VIDEO_BlitToScreenReal(gpScreen, NULL, &dstrect);

#if SDL_MAJOR_VERSION == 1 && SDL_MINOR_VERSION <= 2
      dstrect.x = dstrect.y = 0;
      dstrect.w = gpScreenReal->w;
      dstrect.h = gpScreenReal->h;
#endif
   }

#if SDL_VERSION_ATLEAST(2,0,0)
   VIDEO_ShowFrame();
#else
   SDL_UpdateRect(gpScreenReal, dstrect.x, dstrect.y, dstrect.w, dstrect.h);
#endif

   if (SDL_MUSTLOCK(gpScreenReal))
   {
	   SDL_UnlockSurface(gpScreenReal);
   }
}

VOID
VIDEO_SetPalette(
   SDL_Color        rgPalette[256]
)
/*++
  Purpose:

    Set the palette of the screen.

  Parameters:

    [IN]  rgPalette - array of 256 colors.

  Return value:

    None.

--*/
{
#if SDL_VERSION_ATLEAST(2,0,0)
   SDL_Rect rect;

   rect.x = 0;
   rect.y = 0;
   rect.w = gpScreen->w;
   rect.h = gpScreen->h;

   PAL_PushOrigin(0, 0);   // 整个画布
#if PAL_HAS_SDL_GPU
   if (gfUseGPU && !VIDEO_GPU_OnSetPalette(rgPalette))
   {
      VIDEO_UpdateScreen(&rect);
      PAL_PopOrigin();
      return;
   }
#endif

   SDL_SetPaletteColors(gpPalette, rgPalette, 0, 256);

   SDL_SetSurfacePalette(gpScreen, gpPalette);
   SDL_SetSurfacePalette(gpScreenBak, gpPalette);

   //
   // HACKHACK: need to invalidate gpScreen->map otherwise the palette
   // would not be effective during blit
   //
   SDL_SetSurfaceColorMod(gpScreen, 0, 0, 0);
   SDL_SetSurfaceColorMod(gpScreen, 0xFF, 0xFF, 0xFF);
   SDL_SetSurfaceColorMod(gpScreenBak, 0, 0, 0);
   SDL_SetSurfaceColorMod(gpScreenBak, 0xFF, 0xFF, 0xFF);

   VIDEO_UpdateScreen(&rect);
   PAL_PopOrigin();
#else
   SDL_SetPalette(gpScreen, SDL_LOGPAL | SDL_PHYSPAL, rgPalette, 0, 256);
   SDL_SetPalette(gpScreenBak, SDL_LOGPAL | SDL_PHYSPAL, rgPalette, 0, 256);
   SDL_SetPalette(gpScreenReal, SDL_LOGPAL | SDL_PHYSPAL, rgPalette, 0, 256);
# if defined(PAL_FORCE_UPDATE_ON_PALETTE_SET)
   {
      static UINT32 time = 0;
      if (SDL_GetTicks() - time > 50)
      {
	      SDL_UpdateRect(gpScreenReal, 0, 0, gpScreenReal->w, gpScreenReal->h);
	      time = SDL_GetTicks();
      }
   }
# endif
#endif
}

BOOL
VIDEO_SetPaletteFade(
   INT              iMode,
   const SDL_Color *rgPalette,
   const SDL_Color *rgPaletteTo,
   INT              iStep,
   BYTE             bColor
)
/*++
  Purpose:

    Show one step of a palette fade without working out the resulting palette, for
    backends that can do that themselves.

  Parameters:

    [IN]  iMode - one of the kPaletteFade values.

    [IN]  rgPalette - the palette to fade.

    [IN]  rgPaletteTo - the palette to fade to, for kPaletteFadeBlend.

    [IN]  iStep - how far the fade has gone; the meaning depends on the mode.

    [IN]  bColor - the palette entry to fade from or to, where the mode has one.

  Return value:

    TRUE if done. FALSE if the caller has to calculate the palette and set it.

--*/
{
#if PAL_HAS_SDL_GPU
   if (gfUseGPU && VIDEO_GPU_SetPaletteFade(iMode, rgPalette, rgPaletteTo, iStep, bColor))
   {
      SDL_Rect rect = { 0, 0, gpScreen->w, gpScreen->h };
      PAL_PushOrigin(0, 0);   // 整个画布
      VIDEO_UpdateScreen(&rect);
      PAL_PopOrigin();
      return TRUE;
   }
#endif
   return FALSE;
}

VOID
VIDEO_Blit(
   SDL_Surface    *lpSrc,
   const SDL_Rect *lpSrcRect,
   SDL_Surface    *lpDst,
   const SDL_Rect *lpDstRect
)
/*++
  Purpose:

    Copy an area between two surfaces.

  Parameters:

    [IN]  lpSrc - the surface to copy from.

    [IN]  lpSrcRect - the area to copy, NULL for the whole surface.

    [OUT] lpDst - the surface to copy to.

    [IN]  lpDstRect - where to copy to, NULL for the top left corner.

  Return value:

    None.

--*/
{
   SDL_Rect srcBuf, dstBuf;

   lpSrcRect = VIDEO_OriginRect(lpSrc, lpSrcRect, &srcBuf);
   lpDstRect = VIDEO_OriginRect(lpDst, lpDstRect, &dstBuf);
   if (!VIDEO_GPU_Blit(lpSrc, lpSrcRect, lpDst, lpDstRect))
   {
      //
      // SDL_BlitSurface changes the destination rectangle in some versions.
      //
      SDL_Rect dstrect;

      if (lpDstRect != NULL)
      {
         dstrect = *lpDstRect;
      }
      SDL_BlitSurface(lpSrc, (SDL_Rect *)lpSrcRect, lpDst, (lpDstRect != NULL) ? &dstrect : NULL);
   }
}

VOID
VIDEO_FillRect(
   SDL_Surface    *lpDst,
   const SDL_Rect *lpRect,
   BYTE            bColor
)
/*++
  Purpose:

    Fill an area of a surface with one color.

  Parameters:

    [OUT] lpDst - the surface.

    [IN]  lpRect - the area, NULL for the whole surface.

    [IN]  bColor - the color.

  Return value:

    None.

--*/
{
   SDL_Rect rectBuf;

   lpRect = VIDEO_OriginRect(lpDst, lpRect, &rectBuf);
   if (!VIDEO_GPU_Fill(lpDst, lpRect, bColor))
   {
      SDL_FillRect(lpDst, (SDL_Rect *)lpRect, bColor);
   }
}

VOID
VIDEO_FreeSurface(
   SDL_Surface    *lpSurface
)
{
#if PAL_HAS_SDL_GPU
   VIDEO_GPU_UnregisterSurface(lpSurface);
#endif
   SDL_FreeSurface(lpSurface);
}

VOID
VIDEO_Resize(
   INT             w,
   INT             h
)
/*++
  Purpose:

    This function is called when user resized the window.

  Parameters:

    [IN]  w - width of the window after resizing.

    [IN]  h - height of the window after resizing.

  Return value:

    None.

--*/
{
#if SDL_VERSION_ATLEAST(2,0,0)
   SDL_Rect rect;

#if PAL_HAS_SDL_GPU
   if (gfUseGPU)
   {
      VIDEO_GPU_SetupTouchArea(w, h);
   }
   else
#endif
   {
      if (gpTexture)
      {
         SDL_DestroyTexture(gpTexture);
      }

      gpTexture = gRenderBackend.CreateTexture(w, h);

      if (gpTexture == NULL)
      {
         TerminateOnError("Re-creating texture failed on window resize!\n");
      }
   }

   rect.x = 0;
   rect.y = 0;
   rect.w = gpScreen->w;
   rect.h = gpScreen->h;

   PAL_PushOrigin(0, 0);   // 整个画布
   VIDEO_UpdateScreen(&rect);
   PAL_PopOrigin();
#else
   DWORD                    flags;
   PAL_LARGE SDL_Color      palette[256];
   int                      i, bpp;

   //
   // Get the original palette.
   //
   if (gpScreenReal->format->palette != NULL)
   {
      for (i = 0; i < gpScreenReal->format->palette->ncolors; i++)
      {
         palette[i] = gpScreenReal->format->palette->colors[i];
      }
   }
   else i = 0;

   //
   // Create the screen surface.
   //
   flags = gpScreenReal->flags;
   bpp = gpScreenReal->format->BitsPerPixel;

   SDL_FreeSurface(gpScreenReal);
   gpScreenReal = SDL_SetVideoMode(w, h, bpp, flags);

   if (gpScreenReal == NULL)
   {
      //
      // Fall back to software windowed mode in default size.
      //
      gpScreenReal = SDL_SetVideoMode(PAL_DEFAULT_WINDOW_WIDTH, PAL_DEFAULT_WINDOW_HEIGHT, bpp, SDL_SWSURFACE);
   }

   SDL_SetPalette(gpScreenReal, SDL_PHYSPAL | SDL_LOGPAL, palette, 0, i);
   VIDEO_UpdateScreen(NULL);

   gpPalette = gpScreenReal->format->palette;
#endif
}

SDL_Color *
VIDEO_GetPalette(
   VOID
)
/*++
  Purpose:

    Get the current palette of the screen.

  Parameters:

    None.

  Return value:

    Pointer to the current palette.

--*/
{
#if PAL_HAS_SDL_GPU
   if (gfUseGPU)
   {
      VIDEO_GPU_ResolvePalette(gpPalette->colors);
   }
#endif
   return gpPalette->colors;
}

VOID
VIDEO_ToggleScaleScreen(
   VOID
)
/*++
  Purpose:

    Toggle scalescreen mode, only used in some platforms.

  Parameters:

    None.

  Return value:

    None.

--*/
{
   //
   // The SDL_GPU backend only shows the game at full height, which is why VIDEO_Startup()
   // does not use it for an unscaled screen either.
   //
   if (gfUseGPU)
   {
      return;
   }

   bScaleScreen = !bScaleScreen;
   VIDEO_Resize(PAL_DEFAULT_WINDOW_WIDTH, PAL_DEFAULT_WINDOW_HEIGHT);
   VIDEO_UpdateScreen(NULL);
}

VOID
VIDEO_ToggleFullscreen(
   VOID
)
/*++
  Purpose:

    Toggle fullscreen mode.

  Parameters:

    None.

  Return value:

    None.

--*/
{
#if SDL_VERSION_ATLEAST(2,0,0)
	if (gConfig.fFullScreen)
	{
		SDL_SetWindowFullscreen(gpWindow, 0);
		gConfig.fFullScreen = FALSE;
	}
	else
	{
		SDL_SetWindowFullscreen(gpWindow, SDL_WINDOW_FULLSCREEN_DESKTOP);
		gConfig.fFullScreen = TRUE;
	}
#else
   DWORD                    flags;
   PAL_LARGE SDL_Color      palette[256];
   int                      i, bpp;

   //
   // Get the original palette.
   //
   if (gpScreenReal->format->palette != NULL)
   {
      for (i = 0; i < gpScreenReal->format->palette->ncolors; i++)
      {
         palette[i] = gpScreenReal->format->palette->colors[i];
      }
   }

   //
   // Get the flags and bpp of the original screen surface
   //
   flags = gpScreenReal->flags;
   bpp = gpScreenReal->format->BitsPerPixel;

   if (flags & SDL_FULLSCREEN)
   {
      //
      // Already in fullscreen mode. Remove the fullscreen flag.
      //
      flags &= ~SDL_FULLSCREEN;
      flags |= SDL_RESIZABLE;
      SDL_ShowCursor(TRUE);
   }
   else
   {
      //
      // Not in fullscreen mode. Set the fullscreen flag.
      //
      flags |= SDL_FULLSCREEN;
      SDL_ShowCursor(FALSE);
   }

   //
   // Free the original screen surface
   //
   SDL_FreeSurface(gpScreenReal);

   //
   // ... and create a new one
   //
   if (gConfig.dwScreenWidth == 640 && gConfig.dwScreenHeight == 400 && (flags & SDL_FULLSCREEN))
   {
      gpScreenReal = SDL_SetVideoMode(640, 480, bpp, flags);
   }
   else if (gConfig.dwScreenWidth == 640 && gConfig.dwScreenHeight == 480 && !(flags & SDL_FULLSCREEN))
   {
      gpScreenReal = SDL_SetVideoMode(640, 400, bpp, flags);
   }
   else
   {
      gpScreenReal = SDL_SetVideoMode(gConfig.dwScreenWidth, gConfig.dwScreenHeight, bpp, flags);
   }

   VIDEO_SetPalette(palette);

   //
   // Update the screen
   //
   VIDEO_UpdateScreen(NULL);
#endif
}

VOID
VIDEO_ChangeDepth(
   INT             bpp
)
/*++
  Purpose:

    Change screen color depth.

  Parameters:

    [IN]  bpp - bits per pixel (0 = default).

  Return value:

    None.

--*/
{
#if !SDL_VERSION_ATLEAST(2,0,0)
   DWORD                    flags;
   int                      w, h;

   //
   // Get the flags and resolution of the original screen surface
   //
   flags = gpScreenReal->flags;
   w = gpScreenReal->w;
   h = gpScreenReal->h;

   //
   // Clear the screen surface.
   //
   SDL_FillRect(gpScreenReal, NULL, 0);

   //
   // Create the screen surface.
   //
   SDL_FreeSurface(gpScreenReal);
   gpScreenReal = SDL_SetVideoMode(w, h, (bpp == 0)?8:bpp, flags);

   if (gpScreenReal == NULL)
   {
      //
      // Fall back to software windowed mode in default size.
      //
      gpScreenReal = SDL_SetVideoMode(PAL_DEFAULT_WINDOW_WIDTH, PAL_DEFAULT_WINDOW_HEIGHT, (bpp == 0)?8:bpp, SDL_SWSURFACE);
   }

   gpPalette = gpScreenReal->format->palette;
#endif
}

VOID
VIDEO_CaptureNextFrame(
   const char *pszPath
)
/*++
  Purpose:

    在下一次呈现后把玩家看到的整帧存成 BMP（高清层开启时是高清帧）。供自动截图使用，
    只在 GPU 渲染时有效。

--*/
{
   if (gfUseGPU)
   {
      VIDEO_GPU_RequestCapture(pszPath);
   }
   else
   {
      UTIL_LogOutput(LOGLEVEL_ERROR, "VIDEO_CaptureNextFrame needs EnableGPU=1\n");
   }
}

VOID
VIDEO_SaveScreenshot(
   VOID
)
/*++
  Purpose:

    Save the screenshot of current screen to a BMP file.

  Parameters:

    None.

  Return value:

    None.

--*/
{
	char filename[80];
#ifdef _WIN32
	SYSTEMTIME st;
	GetLocalTime(&st);
	sprintf(filename, "%04d%02d%02d%02d%02d%02d%03d.bmp", st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond, st.wMilliseconds);
#elif !defined( GEKKO )
	struct timeval tv;
	struct tm *ptm;
	gettimeofday(&tv, NULL);
	ptm = localtime(&tv.tv_sec);
	sprintf(filename, "%04d%02d%02d%02d%02d%02d%03d.bmp", ptm->tm_year + 1900, ptm->tm_mon + 1, ptm->tm_mday, ptm->tm_hour, ptm->tm_min, ptm->tm_sec, (int)(tv.tv_usec / 1000));
#endif

	//
	// Save the screenshot.
	//
#if PAL_HAS_SDL_GPU
	if (gfUseGPU)
	{
		//
		// The screen is on the GPU, so the file gets a copy of its own. Palette fades on the
		// GPU leave the palette behind, so this first has to work out where it is now.
		//
		SDL_Surface *pCopy = SDL_CreateSurface(gpScreen->w, gpScreen->h, SDL_PIXELFORMAT_INDEX8);

		if (pCopy != NULL)
		{
			VIDEO_GPU_ResolvePalette(gpPalette->colors);
			VIDEO_UpdateSurfacePalette(pCopy);
			if (VIDEO_GPU_ReadSurface(gpScreen, (BYTE *)pCopy->pixels, pCopy->pitch))
			{
				SDL_SaveBMP(pCopy, PAL_CombinePath(0, gConfig.pszSavePath, filename));
			}
			SDL_FreeSurface(pCopy);
		}
		return;
	}
#endif
#if SDL_VERSION_ATLEAST(2,0,0)
	SDL_SaveBMP(gpScreen, PAL_CombinePath(0, gConfig.pszSavePath, filename));
#else
	SDL_SaveBMP(gpScreenReal, PAL_CombinePath(0, gConfig.pszSavePath, filename));
#endif
}

VOID
VIDEO_PumpShake(
   VOID
)
/*++
  事件循环每轮调一次：高清震屏还在晃时，游戏哪怕停着不画，也按约 60 帧/秒把当前画面再出一遍，
  让震动照常衰减、最后归位。
--*/
{
#if PAL_HAS_SDL_GPU && SDL_VERSION_ATLEAST(2,0,0)
   static Uint64 s_qwLast = 0;
   static int    s_iCost = 0;
   Uint64        now;

   if (!gfUseGPU || g_bRenderPaused) return;
   // 截图补帧：视频（AVI）播放中不补（帧由视频自己上屏，补帧会把游戏画面闪出来）
   if (!VIDEO_HD_ShakeActive() && !(VIDEO_HD_CapturePending() && SDL_GetTicks() - s_qwVideoFrame > 500)) return;
   now = SDL_GetTicks();
   if (now - s_qwLast < 16) return;
   //
   // 游戏正在等下一帧：补一帧要花的时间会拖过那一帧就不补。补帧只为特效顺滑，不能拖慢动画——
   // 手机上每次出帧要等屏幕刷新，原来每帧都拖一点，大招放完画面比音效慢约 1 秒（2026-12-12 玩家反馈）。
   //
   if (g_dwWaitUntil != 0 && SDL_TICKS_PASSED((DWORD)now + s_iCost, g_dwWaitUntil)) return;
   s_qwLast = now;
   VIDEO_ShowFrame();
   s_iCost = (s_iCost * 3 + (int)(SDL_GetTicks() - now) + 3) / 4;   // 最近几次补帧的平均耗时（毫秒）
#endif
}

VOID
VIDEO_ShakeScreen(
   WORD           wShakeTime,
   WORD           wShakeLevel
)
/*++
  Purpose:

    Set the screen shake time and level.

  Parameters:

    [IN]  wShakeTime - how many times should we shake the screen.

    [IN]  wShakeLevel - level of shaking.

  Return value:

    None.

--*/
{
   g_wShakeTime = wShakeTime;
   g_wShakeLevel = wShakeLevel;
}

VOID
VIDEO_SwitchScreen(
   WORD           wSpeed
)
/*++
  Purpose:

    Switch the screen from the backup screen buffer to the current screen buffer.
    NOTE: This will destroy the backup buffer.

  Parameters:

    [IN]  wSpeed - speed of fading (the larger value, the slower).

  Return value:

    None.

--*/
{
   int               i, j;
   const int         rgIndex[6] = {0, 3, 1, 5, 2, 4};
   SDL_Rect          dstrect;

   short             offset = 240 - 200;
   short             screenRealHeight = gpScreenReal->h;
   short             screenRealY = 0;

   if (!bScaleScreen)
   {
      screenRealHeight -= offset;
      screenRealY = offset / 2;
   }

   wSpeed++;
   wSpeed *= 10;

   for (i = 0; i < 6; i++)
   {
      if (!VIDEO_GPU_SwitchStep(gpScreen, gpScreenBak, rgIndex[i]))
      {
         for (j = rgIndex[i]; j < gpScreen->pitch * gpScreen->h; j += 6)
         {
            ((LPBYTE)(gpScreenBak->pixels))[j] = ((LPBYTE)(gpScreen->pixels))[j];
         }
      }

      //
      // Draw the backup buffer to the screen
      //
      dstrect.x = 0;
      dstrect.y = screenRealY;
      dstrect.w = gpScreenReal->w;
      dstrect.h = screenRealHeight;

	  if (SDL_MUSTLOCK(gpScreenReal))
	  {
		  if (SDL_LockSurface(gpScreenReal) < 0)
			  return;
	  }

      VIDEO_BlitToScreenReal(gpScreenBak, NULL, &dstrect);
#if SDL_VERSION_ATLEAST(2, 0, 0)
      VIDEO_ShowFrame();
#else
      SDL_UpdateRect(gpScreenReal, 0, 0, gpScreenReal->w, gpScreenReal->h);
#endif

	  if (SDL_MUSTLOCK(gpScreenReal))
	  {
		  SDL_UnlockSurface(gpScreenReal);
	  }

      UTIL_Delay(wSpeed);
   }
}

VOID
VIDEO_CrossFadeStep(
   SDL_Surface    *lpFrom,
   SDL_Surface    *lpTo,
   INT             iPhase,
   BOOL            fStep
)
/*++
  Purpose:

    Blend every sixth pixel of one 320x200 surface into another.

  Parameters:

    [IN]  lpFrom - the surface to blend from.

    [OUT] lpTo - the surface to blend into.

    [IN]  iPhase - which of the six sets of pixels to blend.

    [IN]  fStep - whether the brightness moves one step closer, or stays as it is.

  Return value:

    None.

--*/
{
   int  k;
   BYTE a, b;

   if (VIDEO_GPU_CrossFadeStep(lpFrom, lpTo, iPhase, fStep))
   {
      return;
   }

   for (k = iPhase; k < lpTo->pitch * lpTo->h; k += 6)
   {
      a = ((LPBYTE)(lpFrom->pixels))[k];
      b = ((LPBYTE)(lpTo->pixels))[k];

      if (fStep)
      {
         if ((a & 0x0F) > (b & 0x0F))
         {
            b++;
         }
         else if ((a & 0x0F) < (b & 0x0F))
         {
            b--;
         }
      }

      ((LPBYTE)(lpTo->pixels))[k] = ((a & 0xF0) | (b & 0x0F));
   }
}

VOID
VIDEO_FadeScreen(
   WORD           wSpeed
)
/*++
  Purpose:

    Fade from the backup screen buffer to the current screen buffer.
    NOTE: This will destroy the backup buffer.

  Parameters:

    [IN]  wSpeed - speed of fading (the larger value, the slower).

  Return value:

    None.

--*/
{
   int               i, j;
   DWORD             time;
   const int         rgIndex[6] = {0, 3, 1, 5, 2, 4};
   SDL_Rect          dstrect;
   short             offset = 240 - 200;
   short             screenRealHeight = gpScreenReal->h;
   short             screenRealY = 0;

   //
   // Lock surface if needed
   //
   if (SDL_MUSTLOCK(gpScreenReal))
   {
      if (SDL_LockSurface(gpScreenReal) < 0)
         return;
   }

   if (!bScaleScreen)
   {
      screenRealHeight -= offset;
      screenRealY = offset / 2;
   }

   time = SDL_GetTicks();

   wSpeed++;
   wSpeed *= 10;

   for (i = 0; i < 12; i++)
   {
      for (j = 0; j < 6; j++)
      {
         PAL_ProcessEvent();
         while (!SDL_TICKS_PASSED(SDL_GetTicks(), time))
         {
            PAL_ProcessEvent();
            SDL_Delay(5);
         }
         time = SDL_GetTicks() + wSpeed;

         //
         // Blend the pixels in the 2 buffers, and put the result into the
         // backup buffer
         //
         VIDEO_CrossFadeStep(gpScreen, gpScreenBak, rgIndex[j], i > 0);

         //
         // Draw the backup buffer to the screen
         //
#if PAL_HAS_SDL_GPU
         if (g_wShakeTime != 0 && gfUseGPU && VIDEO_HD_Shown())
         {
            VIDEO_HD_Shake(SDL_min(1.0f, 0.2f + 0.2f * g_wShakeLevel));   // 高清画面走新震屏，见 VIDEO_UpdateScreen
            g_wShakeTime--;
            dstrect.x = 0;
            dstrect.y = screenRealY;
            dstrect.w = gpScreenReal->w;
            dstrect.h = screenRealHeight;
            VIDEO_BlitToScreenReal(gpScreenBak, NULL, &dstrect);
            VIDEO_ShowFrame();
         }
         else
#endif
         if (g_wShakeTime != 0)
         {
            //
            // Shake the screen
            //
            SDL_Rect srcrect, dstrect;

            srcrect.x = 0;
            srcrect.y = 0;
            srcrect.w = gpScreen->w;
            srcrect.h = gpScreen->h - g_wShakeLevel;

            dstrect.x = 0;
            dstrect.y = screenRealY;
            dstrect.w = gpScreen->w * gpScreenReal->w / gpScreen->w;
            dstrect.h = (gpScreen->h - g_wShakeLevel) * screenRealHeight / gpScreen->h;

            if (g_wShakeTime & 1)
            {
               srcrect.y = g_wShakeLevel;
            }
            else
            {
               dstrect.y = (screenRealY + g_wShakeLevel) * screenRealHeight / gpScreen->h;
            }

            VIDEO_BlitToScreenReal(gpScreenBak, &srcrect, &dstrect);

            if (g_wShakeTime & 1)
            {
               dstrect.y = (screenRealY + screenRealHeight - g_wShakeLevel) * screenRealHeight / gpScreen->h;
            }
            else
            {
               dstrect.y = screenRealY;
            }

            dstrect.h = g_wShakeLevel * screenRealHeight / gpScreen->h;

            VIDEO_FillScreenRealBlack(&dstrect);
#if SDL_VERSION_ATLEAST(2, 0, 0)
            VIDEO_ShowFrame();
#else
			SDL_UpdateRect(gpScreenReal, 0, 0, gpScreenReal->w, gpScreenReal->h);
#endif
            g_wShakeTime--;
         }
         else
         {
            dstrect.x = 0;
            dstrect.y = screenRealY;
            dstrect.w = gpScreenReal->w;
            dstrect.h = screenRealHeight;

            VIDEO_BlitToScreenReal(gpScreenBak, NULL, &dstrect);
#if SDL_VERSION_ATLEAST(2, 0, 0)
            VIDEO_ShowFrame();
#else
            SDL_UpdateRect(gpScreenReal, 0, 0, gpScreenReal->w, gpScreenReal->h);
#endif
         }
      }
   }

   if (SDL_MUSTLOCK(gpScreenReal))
   {
      SDL_UnlockSurface(gpScreenReal);
   }

   //
   // Draw the result buffer to the screen as the final step
   //
   VIDEO_UpdateScreen(NULL);
}

const char *
VIDEO_GetGPUDriverName(
   VOID
)
/*++
  Purpose:

    Get the name of the SDL_GPU driver drawing the game, such as "vulkan".

  Parameters:

    None.

  Return value:

    The name, or NULL if the game draws through the SDL renderer or OpenGL.

--*/
{
#if PAL_HAS_SDL_GPU
   if (gfUseGPU)
   {
      return VIDEO_GPU_GetDriverName();
   }
#endif
   return NULL;
}

void
VIDEO_SetWindowTitle(
	const char*     pszTitle
)
/*++
  Purpose:

    Set the caption of the window.

  Parameters:

    [IN]  pszTitle - the new caption of the window.

  Return value:

    None.

--*/
{
#if SDL_VERSION_ATLEAST(2,0,0)
	SDL_SetWindowTitle(gpWindow, PAL_CONVERT_UTF8(pszTitle));
#else
	SDL_WM_SetCaption(pszTitle, NULL);
#endif
}

SDL_Surface *
VIDEO_CreateCompatibleSurface(
	SDL_Surface    *pSource
)
{
	return VIDEO_CreateCompatibleSizedSurface(pSource, NULL);
}

SDL_Surface *
VIDEO_CreateCompatibleSizedSurface(
	SDL_Surface    *pSource,
	const SDL_Rect *pSize
)
/*++
  Purpose:

    Create a surface that compatible with the source surface.

  Parameters:

    [IN]  pSource   - the source surface from which attributes are taken.
    [IN]  pSize     - the size (width & height) of the created surface.

  Return value:

    None.

--*/
{
	//
	// Create the surface
	//
#if SDL_VERSION_ATLEAST(3,0,0)
    int w = pSize ? pSize->w : pSource->w;
    int h = pSize ? pSize->h : pSource->h;
    SDL_Surface* dest = gfUseGPU ? VIDEO_GPU_CreateSurface(w, h)
        : SDL_CreateSurface(w, h, SDL_GetPixelFormatDetails(pSource->format)->format);

    //
    // The GPU holds the only copy of a surface, and without one the game would go on with
    // pictures quietly missing.
    //
    if (dest == NULL && gfUseGPU)
    {
        TerminateOnError("Could not create a surface on the GPU: %s\n", SDL_GetError());
    }
#else
	SDL_Surface *dest = SDL_CreateRGBSurface(pSource->flags,
		pSize ? pSize->w : pSource->w,
		pSize ? pSize->h : pSource->h,
		pSource->format->BitsPerPixel,
		pSource->format->Rmask, pSource->format->Gmask,
		pSource->format->Bmask, pSource->format->Amask);
#endif

	if (dest)
	{
		VIDEO_UpdateSurfacePalette(dest);
	}

	return dest;
}

SDL_Surface *
VIDEO_DuplicateSurface(
	SDL_Surface    *pSource,
	const SDL_Rect *pRect
)
/*++
  Purpose:

    Duplicate the selected area from the source surface into new surface.

  Parameters:

    [IN]  pSource - the source surface.
	[IN]  pRect   - the area to be duplicated, NULL for entire surface.

  Return value:

    None.

--*/
{
	SDL_Surface* dest = VIDEO_CreateCompatibleSizedSurface(pSource, pRect);

	if (dest)
	{
		VIDEO_CopySurface(pSource, pRect, dest, NULL);
	}

	return dest;
}

void
VIDEO_UpdateSurfacePalette(
	SDL_Surface    *pSurface
)
/*++
  Purpose:

    Use the global palette to update the palette of pSurface.

  Parameters:

    [IN]  pSurface - the surface whose palette should be updated.

  Return value:

    None.

--*/
{
#if SDL_VERSION_ATLEAST(2, 0, 0)
	SDL_SetSurfacePalette(pSurface, gpPalette);
#else
	if (gpPalette != NULL)
	{
		SDL_SetPalette(pSurface, SDL_PHYSPAL | SDL_LOGPAL, gpPalette->colors, 0, 256);
	}
#endif
}

#if PAL_HAS_SDL_GPU && SDL_VERSION_ATLEAST(2, 0, 0)
static SDL_Surface *
VIDEO_AmbientCompose(
   SDL_Surface    *pSurface
)
/*++
  AVI 帧（288x180，16:10）直接上屏时会被拉伸到画布比例（iPhone 上横向胖 1.35 倍）。
  画布不是 320x200 时，在 CPU 上拼一张「画布比例」的图：帧按原比例缩放进安全区居中，
  四周用画面镜像延伸 + 模糊 + 越远越暗铺满（与过场 RNG 的 present_hd.frag u_amb 同一思路）。
  分辨率按安全区 2 倍（640x400），帧双线性放大。返回内部缓存的表面；不需要时返回 NULL。
--*/
{
   static SDL_Surface *pOut = NULL, *pTmp = NULL;
   static Uint32      *pAcc = NULL;
   const int           K = 2;
   int                 W = g_iCanvasW * K, H = g_iCanvasH * K;
   int                 SH = PAL_SAFE_HEIGHT * K;
   int                 x, y, fw, fh, fx, fy, R;
   SDL_Surface        *pSrc;

   if (g_iCanvasW == PAL_SAFE_WIDTH && g_iCanvasH == PAL_SAFE_HEIGHT) return NULL;
   if (pOut == NULL || pOut->w != W || pOut->h != H)
   {
      if (pOut) SDL_DestroySurface(pOut);
      if (pTmp) SDL_DestroySurface(pTmp);
      pOut = SDL_CreateSurface(W, H, SDL_PIXELFORMAT_XRGB8888);
      pTmp = SDL_CreateSurface(W, H, SDL_PIXELFORMAT_XRGB8888);
      SDL_free(pAcc);
      pAcc = (Uint32 *)SDL_malloc(sizeof(Uint32) * 3 * (W + 1) * 2);
      if (!pOut || !pTmp || !pAcc) return NULL;
   }
   pSrc = SDL_ConvertSurface(pSurface, SDL_PIXELFORMAT_XRGB8888);
   if (pSrc == NULL) return NULL;

   //
   // 帧在安全区里按原比例最大化居中
   //
   //
   // 用户要真满屏（2026-12-11）：帧等比放大到盖满整张画布、居中裁掉溢出（不再按安全区放、四周模糊铺底）。
   // 这样帧覆盖全部像素，下面的镜像模糊分支不会被走到；保留它以防帧比例特殊时有缝。
   //
   if (pSrc->w * H < pSrc->h * W) { fw = W; fh = (W * pSrc->h + pSrc->w - 1) / pSrc->w; }
   else { fh = H; fw = (H * pSrc->w + pSrc->h - 1) / pSrc->h; }
   fx = (W - fw) / 2;
   fy = (H - fh) / 2;

   //
   // 1. 整张画布：每个像素镜像回帧内取色（双线性），先写到 pTmp
   //
   for (y = 0; y < H; y++)
   {
      Uint32 *row = (Uint32 *)((Uint8 *)pTmp->pixels + y * pTmp->pitch);
      int     my = y < fy ? fy + (fy - y) * 85 / 100 : (y >= fy + fh ? fy + fh - 1 - (y - (fy + fh)) * 85 / 100 : y);
      if (my < fy) my = fy;
      if (my > fy + fh - 1) my = fy + fh - 1;
      for (x = 0; x < W; x++)
      {
         int    mx = x < fx ? fx + (fx - x) * 85 / 100 : (x >= fx + fw ? fx + fw - 1 - (x - (fx + fw)) * 85 / 100 : x);
         float  u, v;
         int    u0, v0, u1, v1, c;
         float  du, dv;
         Uint32 p00, p01, p10, p11, out = 0;
         if (mx < fx) mx = fx;
         if (mx > fx + fw - 1) mx = fx + fw - 1;
         u = ((mx - fx) + 0.5f) * pSrc->w / fw - 0.5f;
         v = ((my - fy) + 0.5f) * pSrc->h / fh - 0.5f;
         if (u < 0) u = 0;
         if (v < 0) v = 0;
         u0 = (int)u; v0 = (int)v;
         u1 = SDL_min(u0 + 1, pSrc->w - 1); v1 = SDL_min(v0 + 1, pSrc->h - 1);
         du = u - u0; dv = v - v0;
         p00 = ((Uint32 *)((Uint8 *)pSrc->pixels + v0 * pSrc->pitch))[u0];
         p01 = ((Uint32 *)((Uint8 *)pSrc->pixels + v0 * pSrc->pitch))[u1];
         p10 = ((Uint32 *)((Uint8 *)pSrc->pixels + v1 * pSrc->pitch))[u0];
         p11 = ((Uint32 *)((Uint8 *)pSrc->pixels + v1 * pSrc->pitch))[u1];
         for (c = 0; c < 24; c += 8)
         {
            float a = ((p00 >> c) & 255) * (1 - du) + ((p01 >> c) & 255) * du;
            float b = ((p10 >> c) & 255) * (1 - du) + ((p11 >> c) & 255) * du;
            out |= ((Uint32)(a * (1 - dv) + b * dv + 0.5f) & 255) << c;
         }
         row[x] = out;
      }
   }

   //
   // 2. 帧外：横、竖两遍滑动平均模糊（半径随画布大小），再按离帧的距离压暗；帧内原样
   //
   R = 10 * K;
   SDL_BlitSurface(pTmp, NULL, pOut, NULL);
   for (y = 0; y < H; y++)
   {
      Uint32 *src = (Uint32 *)((Uint8 *)pTmp->pixels + y * pTmp->pitch);
      Uint32 *dst = (Uint32 *)((Uint8 *)pOut->pixels + y * pOut->pitch);
      Uint32  sr = 0, sg = 0, sb = 0;
      int     n = 2 * R + 1;
      for (x = -R; x <= R; x++)
      {
         Uint32 p = src[SDL_clamp(x, 0, W - 1)];
         sr += (p >> 16) & 255; sg += (p >> 8) & 255; sb += p & 255;
      }
      for (x = 0; x < W; x++)
      {
         dst[x] = ((sr / n) << 16) | ((sg / n) << 8) | (sb / n);
         {
            Uint32 pa = src[SDL_clamp(x + R + 1, 0, W - 1)], pr = src[SDL_clamp(x - R, 0, W - 1)];
            sr += ((pa >> 16) & 255) - ((pr >> 16) & 255);
            sg += ((pa >> 8) & 255) - ((pr >> 8) & 255);
            sb += (pa & 255) - (pr & 255);
         }
      }
   }
   for (x = 0; x < W; x++)
   {
      Uint32 sr = 0, sg = 0, sb = 0;
      int    n = 2 * R + 1;
      for (y = -R; y <= R; y++)
      {
         Uint32 p = ((Uint32 *)((Uint8 *)pOut->pixels + SDL_clamp(y, 0, H - 1) * pOut->pitch))[x];
         sr += (p >> 16) & 255; sg += (p >> 8) & 255; sb += p & 255;
      }
      for (y = 0; y < H; y++)
      {
         Uint32 *dst = (Uint32 *)((Uint8 *)pTmp->pixels + y * pTmp->pitch);
         int     ddx = x < fx ? fx - x : (x >= fx + fw ? x - (fx + fw - 1) : 0);
         int     ddy = y < fy ? fy - y : (y >= fy + fh ? y - (fy + fh - 1) : 0);
         float   dist = SDL_min(1.0f, SDL_sqrtf((float)(ddx * ddx + ddy * ddy)) / (0.45f * SH));
         float   k = 0.92f + (0.55f - 0.92f) * dist * dist * (3 - 2 * dist);
         if (ddx == 0 && ddy == 0)
         {
            // 帧内：保留第 1 步的清晰像素（pTmp 原样）
         }
         else
         {
            dst[x] = ((Uint32)(sr / n * k) << 16) | ((Uint32)(sg / n * k) << 8) | (Uint32)(sb / n * k);
         }
         {
            Uint32 pa = ((Uint32 *)((Uint8 *)pOut->pixels + SDL_clamp(y + R + 1, 0, H - 1) * pOut->pitch))[x];
            Uint32 pr = ((Uint32 *)((Uint8 *)pOut->pixels + SDL_clamp(y - R, 0, H - 1) * pOut->pitch))[x];
            sr += ((pa >> 16) & 255) - ((pr >> 16) & 255);
            sg += ((pa >> 8) & 255) - ((pr >> 8) & 255);
            sb += (pa & 255) - (pr & 255);
         }
      }
   }
   SDL_DestroySurface(pSrc);
   return pTmp;
}
#endif

VOID
VIDEO_DrawVideoFrame(
   SDL_Surface    *pSurface,
   LPCSTR          lpszAvi,
   int             iFrame
)
/*++
  视频（AVI）一帧上屏：美术包里有这帧的高清图（avi/<名>/<帧>.jpg）就直接按高清分辨率上屏（已裁成画布比例，
  不走 VIDEO_AmbientCompose——那里按安全区 2 倍拼图，会把高清帧缩回 640 宽）；没有就照旧放原版帧。
--*/
{
#if PAL_HAS_SDL_GPU && SDL_VERSION_ATLEAST(2, 0, 0)
   if (gfUseGPU && !g_bRenderPaused && !g_bAppInBackground)
   {
      SDL_Surface *pHD = VIDEO_HD_AVIFrame(lpszAvi, iFrame);
      if (pHD != NULL)
      {
         s_qwVideoFrame = SDL_GetTicks();
         VIDEO_HD_CaptureSurface(pHD);
         VIDEO_GPU_PresentSurface(pHD);
         return;
      }
   }
#endif
   VIDEO_DrawSurfaceToScreen(pSurface);
}

VOID
VIDEO_DrawSurfaceToScreen(
    SDL_Surface    *pSurface
)
/*++
  Purpose:

    Draw a surface directly to screen.

  Parameters:

    [IN]  pSurface - the surface which needs to be drawn to screen.

  Return value:

    None.

--*/
{
#if SDL_VERSION_ATLEAST(2, 0, 0)
   //
   // Draw the surface to screen.
   //
   if (g_bRenderPaused || g_bAppInBackground)
   {
      return;
   }
#if PAL_HAS_SDL_GPU
   if (gfUseGPU)
   {
      SDL_Surface *pAmb = VIDEO_AmbientCompose(pSurface);   // 满屏画布：按比例放进安全区 + 四周铺底
      s_qwVideoFrame = SDL_GetTicks();
      VIDEO_HD_CaptureSurface(pAmb ? pAmb : pSurface);
      VIDEO_GPU_PresentSurface(pAmb ? pAmb : pSurface);
      return;
   }
#endif
   SDL_BlitScaled(pSurface, NULL, gpScreenReal, NULL);
   VIDEO_ShowFrame();
#else
   SDL_Surface   *pCompatSurface;
   SDL_Rect       rect;

   rect.x = rect.y = 0;
   rect.w = pSurface->w;
   rect.h = pSurface->h;

   pCompatSurface = VIDEO_CreateCompatibleSizedSurface(gpScreenReal, &rect);

   //
   // First convert the surface to compatible format.
   //
   SDL_BlitSurface(pSurface, NULL, pCompatSurface, NULL);

   //
   // Draw the surface to screen.
   //
   SDL_SoftStretch(pCompatSurface, NULL, gpScreenReal, NULL);

   SDL_UpdateRect(gpScreenReal, 0, 0, gpScreenReal->w, gpScreenReal->h);
   SDL_FreeSurface(pCompatSurface);
#endif
}
