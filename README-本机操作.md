# 本机操作手册（Windows）

这份说明对应当前这台电脑上的仓库：

`C:\Users\edwin\OneDrive\桌面\pal98-hd`

按下面的步骤做，就可以运行游戏、改设置、改贴图/文本/音乐，再重新打包。  
`game/`、`hd2d/`、`play/`、`dump/` 都是本机目录，已经写进 `.gitignore`，不要提交进 git。

系统学习仓库结构、每个工具和修改方法，见 `README-学习手册.md`。

---

## 0. 先认目录

| 路径 | 作用 | 你平时改什么 |
|---|---|---|
| `play\sdlpal.exe` | 本仓库编出来的游戏程序 | 双击运行 |
| `play\SDL3.dll` | 运行库，必须和 exe 放一起 | 不要改 |
| `play\sdlpal.cfg` | 窗口、路径、语言、GPU 等设置 | 改设置先改这个 |
| `play\sdlpal.log` | 启动日志 | 出问题先看这个 |
| `game\` | 原版 98 游戏数据 | 改文本、AVI、音乐、原版 MKF |
| `hd2d\` | 高清贴图包 | 改高清人物、地图、界面 |
| `play\hd2d` | 指向 `hd2d\` 的目录联接 | 让双击 `play\sdlpal.exe` 时能找到高清包 |
| `dump\` | 从 MKF 拆出来的原图 | 查看、导出 PNG |
| `pal98hd\tools\` | 拆包、转文本、出联系表的脚本 | 改资源时用 |
| `win32\sdlpal.sln` | Visual Studio 工程 | 改引擎代码后重新编译 |
| `docs\sdlpal.cfg.example` | 全部配置项说明 | 查某个设置的含义 |

当前 `play\sdlpal.cfg` 已经指向：

- 游戏数据：`GamePath=../game/`
- 存档和日志：`SavePath=./`（也就是 `play\`）

---

## 1. 运行游戏

### 1.1 日常启动

1. 打开文件夹 `C:\Users\edwin\OneDrive\桌面\pal98-hd\play`
2. 确认这 3 个文件都在：`sdlpal.exe`、`SDL3.dll`、`sdlpal.cfg`
3. 双击 `sdlpal.exe`

现在已经接上 `hd2d` 高清包。启动成功时，`play\sdlpal.log` 里应有 `[HD] scale 4`。游戏里按 `Tab` 可在高清和原版画面之间切换。

### 1.2 用 PowerShell 启动

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd\play
.\sdlpal.exe
```

### 1.3 启动失败时看哪里

1. 打开 `play\sdlpal.log`
2. 如果提示缺文件，检查 `game\` 里是否有这些文件：  
   `Abc.mkf` `Map.mkf` `Mgo.mkf` `Sss.mkf` `Rgm.mkf` `Fbp.mkf` `Fire.mkf` `Gop.mkf` `Pat.mkf` `Ball.mkf` `Data.mkf` `F.mkf` `Rng.mkf` `Sounds.mkf` `MUS.MKF` `pal98_chs.msg`
3. 如果窗口一闪就没了，用第 1.2 步从 PowerShell 启动，把报错留下来

### 1.4 重新编译引擎后再运行

改了 `.c` / `.h` / 着色器之后：

1. 打开 `win32\sdlpal.sln`（用 Visual Studio 2026）
2. 顶部选 `Release` + `x64`
3. 生成解决方案
4. 把新文件拷到运行目录：

```powershell
Copy-Item -Force C:\Users\edwin\OneDrive\桌面\pal98-hd\win32\x64\Release\sdlpal.exe C:\Users\edwin\OneDrive\桌面\pal98-hd\play\sdlpal.exe
Copy-Item -Force C:\Users\edwin\OneDrive\桌面\pal98-hd\win32\x64\Release\SDL3.dll C:\Users\edwin\OneDrive\桌面\pal98-hd\play\SDL3.dll
```

5. 再按 1.1 启动

如果改过高清解码库或 `shaders\gpu_hd`，先重跑依赖（中文 Windows 上请用 PowerShell 7，或先把脚本存成带 BOM 的 UTF-8）：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
powershell -File win32\build_deps.ps1 -Configuration Release
```

---

## 2. 改设置

设置分三层，改之前先退出游戏。

### 2.1 改窗口、路径、音乐、语言：编辑 `play\sdlpal.cfg`

用记事本打开：

`C:\Users\edwin\OneDrive\桌面\pal98-hd\play\sdlpal.cfg`

常用项：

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

改完保存，重新打开 `sdlpal.exe`。

完整选项见 `docs\sdlpal.cfg.example`。

### 2.2 游戏里改画面

进入游戏后：

- `Tab`：高清 / 原版画面切换（要先有 `hd2d`）
- `C`：复古 CRT 滤镜
- `Alt+Enter`：全屏 / 窗口
- 主菜单 → 系统：音量等原版设置

画面开关会写到存档目录的 `hd_settings.txt`。要恢复默认，退出游戏后删掉 `play\hd_settings.txt`。

### 2.3 用环境变量临时改一次启动

这些只影响这一次启动，不改 `sdlpal.cfg`：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd\play

# 强制原版画面
$env:SDLPAL_HD_VIEW = "0"
.\sdlpal.exe

# 指定高清包目录，并打开 4 倍高清
$env:SDLPAL_HD_SCALE = "4"
$env:SDLPAL_HD_ART = "C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d"
.\sdlpal.exe
```

用完关掉这个 PowerShell 窗口，环境变量就没了。

---

## 3. 改文本、音乐、过场

改之前先备份整个 `game\`。

### 3.1 改对话和菜单词

98 版真正给人改的源文件是 UTF-16 文本：

- 对话：`game\MSG_chs.txt`（繁体是 `MSG_cht.txt`）
- 菜单词：`game\WORD_chs.txt`（繁体是 `WORD_cht.txt`）

格式是 `编号:内容`。例如：

```text
1:李逍遥:
```

**不要直接改** `game\pal98_chs.msg`。引擎读的是 `.msg`，但 `.msg` 必须按脚本里的连续对话段生成。改完 `MSG_*.txt` / `WORD_*.txt` 后，重新生成：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
python pal98hd\tools\steam2msg.py game\MSG_chs.txt game\WORD_chs.txt game\Sss.mkf game\pal98_chs.msg
```

繁体同理，把文件名换成 `cht`。

然后确认 `play\sdlpal.cfg` 里是：

```text
MessageFileName=pal98_chs.msg
```

再启动游戏检查对话。

### 3.2 改开场 / 过场 AVI

直接替换这些文件，文件名不要改：

- `game\1.AVI` 到 `game\6.AVI`

编码要尽量接近原版。换完启动游戏看片头。

### 3.3 改音乐和音效

- RIX 音乐：`game\MUS.MKF`
- 音效：`game\Sounds.mkf`
- MIDI：`game\Musics\` 里的 `.mid`
- OGG：`game\ogg\`

如果改成播 MIDI，把 `play\sdlpal.cfg` 的 `Music=RIX` 改成 `Music=MIDI`。

### 3.4 原版图片在哪个 MKF

| 文件 | 内容 |
|---|---|
| `Mgo.mkf` | 场景人物、NPC、道具 |
| `Abc.mkf` | 敌人 |
| `F.mkf` | 我方战斗形象 |
| `Rgm.mkf` | 头像 |
| `Ball.mkf` | 道具图标 |
| `Fire.mkf` | 法术特效 |
| `Fbp.mkf` | 战斗背景、主菜单底图、部分插画 |
| `Gop.mkf` | 地图地块图集 |
| `Map.mkf` | 地图布局 |
| `Rng.mkf` | 过场动画 |
| `Data.mkf` | 界面小图 |
| `Pat.mkf` | 调色板 |
| `Sss.mkf` | 脚本、场景、事件 |

原版图是 8 位调色板图，装在 MKF 里，不能当普通 PNG 直接双击修改。

---

## 4. 把原版 MKF 拆开，导出成 PNG

这一步用来**查看**原版贴图。本仓库现在能拆、能导出，没有现成的“改完 PNG 再封回 MKF”工具。要在游戏里替换画面，优先走第 5 节的高清贴图。

### 4.1 安装 Python 图像库

```powershell
python -m pip install pillow numpy
```

### 4.2 编译拆包工具 `mkfdump.exe`

在“x64 Native Tools Command Prompt for VS”或先进入 VS 开发者环境后执行：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
cl /nologo /O2 /I. pal98hd\tools\mkfdump.c yj1.c /Fe:pal98hd\tools\mkfdump.exe
```

### 4.3 拆开全部图像 MKF

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
New-Item -ItemType Directory -Force dump | Out-Null

pal98hd\tools\mkfdump.exe z   game\Abc.mkf  dump\abc
pal98hd\tools\mkfdump.exe z   game\F.mkf    dump\f
pal98hd\tools\mkfdump.exe z   game\Fire.mkf dump\fire
pal98hd\tools\mkfdump.exe z   game\Fbp.mkf  dump\fbp
pal98hd\tools\mkfdump.exe z   game\Mgo.mkf  dump\mgo
pal98hd\tools\mkfdump.exe z   game\Map.mkf  dump\map
pal98hd\tools\mkfdump.exe raw game\Gop.mkf  dump\gop
pal98hd\tools\mkfdump.exe raw game\Rgm.mkf  dump\rgm
pal98hd\tools\mkfdump.exe raw game\Ball.mkf dump\ball
pal98hd\tools\mkfdump.exe raw game\Data.mkf dump\data
pal98hd\tools\mkfdump.exe raw game\Pat.mkf  dump\pat
pal98hd\tools\mkfdump.exe zsub game\Rng.mkf dump\rng
```

拆完后，例如李逍遥场景图在 `dump\mgo\0002.bin` 这一类按块号命名的文件里。

### 4.4 导出联系表，确认自己要改哪一块

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd
python pal98hd\tools\sheet.py mgo 2 dump\mgo_2.png 0 3
python pal98hd\tools\sheet.py rgm 1,2,3,4 dump\rgm_heads.png 0 3
python pal98hd\tools\sheet.py fbp 12 dump\fbp_12.png 0 2
```

参数依次是：类别、块号、输出 PNG、调色板号、放大倍数。

### 4.5 导出单张原版 PNG

下面这段会把某个 MKF 块的每一帧存成 PNG：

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

把 `cat` 和 `idx` 换成你要看的类别和块号。

---

## 5. 改高清贴图（推荐做法）

高清层不改 MKF。引擎按“原图像素内容指纹”去 `hd2d` 里找替换图。  
所以：**改高清图，不用重封 MKF；改完 PNG 后重启游戏就能看。**

当前仓库已经有 `hd2d\`。`play\hd2d` 是指向它的目录联接，改 `hd2d\` 里的图即可。

### 5.1 确认高清包已经接上

高清包已经在 `hd2d\`，`play\hd2d` 指向同一份文件。直接双击 `play\sdlpal.exe` 即可。

启动成功时，`play\sdlpal.log` 里应有类似：

```text
[HD] scale 4, 6160 pictures in ./hd2d
[HD] 3615 glyphs
[HD] UI layer ready
```

如果以后换了一份新的高清包，仍然放到仓库根目录的 `hd2d\`，不要只改 `play\hd2d` 里的单个文件却忘了它们是同一份。

### 5.2 高清包里每类文件在哪

| 要改的东西 | 打开这个文件 |
|---|---|
| 人物、敌人、头像、道具、特效、战斗背景 | `hd2d\<16位指纹>.png` 或 `.webp` |
| 宽屏战斗背景 / 主菜单扩画 | `hd2d\<16位指纹>_wide.png` |
| 某张地图 | `hd2d\map\<地图号4位>\<列>_<行>.png` |
| 地图灯光 | `hd2d\map\<地图号4位>\lights.txt` |
| 法线/深度 | `hd2d\map\<地图号4位>\g\<列>_<行>.png` |
| 对话/界面字 | `hd2d\glyphs.png` + `glyphs.tsv`，界面字是 `glyphs_ui.*` |
| 对话框、血条等 UI | `hd2d\ui\` |
| 技能特效配置 | `hd2d\fx\skills.txt` |
| 过场高清帧 | `hd2d\rng\<段号>\0000.jpg` ... |
| AVI 高清帧 | `hd2d\avi\<编号>\0000.jpg` ... |

地图号看日志里的 `[HD] map 12` 这种行。场景号和地图号不是同一个数。

### 5.3 找出“游戏里这张图”对应哪个指纹文件

1. 建一个导出目录，启动游戏，把要改的画面走一遍：

```powershell
cd C:\Users\edwin\OneDrive\桌面\pal98-hd\play
New-Item -ItemType Directory -Force ..\dump\hddump | Out-Null
$env:SDLPAL_HD_SCALE = "4"
$env:SDLPAL_HD_ART = "C:\Users\edwin\OneDrive\桌面\pal98-hd\hd2d"
$env:SDLPAL_HD_DUMP = "C:\Users\edwin\OneDrive\桌面\pal98-hd\dump\hddump"
.\sdlpal.exe
```

2. 退出后打开 `dump\hddump\index.tsv`  
   每行有：指纹、类型、宽高、调色板、场景号。
3. 用指纹到 `hd2d\` 里找同名文件，例如 `0084db6edcb0cca5.png`
4. 如果还不确定是哪张，可临时开染色：

```powershell
$env:SDLPAL_HD_TINT = "1"
```

高清像素会发品红，方便确认有没有替换成功。

### 5.4 修改一张高清贴图

1. 先复制一份备份，例如 `0084db6edcb0cca5.png.bak`
2. 用 Photoshop / Krita / Photopea 打开 `hd2d\0084db6edcb0cca5.png`
3. 保持透明背景，尺寸尽量是原图的 4 倍
4. 保存为 PNG，文件名不要改
5. 重新启动游戏，走到用到这张图的地方检查

如果高清包里现在是 `.webp`，可以先转成同名 `.png` 再改。Windows 版会先找 `.png`。

### 5.5 修改一张地图

1. 看日志确认地图号，例如卧室是 `map 12`
2. 打开 `hd2d\map\0012\`
3. 改对应的 `<列>_<行>.png`
4. 如果这块有透明，一起改 `<列>_<行>.a.png`
5. 重启游戏，进这张地图检查接缝

地图是按位置贴的，不要只改某一小块地砖的原版 `Gop.mkf` 来做高清替换。

### 5.6 改完原版 MKF 之后要注意

高清图是按**原版图像内容**找的。如果你以后重封了 `Mgo.mkf` 并改了某帧像素，旧指纹文件会对不上，那一帧会退回原版像素。那时要重新导出指纹，再给新指纹做一张高清图。

---

## 6. 封包

分两种包，不要混。

### 6.1 本机继续编辑：不用封包

自己玩、自己改时，保持现在这样即可：

- 程序在 `play\`
- 原版数据在 `game\`
- 高清图在 `hd2d\`

改完文件，重启 `play\sdlpal.exe`。

### 6.2 打一个可发给 Windows 程序导入的 `.pal98pak`

Windows 版能导入的包是**不压缩 zip**，里面必须有：

```text
pal98pak.json
game\...
hd2d_pack\...
```

`pal98pak.json` 至少要有版本号，例如：

```json
{"version":"local-20261225"}
```

每次你改了资源，都换一个新的 `version`，否则程序可能认为已经装过、不再导入。

打包步骤：

1. 准备一个空目录，例如 `C:\Users\edwin\OneDrive\桌面\pal98-hd\out\pakstage`
2. 把 `game\` 复制进去，目录名仍叫 `game`
3. 把高清包复制进去，目录名必须叫 `hd2d_pack`（不是 `hd2d`）
4. 写入 `pal98pak.json`
5. 用“存储、不压缩”打成 zip，再改后缀为 `.pal98pak`

PowerShell 示例：

```powershell
$root = "C:\Users\edwin\OneDrive\桌面\pal98-hd"
$stage = "$root\out\pakstage"
$out = "$root\out\仙剑98高清资源包.pal98pak"

Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $stage, "$root\out" | Out-Null

Copy-Item -Recurse "$root\game" "$stage\game"
if (Test-Path "$root\hd2d") {
  Copy-Item -Recurse "$root\hd2d" "$stage\hd2d_pack"
} else {
  New-Item -ItemType Directory -Force "$stage\hd2d_pack" | Out-Null
}

'{"version":"local-20261225"}' | Set-Content -Encoding utf8 "$stage\pal98pak.json"

if (Test-Path $out) { Remove-Item $out }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($stage, $out, 'NoCompression', $false)
Write-Host "packed $out"
```

导入方法：

1. 把 `仙剑98高清资源包.pal98pak` 放到 `sdlpal.exe` 旁边，或直接拖到 `sdlpal.exe` 上
2. 启动游戏，按提示导入
3. 导入后程序目录会出现 `game\`、`hd2d\`、`save\`

只改了高清图、还要重新导入时，先改 `pal98pak.json` 的 `version`，再重新打包。

### 6.3 手机发行包（可选，工具链更重）

仓库里的正式发行流程是：

1. 母版高清图放在 `pack\hd2d`
2. `python pal98hd\tools\pack_compress.py` 生成压缩发行图
3. `python pal98hd\tools\build_release.py` 生成 `hd2d_pack` 和清单

这些脚本还依赖 `avifenc`、`cwebp`、`ffmpeg`，而且路径按原项目根目录写的。本机只改 Windows 版时，先用第 6.2 节的 `.pal98pak` 就够了。

---

## 7. 建议的日常循环

1. 改 `play\sdlpal.cfg` 或 `game\` / `hd2d\` 里的具体文件
2. 如改了 `MSG_chs.txt`，先跑 `steam2msg.py` 生成 `pal98_chs.msg`
3. 如改了引擎代码，先重新编译并复制 `sdlpal.exe`
4. 双击 `play\sdlpal.exe`
5. 出问题看 `play\sdlpal.log`
6. 确认没问题后，需要分发再按第 6 节封包

---

## 8. 不要做的事

- 不要把 `game\`、`hd2d\` 提交到 git
- 不要只改 `pal98_chs.msg` 却不改 `MSG_chs.txt`，下次重生成会被覆盖
- 不要改高清文件名里的指纹
- 不要把 `SDL3.dll` 和 `sdlpal.exe` 拆开放
- 不要用别人成品里的 `sdlpal.exe` 覆盖本仓库编出来的程序，除非你明确要跑那一版
