//
// 系统图片解码，iOS 和 Mac 共用（ios/SDLPal/SDLPal/util.mm、macos/util.mm 包含它；开不开 ARC 都能编）。
//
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
