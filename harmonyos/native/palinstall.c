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
// harmonyos/native/palinstall.c: 导入 .pal98pak 资源包 + 首次转换（libpalinstall.so，ArkTS 页面调用）。
//
// 和 iOS（PALInstaller.inc）/ 安卓（InstallActivity.java）同一套资源包与产物：
//   .pal98pak = 不压缩的 zip（pal98pak.json + game/ + hd2d_pack/）。直接按偏移从包里读（用户选中的文件不复制一份）。
//   game/**                 → files/game/**（原样）
//   hd2d_pack/map/**/x.avif → files/hd2d/map/**/x.jpg（dav1d 软解 AVIF，系统 ImagePacker 存 JPEG q85）
//   hd2d_pack/**/frames.mp4 → files/hd2d/**/0000.jpg …（系统硬件 HEVC 解码器顺序解，帧数按 manifest 补齐）
//   hd2d_pack/其余          → files/hd2d/**（精灵 / 法线深度 WebP、界面、字形、灯光…原样）
// 可中断续做：每个输出先写 .tmp 再改名；files/hd2d/.installing 记版本号，同版本重进只补缺的；版本变了旧目录改名后台删掉重来。
// 完成写 files/hd2d/.installed（内容 = 资源包版本号）。
//
// 鸿蒙系统图片解码不认 AVIF，所以带了 dav1d（3rd/dav1d，只编 8 位）。地图块是 512x512 的 4:4:4 8 位 AV1 静态图。
//

#include <napi/native_api.h>
#include <dlfcn.h>
#include <hilog/log.h>
#include <multimedia/image_framework/image/image_packer_native.h>
#include <multimedia/image_framework/image/pixelmap_native.h>
#include <multimedia/player_framework/native_avsource.h>
#include <multimedia/player_framework/native_avdemuxer.h>
#include <multimedia/player_framework/native_avcodec_videodecoder.h>
#include <multimedia/player_framework/native_avcodec_base.h>
#include <multimedia/player_framework/native_avbuffer.h>
#include <multimedia/player_framework/native_avformat.h>
#include <dav1d/dav1d.h>

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <time.h>
#include <unistd.h>

#undef LOG_DOMAIN
#undef LOG_TAG
#define LOG_DOMAIN 0x0098
#define LOG_TAG    "pal98-install"
#define LOGI(...) OH_LOG_Print(LOG_APP, LOG_INFO, LOG_DOMAIN, LOG_TAG, __VA_ARGS__)
#define LOGW(...) OH_LOG_Print(LOG_APP, LOG_WARN, LOG_DOMAIN, LOG_TAG, __VA_ARGS__)

#define JPEG_QUALITY 85

// ---------------------------------------------------------------------------------------------------------------
// 小工具
// ---------------------------------------------------------------------------------------------------------------

static uint16_t rd16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
static uint32_t rd32(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static uint64_t rd64(const uint8_t *p) { return (uint64_t)rd32(p) | (uint64_t)rd32(p + 4) << 32; }
static uint32_t be32(const uint8_t *p) { return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3]; }
static uint64_t be64(const uint8_t *p) { return (uint64_t)be32(p) << 32 | be32(p + 4); }
static uint16_t be16(const uint8_t *p) { return (uint16_t)(p[0] << 8 | p[1]); }

static int read_full(int fd, void *buf, size_t n, uint64_t off)
{
    uint8_t *b = (uint8_t *)buf;
    while (n > 0) {
        ssize_t r = pread(fd, b, n, (off_t)off);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return -1;
        b += r; n -= (size_t)r; off += (uint64_t)r;
    }
    return 0;
}

static void mkdirs(const char *path)          // mkdir -p（含最后一段）
{
    char tmp[1024];
    size_t n = strlen(path);
    if (n >= sizeof(tmp)) return;
    memcpy(tmp, path, n + 1);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') { *p = '\0'; mkdir(tmp, 0755); *p = '/'; }
    }
    mkdir(tmp, 0755);
}

static void mkparent(const char *path)
{
    char tmp[1024];
    const char *s = strrchr(path, '/');
    if (s == NULL || (size_t)(s - path) >= sizeof(tmp)) return;
    memcpy(tmp, path, (size_t)(s - path));
    tmp[s - path] = '\0';
    mkdirs(tmp);
}

static int exists(const char *path)
{
    struct stat st;
    return stat(path, &st) == 0;
}

static void rmtree(const char *path)
{
    DIR *d = opendir(path);
    if (d == NULL) { unlink(path); return; }
    struct dirent *e;
    char sub[1024];
    while ((e = readdir(d)) != NULL) {
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
        snprintf(sub, sizeof(sub), "%s/%s", path, e->d_name);
        if (e->d_type == DT_DIR) rmtree(sub); else unlink(sub);
    }
    closedir(d);
    rmdir(path);
}

static char *read_text(const char *path)
{
    FILE *fp = fopen(path, "rb");
    if (fp == NULL) return NULL;
    char *s = (char *)calloc(1, 256);
    size_t n = s ? fread(s, 1, 255, fp) : 0;
    fclose(fp);
    if (s) { while (n > 0 && (s[n - 1] == '\n' || s[n - 1] == '\r' || s[n - 1] == ' ')) s[--n] = '\0'; }
    return s;
}

static int write_text(const char *path, const char *text)
{
    FILE *fp = fopen(path, "wb");
    if (fp == NULL) return -1;
    fputs(text, fp);
    fclose(fp);
    return 0;
}

// JSON 里 "key": "value" 取字符串（资源包清单很简单，不引 JSON 库）
static int json_str(const char *js, const char *key, char *out, size_t cb)
{
    char pat[64];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(js, pat);
    if (p == NULL) return -1;
    p = strchr(p + strlen(pat), ':');
    if (p == NULL) return -1;
    p = strchr(p, '"');
    if (p == NULL) return -1;
    const char *e = strchr(p + 1, '"');
    if (e == NULL || (size_t)(e - p - 1) >= cb) return -1;
    memcpy(out, p + 1, (size_t)(e - p - 1));
    out[e - p - 1] = '\0';
    return 0;
}

// ---------------------------------------------------------------------------------------------------------------
// 资源包（不压缩的 zip，支持 zip64）
// ---------------------------------------------------------------------------------------------------------------

typedef struct {
    char     *name;
    uint64_t  lho;       // 本地文件头偏移
    uint64_t  size;
    int       kind;      // 0 跳过，1 原样复制，2 AVIF → JPEG，3 视频 → 逐帧 JPEG
    int       frames;    // kind 3：清单里的帧数
} PakEntry;

typedef struct {
    int        fd;
    uint64_t   fsize;
    PakEntry  *e;
    size_t     n;
} Pak;

static void pak_free(Pak *pk)
{
    for (size_t i = 0; i < pk->n; i++) free(pk->e[i].name);
    free(pk->e);
    pk->e = NULL;
    pk->n = 0;
}

static int pak_open(Pak *pk, int fd)
{
    struct stat st;
    memset(pk, 0, sizeof(*pk));
    pk->fd = fd;
    if (fstat(fd, &st) != 0 || st.st_size < 22) return -1;
    pk->fsize = (uint64_t)st.st_size;

    size_t tail = (size_t)(pk->fsize < 65536 + 22 + 20 ? pk->fsize : 65536 + 22 + 20);
    uint8_t *t = (uint8_t *)malloc(tail);
    if (t == NULL || read_full(fd, t, tail, pk->fsize - tail) != 0) { free(t); return -1; }
    long eocd = -1;
    for (long i = (long)tail - 22; i >= 0; i--) if (rd32(t + i) == 0x06054b50) { eocd = i; break; }
    if (eocd < 0) { free(t); return -1; }
    uint64_t count = rd16(t + eocd + 10), cdsize = rd32(t + eocd + 12), cdoff = rd32(t + eocd + 16);
    if ((count == 0xFFFF || cdoff == 0xFFFFFFFF || cdsize == 0xFFFFFFFF) && eocd >= 20 && rd32(t + eocd - 20) == 0x07064b50) {
        uint64_t z64 = rd64(t + eocd - 20 + 8);
        uint8_t z[56];
        if (read_full(fd, z, sizeof(z), z64) == 0 && rd32(z) == 0x06064b50) {
            count = rd64(z + 32); cdsize = rd64(z + 40); cdoff = rd64(z + 48);
        }
    }
    free(t);
    if (cdoff + cdsize > pk->fsize || count > 10000000) return -1;

    uint8_t *cd = (uint8_t *)malloc((size_t)cdsize);
    if (cd == NULL || read_full(fd, cd, (size_t)cdsize, cdoff) != 0) { free(cd); return -1; }
    pk->e = (PakEntry *)calloc((size_t)count, sizeof(PakEntry));
    if (pk->e == NULL) { free(cd); return -1; }
    uint64_t p = 0;
    for (uint64_t k = 0; k < count && p + 46 <= cdsize && rd32(cd + p) == 0x02014b50; k++) {
        uint16_t method = rd16(cd + p + 10), nl = rd16(cd + p + 28), xl = rd16(cd + p + 30), cl = rd16(cd + p + 32);
        uint64_t csize = rd32(cd + p + 20), usize = rd32(cd + p + 24), lho = rd32(cd + p + 42);
        const uint8_t *x = cd + p + 46 + nl, *xe = x + xl;
        if (p + 46 + nl + xl > cdsize) break;
        while (x + 4 <= xe) {
            uint16_t id = rd16(x), sz = rd16(x + 2);
            if (id == 0x0001) {
                const uint8_t *q = x + 4;
                if (usize == 0xFFFFFFFF) { usize = rd64(q); q += 8; }
                if (csize == 0xFFFFFFFF) { csize = rd64(q); q += 8; }
                if (lho == 0xFFFFFFFF) { lho = rd64(q); }
            }
            x += 4 + sz;
        }
        if (method == 0 && csize == usize) {
            PakEntry *e = &pk->e[pk->n];
            e->name = strndup((const char *)cd + p + 46, nl);
            e->lho = lho;
            e->size = csize;
            if (e->name) pk->n++;
        }
        p += 46 + (uint64_t)nl + xl + cl;
    }
    free(cd);
    return pk->n > 0 ? 0 : -1;
}

static const PakEntry *pak_find(const Pak *pk, const char *name)
{
    for (size_t i = 0; i < pk->n; i++) if (!strcmp(pk->e[i].name, name)) return &pk->e[i];
    return NULL;
}

// 条目数据在包里的起点（读本地文件头）
static int pak_data_offset(const Pak *pk, const PakEntry *e, uint64_t *off)
{
    uint8_t h[30];
    if (read_full(pk->fd, h, sizeof(h), e->lho) != 0 || rd32(h) != 0x04034b50) return -1;
    *off = e->lho + 30 + rd16(h + 26) + rd16(h + 28);
    return (*off + e->size <= pk->fsize) ? 0 : -1;
}

static char *pak_read(const Pak *pk, const char *name)
{
    const PakEntry *e = pak_find(pk, name);
    uint64_t off;
    if (e == NULL || e->size > (64 << 20) || pak_data_offset(pk, e, &off) != 0) return NULL;
    char *s = (char *)malloc((size_t)e->size + 1);
    if (s == NULL || read_full(pk->fd, s, (size_t)e->size, off) != 0) { free(s); return NULL; }
    s[e->size] = '\0';
    return s;
}

// ---------------------------------------------------------------------------------------------------------------
// 进度（ArkTS 每 200 毫秒来取一次）
// ---------------------------------------------------------------------------------------------------------------

// 空间估算：地图块 AVIF → JPEG、过场 HEVC → 逐帧 JPEG 各涨多少倍（实测日志 "space:" / "install done" 校准）
#define JPEG_PER_AVIF   2.0
#define JPEG_PER_VIDEO  7.5
#define SPACE_MARGIN    (300LL << 20)

static struct {
    atomic_int    running, finished, failed, stage;   // stage: 0 读包，1 转换，2 完成
    atomic_llong  done, total;
    atomic_llong  jpegBytes;                          // 这次转出来的地图块字节数（写日志，校准空间估算）
    char          message[256];
    char          files[512];
} g;

typedef struct {
    Pak         pak;
    char        game[600], art[600], version[64];
    atomic_long next;
    atomic_int  vnext;
    PakEntry  **videos;
    int         nvideos;
    char        pakpath[600];   // 从 files/ 里自动导入的包，做完删掉
} Job;

// ---------------------------------------------------------------------------------------------------------------
// JPEG（系统 ImagePacker）
// ---------------------------------------------------------------------------------------------------------------

typedef struct {
    OH_ImagePackerNative *packer;
    OH_PackingOptions    *opts;
} Jpeg;

static int jpeg_init(Jpeg *j)
{
    static char mime[] = "image/jpeg";
    Image_MimeType mt = { mime, sizeof(mime) - 1 };
    memset(j, 0, sizeof(*j));
    if (OH_ImagePackerNative_Create(&j->packer) != IMAGE_SUCCESS) return -1;
    if (OH_PackingOptions_Create(&j->opts) != IMAGE_SUCCESS) return -1;
    OH_PackingOptions_SetMimeType(j->opts, &mt);
    OH_PackingOptions_SetQuality(j->opts, JPEG_QUALITY);
    return 0;
}

static void jpeg_free(Jpeg *j)
{
    if (j->opts) OH_PackingOptions_Release(j->opts);
    if (j->packer) OH_ImagePackerNative_Release(j->packer);
}

static int jpeg_write(Jpeg *j, uint8_t *rgba, int w, int h, const char *dst)
{
    OH_Pixelmap_InitializationOptions *io = NULL;
    OH_PixelmapNative *pm = NULL;
    char tmp[1024];
    int ok = -1;
    snprintf(tmp, sizeof(tmp), "%s.tmp", dst);
    if (OH_PixelmapInitializationOptions_Create(&io) != IMAGE_SUCCESS) return -1;
    OH_PixelmapInitializationOptions_SetWidth(io, (uint32_t)w);
    OH_PixelmapInitializationOptions_SetHeight(io, (uint32_t)h);
    OH_PixelmapInitializationOptions_SetPixelFormat(io, PIXEL_FORMAT_RGBA_8888);
    OH_PixelmapInitializationOptions_SetSrcPixelFormat(io, PIXEL_FORMAT_RGBA_8888);
    OH_PixelmapInitializationOptions_SetAlphaType(io, PIXELMAP_ALPHA_TYPE_OPAQUE);
    if (OH_PixelmapNative_CreatePixelmap(rgba, (size_t)w * h * 4, io, &pm) == IMAGE_SUCCESS) {
        int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
        if (fd >= 0) {
            Image_ErrorCode rc = OH_ImagePackerNative_PackToFileFromPixelmap(j->packer, j->opts, pm, fd);
            close(fd);
            if (rc == IMAGE_SUCCESS && rename(tmp, dst) == 0) ok = 0;
            else { LOGW("pack %{public}s failed (%{public}d)", dst, (int)rc); unlink(tmp); }
        }
        OH_PixelmapNative_Release(pm);
    }
    OH_PixelmapInitializationOptions_Release(io);
    return ok;
}

// ---------------------------------------------------------------------------------------------------------------
// AVIF（只取主图：pitm → iloc 的 extent；不管 alpha 辅助图，地图块的透明另有 .a.png）
// ---------------------------------------------------------------------------------------------------------------

static const uint8_t *box_find(const uint8_t *p, const uint8_t *end, const char *type, const uint8_t **bend)
{
    while (p + 8 <= end) {
        uint64_t sz = be32(p);
        size_t hdr = 8;
        if (sz == 1 && p + 16 <= end) { sz = be64(p + 8); hdr = 16; }
        else if (sz == 0) sz = (uint64_t)(end - p);
        if (sz < hdr || sz > (uint64_t)(end - p)) return NULL;
        if (!memcmp(p + 4, type, 4)) { *bend = p + sz; return p + hdr; }
        p += sz;
    }
    return NULL;
}

static uint64_t rdn(const uint8_t **p, int n)
{
    uint64_t v = 0;
    for (int i = 0; i < n; i++) v = v << 8 | *(*p)++;
    return v;
}

// 成功返回 AV1 数据（malloc，调用方 free），长度写 *len
static uint8_t *avif_primary(const uint8_t *f, size_t n, size_t *len)
{
    const uint8_t *end = f + n, *mend, *bend;
    const uint8_t *meta = box_find(f, end, "meta", &mend);
    if (meta == NULL || meta + 4 > mend) return NULL;
    meta += 4;                                               // FullBox
    uint32_t primary = 1;
    const uint8_t *pitm = box_find(meta, mend, "pitm", &bend);
    if (pitm != NULL && pitm + 6 <= bend) primary = pitm[0] == 0 ? be16(pitm + 4) : be32(pitm + 4);
    const uint8_t *iloc = box_find(meta, mend, "iloc", &bend);
    if (iloc == NULL || iloc + 8 > bend) return NULL;
    int ver = iloc[0];
    const uint8_t *q = iloc + 4;
    int offsz = q[0] >> 4, lensz = q[0] & 15, basesz = q[1] >> 4, idxsz = (ver == 1 || ver == 2) ? (q[1] & 15) : 0;
    q += 2;
    uint32_t items = ver < 2 ? (uint32_t)rdn(&q, 2) : (uint32_t)rdn(&q, 4);
    for (uint32_t i = 0; i < items && q < bend; i++) {
        uint32_t id = ver < 2 ? (uint32_t)rdn(&q, 2) : (uint32_t)rdn(&q, 4);
        int method = 0;
        if (ver == 1 || ver == 2) method = (int)(rdn(&q, 2) & 15);
        q += 2;                                              // data_reference_index
        uint64_t base = rdn(&q, basesz);
        uint16_t ext = (uint16_t)rdn(&q, 2);
        uint8_t *out = NULL;
        size_t total = 0;
        for (uint16_t k = 0; k < ext && q <= bend; k++) {
            if (idxsz) rdn(&q, idxsz);
            uint64_t off = rdn(&q, offsz), l = rdn(&q, lensz);
            if (id != primary) continue;
            const uint8_t *src;
            if (method == 0) src = f + base + off;
            else if (method == 1) {                          // idat
                const uint8_t *iend, *idat = box_find(meta, mend, "idat", &iend);
                if (idat == NULL) { free(out); return NULL; }
                src = idat + base + off;
            } else { free(out); return NULL; }
            if (l == 0) l = (uint64_t)(end - src);
            if (src < f || src + l > end) { free(out); return NULL; }
            uint8_t *grown = (uint8_t *)realloc(out, total + (size_t)l);
            if (grown == NULL) { free(out); return NULL; }
            out = grown;
            memcpy(out + total, src, (size_t)l);
            total += (size_t)l;
        }
        if (id == primary) { *len = total; return out; }
    }
    return NULL;
}

static void nofree(const uint8_t *buf, void *cookie) { (void)buf; (void)cookie; }

static inline uint8_t clamp8(int v) { return (uint8_t)(v < 0 ? 0 : (v > 255 ? 255 : v)); }

//
// YUV → RGB 系数（定点 16 位）：按矩阵（BT.601 / 709 / 2020）和范围。
//
typedef struct { int ycoef, yoff, rv, gu, gv, bu; } Yuv2Rgb;

static Yuv2Rgb yuv_coefs(int matrix, int full)
{
    double kr = 0.299, kb = 0.114;                         // BT.601（5 / 6），也是没写时的缺省
    if (matrix == 1) { kr = 0.2126; kb = 0.0722; }        // BT.709
    else if (matrix == 9 || matrix == 10) { kr = 0.2627; kb = 0.0593; }
    double kg = 1.0 - kr - kb;
    double ys = full ? 1.0 : 255.0 / 219.0, cs = full ? 1.0 : 255.0 / 224.0;
    Yuv2Rgb c;
    c.ycoef = (int)(ys * 65536 + 0.5);
    c.yoff = full ? 0 : 16;
    c.rv = (int)(2 * (1 - kr) * cs * 65536 + 0.5);
    c.bu = (int)(2 * (1 - kb) * cs * 65536 + 0.5);
    c.gu = (int)(2 * (1 - kb) * kb / kg * cs * 65536 + 0.5);
    c.gv = (int)(2 * (1 - kr) * kr / kg * cs * 65536 + 0.5);
    return c;
}

static inline void yuv_px(const Yuv2Rgb *c, int y, int u, int v, uint8_t *o)
{
    int yy = (y - c->yoff) * c->ycoef + 32768;
    u -= 128; v -= 128;
    o[0] = clamp8((yy + c->rv * v) >> 16);
    o[1] = clamp8((yy - c->gu * u - c->gv * v) >> 16);
    o[2] = clamp8((yy + c->bu * u) >> 16);
    o[3] = 255;
}

static int avif_to_jpeg(Dav1dContext *dav, Jpeg *jp, const uint8_t *file, size_t n, const char *dst)
{
    size_t len = 0;
    uint8_t *obu = avif_primary(file, n, &len);
    if (obu == NULL) { LOGW("avif parse failed: %{public}s", dst); return -1; }
    Dav1dData data = { 0 };
    Dav1dPicture pic = { 0 };
    int rc = -1, got = 0;
    if (dav1d_data_wrap(&data, obu, len, nofree, NULL) == 0) {
        int r;
        do {
            r = dav1d_send_data(dav, &data);
            if (r < 0 && r != DAV1D_ERR(EAGAIN)) break;
            int g2 = dav1d_get_picture(dav, &pic);
            if (g2 == 0) { got = 1; break; }
        } while (data.sz > 0);
        if (!got) {
            for (int tries = 0; tries < 64 && !got; tries++) {
                int g2 = dav1d_get_picture(dav, &pic);
                if (g2 == 0) got = 1;
                else if (g2 != DAV1D_ERR(EAGAIN)) break;
            }
        }
        dav1d_data_unref(&data);
    }
    if (got && pic.p.bpc == 8) {
        int w = pic.p.w, h = pic.p.h;
        uint8_t *rgba = (uint8_t *)malloc((size_t)w * h * 4);
        const Dav1dSequenceHeader *sh = pic.seq_hdr;
        int full = sh ? sh->color_range : 1, mtrx = sh ? (int)sh->mtrx : 6;
        if (rgba != NULL) {
            const uint8_t *Y = (const uint8_t *)pic.data[0], *U = (const uint8_t *)pic.data[1], *V = (const uint8_t *)pic.data[2];
            ptrdiff_t ys = pic.stride[0], cs = pic.stride[1];
            int sx = pic.p.layout == DAV1D_PIXEL_LAYOUT_I444 ? 0 : 1;
            int sy = pic.p.layout == DAV1D_PIXEL_LAYOUT_I420 ? 1 : 0;
            if (pic.p.layout == DAV1D_PIXEL_LAYOUT_I400) {
                for (int yy = 0; yy < h; yy++)
                    for (int xx = 0; xx < w; xx++) {
                        uint8_t *o = rgba + ((size_t)yy * w + xx) * 4;
                        o[0] = o[1] = o[2] = Y[yy * ys + xx]; o[3] = 255;
                    }
            } else if (mtrx == DAV1D_MC_IDENTITY) {             // GBR：Y = G，U = B，V = R
                for (int yy = 0; yy < h; yy++)
                    for (int xx = 0; xx < w; xx++) {
                        uint8_t *o = rgba + ((size_t)yy * w + xx) * 4;
                        o[0] = V[(yy >> sy) * cs + (xx >> sx)]; o[1] = Y[yy * ys + xx]; o[2] = U[(yy >> sy) * cs + (xx >> sx)]; o[3] = 255;
                    }
            } else {
                Yuv2Rgb c = yuv_coefs(mtrx, full);
                for (int yy = 0; yy < h; yy++) {
                    const uint8_t *yr = Y + yy * ys, *ur = U + (yy >> sy) * cs, *vr = V + (yy >> sy) * cs;
                    uint8_t *o = rgba + (size_t)yy * w * 4;
                    for (int xx = 0; xx < w; xx++, o += 4) yuv_px(&c, yr[xx], ur[xx >> sx], vr[xx >> sx], o);
                }
            }
            rc = jpeg_write(jp, rgba, w, h, dst);
            free(rgba);
        }
    } else if (got) {
        LOGW("avif %{public}s: %{public}d bpc not supported", dst, pic.p.bpc);
    } else {
        LOGW("avif decode failed: %{public}s", dst);
    }
    if (got) dav1d_picture_unref(&pic);
    dav1d_flush(dav);
    free(obu);
    return rc;
}

// ---------------------------------------------------------------------------------------------------------------
// 原样复制
// ---------------------------------------------------------------------------------------------------------------

#define COPY_BUF (1 << 20)
static int copy_out(int fd, uint64_t off, uint64_t size, const char *dst, uint8_t *buf)
{
    struct stat st;
    char tmp[1024];
    if (stat(dst, &st) == 0 && (uint64_t)st.st_size == size) return 0;   // 续做：已经有了
    snprintf(tmp, sizeof(tmp), "%s.tmp", dst);
    int out = open(tmp, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (out < 0) return -1;
    int rc = 0;
    while (size > 0 && rc == 0) {
        size_t n = size > COPY_BUF ? COPY_BUF : (size_t)size;
        if (read_full(fd, buf, n, off) != 0) { rc = -1; break; }
        uint8_t *b = buf;
        size_t left = n;
        while (left > 0) {
            ssize_t w = write(out, b, left);
            if (w < 0 && errno == EINTR) continue;
            if (w <= 0) { rc = -1; break; }
            b += w; left -= (size_t)w;
        }
        off += n; size -= n;
    }
    close(out);
    if (rc == 0 && rename(tmp, dst) == 0) return 0;
    unlink(tmp);
    return -1;
}

// ---------------------------------------------------------------------------------------------------------------
// 视频 → 逐帧 JPEG（系统解码器，缓冲模式 NV12 输出）
// ---------------------------------------------------------------------------------------------------------------

#define VQ 32
typedef struct {
    pthread_mutex_t mu;
    pthread_cond_t  cv;
    uint32_t        in_idx[VQ], out_idx[VQ];
    OH_AVBuffer    *in_buf[VQ], *out_buf[VQ];
    int             nin, nout, error, changed;
} VCtx;

static void v_onerror(OH_AVCodec *c, int32_t err, void *u) { VCtx *v = (VCtx *)u; pthread_mutex_lock(&v->mu); v->error = err ? err : -1; pthread_cond_signal(&v->cv); pthread_mutex_unlock(&v->mu); }
static void v_onformat(OH_AVCodec *c, OH_AVFormat *f, void *u) { VCtx *v = (VCtx *)u; pthread_mutex_lock(&v->mu); v->changed = 1; pthread_mutex_unlock(&v->mu); }
static void v_onin(OH_AVCodec *c, uint32_t i, OH_AVBuffer *b, void *u)
{
    VCtx *v = (VCtx *)u;
    pthread_mutex_lock(&v->mu);
    if (v->nin < VQ) { v->in_idx[v->nin] = i; v->in_buf[v->nin] = b; v->nin++; }
    pthread_cond_signal(&v->cv);
    pthread_mutex_unlock(&v->mu);
}
static void v_onout(OH_AVCodec *c, uint32_t i, OH_AVBuffer *b, void *u)
{
    VCtx *v = (VCtx *)u;
    pthread_mutex_lock(&v->mu);
    if (v->nout < VQ) { v->out_idx[v->nout] = i; v->out_buf[v->nout] = b; v->nout++; }
    pthread_cond_signal(&v->cv);
    pthread_mutex_unlock(&v->mu);
}

static int video_to_jpegs(int fd, uint64_t off, uint64_t size, const char *dir, int expect, Jpeg *jp)
{
    char path[1024];
    int n = 0;
    snprintf(path, sizeof(path), "%s/%04d.jpg", dir, expect - 1);
    if (expect > 0 && exists(path)) { atomic_fetch_add(&g.done, expect); return expect; }

    OH_AVSource *src = OH_AVSource_CreateWithFD(fd, (int64_t)off, (int64_t)size);
    if (src == NULL) { LOGW("video source failed: %{public}s", dir); return -1; }
    OH_AVFormat *sf = OH_AVSource_GetSourceFormat(src);
    int32_t tracks = 0, track = -1, w = 0, h = 0;
    const char *mime = NULL;
    OH_AVFormat_GetIntValue(sf, OH_MD_KEY_TRACK_COUNT, &tracks);
    OH_AVFormat_Destroy(sf);
    OH_AVFormat *tf = NULL;
    for (int32_t t = 0; t < tracks; t++) {
        OH_AVFormat *f = OH_AVSource_GetTrackFormat(src, (uint32_t)t);
        int32_t type = -1;
        OH_AVFormat_GetIntValue(f, OH_MD_KEY_TRACK_TYPE, &type);
        if (type == MEDIA_TYPE_VID) { track = t; tf = f; break; }
        OH_AVFormat_Destroy(f);
    }
    if (track < 0) { OH_AVSource_Destroy(src); LOGW("no video track: %{public}s", dir); return -1; }
    OH_AVFormat_GetStringValue(tf, OH_MD_KEY_CODEC_MIME, &mime);
    OH_AVFormat_GetIntValue(tf, OH_MD_KEY_WIDTH, &w);
    OH_AVFormat_GetIntValue(tf, OH_MD_KEY_HEIGHT, &h);
    int32_t mtrx = 0, range = 0;
    OH_AVFormat_GetIntValue(tf, OH_MD_KEY_MATRIX_COEFFICIENTS, &mtrx);
    OH_AVFormat_GetIntValue(tf, OH_MD_KEY_RANGE_FLAG, &range);

    OH_AVDemuxer *dmx = OH_AVDemuxer_CreateWithSource(src);
    OH_AVCodec *dec = (mime != NULL) ? OH_VideoDecoder_CreateByMime(mime) : NULL;
    VCtx v;
    memset(&v, 0, sizeof(v));
    pthread_mutex_init(&v.mu, NULL);
    pthread_cond_init(&v.cv, NULL);
    uint8_t *rgba = NULL, *last = NULL;
    int ok = (dmx != NULL && dec != NULL && w > 0 && h > 0 && OH_AVDemuxer_SelectTrackByID(dmx, (uint32_t)track) == AV_ERR_OK);
    if (ok) {
        OH_AVCodecCallback cb = { v_onerror, v_onformat, v_onin, v_onout };
        OH_AVFormat *cfg = OH_AVFormat_Create();
        OH_AVFormat_SetIntValue(cfg, OH_MD_KEY_WIDTH, w);
        OH_AVFormat_SetIntValue(cfg, OH_MD_KEY_HEIGHT, h);
        OH_AVFormat_SetIntValue(cfg, OH_MD_KEY_PIXEL_FORMAT, AV_PIXEL_FORMAT_NV12);
        ok = OH_VideoDecoder_RegisterCallback(dec, cb, &v) == AV_ERR_OK &&
             OH_VideoDecoder_Configure(dec, cfg) == AV_ERR_OK &&
             OH_VideoDecoder_Prepare(dec) == AV_ERR_OK &&
             OH_VideoDecoder_Start(dec) == AV_ERR_OK;
        OH_AVFormat_Destroy(cfg);
    }
    rgba = (uint8_t *)malloc((size_t)w * h * 4);
    last = (uint8_t *)malloc((size_t)w * h * 4);
    int stride = w, slice = h, have_last = 0, in_eos = 0, out_eos = 0, ow = w, oh = h;
    int fmt_read = 0;
    Yuv2Rgb coef = yuv_coefs(mtrx == 1 || mtrx == 9 ? mtrx : 6, range);   // 没标就按 BT.601 有限范围（ffmpeg 默认的转法）
    LOGI("video %{public}s: %{public}s %{public}dx%{public}d matrix %{public}d range %{public}d, expect %{public}d frames",
         dir, mime ? mime : "?", w, h, mtrx, range, expect);
    while (ok && rgba && last && !out_eos) {
        pthread_mutex_lock(&v.mu);
        while (!v.error && v.nout == 0 && (v.nin == 0 || in_eos)) {
            struct timespec ts;
            clock_gettime(CLOCK_REALTIME, &ts);
            ts.tv_sec += 5;
            if (pthread_cond_timedwait(&v.cv, &v.mu, &ts) == ETIMEDOUT) { v.error = -2; break; }
        }
        if (v.error) { pthread_mutex_unlock(&v.mu); LOGW("decoder error %{public}d: %{public}s", v.error, dir); ok = 0; break; }
        int have_in = (v.nin > 0 && !in_eos), have_out = v.nout > 0;
        uint32_t ii = 0, oi = 0;
        OH_AVBuffer *ib = NULL, *ob = NULL;
        if (have_in) { ii = v.in_idx[0]; ib = v.in_buf[0]; memmove(v.in_idx, v.in_idx + 1, --v.nin * sizeof(uint32_t)); memmove(v.in_buf, v.in_buf + 1, v.nin * sizeof(void *)); }
        if (have_out) { oi = v.out_idx[0]; ob = v.out_buf[0]; memmove(v.out_idx, v.out_idx + 1, --v.nout * sizeof(uint32_t)); memmove(v.out_buf, v.out_buf + 1, v.nout * sizeof(void *)); }
        int changed = v.changed;
        v.changed = 0;
        pthread_mutex_unlock(&v.mu);

        if (have_in) {
            if (OH_AVDemuxer_ReadSampleBuffer(dmx, (uint32_t)track, ib) != AV_ERR_OK) {
                OH_AVCodecBufferAttr a = { 0, 0, 0, AVCODEC_BUFFER_FLAGS_EOS };
                OH_AVBuffer_SetBufferAttr(ib, &a);
            }
            OH_AVCodecBufferAttr a;
            OH_AVBuffer_GetBufferAttr(ib, &a);
            if (a.flags & AVCODEC_BUFFER_FLAGS_EOS) in_eos = 1;
            OH_VideoDecoder_PushInputBuffer(dec, ii);
        }
        if (have_out) {
            OH_AVCodecBufferAttr a;
            OH_AVBuffer_GetBufferAttr(ob, &a);
            if (!fmt_read || changed) {
                OH_AVFormat *of = OH_VideoDecoder_GetOutputDescription(dec);
                if (of) {
                    int32_t s = 0, sh = 0, pw = 0, ph = 0;
                    if (OH_AVFormat_GetIntValue(of, OH_MD_KEY_VIDEO_STRIDE, &s) && s > 0) stride = s;
                    if (OH_AVFormat_GetIntValue(of, OH_MD_KEY_VIDEO_SLICE_HEIGHT, &sh) && sh > 0) slice = sh;
                    if (OH_AVFormat_GetIntValue(of, OH_MD_KEY_VIDEO_PIC_WIDTH, &pw) && pw > 0 && pw <= w) ow = pw;
                    if (OH_AVFormat_GetIntValue(of, OH_MD_KEY_VIDEO_PIC_HEIGHT, &ph) && ph > 0 && ph <= h) oh = ph;
                    OH_AVFormat_Destroy(of);
                }
                if (!fmt_read) LOGI("video %{public}s: stride %{public}d slice %{public}d pic %{public}dx%{public}d", dir, stride, slice, ow, oh);
                fmt_read = 1;
            }
            if (a.flags & AVCODEC_BUFFER_FLAGS_EOS) out_eos = 1;
            else if (a.size > 0 && n < expect) {
                const uint8_t *Y = OH_AVBuffer_GetAddr(ob) + a.offset;
                const uint8_t *UV = Y + (size_t)stride * slice;
                if ((size_t)stride * slice * 3 / 2 <= (size_t)a.size + stride) {
                    for (int yy = 0; yy < oh; yy++) {
                        const uint8_t *yr = Y + (size_t)yy * stride, *cr = UV + (size_t)(yy >> 1) * stride;
                        uint8_t *o = rgba + (size_t)yy * ow * 4;
                        for (int xx = 0; xx < ow; xx++, o += 4) yuv_px(&coef, yr[xx], cr[xx & ~1], cr[(xx & ~1) + 1], o);
                    }
                    snprintf(path, sizeof(path), "%s/%04d.jpg", dir, n);
                    if (exists(path) || jpeg_write(jp, rgba, ow, oh, path) == 0) {
                        memcpy(last, rgba, (size_t)ow * oh * 4);
                        have_last = 1;
                        n++;
                        atomic_fetch_add(&g.done, 1);
                    } else {
                        ok = 0;
                    }
                }
            }
            OH_VideoDecoder_FreeOutputBuffer(dec, oi);
        }
    }
    if (dec) { OH_VideoDecoder_Stop(dec); OH_VideoDecoder_Destroy(dec); }
    if (dmx) OH_AVDemuxer_Destroy(dmx);
    if (tf) OH_AVFormat_Destroy(tf);
    OH_AVSource_Destroy(src);
    while (have_last && n < expect) {                       // 解出来的帧少了：用最后一帧补齐，保证帧号和原版对上
        snprintf(path, sizeof(path), "%s/%04d.jpg", dir, n);
        if (jpeg_write(jp, last, ow, oh, path) != 0) break;
        n++;
        atomic_fetch_add(&g.done, 1);
    }
    free(rgba);
    free(last);
    pthread_mutex_destroy(&v.mu);
    pthread_cond_destroy(&v.cv);
    LOGI("video %{public}s: %{public}d/%{public}d frames", dir, n, expect);
    return n;
}

// ---------------------------------------------------------------------------------------------------------------
// 工作线程
// ---------------------------------------------------------------------------------------------------------------

static void out_path(const Job *job, const PakEntry *e, char *out, size_t cb)
{
    if (!strncmp(e->name, "game/", 5)) snprintf(out, cb, "%s/%s", job->game, e->name + 5);
    else snprintf(out, cb, "%s/%s", job->art, e->name + 10);          // hd2d_pack/
    if (e->kind == 2) {
        char *dot = strrchr(out, '.');
        if (dot) strcpy(dot, ".jpg");
    } else if (e->kind == 3) {
        char *s = strrchr(out, '/');
        if (s) *s = '\0';                                              // 帧写在 frames.mp4 所在目录
    }
}

static void *file_worker(void *arg)
{
    Job *job = (Job *)arg;
    Dav1dContext *dav = NULL;
    Dav1dSettings s;
    Jpeg jp;
    uint8_t *buf = NULL;
    size_t cap = 0;
    char dst[1024];
    dav1d_default_settings(&s);
    s.n_threads = 1;
    s.max_frame_delay = 1;
    s.all_layers = 0;
    s.logger.callback = NULL;
    uint8_t *cbuf = (uint8_t *)malloc(COPY_BUF);
    int dav_ok = dav1d_open(&dav, &s) == 0;
    int jp_ok = jpeg_init(&jp) == 0;
    for (;;) {
        long i = atomic_fetch_add(&job->next, 1);
        if (i >= (long)job->pak.n) break;
        PakEntry *e = &job->pak.e[i];
        if (e->kind != 1 && e->kind != 2) continue;
        uint64_t off;
        out_path(job, e, dst, sizeof(dst));
        int rc = -1;
        if (pak_data_offset(&job->pak, e, &off) == 0) {
            mkparent(dst);
            if (e->kind == 1) rc = cbuf ? copy_out(job->pak.fd, off, e->size, dst, cbuf) : -1;
            else if (exists(dst)) rc = 0;
            else if (dav_ok && jp_ok && e->size < (32 << 20)) {
                if (cap < e->size) { free(buf); cap = (size_t)e->size; buf = (uint8_t *)malloc(cap); }
                if (buf != NULL && read_full(job->pak.fd, buf, (size_t)e->size, off) == 0)
                    rc = avif_to_jpeg(dav, &jp, buf, (size_t)e->size, dst);
                struct stat st;
                if (rc == 0 && stat(dst, &st) == 0) atomic_fetch_add(&g.jpegBytes, (long long)st.st_size);
            }
        }
        if (rc != 0) { atomic_fetch_add(&g.failed, 1); LOGW("failed: %{public}s", e->name); }
        atomic_fetch_add(&g.done, 1);
    }
    free(buf);
    free(cbuf);
    if (dav) dav1d_close(&dav);
    if (jp_ok) jpeg_free(&jp);
    return NULL;
}

static void *video_worker(void *arg)
{
    Job *job = (Job *)arg;
    Jpeg jp;
    char dir[1024];
    if (jpeg_init(&jp) != 0) return NULL;
    for (;;) {
        int i = atomic_fetch_add(&job->vnext, 1);
        if (i >= job->nvideos) break;
        PakEntry *e = job->videos[i];
        uint64_t off;
        out_path(job, e, dir, sizeof(dir));
        mkdirs(dir);
        int got = -1;
        if (pak_data_offset(&job->pak, e, &off) == 0) {
            // AVSource reads through the fd's own file offset (lseek + read) and checks nobody
            // moved it: the two video workers must not share one open file description
            // (dup() would share it too), so each video reopens the pack.
            char self[64];
            snprintf(self, sizeof(self), "/proc/self/fd/%d", job->pak.fd);
            int vfd = open(self, O_RDONLY | O_CLOEXEC);
            got = video_to_jpegs(vfd >= 0 ? vfd : job->pak.fd, off, e->size, dir, e->frames, &jp);
            if (vfd >= 0) close(vfd);
        }
        if (got != e->frames) {
            atomic_fetch_add(&g.failed, 1);
            if (got < 0) atomic_fetch_add(&g.done, e->frames);
            else if (got < e->frames) atomic_fetch_add(&g.done, e->frames - got);
        }
    }
    jpeg_free(&jp);
    return NULL;
}

// 目录里文件占的字节数（按块算）
static long long dir_bytes(const char *path)
{
    long long n = 0;
    DIR *d = opendir(path);
    struct dirent *e;
    if (d == NULL) return 0;
    while ((e = readdir(d)) != NULL) {
        char p[1024];
        struct stat st;
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
        snprintf(p, sizeof(p), "%s/%s", path, e->d_name);
        if (lstat(p, &st) != 0) continue;
        n += S_ISDIR(st.st_mode) ? dir_bytes(p) : (long long)st.st_blocks * 512;
    }
    closedir(d);
    return n;
}

static long long free_bytes(const char *path)
{
    struct statvfs v;
    return statvfs(path, &v) == 0 ? (long long)v.f_bavail * (long long)v.f_frsize : -1;
}

static void *rm_thread(void *arg)
{
    char *p = (char *)arg;
    rmtree(p);
    free(p);
    return NULL;
}

static void rm_background(const char *path)
{
    char *p = strdup(path);
    pthread_t t;
    if (p && pthread_create(&t, NULL, rm_thread, p) == 0) pthread_detach(t);
    else free(p);
}

static void set_message(const char *m)
{
    snprintf(g.message, sizeof(g.message), "%s", m);
}

static void *install_thread(void *arg)
{
    Job *job = (Job *)arg;
    char path[1024], *s;
    time_t t0 = time(NULL);

    // 版本号与清单
    s = pak_read(&job->pak, "pal98pak.json");
    if (s == NULL || json_str(s, "version", job->version, sizeof(job->version)) != 0) {
        free(s);
        set_message("这不是仙剑98高清资源包（.pal98pak）");
        atomic_store(&g.failed, 1);
        goto done;
    }
    free(s);
    char *manifest = pak_read(&job->pak, "hd2d_pack/manifest.json");

    // 先看空间够不够：不够就什么都不动（已经装好的旧资源还能接着用）。旧资源会删掉，它占的也算可用。
    {
        long long copy = 0, avif = 0, video = 0, have = free_bytes(g.files), old = dir_bytes(job->art) + dir_bytes(job->game);
        for (size_t i = 0; i < job->pak.n; i++) {
            const PakEntry *e = &job->pak.e[i];
            size_t nl = strlen(e->name);
            if (nl > 5 && !strcmp(e->name + nl - 5, ".avif")) avif += (long long)e->size;
            else if (nl > 4 && !strcmp(e->name + nl - 4, ".mp4")) video += (long long)e->size;
            else copy += (long long)((e->size + 4095) & ~4095ULL);
        }
        long long need = copy + (long long)(avif * JPEG_PER_AVIF) + (long long)(video * JPEG_PER_VIDEO) + SPACE_MARGIN;
        LOGI("space: copy %{public}lld avif %{public}lld video %{public}lld need %{public}lld free %{public}lld old %{public}lld",
             copy, avif, video, need, have, old);
        if (have >= 0 && have + old < need) {
            char m[256];
            snprintf(m, sizeof(m), "存储空间不够：还差约 %.1f GB，请清理后再试", (double)(need - have - old) / 1e9 + 0.05);
            set_message(m);
            free(manifest);
            atomic_store(&g.failed, 1);
            goto done;
        }
    }

    // 版本变了：旧目录改名后台删；同版本：续做
    snprintf(path, sizeof(path), "%s/.installing", job->art);
    char *inst = read_text(path);
    snprintf(path, sizeof(path), "%s/.installed", job->art);
    char *done_ver = read_text(path);
    int same = (inst && !strcmp(inst, job->version)) || (done_ver && !strcmp(done_ver, job->version));
    free(inst);
    free(done_ver);
    if (!same) {
        char old[1024];
        long stamp = (long)time(NULL);
        if (exists(job->art)) { snprintf(old, sizeof(old), "%s.old.%ld", job->art, stamp); if (rename(job->art, old) == 0) rm_background(old); }
        if (exists(job->game)) { snprintf(old, sizeof(old), "%s.old.%ld", job->game, stamp); if (rename(job->game, old) == 0) rm_background(old); }
    }
    mkdirs(job->art);
    mkdirs(job->game);
    snprintf(path, sizeof(path), "%s/.installed", job->art);
    unlink(path);
    snprintf(path, sizeof(path), "%s/.installing", job->art);
    write_text(path, job->version);

    // 分类、数工作量
    long long total = 0;
    job->videos = (PakEntry **)calloc(job->pak.n, sizeof(PakEntry *));
    for (size_t i = 0; i < job->pak.n; i++) {
        PakEntry *e = &job->pak.e[i];
        size_t nl = strlen(e->name);
        e->kind = 0;
        if (nl == 0 || e->name[nl - 1] == '/' || strstr(e->name, "..") != NULL) continue;
        int game = !strncmp(e->name, "game/", 5), art = !strncmp(e->name, "hd2d_pack/", 10);
        if (!game && !art) continue;
        if (art && nl > 11 && !strcmp(e->name + nl - 11, "/frames.mp4")) {
            char key[256];
            snprintf(key, sizeof(key), "%.*s", (int)(nl - 11 - 10), e->name + 10);   // rng/0001
            e->kind = 3;
            e->frames = 0;
            if (manifest) {
                char pat[300];
                snprintf(pat, sizeof(pat), "\"%s\":", key);
                const char *p = strstr(manifest, pat);
                if (p == NULL) { snprintf(pat, sizeof(pat), "\"%s\" :", key); p = strstr(manifest, pat); }
                if (p) e->frames = atoi(p + strlen(pat));
            }
            if (e->frames <= 0) e->frames = 1;
            job->videos[job->nvideos++] = e;
            total += e->frames;
        } else {
            e->kind = (art && nl > 5 && !strcmp(e->name + nl - 5, ".avif")) ? 2 : 1;
            total++;
        }
    }
    free(manifest);
    atomic_store(&g.total, total);
    atomic_store(&g.done, 0);
    atomic_store(&g.stage, 1);
    set_message("");
    LOGI("install %{public}s: %{public}zu entries, %{public}d videos, %{public}lld units", job->version, job->pak.n, job->nvideos, total);

    // 多核并行：文件（复制 / AVIF）一个池，视频两条线
    long cpus = sysconf(_SC_NPROCESSORS_ONLN);
    int nf = (int)(cpus > 2 ? cpus - 1 : 2), nv = job->nvideos > 1 ? 2 : job->nvideos;
    if (nf > 10) nf = 10;
    pthread_t th[16];
    int nt = 0;
    for (int k = 0; k < nv; k++) if (pthread_create(&th[nt], NULL, video_worker, job) == 0) nt++;
    for (int k = 0; k < nf; k++) if (pthread_create(&th[nt], NULL, file_worker, job) == 0) nt++;
    for (int k = 0; k < nt; k++) pthread_join(th[k], NULL);

    if (atomic_load(&g.failed) == 0) {
        snprintf(path, sizeof(path), "%s/.installed", job->art);
        write_text(path, job->version);
        snprintf(path, sizeof(path), "%s/.installing", job->art);
        unlink(path);
        if (job->pakpath[0]) unlink(job->pakpath);
    } else {
        long long left = free_bytes(g.files);
        if (left >= 0 && left < (100LL << 20)) snprintf(path, sizeof(path), "存储空间用完了，请清理后重新选择资源包，已转好的部分会接着用");
        else snprintf(path, sizeof(path), "%d 个文件没转成功，可以重进 App 续做", atomic_load(&g.failed));
        set_message(path);
    }
    LOGI("install done in %{public}ld s, failed %{public}d; map jpeg %{public}lld, installed %{public}lld",
         (long)(time(NULL) - t0), atomic_load(&g.failed), (long long)atomic_load(&g.jpegBytes), dir_bytes(job->art) + dir_bytes(job->game));

done:
    close(job->pak.fd);
    pak_free(&job->pak);
    free(job->videos);
    free(job);
    atomic_store(&g.stage, 2);
    atomic_store(&g.finished, 1);
    atomic_store(&g.running, 0);
    return NULL;
}

static int start_install(int fd, const char *files, const char *pakpath)
{
    if (atomic_exchange(&g.running, 1)) return -1;
    atomic_store(&g.finished, 0);
    atomic_store(&g.failed, 0);
    atomic_store(&g.stage, 0);
    atomic_store(&g.done, 0);
    atomic_store(&g.total, 0);
    atomic_store(&g.jpegBytes, 0);
    snprintf(g.files, sizeof(g.files), "%s", files);
    set_message("");
    Job *job = (Job *)calloc(1, sizeof(Job));
    if (job == NULL) { atomic_store(&g.running, 0); close(fd); return -1; }
    snprintf(job->game, sizeof(job->game), "%s/game", files);
    snprintf(job->art, sizeof(job->art), "%s/hd2d", files);
    if (pakpath) snprintf(job->pakpath, sizeof(job->pakpath), "%s", pakpath);
    if (pak_open(&job->pak, fd) != 0) {
        LOGW("not a pak (fd %{public}d)", fd);
        close(fd);
        free(job);
        set_message("读不了这个文件：请选择「仙剑98高清资源包.pal98pak」");
        atomic_store(&g.failed, 1);
        atomic_store(&g.stage, 2);
        atomic_store(&g.finished, 1);
        atomic_store(&g.running, 0);
        return 0;
    }
    pthread_t t;
    if (pthread_create(&t, NULL, install_thread, job) != 0) {
        close(fd);
        pak_free(&job->pak);
        free(job);
        atomic_store(&g.running, 0);
        return -1;
    }
    pthread_detach(t);
    return 0;
}

// ---------------------------------------------------------------------------------------------------------------
// NAPI
// ---------------------------------------------------------------------------------------------------------------

static char *arg_str(napi_env env, napi_value v)
{
    size_t n = 0;
    if (napi_get_value_string_utf8(env, v, NULL, 0, &n) != napi_ok) return NULL;
    char *s = (char *)malloc(n + 1);
    if (s) napi_get_value_string_utf8(env, v, s, n + 1, &n);
    return s;
}

static void set_str(napi_env env, napi_value obj, const char *k, const char *v)
{
    napi_value s;
    napi_create_string_utf8(env, v, NAPI_AUTO_LENGTH, &s);
    napi_set_named_property(env, obj, k, s);
}

static void set_num(napi_env env, napi_value obj, const char *k, double v)
{
    napi_value s;
    napi_create_double(env, v, &s);
    napi_set_named_property(env, obj, k, s);
}

static void set_bool(napi_env env, napi_value obj, const char *k, int v)
{
    napi_value s;
    napi_get_boolean(env, v != 0, &s);
    napi_set_named_property(env, obj, k, s);
}

// status(filesDir) → { installed, version, pending }：pending = files/ 里放着的 .pal98pak（hdc 推进来的），有就自动导入
// padKey(code, down)：手柄按键转给引擎（ohos_pad.c UTIL_OHOSPadKey）。引擎在 libmain.so 里，SDL 装进来以后才找得到。
static napi_value N_padKey(napi_env env, napi_callback_info info)
{
    static void (*fn)(int, int) = NULL;
    size_t argc = 2;
    napi_value argv[2];
    int32_t code = 0;
    bool down = false;
    napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
    if (argc < 2 || napi_get_value_int32(env, argv[0], &code) != napi_ok || napi_get_value_bool(env, argv[1], &down) != napi_ok) return NULL;
    if (fn == NULL) {
        void *lib = dlopen("libmain.so", RTLD_NOW | RTLD_NOLOAD);
        if (lib != NULL) fn = (void (*)(int, int))dlsym(lib, "UTIL_OHOSPadKey");
    }
    if (fn != NULL) fn(code, down ? 1 : 0);
    return NULL;
}

static napi_value N_status(napi_env env, napi_callback_info info)
{
    size_t argc = 1;
    napi_value argv[1], obj;
    napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
    char *files = argc > 0 ? arg_str(env, argv[0]) : NULL;
    char p[1024], pending[1024] = "";
    char *ver = NULL;
    int installed = 0;
    if (files) {
        snprintf(p, sizeof(p), "%s/hd2d/.installed", files);
        ver = read_text(p);
        snprintf(p, sizeof(p), "%s/game/sdlpal.cfg.default", files);
        installed = ver != NULL && ver[0] && (exists(p) || 1);
        snprintf(p, sizeof(p), "%s/game", files);
        DIR *d = opendir(p);
        int has_game = 0;
        if (d) {
            struct dirent *e;
            while ((e = readdir(d)) != NULL) if (!strcasecmp(e->d_name, "sss.mkf")) has_game = 1;
            closedir(d);
        }
        installed = installed && has_game;
        d = opendir(files);
        if (d) {
            struct dirent *e;
            while ((e = readdir(d)) != NULL) {
                size_t nl = strlen(e->d_name);
                if (nl > 9 && !strcmp(e->d_name + nl - 9, ".pal98pak")) { snprintf(pending, sizeof(pending), "%s/%s", files, e->d_name); break; }
            }
            closedir(d);
        }
        snprintf(g.files, sizeof(g.files), "%s", files);
    }
    napi_create_object(env, &obj);
    set_bool(env, obj, "installed", installed);
    set_str(env, obj, "version", ver ? ver : "");
    set_str(env, obj, "pending", pending);
    free(ver);
    free(files);
    return obj;
}

// installFd(fd, filesDir) / installPath(path, filesDir)：后台开始导入 + 转换，马上返回
static napi_value N_installFd(napi_env env, napi_callback_info info)
{
    size_t argc = 2;
    napi_value argv[2], ret;
    int32_t fd = -1;
    napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
    if (argc >= 1) napi_get_value_int32(env, argv[0], &fd);
    char *files = argc >= 2 ? arg_str(env, argv[1]) : NULL;
    int rc = -1;
    if (fd >= 0 && files) rc = start_install(dup(fd), files, NULL);   // ArkTS 那边会关自己的 fd
    free(files);
    napi_get_boolean(env, rc == 0, &ret);
    return ret;
}

static napi_value N_installPath(napi_env env, napi_callback_info info)
{
    size_t argc = 2;
    napi_value argv[2], ret;
    napi_get_cb_info(env, info, &argc, argv, NULL, NULL);
    char *path = argc >= 1 ? arg_str(env, argv[0]) : NULL;
    char *files = argc >= 2 ? arg_str(env, argv[1]) : NULL;
    int rc = -1;
    if (path && files) {
        int fd = open(path, O_RDONLY | O_CLOEXEC);
        if (fd >= 0) rc = start_install(fd, files, path);
    }
    free(path);
    free(files);
    napi_get_boolean(env, rc == 0, &ret);
    return ret;
}

// progress() → { stage, done, total, finished, failed, message }
static napi_value N_progress(napi_env env, napi_callback_info info)
{
    napi_value obj;
    napi_create_object(env, &obj);
    set_num(env, obj, "stage", atomic_load(&g.stage));
    set_num(env, obj, "done", (double)atomic_load(&g.done));
    set_num(env, obj, "total", (double)atomic_load(&g.total));
    set_bool(env, obj, "finished", atomic_load(&g.finished));
    set_num(env, obj, "failed", atomic_load(&g.failed));
    set_str(env, obj, "message", g.message);
    return obj;
}

static napi_value Init(napi_env env, napi_value exports)
{
    napi_property_descriptor desc[] = {
        { "status", NULL, N_status, NULL, NULL, NULL, napi_default, NULL },
        { "installFd", NULL, N_installFd, NULL, NULL, NULL, napi_default, NULL },
        { "installPath", NULL, N_installPath, NULL, NULL, NULL, napi_default, NULL },
        { "padKey", NULL, N_padKey, NULL, NULL, NULL, napi_default, NULL },
        { "progress", NULL, N_progress, NULL, NULL, NULL, napi_default, NULL },
    };
    napi_define_properties(env, exports, sizeof(desc) / sizeof(desc[0]), desc);
    return exports;
}

static napi_module pal_module = {
    .nm_version = 1,
    .nm_flags = 0,
    .nm_filename = NULL,
    .nm_register_func = Init,
    .nm_modname = "palinstall",
    .nm_priv = NULL,
    .reserved = { 0 },
};

__attribute__((constructor)) static void RegisterPalInstall(void)
{
    napi_module_register(&pal_module);
}
