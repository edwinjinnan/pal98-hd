# 编 Windows 64 位高清版要的东西（改了子模块或 shaders/gpu_hd 后重跑）：
#   win32/deps/x64/<配置>/  dav1d（AVIF）、libwebp（WebP）、libde265（HEVC）三个静态库
#   win32/deps/video_gpu_hd_dxil.h  高清着色器的 Direct3D 12 版本
# sdlpal.vcxproj 看到 deps 里有库就定义 PAL_HAS_HD_PACK；没跑过这个脚本，编出来的是没有高清的原版。
#
# 需要：Visual Studio 2022 以上（C++ 桌面开发，自带 cmake 和 Windows SDK 的 dxc）、nasm，以及 pip install meson ninja。
# 用法：powershell -File win32\build_deps.ps1 [-Configuration Release|Debug]
param([ValidateSet('Release', 'Debug')][string]$Configuration = 'Release')
$ErrorActionPreference = 'Stop'

$root = Split-Path $PSScriptRoot
$deps = Join-Path $PSScriptRoot 'deps'
$out = Join-Path $deps "x64\$Configuration"
$work = Join-Path $deps "build\$Configuration"
$crt = if ($Configuration -eq 'Debug') { 'MultiThreadedDebug' } else { 'MultiThreaded' }   # 同 sdlpal.vcxproj 的 /MT、/MTd
$vscrt = if ($Configuration -eq 'Debug') { 'mtd' } else { 'mt' }
New-Item -ItemType Directory -Force $out, $work | Out-Null

# 不写命名参数：PowerShell 认参数名缩写，声明了 $exe 就会把传给 dxc 的 -E 吃掉
function Run {
    $exe, $rest = $args
    & $exe @rest
    if ($LASTEXITCODE -ne 0) { throw "$args 失败（$LASTEXITCODE）" }
}

# 着色器：spirv-cross 转好的 HLSL（shaders/gpu_hd/compile_hd_shaders.sh 生成，在仓库里）→ DXIL
$dxc = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\dxc.exe" | Sort-Object { [version]$_.Directory.Parent.Name } | Select-Object -Last 1
if (-not $dxc) { throw '找不到 Windows SDK 的 dxc.exe' }
$header = Join-Path $deps 'video_gpu_hd_dxil.h'
$text = "/* 由 win32/build_deps.ps1 生成，勿手改。 */`n"
foreach ($hlsl in Get-ChildItem "$root\shaders\gpu_hd\dxil\*.hlsl") {
    $name = $hlsl.BaseName
    $profile = if ($name.EndsWith('_vert')) { 'vs_6_0' } else { 'ps_6_0' }
    Run $dxc.FullName -nologo -T $profile -E main -Qstrip_reflect -Fo "$work\$name.dxil" $hlsl.FullName
    $bytes = [IO.File]::ReadAllBytes("$work\$name.dxil")
    # 开头是 "DXBC" 加 16 字节签名；没签名（全 0）的 Direct3D 12 不收
    if (-not ($bytes[4..19] | Where-Object { $_ -ne 0 })) { throw "$name 没有签名：dxc 旁边缺 dxil.dll" }
    $text += "static const unsigned char ${name}_dxil[] = {" + ($bytes -join ',') + "};`n"
}
[IO.File]::WriteAllText($header, $text)

# dav1d：只要 8 位。1.5.1 的 MSVC 兼容头直接写 __has_include_next(...)，新版 cl（19.52 起报 C7780）不认，先垫一个恒 0 的定义
[IO.File]::WriteAllText("$work\dav1d_msvc.h", "#ifndef __has_include_next`n#define __has_include_next(x) 0`n#endif`n")
if (-not (Test-Path "$work\dav1d\build.ninja")) {
    Run meson setup "$work\dav1d" "$root\3rd\dav1d" --vsenv --buildtype release "-Db_vscrt=$vscrt" --default-library static `
        -Denable_tools=false -Denable_tests=false -Dbitdepths=8 "-Dc_args=/FI$work\dav1d_msvc.h" --prefix $out --libdir lib
}
Run meson install -C "$work\dav1d"
Move-Item -Force "$out\lib\libdav1d.a" "$out\lib\dav1d.lib"

$common = @('-A', 'x64', "-DCMAKE_INSTALL_PREFIX=$out", '-DBUILD_SHARED_LIBS=OFF', '-DCMAKE_POLICY_DEFAULT_CMP0091=NEW',
    "-DCMAKE_MSVC_RUNTIME_LIBRARY=$crt", '-DCMAKE_DEBUG_POSTFIX=')

$off = 'ANIM_UTILS', 'CWEBP', 'DWEBP', 'GIF2WEBP', 'IMG2WEBP', 'VWEBP', 'WEBPINFO', 'WEBPMUX', 'EXTRAS' | ForEach-Object { "-DWEBP_BUILD_$_=OFF" }
Run cmake -S "$root\3rd\libwebp" -B "$work\libwebp" @common @off
Run cmake --build "$work\libwebp" --config $Configuration --parallel --target webpdecoder
Copy-Item (Get-ChildItem -Recurse "$work\libwebp" -Include 'webpdecoder.lib', 'libwebpdecoder.lib' | Select-Object -First 1) "$out\lib\webpdecoder.lib"
New-Item -ItemType Directory -Force "$out\include\webp" | Out-Null
Copy-Item "$root\3rd\libwebp\src\webp\*.h" "$out\include\webp"

Run cmake -S "$root\3rd\libde265" -B "$work\libde265" @common -DENABLE_SDL=OFF -DENABLE_DECODER=OFF
Run cmake --build "$work\libde265" --config $Configuration --parallel --target install
if (-not (Test-Path "$out\lib\libde265.lib")) { Copy-Item "$out\lib\de265.lib" "$out\lib\libde265.lib" }

Get-ChildItem "$out\lib\*.lib", $header | Format-Table Name, Length
