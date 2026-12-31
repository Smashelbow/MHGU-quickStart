# MHGU-quickStart

MHGU（Monster Hunter Generations Ultimate）Android 版 Recomp 的 Forge 插件 **quickStart**：
跳过启动展示、可选跳过开场动画、自动进入主菜单，并加速 Continue 读档。

- 项目名：**MHGU-quickStart**；mod / 安装文件夹名：**quickStart**
- 当前版本：**v1.32**（module id `MHGU.QuickStart.v33`）
- 目标游戏：MHGU **1.4.0**（Android 版 MHGU Recomp **1.2.1** 实机环境）
- 插件接口：Forge **2.0.0**
- 本仓库不包含游戏本体、ROM 或密钥，需自备正版游戏。

> 非官方粉丝作品，与 Capcom 没有任何关联。Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有。

## v1.32 新增：Forge 菜单开关 `Skip opening movie`

Forge 的 **Plugin UI** 里现在有一个真正可点击的英文复选框 **`Skip opening movie`**，
默认 **OFF**。

- 打开路径：游戏内 Android 返回键或齿轮 → **Settings → Mods & Cheats →
  Forge menu (plugins) → Plugin UI**。
- **默认 OFF**：和 v1.31 一样保留开场 CG（0x0F）；玩家可按 A 跳过或等它播完。
  之后照常程序化跳过标题画面并按存档数量自动路由。
- **ON**：自动跳过开场 CG（0x0F），随后自动全读档。恰好 1 个有效角色时，自动
  Continue、选择唯一槽位、完成 Character Select 确认并进入游戏；0 个角色仍停在
  主菜单；多个角色仍由玩家选择存档槽。
- 点击即保存，但没有保存按钮；**下一次完全退出并重开游戏才生效**。当前这一局
  不会立刻跳过已经开始的 CG。日志会记录设置与是否跳过 CG。
- 开关状态保存在插件应用私有 `sdmc:/quickstart_options.bin`（16 字节：
  `QSOP` + 版本 1 + 开关 0/1 + 保留零字节），**不是游戏存档，也不是
  `savedata:/`**。文件缺失、损坏或长度不对时按 OFF 处理。

## v1.31 仍然生效：启动图功能已移除

启动图覆盖层、默认 logo、用户启动图、图片解码器和缩略图缓存已经**整套删除**，
v1.32 不会恢复：

- 不绘制默认启动图或深蓝底色，没有 NVN/ImGui 图片覆盖层，也不导出
  `forge_onNvnInit` / `forge_onImGuiFreeRender`。
- 不读取 `romfs/splash/`、`romfs/splash.*`、`overlay.*`，不扫描用户图片，也不写
  `quickstart_splash_cache_v2.bin`。
- 构建中不包含 PNG/JPEG/WebP 解码器、字体图集载体、内嵌启动图片或第三方图片库。
- 旧启动图和旧缓存可以保留，插件会忽略它们；画面和存档内容不受影响。

## 功能

| 功能 | 行为 |
|---|---|
| 跳过启动展示 | CAPCOM 标志与健康提示自动送走；标题画面 `0x10` 用内层分支 hook 直接进主菜单，不注入 Confirm |
| 可选跳过开场动画 | Forge Plugin UI 的 `Skip opening movie` 默认 OFF，保留开场 CG；ON 时给 0x0F 一次临时 Confirm，让原版 CG handler 自己跳过，并继续自动读档流程 |
| 零按键自动读档 | 仅当存档头部显示 **恰好 1 个角色槽** 时启用：自动 Continue、自动选中唯一槽位；Character Select 的确认分支由内层 hook 强制进入，随后直接给消息窗口写入“是”的结果 |
| 无角色/多角色安全 | 0 个角色：留在主菜单自己选 New Game；多个角色：自动进入 Continue，但存档槽选择完全留给玩家；两种情况都不自动确认 |
| Continue 读档加速 | 跳过摆 pose、288 帧计时、读档过渡淡入淡出和音频淡出等待，之后仍由游戏完成真正的角色/场景读取 |

补充说明：

- 开关默认 OFF 时，开场 CG 不自动跳过、不注入/屏蔽输入、不改计时器；玩家仍按 A
  正常跳过。ON 时只临时给 Confirm，CG 计时器仍不被修改，原版 handler 完成自己的
  跳过与清理；输入更新后恢复。
- v1.24 的 Confirm 脉冲仅作为内层 hook 不可用或程序化路径超时的兜底。
- 单存档自动读档离开 Continue 后立即关闭；之后手动 Continue 恢复原版选档行为。

## 存档、设置与只读保证

- 不改动任何游戏存档内容，不写 `savedata:/`。
- 存档探测只读 `savedata:/system`（或备用 `system_backup`）的 0x2C 字节头部；
  按 Forge API 在探测前挂载、结束后成对卸载。挂载、读取或大小校验失败时按 0 个
  存档处理并留在主菜单。
- 开关只写应用私有的 `sdmc:/quickstart_options.bin`，不写游戏存档，也不联网。
- 不改动任何游戏 ARC、贴图、GUI、任务规则、奖励、HP 规则或猫车次数。
- 本版不创建任何覆盖层或缩略图缓存，不修改游戏 RomFS 之外的用户图片。

## 安装与使用

1. 从 [Releases](https://github.com/Smashelbow/MHGU-quickStart/releases/latest) 下载 `quickStart.zip`。
2. 解压到游戏使用的 `mods` 目录，最终至少应有：
   `mods/quickStart/romfs/nativeNX/plugins/quick_start.nro`。
3. 完全退出并重开游戏。进入 CG 之前的原有黑屏保留，不再有额外覆盖图。
4. 游戏内按 Android 返回键或齿轮 → Settings → Mods & Cheats → Forge menu (plugins)
   → Plugin UI → 点击 `Skip opening movie`。默认不勾选（OFF）；点击即保存，下次
   完全退出重开生效。

本版 zip 只包含：

```text
quickStart/说明.txt
quickStart/romfs/nativeNX/plugins/quick_start.nro
```

不需要桌面换图工具、图片文件夹或任何额外配置。卸载时删除或改名
`mods/quickStart` 文件夹，再完全退出并重开游戏。升级时只替换 `说明.txt` 和 NRO。

## 预期日志

默认没有偏好文件时启动：

```text
[quick-start] installed: title=0087b544 fade=005f85fc transition=00739578 title_skip=0087bbec title_continue=0087d44c save_ui=00881f50 charselect_step=005e2a4c pose_skip=1 sound_skip=1
[quick-start] option: Skip opening movie = OFF (default)
[quick-start] boot: CAPCOM startup logo auto-skipped (state 06 -> 07)
[quick-start] boot: health notice skipped (state 0e -> 0f)
[quick-start] boot: opening CG reached (state 0f); auto-Confirm disabled, original A-skip active
[quick-start] boot: title screen skipped programmatically (state 10 -> 11, no key input)
```

在 Forge Plugin UI 点击 ON/OFF 时：

```text
[quick-start] option: Skip opening movie set to ON; takes effect on the next launch
[quick-start] option: Skip opening movie set to OFF; takes effect on the next launch
```

下次完全重启且开关 ON 时：

```text
[quick-start] option: Skip opening movie = ON (saved)
[quick-start] boot: health notice skipped (state 0e -> 0f)
[quick-start] boot: opening CG reached (state 0f); Skip opening movie is ON, auto-Confirm armed
[quick-start] boot: opening CG skipped by option (state 0f, Confirm injected)
[quick-start] boot: opening CG finished or skipped (state 0f -> 10)
[quick-start] boot: title screen skipped programmatically (state 10 -> 11, no key input)
```

单存档自动读档时（开关 ON 或 OFF 的正常启动都会出现）：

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
不会再有 `splash:`、`overlay picture shown`、`external image loaded` 或
`thumbnail cache` 日志。如果日志出现 `unexpected ...` 或 `hook failed`，说明游戏
版本/入口指令不匹配，插件会放弃对应功能以避免崩溃。

## 构建与测试

需要 Python 3.10+ 和 ARM 交叉编译工具链。

- 首选 [Zig](https://ziglang.org/) **0.17.1**：把 `zig` 放进 `PATH`，或设置环境变量 `ZIG` 指向 `zig.exe`。
- `build.py` 保留了 `arm-none-eabi-gcc` 分支（`ARM_CC` 或 `PATH`），但只用 Zig 验证过。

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
- 当前代码为 **218/218** 项检查通过；共 **7 个函数入口 hook + 3 个内层分支 hook = 10 个 hook**。
- 测试覆盖：默认 OFF 与 CG 保留、Forge UI 点击 ON/OFF、16 字节偏好写入与 Flush、
  重启读取、损坏/截断回退、ON 时 CG 自动跳过并自动 Continue、CAPCOM 标志、健康提示、
  标题/主菜单程序化分支、零/单/多角色路由、Character Select 程序化确认、Continue
  读档加速、淡入淡出回调、挂载失败回退、输入掩码恢复。
- 测试同时断言插件不导出 `forge_onNvnInit` / `forge_onImGuiFreeRender`，也不导出
  旧图片入口；导入集合为 9 个 Forge 主机符号、2 个 ImGui 开关/文本函数和 5 个
  `nn::fs` sdmc 读写函数，共 16 个。
- 离线测试验证插件代码与补丁逻辑，但不能替代真机加载测试。v1.32 已在平板上验证。

## 当前版本文件

- NRO：**28,672** 字节
  - SHA-256：`06ffa200a1eb9be337920c5f4846534611ffd32840b28c68e4f576d03d547d67`
  - module id：`MHGU.QuickStart.v33`
  - 导入 16 个：9 个 Forge 主机函数；ImGui 的 `igCheckbox` / `igTextWrapped`；
    `nn::fs` 的 `MountSdCard` / `OpenFile` / `CreateFile` / `WriteFile` / `CloseFile`
  - Capstone 扫描：**0 条 VFP/NEON 指令**。
- `quickStart.zip`：**15,008** 字节
  - SHA-256：`23ce961bb307d72f4379fee928b7e41600ebe8dce8859715a194ef915737e57b`
  - 内容：`quickStart/说明.txt`、`quickStart/romfs/nativeNX/plugins/quick_start.nro`
- `说明.txt`：**11,002** 字节
  - SHA-256：`24e2e9fd665dc57cdd981e1ece9d2553e3a704c03b817b43c9a71bd200a93891`

## 文件结构

```text
MHGU-quickStart/
├─ README.md
├─ 说明.txt                          完整中文说明（随发布包分发）
├─ LICENSE
├─ .gitignore
├─ build.py                         构建脚本（ELF → NRO）
├─ requirements-dev.txt
├─ test_emulation.py                离线 Unicorn/Keystone 模拟测试
├─ src/
│  ├─ quick_start.c                 启动、自动读档与 Plugin UI 导出
│  ├─ skip_option.c                 默认 OFF 的开关、偏好持久化与英文复选框
│  ├─ title_skip.S                  内层分支 detour
│  ├─ nro_start.S                   NRO 入口 / MOD0 头
│  ├─ nro.ld                        链接脚本
│  └─ exports.map                   导出符号
└─ romfs/nativeNX/plugins/
   └─ quick_start.nro               编译好的插件（游戏实际读取）
```

不包含 `docs/`、`tests/`、`third_party/`、`splash_640x360.rgba`、图片解码源码、
启动图片或 `romfs/splash/`。

## 兼容性与已知限制

- 仅针对 **Android 版 MHGU 1.4.0 + Forge 2.0.0** 开发和实机验证；
  PC 版、其他游戏版本或真实 Forge 环境未测试。入口指令不匹配时插件会记录警告并
  不安装对应功能。
- 不提供启动图覆盖层：进入开场 CG 之前的黑屏保持原样，这是预期行为。
- 默认 OFF 时保留开场 CG；只有用户明确打开 `Skip opening movie` 才会跳过 CG。
  开关在下一次完全重启后生效。
- 联机：只跳过本地玩家的启动与读档过渡，不修改远程玩家；缩短读档等待是否影响
  联机同步未测试。
- 仅在自动进入 Continue 且恰好有 1 个有效存档时自动选槽和读档；多存档不替玩家
  选择，0 存档留在主菜单。
- 插件不修改存档、任务规则、奖励、HP 规则或猫车次数。

## License

代码采用 MIT License（见 [LICENSE](LICENSE)）。本版不包含或依赖任何第三方图片解码器。
Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有；本 mod 不包含游戏资源。

## English

**MHGU-quickStart** (plugin name: `quickStart`) is a Forge 2.0.0 plugin for Android MHGU Recomp
(Monster Hunter Generations Ultimate 1.4.0). It auto-skips the CAPCOM logo and health notice,
skips the title screen programmatically, enters the Main Menu, and speeds up Continue save loading.
With exactly one used save slot it automates Continue, Character Select and the "select this
character?" prompt through the game's own UI state machine, with no simulated A input. Zero saves
stay at the Main Menu; multiple saves leave slot selection to the player.

**v1.32 adds a `Skip opening movie` checkbox in Forge's Plugin UI.** It is OFF by default.
When OFF, the opening CG plays normally and can be skipped with A. When ON, the plugin gives
state 0x0F one temporary Confirm so the original CG handler runs its own skip; the existing title
skip and automatic save routing then continue automatically (one used slot gets a fully automatic
Continue/load, zero stays at the Main Menu, multiple still asks the player to pick a slot). The
checkbox saves immediately to the app-private `sdmc:/quickstart_options.bin` (not `savedata:/` or
a game save) and takes effect on the next full restart. A missing, invalid or truncated file falls
back to OFF. The startup-image feature removed in v1.31 remains gone: no overlay, no image decode,
no thumbnail cache and no user image reads. The NRO is 28,672 bytes, imports 16 functions, and has
zero VFP/NEON instructions. Offline tests: 218/218. Android MHGU 1.4.0 + Forge 2.0.0 is the only
tested environment.

The embedded game names and artwork remain the property of their respective owners; Monster
Hunter assets remain the property of Capcom.
