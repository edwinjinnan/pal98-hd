# 仙剑奇侠传 98 柔情版 · 高清重制 — HarmonyOS native build (hvigor runs this).
#   libSDL3.so       SDL 3 with the HarmonyOS backend (3rd/SDL-harmonyos, upstream main; 3rd/SDL stays 3.4 for the other ports)
#   libmain.so       the engine; SDL loads it and runs main() (as SDL_main) on its own thread
#   libpalinstall.so ArkTS-facing: import the .pal98pak and convert it on first launch (dav1d for AVIF)
cmake_minimum_required(VERSION 3.5.0)
project(pal98hd C CXX ASM)

set(PAL_ROOT ${CMAKE_CURRENT_SOURCE_DIR}/../../../../..)
get_filename_component(PAL_ROOT ${PAL_ROOT} ABSOLUTE)
set(OHOS_NATIVE ${PAL_ROOT}/harmonyos/native)

if(DEFINED PACKAGE_FIND_FILE)
    include(${PACKAGE_FIND_FILE})
endif()

# ---- SDL 3 ----------------------------------------------------------------------------------------------------
set(SDL_SHARED ON CACHE BOOL "" FORCE)
set(SDL_STATIC OFF CACHE BOOL "" FORCE)
set(SDL_TEST_LIBRARY OFF CACHE BOOL "" FORCE)
set(SDL_TESTS OFF CACHE BOOL "" FORCE)
set(SDL_EXAMPLES OFF CACHE BOOL "" FORCE)
add_subdirectory(${PAL_ROOT}/3rd/SDL-harmonyos SDL)

# ---- libwebp (decode only) ------------------------------------------------------------------------------------
foreach(opt WEBP_BUILD_ANIM_UTILS WEBP_BUILD_CWEBP WEBP_BUILD_DWEBP WEBP_BUILD_GIF2WEBP WEBP_BUILD_IMG2WEBP
            WEBP_BUILD_VWEBP WEBP_BUILD_WEBPINFO WEBP_BUILD_LIBWEBPMUX WEBP_BUILD_WEBPMUX WEBP_BUILD_EXTRAS)
    set(${opt} OFF CACHE BOOL "" FORCE)
endforeach()
set(BUILD_SHARED_LIBS OFF)
add_subdirectory(${PAL_ROOT}/3rd/libwebp libwebp EXCLUDE_FROM_ALL)

# ---- dav1d ----------------------------------------------------------------------------------------------------
include(${OHOS_NATIVE}/dav1d.cmake)

# ---- engine: libmain.so ---------------------------------------------------------------------------------------
file(GLOB PAL_SOURCES
    ${PAL_ROOT}/*.c ${PAL_ROOT}/*.cpp
    ${PAL_ROOT}/sdl_compat/sdl_compat.c
    ${PAL_ROOT}/adplug/*.c ${PAL_ROOT}/adplug/*.cpp
    ${PAL_ROOT}/libopusfile/src/*.c ${PAL_ROOT}/libopusfile/celt/*.c
    ${PAL_ROOT}/libopusfile/silk/*.c ${PAL_ROOT}/libopusfile/silk/float/*.c
    ${PAL_ROOT}/liboggvorbis/src/*.c
    ${PAL_ROOT}/libmad/*.c
    ${PAL_ROOT}/timidity/*.c)
list(APPEND PAL_SOURCES ${OHOS_NATIVE}/ohos_util.c ${OHOS_NATIVE}/ohos_pad.c)

add_library(main SHARED ${PAL_SOURCES})
target_include_directories(main PRIVATE
    ${OHOS_NATIVE} ${PAL_ROOT} ${PAL_ROOT}/sdl_compat
    ${PAL_ROOT}/liboggvorbis/include ${PAL_ROOT}/liboggvorbis/src
    ${PAL_ROOT}/libopusfile/include ${PAL_ROOT}/libopusfile/src ${PAL_ROOT}/libopusfile/celt
    ${PAL_ROOT}/libopusfile/silk ${PAL_ROOT}/libopusfile/silk/float
    ${PAL_ROOT}/timidity
    ${PAL_ROOT}/3rd/libwebp/src)
target_compile_definitions(main PRIVATE USE_SDL3=1 PAL_HAS_PLATFORM_SPECIFIC_UTILS HAVE_CONFIG_H _GNU_SOURCE)
target_compile_options(main PRIVATE -O2 -fno-strict-aliasing -Wno-everything
    $<$<COMPILE_LANGUAGE:C>:-std=gnu11> $<$<COMPILE_LANGUAGE:CXX>:-std=c++11>)
target_link_libraries(main PRIVATE SDL3::SDL3 webp libhilog_ndk.z.so libdeviceinfo_ndk.z.so m)

# ---- installer: libpalinstall.so ------------------------------------------------------------------------------
add_library(palinstall SHARED ${OHOS_NATIVE}/palinstall.c)
target_compile_options(palinstall PRIVATE -O2 -std=gnu11)
target_link_libraries(palinstall PRIVATE dav1d libace_napi.z.so libhilog_ndk.z.so
    libimage_packer.so libpixelmap.so
    libnative_media_codecbase.so libnative_media_core.so libnative_media_vdec.so
    libnative_media_avsource.so libnative_media_avdemuxer.so)
