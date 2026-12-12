#!/bin/sh
# 给 3rd/SDL（官方 libsdl-org/SDL release-3.4.22 子模块）打本仓库的补丁：patches/sdl/*.patch。
# 拉代码或更新子模块后跑一次；已经打过的会跳过，可以重复运行。
#   0000-gl-force-fbo-macos：sdlpal 原 SDL 分支（sdlpal/SDL）在官方 3.2.14 上唯一的代码改动，升到官方 3.4.22 后照样打上。
#   0001-metal-ios-simulator：只在 iOS 模拟器里生效（模拟器 Metal 不支持 depth clip、不报 Apple3 家族），
#   为了能在模拟器里测高清层；真机和 Mac 编译时被条件编译跳过。
set -e
cd "$(dirname "$0")/../.."
for p in patches/sdl/*.patch; do
  if git -C 3rd/SDL apply --reverse --check "../../$p" 2>/dev/null; then
    echo "已打过：$p"
  else
    git -C 3rd/SDL apply "../../$p"
    echo "已打上：$p"
  fi
done
