#include <gtest/gtest.h>

#ifndef _WIN32
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <sys/stat.h>
#include <unistd.h>

extern "C" {
#include "util.h"
}

// The Android resource pack ships files such as "Fbp.mkf" while the
// engine opens "fbp.mkf". On case-sensitive storage this only works
// because UTIL_GetFullPathName() falls back to a case-insensitive
// directory scan; guard that fallback (including nested components).
TEST(sdlpal, GetFullPathNameCaseInsensitive) {
    char dir_template[] = "/tmp/sdlpal-test-XXXXXX";
    char *dir = mkdtemp(dir_template);
    ASSERT_NE(nullptr, dir);

    std::string file = std::string(dir) + "/Fbp.mkf";
    FILE *fp = fopen(file.c_str(), "w");
    ASSERT_NE(nullptr, fp);
    fclose(fp);

    std::string subdir = std::string(dir) + "/Musics";
    ASSERT_EQ(0, mkdir(subdir.c_str(), 0755));
    std::string midi = subdir + "/001.MID";
    fp = fopen(midi.c_str(), "w");
    ASSERT_NE(nullptr, fp);
    fclose(fp);

    char buffer[4096];
    const char *result =
        UTIL_GetFullPathName(buffer, sizeof(buffer), dir, "fbp.mkf");
    ASSERT_NE(nullptr, result);
    EXPECT_EQ(file, std::string(result));

    result = UTIL_GetFullPathName(buffer, sizeof(buffer), dir,
                                  "musics/001.mid");
    ASSERT_NE(nullptr, result);
    EXPECT_EQ(midi, std::string(result));

    // Exact-case and missing-file behaviour must be unchanged.
    result = UTIL_GetFullPathName(buffer, sizeof(buffer), dir, "Fbp.mkf");
    ASSERT_NE(nullptr, result);
    EXPECT_EQ(file, std::string(result));
    EXPECT_EQ(nullptr,
              UTIL_GetFullPathName(buffer, sizeof(buffer), dir, "nope.mkf"));

    unlink(file.c_str());
    unlink(midi.c_str());
    rmdir(subdir.c_str());
    rmdir(dir);
}
#endif
