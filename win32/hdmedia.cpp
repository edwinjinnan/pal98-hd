/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// Copyright (c) 2011-2026, SDLPAL development team.
// All rights reserved.
//
// This file is part of SDLPAL.
//
// SDLPAL is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License, version 3
// as published by the Free Software Foundation.
//
// win32/hdmedia.cpp: 高清资源包的图片和视频解码（见 hdmedia.h）。
//
// Windows 自带的解码器不能指望：WebP / AVIF / HEVC 都要玩家去商店装扩展（HEVC 的还收费）。所以自带：
//   WebP 用 libwebp，AVIF 用 dav1d，HEVC 用 libde265（win32/build_deps.ps1 编成静态库）。
// AVIF 只取主图（pitm → iloc 的 extent），MP4 只读第一条 HEVC 轨道的样本表。解析和 harmonyos/native/palinstall.c 同一套。
//
// 不依赖 Windows 头文件，在 Mac 上也能单独编来和 ffmpeg 对结果。
//

#ifdef PAL_HAS_HD_PACK

#include "hdmedia.h"

#include <cstring>
#include <dav1d/dav1d.h>
#include <libde265/de265.h>

namespace {

struct Span
{
	const uint8_t *p = nullptr, *end = nullptr;
	size_t size() const { return (size_t)(end - p); }
	explicit operator bool() const { return p != nullptr; }
};

uint64_t be(const uint8_t *p, int n)
{
	uint64_t v = 0;
	for (int i = 0; i < n; i++) v = v << 8 | p[i];
	return v;
}

// 按大端读的游标：越界后 ok = false，之后都读出 0
struct Reader
{
	Span s;
	bool ok = true;

	explicit Reader(Span span) : s(span) {}
	uint64_t u(int n)
	{
		if (!ok || s.size() < (size_t)n) { ok = false; return 0; }
		uint64_t v = be(s.p, n);
		s.p += n;
		return v;
	}
	void skip(size_t n)
	{
		if (!ok || s.size() < n) ok = false; else s.p += n;
	}
};

// 在一段里找第一个这种类型的盒子，返回它的内容
Span box(Span in, const char *type)
{
	while (in && in.size() >= 8)
	{
		uint64_t size = be(in.p, 4);
		size_t   header = 8;
		if (size == 1 && in.size() >= 16) { size = be(in.p + 8, 8); header = 16; }
		else if (size == 0) size = in.size();
		if (size < header || size > in.size()) break;
		if (memcmp(in.p + 4, type, 4) == 0) return Span{ in.p + header, in.p + size };
		in.p += size;
	}
	return Span();
}

uint8_t clamp8(int v) { return (uint8_t)(v < 0 ? 0 : (v > 255 ? 255 : v)); }

// YUV → RGB（定点 16 位）：按矩阵（BT.601 / 709 / 2020）和范围
struct YUV2RGB
{
	int y, yoff, rv, gu, gv, bu;

	YUV2RGB(int matrix, bool full)
	{
		double kr = 0.299, kb = 0.114;                      // BT.601（5 / 6），也是没写时的缺省
		if (matrix == 1) { kr = 0.2126; kb = 0.0722; }      // BT.709
		else if (matrix == 9 || matrix == 10) { kr = 0.2627; kb = 0.0593; }
		double kg = 1.0 - kr - kb, ys = full ? 1.0 : 255.0 / 219.0, cs = full ? 1.0 : 255.0 / 224.0;
		y = (int)(ys * 65536 + 0.5);
		yoff = full ? 0 : 16;
		rv = (int)(2 * (1 - kr) * cs * 65536 + 0.5);
		bu = (int)(2 * (1 - kb) * cs * 65536 + 0.5);
		gu = (int)(2 * (1 - kb) * kb / kg * cs * 65536 + 0.5);
		gv = (int)(2 * (1 - kr) * kr / kg * cs * 65536 + 0.5);
	}
	void operator()(int Y, int U, int V, uint8_t *o) const
	{
		int yy = (Y - yoff) * y + 32768;
		U -= 128; V -= 128;
		o[0] = clamp8((yy + rv * V) >> 16);
		o[1] = clamp8((yy - gu * U - gv * V) >> 16);
		o[2] = clamp8((yy + bu * U) >> 16);
		o[3] = 255;
	}
};

struct Planes
{
	const uint8_t *y, *u, *v;       // u 为空 = 灰度
	ptrdiff_t      ystride, cstride;
	int            sx, sy;          // 色度水平 / 垂直缩小的位数
};

void to_rgba(const Planes &p, int w, int h, int matrix, bool full, HDPicture &out)
{
	YUV2RGB convert(matrix, full);
	out.w = w;
	out.h = h;
	out.rgba.resize((size_t)w * h * 4);
	for (int j = 0; j < h; j++)
	{
		const uint8_t *y = p.y + j * p.ystride;
		const uint8_t *u = p.u ? p.u + (j >> p.sy) * p.cstride : nullptr;
		const uint8_t *v = p.v ? p.v + (j >> p.sy) * p.cstride : nullptr;
		uint8_t       *o = out.rgba.data() + (size_t)j * w * 4;
		for (int i = 0; i < w; i++, o += 4)
		{
			if (u == nullptr) convert(y[i], 128, 128, o);
			else if (matrix == 0)                            // GBR：Y = G，U = B，V = R
			{
				o[0] = v[i >> p.sx]; o[1] = y[i]; o[2] = u[i >> p.sx]; o[3] = 255;
			}
			else convert(y[i], u[i >> p.sx], v[i >> p.sx], o);
		}
	}
}

// AVIF 主图的 AV1 数据
bool avif_primary(Span file, std::vector<uint8_t> &out)
{
	Span meta = box(file, "meta");
	if (!meta || meta.size() < 4) return false;
	meta.p += 4;                                             // FullBox
	uint64_t primary = 1;
	if (Span pitm = box(meta, "pitm"))
	{
		Reader r(pitm);
		int    version = (int)r.u(1);
		r.skip(3);
		primary = r.u(version == 0 ? 2 : 4);
		if (!r.ok) return false;
	}
	Span iloc = box(meta, "iloc");
	if (!iloc) return false;
	Reader r(iloc);
	int    version = (int)r.u(1);
	r.skip(3);
	int      sizes = (int)r.u(1), sizes2 = (int)r.u(1);
	int      offsize = sizes >> 4, lensize = sizes & 15, basesize = sizes2 >> 4;
	int      indexsize = (version == 1 || version == 2) ? (sizes2 & 15) : 0;
	uint64_t items = r.u(version < 2 ? 2 : 4);
	for (uint64_t i = 0; i < items && r.ok; i++)
	{
		uint64_t id = r.u(version < 2 ? 2 : 4);
		int      method = (version == 1 || version == 2) ? (int)(r.u(2) & 15) : 0;
		r.skip(2);                                           // data_reference_index
		uint64_t base = r.u(basesize);
		int      extents = (int)r.u(2);
		out.clear();
		for (int k = 0; k < extents && r.ok; k++)
		{
			r.skip(indexsize);
			uint64_t off = r.u(offsize), len = r.u(lensize);
			if (id != primary || !r.ok) continue;
			Span from = method == 0 ? file : (method == 1 ? box(meta, "idat") : Span());
			if (!from || base + off > from.size()) return false;
			from.p += base + off;
			if (len == 0) len = from.size();
			if (len > from.size()) return false;
			out.insert(out.end(), from.p, from.p + len);
		}
		if (id == primary) return r.ok && !out.empty();
	}
	return false;
}

void keep(const uint8_t *, void *) {}

}   // namespace

bool HD_DecodeAVIF(const uint8_t *data, size_t size, HDPicture &out)
{
	std::vector<uint8_t> av1;
	if (!avif_primary(Span{ data, data + size }, av1)) return false;

	Dav1dContext *ctx = nullptr;
	Dav1dSettings settings;
	dav1d_default_settings(&settings);
	settings.n_threads = 1;                                  // 一张图一条线程，并行由调用方做
	settings.max_frame_delay = 1;
	settings.all_layers = 0;
	settings.logger.callback = nullptr;
	if (dav1d_open(&ctx, &settings) != 0) return false;

	Dav1dData    in = {};
	Dav1dPicture pic = {};
	bool         got = false;
	if (dav1d_data_wrap(&in, av1.data(), av1.size(), keep, nullptr) == 0)
	{
		do
		{
			int r = dav1d_send_data(ctx, &in);
			if (r < 0 && r != DAV1D_ERR(EAGAIN)) break;
			got = dav1d_get_picture(ctx, &pic) == 0;
		} while (!got && in.sz > 0);
		for (int tries = 0; !got && tries < 64; tries++)
		{
			int r = dav1d_get_picture(ctx, &pic);
			got = r == 0;
			if (r != 0 && r != DAV1D_ERR(EAGAIN)) break;
		}
		dav1d_data_unref(&in);
	}
	bool ok = got && pic.p.bpc == 8;
	if (ok)
	{
		bool   grey = pic.p.layout == DAV1D_PIXEL_LAYOUT_I400;
		Planes p = {
			(const uint8_t *)pic.data[0],
			grey ? nullptr : (const uint8_t *)pic.data[1], grey ? nullptr : (const uint8_t *)pic.data[2],
			pic.stride[0], pic.stride[1],
			pic.p.layout == DAV1D_PIXEL_LAYOUT_I444 ? 0 : 1, pic.p.layout == DAV1D_PIXEL_LAYOUT_I420 ? 1 : 0
		};
		to_rgba(p, pic.p.w, pic.p.h, pic.seq_hdr ? (int)pic.seq_hdr->mtrx : 6, !pic.seq_hdr || pic.seq_hdr->color_range != 0, out);
	}
	if (got) dav1d_picture_unref(&pic);
	dav1d_close(&ctx);
	return ok;
}

int HD_DecodeHEVC(const uint8_t *mp4, size_t size, int threads, const std::function<bool(int, const HDPicture &)> &frame)
{
	//
	// 找 HEVC 轨道
	//
	Span file{ mp4, mp4 + size }, moov = box(file, "moov"), stbl, hvcC;
	while (moov && moov.size() >= 8)
	{
		Span trak = box(moov, "trak");
		if (!trak) break;
		moov.p = trak.end;
		stbl = box(box(box(trak, "mdia"), "minf"), "stbl");
		Span stsd = box(stbl, "stsd");
		if (!stsd || stsd.size() < 8) continue;
		stsd.p += 8;                                         // FullBox + 条目数
		Span entry = box(stsd, "hvc1");
		if (!entry) entry = box(stsd, "hev1");
		if (!entry || entry.size() < 78) continue;
		entry.p += 78;                                       // VisualSampleEntry 的固定部分
		hvcC = box(entry, "hvcC");
		if (hvcC) break;
	}
	if (!hvcC || hvcC.size() < 23) return -1;

	//
	// 样本表：大小（stsz）、每块几个样本（stsc）、块的位置（stco / co64）
	//
	Span stsz = box(stbl, "stsz"), stsc = box(stbl, "stsc"), stco = box(stbl, "stco"), co64 = box(stbl, "co64");
	if (!stsz || !stsc || (!stco && !co64)) return -1;
	struct Sample { uint64_t off; uint32_t size; };
	std::vector<Sample> samples;
	{
		Reader z(stsz), c(stsc), o(stco ? stco : co64);
		z.skip(4); c.skip(4); o.skip(4);
		uint32_t fixed = (uint32_t)z.u(4), count = (uint32_t)z.u(4), runs = (uint32_t)c.u(4), chunks = (uint32_t)o.u(4);
		uint32_t first = (uint32_t)c.u(4), per = (uint32_t)c.u(4);
		c.skip(4);
		uint32_t next = runs > 1 ? (uint32_t)c.u(4) : 0xFFFFFFFF, run = 1;
		if (!z.ok || !c.ok || !o.ok || first != 1) return -1;
		for (uint32_t k = 1; k <= chunks && samples.size() < count; k++)
		{
			if (k == next)
			{
				per = (uint32_t)c.u(4);
				c.skip(4);
				next = ++run < runs ? (uint32_t)c.u(4) : 0xFFFFFFFF;
			}
			uint64_t off = o.u(stco ? 4 : 8);
			for (uint32_t s = 0; s < per && samples.size() < count; s++)
			{
				uint32_t n = fixed ? fixed : (uint32_t)z.u(4);
				if (!z.ok || !c.ok || !o.ok || off > size || n > size - off) return -1;
				samples.push_back(Sample{ off, n });
				off += n;
			}
		}
	}

	de265_decoder_context *ctx = de265_new_decoder();
	if (ctx == nullptr) return -1;
	if (threads > 1) de265_start_worker_threads(ctx, threads);

	//
	// 参数集（VPS / SPS / PPS）
	//
	int lensize = (hvcC.p[21] & 3) + 1;
	{
		Reader r(hvcC);
		r.skip(22);
		int arrays = (int)r.u(1);
		for (int i = 0; i < arrays && r.ok; i++)
		{
			r.skip(1);
			int n = (int)r.u(2);
			for (int k = 0; k < n && r.ok; k++)
			{
				size_t len = (size_t)r.u(2);
				if (!r.ok || r.s.size() < len) { r.ok = false; break; }
				de265_push_NAL(ctx, r.s.p, (int)len, 0, nullptr);
				r.skip(len);
			}
		}
		if (!r.ok) { de265_free_decoder(ctx); return -1; }
	}

	int       done = 0;
	bool      go = true;
	HDPicture pic;
	auto drain = [&]()
	{
		int more = 1;
		while (go && more)
		{
			de265_error err = de265_decode(ctx, &more);
			if (err == DE265_ERROR_WAITING_FOR_INPUT_DATA) more = 0;
			else if (!de265_isOK(err) && err != DE265_ERROR_IMAGE_BUFFER_FULL) go = false;   // 缓冲满：取走下面的帧再继续
			while (const de265_image *img = de265_get_next_picture(ctx))
			{
				if (!go) continue;
				if (de265_get_bits_per_pixel(img, 0) != 8) { go = false; continue; }
				int    cs = 0;
				Planes p = {};
				int    ys = 0;
				p.y = de265_get_image_plane(img, 0, &ys);
				if (de265_get_chroma_format(img) != de265_chroma_mono)
				{
					p.u = de265_get_image_plane(img, 1, &cs);
					p.v = de265_get_image_plane(img, 2, &cs);
				}
				p.ystride = ys;
				p.cstride = cs;
				p.sx = de265_get_chroma_format(img) == de265_chroma_444 ? 0 : 1;
				p.sy = de265_get_chroma_format(img) == de265_chroma_420 ? 1 : 0;
				to_rgba(p, de265_get_image_width(img, 0), de265_get_image_height(img, 0),
					de265_get_image_matrix_coefficients(img), de265_get_image_full_range_flag(img) != 0, pic);
				go = frame(done, pic);
				if (go) done++;
			}
		}
	};
	for (size_t i = 0; i < samples.size() && go; i++)
	{
		Reader r(Span{ mp4 + samples[i].off, mp4 + samples[i].off + samples[i].size });
		while (r.s.size() > 0)
		{
			size_t len = (size_t)r.u(lensize);
			if (!r.ok || r.s.size() < len) { go = false; break; }
			de265_push_NAL(ctx, r.s.p, (int)len, (de265_PTS)i, nullptr);
			r.skip(len);
		}
		drain();                                             // 不能调 de265_push_end_of_frame：它让帧按解码顺序吐出来，B 帧会乱跳
	}
	if (go)
	{
		de265_flush_data(ctx);
		drain();
	}
	de265_free_decoder(ctx);
	return done;
}

//
// 引擎的读图接口（video_gpu_hd.inc）
//
#ifndef HDMEDIA_STANDALONE

#include <SDL3/SDL.h>
#include <webp/decode.h>

extern "C" SDL_Surface *UTIL_PlatformLoadImage(const char *path)
/*++
  读美术包里的 WebP（精灵、法线深度）和 AVIF（地图整景图块），返回 RGBA32（不预乘）。失败返回 NULL。
--*/
{
	size_t         size = 0;
	const uint8_t *data = (const uint8_t *)SDL_LoadFile(path, &size);
	SDL_Surface   *s = nullptr;
	int            w = 0, h = 0;

	if (data == nullptr) return nullptr;
	if (WebPGetInfo(data, size, &w, &h))
	{
		s = SDL_CreateSurface(w, h, SDL_PIXELFORMAT_RGBA32);
		if (s != nullptr && WebPDecodeRGBAInto(data, size, (uint8_t *)s->pixels, (size_t)s->pitch * h, s->pitch) == nullptr)
		{
			SDL_DestroySurface(s);
			s = nullptr;
		}
	}
	else
	{
		HDPicture pic;
		if (HD_DecodeAVIF(data, size, pic) && (s = SDL_CreateSurface(pic.w, pic.h, SDL_PIXELFORMAT_RGBA32)) != nullptr)
		{
			for (int j = 0; j < pic.h; j++)
				memcpy((uint8_t *)s->pixels + (size_t)j * s->pitch, pic.rgba.data() + (size_t)j * pic.w * 4, (size_t)pic.w * 4);
		}
	}
	SDL_free((void *)data);
	return s;
}

#endif

#endif
