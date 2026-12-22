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
// win32/hdinstall.cpp: 导入 .pal98pak 资源包（Windows 版）。
//
// 和 iOS（PALInstaller.inc）/ 安卓（InstallActivity.java）/ 鸿蒙（palinstall.c）同一个资源包：不压缩的 zip
// （pal98pak.json + game/ + hd2d_pack/）。装到程序所在目录：
//   game/**                 → game/**
//   hd2d_pack/**/frames.mp4 → hd2d/**/0000.jpg …（自带 HEVC 软解，帧数按 manifest 补齐）
//   hd2d_pack/其余          → hd2d/**（AVIF / WebP 原样，引擎用到时解码，见 hdmedia.cpp）
//   存档、日志              → save/（重新导入不碰它）
// 可中断续做：每个输出先写 .tmp 再改名；hd2d/.installing 记版本号，同版本重来只补缺的。装完写 hd2d/.installed。
// 资源包本身是玩家的文件，装完不删。
//
// 什么时候导入（HD_InstallOnStartup）：
//   1. 把 .pal98pak 拖到程序上，或程序旁边放着 .pal98pak，且版本和装好的不同；
//   2. 上次没导完；
//   3. 程序旁边没有任何游戏文件（弹窗让玩家选）。
// 已有原版游戏目录的老用法（程序放进游戏目录，或 sdlpal.cfg 指了 GamePath）不受影响。
//
// 自动测试：环境变量 SDLPAL_INSTALL_QUIET=1 时不弹窗，进度写到标准错误，出错退出码非 0。
//

#ifdef PAL_HAS_HD_PACK

#ifndef UNICODE
#define UNICODE
#endif
#define NOMINMAX

#include <windows.h>
#include <commctrl.h>
#include <commdlg.h>
#include <shellapi.h>
#include <shlobj.h>
#include <wincodec.h>

#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <thread>
#include <vector>

#include "hdmedia.h"

namespace {

const wchar_t kTitle[] = L"仙剑98高清";
const int     kJpegQuality = 85;                             // 同 iOS / 安卓 / 鸿蒙
const uint64_t kJpegPerVideo = 8;                            // 空间估算：逐帧 JPEG 约是 HEVC 的多少倍（鸿蒙实测 7.5）
const uint64_t kSpaceMargin = 300ull << 20;

// ---------------------------------------------------------------------------------------------------------------
// 小工具
// ---------------------------------------------------------------------------------------------------------------

std::wstring widen(const std::string &s)
{
	int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), nullptr, 0);
	std::wstring w((size_t)n, L'\0');
	MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), &w[0], n);
	return w;
}

std::string narrow(const std::wstring &w)
{
	int n = WideCharToMultiByte(CP_UTF8, 0, w.data(), (int)w.size(), nullptr, 0, nullptr, nullptr);
	std::string s((size_t)n, '\0');
	WideCharToMultiByte(CP_UTF8, 0, w.data(), (int)w.size(), &s[0], n, nullptr, nullptr);
	return s;
}

struct Handle
{
	HANDLE h;
	explicit Handle(HANDLE handle) : h(handle) {}
	~Handle() { if (valid()) CloseHandle(h); }
	Handle(const Handle &) = delete;
	Handle &operator=(const Handle &) = delete;
	bool valid() const { return h != INVALID_HANDLE_VALUE && h != nullptr; }
};

bool exists(const std::wstring &path) { return GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES; }

int64_t file_size(const std::wstring &path)
{
	WIN32_FILE_ATTRIBUTE_DATA a;
	if (!GetFileAttributesExW(path.c_str(), GetFileExInfoStandard, &a)) return -1;
	return (int64_t)((uint64_t)a.nFileSizeHigh << 32 | a.nFileSizeLow);
}

void make_dirs(const std::wstring &path)                     // 含最后一段
{
	for (size_t i = path.find(L'\\', 3); i != std::wstring::npos; i = path.find(L'\\', i + 1))
		CreateDirectoryW(path.substr(0, i).c_str(), nullptr);
	CreateDirectoryW(path.c_str(), nullptr);
}

std::wstring parent(const std::wstring &path) { return path.substr(0, path.rfind(L'\\')); }

std::string read_text(const std::wstring &path)
{
	Handle f(CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr));
	int64_t n = f.valid() ? file_size(path) : -1;
	if (n <= 0 || n > (1 << 20)) return std::string();
	std::string s((size_t)n, '\0');
	DWORD got = 0;
	if (!ReadFile(f.h, &s[0], (DWORD)n, &got, nullptr)) got = 0;
	s.resize(got);
	return s;
}

// 一个目录里所有文件的大小；remove = true 时顺便删掉（不进链接指向的别处）
uint64_t walk_tree(const std::wstring &path, bool remove)
{
	WIN32_FIND_DATAW f;
	uint64_t total = 0;
	HANDLE   h = FindFirstFileExW((path + L"\\*").c_str(), FindExInfoBasic, &f, FindExSearchNameMatch, nullptr, FIND_FIRST_EX_LARGE_FETCH);
	if (h == INVALID_HANDLE_VALUE) return 0;
	do
	{
		std::wstring sub = path + L"\\" + f.cFileName;
		if (wcscmp(f.cFileName, L".") == 0 || wcscmp(f.cFileName, L"..") == 0) continue;
		if (f.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)
		{
			if (!(f.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT)) total += walk_tree(sub, remove);
			else if (remove) RemoveDirectoryW(sub.c_str());
		}
		else
		{
			total += (uint64_t)f.nFileSizeHigh << 32 | f.nFileSizeLow;
			if (remove) DeleteFileW(sub.c_str());
		}
	} while (FindNextFileW(h, &f));
	FindClose(h);
	if (remove) RemoveDirectoryW(path.c_str());
	return total;
}

// 先写 .tmp 再改名：中断了不会留下半个文件
bool write_file(const std::wstring &path, const void *data, size_t size)
{
	std::wstring tmp = path + L".tmp";
	bool ok = false;
	{
		Handle f(CreateFileW(tmp.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, 0, nullptr));
		const uint8_t *p = (const uint8_t *)data;
		ok = f.valid();
		while (ok && size > 0)
		{
			DWORD n = (DWORD)std::min<size_t>(size, 1 << 20), put = 0;
			ok = WriteFile(f.h, p, n, &put, nullptr) && put == n;
			p += n;
			size -= n;
		}
	}
	ok = ok && MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING);
	if (!ok) DeleteFileW(tmp.c_str());
	return ok;
}

std::string trimmed(std::string s)
{
	while (!s.empty() && (s.back() == '\n' || s.back() == '\r' || s.back() == ' ')) s.pop_back();
	return s;
}

// 清单很简单，不引 JSON 库："key": 后面的内容
const char *json_value(const std::string &js, const std::string &key)
{
	size_t p = js.find("\"" + key + "\"");
	if (p == std::string::npos) return nullptr;
	p = js.find_first_not_of(" \t\r\n", p + key.size() + 2);
	if (p == std::string::npos || js[p] != ':') return nullptr;
	p = js.find_first_not_of(" \t\r\n", p + 1);
	return p == std::string::npos ? nullptr : js.c_str() + p;
}

std::string json_string(const std::string &js, const std::string &key)
{
	const char *p = json_value(js, key);
	const char *e = p && *p == '"' ? strchr(p + 1, '"') : nullptr;
	return e ? std::string(p + 1, e) : std::string();
}

// ---------------------------------------------------------------------------------------------------------------
// 资源包（不压缩的 zip，支持 zip64）
// ---------------------------------------------------------------------------------------------------------------

uint16_t rd16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
uint32_t rd32(const uint8_t *p) { return (uint32_t)rd16(p) | (uint32_t)rd16(p + 2) << 16; }
uint64_t rd64(const uint8_t *p) { return (uint64_t)rd32(p) | (uint64_t)rd32(p + 4) << 32; }

class Pack
{
public:
	struct Entry { std::string name; uint64_t header, size; };
	std::vector<Entry> entries;

	explicit Pack(const std::wstring &path) :
		file_(CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_FLAG_RANDOM_ACCESS, nullptr))
	{
		LARGE_INTEGER n;
		if (file_.valid() && GetFileSizeEx(file_.h, &n)) size_ = (uint64_t)n.QuadPart;
		if (size_ >= 22 && !index()) entries.clear();
	}

	// 多条线程共用一个句柄：每次读都带自己的偏移，不动公共的文件指针
	bool read(uint64_t off, void *buf, uint64_t n) const
	{
		uint8_t *b = (uint8_t *)buf;
		if (off > size_ || n > size_ - off) return false;
		while (n > 0)
		{
			OVERLAPPED at = {};
			DWORD want = (DWORD)std::min<uint64_t>(n, 1 << 20), got = 0;
			at.Offset = (DWORD)off;
			at.OffsetHigh = (DWORD)(off >> 32);
			if (!ReadFile(file_.h, b, want, &got, &at) || got == 0) return false;
			b += got; off += got; n -= got;
		}
		return true;
	}

	bool load(const Entry &e, std::vector<uint8_t> &out) const
	{
		uint8_t h[30];
		if (!read(e.header, h, sizeof(h)) || rd32(h) != 0x04034b50) return false;
		if (e.size > size_) return false;
		out.resize((size_t)e.size);
		return e.size == 0 || read(e.header + 30 + rd16(h + 26) + rd16(h + 28), out.data(), e.size);
	}

	std::string text(const char *name) const
	{
		std::vector<uint8_t> v;
		for (const Entry &e : entries)
			if (e.name == name) return load(e, v) ? std::string(v.begin(), v.end()) : std::string();
		return std::string();
	}

private:
	Handle   file_;
	uint64_t size_ = 0;

	bool index()
	{
		std::vector<uint8_t> t((size_t)std::min<uint64_t>(size_, 65536 + 22 + 20));
		if (!read(size_ - t.size(), t.data(), t.size())) return false;
		size_t end = t.size() - 22;
		while (rd32(&t[end]) != 0x06054b50) if (end-- == 0) return false;
		uint64_t count = rd16(&t[end + 10]), cdsize = rd32(&t[end + 12]), cdoff = rd32(&t[end + 16]);
		if ((count == 0xFFFF || cdsize == 0xFFFFFFFF || cdoff == 0xFFFFFFFF) && end >= 20 && rd32(&t[end - 20]) == 0x07064b50)
		{
			uint8_t z[56];
			if (!read(rd64(&t[end - 20 + 8]), z, sizeof(z)) || rd32(z) != 0x06064b50) return false;
			count = rd64(z + 32); cdsize = rd64(z + 40); cdoff = rd64(z + 48);
		}
		if (cdoff > size_ || cdsize > size_ - cdoff || cdsize > (256u << 20)) return false;
		std::vector<uint8_t> cd((size_t)cdsize);
		if (!read(cdoff, cd.data(), cdsize)) return false;
		size_t p = 0;
		for (uint64_t k = 0; k < count; k++)
		{
			if (p + 46 > cd.size() || rd32(&cd[p]) != 0x02014b50) return false;
			size_t nl = rd16(&cd[p + 28]), xl = rd16(&cd[p + 30]), cl = rd16(&cd[p + 32]);
			uint64_t csize = rd32(&cd[p + 20]), usize = rd32(&cd[p + 24]), header = rd32(&cd[p + 42]);
			if (p + 46 + nl + xl + cl > cd.size()) return false;
			for (size_t x = p + 46 + nl, xe = x + xl; x + 4 <= xe; )
			{
				size_t id = rd16(&cd[x]), sz = rd16(&cd[x + 2]), q = x + 4;
				if (q + sz > xe) break;
				if (id == 1)
				{
					size_t qe = q + sz;
					for (uint64_t *v : { &usize, &csize, &header })
						if (*v == 0xFFFFFFFF && q + 8 <= qe) { *v = rd64(&cd[q]); q += 8; }
				}
				x += 4 + sz;
			}
			if (rd16(&cd[p + 10]) != 0 || csize != usize) return false;   // 资源包都是不压缩的
			entries.push_back(Entry{ std::string((const char *)&cd[p + 46], nl), header, csize });
			p += 46 + nl + xl + cl;
		}
		return !entries.empty();
	}
};

// ---------------------------------------------------------------------------------------------------------------
// JPEG（系统自带的 WIC 编码器；每条线程各用一个）
// ---------------------------------------------------------------------------------------------------------------

template <class T> struct Com
{
	T *p = nullptr;
	~Com() { if (p) p->Release(); }
	T *operator->() const { return p; }
};

class JpegWriter
{
public:
	JpegWriter()
	{
		init_ = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
		CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&factory_));
	}
	~JpegWriter()
	{
		if (factory_) factory_->Release();
		if (SUCCEEDED(init_)) CoUninitialize();
	}
	bool write(const std::wstring &path, const HDPicture &pic)
	{
		if (factory_ == nullptr) return false;
		std::wstring tmp = path + L".tmp";
		if (!encode(tmp, pic) || !MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING))
		{
			DeleteFileW(tmp.c_str());
			return false;
		}
		return true;
	}

private:
	HRESULT             init_;
	IWICImagingFactory *factory_ = nullptr;
	std::vector<BYTE>   bgr_;

	bool encode(const std::wstring &path, const HDPicture &pic)
	{
		Com<IWICStream>            stream;
		Com<IWICBitmapEncoder>     encoder;
		Com<IWICBitmapFrameEncode> frame;
		Com<IPropertyBag2>         bag;
		WICPixelFormatGUID         format = GUID_WICPixelFormat24bppBGR;
		if (FAILED(factory_->CreateStream(&stream.p)) || FAILED(stream->InitializeFromFilename(path.c_str(), GENERIC_WRITE)) ||
			FAILED(factory_->CreateEncoder(GUID_ContainerFormatJpeg, nullptr, &encoder.p)) ||
			FAILED(encoder->Initialize(stream.p, WICBitmapEncoderNoCache)) || FAILED(encoder->CreateNewFrame(&frame.p, &bag.p)))
			return false;
		PROPBAG2 option = {};
		wchar_t  name[] = L"ImageQuality";
		VARIANT  value;
		option.pstrName = name;
		VariantInit(&value);
		value.vt = VT_R4;
		value.fltVal = kJpegQuality / 100.0f;
		if (FAILED(bag->Write(1, &option, &value)) || FAILED(frame->Initialize(bag.p)) ||
			FAILED(frame->SetSize((UINT)pic.w, (UINT)pic.h)) || FAILED(frame->SetPixelFormat(&format)) ||
			!IsEqualGUID(format, GUID_WICPixelFormat24bppBGR))
			return false;
		size_t n = (size_t)pic.w * pic.h;
		bgr_.resize(n * 3);
		for (size_t i = 0; i < n; i++)
		{
			bgr_[i * 3] = pic.rgba[i * 4 + 2];
			bgr_[i * 3 + 1] = pic.rgba[i * 4 + 1];
			bgr_[i * 3 + 2] = pic.rgba[i * 4];
		}
		return SUCCEEDED(frame->WritePixels((UINT)pic.h, (UINT)pic.w * 3, (UINT)bgr_.size(), bgr_.data())) &&
			SUCCEEDED(frame->Commit()) && SUCCEEDED(encoder->Commit());
	}
};

// ---------------------------------------------------------------------------------------------------------------
// 导入
// ---------------------------------------------------------------------------------------------------------------

struct Progress
{
	std::atomic<uint64_t> done{ 0 }, total{ 0 };
	std::atomic<int>      failed{ 0 };
	std::atomic<bool>     cancel{ false }, finished{ false };
	std::mutex            lock;
	std::wstring          error;                             // 非空 = 没装成，给玩家看的原因

	void fail(const std::wstring &why)
	{
		std::lock_guard<std::mutex> hold(lock);
		if (error.empty()) error = why;
	}
};

bool ends_with(const std::string &s, const char *tail)
{
	size_t n = strlen(tail);
	return s.size() >= n && s.compare(s.size() - n, n, tail) == 0;
}

class Installer
{
public:
	Installer(const std::wstring &pack, const std::wstring &root, Progress &progress) :
		pack_(pack), root_(root), art_(root + L"\\hd2d"), game_(root + L"\\game"), p_(progress) {}

	std::string version() const { return json_string(pack_.text("pal98pak.json"), "version"); }

	void run()
	{
		install();
		p_.finished = true;
	}

private:
	struct Copy  { const Pack::Entry *e; std::wstring dst; };
	struct Video { const Pack::Entry *e; std::wstring dir; int frames; };

	Pack                pack_;
	std::wstring        root_, art_, game_;
	Progress           &p_;
	std::vector<Copy>   copies_;
	std::vector<Video>  videos_;
	std::atomic<size_t> nextCopy_{ 0 }, nextVideo_{ 0 };

	void install()
	{
		std::string ver = version();
		if (ver.empty())
		{
			p_.fail(L"这不是仙剑98高清资源包，或者没有下载完整。\n请选择「仙剑98高清资源包.pal98pak」。");
			return;
		}

		//
		// 换了版本：旧美术包里有、新的里没有的图不能留着，整个目录换掉。带我们记号的才删；
		// 没有记号的 hd2d 是玩家自己放的，改名留着
		//
		std::string  was = trimmed(read_text(art_ + L"\\.installing"));
		if (was.empty()) was = trimmed(read_text(art_ + L"\\.installed"));
		bool         same = was == ver, replace = !same && !was.empty(), foreign = !same && was.empty() && exists(art_);
		if (!write_file(root_ + L"\\.write_test", "", 0))
		{
			p_.fail(L"这个文件夹不能写入：\n" + root_ + L"\n\n请把程序移到别的文件夹（比如 D:\\仙剑98高清），再打开。");
			return;
		}
		DeleteFileW((root_ + L"\\.write_test").c_str());

		//
		// 列出要做的事。同版本续做时已经写好的（大小一致）不算进所需空间
		//
		std::string  manifest = pack_.text("hd2d_pack/manifest.json");
		uint64_t     need = kSpaceMargin, total = 0;
		std::set<std::wstring> dirs;
		for (const Pack::Entry &e : pack_.entries)
		{
			bool game = e.name.compare(0, 5, "game/") == 0, art = e.name.compare(0, 10, "hd2d_pack/") == 0;
			if ((!game && !art) || e.name.back() == '/' || e.name.find("..") != std::string::npos ||
				e.name.find_first_of(":\\") != std::string::npos) continue;
			std::wstring dst = (game ? game_ + L"\\" : art_ + L"\\") + widen(e.name.substr(game ? 5 : 10));
			for (wchar_t &c : dst) if (c == L'/') c = L'\\';
			dirs.insert(parent(dst));
			if (art && ends_with(e.name, "/frames.mp4"))
			{
				const char *n = json_value(manifest, e.name.substr(10, e.name.size() - 10 - 11));   // 如 rng/0001
				int frames = n ? atoi(n) : 0;
				if (frames <= 0) { p_.fail(L"资源包清单里缺少过场动画的帧数，请重新下载资源包。"); return; }
				videos_.push_back(Video{ &e, parent(dst), frames });
				total += (uint64_t)frames;
				need += e.size * kJpegPerVideo;
			}
			else
			{
				copies_.push_back(Copy{ &e, dst });
				total++;
				if (!same || file_size(dst) != (int64_t)e.size) need += (e.size + 4095) & ~4095ull;
			}
		}
		ULARGE_INTEGER avail;
		if (GetDiskFreeSpaceExW(root_.c_str(), &avail, nullptr, nullptr) && avail.QuadPart < need &&
			(avail.QuadPart += replace ? walk_tree(art_, false) : 0) < need)
		{
			wchar_t why[200];
			swprintf(why, 200, L"磁盘空间不够：需要约 %.1f GB，还差 %.1f GB。清理后再打开程序。",
				(double)need / 1e9, (double)(need - avail.QuadPart) / 1e9 + 0.05);
			p_.fail(why);
			return;
		}

		//
		// 开始动手：先记「没装完」
		//
		if (replace)
		{
			DeleteFileW((art_ + L"\\.installed").c_str());
			write_file(art_ + L"\\.installing", "old", 3);     // 删到一半中断，下次还认得是我们的
			walk_tree(art_, true);
		}
		else if (foreign && !MoveFileW(art_.c_str(), (art_ + L".bak" + std::to_wstring(GetTickCount64())).c_str()))
		{
			p_.fail(L"文件夹被别的程序占用，请关掉后重试：\n" + art_);
			return;
		}
		make_dirs(art_);
		DeleteFileW((art_ + L"\\.installed").c_str());
		if (!write_file(art_ + L"\\.installing", ver.data(), ver.size())) { p_.fail(L"写文件失败：" + art_); return; }
		for (const std::wstring &d : dirs) make_dirs(d);
		p_.total = total;

		unsigned cpus = std::max(2u, std::thread::hardware_concurrency());
		std::vector<std::thread> pool;
		for (unsigned i = 0; i < std::min(cpus, 8u); i++) pool.emplace_back([this, same]() { copy_worker(same); });
		for (unsigned i = 0; i < std::min<size_t>(2, videos_.size()); i++)
			pool.emplace_back([this, same, cpus]() { video_worker(same, (int)std::max(1u, cpus / 2)); });
		for (std::thread &t : pool) t.join();
		if (p_.cancel) return;
		if (p_.failed > 0)
		{
			wchar_t why[200];
			swprintf(why, 200, L"有 %d 个文件没有写成功。请检查磁盘空间后重新打开程序，会从断开的地方接着来。", p_.failed.load());
			p_.fail(why);
			return;
		}
		CreateDirectoryW((root_ + L"\\save").c_str(), nullptr);
		if (!write_config()) { p_.fail(L"写不了设置文件 sdlpal.cfg。"); return; }
		if (!write_file(art_ + L"\\.installed", ver.data(), ver.size())) { p_.fail(L"写文件失败：" + art_); return; }
		DeleteFileW((art_ + L"\\.installing").c_str());
	}

	void copy_worker(bool same)
	{
		std::vector<uint8_t> data;
		for (size_t i; !p_.cancel && (i = nextCopy_++) < copies_.size(); p_.done++)
		{
			const Copy &c = copies_[i];
			if (same && file_size(c.dst) == (int64_t)c.e->size) continue;
			if (!pack_.load(*c.e, data) || !write_file(c.dst, data.data(), data.size())) p_.failed++;
		}
	}

	static std::wstring frame_path(const std::wstring &dir, int i)
	{
		wchar_t name[32];
		swprintf(name, 32, L"\\%04d.jpg", i);
		return dir + name;
	}

	void video_worker(bool same, int threads)
	{
		JpegWriter           jpeg;
		std::vector<uint8_t> data;
		for (size_t i; !p_.cancel && (i = nextVideo_++) < videos_.size(); )
		{
			const Video &v = videos_[i];
			if (same && exists(frame_path(v.dir, v.frames - 1))) { p_.done += (uint64_t)v.frames; continue; }
			//
			// 最后一帧最后写，它在就说明整段都在；所以先删掉旧的
			//
			DeleteFileW(frame_path(v.dir, v.frames - 1).c_str());
			HDPicture last;
			int       n = 0;
			bool      ok = pack_.load(*v.e, data);
			if (ok)
			{
				HD_DecodeHEVC(data.data(), data.size(), threads, [&](int, const HDPicture &pic)
				{
					if (p_.cancel || n >= v.frames) return false;
					if (n == v.frames - 1 || !jpeg.write(frame_path(v.dir, n), pic))
					{
						if (n == v.frames - 1) last = pic; else ok = false;
						return false;
					}
					last = pic;
					n++;
					p_.done++;
					return true;
				});
			}
			if (p_.cancel) return;
			if (last.w == 0) ok = false;
			for (; ok && n < v.frames; n++, p_.done++)       // 解出来的帧少了：用最后一帧补齐，帧号和原版对上
				ok = jpeg.write(frame_path(v.dir, n), last);
			if (!ok) p_.failed++;
		}
	}

	//
	// 设置文件：没有就用资源包带的默认设置；有就只改游戏目录，存档目录保持原来的（老玩家的存档不能找不到）
	//
	bool write_config()
	{
		std::wstring path = root_ + L"\\sdlpal.cfg";
		std::string  text = read_text(path);
		bool         fresh = text.empty();
		if (fresh) text = pack_.text("game/sdlpal.cfg.default");

		std::map<std::string, std::string> set;              // 键名小写
		std::string out, saved, game;
		size_t      pos = 0;
		auto lower = [](std::string s) { for (char &c : s) if (c >= 'A' && c <= 'Z') c += 32; return s; };
		std::vector<std::string> lines;
		while (pos < text.size())
		{
			size_t e = text.find('\n', pos);
			if (e == std::string::npos) e = text.size();
			std::string line = trimmed(text.substr(pos, e - pos)), key = lower(line.substr(0, line.find('=')));
			pos = e + 1;
			if (key == "gamepath") game = line.substr(line.find('=') + 1);
			else if (key == "savepath") saved = line.substr(line.find('=') + 1);
			else if (fresh || (key != "messagefilename" && key != "enablegpu" && key != "enableglsl")) lines.push_back(line);
		}
		for (const std::string &l : lines) out += l + "\r\n";
		if (fresh)
		{
			saved = "./save/";
			out += "WindowWidth=1280\r\nWindowHeight=800\r\n";
		}
		else
		{
			if (saved.empty()) saved = game.empty() ? "./" : game;
			if (game == "./game/") return true;              // 已经是导入过的
			out += "MessageFileName=pal98_chs.msg\r\nEnableGPU=1\r\nEnableGLSL=0\r\n";   // 高清层只有 GPU 后端有
		}
		out += "GamePath=./game/\r\nSavePath=" + saved + "\r\n";
		return write_file(path, out.data(), out.size());
	}
};

// ---------------------------------------------------------------------------------------------------------------
// 界面
// ---------------------------------------------------------------------------------------------------------------

bool quiet()
{
	wchar_t v[8];
	DWORD   n = GetEnvironmentVariableW(L"SDLPAL_INSTALL_QUIET", v, 8);
	return n > 0 && v[0] != L'0';
}

void show(const std::wstring &text, UINT icon)
{
	if (quiet()) fprintf(stderr, "[INSTALL] %s\n", narrow(text).c_str());
	else MessageBoxW(nullptr, text.c_str(), kTitle, MB_OK | icon | MB_SETFOREGROUND);
}

HRESULT CALLBACK progress_proc(HWND dlg, UINT msg, WPARAM wParam, LPARAM, LONG_PTR data)
{
	Progress &p = *(Progress *)data;
	if (msg == TDN_CREATED)
	{
		SendMessageW(dlg, TDM_SET_PROGRESS_BAR_RANGE, 0, MAKELPARAM(0, 1000));
	}
	else if (msg == TDN_TIMER)
	{
		if (p.finished) { SendMessageW(dlg, TDM_CLICK_BUTTON, IDCANCEL, 0); return S_OK; }
		uint64_t total = p.total, done = p.done;
		if (total > 0)
		{
			wchar_t text[100];
			swprintf(text, 100, p.cancel ? L"正在停下来…" : L"已完成 %d%%", (int)(done * 100 / total));
			SendMessageW(dlg, TDM_SET_PROGRESS_BAR_POS, (WPARAM)(done * 1000 / total), 0);
			SendMessageW(dlg, TDM_SET_ELEMENT_TEXT, TDE_CONTENT, (LPARAM)text);
		}
	}
	else if (msg == TDN_BUTTON_CLICKED && !p.finished)
	{
		if (wParam == IDCANCEL) p.cancel = true;
		return S_FALSE;                                      // 等工作线程真的停下再关
	}
	return S_OK;
}

// 返回 true = 装好了
bool install(const std::wstring &pack, const std::wstring &root)
{
	Progress  p;
	Installer installer(pack, root, p);
	std::thread worker([&]() { installer.run(); });
	if (quiet())
	{
		while (!p.finished)
		{
			Sleep(1000);
			fprintf(stderr, "[INSTALL] %llu / %llu\n", (unsigned long long)p.done, (unsigned long long)p.total);
			fflush(stderr);
		}
	}
	else
	{
		TASKDIALOGCONFIG c = { sizeof(c) };
		c.dwFlags = TDF_SHOW_PROGRESS_BAR | TDF_CALLBACK_TIMER;
		c.dwCommonButtons = TDCBF_CANCEL_BUTTON;
		c.pszWindowTitle = kTitle;
		c.pszMainIcon = TD_INFORMATION_ICON;
		c.pszMainInstruction = L"正在导入高清资源包";
		c.pszContent = L"正在读取资源包…";
		c.pszFooter = L"只需要做一次。中途取消也没关系，下次会接着来。";
		c.pfCallback = progress_proc;
		c.lpCallbackData = (LONG_PTR)&p;
		TaskDialogIndirect(&c, nullptr, nullptr, nullptr);
	}
	worker.join();
	if (p.cancel) return false;
	if (!p.error.empty())
	{
		show(p.error, MB_ICONERROR);
		if (quiet()) fprintf(stderr, "[INSTALL] failed: %d files\n", p.failed.load());
		return false;
	}
	return true;
}

std::wstring find_pack(const std::wstring &root)
{
	WIN32_FIND_DATAW f;
	HANDLE h = FindFirstFileW((root + L"\\*.pal98pak").c_str(), &f);
	if (h == INVALID_HANDLE_VALUE) return std::wstring();
	FindClose(h);
	return root + L"\\" + f.cFileName;
}

std::wstring ask_pack(bool resume)
{
	wchar_t path[2048] = L"";
	OPENFILENAMEW ofn = { sizeof(ofn) };
	if (quiet()) return std::wstring();
	if (MessageBoxW(nullptr, resume
			? L"上次的资源包没有导入完。\n\n点「确定」，再选一次「仙剑98高清资源包.pal98pak」，会接着上次的进度。"
			: L"第一次运行需要导入高清资源包。\n\n点「确定」，选择下载好的「仙剑98高清资源包.pal98pak」（约 1.9 GB，导入后共占约 3 GB）。",
			kTitle, MB_OKCANCEL | MB_ICONINFORMATION | MB_SETFOREGROUND) != IDOK) return std::wstring();
	ofn.lpstrFilter = L"仙剑98高清资源包 (*.pal98pak)\0*.pal98pak\0所有文件 (*.*)\0*.*\0";
	ofn.lpstrFile = path;
	ofn.nMaxFile = 2048;
	ofn.lpstrTitle = L"选择仙剑98高清资源包";
	ofn.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_HIDEREADONLY | OFN_NOCHANGEDIR;
	return GetOpenFileNameW(&ofn) ? std::wstring(path) : std::wstring();
}

}   // namespace

extern "C" bool HD_InstallOnStartup(void)
/*++
  程序启动最先调用。返回 false = 玩家取消或没装成，程序应当退出。
--*/
{
	wchar_t exe[32768], cwd[32768];
	DWORD   n = GetModuleFileNameW(nullptr, exe, 32768);
	if (n == 0 || n >= 32768) return true;
	std::wstring root = parent(exe), pack;

	int       argc = 0;
	wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
	for (int i = 1; argv != nullptr && i < argc; i++)
	{
		size_t len = wcslen(argv[i]);
		if (len > 9 && _wcsicmp(argv[i] + len - 9, L".pal98pak") == 0)
		{
			wchar_t full[32768];
			if (GetFullPathNameW(argv[i], 32768, full, nullptr) > 0) pack = full;
		}
	}
	LocalFree(argv);

	//
	// 从别的文件夹启动（把资源包拖上来、快捷方式没写起始位置）时，当前目录不是程序所在的文件夹；
	// 当前目录里自己有游戏或设置的（老用法）不动它
	//
	bool here = GetCurrentDirectoryW(32768, cwd) > 0 && _wcsicmp(cwd, root.c_str()) != 0 && pack.empty() &&
		(exists(L"sdlpal.cfg") || exists(L"sss.mkf"));
	if (here) return true;
	SetCurrentDirectoryW(root.c_str());

	std::string installed = trimmed(read_text(root + L"\\hd2d\\.installed"));
	bool        half = exists(root + L"\\hd2d\\.installing"), given = !pack.empty();
	if (!given) pack = find_pack(root);
	if (!pack.empty() && !half && !installed.empty())
	{
		Progress ignore;
		std::string version = Installer(pack, root, ignore).version();
		if (version == installed || (version.empty() && !given)) return true;
	}
	if (pack.empty())
	{
		std::string cfg = read_text(root + L"\\sdlpal.cfg");
		for (char &c : cfg) if (c >= 'A' && c <= 'Z') c += 32;
		if (!half && (exists(L"sss.mkf") || exists(L"game\\sss.mkf") || cfg.find("gamepath=") != std::string::npos)) return true;
		pack = ask_pack(half);
		if (pack.empty()) return false;
	}
	return install(pack, root);
}

#endif
