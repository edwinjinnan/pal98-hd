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
//
// Compare by file identity, not by spelling: on case-insensitive volumes
// (the macOS default) the direct lookup succeeds and keeps the caller's case.
static bool same_file(const std::string &expected, const char *actual) {
    struct stat a, b;
    return actual && stat(expected.c_str(), &a) == 0 &&
           stat(actual, &b) == 0 && a.st_dev == b.st_dev &&
           a.st_ino == b.st_ino;
}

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
    EXPECT_TRUE(same_file(file, result));

    result = UTIL_GetFullPathName(buffer, sizeof(buffer), dir,
                                  "musics/001.mid");
    ASSERT_NE(nullptr, result);
    EXPECT_TRUE(same_file(midi, result));

    // Exact-case and missing-file behaviour must be unchanged.
    result = UTIL_GetFullPathName(buffer, sizeof(buffer), dir, "Fbp.mkf");
    ASSERT_NE(nullptr, result);
    EXPECT_TRUE(same_file(file, result));
    EXPECT_EQ(nullptr,
              UTIL_GetFullPathName(buffer, sizeof(buffer), dir, "nope.mkf"));

    unlink(file.c_str());
    unlink(midi.c_str());
    rmdir(subdir.c_str());
    rmdir(dir);
}
#endif
