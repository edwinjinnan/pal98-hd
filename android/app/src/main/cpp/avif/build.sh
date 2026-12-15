#!/bin/bash
# 安卓自带 AVIF 解码器（2026-12-13）：地图整景图块是 AVIF（AV1 High profile，YUV444），安卓系统 Android 14 起才保证解 AVIF，
# 且只保证 baseline（4:2:0）；很多手机解不了 → 地图退回原版（网友反馈：只有人物、界面是高清）。所以 App 自带 dav1d + libavif。
# 本脚本重建 lib/arm64-v8a/libdav1d.a、libavif.a 和 include/avif。用法：build.sh <工作目录>（默认 /tmp/avif_android）
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
W="${1:-/tmp/avif_android}"; mkdir -p "$W"; cd "$W"
NDK="${ANDROID_NDK_HOME:-$HOME/Library/Android/sdk/ndk/28.2.13676358}"
TC="$NDK/toolchains/llvm/prebuilt/darwin-x86_64/bin"
[ -d dav1d ] || git clone -q --depth 1 --branch 1.5.3 https://code.videolan.org/videolan/dav1d.git dav1d
[ -d libavif ] || git clone -q --depth 1 --branch v1.4.2 https://github.com/AOMediaCodec/libavif.git libavif
cat > android-arm64.cross <<X
[binaries]
c = '$TC/aarch64-linux-android31-clang'
cpp = '$TC/aarch64-linux-android31-clang++'
ar = '$TC/llvm-ar'
strip = '$TC/llvm-strip'
[host_machine]
system = 'android'
cpu_family = 'aarch64'
cpu = 'armv8-a'
endian = 'little'
X
O="$W/out"
(cd dav1d && meson setup build-android --cross-file ../android-arm64.cross --buildtype release --default-library static \
   -Denable_tools=false -Denable_tests=false -Dbitdepths=8 -Dprefix="$O" --reconfigure && ninja -C build-android install)
(cd libavif && cmake -S . -B build-android -G Ninja -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" \
   -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-31 -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
   -DAVIF_CODEC_DAV1D=SYSTEM -DDAV1D_INCLUDE_DIR="$O/include" -DDAV1D_LIBRARY="$O/lib/libdav1d.a" -DAVIF_LIBYUV=OFF \
   -DAVIF_BUILD_APPS=OFF -DAVIF_BUILD_TESTS=OFF -DAVIF_JPEG=OFF -DAVIF_ZLIBPNG=OFF -DAVIF_LIBXML2=OFF -DAVIF_LIBSHARPYUV=OFF \
   -DCMAKE_INSTALL_PREFIX="$O" -DCMAKE_FIND_ROOT_PATH="$O" && ninja -C build-android install)
cp "$O/lib/libavif.a" "$O/lib/libdav1d.a" "$HERE/lib/arm64-v8a/"
rm -rf "$HERE/include/avif"; cp -R "$O/include/avif" "$HERE/include/"
cp dav1d/COPYING "$HERE/LICENSE.dav1d"; cp libavif/LICENSE "$HERE/LICENSE.libavif"
