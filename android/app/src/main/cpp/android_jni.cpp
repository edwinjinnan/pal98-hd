/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// Copyright (c) 2009-2011, Wei Mingzhi <whistler_wmz@users.sf.net>.
// Copyright (c) 2011-2024, SDLPAL development team.
// All rights reserved.
//
// This file is part of SDLPAL.
//
// SDLPAL is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3
// as published by the Free Software Foundation.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <http://www.gnu.org/licenses/>.
//

#include <jni.h>
#include <android/log.h>
#define TAG "sdlpal-jni"

#define LOGV(...) __android_log_print(ANDROID_LOG_VERBOSE, TAG,__VA_ARGS__)
#define LOGD(...) __android_log_print(ANDROID_LOG_DEBUG  , TAG,__VA_ARGS__)
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO   , TAG,__VA_ARGS__)
#define LOGW(...) __android_log_print(ANDROID_LOG_WARN   , TAG,__VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR  , TAG,__VA_ARGS__)

#define EXTERN_C_LINKAGE extern "C"

#include "palcommon.h"
#include "global.h"
#include "palcfg.h"
#include "util.h"
#include "generated.h"

#include <unistd.h>
#include <sys/stat.h>
#include <string>

#include <fcntl.h>

static std::string g_basepath, g_configpath, g_cachepath, g_midipath, g_hdartpath;
static int g_screenWidth = 640, g_screenHeight = 400;
const char* midiInterFile;

static std::string jstring_to_utf8(JNIEnv* env, jstring j_str)
{
    jsize length = env->GetStringUTFLength(j_str);
    const char * const base = env->GetStringUTFChars(j_str, NULL);
    if (base == NULL) return "";
    std::string value(base, length);
    env->ReleaseStringUTFChars(j_str, base);
    return value;
}

static JavaVM* gJVM;

EXTERN_C_LINKAGE jint JNI_OnLoad(JavaVM* vm, void* reserved)
{
    JNIEnv* env;
    if (vm->GetEnv((void**)&env, JNI_VERSION_1_2) != JNI_OK) {
        return -1;
    }
    gJVM = vm;
    return JNI_VERSION_1_2;
}

static JNIEnv* getJNIEnv()
{
    JNIEnv* env;
    if (gJVM->GetEnv((void**)&env, JNI_VERSION_1_2) != JNI_OK) {
        return NULL;
    }
    return env;
}

/*
 * Class:     com_sdlpal_sdlpal_MainActivity
 * Method:    setAppPath
 * Signature: (Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V
 */
EXTERN_C_LINKAGE
JNIEXPORT void JNICALL Java_com_sdlpal_sdlpal_MainActivity_setAppPath(JNIEnv *env, jclass cls, jstring base_path, jstring data_path, jstring cache_path)
{
    g_basepath = jstring_to_utf8(env, base_path);
    g_configpath = jstring_to_utf8(env, data_path);
    g_cachepath = jstring_to_utf8(env, cache_path);
    LOGV("got basepath:%s,configpath:%s,cachepath:%s\n",g_basepath.c_str(),g_configpath.c_str(),g_cachepath.c_str());
    if (*g_basepath.rbegin() != '/') g_basepath.append("/");
    if (*g_configpath.rbegin() != '/') g_configpath.append("/");
    if (*g_cachepath.rbegin() != '/') g_cachepath.append("/");
    g_midipath = g_cachepath + "intermediates.mid";
    midiInterFile = g_midipath.c_str();
}

// 高清重制：首次启动转换好的美术包目录（Java 侧确认 .installed 后传进来；没装好是空串）
EXTERN_C_LINKAGE
JNIEXPORT void JNICALL Java_com_sdlpal_sdlpal_MainActivity_setHDArtPath(JNIEnv *env, jclass cls, jstring path)
{
    g_hdartpath = jstring_to_utf8(env, path);
}

EXTERN_C_LINKAGE const char *UTIL_HDArtPath(void)
{
    return g_hdartpath.c_str();
}

#include <android/imagedecoder.h>

#include <avif/avif.h>
#include <sys/stat.h>

static SDL_Surface *
UTIL_LoadAVIF(
   const char *path
)
/*++
  AVIF 用 App 自带的 libavif + dav1d 解（2026-12-13）：地图整景图块是 AV1 High profile（YUV444），
  系统 AImageDecoder 在 Android 14 前不保证支持 AVIF、之后也只保证 baseline，很多手机解不了 → 地图退回原版。
  返回 RGBA32（非预乘）；失败返回 NULL。可多线程同时调用（每次独立的解码器，单线程解）。
--*/
{
    int fd = open(path, O_RDONLY);
    if (fd < 0) return NULL;
    struct stat st;
    if (fstat(fd, &st) != 0 || st.st_size <= 0) { close(fd); return NULL; }
    size_t len = (size_t)st.st_size, got = 0;
    uint8_t *buf = (uint8_t *)malloc(len);
    while (buf != NULL && got < len)
    {
        ssize_t n = read(fd, buf + got, len - got);
        if (n <= 0) break;
        got += (size_t)n;
    }
    close(fd);
    if (buf == NULL || got != len) { free(buf); return NULL; }

    SDL_Surface *s = NULL;
    avifDecoder *dec = avifDecoderCreate();
    if (dec != NULL)
    {
        dec->maxThreads = 1;
        dec->ignoreExif = AVIF_TRUE;
        dec->ignoreXMP = AVIF_TRUE;
        avifResult r = avifDecoderSetIOMemory(dec, buf, len);
        if (r == AVIF_RESULT_OK) r = avifDecoderParse(dec);
        if (r == AVIF_RESULT_OK) r = avifDecoderNextImage(dec);
        if (r == AVIF_RESULT_OK)
        {
            avifRGBImage rgb;
            avifRGBImageSetDefaults(&rgb, dec->image);
            rgb.format = AVIF_RGB_FORMAT_RGBA;
            rgb.depth = 8;
            s = SDL_CreateSurface((int)dec->image->width, (int)dec->image->height, SDL_PIXELFORMAT_RGBA32);
            if (s != NULL)
            {
                rgb.pixels = (uint8_t *)s->pixels;
                rgb.rowBytes = (uint32_t)s->pitch;
                r = avifImageYUVToRGB(dec->image, &rgb);
                if (r != AVIF_RESULT_OK) { SDL_DestroySurface(s); s = NULL; }
            }
        }
        if (s == NULL)
        {
            static int s_nLogged = 0;
            if (s_nLogged++ < 5) UTIL_LogOutput(LOGLEVEL_WARNING, "[HD] AVIF decode failed (%s): %s\n", avifResultToString(r), path);
        }
        avifDecoderDestroy(dec);
    }
    free(buf);
    return s;
}

EXTERN_C_LINKAGE SDL_Surface *
UTIL_PlatformLoadImage(
   const char *path
)
/*++
  解码 WebP / JPEG / PNG 用系统 AImageDecoder；AVIF 用自带 libavif（见 UTIL_LoadAVIF），它失败了再试系统的。
  返回 RGBA32（非预乘）。失败返回 NULL。
--*/
{
    size_t n = strlen(path);
    if (n > 5 && strcmp(path + n - 5, ".avif") == 0)
    {
        SDL_Surface *s = UTIL_LoadAVIF(path);
        if (s != NULL) return s;
    }
    int fd = open(path, O_RDONLY);
    if (fd < 0) return NULL;
    AImageDecoder *dec = NULL;
    if (AImageDecoder_createFromFd(fd, &dec) != ANDROID_IMAGE_DECODER_SUCCESS) { close(fd); return NULL; }
    AImageDecoder_setAndroidBitmapFormat(dec, ANDROID_BITMAP_FORMAT_RGBA_8888);
    AImageDecoder_setUnpremultipliedRequired(dec, true);
    const AImageDecoderHeaderInfo *info = AImageDecoder_getHeaderInfo(dec);
    int w = AImageDecoderHeaderInfo_getWidth(info), h = AImageDecoderHeaderInfo_getHeight(info);
    SDL_Surface *s = SDL_CreateSurface(w, h, SDL_PIXELFORMAT_RGBA32);
    if (s != NULL && AImageDecoder_decodeImage(dec, s->pixels, s->pitch, (size_t)s->pitch * h) != ANDROID_IMAGE_DECODER_SUCCESS)
    {
        SDL_DestroySurface(s);
        s = NULL;
    }
    AImageDecoder_delete(dec);
    close(fd);
    return s;
}

/*
 * Class:     com_sdlpal_sdlpal_PalActivity
 * Method:    setScreenSize
 * Signature: (II)V
 */
EXTERN_C_LINKAGE
JNIEXPORT void JNICALL Java_com_sdlpal_sdlpal_PalActivity_setScreenSize(JNIEnv *env, jclass cls, int width, int height)
{
    g_screenWidth = width;
    g_screenHeight = height;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    getGitRevision
 * Signature: (V)Ljava/lang/String;
 */
EXTERN_C_LINKAGE
JNIEXPORT jstring JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_getGitRevision(JNIEnv *env, jclass cls)
{
    return env->NewStringUTF(PAL_GIT_REVISION);
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    loadConfigFile
 * Signature: (V)Z
 */
EXTERN_C_LINKAGE
JNIEXPORT jboolean JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_loadConfigFile(JNIEnv *env, jclass cls)
{
    PAL_LoadConfig(TRUE);
    return gConfig.fLaunchSetting ? JNI_TRUE : JNI_FALSE;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    saveConfigFile
 * Signature: (V)Z
 */
EXTERN_C_LINKAGE
JNIEXPORT jboolean JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_saveConfigFile(JNIEnv *env, jclass cls)
{
    return PAL_SaveConfig() ? JNI_TRUE : JNI_FALSE;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    getConfigBoolean
 * Signature: (Ljava/lang/String;Z)Z
 */
EXTERN_C_LINKAGE
JNIEXPORT jboolean JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_getConfigBoolean(JNIEnv *env, jclass cls, jstring j_str, jboolean defval)
{
    PALCFG_ITEM item = PAL_ConfigIndex(jstring_to_utf8(env, j_str).c_str());
    return item >= 0 ? PAL_GetConfigBoolean(item, defval) : JNI_FALSE;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    getConfigInt
 * Signature: (Ljava/lang/String;Z)I
 */
EXTERN_C_LINKAGE
JNIEXPORT int JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_getConfigInt(JNIEnv *env, jclass cls, jstring j_str, jboolean defval)
{
    PALCFG_ITEM item = PAL_ConfigIndex(jstring_to_utf8(env, j_str).c_str());
    return item >= 0 ? (int)PAL_GetConfigNumber(item, defval) : 0;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    getConfigString
 * Signature: (Ljava/lang/String;Z)ILjava/lang/String;
 */
EXTERN_C_LINKAGE
JNIEXPORT jstring JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_getConfigString(JNIEnv *env, jclass cls, jstring j_str, jboolean defval)
{
    PALCFG_ITEM item = PAL_ConfigIndex(jstring_to_utf8(env, j_str).c_str());
    return item >= 0 ? env->NewStringUTF(PAL_GetConfigString(item, defval)) : nullptr;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    setConfigBoolean
 * Signature: (Ljava/lang/String;Z)Z
 */
EXTERN_C_LINKAGE
JNIEXPORT jboolean JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_setConfigBoolean(JNIEnv *env, jclass cls, jstring j_str, jboolean val)
{
    PALCFG_ITEM item = PAL_ConfigIndex(jstring_to_utf8(env, j_str).c_str());
    return item >= 0 ? PAL_SetConfigBoolean(item, val ? TRUE : FALSE) : JNI_FALSE;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    setConfigInt
 * Signature: (Ljava/lang/String;I)Z
 */
EXTERN_C_LINKAGE
JNIEXPORT jboolean JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_setConfigInt(JNIEnv *env, jclass cls, jstring j_str, int val)
{
    PALCFG_ITEM item = PAL_ConfigIndex(jstring_to_utf8(env, j_str).c_str());
    return item >= 0 ? PAL_SetConfigNumber(item, (long)val) : JNI_FALSE;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    setConfigString
 * Signature: (Ljava/lang/String;Ljava/lang/String;)I
 */
EXTERN_C_LINKAGE
JNIEXPORT jboolean JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_setConfigString(JNIEnv *env, jclass cls, jstring j_str, jstring v_str)
{
    PALCFG_ITEM item = PAL_ConfigIndex(jstring_to_utf8(env, j_str).c_str());
    return item >= 0 ? PAL_SetConfigString(item, v_str ? jstring_to_utf8(env, v_str).c_str() : nullptr) : JNI_FALSE;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    checkResourceFiles
 * Signature: (Ljava/lang/String;Ljava/lang/String;)Z
 */
EXTERN_C_LINKAGE
JNIEXPORT jboolean JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_checkResourceFiles(JNIEnv *env, jclass cls, jstring path_str, jstring msg_str)
{
    return PAL_MISSING_REQUIRED(UTIL_CheckResourceFiles(
        jstring_to_utf8(env, path_str).c_str(),
        jstring_to_utf8(env, msg_str).c_str()
    )) ? JNI_FALSE : JNI_TRUE;
}

/*
 * Class:     com_sdlpal_sdlpal_SettingsActivity
 * Method:    isDirWritable
 * Signature: (Ljava/lang/String;)Z
 */
EXTERN_C_LINKAGE
JNIEXPORT jboolean JNICALL Java_com_sdlpal_sdlpal_SettingsActivity_isDirWritable(JNIEnv *env, jclass cls, jstring path)
{
    std::string str_path = jstring_to_utf8(env, path);
    mkdir(str_path.c_str(), 0755);
    str_path += "/test";
    FILE *fp = fopen(str_path.c_str(), "wb");
    if (fp == NULL) {
        return JNI_FALSE;
    }
    fclose(fp);
    unlink(str_path.c_str());
    return JNI_TRUE;
}

EXTERN_C_LINKAGE
void* JNI_mediaplayer_load(const char *filename)
{
    JNIEnv* env = getJNIEnv();
    jclass clazz = env->FindClass("com/sdlpal/sdlpal/PalActivity");
    jmethodID mid = env->GetStaticMethodID(clazz, "JNI_mediaplayer_load", "(Ljava/lang/String;)Landroid/media/MediaPlayer;");
    jstring str = env->NewStringUTF(filename);
    jobject player_local = env->CallStaticObjectMethod(clazz, mid, str);
    jobject player = env->NewGlobalRef(player_local);
    env->DeleteLocalRef(str);
    env->DeleteLocalRef(player_local);
    env->DeleteLocalRef(clazz);
    return player;
}

EXTERN_C_LINKAGE
void JNI_mediaplayer_free(void *player)
{
    getJNIEnv()->DeleteGlobalRef((jobject)player);
}

EXTERN_C_LINKAGE
void JNI_mediaplayer_play(void *player, int looping)
{
    JNIEnv* env = getJNIEnv();
    jclass clazz = env->FindClass("android/media/MediaPlayer");
    env->CallVoidMethod((jobject)player, env->GetMethodID(clazz, "setLooping", "(Z)V"), looping ? JNI_TRUE : JNI_FALSE);
    env->CallVoidMethod((jobject)player, env->GetMethodID(clazz, "start", "()V"));
    env->DeleteLocalRef(clazz);
}

EXTERN_C_LINKAGE
void JNI_mediaplayer_stop(void *player)
{
    JNIEnv* env = getJNIEnv();
    jclass clazz = env->FindClass("android/media/MediaPlayer");
    env->CallVoidMethod((jobject)player, env->GetMethodID(clazz, "stop", "()V"));
    env->DeleteLocalRef(clazz);
}

EXTERN_C_LINKAGE
int JNI_mediaplayer_isplaying(void *player)
{
    JNIEnv* env = getJNIEnv();
    jclass clazz = env->FindClass("android/media/MediaPlayer");
    int playing = env->CallBooleanMethod((jobject)player, env->GetMethodID(clazz, "isPlaying", "()Z"));
    env->DeleteLocalRef(clazz);
    return playing;
}

EXTERN_C_LINKAGE
void JNI_mediaplayer_setvolume(void *player, int volume)
{
    float vol = (float)volume / 127.0f;
    JNIEnv* env = getJNIEnv();
    jclass clazz = env->FindClass("android/media/MediaPlayer");
    env->CallVoidMethod((jobject)player, env->GetMethodID(clazz, "setVolume", "(FF)V"), vol, vol);
    env->DeleteLocalRef(clazz);
}

EXTERN_C_LINKAGE
LPCSTR
UTIL_BasePath(
   VOID
)
{
    return g_basepath.c_str();
}

EXTERN_C_LINKAGE
LPCSTR
UTIL_ConfigPath(
   VOID
)
{
    return g_configpath.c_str();
}

EXTERN_C_LINKAGE
BOOL
UTIL_GetScreenSize(
   DWORD *pdwScreenWidth,
   DWORD *pdwScreenHeight
)
{
    if (*pdwScreenWidth) *pdwScreenWidth = g_screenWidth;
    if (*pdwScreenHeight) *pdwScreenHeight = g_screenHeight;
    return (pdwScreenWidth && pdwScreenHeight && *pdwScreenWidth && *pdwScreenHeight);
}

EXTERN_C_LINKAGE
BOOL
UTIL_IsAbsolutePath(
	LPCSTR  lpszFileName
)
{
	return lpszFileName[0] == '/';
}

EXTERN_C_LINKAGE
INT
UTIL_Platform_Init(
   int argc,
   char* argv[]
)
{
	UTIL_LogAddOutputCallback([](LOGLEVEL level, const char* str, const char*)->void {
		const static int level_mapping[] = {
			ANDROID_LOG_VERBOSE,
			ANDROID_LOG_DEBUG,
			ANDROID_LOG_INFO,
			ANDROID_LOG_WARN,
			ANDROID_LOG_ERROR
		};
		__android_log_print(level_mapping[level], TAG, "%s", str);
	}, PAL_DEFAULT_LOGLEVEL);

    FILE *fp = fopen((g_cachepath + "running").c_str(), "w");
    if (fp) fclose(fp);
    return 0;
}

EXTERN_C_LINKAGE
VOID
UTIL_Platform_Quit(
   VOID
)
{
    unlink((g_cachepath + "running").c_str());
}

// 编译参数把 fopen / access 换成了 SAF_ 版本（连系统头文件里的声明也换了），这里用底层调用直接开
static FILE *direct_fopen(const char *path, const char *mode)
{
    bool plus = strchr(mode, '+') != NULL;
    int flags = mode[0] == 'r' ? (plus ? O_RDWR : O_RDONLY)
              : mode[0] == 'w' ? ((plus ? O_RDWR : O_WRONLY) | O_CREAT | O_TRUNC)
              : ((plus ? O_RDWR : O_WRONLY) | O_CREAT | O_APPEND);
    int fd = open(path, flags | O_CLOEXEC, 0644);
    if (fd < 0) return NULL;
    FILE *fp = fdopen(fd, mode);
    if (fp == NULL) close(fd);
    return fp;
}

EXTERN_C_LINKAGE
int SAF_access(const char *path, int mode)
{
    if (faccessat(AT_FDCWD, path, mode, 0) == 0) return 0;   // 高清重制：资源在 App 自己的外部私有目录，直接能读，不走 SAF
    if( strncmp(path, "/data", 5) == 0 ) {
        struct stat   buffer;   
        return stat(path, &buffer);
    }
    JNIEnv* env = getJNIEnv();
    jclass clazz = env->FindClass("com/sdlpal/sdlpal/MainActivity");
    jmethodID mid = env->GetStaticMethodID(clazz, "SAF_access", "(Ljava/lang/String;I)I");
    jstring str = env->NewStringUTF(path);
    int ret = env->CallStaticIntMethod(clazz, mid, str, mode);
    env->DeleteLocalRef(str);
    env->DeleteLocalRef(clazz);
    return ret;
}

EXTERN_C_LINKAGE
FILE *SAF_fopen(const char *path, const char *mode)
{
    FILE *direct = direct_fopen(path, mode);         // 高清重制：自己的目录直接打开
    if (direct != NULL || g_basepath.compare(0, 9, "/storage/") != 0 || strstr(g_basepath.c_str(), "/Android/data/") != NULL) return direct;
    JNIEnv* env = getJNIEnv();
    jclass clazz = env->FindClass("com/sdlpal/sdlpal/MainActivity");
    jmethodID mid = env->GetStaticMethodID(clazz, "SAF_fopen", "(Ljava/lang/String;Ljava/lang/String;)I");
    jstring str = env->NewStringUTF(path);
    jstring str2 = env->NewStringUTF(mode);
    int fd = env->CallStaticIntMethod(clazz, mid, str, str2);
    env->DeleteLocalRef(str);
    env->DeleteLocalRef(str2);
    env->DeleteLocalRef(clazz);
    //fix android 10+ w mode dont truncate problem
    if(strncmp(mode,"w",1) == 0) {
        ftruncate(fd, 0);
    }
    FILE *fp = fdopen(fd, mode);
    return fp;
}