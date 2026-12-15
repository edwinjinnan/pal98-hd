NDK_LOCAL_PATH := $(call my-dir)
SDLPAL_PATH := $(NDK_LOCAL_PATH)/../../../../..
SDL_PATH := $(SDLPAL_PATH)/3rd/SDL

include $(SDL_PATH)/Android.mk

# 自带 AVIF 解码器（avif/build.sh 生成的静态库）：系统 AImageDecoder 不保证能解地图块的 AVIF（2026-12-13）
include $(CLEAR_VARS)
LOCAL_MODULE := dav1d
LOCAL_SRC_FILES := $(NDK_LOCAL_PATH)/avif/lib/$(TARGET_ARCH_ABI)/libdav1d.a
include $(PREBUILT_STATIC_LIBRARY)

include $(CLEAR_VARS)
LOCAL_MODULE := avif
LOCAL_SRC_FILES := $(NDK_LOCAL_PATH)/avif/lib/$(TARGET_ARCH_ABI)/libavif.a
LOCAL_EXPORT_C_INCLUDES := $(NDK_LOCAL_PATH)/avif/include
LOCAL_STATIC_LIBRARIES := dav1d
include $(PREBUILT_STATIC_LIBRARY)

include $(CLEAR_VARS)
GENERATED := -DPAL_HAS_GIT_REVISION -DHAVE_CONFIG_H $(shell $(SDLPAL_PATH)/scripts/gengitrev)
LOCAL_PATH := $(NDK_LOCAL_PATH)
LOCAL_MODULE := main

OGG_PATH := $(SDLPAL_PATH)/liboggvorbis
OPUS_PATH := $(SDLPAL_PATH)/libopusfile
TIMIDITY_PATH := $(SDLPAL_PATH)/timidity

LOCAL_C_INCLUDES := $(LOCAL_PATH) $(SDLPAL_PATH) $(SDLPAL_PATH)/sdl_compat $(SDL_PATH)/include $(OGG_PATH)/include $(OGG_PATH)/src $(OPUS_PATH)/include $(OPUS_PATH)/src $(OPUS_PATH)/celt $(OPUS_PATH)/silk $(OPUS_PATH)/silk/float $(TIMIDITY_PATH)

LOCAL_SRC_FILES := $(SDLPAL_PATH)/sdl_compat/sdl_compat.c \
    $(wildcard $(SDLPAL_PATH)/*.cpp) $(wildcard $(SDLPAL_PATH)/*.c) \
    $(wildcard $(SDLPAL_PATH)/adplug/*.c) $(wildcard $(SDLPAL_PATH)/adplug/*.cpp) \
    $(wildcard $(SDLPAL_PATH)/libopusfile/src/*.c) \
    $(wildcard $(SDLPAL_PATH)/libopusfile/celt/*.c) \
    $(wildcard $(SDLPAL_PATH)/libopusfile/silk/*.c) \
    $(wildcard $(SDLPAL_PATH)/libopusfile/silk/float/*.c) \
    $(wildcard $(SDLPAL_PATH)/liboggvorbis/src/*.c) \
    $(wildcard $(SDLPAL_PATH)/libmad/*.c) \
    $(wildcard $(SDLPAL_PATH)/native_midi/*.c) \
    $(wildcard $(SDLPAL_PATH)/timidity/*.c) \
    $(wildcard $(LOCAL_PATH)/*.cpp) \
    $(wildcard $(LOCAL_PATH)/*.c)

LOCAL_CFLAGS += -std=gnu99 -DPAL_HAS_PLATFORM_SPECIFIC_UTILS $(GENERATED) -DUSE_SDL3=1 -Daccess=SAF_access -Dfopen=SAF_fopen

LOCAL_CPPFLAGS += -std=c++11 -DPAL_HAS_PLATFORM_SPECIFIC_UTILS $(GENERATED)

LOCAL_SHARED_LIBRARIES := SDL3
LOCAL_STATIC_LIBRARIES := avif dav1d

LOCAL_LDLIBS := -lGLESv1_CM -lGLESv2 -llog -ljnigraphics

include $(BUILD_SHARED_LIBRARY)
