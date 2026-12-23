//
// Mac 版首次启动导入资源包（2026-12-22）。读包和转换与 iOS 共用 PALInstaller.inc，这里只有 Mac 的窗口。
//
// 目录都在 ~/Library/Application Support/Pal98HD：game/（原版游戏文件）、hd2d/（高清美术）、save/（存档、配置、日志）。
// 资源包三种给法：窗口里点按钮选、拖进窗口、在访达里双击 .pal98pak（或拖到 App 图标上）。双击新版资源包 = 更新。
// 关窗口就退出；转换到一半退出不要紧，下次选同一个包接着装。不删玩家的资源包。
//
#import <Cocoa/Cocoa.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#include <SDL3/SDL.h>
#include "../ios/SDLPal/SDLPal/PALInstaller.inc"

const char *UTIL_SavePath(void);             // util.mm

static NSColor *RGBA(CGFloat r, CGFloat g, CGFloat b, CGFloat a) { return [NSColor colorWithSRGBRed:r green:g blue:b alpha:a]; }
static NSFont *Kaiti(CGFloat size) { return [NSFont fontWithName:@"STKaiti" size:size] ?: [NSFont boldSystemFontOfSize:size - 2]; }

static BOOL IsPack(NSURL *url) { return [url.pathExtension.lowercaseString isEqualToString:@"pal98pak"]; }

static NSURL *TakeDroppedPack(void)
/*++
  访达里双击资源包 / 拖到 App 图标上：SDL 的 App 代理收到后变成拖放事件，从队列里取。
--*/
{
    SDL_Event e;
    NSURL *url = nil;
    while (SDL_PeepEvents(&e, 1, SDL_GETEVENT, SDL_EVENT_DROP_FILE, SDL_EVENT_DROP_FILE) > 0) {
        NSURL *u = e.drop.data ? [NSURL fileURLWithPath:@(e.drop.data)] : nil;
        if (u && IsPack(u)) url = u;
    }
    return url;
}

// ---------------------------------------------------------------------------------------------------------------------
// 金色圆角按钮（同 iOS 导入页）
// ---------------------------------------------------------------------------------------------------------------------
@interface PALPillButton : NSButton
@end
@implementation PALPillButton
- (void)drawRect:(NSRect)dirty
{
    NSBezierPath *p = [NSBezierPath bezierPathWithRoundedRect:NSInsetRect(self.bounds, 1, 1) xRadius:self.bounds.size.height / 2 - 1
                                                      yRadius:self.bounds.size.height / 2 - 1];
    [(self.isHighlighted ? RGBA(0.84, 0.66, 0.30, 1) : RGBA(0.95, 0.80, 0.42, 0.96)) setFill];
    [p fill];
    [RGBA(0.55, 0.25, 0.10, 1) setStroke];
    p.lineWidth = 1.5;
    [p stroke];
    NSDictionary *at = @{NSFontAttributeName: Kaiti(22), NSForegroundColorAttributeName: RGBA(0.25, 0.08, 0.04, 1)};
    NSSize s = [self.title sizeWithAttributes:at];
    [self.title drawAtPoint:NSMakePoint((self.bounds.size.width - s.width) / 2, (self.bounds.size.height - s.height) / 2) withAttributes:at];
}
@end

// ---------------------------------------------------------------------------------------------------------------------
// 窗口内容：全家福底图 + 桃花瓣 + 进度条 / 选包按钮 + 小字
// ---------------------------------------------------------------------------------------------------------------------
@interface PALInstallView : NSView
@property (nonatomic, strong) CALayer *track, *fill;
@property (nonatomic, strong) NSTextField *label, *tip;
@property (nonatomic, strong) PALPillButton *button;
@property (nonatomic, strong) NSMutableArray<NSString *> *tipOrder;
@property (nonatomic, strong) NSTimer *tipTimer;
@property (nonatomic) double fraction;
@property (nonatomic, copy) void (^onPack)(NSURL *url);
@end

@implementation PALInstallView

- (BOOL)isFlipped { return YES; }

static NSTextField *MakeLabel(CGFloat size, NSColor *color)
{
    NSTextField *t = [NSTextField labelWithString:@""];
    t.font = Kaiti(size);
    t.textColor = color;
    t.alignment = NSTextAlignmentCenter;
    NSShadow *sh = [NSShadow new];
    sh.shadowColor = [NSColor colorWithWhite:0 alpha:0.9]; sh.shadowOffset = NSMakeSize(0, -1); sh.shadowBlurRadius = 3;
    t.shadow = sh;
    return t;
}

- (instancetype)initWithFrame:(NSRect)f
{
    if (!(self = [super initWithFrame:f])) return nil;
    self.wantsLayer = YES;
    self.layer.backgroundColor = NSColor.blackColor.CGColor;
    CGFloat W = f.size.width, H = f.size.height;

    NSImage *bg = [[NSImage alloc] initWithContentsOfFile:[[NSBundle mainBundle] pathForResource:@"install_bg" ofType:@"jpg"]];
    CALayer *back = [CALayer layer];
    back.frame = CGRectMake(0, 0, W, H);
    back.contents = bg;
    back.contentsGravity = kCAGravityResizeAspectFill;
    back.masksToBounds = YES;
    [self.layer addSublayer:back];
    CAGradientLayer *shade = [CAGradientLayer layer];               // 底部渐暗，字压在画上也看得清
    shade.frame = back.frame;
    shade.colors = @[(id)[NSColor colorWithWhite:0 alpha:0].CGColor, (id)[NSColor colorWithWhite:0 alpha:0.72].CGColor];
    shade.locations = @[@0.60, @1.0];
    [self.layer addSublayer:shade];

    CAEmitterLayer *em = [CAEmitterLayer layer];                    // 桃花瓣
    em.frame = back.frame;
    em.masksToBounds = YES;
    em.emitterShape = kCAEmitterLayerLine;
    em.emitterPosition = CGPointMake(W / 2, -12);
    em.emitterSize = CGSizeMake(W * 1.2, 1);
    CAEmitterCell *c = [CAEmitterCell emitterCell];
    NSImage *petal = [NSImage imageWithSize:NSMakeSize(14, 10) flipped:NO drawingHandler:^BOOL(NSRect r) {
        [RGBA(1.0, 0.72, 0.8, 0.95) setFill];
        [[NSBezierPath bezierPathWithOvalInRect:r] fill];
        return YES;
    }];
    CGImageRef pi = [petal CGImageForProposedRect:NULL context:nil hints:nil];
    c.contents = (__bridge id)pi;
    c.contentsScale = CGImageGetWidth(pi) / 14.0;                   // 视网膜屏上画出来是两倍像素，不说明就会放大一倍
    c.birthRate = 2.2; c.lifetime = 14; c.velocity = 38; c.velocityRange = 16;
    c.emissionLongitude = M_PI_2; c.emissionRange = 0.5; c.spin = 1.2; c.spinRange = 2.5;
    c.scale = 0.9; c.scaleRange = 0.4; c.alphaSpeed = -0.04; c.xAcceleration = 6;
    em.emitterCells = @[c];
    [self.layer addSublayer:em];

    CGFloat w = 560, h = 18, y = H - 62;
    self.track = [CALayer layer];                                   // 描金进度槽
    self.track.frame = CGRectMake((W - w) / 2, y, w, h);
    self.track.backgroundColor = [NSColor colorWithWhite:0.05 alpha:0.72].CGColor;
    self.track.borderColor = RGBA(0.86, 0.72, 0.42, 0.9).CGColor;
    self.track.borderWidth = 1.5;
    self.track.cornerRadius = h / 2;
    self.track.masksToBounds = YES;
    self.fill = [CALayer layer];
    self.fill.masksToBounds = YES;
    CAGradientLayer *gl = [CAGradientLayer layer];
    gl.frame = CGRectMake(0, 0, w, h);
    gl.colors = @[(id)RGBA(0.95, 0.78, 0.36, 1).CGColor, (id)RGBA(0.80, 0.22, 0.16, 1).CGColor];
    gl.startPoint = CGPointMake(0, 0.5); gl.endPoint = CGPointMake(1, 0.5);
    [self.fill addSublayer:gl];
    [self.track insertSublayer:self.fill atIndex:0];
    [self.layer addSublayer:self.track];

    self.label = MakeLabel(21, RGBA(0.98, 0.92, 0.78, 1));
    self.tip = MakeLabel(16, [NSColor colorWithWhite:1 alpha:0.9]);
    self.tip.frame = NSMakeRect(20, H - 34, W - 40, 22);
    [self addSubview:self.label];
    [self addSubview:self.tip];

    self.button = [[PALPillButton alloc] initWithFrame:NSMakeRect((W - 220) / 2, H - 88, 220, 44)];
    self.button.title = @"选择资源包";
    self.button.bordered = NO;
    self.button.keyEquivalent = @"\r";
    self.button.target = self;
    self.button.action = @selector(pick);
    [self addSubview:self.button];

    [self registerForDraggedTypes:@[NSPasteboardTypeFileURL]];
    return self;
}

- (void)showImport
{
    [self.tipTimer invalidate];
    self.button.hidden = NO;
    self.track.hidden = YES;
    self.label.frame = NSMakeRect(20, self.bounds.size.height - 126, self.bounds.size.width - 40, 28);
    self.label.stringValue = @"需要导入资源包才能开始游戏";
    self.tip.stringValue = @"也可以把下载好的「仙剑98高清资源包.pal98pak」直接拖进这个窗口";
}

- (void)showProgress
{
    self.button.hidden = YES;
    self.track.hidden = NO;
    self.label.frame = NSMakeRect(20, self.bounds.size.height - 98, self.bounds.size.width - 40, 28);
    self.tipOrder = nil;
    self.fraction = 0;
    [self nextTip];
    [self.tipTimer invalidate];
    self.tipTimer = [NSTimer timerWithTimeInterval:3.5 target:self selector:@selector(nextTip) userInfo:nil repeats:YES];
    [[NSRunLoop mainRunLoop] addTimer:self.tipTimer forMode:NSRunLoopCommonModes];
}

- (void)setFraction:(double)f
{
    _fraction = f;
    [CATransaction begin]; [CATransaction setDisableActions:YES];
    self.fill.frame = CGRectMake(0, 0, self.track.bounds.size.width * f, self.track.bounds.size.height);
    [CATransaction commit];
    self.label.stringValue = [NSString stringWithFormat:@"首次启动 · 正在展开仙剑画卷　%d%%", (int)(f * 100)];
}

- (void)nextTip
{
    if (self.tipOrder.count == 0) {                                 // 洗牌：一轮里每句只出现一次
        self.tipOrder = [PALTips() mutableCopy];
        for (NSUInteger i = self.tipOrder.count; i > 1; i--)
            [self.tipOrder exchangeObjectAtIndex:i - 1 withObjectAtIndex:arc4random_uniform((uint32_t)i)];
    }
    NSString *s = self.tipOrder.lastObject;
    [self.tipOrder removeLastObject];
    self.tip.stringValue = [s stringByReplacingOccurrencesOfString:@"%d" withString:
                            [NSString stringWithFormat:@"%d", (int)(self.fraction * 300) + 1]];
}

- (void)pick
{
    NSOpenPanel *op = [NSOpenPanel openPanel];
    UTType *t = [UTType typeWithFilenameExtension:@"pal98pak"];
    if (t) op.allowedContentTypes = @[t];
    op.message = @"选择下载好的「仙剑98高清资源包.pal98pak」";
    op.prompt = @"导入";
    [op beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse r) {
        if (r == NSModalResponseOK && op.URL) self.onPack(op.URL);
    }];
}

- (NSURL *)packIn:(id<NSDraggingInfo>)d
{
    if (self.button.hidden || self.window.attachedSheet) return nil;    // 正在导入
    NSURL *u = [NSURL URLFromPasteboard:d.draggingPasteboard];
    return u && IsPack(u) ? u : nil;
}
- (NSDragOperation)draggingEntered:(id<NSDraggingInfo>)d { return [self packIn:d] ? NSDragOperationCopy : NSDragOperationNone; }
- (BOOL)performDragOperation:(id<NSDraggingInfo>)d
{
    NSURL *u = [self packIn:d];
    if (u) self.onPack(u);
    return u != nil;
}
@end

// ---------------------------------------------------------------------------------------------------------------------
// 流程：选包 → 转换 → 成功才返回；关窗口 / Cmd+Q 直接退出程序
// ---------------------------------------------------------------------------------------------------------------------
@interface PALInstallFlow : NSObject <NSWindowDelegate>
@property (nonatomic, strong) NSWindow *window;
@property (nonatomic, strong) PALInstallView *view;
@property (nonatomic, strong) id<NSObject> activity;
@property (nonatomic) BOOL busy;
@end

@implementation PALInstallFlow

- (BOOL)windowShouldClose:(NSWindow *)w { exit(0); }

- (void)poll                    // Cmd+Q 和访达里双击资源包都由 SDL 的 App 代理接走变成 SDL 事件，这里定时取
{
    SDL_Event e;
    if (SDL_PeepEvents(&e, 1, SDL_GETEVENT, SDL_EVENT_QUIT, SDL_EVENT_QUIT) > 0) exit(0);
    NSURL *u = TakeDroppedPack();
    if (u && !self.busy && !self.window.attachedSheet) [self install:u];
}

- (void)fail:(NSString *)why retry:(NSURL *)url
{
    NSAlert *a = [NSAlert new];
    a.messageText = @"资源包导入没有完成";
    a.informativeText = why;
    if (url) [a addButtonWithTitle:@"重试"];
    [a addButtonWithTitle:@"换一个文件"];
    [a beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse r) {
        if (url && r == NSAlertFirstButtonReturn) [self performSelector:@selector(install:) withObject:url afterDelay:0 inModes:@[NSRunLoopCommonModes]];
        else [self.view showImport];
    }];
}

- (void)install:(NSURL *)url
{
    // 装好后约 5.5G，边转边写：先看磁盘够不够，省得转到一半一堆文件写不进去
    [[NSFileManager defaultManager] createDirectoryAtPath:[PALInstaller supportDir] withIntermediateDirectories:YES attributes:nil error:nil];
    NSNumber *room = nil;
    [[NSURL fileURLWithPath:[PALInstaller supportDir]] getResourceValue:&room forKey:NSURLVolumeAvailableCapacityForImportantUsageKey error:nil];
    const double need = 6;
    if (room && room.doubleValue < need * 1e9) {
        [self fail:[NSString stringWithFormat:@"磁盘空间不够：需要约 %.0f GB，现在只有 %.1f GB。清出空间后再试。", need, room.doubleValue / 1e9] retry:url];
        return;
    }
    self.busy = YES;
    self.activity = [[NSProcessInfo processInfo] beginActivityWithOptions:NSActivityUserInitiated reason:@"导入资源包"];   // 转换中不睡眠、不降速
    [self.view showProgress];
    [PALInstaller installFromPack:url progress:^(double f) { self.view.fraction = f; } done:^(BOOL ok, NSString *err) {
        [[NSProcessInfo processInfo] endActivity:self.activity];
        self.busy = NO;
        [self.view.tipTimer invalidate];
        if (!ok) { [self fail:err retry:url]; return; }
        [NSApp stopModal];
        [NSApp postEvent:[NSEvent otherEventWithType:NSEventTypeApplicationDefined location:NSZeroPoint modifierFlags:0 timestamp:0
                                        windowNumber:0 context:nil subtype:0 data1:0 data2:0] atStart:YES];      // 不补一个事件，stopModal 要等下次动鼠标才生效
    }];
}

- (void)runWithPack:(NSURL *)url
{
    NSRect r = NSMakeRect(0, 0, 1040, 480);
    self.window = [[NSWindow alloc] initWithContentRect:r styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable
                                                backing:NSBackingStoreBuffered defer:NO];
    self.window.releasedWhenClosed = NO;
    self.window.title = @"仙剑98高清";
    self.window.delegate = self;
    self.window.preventsApplicationTerminationWhenModal = NO;       // 默认模式窗口开着时系统禁止退出，Cmd+Q 没反应
    self.view = [[PALInstallView alloc] initWithFrame:r];
    self.window.contentView = self.view;
    __weak typeof(self) ws = self;
    self.view.onPack = ^(NSURL *u) { [ws performSelector:@selector(install:) withObject:u afterDelay:0 inModes:@[NSRunLoopCommonModes]]; };
    [self.view showImport];
    [self.window center];
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    NSTimer *t = [NSTimer timerWithTimeInterval:0.2 target:self selector:@selector(poll) userInfo:nil repeats:YES];
    [[NSRunLoop mainRunLoop] addTimer:t forMode:NSRunLoopCommonModes];
    if (url) [self performSelector:@selector(install:) withObject:url afterDelay:0 inModes:@[NSRunLoopCommonModes]];
    [NSApp runModalForWindow:self.window];
    [t invalidate];
    self.window.delegate = nil;
    [self.window orderOut:nil];
}
@end

void HD_InstallOnStartup(void)
{
    @autoreleasepool {
        SDL_InitSubSystem(SDL_INIT_VIDEO);              // SDL 建好 NSApplication 和菜单；不关，后面引擎接着用
        NSURL *pack = nil;
        for (int i = 0; i < 15 && !pack; i++) {         // 双击资源包启动时，系统在头几轮事件里才告诉是哪个文件
            SDL_PumpEvents();
            pack = TakeDroppedPack();
            SDL_Delay(20);
        }
        if (pack && [PALInstaller isInstalled]) {       // 已经装过：是新版资源包才重装
            NSString *v = [PALInstaller versionOfPack:pack];
            if (!v || [v isEqualToString:[PALInstaller installedVersion]]) pack = nil;
        }
        if (pack || ![PALInstaller isInstalled]) {
            PALInstallFlow *f = [PALInstallFlow new];
            [f runWithPack:pack];
        }
        // 第一次玩：放资源包里带的默认配置（中文文本、音乐、全屏）
        NSFileManager *fm = [NSFileManager defaultManager];
        NSString *cfg = [@(UTIL_SavePath()) stringByAppendingPathComponent:@"sdlpal.cfg"];
        if (![fm fileExistsAtPath:cfg])
            [fm copyItemAtPath:[[PALInstaller gameDir] stringByAppendingPathComponent:@"sdlpal.cfg.default"] toPath:cfg error:nil];
    }
}
