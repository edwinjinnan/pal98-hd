# 仙剑 98 高清重制 · 学习手册

这份文档对应当前这台电脑上的仓库：

`C:\Users\edwin\OneDrive\桌面\pal98-hd`

用途是学习：这个仓库能做什么、每个目录和文件对应什么、每个工具怎么用、改资源时每一步怎么做。  
日常短步骤也可以看 `README-本机操作.md`。开发交接原文在 `pal98hd\HANDOFF.md`。

`game\`、`hd2d\`、`play\`、`dump\` 是本机数据，已经写进 `.gitignore`。不要把原版游戏文件和高清美术包提交进 git。

---

## 目录

1. [这个仓库是什么](#1-这个仓库是什么)
2. [本机能实现哪些功能](#2-本机能实现哪些功能)
3. [先认三层数据](#3-先认三层数据)
4. [仓库根目录对照](#4-仓库根目录对照)
5. [引擎源码对照](#5-引擎源码对照)
6. [原版 `game\` 对照](#6-原版-game-对照)
7. [高清包 `hd2d\` 对照](#7-高清包-hd2d-对照)
8. [运行目录 `play\`](#8-运行目录-play)
9. [建议学习顺序](#9-建议学习顺序)
10. [运行游戏](#10-运行游戏)
11. [改设置](#11-改设置)
12. [改文本](#12-改文本)
13. [改过场、音乐、音效](#13-改过场音乐音效)
14. [拆开原版 MKF，导出 PNG](#14-拆开原版-mkf导出-png)
15. [改高清贴图](#15-改高清贴图)
16. [改地图、灯光、界面、字形、过场、技能](#16-改地图灯光界面字形过场技能)
17. [编译引擎](#17-编译引擎)
18. [封包](#18-封包)
19. [工具总表](#19-工具总表)
20. [工具路径要注意](#20-工具路径要注意)
21. [自动测试环境变量](#21-自动测试环境变量)
22. [不要做的事](#22-不要做的事)

---

## 1. 这个仓库是什么

这是 **SDLPAL 的高清重制分支**。

- SDLPAL：用 SDL 重写的仙剑奇侠传引擎，能读原版 MKF 数据来玩。
- 本分支在原版 8 位画面上面加了一层高清替换：4 倍美术、GPU 渲染、现代对话/战斗界面、满屏自适应、局内高清/原版切换。

仓库里有引擎源码、构建工程、拆包和解码工具、美术生产脚本。  
原版游戏数据和当前这份高清包是后来拷到本机的，不在 git 里。

当前本机状态：

| 项目 | 位置 | 说明 |
|---|---|---|
| 引擎程序 | `play\sdlpal.exe` | 本仓库编出来的 Windows x64 Release |
| 原版数据 | `game\` | 从另一份可玩版本拷来的 98 柔情版文件 |
| 高清包 | `hd2d\` | 发行包版本 `b1598a72a2c8`，约 98698 个文件 |
| 高清是否接上 | `play\hd2d` | 指向仓库根目录 `hd2d\` 的目录联接 |
| 启动日志 | `play\sdlpal.log` | 成功时应有 `[HD] scale 4` |

---

## 2. 本机能实现哪些功能

### 2.1 现在就能做

1. **玩 98 柔情版**：读 `game\` 里的 MKF / AVI / 文本。
2. **开高清画面**：人物、地图、对话、界面走 `hd2d\`。
3. **局内切换**：`Tab` 切高清/原版，`C` 切复古 CRT 滤镜。
4. **改窗口、路径、音乐、语言**：改 `play\sdlpal.cfg`。
5. **改对话和菜单词**：改 `MSG_chs.txt` / `WORD_chs.txt`，再用 `steam2msg.py` 生成 `.msg`。
6. **替换 AVI、MIDI、OGG**。
7. **拆开原版 MKF**，导出联系表和 PNG，用来认图。
8. **改已有高清图**：人物、头像、战斗背景、地图块、对话框、血条。
9. **改地图灯光、技能动效表**。
10. **改引擎代码后重新编译**。
11. **打 `.pal98pak`**，给 Windows 程序导入。
12. **无人值守跑游戏**：自动读档、按键、截图、进战斗、退出。

### 2.2 能学、但本机还没配齐的

这些脚本在仓库里，原项目用它们生产高清包。本机要先补路径、Python 环境和部分外部程序：

- AI 重绘精灵、地图、战斗背景（需要图像接口地址和密钥）
- 地图法线/深度估计（需要机器学习环境和模型）
- 过场超分（需要 RealESRGAN 权重和 torch）
- 发行压缩：`pack_compress.py`、`build_release.py`（需要 `avifenc`、`cwebp`、`ffmpeg`）
- 把改过的 PNG 重新封回 MKF：仓库**没有**现成封包器

日常改画面，优先改 `hd2d\`，不要先去改 MKF。

### 2.3 高清层怎么工作

原版画面还在。引擎另外维护一张 4 倍 RGBA 高清副本：

1. 游戏先按原版规则画出 8 位画面。
2. 高清层按规则去 `hd2d\` 找替换图。
3. 找到就画进高清副本；找不到就继续显示原版像素。
4. 最终把两层合成到窗口。

查找规则：

| 素材 | 怎么找 |
|---|---|
| 人物、敌人、头像、道具、特效、战斗背景 | 原图像素内容的 FNV-1a 64 指纹，文件名是 16 位十六进制 |
| 地图地块 | 按位置：`map\<地图号4位>\<列>_<行>`，不按地块内容 |
| 字 | Unicode 码位，查 `glyphs.tsv` |
| 对话头像 | 优先 `ui\face\<指纹>.png` |

所以：

- 改高清图，不用重封 MKF。
- 改了原版像素，指纹会变，旧高清文件会对不上，那一帧退回原版。
- 地图不能靠改 `Gop.mkf` 做高清替换，因为同一块地砖会在很多位置重复出现。

---

## 3. 先认三层数据

把游戏想成三层，改之前先确认自己要动哪一层。

```text
第 1 层  game\     原版 98 数据：MKF、AVI、文本、音乐
第 2 层  引擎      sdlpal.exe：读第 1 层，画出原版画面，再叠加第 3 层
第 3 层  hd2d\     高清替换图、字形、界面、灯光、技能表
```

对应关系：

| 你看到的东西 | 原版来源 | 高清来源 |
|---|---|---|
| 场景里的李逍遥 | `Mgo.mkf` | `hd2d\<指纹>.webp` |
| 敌人 | `Abc.mkf` | 同上 |
| 我方战斗形象 | `F.mkf` | 同上 |
| 对话头像 | `Rgm.mkf` | `hd2d\<指纹>.webp` 或 `hd2d\ui\face\<指纹>.png` |
| 道具图标 | `Ball.mkf` | `hd2d\<指纹>.webp` |
| 法术特效 | `Fire.mkf` | `hd2d\<指纹>.webp` |
| 战斗背景、主菜单底图 | `Fbp.mkf` | `hd2d\<指纹>.webp`，宽屏另有 `_wide` |
| 地图地面 | `Map.mkf` + `Gop.mkf` | `hd2d\map\<地图号>\` |
| 对话文字 | `pal98_chs.msg` | `hd2d\glyphs.png` + `glyphs.tsv` |
| 对话框、血条 | 原版界面图 | `hd2d\ui\` |
| 开场/片头/片尾 | `1.AVI`–`6.AVI` | `hd2d\avi\<编号>\` |
| 过场动画 | `Rng.mkf` | `hd2d\rng\<段号>\` |
| 技能镜头动效 | 原版法术数据 | `hd2d\fx\skills.txt` |

场景号和地图号不是同一个数。日志里的 `[HD] map 12` 才是地图号。场景 6 用的是地图 2。

---

## 4. 仓库根目录对照

| 路径 | 对应什么 | 学习时怎么用 |
|---|---|---|
| `README.md` | 指向上游 SDLPAL 说明 | 看原项目入口 |
| `README-本机操作.md` | 本机短操作手册 | 日常运行、改图 |
| `README-学习手册.md` | 本文件 | 系统学习 |
| `docs\README.md` | SDLPAL 原说明：编译、运行、配置 | 看上游怎么编 |
| `docs\sdlpal.cfg.example` | 全部配置项注释 | 查某个设置 |
| `docs\AGENTS.md` | 仓库协作约定 | 改代码前提一下即可 |
| `pal98hd\` | 本高清项目自己的说明和工具 | 先读 `README.md`、`HANDOFF.md` |
| `pal98hd\tools\` | 拆包、解码、重绘、压缩脚本 | 见第 19 节 |
| `game\` | 本机原版数据 | 改文本、AVI、音乐 |
| `hd2d\` | 本机高清包 | 改高清图 |
| `play\` | 本机运行目录 | 双击 `sdlpal.exe` |
| `dump\` | 拆出来的原版块，需要时再生成 | 看原图 |
| `win32\` | Windows 工程、高清解码、资源包导入 | 编 Windows 版 |
| `shaders\gpu_hd\` | 高清层着色器 | 改合成、灯光、CRT、技能动效 |
| `shaders\gpu\` | 原版 GPU 路径着色器 | 原版画面 |
| `3rd\` | 子模块：SDL、dav1d、libwebp、libde265 等 | 编高清依赖 |
| `android\` `ios\` `macos\` `unix\` `harmonyos\` | 其他平台工程 | 本机 Windows 学习可先不碰 |
| `*.c` `*.h` | 引擎源码，在仓库根目录 | 见第 5 节 |
| `.gitmodules` | 子模块地址 | 克隆后要 `git submodule update --init --recursive` |
| `.gitignore` | 忽略编译产物和本机数据 | `game/` `hd2d/` `play/` `dump/` 不进 git |

`win32\deps\` 是 `build_deps.ps1` 的产物，也不进 git。

---

## 5. 引擎源码对照

引擎 `.c` 文件在仓库根目录。按职责记：

### 5.1 启动与主循环

| 文件 | 对应什么 |
|---|---|
| `main.c` | 程序入口、读配置、开窗口 |
| `game.c` | 新游戏、读档、主流程 |
| `play.c` | 场景里走路、调查、遇敌 |
| `global.c` / `global.h` | 全局状态、金手指开关 |
| `palcfg.c` | 读 `sdlpal.cfg` |
| `autoplay.c` | 无人值守：自动按键、截图、进战斗、退出 |
| `util.c` | 路径、日志、检查游戏文件是否齐全 |

### 5.2 原版资源

| 文件 | 对应什么 |
|---|---|
| `res.c` | 打开各个 MKF，加载当前场景资源 |
| `palcommon.c` | MKF 读写、RLE 精灵解码 |
| `yj1.c` | YJ_1 / YJ_2 解压 |
| `palette.c` | 调色板 |
| `map.c` | 地图布局和地块 |
| `scene.c` | 场景绘制、地图插帧 |
| `rngplay.c` | 过场动画 RNG |
| `ending.c` | 片尾 |
| `aviplay.c` | AVI 过场 |

### 5.3 战斗、菜单、文本

| 文件 | 对应什么 |
|---|---|
| `battle.c` / `fight.c` | 战斗流程和出招动画 |
| `script.c` | 事件脚本 |
| `text.c` | 对话、菜单文字 |
| `font.c` | 原版点阵字 |
| `ui.c` / `uigame.c` | 通用菜单、系统菜单、画面设置、金手指 |
| `itemmenu.c` / `magicmenu.c` | 道具、仙术菜单 |
| `uibattle.c` | 原版战斗菜单 |
| `uibattle_modern.c` | 现代战斗面板、现代对话框 |

### 5.4 画面

| 文件 | 对应什么 |
|---|---|
| `video.c` | 画面总入口、画布比例、截图 |
| `video_gpu.c` | GPU 绘制原版层 |
| `video_gpu_hd.inc` | 高清层：找图、叠图、灯光、界面层 |
| `video_gpu_hd_shaders.h` | 已编译进头文件的高清着色器 |
| `video_glsl.c` | 可选 OpenGL 着色器路径 |

### 5.5 声音

| 文件 | 对应什么 |
|---|---|
| `sound.c` | 音效 |
| `rixplay.cpp` | RIX 音乐 |
| `midi.c` | MIDI |
| `oggplay.c` / `mp3play.c` / `opusplay.c` | 外部音轨 |

### 5.6 Windows 专用

| 文件 | 对应什么 |
|---|---|
| `win32\sdlpal.sln` | Visual Studio 解决方案 |
| `win32\sdlpal.vcxproj` | 工程文件；看到高清库才定义 `PAL_HAS_HD_PACK` |
| `win32\build_deps.ps1` | 编 dav1d / libwebp / libde265，并生成 DXIL 着色器头 |
| `win32\hdmedia.cpp` | Windows 自带 WebP / AVIF / HEVC 解码 |
| `win32\hdinstall.cpp` | 导入 `.pal98pak` |
| `win32\x64\Release\sdlpal.exe` | 编译输出 |

学习引擎时，建议先读：

1. `video_gpu_hd.inc` 开头注释：高清层思路、指纹、地图按位置查找
2. `autoplay.c` 开头注释：自动测试开关
3. `uibattle_modern.c` 开头：现代界面何时打开
4. `win32\hdinstall.cpp` 开头：资源包目录结构

---

## 6. 原版 `game\` 对照

引擎启动时检查这些文件是否存在：`abc.mkf` `ball.mkf` `data.mkf` `f.mkf` `fbp.mkf` `fire.mkf` `gop.mkf` `map.mkf` `mgo.mkf` `pat.mkf` `rgm.mkf` `rng.mkf` `sss.mkf`，以及消息文件、音效、音乐。Windows 文件名大小写不敏感，本机是 `Abc.mkf` 这种写法。

### 6.1 图像和脚本 MKF

| 文件 | 内容 | 拆包模式 | 拆完目录 |
|---|---|---|---|
| `Mgo.mkf` | 场景人物、NPC、道具动画 | `z` 解压 | `dump\mgo` |
| `Abc.mkf` | 敌人 | `z` | `dump\abc` |
| `F.mkf` | 我方战斗形象 | `z` | `dump\f` |
| `Fire.mkf` | 法术特效 | `z` | `dump\fire` |
| `Fbp.mkf` | 战斗背景、菜单底图、插画 | `z` | `dump\fbp` |
| `Map.mkf` | 地图布局 | `z` | `dump\map` |
| `Rng.mkf` | 过场动画，块里还有子块 | `zsub` | `dump\rng` |
| `Gop.mkf` | 地图地块图集 | `raw` 原样 | `dump\gop` |
| `Rgm.mkf` | 头像 | `raw` | `dump\rgm` |
| `Ball.mkf` | 道具图标 | `raw` | `dump\ball` |
| `Data.mkf` | 界面小图、数字、图标 | `raw` | `dump\data` |
| `Pat.mkf` | 调色板 | `raw` | `dump\pat` |
| `Sss.mkf` | 脚本、场景、事件、对象表 | 文本工具会读它 | 一般不先拆图 |

MKF 是按块存放的资源包。一块常常是一整套动画，里面再分成多帧。  
原版图是 8 位调色板图，不能当普通 PNG 双击修改。

### 6.2 文本

| 文件 | 对应什么 | 能不能直接改 |
|---|---|---|
| `MSG_chs.txt` | 简体对话源文件，UTF-16，`编号:内容` | 改这个 |
| `WORD_chs.txt` | 简体菜单词源文件 | 改这个 |
| `MSG_cht.txt` / `WORD_cht.txt` | 繁体源文件 | 改繁体时用 |
| `pal98_chs.msg` | 引擎实际读取的简体消息 | 不要手改，改完源文件后重新生成 |
| `pal98_cht.msg` | 引擎实际读取的繁体消息 | 同上 |

`play\sdlpal.cfg` 里当前是 `MessageFileName=pal98_chs.msg`。

### 6.3 视频、音乐、音效

| 文件 | 对应什么 |
|---|---|
| `1.AVI` | 商标/开场相关视频 |
| `2.AVI` | 片头 |
| `3.AVI`–`5.AVI` | 其他过场视频 |
| `6.AVI` | 片尾 |
| `MUS.MKF` | RIX 音乐，当前配置 `Music=RIX` |
| `Musics\*.mid` | MIDI，改 `Music=MIDI` 后使用 |
| `ogg\100xx.ogg` | CD 音轨，当前配置 `CD=OGG` |
| `Sounds.mkf` | 音效 |

这套 98 数据没有 `voc.mkf`、`midi.mkf`、`word.dat`。引擎允许音效用 `sounds.mkf`、音乐用 `mus.mkf`，消息用 `pal98_chs.msg`。

### 6.4 其他目录

| 路径 | 对应什么 |
|---|---|
| `game\pic\` | 触屏虚拟按键图，桌面高清路径平时用不到 |
| `game\HomePage.PAL\` | 原版附带的网页/GIF 资料，引擎不读 |
| `game\sdlpal.cfg.default` | 另一份发行配置，当前运行不用它 |

---

## 7. 高清包 `hd2d\` 对照

当前这份是**发行压缩包**，不是无损母版。

| 位置 | 当前格式 | 对应什么 |
|---|---|---|
| `hd2d\.installed` | 文本 | 资源包版本 `b1598a72a2c8` |
| `hd2d\manifest.json` | JSON | 文件统计、过场/AVI 帧数 |
| `hd2d\<16位指纹>.webp` | WebP，约 6227 个 | 精灵、头像、道具、特效、战斗背景 |
| `hd2d\<指纹>_wide.webp` | WebP | 宽屏战斗背景或主菜单扩画 |
| `hd2d\glyphs.png` + `glyphs.tsv` | PNG + 表 | 对话用高清字，启动日志 3615 glyphs |
| `hd2d\glyphs_ui.png` + `glyphs_ui.tsv` | PNG + 表 | 界面用高清字 |
| `hd2d\map\0001` … | 223 张地图 | 每张地图一个 4 位目录 |
| `hd2d\map\0012\2_3.avif` | AVIF | 地图 12 的一块 512 像素高清图 |
| `hd2d\map\0012\2_3.a.png` | PNG | 这一块的透明度，有透明才有这个文件 |
| `hd2d\map\0012\g\2_3.webp` | WebP | 法线 + 深度，给打光和景深 |
| `hd2d\map\0012\lights.txt` | 文本 | 这张地图的灯光、窗光、景深 |
| `hd2d\ui\dialog_panel.png` | PNG | 现代对话框底板 |
| `hd2d\ui\panel9.png` | PNG | 国风面板九宫格 |
| `hd2d\ui\bar_groove.png` | PNG | 血条/真气条凹槽 |
| `hd2d\ui\bar_hp.png` / `bar_mp.png` | PNG | 体力、真气填充 |
| `hd2d\ui\face\<指纹>.png` | PNG | 补过头顶的对话头像 |
| `hd2d\fx\skills.txt` | 文本 | 每个法术的压暗、推镜、闪白、震屏 |
| `hd2d\rng\0000` … `0011` | JPG 帧 | 12 段过场高清帧 |
| `hd2d\rng\0006\plate.jpg` | JPG | 过场宽底板 |
| `hd2d\avi\2` `3` `4` `5` | JPG 帧 | AVI 高清帧 |

引擎读图顺序：

- 指纹图：先找 `.png`，没有再找 `.webp`
- 地图块：`.jpg`、`.png`、`.avif` 都认；有透明再读 `.a.png`
- 法线块：`.png` 或 `.webp`

所以改图时可以：

1. 把 `.webp` 转成同名 `.png`
2. 改 `.png`
3. 保持 16 位文件名不变

地图块同理：可以另存同名 `.png`。引擎会读到你放下的 PNG。

`glyphs.tsv` 每行是：

```text
字形键(十六进制)  x  y  宽  高
```

例如 `20 0 0 32 64` 表示空格在图集 `(0,0)`，大小 32×64 高清像素。对话字形按 4 倍，界面字形 `glyphs_ui` 格子更大。

`lights.txt` 坐标是**原版地图像素**。`day.` / `night.` 前缀表示白天/夜里。第一行若含「手调」，自动布光脚本不会覆盖。

`skills.txt` 一行一个法术，例如：

```text
magic 16 dim=0.55 zoom=0.07 lines=1.0 flash=0.55 shake=0.85 tint=0.28 color=0.75,0.85,1.0 hitstop=100
```

键的意思：`dim` 压暗、`zoom` 推镜、`lines` 速度线、`flash` 闪白、`shake` 震屏、`tint` 调色、`color` 元素色、`hitstop` 顿帧毫秒。行尾写「手调」的行，重新生成时会保留。

---

## 8. 运行目录 `play\`

| 文件 | 对应什么 |
|---|---|
| `sdlpal.exe` | 游戏程序 |
| `SDL3.dll` | 窗口、输入、GPU 运行库，必须和 exe 放一起 |
| `sdlpal.cfg` | 当前运行配置 |
| `sdlpal.log` | 启动日志 |
| `hd2d` | 目录联接，指向 `..\hd2d` |
| 存档 | 当前 `SavePath=./`，会写在 `play\` |
| `hd_settings.txt` | 局内画面设置，进过游戏并改过画面后才会出现 |
| `cheats.txt` | 金手指开关，用过金手指后才会出现 |

当前 `sdlpal.cfg`：

```text
KeepAspectRatio=1
FullScreen=0
LaunchSetting=0
EnableGPU=1
EnableAviPlay=1
WindowWidth=1280
WindowHeight=800
Music=RIX
CD=OGG
Language=chs
MessageFileName=pal98_chs.msg
GamePath=../game/
SavePath=./
LogFileName=sdlpal.log
LogLevel=3
```

`EnableGPU=1` 是高清前提。`GamePath=../game/` 让程序从 `play\` 去读上一级的 `game\`。

---

## 9. 建议学习顺序

按这个顺序看，比较容易把“文件、工具、画面”对上。

1. 双击 `play\sdlpal.exe`，确认高清能开，按 `Tab` 看原版。
2. 打开 `play\sdlpal.log`，对照第 7、8 节认日志。
3. 打开 `game\`，对照第 6 节认 MKF。
4. 打开 `hd2d\`，对照第 7 节认指纹图、地图目录、UI。
5. 改一句 `MSG_chs.txt`，重新生成 `.msg`，进游戏看对话。
6. 用 `SDLPAL_HD_DUMP` 导出当前画面指纹，找到一张人物高清图。
7. 把这张图转成 PNG，改一个明显颜色，重启看效果。
8. 进卧室，看日志 `[HD] map 12`，打开 `hd2d\map\0012\lights.txt` 改一盏灯。
9. 拆一次 `Mgo.mkf`，用 `sheet.py` 导出李逍遥场景图。
10. 再读 `video_gpu_hd.inc` 开头，把“指纹 / 地图位置 / 字形”三条查找规则对上刚才的操作。

---

## 10. 运行游戏

### 10.1 日常启动

1. 打开 `C:\Users\edwin\OneDrive\桌面\pal98-hd\play`
2. 确认有 `sdlpal.exe`、`SDL3.dll`、`sdlpal.cfg`
3. 确认 `play\hd2d\glyphs.png` 存在
4. 双击 `sdlpal.exe`

成功时 `play\sdlpal.log` 应有：

```text
[HD] scale 4, 6160 pictures in ./hd2d
[HD] 3615 glyphs
[HD] UI layer ready
```

### 10.2 用 PowerShell 启动

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd\play
.\sdlpal.exe
```

### 10.3 游戏里常用键

| 键 | 作用 |
|---|---|
| 方向键 | 走路、选菜单 |
| Enter / 空格 | 确认、对话下一句、调查 |
| Esc | 菜单、返回 |
| `Tab` | 高清 / 原版画面 |
| `C` | 复古 CRT 滤镜 |
| `Alt+Enter` | 全屏 / 窗口 |

装了高清包后，主菜单 → 系统 里还会出现「画面设置」和「金手指」。

画面设置包括：高清画面、复古滤镜、特效强度、远近虚化。  
金手指包括：无敌、一击必杀、怪物不追、经验三倍、穿墙，以及加钱、回满、百宝囊、学会仙术。

### 10.4 启动失败

1. 看 `play\sdlpal.log`
2. 检查 `game\` 是否有第 6 节那些 MKF 和 `pal98_chs.msg`
3. 窗口一闪就没了，改用 10.2 从 PowerShell 启动，把报错留下来
4. 没有 `[HD] scale 4`：检查 `play\hd2d` 是否还指向 `hd2d\`，以及 `EnableGPU=1`

如果目录联接丢了，重建：

```powershell
cmd /c mklink /J C:\Users\edwin\OneDrive\桌面\pal98-hd\play\hd2d C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d
```

---

## 11. 改设置

改之前先退出游戏。

### 11.1 改 `play\sdlpal.cfg`

用记事本打开：

`C:\Users\edwin\OneDrive\桌面\pal98-hd\play\sdlpal.cfg`

| 想改什么 | 改哪一行 | 例子 |
|---|---|---|
| 窗口大小 | `WindowWidth` / `WindowHeight` | `1280` / `800` |
| 全屏 | `FullScreen` | `0` 窗口，`1` 全屏 |
| 游戏数据目录 | `GamePath` | `../game/` |
| 存档目录 | `SavePath` | `./` |
| 简体文本 | `MessageFileName` | `pal98_chs.msg` |
| 繁体文本 | `MessageFileName` | `pal98_cht.msg` |
| 音乐 | `Music` | `RIX` 或 `MIDI` |
| CD 音轨 | `CD` | `OGG` |
| GPU 高清渲染 | `EnableGPU` | 高清必须 `1` |
| AVI 过场 | `EnableAviPlay` | `1` |
| 日志详细程度 | `LogLevel` | `3` 警告，数字越小越详细 |

完整选项见 `docs\sdlpal.cfg.example`。改完保存，重新打开游戏。

### 11.2 游戏里改画面

- `Tab`：高清 / 原版
- `C`：CRT 滤镜
- 系统 → 画面设置：特效强度、景深

这些会写到存档目录的 `hd_settings.txt`。要恢复默认，退出后删掉 `play\hd_settings.txt`。

### 11.3 用环境变量只影响这一次启动

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd\play

# 强制原版画面
$env:SDLPAL_HD_VIEW = "0"
.\sdlpal.exe

# 指定高清包并打开 4 倍
$env:SDLPAL_HD_SCALE = "4"
$env:SDLPAL_HD_ART = "C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d"
.\sdlpal.exe
```

关掉这个 PowerShell 窗口后，这些变量就没了。

其他常用变量：

| 变量 | 作用 |
|---|---|
| `SDLPAL_HD_SCALE=4` | 高清倍数 |
| `SDLPAL_HD_ART=目录` | 高清包路径 |
| `SDLPAL_HD_DUMP=目录` | 导出当前画面出现过的原图和指纹表 |
| `SDLPAL_HD_TINT=1` | 高清像素染成品红，确认有没有替换上 |
| `SDLPAL_HD_VIEW=0` | 启动即原版画面 |
| `SDLPAL_HD_LIGHT=night` | 强制夜景灯光 |
| `SDLPAL_CRT=1` | 默认开 CRT |
| `SDLPAL_FX=0/1/2` | 特效关 / 标准 / 强 |
| `SDLPAL_MODERN_UI=1` | 强制现代界面 |
| `SDLPAL_INTERP=0` | 关闭地图插帧 |
| `SDLPAL_ASPECT=16:9` | 强制画布比例，测试满屏用 |

当前 Windows 版如果自动找到 `hd2d`，会默认 4 倍高清，并打开现代界面。

---

## 12. 改文本

改之前先备份 `game\MSG_chs.txt`、`game\WORD_chs.txt`、`game\pal98_chs.msg`。

### 12.1 改一句对话

1. 用支持 UTF-16 的编辑器打开 `game\MSG_chs.txt`
2. 找到要改的编号，例如：

```text
1:李逍遥:
```

3. 只改冒号后面的内容，不要改编号
4. 保存

菜单词同样改 `game\WORD_chs.txt`。

### 12.2 重新生成引擎要读的 `.msg`

不要直接改 `pal98_chs.msg`。SDLPAL 按脚本里的连续对话段来读消息，必须用工具生成。

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
python pal98hd\tools\steam2msg.py game\MSG_chs.txt game\WORD_chs.txt game\Sss.mkf game\pal98_chs.msg
```

繁体把文件名换成 `cht`。

### 12.3 进游戏检查

1. 确认 `play\sdlpal.cfg` 是 `MessageFileName=pal98_chs.msg`
2. 启动游戏，走到改过的对话
3. 如果字变成方框，检查 `hd2d\glyphs.png` 是否还在；新加的字如果字形库没有，高清字会缺

如果以后要补字形，用 `make_glyphs.py`，见第 19 节。它需要本机有中文字体文件。

---

## 13. 改过场、音乐、音效

### 13.1 换 AVI

直接替换，文件名不要改：

- `game\1.AVI` 到 `game\6.AVI`

编码尽量接近原版。换完启动游戏看片头。  
如果还想保持高清视频帧，还要改 `hd2d\avi\<编号>\` 里对应帧；只换 AVI 时，没有高清帧就播原版视频。

### 13.2 换音乐

- 继续用 RIX：替换 `game\MUS.MKF`
- 改用 MIDI：替换 `game\Musics\` 里对应 `.mid`，并把 `Music=RIX` 改成 `Music=MIDI`
- CD 音轨：替换 `game\ogg\100xx.ogg`，保持 `CD=OGG`

### 13.3 换音效

替换 `game\Sounds.mkf`。这个文件也是 MKF，单条音效要按块替换，不能当普通 wav 直接改文件名。

---

## 14. 拆开原版 MKF，导出 PNG

这一步用来**查看**原版图，确认块号、帧号、调色板。  
本仓库能拆、能导出。没有现成的“改完 PNG 再封回 MKF”工具。

### 14.1 安装 Python 图像库

```powershell
python -m pip install pillow numpy
```

### 14.2 编译拆包工具

打开“x64 Native Tools Command Prompt for VS”，或先进入 VS 开发者环境：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
cl /nologo /O2 /I. pal98hd\tools\mkfdump.c yj1.c /Fe:pal98hd\tools\mkfdump.exe
```

`mkfdump` 三种模式：

| 模式 | 作用 | 输出 |
|---|---|---|
| `raw` | 每块原样拷出 | `目录\NNNN.bin` |
| `z` | 每块解压 | `目录\NNNN.bin` |
| `zsub` | 块里还有子 MKF，子块再解压 | `目录\NNNN\MMMM.bin` |

### 14.3 拆开全部图像 MKF

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
New-Item -ItemType Directory -Force dump | Out-Null

pal98hd\tools\mkfdump.exe z    game\Abc.mkf  dump\abc
pal98hd\tools\mkfdump.exe z    game\F.mkf    dump\f
pal98hd\tools\mkfdump.exe z    game\Fire.mkf dump\fire
pal98hd\tools\mkfdump.exe z    game\Fbp.mkf  dump\fbp
pal98hd\tools\mkfdump.exe z    game\Mgo.mkf  dump\mgo
pal98hd\tools\mkfdump.exe z    game\Map.mkf  dump\map
pal98hd\tools\mkfdump.exe raw  game\Gop.mkf  dump\gop
pal98hd\tools\mkfdump.exe raw  game\Rgm.mkf  dump\rgm
pal98hd\tools\mkfdump.exe raw  game\Ball.mkf dump\ball
pal98hd\tools\mkfdump.exe raw  game\Data.mkf dump\data
pal98hd\tools\mkfdump.exe raw  game\Pat.mkf  dump\pat
pal98hd\tools\mkfdump.exe zsub game\Rng.mkf  dump\rng
```

例如李逍遥场景行走图在 `dump\mgo\0002.bin` 这一类按块号命名的文件里。

### 14.4 导出联系表

`sheet.py` 从当前目录读 `dump\`，所以要在仓库根目录运行：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
python pal98hd\tools\sheet.py mgo 2 dump\mgo_2.png 0 3
python pal98hd\tools\sheet.py rgm 1,2,3,4 dump\rgm_heads.png 0 3
python pal98hd\tools\sheet.py fbp 12 dump\fbp_12.png 0 2
python pal98hd\tools\sheet.py abc 1 dump\abc_1.png 0 3
python pal98hd\tools\sheet.py f 0 dump\f_0.png 0 3
```

参数依次是：类别、块号、输出 PNG、调色板号、放大倍数。

### 14.5 导出单张原版 PNG

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
python -c @"
import os, sys
sys.path.insert(0, r'pal98hd\tools')
from palfmt import read_palettes, sprite_frames, rle_decode, to_rgba
from PIL import Image
import numpy as np

cat, idx = 'mgo', 2
pal,_ = read_palettes(open(r'dump\pat\0000.bin','rb').read())
buf = open(rf'dump\{cat}\{idx:04d}.bin','rb').read()
os.makedirs(r'dump\png', exist_ok=True)
if cat == 'fbp':
    img = to_rgba(np.frombuffer(buf, np.uint8).astype(np.int16).reshape(200,320), pal)
    Image.fromarray(img).save(rf'dump\png\{cat}_{idx:04d}.png')
else:
    frames = [buf] if cat in ('rgm','ball') else sprite_frames(buf)
    for i, fr in enumerate(frames or []):
        d = rle_decode(fr)
        if d is None: continue
        Image.fromarray(to_rgba(d, pal)).save(rf'dump\png\{cat}_{idx:04d}_{i:02d}.png')
print('done')
"@
```

把 `cat` 和 `idx` 换成要看的类别和块号。

### 14.6 把过场 RNG 解成 PNG

先完成 14.3，保证有 `dump\rng` 和 `dump\pat`。`rng_decode.py` 默认从**当前目录**读 `dump\rng`、`dump\pat`，所以在仓库根目录运行：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
python pal98hd\tools\rng_decode.py
```

输出在 `dump\rng_png\<段号>\<帧号>.png`。只解第 1 段：

```powershell
python pal98hd\tools\rng_decode.py --seg 1
```

### 14.7 统计原版素材数量

拆完 `dump\` 后：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
python pal98hd\tools\denominator.py dump dump\denominator.md
```

它会统计每类多少块、多少帧。

---

## 15. 改高清贴图

这是改画面的推荐做法。

### 15.1 先备份

改哪张，先复制哪张。例如：

```powershell
Copy-Item C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d\0084db6edcb0cca5.webp C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d\0084db6edcb0cca5.webp.bak
```

### 15.2 找出“游戏里这张图”对应哪个指纹

1. 建导出目录并启动游戏，把要改的画面走一遍：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd\play
New-Item -ItemType Directory -Force ..\dump\hddump | Out-Null
$env:SDLPAL_HD_SCALE = "4"
$env:SDLPAL_HD_ART = "C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d"
$env:SDLPAL_HD_DUMP = "C:\Users\edwin\OneDrive\桌面\pal98-hd\dump\hddump"
.\sdlpal.exe
```

2. 退出后打开 `dump\hddump\index.tsv`
3. 每行有指纹、类型、宽高、调色板、场景号
4. 用指纹到 `hd2d\` 找同名文件，例如 `0084db6edcb0cca5.webp`
5. 还不确定时，可加 `$env:SDLPAL_HD_TINT = "1"`，高清像素会发品红

### 15.3 把 WebP 转成可编辑的 PNG

当前包里人物图是 `.webp`。先转成同名 PNG：

```powershell
python -c "from PIL import Image; Image.open(r'C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d\0084db6edcb0cca5.webp').save(r'C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d\0084db6edcb0cca5.png')"
```

引擎会先读 `.png`。改完保留这个 PNG 即可。

### 15.4 修改并放回

1. 用 Photoshop / Krita / Photopea 打开这个 PNG
2. 保持透明背景
3. 尺寸尽量保持原高清图大小，通常是原版的 4 倍
4. 保存为 PNG，16 位文件名不要改
5. 重启 `play\sdlpal.exe`，走到用到这张图的地方检查

同一套动画有多帧，通常对应多个指纹。只改一帧，走路时可能一帧高清、一帧旧图。要改整套，先把这套动作都走一遍，把导出的指纹都找出来。

### 15.5 改完原版 MKF 之后

高清图按原版图像内容查找。如果以后重封了 `Mgo.mkf` 并改了某帧像素，旧指纹会对不上。那时要重新导出指纹，再给新指纹做一张高清图。

---

## 16. 改地图、灯光、界面、字形、过场、技能

### 16.1 改一张地图

1. 进这张地图，看 `play\sdlpal.log` 里的 `[HD] map 12`
2. 打开 `hd2d\map\0012\`
3. 当前颜色块是 `列_行.avif`，透明块另有 `列_行.a.png`
4. 先把要改的 AVIF 转成 PNG，或直接做一张同名 PNG 盖上去
5. 如果改了透明区域，一起改 `.a.png`
6. 重启游戏，进这张地图检查接缝

地图按位置贴。不要只改 `Gop.mkf` 里某一小块地砖来做高清替换。

卧室是地图 12，目录是 `hd2d\map\0012\`。场景号要另查，不能直接拿场景号当目录名。

### 16.2 改地图灯光

1. 打开 `hd2d\map\0012\lights.txt`
2. 先读注释，确认坐标是原版地图像素
3. 改 `day.light` / `night.light` 的位置、半径、颜色
4. 保存后重启，进卧室看白天和夜里

常用行：

| 行 | 意思 |
|---|---|
| `ambient r g b` | 环境光颜色 |
| `key x y z 强度` | 主光方向和强度 |
| `light x y 半径 高度 r g b 闪烁` | 点光源 |
| `dof 强度` | 景深 |
| `bloom 强度` | 辉光 |
| `shaft ...` | 窗光柱 |
| `patch ...` | 地上窗格光斑 |
| `rays ...` | 户外斜向光束 |

没有法线/深度图时，这张地图的打光会整体关掉。

### 16.3 改对话框和血条

直接替换这些 PNG，文件名不要改：

- `hd2d\ui\dialog_panel.png`
- `hd2d\ui\panel9.png`
- `hd2d\ui\bar_groove.png`
- `hd2d\ui\bar_hp.png`
- `hd2d\ui\bar_mp.png`

对话大头像在 `hd2d\ui\face\`。要改某个人，先用第 15.2 节导出头像指纹，再找 `ui\face\<指纹>.png`。

### 16.4 改字形

对话字看 `hd2d\glyphs.png`，位置表是 `glyphs.tsv`。  
界面字看 `hd2d\glyphs_ui.png` 和 `glyphs_ui.tsv`。

只改某一个字的样子，可以在图集对应格子里重画，但不要改 `tsv` 里的坐标，否则引擎会取错格子。  
如果改了对话内容、出现新字，应重新生成字形库：

```powershell
python pal98hd\tools\make_glyphs.py C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d C:\Users\edwin\OneDrive\桌面\pal98-hd\game\pal98_chs.msg --scale 4 --font C:\Windows\Fonts\simsun.ttc
```

先确认该字体文件存在。生成前备份原来的 `glyphs.png` 和 `glyphs.tsv`。

### 16.5 改过场高清帧

1. 确认段号，目录是 `hd2d\rng\0001` 这种 4 位段号
2. 帧文件是 `0000.jpg`、`0001.jpg` …
3. 替换同名 JPG，尺寸保持和原高清帧一致
4. 有 `plate.jpg` 的段，宽屏时还会用到底板

原版过场仍来自 `Rng.mkf`。高清帧按段号和帧号对齐。

### 16.6 改 AVI 高清帧

`hd2d\avi\2` 对应 `2.AVI`，以此类推。替换同名 JPG 帧。  
当前包的 `manifest.json` 记录了各段帧数。

### 16.7 改技能动效

1. 打开 `hd2d\fx\skills.txt`
2. 找到法术号，例如斩龙诀是 `magic 16`
3. 改 `dim` `zoom` `lines` `flash` `shake` `hitstop`
4. 若希望以后重新生成时保留，在行尾加上「手调」
5. 保存后进战斗放这招检查

系统菜单里的「特效强度」为关时，这些动效全部不生效。

---

## 17. 编译引擎

改了 `.c` / `.h` / 着色器之后：

1. 打开 `win32\sdlpal.sln`，用 Visual Studio 2026
2. 顶部选 `Release` + `x64`
3. 生成解决方案
4. 把新文件拷到运行目录：

```powershell
Copy-Item -Force C:\Users\edwin\OneDrive\桌面\pal98-hd\win32\x64\Release\sdlpal.exe C:\Users\edwin\OneDrive\桌面\pal98-hd\play\sdlpal.exe
Copy-Item -Force C:\Users\edwin\OneDrive\桌面\pal98-hd\win32\x64\Release\SDL3.dll C:\Users\edwin\OneDrive\桌面\pal98-hd\play\SDL3.dll
```

5. 再按第 10 节启动

如果改过高清解码库或 `shaders\gpu_hd`，先重跑依赖。中文 Windows 的 PowerShell 5.1 可能读不好无 BOM 的 UTF-8 脚本，可用 PowerShell 7，或先把脚本存成带 BOM 的 UTF-8：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
powershell -File win32\build_deps.ps1 -Configuration Release
```

没有跑过 `build_deps.ps1` 时，编出来的程序没有高清包支持。

改 `.frag` 着色器后，正式流程是先跑 `shaders\gpu_hd\compile_hd_shaders.sh` 生成 SPIR-V / MSL / HLSL，再在 Windows 上跑 `build_deps.ps1` 生成 DXIL。这个编译脚本需要 `glslangValidator` 和 `spirv-cross`。

---

## 18. 封包

分两种，不要混。

### 18.1 本机继续编辑：不用封包

自己玩、自己改时保持现在这样：

- 程序在 `play\`
- 原版数据在 `game\`
- 高清图在 `hd2d\`

改完文件，重启 `play\sdlpal.exe`。

### 18.2 打 `.pal98pak`

Windows 版能导入的包是**不压缩 zip**，里面必须有：

```text
pal98pak.json
game\...
hd2d_pack\...
```

`pal98pak.json` 至少要有版本号：

```json
{"version":"local-20261225"}
```

每次改了资源都换一个新 `version`，否则程序可能认为已经装过。

步骤：

1. 准备空目录 `out\pakstage`
2. 把 `game\` 复制进去，目录名仍叫 `game`
3. 把高清包复制进去，目录名必须叫 `hd2d_pack`
4. 写入 `pal98pak.json`
5. 用“存储、不压缩”打成 zip，再改后缀为 `.pal98pak`

```powershell
$root = "C:\Users\edwin\OneDrive\桌面\pal98-hd"
$stage = "$root\out\pakstage"
$out = "$root\out\仙剑98高清资源包.pal98pak"

Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $stage, "$root\out" | Out-Null

Copy-Item -Recurse "$root\game" "$stage\game"
Copy-Item -Recurse "$root\hd2d" "$stage\hd2d_pack"

'{"version":"local-20261225"}' | Set-Content -Encoding utf8 "$stage\pal98pak.json"

if (Test-Path $out) { Remove-Item $out }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($stage, $out, 'NoCompression', $false)
Write-Host "packed $out"
```

导入：

1. 把 `.pal98pak` 放到某个 `sdlpal.exe` 旁边，或直接拖到 exe 上
2. 启动游戏，按提示导入
3. 导入后程序目录会出现 `game\`、`hd2d\`、`save\`

本机现在的 `play\` 已经用 `GamePath` 指向 `game\`，属于“已有游戏目录”的用法，平时不必导入。

### 18.3 发行压缩流程

原项目还有两步：

1. `pack_compress.py`：母版 PNG 转 JPEG / 缩小法线图
2. `build_release.py`：生成 `hd2d_pack`、WebP、AVIF、`frames.mp4`、`manifest.json`

它们默认读写 `pal98hd\pack\hd2d`，并且需要额外编码器。本机当前 `hd2d\` 已经是发行结果。只改 Windows 本机画面时，先用 18.2。

---

## 19. 工具总表

下面按“学习时先用 / 查看核对 / 生产重绘 / 发行打包”分开。  
每个工具都写了用途。真正运行前，先看第 20 节的路径说明。

### 19.1 本机学习先用这些

| 工具 | 用途 | 本机怎么用 |
|---|---|---|
| `mkfdump.c` | 把 MKF 拆成块 | 先编译成 `mkfdump.exe`，见 14.2 |
| `dump_all.sh` | 一次拆完全部图像 MKF | 原脚本是 bash，默认读 `game/PAL/PAL98`。Windows 用 14.3 的 PowerShell |
| `palfmt.py` | 解码调色板、RLE、精灵帧 | 被其他脚本引用，也可自己写几行调用 |
| `sheet.py` | 把若干块画成联系表 | 在仓库根目录运行，见 14.4 |
| `steam2msg.py` | 把 MSG/WORD 转成 `.msg` | 见 12.2 |
| `denominator.py` | 统计拆包后的素材数量 | 见 14.7 |
| `palmap.py` | 按地图数据把地块拼成整图 | 默认读 `pal98hd\dump` |
| `rng_decode.py` | 把 RNG 差分帧解成 320×200 PNG | 默认读 dump 下的 `rng` 和 `pat` |
| `make_glyphs.py` | 按消息文件生成高清字形图集 | 见 16.4 |
| `map_preview.py` | 把一张高清地图拼成缩小预览 | 默认读 `pal98hd\pack\hd2d\map`，当前包还是 AVIF，要先改路径或先转 PNG |
| `fx_skills.py` | 按原版法术数据生成 `skills.txt` | 默认读 `pal98hd\game\PAL\PAL98`，当前 `skills.txt` 已在 `hd2d\fx\` |
| `build.sh` | macOS 编译 | Windows 不用 |
| `run.sh` | 无人值守跑一次游戏 | bash 脚本，Windows 直接设环境变量运行 `play\sdlpal.exe` |
| `ui_shots.sh` | 自动拍一组界面截图 | 同上，Windows 用 `autoplay.c` 的环境变量 |

### 19.2 查看、核对、修图辅助

这些不负责“从零画出高清包”，用来检查已经画好的图。

| 工具 | 用途 |
|---|---|
| `pair_sheet.py` | 每一帧「原版放大 \| 高清」并排 |
| `lxy_sheet.py` | 李逍遥各套动作总览 |
| `map_overview.py` | 全部高清地图缩略总览 |
| `map_tilecheck.py` | 按引擎逻辑检查地图上实际画出的是高清还是原版 |
| `scan_strays.py` | 扫描地图上孤立碎块 |
| `stray_sheet.py` | 把碎块扫描结果做成核对图 |
| `seam_find.py` | 找地图直线接缝 |
| `window_sheet.py` | 室内窗户候选核对图 |
| `lamp_sheet.py` | 夜景灯光标注图，带坐标网格 |
| `rng_flicker.py` | 检查过场高清帧有没有新增闪烁 |
| `opening_compare.py` | 开场新视频和原版上下对照 |
| `own_ratio.py` | 看某块地图区域后来有没有被整体替换 |
| `drop_strays.py` | 去掉精灵帧边缘漏进来的碎块 |

### 19.3 界面素材生成

这些多数是程序画图，不一定要 AI。

| 工具 | 用途 | 输出 |
|---|---|---|
| `make_dialog_ui.py` | 做对话框底板 | `ui\dialog_panel.png` |
| `make_panel9.py` | 从对话框取料拼九宫格 | `ui\panel9.png` |
| `make_bars.py` | 画血条凹槽和填充 | `ui\bar_*.png` |
| `make_cursor.py` | 画国风菜单光标 | 光标图 |
| `make_ink_digits.py` | 画墨色数字 | 数字高清图 |
| `make_icon.py` | 做 App 图标 | 图标 PNG |
| `ui_icons.py` | 现代战斗指令图标 | 需要先有 AI 图 |

### 19.4 高清生产管线

这些是原项目用来“从原版图生产高清包”的脚本。很多要先有 `dump\`，并且默认读写 `pack\hd2d`。带 AI 的还要图像接口。

| 工具 | 用途 |
|---|---|
| `imgapi.py` | 调用图像编辑接口，读环境变量 `IMG_URL` / `IMG_KEY` |
| `align.py` | 把 AI 图对齐回原版几何 |
| `keymatte.py` | 色键抠图，处理品红/绿边 |
| `repaint_sprites.py` | 精灵/头像成套重绘，按指纹写入高清包 |
| `repaint_fbp.py` | 战斗背景、插画整幅重绘 |
| `repaint_map.py` | 小地图区域整景重绘 |
| `repaint_bigmap.py` | 大地图分块重绘 |
| `repaint_body.py` | 带细鞭/剑光的敌人，身体和细线分开处理 |
| `repaint_whip.py` | 早期细线试验脚本 |
| `produce_map.py` | 一张地图的全流程：规划、重绘、默认灯光 |
| `batch.py` | 按类别批量调用重绘 |
| `batch_maps.py` | 多张地图并行生产 |
| `battle_prompts.py` | 我方战斗形象的逐帧提示词 |
| `run_f3.sh` / `run_f3_all.py` | 按套重画我方战斗形象 |
| `run_ball.py` | 重画道具图标 |
| `run_fire.py` / `run_fire2.py` / `run_fire3.py` | 法术特效三轮重画 |
| `run_qfix.py` / `run_qfix2.py` / `run_qfix3.py` | 场景 Q 版人物修帧 |
| `run_lxy.py` | 李逍遥各动作套统一形象 |
| `reprocess_sprites.py` | 用已有 AI 原图按新规则重出精灵，不再次调用 AI |
| `reprocess_f3.py` | 我方战斗形象按新规则重出 |
| `outpaint_faces.py` | 对话头像补头顶 |
| `outpaint_fbp.py` | 战斗背景向四周扩成宽图 |
| `title_wide.py` | 主菜单首图整幅重画成宽图 |
| `seam_wide.py` | 宽图接缝合成和局部补画 |
| `fix_art_text.py` | 把插画上 AI 写错的题诗换回原版笔画 |
| `gbuffer.py` | 给地图估深度和法线 |
| `gbuffer_patch.py` | 给后来补画的区域补法线深度 |
| `auto_lights.py` | 按地图内容自动写 `lights.txt` |
| `smooth_fx.py` | 退回原版的特效改用平滑放大 |
| `proc_swords.py` | 剑雨特效程序化高清 |
| `proc_vswords.py` | 万剑诀程序化高清 |
| `proc_drop.py` | 下落类特效：AI 物体 + 程序阴影 |
| `rng_sr.py` | 过场超分 |
| `rng_plates.py` | 镜头不动的过场做宽底板 |
| `rng_fig.py` | 从过场帧里抽人物姿势 |
| `rng_bg_repaint.py` | 过场固定背景重画，再叠回动态部分 |
| `avi_hd.py` | AVI 过场按同样思路高清化 |
| `opening_keyframe.py` | 按原版开场构图生成视频首帧 |

### 19.5 后期修补

这些是高清包已经铺开之后的修补工具。

| 工具 | 用途 |
|---|---|
| `fix_dark.py` | 把被校色压暗的帧拉回亮度 |
| `fix_black.py` | 修地图上错误的纯黑块 |
| `fix_hairline.py` | 抹掉整幅图上下沿细线 |
| `fix_map_patch.py` | 地图局部按颜色重画小物件 |
| `fix_map_sprite.py` | 地图上画坏的小物件单独重画再贴回 |
| `fill_holes.py` | 补画露出原版像素或纯黑的地方 |
| `fill_cleanup.py` | 给补画收尾生成蒙版 |
| `fill_harmonize.py` | 统一补画区大色调 |
| `fill_quilt.py` | 用附近清晰纹理拼补接缝 |
| `despeckle.py` | 收掉补画后剩下的零星点 |
| `destreak.py` | 去掉地图边缘拉丝 |
| `realign_fbp.py` | 战斗背景去掉局部光流后重对齐 |
| `realign_flow_regions.py` | 地图区域去掉局部光流后重对齐 |
| `realign_all_maps.py` | 全部地图按新对齐重跑 |
| `apply_blackband.py` | 地图补边带里原版为空的地方填黑 |
| `qfix_final.py` | Q 版人物修帧收尾，决定哪些退回原版 |

### 19.6 发行工具

| 工具 | 用途 |
|---|---|
| `pack_compress.py` | 母版地图块转 JPEG，法线图缩小 |
| `build_release.py` | 生成发行用 `hd2d_pack`、清单、视频帧包 |

### 19.7 引擎自带、不算 `pal98hd\tools` 的工具

| 工具 | 用途 |
|---|---|
| `win32\build_deps.ps1` | 编 Windows 高清依赖 |
| `shaders\gpu_hd\compile_hd_shaders.sh` | 编译高清着色器 |
| `shaders\gpu\compile_shaders.sh` | 编译原版 GPU 着色器 |
| `autoplay.c` | 编进 `sdlpal.exe` 的无人值守功能 |

---

## 20. 工具路径要注意

这是学习时最容易踩的一点。

原项目根目录是 `~/pal98-hd`，结构大致是：

```text
tools/          脚本
dump/           拆包结果
pack/hd2d/      高清母版
game/PAL/PAL98/ 原版数据
work/           每次重绘的中间结果
```

这个仓库把脚本快照放在了 `pal98hd\tools\`。很多脚本写的是：

```python
ROOT = 脚本上一级目录
```

所以它们眼里的根目录是 `pal98hd\`，会去找：

- `pal98hd\dump`
- `pal98hd\pack\hd2d`
- `pal98hd\game\PAL\PAL98`
- `pal98hd\tools\...`

而你现在实际可编辑的数据在：

- `C:\Users\edwin\OneDrive\桌面\pal98-hd\game`
- `C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d`
- 拆包后是 `C:\Users\edwin\OneDrive\桌面\pal98-hd\dump`

因此：

1. **改现成高清图、改文本、运行游戏**：直接用本手册第 10–16 节，不必先跑生产脚本。
2. **`sheet.py`、`steam2msg.py`**：按本手册给出的命令，在仓库根目录运行。
3. **生产脚本**：先读脚本开头的路径。如果它写死了 `pack/hd2d`，就要么把数据放到它期望的位置，要么改脚本参数。`repaint_sprites.py` 这类工具把高清包目录作为命令行参数，比较容易改指向 `hd2d`。
4. **当前 `hd2d` 是发行格式**：很多预览脚本只认母版 `.png` 地图块。要预览或修补，先把 AVIF 转成 PNG，或改脚本让它也读 `.avif`。
5. **AI 脚本**需要你自己准备 `IMG_URL` 和 `IMG_KEY`。仓库里没有可用密钥。

如果只是学习“原版图怎么变成高清图”，建议先做这三件事：

1. 拆 `Mgo.mkf`，导出 `mgo 2` 的联系表
2. 用 `SDLPAL_HD_DUMP` 找出这些帧的指纹
3. 打开对应 `.webp`，对照原版帧看 4 倍图是怎么替换上去的

---

## 21. 自动测试环境变量

这些由 `autoplay.c` 读取，不设就完全不起作用。适合学习时自动截图、自动进战斗。

| 变量 | 作用 |
|---|---|
| `SDLPAL_AUTO_SLOT=0` | 跳过片头，直接新游戏；其他数字是读档 |
| `SDLPAL_AUTO_KEYS=search@500,0,58000` | 在时间窗内反复按确认，用来翻对话 |
| `SDLPAL_AUTO_SHOTS=8000:a.bmp` | 到点截图 |
| `SDLPAL_AUTO_BATTLE=60000:13:12` | 到点进入敌人队伍 13、背景 12 的战斗 |
| `SDLPAL_AUTO_SCENE=59000:2:1100:150` | 到点切到场景 2 的坐标 |
| `SDLPAL_AUTO_QUIT=10000` | 到点退出 |
| `SDLPAL_AUTO_ITEMS=99:5` | 进自动战斗前放入物品 |
| `SDLPAL_AUTO_MAGIC=法术对象号` | 进战斗前教会法术并开自动战斗 |
| `SDLPAL_AUTO_RNG=毫秒:段号` | 到点播过场 |
| `SDLPAL_AUTO_AVI=毫秒:2.avi` | 到点播 AVI |

Windows 示例：启动后 10 秒自动退出。

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd\play
$env:SDLPAL_AUTO_QUIT = "10000"
.\sdlpal.exe
```

时间从进入主游戏后开始算。

---

## 22. 不要做的事

- 不要把 `game\`、`hd2d\` 提交到 git
- 不要只改 `pal98_chs.msg` 却不改 `MSG_chs.txt`，下次重生成会被覆盖
- 不要改高清文件名里的 16 位指纹
- 不要把 `SDL3.dll` 和 `sdlpal.exe` 拆开放
- 不要用别人成品里的 `sdlpal.exe` 覆盖本仓库编出来的程序，除非你明确要跑那一版
- 不要把地图高清理解成“替换 `Gop.mkf` 里的一块地砖”
- 不要在没备份时直接覆盖 `hd2d\` 里的图
- 生产脚本会写 `pack\hd2d` 或你传入的包目录，跑之前先确认它写的是哪一份

---

## 附录 A. 一次完整的“认图并改一张高清人物”

1. 启动游戏，进入有李逍遥的场景。
2. 退出，按 15.2 用 `SDLPAL_HD_DUMP` 再走一遍同样画面。
3. 打开 `dump\hddump\index.tsv`，找场景里出现的精灵指纹。
4. 到 `hd2d\` 打开对应 `.webp`。
5. 按 15.3 转成 `.png`。
6. 备份 PNG。
7. 改一个明显但不破坏轮廓的地方，例如衣服颜色。
8. 保存，文件名保持指纹。
9. 重启游戏，走到同一场景检查。
10. 按 `Tab` 切回原版，确认原版 MKF 没有被改掉。

## 附录 B. 一次完整的“改一句对话”

1. 备份 `MSG_chs.txt` 和 `pal98_chs.msg`。
2. 打开 `MSG_chs.txt`，改一句冒号后的文字。
3. 运行 12.2 的 `steam2msg.py`。
4. 启动游戏，走到这句对话。
5. 若缺字，再按 16.4 检查字形库。

## 附录 C. 日志里常见的高清行

| 日志 | 意思 |
|---|---|
| `[WS] canvas 320x200` | 当前画布比例 |
| `[HD] scale 4, 6160 pictures in ./hd2d` | 高清已开，登记了 6160 张指纹图 |
| `[HD] 3615 glyphs` | 对话字形已加载 |
| `[HD] UI layer ready` | 高清界面层可用 |
| `[HD] map 12: ...` | 当前地图号是 12，后面还有高清块数和灯光信息 |
| `[HD] settings loaded: hd=...` | 读到了上次的画面设置 |

## 附录 D. 相关文档

| 文件 | 看什么 |
|---|---|
| `README-本机操作.md` | 更短的日常操作步骤 |
| `pal98hd\README.md` | 高清项目简介 |
| `pal98hd\HANDOFF.md` | 开发过程、坑、验证记录 |
| `docs\README.md` | 上游 SDLPAL 编译和运行 |
| `docs\sdlpal.cfg.example` | 全部配置项 |
| `video_gpu_hd.inc` 开头 | 高清层设计 |
| `autoplay.c` 开头 | 自动测试开关 |
