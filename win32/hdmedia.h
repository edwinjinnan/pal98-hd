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
// win32/hdmedia.h: 高清资源包里 Windows 自己解不了的格式（AVIF / WebP / HEVC），全部用自带的软件解码器。
//

#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <vector>

struct HDPicture
{
	int                  w = 0, h = 0;
	std::vector<uint8_t> rgba;       // w * h * 4，不预乘
};

// AVIF 静态图（8 位，任意色度采样）；失败返回 false
bool HD_DecodeAVIF(const uint8_t *data, size_t size, HDPicture &out);

// MP4 里的 HEVC（Main，8 位 4:2:0），按显示顺序逐帧回调；回调返回 false 就停。返回回调过的帧数，打不开返回 -1
int HD_DecodeHEVC(const uint8_t *mp4, size_t size, int threads, const std::function<bool(int index, const HDPicture &)> &frame);
