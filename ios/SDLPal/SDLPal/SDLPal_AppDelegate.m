/*
  Simple DirectMedia Layer
  Copyright (C) 1997-2016 Sam Lantinga <slouken@libsdl.org>

  This software is provided 'as-is', without any express or implied
  warranty.  In no event will the authors be held liable for any damages
  arising from the use of this software.

  Permission is granted to anyone to use this software for any purpose,
  including commercial applications, and to alter it and redistribute it
  freely, subject to the following restrictions:

  1. The origin of this software must not be misrepresented; you must not
     claim that you wrote the original software. If you use this software
     in a product, an acknowledgment in the product documentation would be
     appreciated but is not required.
  2. Altered source versions must be plainly marked as such, and must not be
     misrepresented as being the original software.
  3. This notice may not be removed or altered from any source distribution.
*/
#include "../src/SDL_internal.h"

#if SDL_VIDEO_DRIVER_UIKIT

#include "../src/video/SDL_sysvideo.h"
#include "sdl_compat.h"

#import "SDLPal_AppDelegate.h"
#import "SettingsTableViewController.h"

#ifdef main
#undef main
#endif

#include "palcfg.h"
#include "util.h"
#include "PALInstaller.inc"

static int forward_argc;
static char **forward_argv;
static int exit_status;

int sdlpal_main(int argc, char **argv)
{
    int i;

    /* store arguments */
    forward_argc = argc;
    forward_argv = (char **)malloc((argc+1) * sizeof(char *));
    for (i = 0; i < argc; i++) {
        forward_argv[i] = malloc( (strlen(argv[i])+1) * sizeof(char));
        strcpy(forward_argv[i], argv[i]);
    }
    forward_argv[i] = NULL;

    /* Give over control to run loop, SDLPalAppDelegate will handle most things from here */
    @autoreleasepool {
        UIApplicationMain(argc, argv, nil, [SDLPalAppDelegate getAppDelegateClassName]);
    }

    /* free the memory we used to hold copies of argc and argv */
    for (i = 0; i < forward_argc; i++) {
        free(forward_argv[i]);
    }
    free(forward_argv);

    return exit_status;
}

@interface SDLPalAppDelegate ()
/** in settings or in game? */
@property (nonatomic) BOOL isInGame;
@property (nonatomic) BOOL isInstalling;

@end

@implementation SDLPalAppDelegate

/* convenience method */
+ (id)sharedAppDelegate
{
    /* the delegate is set in UIApplicationMain(), which is guaranteed to be
     * called before this method */
    return [UIApplication sharedApplication].delegate;
}

+ (NSString *)getAppDelegateClassName
{
    /* subclassing notice: when you subclass this appdelegate, make sure to add
     * a category to override this method and return the actual name of the
     * delegate */
    return @"SDLPalAppDelegate";
}

- (void)postFinishLaunch
{
    /* run the user's application, passing argc and argv */
    SDL_SetiOSEventPump(SDL_TRUE);
    exit_status = SDL_main(forward_argc, forward_argv);
    SDL_SetiOSEventPump(SDL_FALSE);

    /* exit, passing the return status from the user's application */
    /* We don't actually exit to support applications that do setup in their
     * main function and then allow the Cocoa event loop to run. */
    /* exit(exit_status); */
    [self restart];
}

#undef SDL_IPHONE_LAUNCHSCREEN

- (void)launchGame {
    self.isInGame = YES;
    
    SDL_SetMainReady();
    [self performSelector:@selector(postFinishLaunch) withObject:nil afterDelay:0.0];
    [self.window setBackgroundColor:[UIColor blackColor]];
}

- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)launchOptions
{
    // iOS Files app will not show other app with no file inside documents. Create placeholder if needed.
    NSFileManager *fileMgr = [NSFileManager defaultManager];
    NSString *docPath = [NSString stringWithUTF8String:UTIL_SavePath()];   // 单文件 IPA 里 BasePath 是只读的 App 包
    NSString *placeholderPath =[NSString stringWithFormat:@"%@/placeholder", docPath];
    NSError *err = nil;
    NSArray *contents = [fileMgr contentsOfDirectoryAtPath:docPath error:&err];
    if( contents == nil || contents.count == 0 )
        [fileMgr createFileAtPath:placeholderPath contents:nil attributes:nil];
    else
        if( [fileMgr fileExistsAtPath:placeholderPath] )
            [fileMgr removeItemAtPath:placeholderPath error:&err];

    // 单文件 IPA：Documents 里没有配置就放默认配置（中文文本、OGG 音乐、GPU 等）
    NSString *cfg = [docPath stringByAppendingPathComponent:@"sdlpal.cfg"];
    NSString *def = [[[NSBundle mainBundle] resourcePath] stringByAppendingPathComponent:@"game/sdlpal.cfg.default"];
    if (![fileMgr fileExistsAtPath:cfg] && [fileMgr fileExistsAtPath:def])
        [fileMgr copyItemAtPath:def toPath:cfg error:nil];

    // 清掉老装法拷进 Documents 的数据（2026-12-12 用户同意删）：App 包自带 game/ 时，Documents 里和它同名的游戏文件、
    // 旧美术包 hd2d 都不会再被读到。存档 *.rpg、配置、日志、画面设置不在 game/ 里，不会删
    NSString *bundleGame = [[[NSBundle mainBundle] resourcePath] stringByAppendingPathComponent:@"game"];
    if ([fileMgr fileExistsAtPath:[bundleGame stringByAppendingPathComponent:@"Sss.mkf"]]) {
        NSMutableArray *old = [[fileMgr contentsOfDirectoryAtPath:bundleGame error:nil] mutableCopy];
        [old addObjectsFromArray:@[@"hd2d", @"dtest"]];
        for (NSString *name in old) {
            if ([name hasSuffix:@".default"] || [name isEqualToString:@"sdlpal.cfg"]) continue;
            NSString *p = [docPath stringByAppendingPathComponent:name];
            if ([fileMgr fileExistsAtPath:p]) {
                // 先改名挪开（瞬间），后台再删：旧 hd2d 有 9 万多个文件，同步删会卡住启动
                NSString *t = [NSTemporaryDirectory() stringByAppendingPathComponent:[NSString stringWithFormat:@"old_%@_%u", name, arc4random()]];
                if ([fileMgr moveItemAtPath:p toPath:t error:nil])
                    dispatch_async(dispatch_get_global_queue(QOS_CLASS_BACKGROUND, 0), ^{ [[NSFileManager new] removeItemAtPath:t error:nil]; });
                else
                    [fileMgr removeItemAtPath:p error:nil];
            }
        }
    }

    if ([PALInstaller needsInstall]) {
        [self runInstaller];
    } else {
        [self restart];
    }
    return YES;
}

- (void)runInstaller {
    self.isInstalling = YES;
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    PALInstallViewController *vc = [PALInstallViewController new];
    self.window.rootViewController = vc;
    [self.window makeKeyAndVisible];
    [UIApplication sharedApplication].idleTimerDisabled = YES;      // 转换中别锁屏
    __weak typeof(self) ws = self;
    [PALInstaller installWithProgress:^(double f) { vc.fraction = f; } done:^(BOOL ok, NSString *err) {
        [UIApplication sharedApplication].idleTimerDisabled = NO;
        if (ok) {
            ws.isInstalling = NO;
            ws.window.hidden = YES;
            ws.window = nil;
            [ws restart];
            return;
        }
        UIAlertController *a = [UIAlertController alertControllerWithTitle:@"资料展开没有完成" message:err
                                                            preferredStyle:UIAlertControllerStyleAlert];
        [a addAction:[UIAlertAction actionWithTitle:@"重试" style:UIAlertActionStyleDefault handler:^(UIAlertAction *x) {
            [ws runInstaller];
        }]];
        [vc presentViewController:a animated:YES completion:nil];
    }];
}
- (void)restart {
    PAL_LoadConfig(YES);
    const char *cachePath = UTIL_CachePath();
    if( getppid() != 1)
        NSLog(@"cache path:%s",cachePath);
    BOOL crashed = [[NSFileManager defaultManager] fileExistsAtPath:[NSString stringWithFormat:@"%s/running", cachePath]];
    // pal98-hd：iOS 上用户通常上滑划掉 App，「上次没正常退出」几乎每次都成立；原来据此每次都先弹设置页。
    // 改成只在配置要求时进设置页（crashed 仅记日志）。
    if (crashed) NSLog(@"previous run did not exit cleanly");
    if( gConfig.fLaunchSetting ) {
        self.isInGame = NO;
        
        self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
        SettingsTableViewController *vc = [[SettingsTableViewController alloc] initWithStyle:UITableViewStyleGrouped];
        self.window.rootViewController = [[UINavigationController alloc] initWithRootViewController:vc];
        [self.window makeKeyAndVisible];
    }else{
        [self launchGame];
    }
}

#if !TARGET_OS_TV
- (UIInterfaceOrientationMask)application:(UIApplication *)application supportedInterfaceOrientationsForWindow:(UIWindow *)window {
    // if in game.only support landscape
    return (self.isInGame || self.isInstalling) ? UIInterfaceOrientationMaskLandscape : UIInterfaceOrientationMaskAll;
}
#endif

@end

#endif /* SDL_VIDEO_DRIVER_UIKIT */

/* vi: set ts=4 sw=4 expandtab: */
