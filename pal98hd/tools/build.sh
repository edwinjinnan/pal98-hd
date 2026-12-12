#!/bin/bash
# 编译 macOS 版 SDLPAL（hd 分支）。用 GNU make；MIDI 走 macOS 原生实现（unix 版的 native_midi.cpp 在 mac 上链接不过）。
set -e
cd "$(dirname "$0")/../sdlpal"
[ -f generated.h ] || bash scripts/gengitrev
cd unix
gmake -j10 MIDI_CFILES="../native_midi/native_midi_common.c ../macos/native_midi_macosx.c" MIDI_CPPFILES= \
  MIDI_LDFLAGS="-framework AudioToolbox -framework AudioUnit -framework CoreServices" CPATH=../native_midi "$@"
