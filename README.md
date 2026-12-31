# MHGU-quickStart

MHGU（Monster Hunter Generations Ultimate）Android 版 Recomp 的 Forge 插件 **quickStart**：
跳过启动展示、可选跳过开场动画、在启动黑屏上显示启动图、自动进入主菜单，并加速 Continue 读档。

- 项目名：**MHGU-quickStart**；mod / 安装文件夹名：**quickStart**
- 当前版本：**v1.34**（tag `v1.34.0`，module id `MHGU.QuickStart.v35`）
- 发布页：<https://github.com/Smashelbow/MHGU-quickStart/releases/tag/v1.34.0>
- 目标游戏：MHGU **1.4.0**（Android 版 MHGU Recomp **1.2.1** 实机环境）
- 插件接口：Forge **2.0.0**
- 本仓库不包含游戏本体、ROM 或密钥，需自备正版游戏。

![启动覆盖图（内嵌默认图示例）](docs/preview.png)

> 非官方粉丝作品，与 Capcom 没有任何关联。Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有。

## v1.34 修复：4K RGBA PNG 低内存原地解滤波

平板上的这张 4K 图实际为 **3040×1904、8 位 RGBA、4,256,057 字节的 PNG**
（`romfs/splash/Screenshot_20270101-064958.png`）。v1.33 解码时，PNG 解压后的 RGBA
缓冲和过滤后的 RGBA 输出缓冲各需 23,152,640 字节，平板上第二次 `igMemAlloc` 返回
失败，`stb_image` 报 `outofmem`，插件只能跳过该图并回退内嵌默认图。

v1.34 对**非隔行、8 位、RGBA（PNG color type 6）**的 PNG 复用解压后的行缓冲区，
原地完成逐行解滤波并紧凑写回，不再申请第二份 23MB 像素缓冲；像素结果、居中裁切、
内容指纹和缩略图缓存内容不变。其他格式和其他 PNG 类型仍走原路径。

- v1.33 失败前耗时约 3.15 秒，然后回退内嵌图，没有生成该 4K 图的缓存。
- v1.34 启用低内存路径后的首次“扫描 → 解码并写缓存完成”约 **6.47 秒**，随后 4K 图
  可正常显示；后续启动不再解码。
- 缓存命中时，读取 4.25MB 原图 + 全文件 FNV-1a 指纹 + 读取 921KB 缩略图的 5 轮
  中位数为 **0.143 秒**。完整数据见下面的“4K 大图实测”。
- 平板最终安装 v1.34 后，启动阶段截取的覆盖层画面与用户放入的 4K 桌面截图一致，
  `[abort]` 为 0。
- 发布包附带一张可替换的样本启动图 `romfs/splash/mhgu_title.png`（640×360，
  蓝底 MHGU 标题图，581,886 字节，与内嵌默认图同一画面）。它只是示例，可保留、
  替换或删除；没有其它可用图片时仍回退内嵌默认图。

## v1.33：覆盖图恢复（v1.34 继续保留）

v1.33 恢复了 v1.30 的**完整启动图方案**：用户图片目录扫描、PNG/JPEG/WebP 解码、640×360
居中铺满裁切、按实际视口宽高比显示、内容指纹缩略图缓存、NVN 纹理和 ImGui 载体纹理回退。
它不是只恢复一张固定图片。

- **ON**：从第一次可用渲染开始，在开场 CG（标题状态 0x0F）之前显示启动图；到 0x0F 后
  立即隐藏。随后沿用 v1.32 的流程跳过 CG、按存档数量路由并自动读档。
- **OFF**：`forge_onNvnInit` 和 `forge_onImGuiFreeRender` 在入口立即返回，**不扫描
  `app:/splash`、不读取或写入缩略图缓存、不解码图片、不查询 NVN、不上传纹理、不创建
  ImGui 载体、不绘制覆盖矩形或图片**。v1.32 的开场 CG 保留行为不变。
- Forge Plugin UI 的复选框 **`Skip opening movie`** 及 16 字节偏好文件保持不变；默认
  **OFF**，点击即保存，**下一次完全退出重开游戏才生效**。
- 启动图是可选的：`mods/quickStart/romfs/splash/` 里有可用图就使用；没有、目录缺失或
  全部不可用时回退内嵌默认图。旧的图片、`originals` 和旧缓存不要为了升级而删除。
- 本次实测使用平板已有图片 `romfs/splash/1767423734242.jpg`（1720×1080，971,639 字节）；
  v1.33 安装后的首次 ON 启动已命中 v1.30 留下的缩略图缓存，日志为 `thumbnail cache hit`，
  没有重新解码。首次遇到一张新图仍需要同步解码，之后命中缓存只比较内容指纹和读缩略图。

## 可靠基线：v1.32（完全无图片代码）

- 本地发布仓库保留分支 **`v1.32-reliable`**，指向 commit `11ccf66`（v1.32）。
- v1.32 发布包备份在 `C:\gu\quickStart-v1.32-reliable.zip`，SHA-256
  `23ce961bb307d72f4379fee928b7e41600ebe8dce8859715a194ef915737e57b`。
- v1.32 的 NRO 为 28,672 字节，SHA-256
  `06ffa200a1eb9be337920c5f4846534611ffd32840b28c68e4f576d03d547d67`，module id
  `MHGU.QuickStart.v33`，16 个导入，完全不含图片代码、解码器、覆盖层或缓存。
- v1.34 已于 2027-01-01 发布（tag `v1.34.0`）；v1.28–v1.33 为未单独发布到
  GitHub 的中间版本。GitHub 最新正式发布为 v1.34.0，此前为 v1.25.0。

## 功能

| 功能 | 行为 |
|---|---|
| 跳过启动展示 | CAPCOM 标志与健康提示自动送走；标题画面 `0x10` 用内层分支 hook 直接进主菜单，不注入 Confirm |
| 可选跳过开场动画 | Forge Plugin UI 的 `Skip opening movie` 默认 OFF，保留开场 CG；ON 时给 0x0F 一次临时 Confirm，让原版 CG handler 自己跳过，并继续自动读档流程 |
| 启动覆盖图（仅 ON） | ON 时在 0x0F 前的启动黑屏显示用户图或内嵌默认图；OFF 时不读图、不解码、不缓存、不画覆盖层 |
| 零按键自动读档 | 仅当存档头部显示 **恰好 1 个角色槽** 时启用：自动 Continue、自动选中唯一槽位；Character Select 的确认分支由内层 hook 强制进入，随后直接给消息窗口写入“是”的结果 |
| 无角色/多角色安全 | 0 个角色：留在主菜单自己选 New Game；多个角色：自动进入 Continue，但存档槽选择完全留给玩家；两种情况都不自动确认 |
| Continue 读档加速 | 跳过摆 pose、288 帧计时、读档过渡淡入淡出和音频淡出等待，之后仍由游戏完成真正的角色/场景读取 |

补充说明：

- 开关默认 OFF 时，开场 CG 不自动跳过、不注入/屏蔽输入、不改计时器；玩家仍按 A 正常
  跳过，覆盖图也不会出现。ON 时只临时给 Confirm，CG 计时器仍不被修改，原版 handler
  完成自己的跳过与清理；输入更新后恢复。
- v1.24 的 Confirm 脉冲仅作为内层 hook 不可用或程序化路径超时的兜底。
- 单存档自动读档离开 Continue 后立即关闭；之后手动 Continue 恢复原版选档行为。

## 启动图：`romfs/splash`

不需要桌面工具、转 raw 或重新编译。在 mod 里使用专用文件夹（没有就新建），把图片放进去：

```text
mods/quickStart/romfs/splash/mhgu_title.png   # 发布包附带的可替换样本
mods/quickStart/romfs/splash/my-picture.png
mods/quickStart/romfs/splash/any name
mods/quickStart/romfs/splash/无扩展名也可以
```

Forge 2.0.0 会把 mod 的 `romfs` 层叠到游戏 RomFS 上；插件 ON 时列举 `app:/splash/`，
按游戏返回的目录枚举顺序把普通文件交给解码器，第一张能读取且成功解码的图片就会被使用。
发布包自带的 `mhgu_title.png` 是 640×360 的 MHGU 标题图样本，可保留、替换或删除。
如果 `romfs/splash/` 里已经有自己的图片，不要同时保留样本图，避免多张有效图改变实际选中的图片。

- **支持格式**：PNG、JPEG、WebP（有损/无损）。PNG/JPEG 用 `stb_image`，WebP 用
  libwebp 1.3.2 的 decoder-only 源码。
- **任意文件名**：不要求扩展名是图片格式；第一项打不开、不是图片或损坏时继续下一项。
  多个有效图时实际使用哪张由文件系统目录顺序决定。每个文件夹最多检查前 256 项。
- **只读专用文件夹**：只列举 `app:/splash/`；`romfs` 根目录旧版的 `splash.*`、`overlay.*`
  不再读取，也不递归子目录。没有该文件夹时回退内嵌默认图。
- **按屏幕比例裁切**：先以 640×360（16:9）内部纹理铺满并居中裁切，绘制时再按设备视口
  实际宽高比从中心裁切 UV；最终整个视口铺满，图像不拉伸，不留透明边/黑边。源图透明
  像素按原样保留，但插件不添加补边。
- **内容指纹缩略图缓存**：首次成功解码后，把内容指纹（FNV-1a 32 位 + 原文件字节数）、
  原图宽高和 640×360 RGBA 缩略图写入应用私有
  `sdmc:/quickstart_splash_cache_v2.bin`。之后启动仍读取当前原图并计算指纹，但内容
  和大小相同就直接复用缩略图，不再解码、缩放或内部裁切；屏幕比例 UV 裁切照常执行。
  缓存只有一个条目，**不比较文件名**：改名内容相同仍命中，同名换图会失效重解。缓存不是
  游戏存档，不写入 `savedata:/`；缓存缺失、损坏或写入失败时自动回退到同步解码。
- **限制**：文件大小 ≤ 32 MiB，宽、高分别 ≤ 8192，总像素 ≤ 16,000,000；当前不处理
  JPEG EXIF 方向标记。读不到、尺寸超限或解码失败时会记录原因并尝试下一张；全部失败
  则回退内嵌图。图片只在启动时读取一次，换图后需要完全退出并重开游戏。
- **OFF 时**不会读取该目录或缓存，也不会修改任何原始图片。

实测速度参考（v1.30，1280×720 轻量图）：首次解码约 **0.94 秒**，之后内容哈希匹配、
缓存命中约 **0.011 秒**；3040×1904 大图首次约 **7.4 秒**，缓存命中约 **0.128 秒**。
这些是“扫描目录到图片处理/缓存读取”的数字，不是整次启动时间；本次 v1.33 的整次启动
对比见下节。

## 启动耗时对比（2027-01-01，同一台平板）

测量环境：MHGU Recomp 1.2.1（Android）/ Forge 2.0.0 / 游戏 1.4.0。基线和 v1.33 均使用
同一开关 ON、同一存档状态。每轮先 force-stop，等 1 秒，清空 logcat；用设备 `date` 记录
启动命令前时间；`monkey` 启动；轮询带 epoch 时间戳的 logcat，直到出现
`[quick-start] boot: auto-Continue opened`。每个版本测 5 轮取中位数。统计包含游戏正常
启动、其他插件加载和 Forge 框架，不是纯图片处理时间。

- **无覆盖层基线**：平板当时仍安装 v1.32 **完全无图片代码**的 NRO（28,672 字节，哈希
  `06ffa200...547d67`），在安装 v1.33 之前先测。
- **有覆盖层**：安装 v1.33 后，开关 ON，当前 1720×1080 JPEG 已命中 v1.30 留下的缩略图
  缓存；v1.33 首次 ON 启动日志确认 `thumbnail cache hit`（不重新解码）。随后用同一脚本
  再测 5 轮。

| 指标（秒） | v1.32 无图片代码：中位数 / 平均 / 范围 | v1.33 ON + 覆盖图缓存命中：中位数 / 平均 / 范围 | 中位数差 / 平均差 |
|---|---|---|---|
| Activity START → auto-Continue | **5.248** / 5.310 / 5.191–5.486 | **5.425** / 5.401 / 5.109–5.634 | **+0.177** / +0.091 |
| launch 命令 → auto-Continue | 5.412 / 5.474 / 5.356–5.648 | 5.585 / 5.559 / 5.273–5.779 | +0.173 / +0.085 |
| quickStart NRO 加载日志 → auto-Continue | 3.049 / 3.075 / 2.977–3.261 | 3.224 / 3.187 / 2.949–3.341 | +0.175 / +0.112 |

原始 5 轮（Activity START → auto-Continue，单位秒）：

- v1.32 无图片代码：`5.486 / 5.221 / 5.191 / 5.248 / 5.402`
- v1.33 ON + 覆盖图缓存命中：`5.634 / 5.352 / 5.487 / 5.109 / 5.425`

5 轮样本较少，存在正常启动波动；**+0.177 秒是整次启动的中位数差，不能全部归因于覆盖图**。
本次当前 1720×1080 图的 `option:` 到 `thumbnail cache hit:` 日志间隔为 **0.041 秒**
（含目录扫描、读取原图计算指纹和读取缓存）；覆盖图的图片处理时间远小于整次启动差。
v1.33 安装后首次 ON 启动已命中旧缓存，本次没有重测首次解码。

### 4K 大图实测（v1.34，2027-01-01）

- 图片：`romfs/splash/Screenshot_20270101-064958.png`，3040×1904，8 位 RGBA PNG，
  4,256,057 字节，内容指纹 `b6dba531/4256057`。
- 首次解码并写缓存：启用低内存原地解滤波后约 **6.47 秒**（v1.33 在约 3.15 秒时
  `igMemAlloc(23152640)` 失败并回退内嵌图）。下表是缓存已存在后的 5 轮；每轮都
  记录到 `thumbnail cache hit ... (3040x1904; content b6dba531/4256057 bytes;
  no decode)`，没有重新解码。
- 方法、开关 ON、存档状态与上面的 v1.33 小图测试相同；每轮仍是 force-stop、
  清空 logcat、monkey 启动、轮询 `auto-Continue opened`，每项 5 轮。

| 指标（秒） | 5 轮 | 中位数 | 平均 | 范围 |
|---|---|---|---|---|
| `option:` / `splash entries` → `cache hit` | 0.145 / 0.139 / 0.151 / 0.138 / 0.143 | **0.143** | 0.143 | 0.138–0.151 |
| Activity START → auto-Continue | 5.497 / 5.154 / 5.166 / 5.274 / 5.518 | **5.274** | 5.322 | 5.154–5.518 |
| launch 命令 → auto-Continue | 5.670 / 5.324 / 5.343 / 5.435 / 5.691 | 5.435 | 5.493 | 5.324–5.691 |
| quickStart NRO 加载日志 → auto-Continue | 3.332 / 3.109 / 3.194 / 3.259 / 3.251 | 3.251 | 3.229 | 3.109–3.332 |

`cache hit` 这一行包含读取 4.25MB 原图、计算全文件 FNV-1a 32 位内容指纹、读取
921KB 的 640×360 RGBA 缩略图，**不是纯哈希指令时间**。上一张 1720×1080、971,639
字节小图的同一日志间隔约 0.041 秒；4K 大图约慢 0.10 秒。4K 缓存命中时整次启动
中位数 5.274 秒，比 v1.32 无图片代码基线 5.248 秒高 0.026 秒（5 轮样本，属于正常
波动范围，不能全部归因于图片）。

## 存档、设置与只读保证

- 不改动任何游戏存档内容，不写 `savedata:/`。
- 存档探测只读 `savedata:/system`（或备用 `system_backup`）的 0x2C 字节头部；按 Forge API
  在探测前挂载、结束后成对卸载。挂载、读取或大小校验失败时按 0 个存档处理并留在主菜单。
- 开关只写应用私有的 `sdmc:/quickstart_options.bin`（`QSOP` + 版本 1 + 开关 0/1 + 零
  保留字节，共 16 字节），不写游戏存档，也不联网。
- 启动图只读 `app:/splash/` 下的用户图片；只有开关 ON 且解码成功时才写应用私有缩略图
  缓存。OFF 时不扫描、不读取、不写缓存。原始用户图片不会被修改。
- 不改动任何游戏 ARC、贴图、GUI、任务规则、奖励、HP 规则或猫车次数。
- 不改动开场 CG 的播放逻辑；开关 ON 只给它一次临时 Confirm 让原版 handler 自己跳过。

## 安装与使用

1. 从 [Releases](https://github.com/Smashelbow/MHGU-quickStart/releases/latest) 下载 `quickStart.zip`。
2. 解压到游戏使用的 `mods` 目录，最终至少应有：
   `mods/quickStart/romfs/nativeNX/plugins/quick_start.nro`。发布包还包含
   `mods/quickStart/说明.txt` 和样本图 `mods/quickStart/romfs/splash/mhgu_title.png`。
3. 启动图可选：想换图时，用任意文件名的 PNG/JPEG/WebP 替换样本，或删除样本后放进
   自己的图片。已有自己的图片时不要同时保留样本图，因为多张有效图的实际选择由目录
   枚举顺序决定。没有图片时回退内嵌默认图。旧的图片、`originals` 和缓存文件请保留，
   不要为了升级而删除；如果已有自己的启动图，升级时只需复制 NRO 和 `说明.txt`，不必
   复制样本图。
4. 完全退出并重开游戏。默认开关 OFF，覆盖图不工作、开场 CG 保留。
5. 游戏内按 Android 返回键或齿轮 → **Settings → Mods & Cheats → Forge menu (plugins)
   → Plugin UI** → 点击 **`Skip opening movie`**。默认不勾选（OFF）；点击即保存，下次
   完全退出重开生效。ON 时才会读取并显示启动图，同时跳过 CG。

本版 zip 包含：

```text
quickStart/说明.txt
quickStart/romfs/nativeNX/plugins/quick_start.nro
quickStart/romfs/splash/mhgu_title.png
```

不需要桌面换图工具或任何额外配置。卸载时删除或改名 `mods/quickStart` 文件夹，再完全
退出并重开游戏。升级时只替换 `说明.txt` 和 NRO 即可；如果已有自己的启动图，不要
复制样本图，以免多张有效图改变实际选择。已经保存的开关偏好仍在应用私有目录。

## 预期日志

默认没有偏好文件时启动（OFF，无覆盖图）：

```text
[quick-start] installed: title=0087b544 fade=005f85fc transition=00739578 title_skip=0087bbec title_continue=0087d44c save_ui=00881f50 charselect_step=005e2a4c pose_skip=1 sound_skip=1
[quick-start] option: Skip opening movie = OFF (default)
[quick-start] boot: CAPCOM startup logo auto-skipped (state 06 -> 07)
[quick-start] boot: health notice skipped (state 0e -> 0f)
[quick-start] boot: opening CG reached (state 0f); auto-Confirm disabled, original A-skip active
```

开关 ON 且缓存命中时（本机 Forge 2.0.0 走 ImGui 载体回退）：

```text
[quick-start] splash: app:/splash: 1 entries
[quick-start] splash: thumbnail cache hit: app:/splash/1767423734242.jpg (1720x1080; content e6479313/971639 bytes; no decode)
[quick-start] splash: forge_graphics_registerTexture failed
[quick-start] splash: fallback ImGui texture carrier registered (640x360 RGBA8, texdata=04e12f00)
[quick-start] splash: overlay picture shown during the pre-opening black screen
[quick-start] boot: health notice skipped (state 0e -> 0f)
[quick-start] boot: opening CG reached (state 0f); Skip opening movie is ON, auto-Confirm armed
[quick-start] boot: opening CG skipped by option (state 0f, Confirm injected)
[quick-start] boot: opening CG finished or skipped (state 0f -> 10)
```

新图首次解码并写缓存时：

```text
[quick-start] splash: external image loaded: app:/splash/my-picture.png (1280x720 -> 640x360 cover crop; no key input)
[quick-start] splash: thumbnail cache stored: app:/splash/my-picture.png (1280x720; content 0123abcd/123456 bytes; 640x360 RGBA)
```

没有可用外部图时：

```text
[quick-start] splash: no usable image in app:/splash; using embedded image
```

OFF 启动时不会出现任何 `[quick-start] splash:` 行。在 Forge Plugin UI 点击开关时：

```text
[quick-start] option: Skip opening movie set to ON; takes effect on the next launch
[quick-start] option: Skip opening movie set to OFF; takes effect on the next launch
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
`saves -> skip Main Menu, open Continue save selection`，不会自动确认。若日志出现
`unexpected ...` 或 `hook failed`，说明游戏版本/入口指令不匹配，插件会放弃对应功能以避免崩溃。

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

- 在仓库根目录运行时，`build.py` 写入 `romfs/nativeNX/plugins/quick_start.nro`；在开发
  工作区运行时写入 `mods/quickStart/romfs/nativeNX/plugins/quick_start.nro`。
- `test_emulation.py` 需要先运行 `build.py` 生成 `build/quick_start.elf`。
- 当前代码为 **360/360** 项检查通过；共 **7 个函数入口 hook + 3 个内层分支 hook = 10 个 hook**。
- 测试覆盖：默认 OFF 与 CG 保留、OFF 时不扫描图片/不解码/不读缓存/不查 NVN/不建载体/
  不画覆盖层、ON 时覆盖层和外部图片、缓存命中、PNG/JPEG/WebP 解码、RGBA PNG 原地解
  滤波及原有像素结果、屏幕比例裁切、
  Forge UI 点击 ON/OFF、16 字节偏好写入与 Flush、重启读取、损坏/截断回退、ON 时 CG
  自动跳过并自动 Continue、CAPCOM 标志、健康提示、标题/主菜单程序化分支、零/单/多角色
  路由、Character Select 程序化确认、Continue 读档加速、淡入淡出回调、挂载失败回退、
  输入掩码恢复。
- 导入集合为 10 个 Forge 主机符号、13 个 ImGui 函数、8 个 `nn::fs` 函数，共 **31 个**。
- 离线测试验证插件代码与补丁逻辑，但不能替代真机加载测试。v1.33/v1.34 已在平板验证：
  OFF 启动 `[quick-start] splash:` 行数为 0 且保留开场 CG；ON 启动确认缓存命中、
  `overlay picture shown`、CG 被跳过并自动读取唯一角色，`[abort]` 0。v1.34 另外确认
  3040×1904 RGBA PNG 能解码、写缓存并显示，后续 5 轮均命中 4K 缓存且不重新解码。

## 当前版本文件

- NRO：**1,114,112** 字节
  - SHA-256：`c1209cf7aa164892c37c443ebccb07fbd63536fcaac3568376400e0dcf4b8907`
  - module id：`MHGU.QuickStart.v35`
  - 导入 31 个：10 个 Forge 主机函数；13 个 ImGui 函数（含 `igCheckbox` /
    `igTextWrapped`、NVN 覆盖层和载体纹理入口）；8 个 `nn::fs` 函数
    （`MountSdCard` / `OpenFile` / `CreateFile` / `WriteFile` / `CloseFile` /
    `OpenDirectory` / `ReadDirectory` / `CloseDirectory`）
  - Capstone 扫描：**0 条 VFP/NEON 指令**。
- `quickStart.zip`：**1,311,863** 字节
  - SHA-256：`bd7be16f072f1badf388059b9c7879d778143138ec0b3b0680730647a13524c5`
  - 内容：`quickStart/说明.txt`、`quickStart/romfs/nativeNX/plugins/quick_start.nro`、
    `quickStart/romfs/splash/mhgu_title.png`
- `说明.txt`：**19,528** 字节
  - SHA-256：`e3dbbb93a7950617b4bfd3b1328c7b26ccac953c863a04fc9c8e1565936dd385`
- 样本图 `romfs/splash/mhgu_title.png`：**581,886** 字节（640×360 PNG）
  - SHA-256：`ba39b6c0eb15e862269db29d443f701a7dd85b1e1fa74ac5bd9ceec29be241a2`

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
├─ splash_640x360.rgba              内嵌默认启动图
├─ docs/                            示例/预览图片
├─ src/
│  ├─ quick_start.c                 启动、自动读档、覆盖层与 Plugin UI 导出
│  ├─ skip_option.c                 默认 OFF 的开关、偏好持久化与英文复选框
│  ├─ splash_source.c               app:/splash 目录扫描与图片选择
│  ├─ image_decode.c                PNG/JPEG/WebP 解码、缩放与裁切
│  ├─ splash_cache.c                内容指纹缩略图缓存
│  ├─ splash_image.S                内嵌启动图资源
│  ├─ title_skip.S                  内层分支 detour
│  ├─ nro_start.S                   NRO 入口 / MOD0 头
│  ├─ nro.ld                        链接脚本
│  ├─ exports.map                   导出符号
│  └─ freestanding_include/         无 libc 构建所需头文件
├─ tests/imgui_carrier_test.cpp      ImGui 载体纹理测试
├─ third_party/                     stb_image、libwebp 1.3.2 解码源码与许可
└─ romfs/
   ├─ nativeNX/plugins/
   │  └─ quick_start.nro            编译好的插件（游戏实际读取）
   └─ splash/
      └─ mhgu_title.png             可替换的 MHGU 标题图样本
```

仓库和分发包附带一张 MHGU 标题图样本 `romfs/splash/mhgu_title.png`（640×360，
581,886 字节）；它只是可替换、可删除的示例，不改变内嵌默认图或用户图片的回退规则。
用户自己的图片仍由用户放进安装后的 `romfs/splash/`。zip 只包含 `说明.txt`、NRO 和
这张标题图样本，不包含源码、测试、第三方库或用户图片。

## 兼容性与已知限制

- 仅针对 **Android 版 MHGU 1.4.0 + Forge 2.0.0** 开发和实机验证；PC 版、其他游戏版本
  或真实 Forge 环境未测试。入口指令不匹配时插件会记录警告并不安装对应功能。
- 默认 OFF 时保留开场 CG，覆盖图不工作；只有明确打开 `Skip opening movie` 才会跳过
  CG 并读取/显示启动图。开关和启动图只在下一次完全重启后生效。
- 本机 Android Forge 2.0.0 的 `forge_graphics_registerTexture` 返回 0，实际走 ImGui
  载体纹理回退；直接 NVN 注册路径也在离线测试中验证，两条路径都使用同一份图片数据。
- 启动图首次解码是同步的，分辨率越高等待越久；内容指纹命中后会跳过解码。大图建议
  预先缩到 1280×720 或 1920×1080。
- 联机：只跳过本地玩家的启动与读档过渡，不修改远程玩家；缩短读档等待是否影响联机
  同步未测试。
- 仅在自动进入 Continue 且恰好有 1 个有效存档时自动选槽和读档；多存档不替玩家选择，
  0 存档留在主菜单。
- 插件不修改存档、任务规则、奖励、HP 规则或猫车次数。

## License

代码采用 MIT License（见 [LICENSE](LICENSE)）。本版包含第三方图片解码器
`stb_image` 和 libwebp 1.3.2 的 decoder-only 源码；许可见 `third_party/`。
Monster Hunter 名称、logo 及游戏素材版权归 Capcom 所有；本 mod 不包含游戏资源。

## English

**MHGU-quickStart** (plugin name: `quickStart`) is a Forge 2.0.0 plugin for Android MHGU Recomp
(Monster Hunter Generations Ultimate 1.4.0). It auto-skips the CAPCOM logo and health notice,
skips the title screen programmatically, enters the Main Menu, and speeds up Continue save loading.
With exactly one used save slot it automates Continue, Character Select and the "select this
character?" prompt through the game's own UI state machine, with no simulated A input. Zero saves
stay at the Main Menu; multiple saves leave slot selection to the player.

**v1.34 fixes a 4K RGBA PNG out-of-memory fallback.** A 3040×1904, 8-bit RGBA PNG
(4,256,057 bytes) failed in v1.33 when a second 23,152,640-byte RGBA buffer could not be
allocated from Forge's guest heap; the plugin skipped it and used the embedded image.
v1.34 now performs in-place PNG unfiltering for non-interlaced 8-bit RGBA (color type 6),
reusing the expanded row buffer and compacting each row back into place. Pixels, crop,
content hash and thumbnail are unchanged; other formats and PNG types keep the old path.
The fixed image decodes and writes its cache in about 6.47 s on first use, then hits the
cache without decoding. Five cached launches measured 0.145 / 0.139 / 0.151 / 0.138 / 0.143 s
(median 0.143 s) between `option:`/`splash entries` and `thumbnail cache hit:`; that interval
includes reading the 4.25MB source, the full-file FNV-1a hash and reading the 921KB thumbnail.
Activity START → auto-Continue was 5.497 / 5.154 / 5.166 / 5.274 / 5.518 s (median 5.274 s).
The release archive also ships a replaceable sample image,
`romfs/splash/mhgu_title.png` (640×360, 581,886 bytes): the blue MHGU title artwork also used
as the embedded fallback. It can be kept, replaced or deleted; an existing personal image
should not be kept alongside it because the directory enumeration order decides the winner.

**v1.33 restores the complete v1.30 startup-image feature, gated by the `Skip opening movie`
checkbox.** The checkbox is OFF by default and still saves immediately to the app-private
`sdmc:/quickstart_options.bin` for the next full restart. When ON, the plugin scans
`app:/splash/` (mod `romfs/splash/`, arbitrary filenames), decodes the first usable PNG/JPEG/WebP
image (or uses the embedded fallback), center-crops it to fill the viewport without stretching,
and caches a content-hashed 640×360 RGBA thumbnail in the app-private
`sdmc:/quickstart_splash_cache_v2.bin`. The overlay is visible only before opening-CG state 0x0F,
then hides; the existing temporary-Confirm CG skip and automatic save routing continue. When OFF,
the overlay entry points return immediately: no image scan, cache access, decode, NVN query,
texture upload, carrier registration, rectangle or image draw. Opening-CG preservation is
unchanged. The first use of a new image still decodes synchronously; later content-hash matches
reuse the thumbnail without decoding.

**v1.32 is retained as the reliable image-free baseline** on local branch `v1.32-reliable`
(commit `11ccf66`), with its package backed up as `C:\gu\quickStart-v1.32-reliable.zip`
(SHA-256 `23ce961bb307d72f4379fee928b7e41600ebe8dce8859715a194ef915737e57b`). v1.34 was
released on 2027-01-01 as tag/release `v1.34.0`, the first public release since v1.25.0;
v1.28–v1.33 were local intermediate versions.

Measured on the same tablet with the same `Skip opening movie` ON state, five force-stop/relaunch
runs each. Activity START → auto-Continue median was **5.248 s** (average 5.310) with the
image-free v1.32 NRO, and **5.425 s** (average 5.401) with v1.33 plus the cached overlay image,
a median difference of **+0.177 s**. The current 1720×1080 image already hit the v1.30 cache on
the first v1.33 ON run (no decode); the measured image processing between the `option:` and
`thumbnail cache hit:` log lines was 0.041 s. The five-run startup difference includes normal
launch variation and must not all be attributed to the overlay. Earlier v1.30 measurements for a
1280×720 image were about 0.94 s for the first decode and 0.011 s for a content-hash cache hit.

The v1.34 NRO is **1,114,112 bytes** (SHA-256
`c1209cf7aa164892c37c443ebccb07fbd63536fcaac3568376400e0dcf4b8907`), module id
`MHGU.QuickStart.v35`, imports **31** functions (10 Forge, 13 ImGui, 8 `nn::fs`), with **0**
VFP/NEON instructions. Offline tests: **360/360**. `quickStart.zip` is **1,311,863 bytes**
(SHA-256 `bd7be16f072f1badf388059b9c7879d778143138ec0b3b0680730647a13524c5`), containing
`说明.txt` (19,528 bytes, SHA-256
`e3dbbb93a7950617b4bfd3b1328c7b26ccac953c863a04fc9c8e1565936dd385`), the NRO, and the
`mhgu_title.png` sample (581,886 bytes, SHA-256
`ba39b6c0eb15e862269db29d443f701a7dd85b1e1fa74ac5bd9ceec29be241a2`). Android MHGU 1.4.0 +
Forge 2.0.0 is the only tested environment.

The embedded game names and artwork remain the property of their respective owners; Monster
Hunter assets remain the property of Capcom.
