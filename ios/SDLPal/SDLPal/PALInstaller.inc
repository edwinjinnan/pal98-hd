//
// 单文件 IPA 首次启动转换（2026-12-12，用户选「首次启动转换一次」方案 + Q 版全家福等待界面）。
// 被 SDLPal_AppDelegate.m 包含（不改 Xcode 工程文件；打包脚本 tools/make_ipa.sh 把资料包拷进 .app）。
//
// App 包：game/（原版游戏文件）、hd2d_pack/（压缩美术包，tools/build_release.py 生成）、install_bg.jpg（等待界面底图）。
// 输出：Library/Application Support/hd2d/，完成后写 .installed（内容 = manifest 版本号）。
//   map/**/x_y.avif  → x_y.jpg（ImageIO 解码，JPEG q0.85；实测与旧发行包 JPEG q75 画质持平）
//   **/frames.mp4    → 0000.jpg …（AVAssetReader 逐帧，JPEG q0.85；帧数按 manifest 校验，少了用最后一帧补）
//   其余（精灵 WebP、法线深度 WebP、界面、字形、灯光、透明度）→ APFS 克隆（不占额外空间），失败再复制
// 可中断续做：每个输出先写 .tmp 再改名；.installing 记版本号，同版本重进只补缺的；版本变了整目录重来。
// 目录标记不进 iCloud 备份。
//
#import <AVFoundation/AVFoundation.h>
#import <ImageIO/ImageIO.h>
#import <QuartzCore/QuartzCore.h>
#include <sys/clonefile.h>

typedef void (^PALProgress)(double fraction);

@interface PALInstaller : NSObject
+ (BOOL)needsInstall;
+ (void)installWithProgress:(PALProgress)progress done:(void (^)(BOOL ok, NSString *err))done;
@end

@implementation PALInstaller

+ (NSString *)packDir { return [[[NSBundle mainBundle] resourcePath] stringByAppendingPathComponent:@"hd2d_pack"]; }
+ (NSString *)outDir
{
    return [[NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES) firstObject]
            stringByAppendingPathComponent:@"hd2d"];
}
+ (NSDictionary *)manifest
{
    NSData *d = [NSData dataWithContentsOfFile:[[self packDir] stringByAppendingPathComponent:@"manifest.json"]];
    return d ? [NSJSONSerialization JSONObjectWithData:d options:0 error:nil] : nil;
}

+ (BOOL)needsInstall
{
    NSDictionary *m = [self manifest];
    if (m == nil) return NO;                       // 老装法（没带资料包）：照旧读 Documents
    NSString *v = [NSString stringWithContentsOfFile:[[self outDir] stringByAppendingPathComponent:@".installed"]
                                            encoding:NSUTF8StringEncoding error:nil];
    return ![v isEqualToString:m[@"version"]];
}

static BOOL PALWriteJPEG(CGImageRef img, NSString *dst)
{
    NSString *tmp = [dst stringByAppendingString:@".tmp"];
    CGImageDestinationRef d = CGImageDestinationCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:tmp],
                                                              CFSTR("public.jpeg"), 1, NULL);
    if (!d) return NO;
    CGImageDestinationAddImage(d, img, (__bridge CFDictionaryRef)@{(id)kCGImageDestinationLossyCompressionQuality: @0.85});
    BOOL ok = CGImageDestinationFinalize(d);
    CFRelease(d);
    return ok && rename(tmp.fileSystemRepresentation, dst.fileSystemRepresentation) == 0;
}

static BOOL PALConvertImage(NSString *src, NSString *dst)
{
    @autoreleasepool {
        CGImageSourceRef s = CGImageSourceCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:src], NULL);
        if (!s) return NO;
        CGImageRef img = CGImageSourceCreateImageAtIndex(s, 0, NULL);
        CFRelease(s);
        if (!img) return NO;
        BOOL ok = PALWriteJPEG(img, dst);
        CGImageRelease(img);
        return ok;
    }
}

static int PALConvertVideo(NSString *src, NSString *dir, int expect, void (^tick)(void))
{
    AVURLAsset *asset = [AVURLAsset URLAssetWithURL:[NSURL fileURLWithPath:src] options:nil];
    AVAssetTrack *track = [[asset tracksWithMediaType:AVMediaTypeVideo] firstObject];
    if (!track) return 0;
    NSError *err = nil;
    AVAssetReader *rd = [AVAssetReader assetReaderWithAsset:asset error:&err];
    AVAssetReaderTrackOutput *out = [AVAssetReaderTrackOutput assetReaderTrackOutputWithTrack:track
        outputSettings:@{(id)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_32BGRA)}];
    [rd addOutput:out];
    if (![rd startReading]) return 0;
    CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
    CGImageRef last = NULL;
    int n = 0;
    while (n < expect) {
        @autoreleasepool {
            CMSampleBufferRef sb = [out copyNextSampleBuffer];
            if (!sb) break;
            CVImageBufferRef pb = CMSampleBufferGetImageBuffer(sb);
            if (pb) {
                CVPixelBufferLockBaseAddress(pb, kCVPixelBufferLock_ReadOnly);
                CGContextRef ctx = CGBitmapContextCreate(CVPixelBufferGetBaseAddress(pb), CVPixelBufferGetWidth(pb),
                    CVPixelBufferGetHeight(pb), 8, CVPixelBufferGetBytesPerRow(pb), cs,
                    kCGImageAlphaNoneSkipFirst | kCGBitmapByteOrder32Little);
                CGImageRef img = ctx ? CGBitmapContextCreateImage(ctx) : NULL;
                if (ctx) CGContextRelease(ctx);
                CVPixelBufferUnlockBaseAddress(pb, kCVPixelBufferLock_ReadOnly);
                if (img) {
                    NSString *dst = [dir stringByAppendingPathComponent:[NSString stringWithFormat:@"%04d.jpg", n]];
                    if (![[NSFileManager defaultManager] fileExistsAtPath:dst]) PALWriteJPEG(img, dst);
                    if (last) CGImageRelease(last);
                    last = img;
                    n++;
                    tick();
                }
            }
            CFRelease(sb);
        }
    }
    while (last && n < expect) {                    // 解出来的帧少了：用最后一帧补齐，保证帧号和原版对上
        PALWriteJPEG(last, [dir stringByAppendingPathComponent:[NSString stringWithFormat:@"%04d.jpg", n]]);
        n++;
        tick();
    }
    if (last) CGImageRelease(last);
    CGColorSpaceRelease(cs);
    [rd cancelReading];
    return n;
}

+ (void)installWithProgress:(PALProgress)progress done:(void (^)(BOOL, NSString *))done
{
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSFileManager *fm = [NSFileManager defaultManager];
        NSString *pack = [self packDir], *outDir = [self outDir];
        NSDictionary *man = [self manifest];
        NSString *ver = man[@"version"];
        NSString *ing = [outDir stringByAppendingPathComponent:@".installing"];
        NSString *was = [NSString stringWithContentsOfFile:ing encoding:NSUTF8StringEncoding error:nil];
        if (![was isEqualToString:ver] && [fm fileExistsAtPath:outDir]) {
            // 版本变了：整目录重来。先瞬间改名挪开，再在后台慢慢删（2026-12-12 用户：0% 卡很久——原来是同步删 8 万多个旧文件）
            NSString *trash = [outDir stringByAppendingFormat:@".old%u", arc4random()];
            if (rename(outDir.fileSystemRepresentation, trash.fileSystemRepresentation) == 0) {
                dispatch_async(dispatch_get_global_queue(QOS_CLASS_BACKGROUND, 0), ^{
                    [[NSFileManager new] removeItemAtPath:trash error:nil];
                });
            } else {
                [fm removeItemAtPath:outDir error:nil];
            }
        }
        // 上次删到一半被划掉的旧目录（hd2d.oldNNN），后台接着删
        NSString *parent = [outDir stringByDeletingLastPathComponent];
        for (NSString *n in [fm contentsOfDirectoryAtPath:parent error:nil]) {
            NSString *t = [parent stringByAppendingPathComponent:n];
            if ([n hasPrefix:@"hd2d.old"])
                dispatch_async(dispatch_get_global_queue(QOS_CLASS_BACKGROUND, 0), ^{ [[NSFileManager new] removeItemAtPath:t error:nil]; });
        }
        [fm createDirectoryAtPath:outDir withIntermediateDirectories:YES attributes:nil error:nil];
        NSURL *u = [NSURL fileURLWithPath:outDir];
        [u setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:nil];
        [ver writeToFile:ing atomically:YES encoding:NSUTF8StringEncoding error:nil];

        // 1. 任务清单：打包时写进 manifest（不在手机上逐个列 8 万多个文件）
        NSArray<NSString *> *images = man[@"images"] ?: @[], *videos = man[@"video_files"] ?: @[], *plain = man[@"plain"] ?: @[];
        for (NSString *d in man[@"dirs"])
            [fm createDirectoryAtPath:[outDir stringByAppendingPathComponent:d] withIntermediateDirectories:YES attributes:nil error:nil];
        __block long total = 0;
        for (NSString *v in videos) total += [man[@"videos"][[v stringByDeletingLastPathComponent]] intValue];
        total += images.count + plain.count / 5 + 1;
        __block long doneUnits = 0;
        __block CFAbsoluteTime lastReport = 0;
        NSLock *lock = [NSLock new];
        void (^add)(long) = ^(long k) {
            [lock lock];
            doneUnits += k;
            CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
            BOOL report = now - lastReport > 0.1;
            if (report) lastReport = now;
            double f = MIN(1.0, (double)doneUnits / total);
            [lock unlock];
            if (report) dispatch_async(dispatch_get_main_queue(), ^{ progress(f); });
        };

        __block int failed = 0;
        // 过场视频（同时 2 段）先在后台开跑，和下面的克隆、地图转换并行
        dispatch_group_t g = dispatch_group_create();
        dispatch_semaphore_t sem = dispatch_semaphore_create(2);
        for (NSString *v in videos) {
            dispatch_group_async(g, dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
                dispatch_semaphore_wait(sem, DISPATCH_TIME_FOREVER);
                NSString *seg = [v stringByDeletingLastPathComponent];
                int expect = [man[@"videos"][seg] intValue];
                NSString *dir = [outDir stringByAppendingPathComponent:seg];
                if (![fm fileExistsAtPath:[dir stringByAppendingPathComponent:[NSString stringWithFormat:@"%04d.jpg", expect - 1]]]) {
                    if (PALConvertVideo([pack stringByAppendingPathComponent:v], dir, expect, ^{ add(1); }) != expect) {
                        [lock lock]; failed++; [lock unlock];
                    }
                } else add(expect);
                dispatch_semaphore_signal(sem);
            });
        }
        // 原样文件：克隆（不占空间），失败复制；多核并行（5 万多个小文件，顺序做要好几分钟）
        dispatch_apply(plain.count, dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^(size_t i) {
            @autoreleasepool {
                NSString *s = [pack stringByAppendingPathComponent:plain[i]], *d = [outDir stringByAppendingPathComponent:plain[i]];
                if (clonefile(s.fileSystemRepresentation, d.fileSystemRepresentation, 0) != 0 && errno != EEXIST &&
                    ![fm copyItemAtPath:s toPath:d error:nil]) {
                    [lock lock]; failed++; [lock unlock];
                }
                if (i % 5 == 4) add(1);
            }
        });
        // 地图整景图 AVIF → JPEG，多核并行
        dispatch_apply(images.count, dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^(size_t i) {
            NSString *r = images[i];
            NSString *d = [[outDir stringByAppendingPathComponent:[r stringByDeletingPathExtension]] stringByAppendingPathExtension:@"jpg"];
            if (![fm fileExistsAtPath:d] && !PALConvertImage([pack stringByAppendingPathComponent:r], d)) {
                [lock lock]; failed++; [lock unlock];
            }
            add(1);
        });
        dispatch_group_wait(g, DISPATCH_TIME_FOREVER);

        BOOL ok = failed == 0;
        if (ok) [ver writeToFile:[outDir stringByAppendingPathComponent:@".installed"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
        dispatch_async(dispatch_get_main_queue(), ^{
            progress(1.0);
            done(ok, ok ? nil : [NSString stringWithFormat:@"%d 个文件没转成功", failed]);
        });
    });
}
@end

// ---------------------------------------------------------------------------------------------------------------------
// 等待界面：全家福底图完整显示（两侧用同一张图模糊放大铺满），桃花瓣缓缓飘落，底部金色卷轴进度条 + 轮换的趣味小字。
// ---------------------------------------------------------------------------------------------------------------------
@interface PALInstallViewController : UIViewController
@property (nonatomic, strong) UIView *track, *fill, *glow;
@property (nonatomic, strong) UILabel *label, *tip;
@property (nonatomic) double fraction;
@property (nonatomic, strong) NSTimer *tipTimer;
@property (nonatomic, weak) CAGradientLayer *shadeLayer;
@property (nonatomic) NSUInteger tipIndex;
@property (nonatomic, strong) NSMutableArray<NSString *> *tipOrder;
@end

@implementation PALInstallViewController

- (UIInterfaceOrientationMask)supportedInterfaceOrientations { return UIInterfaceOrientationMaskLandscape; }
- (BOOL)prefersStatusBarHidden { return YES; }
- (BOOL)prefersHomeIndicatorAutoHidden { return YES; }

static NSArray<NSString *> *PALTips(void)
{
    // 一次等待约 1.5 分钟（iPhone 17 Pro Max 实测 1 分 38 秒）× 每 3.5 秒一句 ≈ 28 句；备 40 句，洗牌后不重复
    return @[@"李大娘：菜都上桌了，还磨蹭什么！",
             @"拜月教主被罚端菜，已经端到第 %d 盘……",
             @"酒剑仙：再来一口，就一口……",
             @"毒娘子正在用银针试汤，大家都很紧张",
             @"灵儿正在给每个人盛汤",
             @"月如和逍遥又在抢同一片肉",
             @"阿奴的串串烤好啦！",
             @"石长老扇炭火扇得满脸是灰",
             @"彩依的小蝴蝶飞到了锅边",
             @"林天南难得笑了一次，快记下来",
             @"金蟾鬼母切菜切得飞快，案板都在冒烟",
             @"盖罗娇给大家倒茶，笑得有点勉强",
             @"刘晋元举杯：「今日不醉不归！」",
             @"唐钰悄悄给彩依夹了一块豆腐",
             @"李大娘：逍遥，不许光吃肉！",
             @"酒剑仙的葫芦又见底了",
             @"拜月教主的围裙是粉色的，没人敢笑",
             @"灵儿说锅里的汤要多煮一会儿",
             @"月如抢到了最后一片牛肉",
             @"阿奴悄悄往锅里加了一把苗疆辣椒",
             @"石长老：这火候，老夫当年……",
             @"彩依说今晚的月亮特别圆",
             @"林天南给月如夹菜，月如愣住了",
             @"逍遥：大娘，再来三碗饭！",
             @"毒娘子：放心，这锅真的没毒",
             @"盖罗娇偷偷尝了一口，眼睛亮了",
             @"酒剑仙开始教大家醉仙望月步",
             @"拜月教主：下一桌的菜马上就来……",
             @"灵儿给每个人都准备了一份甜点",
             @"刘晋元在给大家念新写的诗",
             @"唐钰算了算，这顿饭吃掉了三两银子",
             @"金蟾鬼母：葱花要不要？",
             @"阿奴和月如在比谁吃得辣",
             @"李大娘端来了刚出锅的包子",
             @"月如：逍遥哥哥，你的筷子伸太长了！",
             @"石长老的扇子扇灭了隔壁的灯笼",
             @"林天南：吃完再练剑",
             @"彩依的蝴蝶停在了酒剑仙的鼻尖上",
             @"拜月教主收碗时打碎了一个盘子",
             @"灵儿：大家慢慢吃，锅里还有很多"];
}

- (void)viewDidLoad
{
    [super viewDidLoad];
    self.view.backgroundColor = UIColor.blackColor;
    UIImage *bg = [UIImage imageWithContentsOfFile:[[NSBundle mainBundle] pathForResource:@"install_bg" ofType:@"jpg"]];

    // 底图是扩画到 2.17:1 的宽版（work/install_art/widen.py）：iPhone 横屏正好铺满不裁人，iPad 只裁两侧扩画部分
    UIImageView *back = [[UIImageView alloc] initWithImage:bg];
    back.contentMode = UIViewContentModeScaleAspectFill;
    back.clipsToBounds = YES;
    back.frame = self.view.bounds;
    back.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    [self.view addSubview:back];
    // 底部渐暗：进度条和小字压在热闹的画面上也看得清
    UIView *shade = [[UIView alloc] initWithFrame:self.view.bounds];
    shade.autoresizingMask = back.autoresizingMask;
    shade.userInteractionEnabled = NO;
    CAGradientLayer *sg = [CAGradientLayer layer];
    sg.colors = @[(id)[UIColor colorWithWhite:0 alpha:0].CGColor, (id)[UIColor colorWithWhite:0 alpha:0.65].CGColor];
    sg.locations = @[@0.62, @1.0];
    sg.frame = CGRectMake(0, 0, 4000, 4000);
    sg.name = @"shade";
    [shade.layer addSublayer:sg];
    [self.view addSubview:shade];
    self.shadeLayer = sg;

    // 桃花瓣
    CAEmitterLayer *em = [CAEmitterLayer layer];
    em.emitterShape = kCAEmitterLayerLine;
    em.emitterPosition = CGPointMake(self.view.bounds.size.width / 2, -20);
    em.emitterSize = CGSizeMake(self.view.bounds.size.width * 1.2, 1);
    CAEmitterCell *c = [CAEmitterCell emitterCell];
    UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(14, 10)];
    c.contents = (id)[r imageWithActions:^(UIGraphicsImageRendererContext *ctx) {
        [[UIColor colorWithRed:1.0 green:0.72 blue:0.8 alpha:0.95] setFill];
        [[UIBezierPath bezierPathWithOvalInRect:CGRectMake(0, 0, 14, 10)] fill];
    }].CGImage;
    c.birthRate = 2.2; c.lifetime = 14; c.velocity = 38; c.velocityRange = 16;
    c.emissionLongitude = M_PI_2; c.emissionRange = 0.5; c.spin = 1.2; c.spinRange = 2.5;
    c.scale = 0.9; c.scaleRange = 0.4; c.alphaSpeed = -0.04; c.xAcceleration = 6;
    em.emitterCells = @[c];
    [self.view.layer addSublayer:em];

    // 进度条：深色描金的卷轴槽 + 金红渐变填充 + 前端一点光
    self.track = [UIView new];
    self.track.backgroundColor = [UIColor colorWithWhite:0.05 alpha:0.72];
    self.track.layer.borderColor = [UIColor colorWithRed:0.86 green:0.72 blue:0.42 alpha:0.9].CGColor;
    self.track.layer.borderWidth = 1.5;
    self.track.layer.cornerRadius = 9;
    self.track.clipsToBounds = YES;
    [self.view addSubview:self.track];
    self.fill = [UIView new];
    self.fill.clipsToBounds = YES;          // 渐变层按整条宽度画，要裁到已完成部分
    CAGradientLayer *gl = [CAGradientLayer layer];
    gl.colors = @[(id)[UIColor colorWithRed:0.95 green:0.78 blue:0.36 alpha:1].CGColor,
                  (id)[UIColor colorWithRed:0.80 green:0.22 blue:0.16 alpha:1].CGColor];
    gl.startPoint = CGPointMake(0, 0.5); gl.endPoint = CGPointMake(1, 0.5);
    [self.fill.layer addSublayer:gl];
    [self.track addSubview:self.fill];
    self.glow = [UIView new];
    self.glow.backgroundColor = [UIColor colorWithRed:1 green:0.95 blue:0.75 alpha:1];
    self.glow.layer.cornerRadius = 7;
    self.glow.layer.shadowColor = [UIColor colorWithRed:1 green:0.85 blue:0.4 alpha:1].CGColor;
    self.glow.layer.shadowOpacity = 1; self.glow.layer.shadowRadius = 10; self.glow.layer.shadowOffset = CGSizeZero;
    [self.view addSubview:self.glow];
    CABasicAnimation *pulse = [CABasicAnimation animationWithKeyPath:@"opacity"];
    pulse.fromValue = @1.0; pulse.toValue = @0.45; pulse.duration = 0.8; pulse.autoreverses = YES; pulse.repeatCount = HUGE_VALF;
    [self.glow.layer addAnimation:pulse forKey:@"pulse"];

    self.label = [UILabel new];
    self.label.textColor = [UIColor colorWithRed:0.98 green:0.92 blue:0.78 alpha:1];
    self.label.font = [UIFont fontWithName:@"STKaiti" size:20] ?: [UIFont boldSystemFontOfSize:18];
    self.label.textAlignment = NSTextAlignmentCenter;
    self.label.shadowColor = UIColor.blackColor; self.label.shadowOffset = CGSizeMake(0, 1);
    [self.view addSubview:self.label];
    self.tip = [UILabel new];
    self.tip.textColor = [UIColor colorWithWhite:1 alpha:0.85];
    self.tip.font = [UIFont fontWithName:@"STKaiti" size:16] ?: [UIFont systemFontOfSize:15];
    self.tip.textAlignment = NSTextAlignmentCenter;
    self.tip.shadowColor = UIColor.blackColor; self.tip.shadowOffset = CGSizeMake(0, 1);
    [self.view addSubview:self.tip];
    [self setFraction:0];
    [self nextTip];
    self.tipTimer = [NSTimer scheduledTimerWithTimeInterval:3.5 target:self selector:@selector(nextTip) userInfo:nil repeats:YES];
}

- (void)viewDidLayoutSubviews
{
    [super viewDidLayoutSubviews];
    CGRect b = self.view.bounds;
    UIEdgeInsets safe = self.view.safeAreaInsets;
    [CATransaction begin]; [CATransaction setDisableActions:YES];
    self.shadeLayer.frame = b;
    [CATransaction commit];
    CGFloat w = MIN(b.size.width * 0.56, 560), h = 18;
    CGFloat y = b.size.height - safe.bottom - 58;
    self.track.frame = CGRectMake((b.size.width - w) / 2, y, w, h);
    self.label.frame = CGRectMake(0, y - 34, b.size.width, 28);
    self.tip.frame = CGRectMake(0, y + h + 8, b.size.width, 22);
    [self setFraction:self.fraction];
}

- (void)setFraction:(double)f
{
    _fraction = f;
    CGFloat w = self.track.bounds.size.width * f;
    self.fill.frame = CGRectMake(0, 0, w, self.track.bounds.size.height);
    ((CALayer *)self.fill.layer.sublayers.firstObject).frame = CGRectMake(0, 0, self.track.bounds.size.width, self.track.bounds.size.height);
    self.glow.frame = CGRectMake(self.track.frame.origin.x + w - 7, self.track.frame.origin.y + 2, 14, 14);
    self.label.text = [NSString stringWithFormat:@"首次启动 · 正在展开仙剑画卷　%d%%", (int)(f * 100)];
}

- (void)nextTip
{
    if (self.tipOrder.count == 0) {                 // 洗牌：一轮里每句只出现一次
        self.tipOrder = [PALTips() mutableCopy];
        for (NSUInteger i = self.tipOrder.count; i > 1; i--)
            [self.tipOrder exchangeObjectAtIndex:i - 1 withObjectAtIndex:arc4random_uniform((uint32_t)i)];
    }
    NSString *s = self.tipOrder.lastObject;
    [self.tipOrder removeLastObject];
    self.tipIndex++;
    if ([s containsString:@"%d"]) s = [NSString stringWithFormat:s, (int)(self.fraction * 300) + 1];
    [UIView transitionWithView:self.tip duration:0.4 options:UIViewAnimationOptionTransitionCrossDissolve
                    animations:^{ self.tip.text = s; } completion:nil];
}

- (void)dealloc { [self.tipTimer invalidate]; }
@end
