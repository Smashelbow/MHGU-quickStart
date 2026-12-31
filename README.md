# MHGU-quickStart

MHGU（Monster Hunter Generations Ultimate）Android 版 Recomp 的 Forge 插件 **quickStart**：
跳过启动展示、自动进入主菜单，并加速 Continue 读档。

- 项目名：**MHGU-quickStart**；mod / 安装文件夹名：**quickStart**
- 当前版本：**v1.31**（module id `MHGU.QuickStart.v32`）
- 目标游戏：MHGU **1.4.0**（Android 版 MHGU Recomp **1.2.1** 实机环境）
- 插件接口：Forge **2.0.0**
- 本仓库不包含游戏本体、ROM 或密钥，需自备正版游戏。

> 非官方粉丝作品，与 Capcom 没有任何关联。Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有。

## v1.31：移除了启动图功能

从 v1.31 起，启动图覆盖层、默认 logo、用户启动图、图片解码器和缩略图缓存已经
**整套删除**。原因：

- 开场 CG（0x0F）本身就承担了“类似标题画面、按 A 开始”的作用。
- CG 加载出来之前的黑屏是游戏原有的加载过程，没必要再用类似标题画面的图片去遮盖。
- 图片解码、纹理上传和缓存判断都会增加启动时间；去掉后这些开销全部消失。

具体变化：

- 不再绘制默认启动图或深蓝底色，不再提供 `forge_onImGuiFreeRender` 入口，也没有
  任何 NVN/ImGui 纹理覆盖层。
- 不再读取 `romfs/splash/`、`romfs/splash.*`、`overlay.*`，也不扫描用户图片。
- 不再写应用私有的缩略图缓存 `quickstart_splash_cache_v2.bin`。
- 构建中不再包含 PNG/JPEG/WebP 解码器、字体图集载体、内嵌启动图片或第三方图片库。
- NRO 从 v1.30 的 1,114,112 字节缩小到 **24,576 字节**；导入符号从 29 个减少到
  **9 个**，全部是启动跳过、存档探测和读档加速需要的 Forge 符号。
- 旧的启动图文件和旧缓存可以删除；保留也不会被本插件读取。画面和存档内容
  不受影响。

## 功能

| 功能 | 行为 |
|---|---|
| 跳过启动展示 | CAPCOM 标志与健康提示自动送走；标题画面 `0x10` 用内层分支 hook 直接进主菜单，不注入 Confirm；开场 CG 保留，玩家可按 A 跳过 |
| 零按键自动读档 | 仅当存档头部显示 **恰好 1 个角色槽** 时启用：自动 Continue、自动选中唯一槽位；Character Select 的确认分支由内层 hook 强制进入，随后直接给消息窗口写入“是”的结果，不再向输入掩码注入 A，也没有 20 帧一次、最多 12 次的按键脉冲 |
| 无角色/多角色安全 | 0 个角色：留在主菜单自己选 New Game；多个角色：自动进入 Continue，但存档槽选择完全留给玩家；两种情况都不自动确认 |
| Continue 读档加速 | 跳过摆 pose、288 帧计时、读档过渡淡入淡出和音频淡出等待，之后仍由游戏完成真正的角色/场景读取 |

补充说明：

- 开场 CG 不自动跳过、不注入/屏蔽输入、不改计时器；玩家仍按 A 正常跳过。
- Character Select 的确认直接写消息窗口的 YES 结果，原版 UI 继续完成正常流程。
- v1.24 的 Confirm 脉冲仅作为内层 hook 不可用或程序化路径超时的兜底。
- 单存档自动读档离开 Continue 后立即关闭；之后手动 Continue 恢复原版选档行为。

## 存档与只读保证

- 不改动任何游戏存档内容，不写 `savedata:/`。
- 存档探测只读 `savedata:/system`（或备用 `system_backup`）的 0x2C 字节头部；
  按 Forge API 在探测前挂载、结束后成对卸载。挂载、读取或大小校验失败时按 0 个
  存档处理并留在主菜单。
- 不改动任何游戏 ARC、贴图、GUI、任务规则、奖励、HP 规则或猫车次数。
- 本版不创建任何覆盖层或缓存文件，不修改游戏 RomFS 之外的用户文件。

## 安装

1. 从 [Releases](https://github.com/Smashelbow/MHGU-quickStart/releases/latest) 下载 `quickStart.zip`。
2. 解压到游戏使用的 `mods` 目录，最终至少应有：
   `mods/quickStart/romfs/nativeNX/plugins/quick_start.nro`。
3. 完全退出并重开游戏。进入 CG 之前的原有黑屏保留，不再有额外覆盖图。

本版 zip 只包含：

```text
quickStart/说明.txt
quickStart/romfs/nativeNX/plugins/quick_start.nro
```

不需要桌面换图工具、图片文件夹或任何额外配置。卸载时删除或改名
`mods/quickStart` 文件夹，再完全退出并重开游戏。

## 预期日志

启动时：

```text
[quick-start] installed: title=0087b544 fade=005f85fc transition=00739578 title_skip=0087bbec title_continue=0087d44c save_ui=00881f50 charselect_step=005e2a4c pose_skip=1 sound_skip=1
[quick-start] boot: CAPCOM startup logo auto-skipped (state 06 -> 07)
[quick-start] boot: health notice skipped (state 0e -> 0f)
[quick-start] boot: opening CG reached (state 0f); auto-Confirm disabled, original A-skip active
[quick-start] boot: title screen skipped programmatically (state 10 -> 11, no key input)
```

不会再有 `splash:`、`overlay picture shown`、`external image loaded` 或
`thumbnail cache` 日志。

单存档自动读档时还会出现：

```text
[quick-start] boot: save probe system size=5159100 flags=01/00/00 last_played=0 count=1
[quick-start] boot: save route: one save in slot 0 -> skip Main Menu, auto-Continue and auto-load
[quick-start] boot: auto-Continue opened (state 11 -> 13, single save auto-load armed)
[quick-start] boot: auto-load single save: forcing Character Select confirm branch (helper=01 row=00 slot=00; no key input)
[quick-start] boot: auto-load single save: answering Character Select prompt YES directly (helper=01 row=00 slot=00; no key input)
[quick-start] boot: auto-load single save: title sequence finished (state 1d, selected slot 00)
```

无角色时显示 `save route: no saves -> Main Menu`；多存档时显示
`saves -> skip Main Menu, open Continue save selection`，不会自动确认。
如果日志出现 `unexpected ...` 或 `hook failed`，说明游戏版本/入口指令不匹配，
插件会放弃对应功能以避免崩溃。

## 构建与测试

需要 Python 3.10+ 和 ARM 交叉编译工具链。

- 首选 [Zig](https://ziglang.org/) **0.17.1**：把 `zig` 放进 `PATH`，或设置环境变量 `ZIG` 指向 `zig.exe`。
- `build.py` 保留了 `arm-none-eabi-gcc` 分支（`ARM_CC` 或 `PATH`），但 v1.31 只用 Zig 验证过。

```powershell
# 1. 生成 NRO（同时生成 build/quick_start.elf）
python build.py

# 2. 可选：离线 ARM 模拟测试（Unicorn 执行编译后的 ARM 代码）
python -m pip install -r requirements-dev.txt
python test_emulation.py
```

- 在仓库根目录运行时，`build.py` 写入 `romfs/nativeNX/plugins/quick_start.nro`；
  在开发工作区运行时写入 `mods/quickStart/romfs/nativeNX/plugins/quick_start.nro`。
- `test_emulation.py` 需要先运行 `build.py` 生成 `build/quick_start.elf`。
- 当前代码为 **197/197** 项检查通过；共 **7 个函数入口 hook + 3 个内层分支 hook = 10 个 hook**。
- 测试覆盖：CAPCOM 标志、健康提示、CG 保留、标题/主菜单程序化分支、存档探测与
  零/单/多角色路由、Character Select 程序化确认、Continue 读档加速、淡入淡出回调、
  挂载失败回退、输入掩码恢复。
- 测试同时断言插件不再导出 `forge_onNvnInit` / `forge_onImGuiFreeRender`，导入集合
  只有 9 个功能所需的 Forge 符号，不再有任何图形、ImGui、图片解码或 SDK `nn::fs` 导入。
- 离线测试验证插件代码与补丁逻辑，但不能替代真机加载测试。v1.31 已在平板上验证。

## 当前版本文件

- NRO：**24,576** 字节
  - SHA-256：`04c8c7d438f3eed3b063e03641799d2173546547ab0adc63e2163cfef38811c4`
  - module id：`MHGU.QuickStart.v32`
  - 导入 9 个 Forge 2.0.0 主机符号：`forge_mem_getMainTextAddr`、`forge_hook_create`、
    `forge_log`、`forge_fs_mountSaveData`、`forge_fs_openFile`、`forge_fs_getFileSize`、
    `forge_fs_readFile`、`forge_fs_closeFile`、`forge_fs_unmountSaveData`
  - Capstone 扫描：**0 条 VFP/NEON 指令**。
- `quickStart.zip`：**12,554** 字节
  - SHA-256：`75342de3f2073bca1470b5536306dcca816bd567c740ea80024500892fdf92de`
  - 内容：`quickStart/说明.txt`、`quickStart/romfs/nativeNX/plugins/quick_start.nro`
- `说明.txt`：**7,952** 字节
  - SHA-256：`7f532b9a4b8931f9630734d85269447adb392fdf40ec91defb53c01fc7a01c70`

## 文件结构

```text
MHGU-quickStart/
├─ README.md
├─ 说明.txt                          完整中文说明（随发布包分发）
├─ LICENSE
├─ .gitignore
├─ build.py                         构建脚本（ELF → NRO，仅启动跳过与读档加速）
├─ requirements-dev.txt
├─ test_emulation.py                离线 Unicorn/Keystone 模拟测试
├─ src/
│  ├─ quick_start.c                 插件源码
│  ├─ title_skip.S                  内层分支 detour
│  ├─ nro_start.S                   NRO 入口 / MOD0 头
│  ├─ nro.ld                        链接脚本
│  └─ exports.map                   导出符号
└─ romfs/nativeNX/plugins/
   └─ quick_start.nro               编译好的插件（游戏实际读取）
```

v1.31 已不再包含 `docs/`、`tests/`、`third_party/`、`splash_640x360.rgba`、
图片解码源码、启动图片或 `romfs/splash/`。

## 兼容性与已知限制

- 仅针对 **Android 版 MHGU 1.4.0 + Forge 2.0.0** 开发和实机验证；
  PC 版、其他游戏版本或真实 Forge 环境未测试。入口指令不匹配时插件会记录警告并
  不安装对应功能。
- 不提供启动图覆盖层：进入开场 CG 之前的黑屏保持原样，这是预期行为。
- 不自动跳过开场 CG；玩家仍可按 A 跳过。
- 联机：只跳过本地玩家的启动与读档过渡，不修改远程玩家；缩短读档等待是否影响
  联机同步未测试。
- 仅在自动进入 Continue 且恰好有 1 个有效存档时自动选槽和读档；多存档不替玩家
  选择，0 存档留在主菜单。
- 插件不修改存档、任务规则、奖励、HP 规则或猫车次数。

## License

代码采用 MIT License（见 [LICENSE](LICENSE)）。本版不再包含或依赖任何第三方图片解码器。
Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有；本 mod 不包含游戏资源。

## English

**MHGU-quickStart** (plugin name: `quickStart`) is a Forge 2.0.0 plugin for Android MHGU Recomp
(Monster Hunter Generations Ultimate 1.4.0). It auto-skips the CAPCOM logo and health notice,
preserves the opening CG, skips the title screen programmatically, enters the Main Menu, and
speeds up Continue save loading. With exactly one used save slot it automates Continue,
Character Select and the "select this character?" prompt through the game's own UI state machine,
with no simulated A input. Zero saves stay at the Main Menu; multiple saves leave slot selection
to the player.

**v1.31 removes the startup-image feature completely.** The opening CG already serves as the
"press A to start" screen, and the original loading black screen does not need an extra image
covering it. The plugin no longer draws any overlay or default logo, no longer exposes
`forge_onNvnInit` / `forge_onImGuiFreeRender`, no longer reads `romfs/splash/` or any image, and
no longer creates an app-private thumbnail cache. PNG/JPEG/WebP decoders, font-atlas carrier
code and the embedded splash artwork are gone. Old image files and cache files may be deleted;
if left in place they are ignored. The NRO is 24,576 bytes, imports only 9 Forge functions for
boot skipping / save probing / load acceleration, and has zero VFP/NEON instructions. Offline
tests: 197/197. Android MHGU 1.4.0 + Forge 2.0.0 is the only tested environment.

The embedded game names and artwork remain the property of their respective owners; Monster
Hunter assets remain the property of Capcom.
