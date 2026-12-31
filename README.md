# MHGU-quickStart

MHGU（Monster Hunter Generations Ultimate）Android 版 Recomp 的 Forge 插件 **quickStart**：
跳过启动展示、在启动黑屏上显示截好的 MHGU 标题 logo、自动进入主菜单，并加速 Continue 读档。
v1.25 额外把单存档自动读档从“模拟按 A”改成了直接操作游戏自己的 Character Select UI 状态机。

- 项目名：**MHGU-quickStart**；mod / 安装文件夹名：**quickStart**
- 当前版本：**v1.25**（module id `MHGU.QuickStart.v26`）
- 目标游戏：MHGU **1.4.0**（Android 版 MHGU Recomp **1.2.1** 实机环境）
- 插件接口：Forge **2.0.0**
- 本仓库不包含游戏本体、ROM 或密钥，需自备正版游戏。

![启动覆盖图](docs/preview.png)

> 非官方粉丝作品，与 Capcom 没有任何关联。Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有。

## v1.25 功能

| 功能 | 行为 |
|---|---|
| 跳过启动展示 | CAPCOM 标志与健康提示自动送走；标题画面 `0x10` 用内层分支 hook 直接进主菜单，不注入 Confirm；开场 CG 保留，玩家可按 A 跳过 |
| 启动 logo 覆盖图 | 启动黑屏期间用 Forge ImGui 覆盖层绘制内置 640×360 RGBA 的蓝底 MHGU logo；进入 CG 后不再显示，标题/主菜单阶段不残留 |
| 零按键自动读档 | 仅当存档头部显示 **恰好 1 个角色槽** 时启用：自动 Continue、自动选中唯一槽位；Character Select 的确认分支由内层 hook 强制进入，随后直接给消息窗口写入“是”的结果，不再向输入掩码注入 A，也没有 20 帧一次、最多 12 次的按键脉冲 |
| 无角色/多角色安全 | 0 个角色：留在主菜单自己选 New Game；多个角色：自动进入 Continue，但存档槽选择完全留给玩家；两种情况都不自动确认 |
| Continue 读档加速 | 跳过摆 pose、288 帧计时、读档过渡淡入淡出和音频淡出等待，之后仍由游戏完成真正的角色/场景读取 |

保留 / 不做的内容：

- 不写存档；启动探测只读 `savedata:/system`（或备用 `system_backup`）的 0x2C 字节头部。
- 不覆盖、不修改任何游戏 ARC / 贴图 / GUI 资源；mod 的 `romfs` 里只有 NRO。
- 不把读档变成一次内存拷贝：游戏没有可直接调用的 `LoadSave(slot)` 公开入口，实际数据装载仍由游戏的状态机完成。
- 没有为了显示图片而增加启动等待。

## v1.25 变更：不再模拟按 A

v1.24 已经能自动打开并确认“是否选择此角色？”提示框，但实现方式是按下→释放→再按下的 Confirm 脉冲。
v1.25 找到了真正的确认链：

- Character Select 列表 UI 的确认判断位于运行时 `0x5E2A4C`：
  `tst r5,#0x2000` / `beq 0x5E2C18`。v1.25 在这里安装第三个内层分支 hook。
  自动读档命中 `helper=01` 且 `title+0x3d == 唯一槽位` 时，只在该帧置位函数局部的 A 变量并
  走到游戏自己的确认分支；不修改 `system+0x6BFC` 或 `sFestaPad`。UI 自己校验槽位并打开提示框。
- 提示框是共享 UI 对象 8 `cUIOWindowDialog`（vtable `0x1978E54`）。插件通过
  `*[main+0x1838BD8] -> manager+0x148 -> base+0x34 -> 对象[8]` 找到它，确认 vtable、状态和
  yes/no 模式后直接写入：`+0x54=1`（是）、`+0x58=0x2000`、`+0x6C=0`、`+0x4C=3`。
  Character Select UI 随后用原版 `0x85F270` 读取“是”，正常关闭提示框并执行确认副作用，
  helper 进入 03/04 读取流程。
- 正常路径不再出现 `Confirm pulse` 日志，也不会向输入掩码写入 A。日志应出现：

```text
auto-load single save: forcing Character Select confirm branch (helper=01 row=00 slot=00; no key input)
auto-load single save: answering Character Select prompt YES directly (helper=01 row=00 slot=00; no key input)
```

- v1.24 的脉冲实现保留为兜底：内层 hook 安装失败，或程序化路径 90 帧内没有完成时，才回退到
  `injecting Confirm in save list` / `Confirm pulse N`，并打印
  `programmatic Character Select path timed out; falling back to key pulses`。
- 没有角色数据时仍不会打开 Continue、不会进入 Character Select；离开 Continue 或到达标题完成状态后
  自动读档模式立即关闭，后续手动 Continue 完全恢复原版行为。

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

## 预期日志

启动时：

```text
[quick-start] installed: title=0087b544 fade=005f85fc transition=00739578 title_skip=0087bbec title_continue=0087d44c save_ui=00881f50 charselect_step=005e2a4c pose_skip=1 sound_skip=1
[quick-start] splash: overlay picture shown during the pre-opening black screen
[quick-start] boot: health notice skipped (state 0e -> 0f)
[quick-start] boot: opening CG reached (state 0f); auto-Confirm disabled, original A-skip active
[quick-start] boot: title screen skipped programmatically (state 10 -> 11, no key input)
```

单存档自动读档时：

```text
[quick-start] boot: save probe system size=5159100 flags=01/00/00 last_played=0 count=1
[quick-start] boot: save route: one save in slot 0 -> skip Main Menu, auto-Continue and auto-load
[quick-start] boot: auto-Continue opened (state 11 -> 13, single save auto-load armed)
[quick-start] boot: auto-load single save: forcing Character Select confirm branch (helper=01 row=00 slot=00; no key input)
[quick-start] boot: auto-load single save: answering Character Select prompt YES directly (helper=01 row=00 slot=00; no key input)
[quick-start] boot: auto-load single save: title sequence finished (state 1d, selected slot 00)
```

无角色或探测失败时只会进入 `Main Menu reached (state 11)`；多存档时显示
`saves -> skip Main Menu, open Continue save selection`，不出现 no key input 的自动确认行。

如果出现 `unexpected Character Select branch`、`Character Select branch hook failed`，
说明该游戏版本的指令与 v1.25 不匹配，插件会记录警告并回退到 v1.24 的脉冲方式。
如果出现 `unexpected title update` / `unexpected fade function` 等，则对应功能不会安装以免崩溃。

## 构建与测试

需要 Python 3.10+ 和 ARM 交叉编译工具链。

- 首选 [Zig](https://ziglang.org/) **0.17.1**：把 `zig` 放进 `PATH`，或设置环境变量 `ZIG` 指向 `zig.exe`。
- `build.py` 也保留了 `arm-none-eabi-gcc` 分支（`PATH` 中，或用 `ARM_CC` 指定）。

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
- 当前代码为 **279/279** 项检查通过；共 **7 个函数入口 hook + 3 个内层分支 hook = 10 个 hook**。
- 测试覆盖：启动跳过、开场 CG 保留、标题/主菜单程序化分支、存档探测与单/多/零角色路由、
  Character Select 的新内层 detour、直接写消息窗口 YES 的全流程、v1.24 脉冲兜底、
  Continue 读档加速、淡入淡出完成回调、覆盖层直接注册与旧 Forge 回退路径。
- 离线测试验证插件代码与补丁逻辑，但不能替代真机加载测试。

`tests/imgui_carrier_test.cpp` 是额外的桌面 ImGui 1.92 验证程序，用来确认
“额外注册的字体图集纹理”会进入 `dd->Textures`、绘制命令能通过 `_TexData->TexID`
解析到后端纹理 ID、连续多帧保留、退出销毁正常。它需要 Forge / Android 端口使用的
ImGui 1.92 源文件（不随本仓库分发）；这个测试不属于 NRO 构建流程。

## 本次发布文件

- NRO：**954,368** 字节（含内置 640×360 RGBA 启动图片 921,600 字节）
  - SHA-256：`82e014c36d05810e039990b4494da80034b669bf7d2459d4eb3a56504ea8b0ea`
  - module id：`MHGU.QuickStart.v26`
- `quickStart.zip`：**658,846** 字节
  - SHA-256：`55422135d4a4b2307b868396a65868ce7992374c4848dab72d7d7c2395589ed3`
  - 内容：`quickStart/说明.txt`、`quickStart/romfs/nativeNX/plugins/quick_start.nro`
- 导入 21 个 Forge 2.0.0 符号；无 VFP/NEON 指令。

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
├─ splash_640x360.rgba              内嵌启动图的原始 RGBA 像素
├─ docs/
│  └─ preview.png                   启动覆盖图预览（640×360）
├─ tests/
│  └─ imgui_carrier_test.cpp        ImGui 1.92 载体纹理桌面验证（可选）
├─ src/
│  ├─ quick_start.c                 插件源码
│  ├─ title_skip.S                  内层分支 detour
│  ├─ splash_image.S                用 .incbin 嵌入启动图
│  ├─ nro_start.S                   NRO 入口 / MOD0 头
│  ├─ nro.ld                        链接脚本
│  └─ exports.map                   导出符号
└─ romfs/nativeNX/plugins/
   └─ quick_start.nro               编译好的插件（游戏实际读取）
```

## 兼容性与已知限制

- 仅针对 **Android 版 MHGU 1.4.0 + Forge 2.0.0** 开发和实机验证；
  PC 版、其他游戏版本或真实 Forge 环境未测试。入口指令不匹配时插件会记录错误并不安装对应功能。
- 启动图有两条路径：较新 Forge 可用 `forge_graphics_registerTexture` 直接注册 NVN 纹理；
 本机测试的 Android Forge 2.0.0 该调用是返回 0 的占位实现，插件会自动使用 ImGui 字体图集
  载体纹理回退。直接注册路径已在离线测试覆盖，但本机没有对应的较新环境做实机验证。
- 首次启动仍可能看到图片就绪前的原始黑屏（Forge 第一次 present / 回退纹理创建前）。
- 联机：只跳过本地玩家的启动与读档过渡，不修改远程玩家；缩短读档等待是否会影响联机同步未测试。
- 插件不修改存档、任务规则、奖励、HP 规则或猫车次数。

## License

代码采用 MIT License（见 [LICENSE](LICENSE)）。
Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有，不在 MIT 授权范围内；
`docs/preview.png` 与 NRO 内嵌的标题覆盖图仅作为本 mod 的启动展示素材使用。

## English

**MHGU-quickStart** (plugin name: `quickStart`) is a Forge 2.0.0 plugin for the Android MHGU Recomp
(Monster Hunter Generations Ultimate 1.4.0). It skips startup displays and the title-screen pause,
shows a cropped 640×360 MHGU title logo over the startup black screen, and speeds up Continue save loading.
The opening CG is preserved and can be skipped with A. With exactly one used save slot, v1.25 automates
Continue, Character Select and the "select this character?" prompt by driving the game's own UI state
machine (an interior branch hook plus a direct cUIOWindowDialog YES result), with no simulated A input.
Zero saves stay at the Main Menu; multiple saves leave slot selection to the player.
The NRO is built with Zig 0.17.1 and reproduced by `python build.py`. Offline tests: 279/279.
The title artwork remains the property of Capcom.
