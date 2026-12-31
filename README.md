# MHGU-quickStart

MHGU（Monster Hunter Generations Ultimate）Android 版 Recomp 的 Forge 插件 **quickStart**：
跳过启动展示、在启动黑屏上显示启动图、自动进入主菜单，并加速 Continue 读档。
v1.25 把单存档自动读档从“模拟按 A”改成直接操作游戏自己的 Character Select UI 状态机；
v1.26 起支持外部启动图；v1.28 把图片集中到 mod 内专用的 `romfs/splash` 文件夹，
文件名任意，按目录枚举顺序取第一张可用图片；v1.29 修正非 16:9 屏幕上的拉伸问题，
最终按设备视口的实际宽高比居中裁切铺满；v1.30 增加按原图内容指纹校验的持久缩略图
缓存，第二次启动同一张图不用再解码。

- 项目名：**MHGU-quickStart**；mod / 安装文件夹名：**quickStart**
- 当前版本：**v1.30**（module id `MHGU.QuickStart.v31`）
- 目标游戏：MHGU **1.4.0**（Android 版 MHGU Recomp **1.2.1** 实机环境）
- 插件接口：Forge **2.0.0**
- 本仓库不包含游戏本体、ROM 或密钥，需自备正版游戏。

![启动覆盖图](docs/preview.png)

> 非官方粉丝作品，与 Capcom 没有任何关联。Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有。

## v1.30 功能

| 功能 | 行为 |
|---|---|
| 跳过启动展示 | CAPCOM 标志与健康提示自动送走；标题画面 `0x10` 用内层分支 hook 直接进主菜单，不注入 Confirm；开场 CG 保留，玩家可按 A 跳过 |
| 启动覆盖图 | 默认在启动黑屏期间用 Forge 覆盖层绘制内置 640×360 RGBA 的蓝底 MHGU logo；v1.30 从 mod 的 `romfs/splash/` 里按目录顺序取第一张可用图片，按原图内容指纹复用持久缩略图缓存，再按实际屏幕宽高比居中裁切铺满（不拉伸） |
| 零按键自动读档 | 仅当存档头部显示 **恰好 1 个角色槽** 时启用：自动 Continue、自动选中唯一槽位；Character Select 的确认分支由内层 hook 强制进入，随后直接给消息窗口写入“是”的结果，不再向输入掩码注入 A，也没有 20 帧一次、最多 12 次的按键脉冲 |
| 无角色/多角色安全 | 0 个角色：留在主菜单自己选 New Game；多个角色：自动进入 Continue，但存档槽选择完全留给玩家；两种情况都不自动确认 |
| Continue 读档加速 | 跳过摆 pose、288 帧计时、读档过渡淡入淡出和音频淡出等待，之后仍由游戏完成真正的角色/场景读取 |

## v1.30 新增：内容指纹缩略图缓存（沿用 v1.29 的专用文件夹和屏幕比例裁切）

不需要桌面工具、不需要转 raw、不需要重新编译。在 mod 里使用专用的 `romfs/splash`
文件夹（没有就新建），把图片直接放在里面：

```text
mods/quickStart/romfs/splash/my-picture.png
mods/quickStart/romfs/splash/any name
mods/quickStart/romfs/splash/无扩展名也可以
```

Forge 2.0.0 会把 mod 的 `romfs` 层叠到游戏 RomFS 上；插件启动时列举 `app:/splash/`，
按游戏返回的目录枚举顺序把其中的普通文件交给解码器，第一张可读取且成功解码的图片
就会被使用。

- **支持格式**：PNG、JPEG、WebP（有损/无损均可）。PNG/JPEG 用 `stb_image`，
  WebP 用 libwebp 1.3.2 的 decoder-only 源码。
- **内容指纹缩略图缓存**：首次成功解码后，把内容指纹（FNV-1a 32 位 + 原文件字节数）、
  原图宽高和 640×360 RGBA 缩略图写入应用私有缓存
  `sdmc:/quickstart_splash_cache_v2.bin`。之后启动仍读取并计算当前原图的内容指纹，
  但指纹和大小相同就直接复用缩略图，不再进行 PNG/JPEG/WebP 解码、缩放或内部裁切；
  显示时的屏幕比例 UV 裁切照常执行。指纹计算针对**裁切前的原图文件字节**，不是
  缩略图像素，因此外部裁切、压缩或重新保存后的新文件会失效并重新处理。
- **缓存匹配不比较文件名**：改名但内容相同仍命中；同名但内容换了会因指纹不同而
  重新解码并覆盖缓存。缓存只有一个条目。缓存缺失、损坏或写入失败时自动回退到
  正常同步解码，不会阻断启动；原始图片不会被修改。缓存不是游戏存档，位于插件
  应用私有目录，不写入 `savedata:/`。
- **实测速度**（2027-01-01，平板 TB322FC，v1.30）：1280×720 图缓存命中从扫描目录
  到读取缓存 **0.011 秒**（首次解码约 0.94 秒）；3040×1904、4,190,286 字节的原始
  PNG 命中 **0.128 秒**（首次同步解码约 7.4 秒）。首次使用某张图仍需要解码，
  第二次启动起才命中缓存。
- **只读专用文件夹**：只列举 `app:/splash/`（即 mod 的 `romfs/splash/`）；
  旧版放在 `romfs` 根目录的 `splash.*`、`overlay.*` 不再读取，也不递归子目录。
  没有该文件夹时回退内嵌默认 logo。
- **任意文件名**：不需要改名为 `splash.png`，也不要求扩展名是图片格式。插件按
  游戏返回的目录枚举顺序（不排序）逐个尝试普通文件，取第一张能读取并成功解码的
  图片；第一项打不开、不是图片或损坏时会继续下一项。多个有效图片同时存在时，
  用哪张由文件系统的目录顺序决定。每个文件夹最多检查前 256 个目录项。
- **按屏幕比例裁切**：先以 640×360（16:9）的内部纹理做铺满裁切，绘制时再按
  设备视口的实际宽高比从纹理中心裁切。屏幕比 16:9 窄（例如本机 3040×1904，
  约 1.597:1）时再裁左右，比 16:9 宽时再裁上下；最终整个视口铺满，图像像素宽高比
  与屏幕一致，不留透明边/黑边，也不拉伸。源图自身的透明像素保留，但插件不添加补边。
- **限制**：文件大小 ≤ 32 MiB，宽、高分别 ≤ 8192，总像素 ≤ 16,000,000。
  读不到、尺寸超限或解码失败时记录原因并尝试下一张；全部失败则回退内嵌默认 logo，
  不会阻断启动。
- **只读游戏内容**：不改 NRO、不写游戏存档、不改游戏资源；只额外写插件自己的
  应用私有缩略图缓存。删掉图片后恢复内嵌默认 logo。
- **重新启动**：启动图只在启动阶段读取一次，换图后需要完全退出并重开游戏。
- **EXIF**：当前不处理 JPEG 的 EXIF 方向标记；手机照片方向不对时请先在相册中
  旋转并另存。
- **速度**：首次解码在启动时同步进行，分辨率越高等待越久；命中缓存后只读原图
  计算指纹并读 640×360 缩略图。若想连首次等待也缩短，建议优先使用 1280×720 或
  1920×1080，而不是原生 3040×1904 截图。
- **旧工具**：之前的“换覆盖图”桌面工具只支持到 v1.25（module v25/v26）；
  本版不需要它。图片直接放进 `romfs/splash/` 即可。

本机 Android Forge 2.0.0 的 `forge_graphics_registerTexture` 返回 0，实际走的是
ImGui 载体纹理回退；直接 NVN 注册路径也在离线测试中验证，两条路径都使用同一份
外部解码结果。

技术细节：

- 外部 PNG/JPEG/WebP 解码器和缩放代码用软浮点、无 SIMD 构建；最终 ELF 经
  Capstone 扫描为 **0 条 VFP/NEON 指令**（Forge 用解释器执行插件代码）。
- NRO 共导入 **29 个**符号：原来的 21 个 Forge 符号，加 3 个游戏 SDK
  `nn::fs::OpenDirectory/ReadDirectory/CloseDirectory` 目录函数，再加 5 个
  `nn::fs::MountSdCard/CreateFile/OpenFile/WriteFile/CloseFile` 应用私有缓存
  读写函数（后 8 个不是 Forge HLE 函数，由 Forge 从已加载的 sdk NSO 解析）。
- 视口比例修正只使用整数指令：读取 `igGetMainViewport` 的原始 IEEE-754 尺寸，
  计算中心裁切的 UV 后传给 `ImDrawList_AddImage`；目标矩形仍是整个视口。
  v1.29 由此修正了 v1.28 在非 16:9 屏幕上整张纹理被拉伸的问题。
- 外部图解码到插件 BSS 的 640×360 RGBA 缓冲（921,600 字节），成功后才复用为
  NVN 纹理或 ImGui 载体纹理的来源。默认内嵌图仍完整保留。
- 缓存文件固定 921,628 字节：28 字节头（magic/version/原图宽高/FNV-1a 32 位指纹/
  原文件大小）+ 921,600 字节 640×360 RGBA。读取缓存使用 Forge `sdmc:` fs，写入
  使用游戏 SDK 的私有 SD 卡文件接口并显式 Flush；所有代码仍为整数/无 SIMD。

启动成功日志：

```text
[quick-start] splash: app:/splash: 1 entries
[quick-start] splash: external image loaded: app:/splash/my-picture.png (1280x720 -> 640x360 cover crop; no key input)
```

已经命中缓存时：

```text
[quick-start] splash: app:/splash: 1 entries
[quick-start] splash: thumbnail cache hit: app:/splash/my-picture.png (1280x720; content 0123abcd/123456 bytes; no decode)
```

没有图片或图片不可用时：

```text
[quick-start] splash: no usable image in app:/splash; using embedded image
```

失败原因可能是 `could not be decoded; skipped`，或
`is WxH; max is ...; skipped`；插件会继续尝试目录里的下一张，全部失败后回退内嵌 logo。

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

3. 可选：新建 `mods/quickStart/romfs/splash/`，把任意文件名的图片放进去，即可替换
   默认启动图（不用改 NRO，也不用重新编译）。多张图片时按目录枚举顺序取第一张
   可解码的。注意是 `romfs/splash/`，不是 `quickStart` 根目录，也不是 `romfs` 根目录。
4. **完全关闭并重新打开游戏**（只回到标题不算重启）。
5. 使用多个 mod 时，确保 `mods/load_order.txt` 中包含 `quickStart`，或通过 mod 管理器启用。

仓库根目录也可以直接作为 mod 文件夹使用（游戏只读取 `romfs/` 里的 NRO；源码、文档和
`third_party/` 不会参与加载）。

卸载：删除 `mods/quickStart` 文件夹（或停用该 mod）并重新启动游戏。

## 预期日志

启动时：

```text
[quick-start] installed: title=0087b544 fade=005f85fc transition=00739578 title_skip=0087bbec title_continue=0087d44c save_ui=00881f50 charselect_step=005e2a4c pose_skip=1 sound_skip=1
[quick-start] splash: app:/splash: 1 entries
[quick-start] splash: external image loaded: app:/splash/my-picture.png (1280x720 -> 640x360 cover crop; no key input)
[quick-start] splash: overlay picture shown during the pre-opening black screen
[quick-start] boot: health notice skipped (state 0e -> 0f)
[quick-start] boot: opening CG reached (state 0f); auto-Confirm disabled, original A-skip active
[quick-start] boot: title screen skipped programmatically (state 10 -> 11, no key input)
```

没有外部图时，用 `no usable image in app:/splash; using embedded image` 替换上面的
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
- `build.py` 保留了 `arm-none-eabi-gcc` 分支（`ARM_CC` 或 `PATH`），但 v1.30 只用 Zig 验证过。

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
- 当前代码为 **333/333** 项检查通过；共 **7 个函数入口 hook + 3 个内层分支 hook = 10 个 hook**。
- 测试覆盖：启动跳过、开场 CG 保留、标题/主菜单程序化分支、存档探测与单/多/零角色路由、
  Character Select 的新内层 detour、直接写消息窗口 YES 的全流程、v1.24 脉冲兜底、
  Continue 读档加速、淡入淡出完成回调、覆盖层直接注册与旧 Forge 回退路径。
- v1.28 新增测试：只打开专用 `app:/splash` 文件夹；任意文件名、无扩展名、空格和
  中文名；按目录顺序取第一张可解码图，首项不可用时继续；目录缺失回退内嵌图；
  PNG、无损/有损 WebP、JPEG 的真实解码；2×2 方图铺满四角且无透明边；4×8 高图的
  上下两端被裁掉、整张 640×360 画布变为中间红色；NVN 纹理存储指向外部缓冲、
  ImGui 载体复制外部缓冲，以及 `app:/` 打开不污染存档探测计数。
- v1.29 新增视口测试：3040×1904（比 16:9 窄）和 2560×1080（比 16:9 宽）时，
  `AddImage` 的目标矩形仍覆盖整个视口，但 UV 从纹理中心裁切；断言最终可见区域
  宽高比等于视口宽高比。
- v1.30 新增缓存测试：首次解码写入缓存头与 640×360 缩略图；内容与文件名不变时
  第二次启动读取缓存像素且不重新解码、不重写；改名但内容相同仍命中；同名但内容
  换成另一张图时重新解码并覆盖缓存；缓存写入使用应用私有 `sdmc:`，不触碰
  `savedata:/`。
- 离线测试验证插件代码与补丁逻辑，但不能替代真机加载测试。v1.30 已用平板验证
  3040×1904 屏幕按比例显示、不拉伸，并实测内容缓存命中：1280×720 图 0.011 秒，
  原 3040×1904/4.19 MB 图 0.128 秒，均不再进行图像解码。

`tests/imgui_carrier_test.cpp` 是额外的桌面 ImGui 1.92 验证程序，用来确认
“额外注册的字体图集纹理”会进入 `dd->Textures`、绘制命令能通过 `_TexData->TexID`
解析到后端纹理 ID、连续多帧保留、退出销毁正常。它需要 Forge / Android 端口使用的
ImGui 1.92 源文件（不随本仓库分发）；这个测试不属于 NRO 构建流程。

## 当前版本文件

- NRO：**1,114,112** 字节（含内置 640×360 RGBA 启动图片 921,600 字节、
  PNG/JPEG/WebP 解码器、921,600 字节外部图工作缓冲和内容指纹缓存支持）
  - SHA-256：`bf1ccab9393962eacf1157fa0f614056ca6ce39bd79170c86f9bf290d7a3f261`
  - module id：`MHGU.QuickStart.v31`
  - 导入 29 个符号：21 个 Forge 2.0.0 符号 + 3 个游戏 SDK `nn::fs` 目录函数 +
    5 个 `nn::fs` 应用私有缓存读写函数；无 VFP/NEON 指令。
- `quickStart.zip`：**745,113** 字节
  - SHA-256：`29d356568de59fca0717b6be366c6f15a9d7335be620f2843b219f32e3a3c0cf`
  - 内容：`quickStart/说明.txt`、`quickStart/romfs/nativeNX/plugins/quick_start.nro`、
    `quickStart/romfs/splash/`（空目录）
- `说明.txt`：**67,118** 字节
  - SHA-256：`219c7813b397299730f1d472ae3d52f8a43764b5cef8aa80e40c54caba888cc0`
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
│  └─ custom_splash_example.png     v1.26 历史外部 PNG 测试图（1280×802）
├─ tests/
│  └─ imgui_carrier_test.cpp        ImGui 1.92 载体纹理桌面验证（可选）
├─ src/
│  ├─ quick_start.c                 插件源码
│  ├─ image_decode.c                外部图读取、内容指纹、缓存查询、解码与铺满裁切
│  ├─ splash_source.c               专用 app:/splash 目录枚举
│  ├─ splash_cache.c                内容指纹持久缩略图缓存（应用私有 sdmc 文件）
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
└─ romfs/
   ├─ nativeNX/plugins/
   │  └─ quick_start.nro            编译好的插件（游戏实际读取）
   └─ splash/                       专用启动图文件夹（发布 zip 中含空目录）
```

## 兼容性与已知限制

- 仅针对 **Android 版 MHGU 1.4.0 + Forge 2.0.0** 开发和实机验证；
  PC 版、其他游戏版本或真实 Forge 环境未测试。入口指令不匹配时插件会记录错误并不安装对应功能。
- 启动图有两条路径：较新 Forge 可用 `forge_graphics_registerTexture` 直接注册 NVN 纹理；
  本机测试的 Android Forge 2.0.0 该调用是返回 0 的占位实现，插件会自动使用 ImGui 字体图集
  载体纹理回退。直接注册路径已在离线测试覆盖，外部图在两条路径上都会使用；本机没有对应的
  较新环境做实机直接注册。
- 外部图只在第一次 NVN present 时读取一次，只列举 `app:/splash`（mod 的
  `romfs/splash/`），按目录枚举顺序检查前 256 项，文件名/扩展名任意，取第一张
  可读取并成功解码的图片。图片先铺满 640×360 的内部纹理，绘制时再按实际视口
  宽高比从中心裁切，最终铺满整个屏幕。非 16:9 屏幕会比 16:9 多裁一些，但不补边、
  不拉伸，可见图像宽高比与屏幕一致。
  目录缺失、全部不可用或超限时回退内嵌 logo；当前不应用 JPEG EXIF 旋转。
  超限数值：文件 ≤32 MiB、宽高 ≤8192、总像素 ≤16,000,000。
- 缩略图缓存位于应用私有 `sdmc:/quickstart_splash_cache_v2.bin`（本机实际路径在
  `Android/data/com.mhgu.recomp/files/MHGURecomp/save/sdcard/` 下），**不是游戏存档**，
  不写 `savedata:/`。缓存键是裁切前原图文件的 FNV-1a 32 位内容指纹 + 原文件字节数，
  不使用文件名作为键；改名但内容相同仍命中，同名换图或外部裁切/压缩后会失效重解。
  每次启动仍需读取原图计算指纹，命中后直接读取 640×360 缩略图，不再解码；首次使用
  某张图、缓存缺失、损坏或不可写时仍走原来的同步解码/裁切流程，最多只是等待较久，
  不会阻断启动。实测 3040×1904/4.19 MB 原图命中约 0.128 秒，首次解码约 7.4 秒。
- 首次使用某张图片或缓存不可用时，仍可能看到图片就绪前的原始黑屏（Forge 第一次
  present / 回退纹理创建前）。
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

v1.28 introduced a dedicated custom-splash folder, `mods/quickStart/romfs/splash/`. Put images
directly in that folder with any filename (the extension is not required). The plugin enumerates
`app:/splash/` and tries regular files in directory order without sorting; the first file that can
be read and decoded is used. Up to the first 256 directory entries are considered. Files left in
the old `romfs` root under `splash.*` / `overlay.*` are no longer read. No Forge browser, desktop
tool, or rebuild is needed. PNG/JPEG use stb_image and WebP uses libwebp 1.3.2; the image is scaled
to cover the whole 640×360 canvas and center-cropped. v1.29 fixes stretching on non-16:9 displays:
when drawing, the full viewport receives a texture-UV rectangle center-cropped to the viewport's
actual aspect ratio. Screens narrower than 16:9 (such as this tablet's 3040×1904) crop a little
more at the sides, wider screens crop at the top and bottom, and the final image covers the whole
screen with no bars and no stretching. Limits: file ≤ 32 MiB, width/height ≤ 8192, total pixels
≤ 16,000,000. Missing folders, unreadable files or invalid images fall back to the embedded
default logo. JPEG EXIF orientation is not applied.

v1.30 adds a persistent 640×360 thumbnail cache keyed by the **content of the original file**,
not its filename: a fast FNV-1a 32-bit fingerprint plus source byte size, computed before any
decode or crop. On a later launch the plugin still reads and fingerprints the selected source
file; a match loads the cached RGBA thumbnail with no image decoding, scaling, or internal crop
(viewport-aspect UV cropping at draw time still applies). Renaming a file with unchanged content
still hits; replacing content under the same name, or externally cropping/re-saving the image,
invalidates the cache. Only one entry is kept. It lives in app-private
`sdmc:/quickstart_splash_cache_v2.bin`, never in `savedata:/`, and is not a game save. A missing,
corrupt, or unwritable cache falls back to normal decoding without blocking startup. Measured on
the tablet: a 1280×720 hit took 0.011 s (first decode 0.94 s); the original 3040×1904, 4.19 MB
PNG hit took 0.128 s (first decode about 7.4 s).

The NRO is built with Zig 0.17.1 and reproduced by `python build.py`. Offline tests: 333/333.
The embedded and custom splash artwork remain the property of their respective owners;
Monster Hunter assets remain the property of Capcom.
