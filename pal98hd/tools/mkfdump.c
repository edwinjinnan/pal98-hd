// mkfdump：把仙剑 MKF 资源包按块拆出来，复用 SDLPAL 自己的 YJ_1/YJ_2 解压（yj1.c），
// 不另写解压实现。
//
// 用法: mkfdump <模式> <文件.mkf> <输出目录>
//   raw  : 每块原样输出                       -> 输出目录/NNNN.bin
//   z    : 每块整体解压（YJ_1 或 YJ_2 自动识别） -> 输出目录/NNNN.bin
//   zsub : 每块是子 MKF，子块逐个解压（RNG 动画） -> 输出目录/NNNN/MMMM.bin
// 标准输出每行: <块号> <原始大小> <输出大小>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <sys/stat.h>

typedef int INT;
typedef const void *LPCVOID;
typedef void *LPVOID;
INT YJ1_Decompress(LPCVOID Source, LPVOID Destination, INT DestSize);
INT YJ2_Decompress(LPCVOID Source, LPVOID Destination, INT DestSize);

static uint32_t rd32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }

// 解压一个块；返回输出长度，失败返回 -1。*out 由调用方 free。
static int decompress(const uint8_t *src, uint32_t len, uint8_t **out)
{
	if (len < 8) { *out = NULL; return 0; }
	uint32_t dsize;
	int yj1 = memcmp(src, "YJ_1", 4) == 0;
	dsize = yj1 ? rd32(src + 4) : rd32(src); // YJ_1 头里第 4 字节起是解压后长度；YJ_2 前 4 字节就是长度
	if (dsize == 0 || dsize > 64u << 20) return -1;
	*out = malloc(dsize);
	int r = yj1 ? YJ1_Decompress(src, *out, dsize) : YJ2_Decompress(src, *out, dsize);
	return r < 0 ? -1 : (int)dsize;
}

static void save(const char *path, const uint8_t *buf, int len)
{
	FILE *f = fopen(path, "wb");
	if (!f) { perror(path); exit(1); }
	if (len > 0) fwrite(buf, 1, len, f);
	fclose(f);
}

int main(int argc, char **argv)
{
	if (argc != 4) { fprintf(stderr, "用法: mkfdump raw|z|zsub <文件.mkf> <输出目录>\n"); return 2; }
	const char *mode = argv[1], *outdir = argv[3];
	FILE *f = fopen(argv[2], "rb");
	if (!f) { perror(argv[2]); return 1; }
	fseek(f, 0, SEEK_END); long fsz = ftell(f); fseek(f, 0, SEEK_SET);
	uint8_t *data = malloc(fsz); fread(data, 1, fsz, f); fclose(f);
	mkdir(outdir, 0755);
	uint32_t count = rd32(data) / 4 - 1;
	char path[1024];
	for (uint32_t i = 0; i < count; i++) {
		uint32_t a = rd32(data + 4 * i), b = rd32(data + 4 * i + 4);
		if (b < a || b > (uint32_t)fsz) { fprintf(stderr, "块 %u 偏移非法\n", i); continue; }
		const uint8_t *src = data + a; uint32_t len = b - a;
		if (!strcmp(mode, "raw")) {
			snprintf(path, sizeof path, "%s/%04u.bin", outdir, i); save(path, src, len);
			printf("%u %u %u\n", i, len, len);
		} else if (!strcmp(mode, "z")) {
			uint8_t *o = NULL; int n = len ? decompress(src, len, &o) : 0;
			if (n < 0) { fprintf(stderr, "块 %u 解压失败\n", i); n = 0; }
			snprintf(path, sizeof path, "%s/%04u.bin", outdir, i); save(path, o, n); free(o);
			printf("%u %u %d\n", i, len, n);
		} else if (!strcmp(mode, "zsub")) {
			snprintf(path, sizeof path, "%s/%04u", outdir, i); mkdir(path, 0755);
			uint32_t sub = len >= 4 ? rd32(src) / 4 - 1 : 0, total = 0;
			for (uint32_t j = 0; j < sub; j++) {
				uint32_t sa = rd32(src + 4 * j), sb = rd32(src + 4 * j + 4);
				if (sb < sa || sb > len) break;
				uint8_t *o = NULL; int n = sb > sa ? decompress(src + sa, sb - sa, &o) : 0;
				if (n < 0) { fprintf(stderr, "块 %u/%u 解压失败\n", i, j); n = 0; }
				snprintf(path, sizeof path, "%s/%04u/%04u.bin", outdir, i, j); save(path, o, n); free(o);
				total += n > 0 ? n : 0;
			}
			printf("%u %u %u\n", i, len, total);
		}
	}
	return 0;
}
