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

@interface SDLPalAppDelegate () <UIDocumentPickerDelegate>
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

    [self cleanOldDocuments];
    [self startOrImport];
    return YES;
}

- (void)cleanOldDocuments {
    // 清掉老装法拷进 Documents 的数据（2026-12-12 用户同意删）：游戏文件现在在 Application Support/game，
    // Documents 里和它同名的旧游戏文件、旧美术包 hd2d 不会再被读到。存档 *.rpg、配置、日志、画面设置、资源包不删
    NSFileManager *fileMgr = [NSFileManager defaultManager];
    NSString *docPath = [NSString stringWithUTF8String:UTIL_SavePath()];
    NSString *gameDir = [PALInstaller gameDir];
    if (![fileMgr fileExistsAtPath:[gameDir stringByAppendingPathComponent:@"Sss.mkf"]]) return;
    NSMutableArray *old = [[fileMgr contentsOfDirectoryAtPath:gameDir error:nil] mutableCopy];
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

- (void)startOrImport {
    // App 和资源包分开分发（2026-12-12 用户）：文稿 / 收件箱里有新版本的资源包就装；装好了就进游戏；都没有就请玩家导入
    NSURL *pending = [PALInstaller pendingPack];
    NSString *pv = pending ? [PALInstaller versionOfPack:pending] : nil;
    if (pv && (![PALInstaller isInstalled] || ![pv isEqualToString:[PALInstaller installedVersion]])) {
        [self runInstallerWith:pending];
    } else if ([PALInstaller isInstalled]) {
        [self ensureConfig];
        [self restart];
    } else {
        [self showImport:@"需要导入资源包才能开始游戏"];
    }
}

- (void)ensureConfig {
    // Documents 里没有配置就放默认配置（中文文本、OGG 音乐、GPU 等；随资源包来，在 game/sdlpal.cfg.default）
    NSFileManager *fm = [NSFileManager defaultManager];
    NSString *cfg = [[NSString stringWithUTF8String:UTIL_SavePath()] stringByAppendingPathComponent:@"sdlpal.cfg"];
    NSString *def = [[PALInstaller gameDir] stringByAppendingPathComponent:@"sdlpal.cfg.default"];
    if (![fm fileExistsAtPath:cfg] && [fm fileExistsAtPath:def]) [fm copyItemAtPath:def toPath:cfg error:nil];
}

- (PALInstallViewController *)installScreen {
    self.isInstalling = YES;
    if (![self.window.rootViewController isKindOfClass:[PALInstallViewController class]]) {
        self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
        self.window.rootViewController = [PALInstallViewController new];
        [self.window makeKeyAndVisible];
    }
    return (PALInstallViewController *)self.window.rootViewController;
}

- (void)showImport:(NSString *)message {
    PALInstallViewController *vc = [self installScreen];
    __weak typeof(self) ws = self;
    [vc showImport:message onPick:^{
        UIDocumentPickerViewController *pk = [[UIDocumentPickerViewController alloc]
            initWithDocumentTypes:@[@"com.jhz.pal98hd.pak", @"public.zip-archive", @"public.data"] inMode:UIDocumentPickerModeOpen];
        pk.delegate = (id<UIDocumentPickerDelegate>)ws;
        pk.allowsMultipleSelection = NO;
        [ws.window.rootViewController presentViewController:pk animated:YES completion:nil];
    }];
}

- (void)documentPicker:(UIDocumentPickerViewController *)controller didPickDocumentsAtURLs:(NSArray<NSURL *> *)urls {
    if (urls.firstObject) [self runInstallerWith:urls.firstObject];
}

- (BOOL)application:(UIApplication *)app openURL:(NSURL *)url options:(NSDictionary<UIApplicationOpenURLOptionsKey, id> *)options {
    // 「文件」App 里点资源包、隔空投送：在导入页就直接装；游戏中先存进文稿，下次启动时装
    if (self.isInGame) {
        BOOL scoped = [url startAccessingSecurityScopedResource];
        NSString *doc = [NSString stringWithUTF8String:UTIL_SavePath()];
        NSString *dst = [doc stringByAppendingPathComponent:url.lastPathComponent];
        if (![url.path hasPrefix:doc]) {
            [[NSFileManager defaultManager] removeItemAtPath:dst error:nil];
            [[NSFileManager defaultManager] copyItemAtURL:url toURL:[NSURL fileURLWithPath:dst] error:nil];
        }
        if (scoped) [url stopAccessingSecurityScopedResource];
        return YES;
    }
    [self runInstallerWith:url];
    return YES;
}

- (void)runInstallerWith:(NSURL *)url {
    PALInstallViewController *vc = [self installScreen];
    [vc showProgress];
    [UIApplication sharedApplication].idleTimerDisabled = YES;      // 转换中别锁屏
    __weak typeof(self) ws = self;
    [PALInstaller installFromPack:url progress:^(double f) { vc.fraction = f; } done:^(BOOL ok, NSString *err) {
        [UIApplication sharedApplication].idleTimerDisabled = NO;
        if (ok) {
            ws.isInstalling = NO;
            ws.window.hidden = YES;
            ws.window = nil;
            [ws cleanOldDocuments];
            [ws ensureConfig];
            [ws restart];
            return;
        }
        UIAlertController *a = [UIAlertController alertControllerWithTitle:@"资源包导入没有完成" message:err
                                                            preferredStyle:UIAlertControllerStyleAlert];
        [a addAction:[UIAlertAction actionWithTitle:@"重试" style:UIAlertActionStyleDefault handler:^(UIAlertAction *x) {
            [ws runInstallerWith:url];
        }]];
        [a addAction:[UIAlertAction actionWithTitle:@"换一个文件" style:UIAlertActionStyleCancel handler:^(UIAlertAction *x) {
            [ws showImport:@"需要导入资源包才能开始游戏"];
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
