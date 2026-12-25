# 仙剑奇侠传 98 柔情版 · 高清重制（基于 SDLPAL）

本仓库是 SDLPAL 的分支，加了高清层（4 倍高清美术替换、SDL3 GPU/Metal 渲染、现代界面、触屏操作、满屏自适应）。

## 目录
- 仓库根目录：引擎源码（SDLPAL + 本项目改动）。iOS 工程在 `ios/SDLPal`。
- `README-本机操作.md`：Windows 本机运行、改设置、改贴图/文本、封包的逐步说明。
- `README-学习手册.md`：仓库结构、文件对照、全部工具和修改步骤，面向学习。
- `pal98hd/HANDOFF.md`：完整的开发交接记录（做法、开关、坑），**先读它**。
- `pal98hd/tools/`：美术生产与验证脚本（Python，快照；路径按原项目根目录 `~/pal98-hd` 写的）。
- `pal98hd/sdl-metal-simulator.patch`：对 `3rd/SDL` 子模块的本地补丁（只为 iOS 模拟器 Metal，真机和其他平台不需要）。

## 不在仓库里的东西（单独交付）
- 游戏原始数据（PAL98 的 *.mkf、AVI 等）：版权内容，不进仓库。
- 高清美术包：发行包 `hd2d_c` 约 3.5G（母版 17G），太大不进 git。
  引擎按 `SDLPAL_HD_ART=<目录>` 或 App 文稿目录里的 `hd2d` 找美术包，结构见 HANDOFF.md。

## 鸿蒙适配
引擎依赖 SDL3（GPU API）。平台相关改动可参考 iOS 版的做法（HANDOFF.md「iOS / iPadOS 版」一节）：
横屏、画布按屏幕比例自适应、原生触屏（input.c `PAL_ModernTouch`）、数据放应用沙盒。
