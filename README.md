# MHGU-quickStart

MHGU（Monster Hunter Generations Ultimate）Android 版 Recomp 的 Forge 插件 **quickStart**：
跳过启动展示、在启动黑屏上显示启动图、自动进入主菜单，并加速 Continue 读档。
v1.25 把单存档自动读档从“模拟按 A”改成直接操作游戏自己的 Character Select UI 状态机；
v1.26 起把任意比例的 PNG/JPG/WebP 放进 mod 的 `romfs` 根目录，插件自己读取、解码并显示，
不再需要桌面工具、转 raw 或重新编译；v1.27 又在 Forge 菜单的 Plugin UI 里加入内置
图片浏览器，可以从 mod romfs 里直接点选启动图，保存后下次启动生效。

- 项目名：**MHGU-quickStart**；mod / 安装文件夹名：**quickStart**
- 当前版本：**v1.27**（module id `MHGU.QuickStart.v28`）
- 目标游戏：MHGU **1.4.0**（Android 版 MHGU Recomp **1.2.1** 实机环境）
- 插件接口：Forge **2.0.0**
- 本仓库不包含游戏本体、ROM 或密钥，需自备正版游戏。

![启动覆盖图](docs/preview.png)

> 非官方粉丝作品，与 Capcom 没有任何关联。Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有。

## v1.27 功能

| 功能 | 行为 |
|---|---|
| 跳过启动展示 | CAPCOM 标志与健康提示自动送走；标题画面 `0x10` 用内层分支 hook 直接进主菜单，不注入 Confirm；开场 CG 保留，玩家可按 A 跳过 |
| 启动覆盖图 | 默认在启动黑屏期间用 Forge 覆盖层绘制内置 640×360 RGBA 的蓝底 MHGU logo；可放 `splash.*` 自动加载，也可在 v1.27 的 Forge Plugin UI 里从 mod romfs 点选一张，下次启动生效 |
| 零按键自动读档 | 仅当存档头部显示 **恰好 1 个角色槽** 时启用：自动 Continue、自动选中唯一槽位；Character Select 的确认分支由内层 hook 强制进入，随后直接给消息窗口写入“是”的结果，不再向输入掩码注入 A，也没有 20 帧一次、最多 12 次的按键脉冲 |
| 无角色/多角色安全 | 0 个角色：留在主菜单自己选 New Game；多个角色：自动进入 Continue，但存档槽选择完全留给玩家；两种情况都不自动确认 |
| Continue 读档加速 | 跳过摆 pose、288 帧计时、读档过渡淡入淡出和音频淡出等待，之后仍由游戏完成真正的角色/场景读取 |

## v1.27 新增：在 Forge 菜单里选图

游戏内按 Android 返回键或点齿轮进入 Settings，再依次打开
**Mods & Cheats → Forge menu (plugins) → Plugin UI**，找到
`Startup splash image (quickStart)` 区域：

1. 点 `Browse images in mod romfs...` 打开插件内置浏览器。它从 `app:/` 开始
   （游戏 RomFS 与所有已启用 mod 的 `romfs` 合并视图），只显示文件夹和
   `.png` / `.jpg` / `.jpeg` / `.webp`，扩展名不区分大小写。
2. 点 `[dir] ...` 进入文件夹；用 `Up one folder` 返回、`Refresh` 重新扫描、
   `Close` 收起。每个文件夹最多显示前 256 项；Forge 窗口放不下时用手指拖动滚动。
3. 点 `[img] ...` 立即保存路径，**完全退出并重开游戏**后生效。当前这次启动不会中途换图。
4. 选过图后会显示所选路径与 `Use automatic splash / built-in logo`；点它清除偏好，
   恢复 v1.26 的自动命名规则。

**图片仍需先放进 mod 的 `romfs`**，例如 `mods/quickStart/romfs/pictures/my_splash.png`。
Forge 2.0.0 没有把 Android 原生文件选择器/相册暴露给插件，所以浏览器不是手机相册，
也不能浏览 SD 卡任意文件夹；请先用手机文件管理器或 USB 把图片放进 mod 的 `romfs`。

**加载优先级**：保存的路径 → 自动候选 `splash.png` → `splash.jpg` → `splash.jpeg` →
`splash.webp` → `splash` → `overlay.*` → 内嵌默认图。保存的图片能打开、读取并解码时
就用它；被删除、读取失败、尺寸超限或解码失败时记录原因并继续自动候选。没有保存
路径时完全沿用 v1.26 的自动规则。

**偏好位置**：`sdmc:/quickstart_splash.txt`，本机 Android 实际路径为
`/sdcard/Android/data/com.mhgu.recomp/files/MHGURecomp/save/sdcard/quickstart_splash.txt`。
它是插件的偏好文件，**不是游戏存档，不写入 `savedata:/`**，不打开或修改游戏存档。
第一次选图时由插件创建（1024 字节、NUL 结尾）；清除选择把首字节写为 0。它位于
应用数据目录而不在 mod 的 `romfs`，所以更新 NRO 或重装 mod 不会清掉已选图片。

界面使用英文，避免 Forge 字体缺少中文字形时无法显示。实现上新增了 5 个 ImGui
控件导入，并通过游戏 SDK 的 8 个 `nn::fs` 符号枚举目录、读写偏好文件；文件写入
设置了 `WriteOption::Flush`，避免未刷新的句柄在关闭时触发 SDK 中止。

平板实机已验证：浏览器看到 `app:/` 下的 `pictures` 文件夹和 `green.jpg`、`blue.webp`、
`red_green_blue.png`，进入/返回目录正常；分别选择三种图片，保存后重启显示对应启动图；
清除选择后恢复自动模式；删除所有测试图片后重启回退内嵌默认 logo，进程无 abort。
最终构建验证了已保存路径的启动显示、清除和删图回退；离线测试 311/311 通过。

## v1.26 新增（历史）：把图片放进 `romfs` 就行

不需要桌面工具、不需要转 raw、不需要重新编译。把一张图片放进 mod 的 `romfs`
根目录（和 `nativeNX` 文件夹同级）：

```text
mods/quickStart/romfs/splash.png
mods/quickStart/romfs/splash.jpg
mods/quickStart/romfs/splash.jpeg
mods/quickStart/romfs/splash.webp
mods/quickStart/romfs/splash          （无扩展名也可以，按内容识别）
```

插件在启动时通过 Forge 的 `app:/` 读取（Forge 2.0.0 会把 mod 的 `romfs` 层叠到游戏
RomFS 上），自己解码并显示。

- **支持格式**：PNG、JPEG、WebP（有损/无损均可）。PNG/JPEG 用 `stb_image`，
  WebP 用 libwebp 1.3.2 的 decoder-only 源码。
- **任意比例**：保持比例缩到 640×360 内，目标区域居中；非 16:9 的部分用全透明
  像素补边，不裁切、不拉伸。
- **候选顺序**：`splash.png` → `splash.jpg` → `splash.jpeg` → `splash.webp` →
  `splash` → `overlay.png` → `overlay.jpg` → `overlay.jpeg` → `overlay.webp` →
  `overlay`。使用第一个能打开且能解码的文件，多个文件同时存在时只取第一个。
- **限制**：文件大小 ≤ 32 MiB，宽、高分别 ≤ 8192，总像素 ≤ 16,000,000。
  读不到、尺寸超限或解码失败时记录原因并回退内嵌默认 logo，不会阻断启动。
- **只读**：不改 NRO、不写存档、不改游戏资源。删掉图片后恢复内嵌默认 logo。
- **重新启动**：启动图只在启动阶段读取一次，换图后需要完全退出并重开游戏。
- **EXIF**：当前不处理 JPEG 的 EXIF 方向标记；手机照片方向不对时请先在相册中
  旋转并另存。
- **速度**：解码在启动时同步进行；分辨率越高，启动等待越久。建议优先使用
  1280×720 或 1920×1080。
- **旧工具**：之前的“换覆盖图”桌面工具只支持到 v1.25（module v25/v26），
  对 v1.26 的 v27 会拒绝写入；v1.26 起不需要它。

![外部 PNG 实机截图](docs/custom_splash_example.png)

> 平板实机：把 1280×720 的 PNG 放到 `romfs/splash.png`，启动黑屏显示外部图。
> 本机 Android Forge 2.0.0 的 `forge_graphics_registerTexture` 返回 0，实际走的是
> ImGui 载体纹理回退；直接 NVN 注册路径也在离线测试中验证，两条路径都使用外部解码结果。

技术细节：

- 外部 PNG/JPEG/WebP 解码器和缩放代码用软浮点、无 SIMD 构建；最终 ELF 经
  Capstone 扫描为 **0 条 VFP/NEON 指令**（Forge 用解释器执行插件代码）。
- NRO 在 v1.26 的 21 个 Forge 符号基础上，v1.27 新增 5 个 ImGui 控件接口和
  8 个游戏 SDK `nn::fs` 符号，共导入 **34 个**。后 8 个不是 Forge HLE 函数，
  由 Forge 从已加载的 sdk NSO 解析。
- 外部图解码到插件 BSS 的 640×360 RGBA 缓冲（921,600 字节），成功后才复用为
  NVN 纹理或 ImGui 载体纹理的来源。默认内嵌图仍完整保留。

启动成功日志：

```text
[quick-start] splash: external image loaded: app:/splash.png (1280x720 -> 640x360 fit; no key input)
```

没有图片或图片不可用时：

```text
[quick-start] splash: no usable external splash.png/.jpg/.webp under app:/; using embedded image
```

失败原因可能是 `could not be decoded; using embedded image`，或
`is WxH; max is ...; using embedded image`。图片不可用时自动继续使用内嵌 logo。
v1.27 选择并保存后，启动时还会出现：

```text
[quick-start] splash: saved image preference: app:/pictures/red_green_blue.png
```

清除选择时会记录 `saved image preference set to (automatic)`。

## v1.25 历史：不再模拟按 A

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

保留 / 不做：

- 不写存档；启动探测只读 `savedata:/system`（或备用 `system_backup`）的 0x2C 字节头部。
- 不覆盖、不修改任何游戏 ARC / 贴图 / GUI 资源；mod 的 `romfs` 默认只有 NRO 和说明。
- 不把读档变成一次内存拷贝：游戏没有可直接调用的 `LoadSave(slot)` 公开入口，实际数据装载仍由游戏的状态机完成。
- 没有为图片或开场添加人为等待；外部图解码需要实际 CPU 时间。

## 安装

1. 从 [Releases](https://github.com/Smashelbow/MHGU-quickStart/releases/latest) 下载 `quickStart.zip`。
2. 通过 mod 管理器导入，或解压到游戏使用的 `mods` 目录。最终路径应为：

   ```text
   mods/quickStart/romfs/nativeNX/plugins/quick_start.nro
   mods/quickStart/说明.txt
   ```

3. 可选：在 `mods/quickStart/romfs/` 根目录放一张 `splash.png`、`splash.jpg` 或
   `splash.webp`，即可按自动规则替换默认启动图（不用改 NRO，也不用重新编译）。
   注意是 `romfs` 根目录，不是 `quickStart` 根目录。也可以把图片放在 `romfs`
   的任意子目录，启动游戏后在 Forge 的 Plugin UI 用 v1.27 的浏览器点选。
4. **完全关闭并重新打开游戏**（只回到标题不算重启）。
5. 使用多个 mod 时，确保 `mods/load_order.txt` 中包含 `quickStart`，或通过 mod 管理器启用。

仓库根目录也可以直接作为 mod 文件夹使用（游戏只读取 `romfs/` 里的 NRO；源码、文档和
`third_party/` 不会参与加载）。

卸载：删除 `mods/quickStart` 文件夹（或停用该 mod）并重新启动游戏。

## 预期日志

启动时：

```text
[quick-start] installed: title=0087b544 fade=005f85fc transition=00739578 title_skip=0087bbec title_continue=0087d44c save_ui=00881f50 charselect_step=005e2a4c pose_skip=1 sound_skip=1
[quick-start] splash: external image loaded: app:/splash.png (1280x720 -> 640x360 fit; no key input)
[quick-start] splash: overlay picture shown during the pre-opening black screen
[quick-start] boot: health notice skipped (state 0e -> 0f)
[quick-start] boot: opening CG reached (state 0f); auto-Confirm disabled, original A-skip active
[quick-start] boot: title screen skipped programmatically (state 10 -> 11, no key input)
```

没有外部图时，用 `no usable external ...; using embedded image` 替换上面的
`external image loaded` 行；仍然会显示内嵌默认 logo。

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
- `build.py` 保留了 `arm-none-eabi-gcc` 分支（`ARM_CC` 或 `PATH`），但 v1.27 只用 Zig 验证过。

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
- 当前代码为 **311/311** 项检查通过；共 **7 个函数入口 hook + 3 个内层分支 hook = 10 个 hook**。
- 测试覆盖：启动跳过、开场 CG 保留、标题/主菜单程序化分支、存档探测与单/多/零角色路由、
  Character Select 的新内层 detour、直接写消息窗口 YES 的全流程、v1.24 脉冲兜底、
  Continue 读档加速、淡入淡出完成回调、覆盖层直接注册与旧 Forge 回退路径。
- v1.26 新增测试：外部 PNG、无损 WebP、有损 WebP、JPEG 的 `app:/` 读取、解码、640×360
  比例适配、透明补边、候选顺序、坏图回退、NVN 纹理存储指向外部缓冲、ImGui 载体复制
  外部缓冲，以及 `app:/` 打开不污染存档探测计数。
- v1.27 新增测试：要求导出 `forge_onImGuiRender`，并在按钮桩返回 0 时调用一次菜单
  回调，确认安全返回、不打开未初始化的目录视图。目录枚举、图片点选、偏好保存与
  重启加载由平板实机验证。
- 离线测试验证插件代码与补丁逻辑，但不能替代真机加载测试。v1.26/v1.27 已用平板
  分别验证 PNG、JPG、WebP 外部图及 v1.27 的 Forge 内选图。

`tests/imgui_carrier_test.cpp` 是额外的桌面 ImGui 1.92 验证程序，用来确认
“额外注册的字体图集纹理”会进入 `dd->Textures`、绘制命令能通过 `_TexData->TexID`
解析到后端纹理 ID、连续多帧保留、退出销毁正常。它需要 Forge / Android 端口使用的
ImGui 1.92 源文件（不随本仓库分发）；这个测试不属于 NRO 构建流程。

## 当前版本文件

- NRO：**1,114,112** 字节（含内置 640×360 RGBA 启动图片 921,600 字节，以及
  PNG/JPEG/WebP 解码器和 921,600 字节外部图工作缓冲）
  - SHA-256：`afc6b533cb6179f570f04782dde885ff5bbb3a2e78f0bd66faafcdb5ee6bc3e6`
  - module id：`MHGU.QuickStart.v28`
  - 导入 34 个符号（21 个 Forge 2.0.0 + 5 个 ImGui 控件 + 8 个 SDK `nn::fs`）；
    无 VFP/NEON 指令。
- `quickStart.zip`：**743,882** 字节
  - SHA-256：`aa348182d95343b4b2f698e791c2a73381e00f7433864c860ac35b44a1b5b5af`
  - 内容：`quickStart/说明.txt`、`quickStart/romfs/nativeNX/plugins/quick_start.nro`
- `说明.txt`：**61,900** 字节
  - SHA-256：`a0884ce4300a7bbcf1e01a3a2d7667e0fa3c2f2840ea9c14d37ce9c539b0dfec`
- 外部图是可选文件，不包含在上面的 zip 中；NRO 本身仍带有内嵌默认 logo。

## 文件结构

```text
MHGU-quickStart/
├─ README.md
├─ 说明.txt                          完整中文说明（随发布包分发）
├─ LICENSE
├─ .gitignore
├─ build.py                         构建脚本（ELF → NRO，含解码器）
├─ requirements-dev.txt
├─ test_emulation.py                离线 Unicorn/Keystone 模拟测试
├─ splash_640x360.rgba              内嵌启动图的原始 RGBA 像素
├─ docs/
│  ├─ preview.png                   默认启动覆盖图预览
│  └─ custom_splash_example.png     外部 PNG 平板实机截图（1280×802）
├─ tests/
│  └─ imgui_carrier_test.cpp        ImGui 1.92 载体纹理桌面验证（可选）
├─ src/
│  ├─ quick_start.c                 插件源码
│  ├─ image_decode.c                外部图读取、PNG/JPEG/WebP 解码与缩放
│  ├─ splash_picker.c               v1.27 Forge 内目录浏览与选图
│  ├─ splash_store.c                v1.27 偏好文件读写
│  ├─ title_skip.S                  内层分支 detour
│  ├─ splash_image.S                用 .incbin 嵌入默认启动图
│  ├─ nro_start.S                   NRO 入口 / MOD0 头
│  ├─ nro.ld                        链接脚本
│  ├─ exports.map                   导出符号
│  └─ freestanding_include/         解码器用的最小标准头
├─ third_party/
│  ├─ README.md                     第三方来源与许可说明
│  ├─ stb_image.h                   stb_image（Public Domain / MIT）
│  └─ libwebp-1.3.2/                libwebp 1.3.2 解码所需源码（BSD-3-Clause）
└─ romfs/nativeNX/plugins/
   └─ quick_start.nro               编译好的插件（游戏实际读取）
```

## 兼容性与已知限制

- 仅针对 **Android 版 MHGU 1.4.0 + Forge 2.0.0** 开发和实机验证；
  PC 版、其他游戏版本或真实 Forge 环境未测试。入口指令不匹配时插件会记录错误并不安装对应功能。
- 启动图有两条路径：较新 Forge 可用 `forge_graphics_registerTexture` 直接注册 NVN 纹理；
  本机测试的 Android Forge 2.0.0 该调用是返回 0 的占位实现，插件会自动使用 ImGui 字体图集
  载体纹理回退。直接注册路径已在离线测试覆盖，外部图在两条路径上都会使用；本机没有对应的
  较新环境做实机直接注册。
- 外部图只在第一次 NVN present 时读取一次；读不到、超限或解码失败会回退内嵌 logo。
  当前不应用 JPEG EXIF 旋转。超限数值：文件 ≤32 MiB、宽高 ≤8192、总像素 ≤16,000,000。
- v1.27 的浏览器只能浏览游戏 `app:/`（游戏 RomFS 与已启用 mod 的 `romfs` 合并视图），
  不是 Android 相册/原生文件选择器，也不能浏览 SD 卡其它目录。每个文件夹最多显示
  前 256 项；图片仍需先放进 mod 的 `romfs`。
- v1.27 的偏好文件在应用私有 SD 卡目录，不使用游戏存档目录，不修改 `savedata:/`。
- 首次启动仍可能看到图片就绪前的原始黑屏（Forge 第一次 present / 回退纹理创建前）。
- 联机：只跳过本地玩家的启动与读档过渡，不修改远程玩家；缩短读档等待是否会影响联机同步未测试。
- 插件不修改存档、任务规则、奖励、HP 规则或猫车次数。

## License

代码采用 MIT License（见 [LICENSE](LICENSE)）。
`third_party/stb_image.h` 使用 stb_image 自带的 Public Domain / MIT 双许可；
`third_party/libwebp-1.3.2/` 来自 libwebp 1.3.2，使用 BSD-3-Clause，见其中的
`COPYING`、`PATENTS`、`AUTHORS`。详情见 [third_party/README.md](third_party/README.md)。

Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有，不在 MIT 授权范围内；
`docs/preview.png` 与 NRO 内嵌的标题覆盖图仅作为本 mod 的启动展示素材使用。

## English

**MHGU-quickStart** (plugin name: `quickStart`) is a Forge 2.0.0 plugin for the Android MHGU Recomp
(Monster Hunter Generations Ultimate 1.4.0). It skips startup displays, shows a startup image on the
pre-opening black screen, enters the Main Menu automatically, and speeds up Continue save loading.
The opening CG is preserved and can be skipped with A. With exactly one used save slot, v1.25+
automates Continue, Character Select and the "select this character?" prompt by driving the game's
own UI state machine, with no simulated A input. Zero saves stay at the Main Menu; multiple saves
leave slot selection to the player.

v1.26 adds a simple custom splash image: drop an arbitrary-aspect-ratio PNG, JPEG, or WebP into
`mods/quickStart/romfs/` as `splash.png`, `splash.jpg`, or `splash.webp` (or `.jpeg` / extensionless
`splash`; `overlay.*` are aliases). The plugin reads it at startup through Forge's `app:/` layer,
decodes it with stb_image (PNG/JPEG) or libwebp 1.3.2 (WebP), fits it into 640×360 preserving aspect
ratio with transparent padding, and displays it. No desktop tool or rebuild is needed. Limits: file
≤ 32 MiB, width/height ≤ 8192, total pixels ≤ 16,000,000. Unreadable or invalid images fall back to
the embedded default logo. JPEG EXIF orientation is not applied.

v1.27 adds an in-game image picker to Forge's **Plugin UI**. In
`Settings -> Mods & Cheats -> Forge menu (plugins) -> Plugin UI`, use
`Startup splash image (quickStart)` and `Browse images in mod romfs...` to browse
`app:/` (the game's RomFS with enabled mods' `romfs` layered on top), then tap a
PNG/JPEG/WebP file. The selected path is saved immediately and takes effect on the
next full launch; `Use automatic splash / built-in logo` clears it. The saved
choice is tried first, then the v1.26 automatic names, then the embedded logo.
This is **not** Android's gallery/file picker: Forge 2.0.0 exposes no native picker,
so images must first be placed in the mod's `romfs` (for example
`mods/quickStart/romfs/pictures/my_splash.png`). The browser shows folders and
PNG/JPEG/WebP files only, at most 256 entries per folder, and the Forge window may
need finger-drag scrolling. The preference lives at `sdmc:/quickstart_splash.txt`
(the app's private SD-card area), not in `savedata:/`, and does not touch game save
files. The UI text is English to avoid missing Chinese glyphs.

The NRO is built with Zig 0.17.1 and reproduced by `python build.py`. Offline tests: 311/311.
The embedded and custom splash artwork remain the property of their respective owners;
Monster Hunter assets remain the property of Capcom.
