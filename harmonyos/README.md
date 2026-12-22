# 鸿蒙版（HarmonyOS NEXT：手机 / 平板 / PC）

- SDL：`3rd/SDL-harmonyos`（SDL 官方 main，已合入 OpenHarmony 后端：XComponent + Vulkan、OHAudio、触摸 / 鼠标 / 键盘）。
  `SDL_main` 跑在 SDL 自己的线程上，不占 UI 线程。其他平台仍用 `3rd/SDL`（3.4.22）。
- 渲染：SDL_GPU（Vulkan）；画布按屏幕比例定，手机 / 平板只横屏。
- 资源包：首次启动导入「仙剑98高清资源包.pal98pak」（系统文件选择器，按 fd 直接读，不复制 1.9G），
  `native/palinstall.c` 转换成和 iOS / 安卓一样的目录：地图 AVIF → JPEG（内置 dav1d），过场 HEVC → 逐帧 JPEG
  （系统 OH_VideoDecoder），其余直接拷。Pura X 上约 1.5 分钟。
- 操作：手机 / 平板同 iOS / 安卓触屏（拖动走、轻点确认、右上角菜单钮、点列表项直接选）。
  手柄（系统 Game Controller Kit，`native/ohos_pad.c`）：左摇杆 / 十字键走路，A 确认，B 返回 / 菜单，X 物品，Y 仙术，L2 装备，R2 状态，L1 / R1 翻页；
  战斗中 X 重复、Y 自动选招、L1 防御、R1 自动、L2 投掷、R2 物品。
  键盘在战斗外 W / A / S / D 也能走路，C = 状态，V = 装备；鼠标移到菜单上就高亮。
  PC（2in1）：键盘同桌面版；鼠标左键点 = 确认 / 选中，按住左键朝光标走，右键 = 菜单，滚轮 = 上下；
  不显示触屏按钮，摸到触摸屏后才显示菜单钮。

## 构建

需要 DevEco Studio（SDK 26）。先拉子模块：

    git submodule update --init 3rd/SDL-harmonyos 3rd/dav1d 3rd/libwebp
    bash harmonyos/tools/build_hap.sh                         # 未签名 hap，包名 com.jhz.pal98hd
    BUNDLE=com.example.pal98 BUILD_MODE=release bash harmonyos/tools/build_hap.sh

输出在 `harmonyos/build/packages/`。签名用自己的 DevEco 账号（Signing Configs）或 hap-sign-tool，签名配置不要提交。

## 测试

    hdc install -r <hap>
    hdc file send -b <包名> 仙剑98高清资源包.pal98pak data/storage/el2/base/files/   # 推进 files/，启动时自动导入

`files/save/env.txt` 每行 `KEY=VALUE` 设成环境变量（引擎的 `SDLPAL_AUTO_*` 测试开关等）。日志：`hilog | grep pal98`。

测试发现和资源包里待改的美术问题见 [FINDINGS-1007.md](FINDINGS-1007.md)。
