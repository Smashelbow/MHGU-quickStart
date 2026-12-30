# MHGU-quickStart

MHGU（Monster Hunter Generations Ultimate）Android 版 Recomp 的 Forge 插件 **quickStart**：
**跳过全部原版启动展示，自动进入主菜单，在此期间用一张裁好的 MHGU 标题 logo 覆盖启动黑屏，并加速 Continue 读档。**

- 项目名：**MHGU-quickStart**；mod / 安装文件夹名：**quickStart**
- 目标游戏：MHGU **1.4.0**
- 插件接口：Forge **2.0.0**
- 平台：Android 版 MHGU Recomp **1.2.1**（实机验证环境）
- 当前发布：**v1.9.0**（mod 版本 **v1.9**，module id `MHGU.QuickStart.v10`）
- 本仓库不包含游戏本体、ROM 或密钥，需自备正版游戏。

![启动覆盖图](docs/preview.png)

> 非官方粉丝作品，与 Capcom 没有任何关联。Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有。

## 功能

| 功能 | 行为 |
|---|---|
| 跳过启动展示 | 健康提示（0x0E）直接转入标题状态（0x0F），不播放开场影片；在 0x0F / 0x10 只对该次 update 临时注入 Confirm，自动进入主菜单，不需要按 A，也不停留标题画面 |
| 启动黑屏覆盖图 | 在跳过流程后剩余的黑屏期间，用 Forge ImGui 覆盖层全屏绘制一张 640×360 RGBA 的蓝底 MHGU logo（无褐色外框、无 PRESS A、无版权年份）；主菜单到达后宽限 3 个 update 帧即撤掉 |
| Continue 读档加速 | 仍然由玩家自己选择存档槽；确认载入后跳过摆 pose、288 帧计时、读档过渡淡入淡出和音频淡出等待，直接进入游戏自己的载入流程 |

保留 / 不做的内容：

- 不改动任何存档；不自动选择存档槽；不向存档选择界面或游戏内菜单注入确认键。
- 不覆盖、不修改任何游戏 ARC / 贴图 / GUI 资源；mod 的 `romfs` 里只有一个 NRO。
- 实际的存档读取、场景加载仍由游戏完成；慢设备上仍可能需要文件读取时间。
- **没有为了显示图片而增加启动等待**：启动状态机仍然直接跳过，没有新增 sleep、延时或标题停留帧。
  启动最初仍会有一小段原始黑屏，那是 Forge 旧版第一次 present / 覆盖纹理就绪之前的游戏自己的黑屏，不是被延长的流程。
  主菜单到达后的 3 个 update 帧只决定覆盖图何时撤掉，不改变游戏状态机或加载计时。

## 安装

1. 从 [Releases](https://github.com/Smashelbow/MHGU-quickStart/releases/latest) 下载 `quickStart.zip`。
2. 通过 mod 管理器导入，或解压到游戏使用的 `mods` 目录。最终路径应为：

   ```text
   mods/quickStart/romfs/nativeNX/plugins/quick_start.nro
   mods/quickStart/说明.txt
   ```

3. **完全关闭并重新打开游戏**（只回到标题不算重启）。
4. 使用多个 mod 时，确保 `mods/load_order.txt` 中包含 `quickStart`，或通过 mod 管理器启用。

仓库根目录也可以直接作为 mod 文件夹使用（游戏只读取 `romfs/` 里的 NRO，源码和文档不会参与加载）。

卸载：删除 `mods/quickStart` 文件夹（或停用该 mod）并重新启动游戏。

## v1.9 说明

### 1. 启动图为什么有两个实现路径

Forge 2.0.0 的较新版本支持 `forge_graphics_registerTexture`。插件在
`forge_onNvnInit(getProcAddress, device, queue)` 中通过 NVN 创建一张 640×360 的
线性 RGBA8 纹理，再注册成 ImGui 纹理。

但本次验证的 Android 设备所用的 Forge 2.0.0 中，`forge_graphics_registerTexture`
是一个永远返回 0 的占位实现，日志会写：

```text
[forge] [WARN] forge_graphics_registerTexture: this port's overlay can't show an NVN texture yet (0 returned)
[forge] [WARN] [quick-start] splash: forge_graphics_registerTexture failed
```

所以 v1.9 增加了自动回退：直接注册失败后，使用 Forge 已导出的 cimgui 1.92
`ImFontAtlas` / `ImTextureData` 接口建立一张独立的 ImGui 载体纹理，把内置图拷入
`igMemAlloc` 分配的像素缓冲，注册图集后交给 Forge 的 overlay 上传和绘制。

- 旧 Forge：走回退路径；上述 Forge WARN 是预期日志，随后会出现回退成功日志。
- 支持 `registerTexture` 的较新 Forge：走直接注册路径，不会碰回退用的字体图集。
- 回退路径仅针对本机旧 bridge 的 guest 结构布局；它会读回验证 `Width/Height/Pixels`
  是否写入成功。如果后续 Forge 的桥把这些字段标成只读，插件会释放缓冲并放弃回退、
  不注册也不绘制，不会崩溃。
- 实验与发布用 NRO 是用 **旧 Forge 回退路径** 实机验证的；较新 Forge 的直接注册路径
  保留了实现但本次没有对应的较新环境可供实机验证。

v1.9 同时修正了 v1.8 的颜色字节序错误：ImGui 的 `ImU32` 是 ABGR，`0xFF0A1F5A`
实际是 RGB `#5A1F0A`（橙红）；正确的深蓝 `#0A1F5A` 是 `0xFF5A1F0A`。

### 2. 覆盖图从哪里来

- 图片内嵌在 NRO 的 `.data` 段（`src/splash_image.S` 通过 `.incbin` 引入
  `splash_640x360.rgba`，640×360 RGBA8，921,600 字节）。
- 不使用、不加载、不覆盖游戏里的标题 ARC / 贴图。
- `docs/preview.png` 是同一张图的 640×360 预览；素材原始裁切自 1280×720 的标题画面。
- 图片是从游戏标题画面裁切出的蓝底 logo 覆盖素材，仅作为本 mod 启动展示用；
  版权归原权利人所有。

## 预期日志

启动时：

```text
[forge] [INFO] [quick-start] installed: title=0087b544 fade=005f85fc pose_skip=1 sound_skip=1
[forge] [WARN] forge_graphics_registerTexture: this port's overlay can't show an NVN texture yet (0 returned)
[forge] [WARN] [quick-start] splash: forge_graphics_registerTexture failed
[forge] [INFO] [quick-start] splash: fallback ImGui texture carrier registered (640x360 RGBA8, texdata=........)
[forge] [INFO] [quick-start] splash: overlay picture shown during startup black screen
[forge] [INFO] [quick-start] boot: title state 0e -> 0f (skip startup/movie)
[forge] [INFO] [quick-start] boot: auto-Confirm on title screen (state 0f)
[forge] [INFO] [quick-start] boot: auto-Confirm into Main Menu (state 10)
[forge] [INFO] [quick-start] boot: Main Menu reached (state 11)
```

在支持直接注册的 Forge 上，前两行 `registerTexture` 警告会改为：

```text
[forge] [INFO] [quick-start] splash: overlay texture registered (640x360, RGBA8, id=........)
```

Continue 读档时：

```text
[forge] [INFO] [quick-start] Continue opened: fast save-load transitions armed
[forge] [INFO] [quick-start] save load: hunter pose animation and pose wait skipped
[forge] [INFO] [quick-start] save load: audio fade wait skipped (cleanup called)
[forge] [INFO] [quick-start] save load: title sequence finished; final fades skipped
[forge] [INFO] [quick-start] save-load fast mode ended (...)
```

失败时会出现以下之一（不影响游戏与读档加速）：

```text
[quick-start] splash: no NVN getProcAddress/device; overlay picture disabled
[quick-start] splash: NVN texture functions unavailable; overlay picture disabled
[quick-start] splash: nvnMemoryPoolInitialize failed
[quick-start] splash: nvnTextureInitialize failed
[quick-start] splash: ImFontAtlas_ImFontAtlas failed
[quick-start] splash: ImFontAtlas_AddCustomRect failed
[quick-start] splash: carrier atlas has no texture data
[quick-start] splash: igMemAlloc(921600) failed
[quick-start] splash: ImGui carrier texture is read-only on this Forge build; overlay picture disabled
```

如果出现 `unexpected title update` / `unexpected fade function` / `unexpected pose routine` /
`unexpected pose-wait function` / `unexpected sound-fade function`，说明游戏版本与
main v1.4.0 不匹配，对应功能不会强制运行以免崩溃。

## 实现概要

插件使用 5 个游戏函数 hook 和 2 个 Forge 覆盖层回调，所有游戏地址均为
`main_text + 偏移`，并在安装前校验入口指令。

### 启动跳过

- `main+0x67B544`（运行时 `0x87B544`）：标题状态机。`boot_skip` 期间把外层状态
  `0x0E` 重定向到 `0x0F`，并将子状态清零；在 `0x0F` / `0x10` 只对该次 update
  在 `system+0x6BFC` 临时设置 `0x2000`（Confirm），原函数返回后立刻恢复玩家输入。
  到达主菜单 `0x11` 后关闭 `boot_skip` 并记录 `boot_done_frame`。
  `0x07` 的启动清理流程（`0x85F118`）保留。
- `main+0x5F85FC`：淡入淡出查询；`boot_skip` 或 `load_skip` 期间返回 0。
- 覆盖层 `forge_onNvnInit` / `forge_onImGuiFreeRender`：
  - 较新 Forge 走 NVN 纹理创建 + `forge_graphics_registerTexture`；
  - 旧 Forge 的 `registerTexture` 返回 0 后，自动走 ImGui 字体图集载体回退；
  - `forge_onImGuiFreeRender` 在 `boot_skip` 期间（以及主菜单后的 3 个 update 帧）
    用前景 drawlist 先铺深蓝底，再全屏绘制 640×360 图片；
  - 绘制调用使用 Forge cimgui 桥的 softfp 布局：浮点参数以 u32 IEEE 位模式传入，
    整个插件 ELF 无 VFP/NEON 指令；`ImTextureRef` 的 16 字节按
    `_TexData / padding / _TexID_lo / _TexID_hi` 传入。

### 读档加速

进入标题状态 `0x13`（Continue）后启用 `load_skip`：

- `main+0x5F85FC` 返回 0，跳过淡入淡出等待；
- `title+0x68` 的固定计时器每帧清零；
- `main+0x6877E4`（pose 启动，原版会启动 `0x481998` 并设置 288 帧计时）改为空操作；
- `main+0x950BCC`（player+0x4B0 的 pose 完成标志）在 Continue `0x13` 时返回 1；
- `main+0x4DF270`（声音淡出等待）：当 `sound+0x1B56 == 1` 时，清标志、调用游戏
  成功路径的清理函数 `main+0x4DD588`，并返回 1；
- 标题结束 `0x1D` 后保留约 1200 个 update 的宽限，Continue 开始后最多 3600 个
  update；退回主菜单、标题结束后的宽限期满时会恢复原函数。

注意：Continue 的存档选择、存档读取本身仍由游戏完成，插件不会替你选槽，也不会
改动存档数据。

## 构建与测试

需要 Python 3.10+ 和 ARM 交叉编译工具链。

- 首选 [Zig](https://ziglang.org/) **0.17.1**（本次发布所用）：把 `zig` 放进
  `PATH`，或设置环境变量 `ZIG` 指向 `zig.exe`。
- `build.py` 也保留了 `arm-none-eabi-gcc` 分支（`PATH` 中，或用 `ARM_CC` 指定）；
  本次发布没有用 GCC 分支验证。

```powershell
# 1. 生成 NRO（同时生成 build/quick_start.elf）
python build.py

# 2. 可选：离线 ARM 模拟测试（Unicorn 执行编译后的 ARM 代码）
python -m pip install -r requirements-dev.txt
python test_emulation.py
```

- 在仓库根目录运行时，`build.py` 写入 `romfs/nativeNX/plugins/quick_start.nro`；
  在开发工作区运行时写入 `mods/quickStart/romfs/nativeNX/plugins/quick_start.nro`。
- `test_emulation.py` 需要先运行 `build.py` 生成 `build/quick_start.elf`；
  当前代码为 **153/153** 项检查通过。
- 测试覆盖：5 个 hook 安装、初始指令校验、0x07 清理、0x0E→0x0F 重定向、
  0x0F/0x10 自动确认与输入恢复、淡入淡出绕过/恢复、Continue 计时器清零、pose 跳过、
  288 帧计时清零、pose 完成标志、音频淡出立即清理、标题结束后的恢复、超时清理；
  直接注册路径的 15 个 NVN 函数调用/内存池/纹理参数；旧 Forge 回退路径的
  ImFontAtlas 创建、自定义矩形、igMemAlloc 921,600 字节拷贝、ImTextureData
  字段推回、只读桥拒绝、注册及每帧 AddImage；以及主菜单后 3 帧停止绘制。
- 离线测试验证的是插件代码与补丁逻辑，不能替代真机加载测试。

`tests/imgui_carrier_test.cpp` 是额外的桌面 ImGui 1.92 验证程序，用来确认
“额外注册的字体图集纹理”会进入 `dd->Textures`、绘制命令能通过
`_TexData->TexID` 解析到后端纹理 ID、连续多帧保留、退出销毁正常。它需要
Forge / Android 端口使用的 ImGui 1.92 源文件（`imgui.cpp`、`imgui_draw.cpp`、
`imgui_tables.cpp`、`imgui_widgets.cpp`，不随本仓库分发），本次实验使用 Zig 的
`x86_64-windows-gnu` 目标并加 `-DNDEBUG` 编译通过。这个测试不属于 NRO 构建流程。

本次发布 NRO 信息：

- 大小：**942,080** 字节（内置 640×360 RGBA 启动图片 921,600 字节）
- SHA-256：`65F0479CFB33C87CB138E82AF5CED8DAD736E5A4524A5F31D24B31F6F5C412FF`
- module id：`MHGU.QuickStart.v10`

发布包 `quickStart.zip` 信息：

- 大小：**641,112** 字节
- SHA-256：`66DD319BD9876AA7024B1807C3D544FC6C615F7A46ED603016F1C3ADA0752072`
- 内容：`quickStart/说明.txt`、`quickStart/romfs/nativeNX/plugins/quick_start.nro`

## 文件结构

```text
MHGU-quickStart/
├─ README.md
├─ LICENSE
├─ .gitignore
├─ build.py                         构建脚本（ELF → NRO）
├─ requirements-dev.txt
├─ test_emulation.py                离线 Unicorn/Keystone 模拟测试
├─ splash_640x360.rgba              内嵌启动图的原始 RGBA 像素
├─ docs/
│  └─ preview.png                   启动覆盖图预览（640×360）
├─ tests/
│  └─ imgui_carrier_test.cpp        ImGui 1.92 载体纹理桌面验证（可选）
├─ src/
│  ├─ quick_start.c                 插件源码
│  ├─ splash_image.S                用 .incbin 嵌入启动图
│  ├─ nro_start.S                   NRO 入口 / MOD0 头
│  ├─ nro.ld                        链接脚本
│  └─ exports.map                   导出符号
└─ romfs/nativeNX/plugins/
   └─ quick_start.nro               编译好的插件（游戏实际读取）
```

## 兼容性与已知限制

- 仅针对 **Android 版 MHGU 1.4.0 + Forge 2.0.0** 开发和实机验证；
  PC 版、其他游戏版本或真实 Forge 环境未测试。入口指令不匹配时插件会记录错误并
  不安装对应功能。
- 本次实机验证是在一台 Android 设备、特定版本的 Forge 2.0.0 上完成的；
  该版本 `forge_graphics_registerTexture` 是占位实现，插件走 ImGui 载体回退。
  较新 Forge 的直接注册路径未在实机验证。
- 首次启动仍可能看到图片就绪前的黑屏（Forge 第一次 present / 回退纹理创建前）；
  这不是新增等待，而是原始启动过程。图片出现后，可达主菜单前的剩余黑屏会被覆盖。
- 覆盖层图片在 Forge 的 ImGui 层绘制；如果 Forge 菜单 / 覆盖层被其他 mod 禁用或
  崩溃，图片也不会出现。
- 联机：只跳过本地玩家的启动与读档过渡，不修改远程玩家；缩短读档等待是否会影响
  联机同步未测试，建议只在同意使用 mod 的联机房内使用。
- 插件不修改存档、任务规则、奖励、HP 规则或猫车次数。

## License

代码采用 MIT License（见 [LICENSE](LICENSE)）。  
Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有，不在 MIT 授权范围内；
`docs/preview.png` 与 NRO 内嵌的标题覆盖图仅作为本 mod 的启动展示素材使用。

## English

**MHGU-quickStart** (plugin name: `quickStart`) is a Forge 2.0.0 plugin for the Android MHGU Recomp
(Monster Hunter Generations Ultimate 1.4.0). It skips the startup health notice, opening
movie and title-screen pause, automatically enters the Main Menu, draws a cropped
640×360 MHGU title logo over the remaining startup black screen, and speeds up
Continue save loading (fade waits, pose animation / 288-frame timer, and the sound-fade
wait). It does not modify saves, game ARC files or textures, and it does not add any
startup delay or hold frames.

On the tested Android Forge 2.0.0 build, `forge_graphics_registerTexture` is a stub
that returns 0, so the plugin automatically uses an ImGui font-atlas carrier texture
as a fallback. Newer Forge builds with a working `registerTexture` use the direct NVN
texture path. The startup skip and save-load logic were tested on Android; the NRO
is built with Zig 0.17.1 and reproduced by `python build.py`. Offline tests: 153/153
via `python test_emulation.py`. The title artwork remains the property of Capcom.
