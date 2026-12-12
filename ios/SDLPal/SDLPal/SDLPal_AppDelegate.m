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
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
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
/** 场景生命周期（2026-12-12，适配 iPhone Duo / 可缩放窗口）：本 App 唯一的窗口场景，所有 UIWindow 都挂在它上面 */
@property (nonatomic, weak) UIWindowScene *windowScene;
@property (nonatomic) BOOL started;
- (void)sceneDidConnect:(UIWindowScene *)scene URLContexts:(NSSet<UIOpenURLContext *> *)contexts;
- (void)openResourceURL:(NSURL *)url;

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
    // 导入页 / 进游戏挪到场景连上之后（sceneDidConnect:）：窗口要挂在场景上，场景这时还没有
    return YES;
}

- (UISceneConfiguration *)application:(UIApplication *)application configurationForConnectingSceneSession:(UISceneSession *)connectingSceneSession options:(UISceneConnectionOptions *)options
{
    UISceneConfiguration *config = [[UISceneConfiguration alloc] initWithName:@"Default Configuration" sessionRole:connectingSceneSession.role];
    config.delegateClass = NSClassFromString(@"SDLPalSceneDelegate");
    return config;
}

- (void)sceneDidConnect:(UIWindowScene *)scene URLContexts:(NSSet<UIOpenURLContext *> *)contexts
{
    self.windowScene = scene;
    if (self.started) return;                 // 只有一个场景；游戏已在跑就不重来
    self.started = YES;
    NSURL *url = contexts.anyObject.URL;      // 冷启动：在「文件」App 里点资源包、隔空投送打开的
    if (url) [self openResourceURL:url];
    else [self startOrImport];
}

- (UIWindow *)newSceneWindow
{
    UIWindow *w = [[UIWindow alloc] initWithWindowScene:self.windowScene];
    return w;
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
        self.window = [self newSceneWindow];
        self.window.rootViewController = [PALInstallViewController new];
        [self.window makeKeyAndVisible];
    }
    return (PALInstallViewController *)self.window.rootViewController;
}

- (void)showImport:(NSString *)message {
    PALInstallViewController *vc = [self installScreen];
    __weak typeof(self) ws = self;
    [vc showImport:message onPick:^{
        // 复制进 App 再交给我们（asCopy:YES）：自签安装的 App 用「原地打开」模式，点了文件没反应
        // （2026-12-12 网友反馈，参考 github.com/huami1314/FileImportFix）。代价是 1.9G 要先复制一份，导入完删掉
        NSMutableArray<UTType *> *types = [NSMutableArray arrayWithObjects:UTTypeZIP, UTTypeData, nil];
        UTType *pak = [UTType typeWithIdentifier:@"com.jhz.pal98hd.pak"];
        if (pak) [types insertObject:pak atIndex:0];
        UIDocumentPickerViewController *pk = [[UIDocumentPickerViewController alloc] initForOpeningContentTypes:types asCopy:YES];
        pk.delegate = (id<UIDocumentPickerDelegate>)ws;
        pk.allowsMultipleSelection = NO;
        [ws.window.rootViewController presentViewController:pk animated:YES completion:nil];
    }];
}

- (void)documentPicker:(UIDocumentPickerViewController *)controller didPickDocumentsAtURLs:(NSArray<NSURL *> *)urls {
    if (urls.firstObject) [self runInstallerWith:urls.firstObject];
}

- (void)openResourceURL:(NSURL *)url {
    // 「文件」App 里点资源包、隔空投送（场景模式下由 SDLPalSceneDelegate 转来）：在导入页就直接装；游戏中先存进文稿，下次启动时装
    if (self.isInGame) {
        BOOL scoped = [url startAccessingSecurityScopedResource];
        NSString *doc = [NSString stringWithUTF8String:UTIL_SavePath()];
        NSString *dst = [doc stringByAppendingPathComponent:url.lastPathComponent];
        if (![url.path hasPrefix:doc]) {
            [[NSFileManager defaultManager] removeItemAtPath:dst error:nil];
            // 系统已经复制进本 App 目录的（关了原地打开后都是这样）直接挪过去，不再复制第二份 1.9G
            NSString *home = [[NSHomeDirectory() stringByResolvingSymlinksInPath] stringByAppendingString:@"/"];
            if ([[url.path stringByResolvingSymlinksInPath] hasPrefix:home])
                [[NSFileManager defaultManager] moveItemAtURL:url toURL:[NSURL fileURLWithPath:dst] error:nil];
            else
                [[NSFileManager defaultManager] copyItemAtURL:url toURL:[NSURL fileURLWithPath:dst] error:nil];
        }
        if (scoped) [url stopAccessingSecurityScopedResource];
        return;
    }
    [self runInstallerWith:url];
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
        
        self.window = [self newSceneWindow];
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

//
// 游戏画布按「当前场景」的大小定比例（2026-12-12）：iPhone Duo 上主屏幕是外屏，内屏打开时用它会差 10 像素黑边
//
BOOL UTIL_SceneSize(double *pw, double *ph)
{
    __block CGSize sz = CGSizeZero;
    void (^get)(void) = ^{
        UIWindowScene *scene = ((SDLPalAppDelegate *)[SDLPalAppDelegate sharedAppDelegate]).windowScene;
        if (scene) sz = scene.coordinateSpace.bounds.size;
    };
    if ([NSThread isMainThread]) get(); else dispatch_sync(dispatch_get_main_queue(), get);
    if (sz.width <= 0 || sz.height <= 0) return NO;
    *pw = sz.width; *ph = sz.height;
    return YES;
}

//
// 场景代理：系统按 Info.plist 的 UIApplicationSceneManifest 建它。只把场景交给 App 代理，界面逻辑都还在 App 代理里。
// iPhone Duo 折叠 / 展开、iPad 调窗口大小时场景尺寸会变：游戏窗口由 SDL 跟着场景缩放，导入页用自动布局，都不用这里管。
//
@interface SDLPalSceneDelegate : UIResponder <UIWindowSceneDelegate>
@property (nonatomic, strong) UIWindow *window;
@end

@implementation SDLPalSceneDelegate

- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)connectionOptions
{
    if (![scene isKindOfClass:[UIWindowScene class]]) return;
    [(SDLPalAppDelegate *)[SDLPalAppDelegate sharedAppDelegate] sceneDidConnect:(UIWindowScene *)scene URLContexts:connectionOptions.URLContexts];
}

- (void)scene:(UIScene *)scene openURLContexts:(NSSet<UIOpenURLContext *> *)URLContexts
{
    NSURL *url = URLContexts.anyObject.URL;
    if (url) [(SDLPalAppDelegate *)[SDLPalAppDelegate sharedAppDelegate] openResourceURL:url];
}

@end

#endif /* SDL_VIDEO_DRIVER_UIKIT */

/* vi: set ts=4 sw=4 expandtab: */
