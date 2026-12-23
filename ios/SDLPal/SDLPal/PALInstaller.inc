//
// 单文件 IPA 首次启动转换（2026-12-12，用户选「首次启动转换一次」方案 + Q 版全家福等待界面）。
// 被 SDLPal_AppDelegate.m 包含（不改 Xcode 工程文件；打包脚本 tools/make_ipa.sh 把资料包拷进 .app）。
// Mac 版（2026-12-22）的 macos/hdinstall.m 也包含它：读包、转换、小字两边共用，等待界面各写各的（文件后半只给 iOS）。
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

typedef void (^PALProgress)(double fraction);

//
// 资源包读取：.pal98pak = 不压缩的 zip（tools/make_pack.py），整个文件映射进内存，按中央目录记下每个条目的偏移，
// 直接取字节（不解压、不用第三方库）。支持 zip64（条目数超 65535）。
//
@interface PALPak : NSObject
@property (nonatomic, strong) NSData *data;
@property (nonatomic, strong) NSDictionary<NSString *, NSValue *> *entries;   // 名 → NSRange
+ (instancetype)openURL:(NSURL *)url;
- (NSData *)dataFor:(NSString *)name;
- (NSDictionary *)json:(NSString *)name;
@end

@implementation PALPak
static uint16_t PALRd16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
static uint32_t PALRd32(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static uint64_t PALRd64(const uint8_t *p) { return (uint64_t)PALRd32(p) | (uint64_t)PALRd32(p + 4) << 32; }

+ (instancetype)openURL:(NSURL *)url
{
    NSData *d = [NSData dataWithContentsOfURL:url options:NSDataReadingMappedAlways error:nil];
    if (d.length < 22) return nil;
    const uint8_t *b = d.bytes;
    NSUInteger n = d.length;
    long eocd = -1;
    for (long i = (long)n - 22; i >= 0 && i >= (long)n - 22 - 65535; i--)
        if (PALRd32(b + i) == 0x06054b50) { eocd = i; break; }
    if (eocd < 0) return nil;
    uint64_t count = PALRd16(b + eocd + 10), cdOff = PALRd32(b + eocd + 16);
    if ((count == 0xFFFF || cdOff == 0xFFFFFFFF) && eocd >= 20 && PALRd32(b + eocd - 20) == 0x07064b50) {
        uint64_t z64 = PALRd64(b + eocd - 20 + 8);
        if (z64 + 56 <= n && PALRd32(b + z64) == 0x06064b50) { count = PALRd64(b + z64 + 32); cdOff = PALRd64(b + z64 + 48); }
    }
    NSMutableDictionary *ent = [NSMutableDictionary dictionaryWithCapacity:(NSUInteger)count];
    uint64_t p = cdOff;
    for (uint64_t k = 0; k < count && p + 46 <= n && PALRd32(b + p) == 0x02014b50; k++) {
        uint16_t method = PALRd16(b + p + 10), nl = PALRd16(b + p + 28), xl = PALRd16(b + p + 30), cl = PALRd16(b + p + 32);
        uint64_t csize = PALRd32(b + p + 20), usize = PALRd32(b + p + 24), lho = PALRd32(b + p + 42);
        const uint8_t *x = b + p + 46 + nl, *xe = x + xl;
        while (x + 4 <= xe) {                                   // zip64 扩展字段：按 原长 / 压缩长 / 偏移 的顺序补满 0xFFFFFFFF 的那几项
            uint16_t id = PALRd16(x), sz = PALRd16(x + 2);
            if (id == 0x0001) {
                const uint8_t *q = x + 4;
                if (usize == 0xFFFFFFFF) { usize = PALRd64(q); q += 8; }
                if (csize == 0xFFFFFFFF) { csize = PALRd64(q); q += 8; }
                if (lho == 0xFFFFFFFF) { lho = PALRd64(q); }
            }
            x += 4 + sz;
        }
        NSString *name = [[NSString alloc] initWithBytes:b + p + 46 length:nl encoding:NSUTF8StringEncoding];
        if (method == 0 && name && lho + 30 <= n && PALRd32(b + lho) == 0x04034b50) {
            uint64_t start = lho + 30 + PALRd16(b + lho + 26) + PALRd16(b + lho + 28);
            if (start + csize <= n) ent[name] = [NSValue valueWithRange:NSMakeRange((NSUInteger)start, (NSUInteger)csize)];
        }
        p += 46 + nl + xl + cl;
    }
    PALPak *pk = [PALPak new];
    pk.data = d;
    pk.entries = ent;
    return ent[@"pal98pak.json"] ? pk : nil;
}

- (NSData *)dataFor:(NSString *)name
{
    NSValue *v = self.entries[name];
    if (!v) return nil;
    NSRange r = v.rangeValue;                                    // 不拷贝：指向映射内存（PALPak 活着就有效）
    return [NSData dataWithBytesNoCopy:(void *)((const uint8_t *)self.data.bytes + r.location) length:r.length freeWhenDone:NO];
}

- (NSDictionary *)json:(NSString *)name
{
    NSData *d = [self dataFor:name];
    return d ? [NSJSONSerialization JSONObjectWithData:d options:0 error:nil] : nil;
}
@end

@interface PALInstaller : NSObject
+ (NSString *)gameDir;
+ (NSString *)installedVersion;
+ (BOOL)isInstalled;
+ (NSURL *)pendingPack;
+ (NSString *)versionOfPack:(NSURL *)url;
+ (void)installFromPack:(NSURL *)url progress:(PALProgress)progress done:(void (^)(BOOL ok, NSString *err))done;
@end

@implementation PALInstaller

+ (NSString *)supportDir
{
    NSString *dir = [NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES) firstObject];
#if TARGET_OS_OSX
    dir = [dir stringByAppendingPathComponent:@"Pal98HD"];       // Mac 上这个目录是所有 App 共用的，要自己分一层
#endif
    return dir;
}
+ (NSString *)outDir { return [[self supportDir] stringByAppendingPathComponent:@"hd2d"]; }
+ (NSString *)gameDir { return [[self supportDir] stringByAppendingPathComponent:@"game"]; }
+ (NSString *)installedVersion
{
    return [NSString stringWithContentsOfFile:[[self outDir] stringByAppendingPathComponent:@".installed"]
                                     encoding:NSUTF8StringEncoding error:nil];
}
+ (BOOL)isInstalled
{
    return [self installedVersion].length > 0 &&
           [[NSFileManager defaultManager] fileExistsAtPath:[[self gameDir] stringByAppendingPathComponent:@"Sss.mkf"]];
}

+ (NSURL *)pendingPack
/*++
  「文件」App 拖进本 App 文稿、隔空投送（落在 Documents/Inbox）的资源包：取最新的一个。
--*/
{
    NSFileManager *fm = [NSFileManager defaultManager];
    NSString *doc = [NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES) firstObject];
    NSURL *best = nil;
    NSDate *bestDate = nil;
    for (NSString *dir in @[doc, [doc stringByAppendingPathComponent:@"Inbox"]]) {
        for (NSString *f in [fm contentsOfDirectoryAtPath:dir error:nil]) {
            if (![[f.pathExtension lowercaseString] isEqualToString:@"pal98pak"]) continue;
            NSString *p = [dir stringByAppendingPathComponent:f];
            NSDate *m = [fm attributesOfItemAtPath:p error:nil][NSFileModificationDate];
            if (!bestDate || [m compare:bestDate] == NSOrderedDescending) { best = [NSURL fileURLWithPath:p]; bestDate = m; }
        }
    }
    return best;
}

+ (NSString *)versionOfPack:(NSURL *)url
{
    return [[PALPak openURL:url] json:@"pal98pak.json"][@"version"];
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

static BOOL PALConvertImage(NSData *src, NSString *dst)
{
    @autoreleasepool {
        CGImageSourceRef s = src ? CGImageSourceCreateWithData((__bridge CFDataRef)src, NULL) : NULL;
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

+ (void)installFromPack:(NSURL *)url progress:(PALProgress)progress done:(void (^)(BOOL, NSString *))done
{
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSFileManager *fm = [NSFileManager defaultManager];
        NSString *outDir = [self outDir], *gameDir = [self gameDir];
        BOOL scoped = [url startAccessingSecurityScopedResource];   // 「文件」App 里原地打开的包要申请访问
        PALPak *pak = [PALPak openURL:url];
        NSDictionary *man = [pak json:@"hd2d_pack/manifest.json"];
        NSString *ver = man[@"version"];
        if (!pak || !ver) {
            if (scoped) [url stopAccessingSecurityScopedResource];
            dispatch_async(dispatch_get_main_queue(), ^{ done(NO, @"这个文件不是仙剑98高清资源包，或者文件不完整"); });
            return;
        }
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
        // 原版游戏文件：game/… → Application Support/game（不进 iCloud 备份）
        NSMutableArray<NSString *> *gameFiles = [NSMutableArray array];
        for (NSString *k in pak.entries) if ([k hasPrefix:@"game/"] && ![k hasSuffix:@"/"]) [gameFiles addObject:k];
        [fm createDirectoryAtPath:gameDir withIntermediateDirectories:YES attributes:nil error:nil];
        [[NSURL fileURLWithPath:gameDir] setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:nil];
        __block long total = 0;
        for (NSString *v in videos) total += [man[@"videos"][[v stringByDeletingLastPathComponent]] intValue];
        total += images.count + plain.count / 5 + gameFiles.count + 1;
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
                    // 视频解码要文件：先把这段 mp4 写到临时目录
                    NSString *tmpv = [NSTemporaryDirectory() stringByAppendingPathComponent:
                                      [[seg stringByReplacingOccurrencesOfString:@"/" withString:@"_"] stringByAppendingString:@".mp4"]];
                    BOOL w = [[pak dataFor:[@"hd2d_pack/" stringByAppendingString:v]] writeToFile:tmpv atomically:NO];
                    if (!w || PALConvertVideo(tmpv, dir, expect, ^{ add(1); }) != expect) {
                        [lock lock]; failed++; [lock unlock];
                    }
                    [fm removeItemAtPath:tmpv error:nil];
                } else add(expect);
                dispatch_semaphore_signal(sem);
            });
        }
        // 原样文件（精灵、法线深度、界面、灯光…）和原版游戏文件：从包里直接写出；已有且大小一样就跳过（中断后续做）
        BOOL (^put)(NSString *, NSString *) = ^BOOL(NSString *entry, NSString *d) {
            NSData *data = [pak dataFor:entry];
            if (!data) return NO;
            NSNumber *have = [fm attributesOfItemAtPath:d error:nil][NSFileSize];
            if (have && have.unsignedLongLongValue == data.length) return YES;
            return [data writeToFile:d atomically:YES];
        };
        dispatch_apply(gameFiles.count, dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^(size_t i) {
            @autoreleasepool {
                NSString *d = [gameDir stringByAppendingPathComponent:[gameFiles[i] substringFromIndex:5]];
                [[NSFileManager new] createDirectoryAtPath:[d stringByDeletingLastPathComponent] withIntermediateDirectories:YES attributes:nil error:nil];
                if (!put(gameFiles[i], d)) { [lock lock]; failed++; [lock unlock]; }
                add(1);
            }
        });
        dispatch_apply(plain.count, dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^(size_t i) {
            @autoreleasepool {
                if (!put([@"hd2d_pack/" stringByAppendingString:plain[i]], [outDir stringByAppendingPathComponent:plain[i]])) {
                    [lock lock]; failed++; [lock unlock];
                }
                if (i % 5 == 4) add(1);
            }
        });
        // 地图整景图 AVIF → JPEG，多核并行
        dispatch_apply(images.count, dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^(size_t i) {
            NSString *r = images[i];
            NSString *d = [[outDir stringByAppendingPathComponent:[r stringByDeletingPathExtension]] stringByAppendingPathExtension:@"jpg"];
            if (![fm fileExistsAtPath:d] && !PALConvertImage([pak dataFor:[@"hd2d_pack/" stringByAppendingString:r]], d)) {
                [lock lock]; failed++; [lock unlock];
            }
            add(1);
        });
        dispatch_group_wait(g, DISPATCH_TIME_FOREVER);

        BOOL ok = failed == 0;
        if (scoped) [url stopAccessingSecurityScopedResource];
        if (ok) {
            [ver writeToFile:[outDir stringByAppendingPathComponent:@".installed"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
#if !TARGET_OS_OSX      // Mac 没有沙盒，「家目录」是玩家整个用户目录：删了就是删玩家下载的原件
            // 包在本 App 自己的目录里（拖进文稿的、选择器复制进来的、隔空投送 / 「文件」App 打开时系统复制进来的）：
            // 装完删掉，省 1.9G。「文件」App 里别处的原件不动（2026-12-12 改成复制模式后，副本落在 tmp/…-Inbox，原来的判断漏了它）
            NSString *home = [[NSHomeDirectory() stringByResolvingSymlinksInPath] stringByAppendingString:@"/"];
            NSString *path = [url.path stringByResolvingSymlinksInPath];
            if ([path hasPrefix:home]) [fm removeItemAtURL:url error:nil];
#endif
        }
        dispatch_async(dispatch_get_main_queue(), ^{
            progress(1.0);
            done(ok, ok ? nil : [NSString stringWithFormat:@"%d 个文件没转成功", failed]);
        });
    });
}
@end

// 等待时轮换的趣味小字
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

#if !TARGET_OS_OSX
// ---------------------------------------------------------------------------------------------------------------------
// 等待界面：全家福底图完整显示（两侧用同一张图模糊放大铺满），桃花瓣缓缓飘落，底部金色卷轴进度条 + 轮换的趣味小字。
// ---------------------------------------------------------------------------------------------------------------------
@interface PALInstallViewController : UIViewController
@property (nonatomic, strong) UIView *track, *fill, *glow;
@property (nonatomic, strong) UILabel *label, *tip;
@property (nonatomic) double fraction;
@property (nonatomic, strong) NSTimer *tipTimer;
@property (nonatomic, weak) CAGradientLayer *shadeLayer;
@property (nonatomic, strong) UIButton *pickButton;
@property (nonatomic) BOOL importMode;
@property (nonatomic, copy) void (^onPick)(void);
- (void)showImport:(NSString *)message onPick:(void (^)(void))onPick;
- (void)showProgress;
@property (nonatomic) NSUInteger tipIndex;
@property (nonatomic, strong) NSMutableArray<NSString *> *tipOrder;
@end

@implementation PALInstallViewController

- (UIInterfaceOrientationMask)supportedInterfaceOrientations { return UIInterfaceOrientationMaskLandscape; }
- (BOOL)prefersStatusBarHidden { return YES; }
- (BOOL)prefersHomeIndicatorAutoHidden { return YES; }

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
    self.pickButton.frame = CGRectMake((b.size.width - 220) / 2, y - 14, 220, 44);
    if (self.importMode) self.label.frame = CGRectMake(0, y - 56, b.size.width, 28);
    [self setFraction:self.fraction];
}

- (void)showImport:(NSString *)message onPick:(void (^)(void))onPick
/*++
  没有资源包时：同一张全家福，进度条换成「选择资源包」按钮 + 说明（2026-12-12 用户：App 和资源包拆开，iOS 导入资源包）。
--*/
{
    [self loadViewIfNeeded];
    self.importMode = YES;
    self.onPick = onPick;
    self.track.hidden = self.glow.hidden = YES;
    self.label.text = message;
    self.tip.text = @"选中后要先复制进来，1.9G 需要等一会儿；也可以在「文件」App 里点资源包，或用隔空投送发到本机";
    [self.tipTimer invalidate];
    if (!self.pickButton) {
        UIButton *b = [UIButton buttonWithType:UIButtonTypeCustom];
        [b setTitle:@"选择资源包" forState:UIControlStateNormal];
        b.titleLabel.font = [UIFont fontWithName:@"STKaiti" size:22] ?: [UIFont boldSystemFontOfSize:20];
        [b setTitleColor:[UIColor colorWithRed:0.25 green:0.08 blue:0.04 alpha:1] forState:UIControlStateNormal];
        b.backgroundColor = [UIColor colorWithRed:0.95 green:0.80 blue:0.42 alpha:0.95];
        b.layer.cornerRadius = 22;
        b.layer.borderColor = [UIColor colorWithRed:0.55 green:0.25 blue:0.10 alpha:1].CGColor;
        b.layer.borderWidth = 1.5;
        [b addTarget:self action:@selector(pickTapped) forControlEvents:UIControlEventTouchUpInside];
        [self.view addSubview:b];
        self.pickButton = b;
    }
    self.pickButton.hidden = NO;
    [self.view setNeedsLayout];
}

- (void)pickTapped { if (self.onPick) self.onPick(); }

- (void)showProgress
{
    self.importMode = NO;
    self.pickButton.hidden = YES;
    self.track.hidden = self.glow.hidden = NO;
    [self.tipTimer invalidate];
    self.tipOrder = nil;
    [self setFraction:0];
    [self nextTip];
    self.tipTimer = [NSTimer scheduledTimerWithTimeInterval:3.5 target:self selector:@selector(nextTip) userInfo:nil repeats:YES];
}

- (void)setFraction:(double)f
{
    _fraction = f;
    if (self.importMode) return;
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
#endif   // !TARGET_OS_OSX
