/*
 * quick_start.c - MHGU 1.4.0 Forge plugin
 *
 * Startup (black-screen skip, same flow as v1.2/v1.6):
 *   The title sequence object's update is main+0x67B544 (runtime 0x87B544).
 *   Its state lives at title+4:
 *     0x02/0x03  startup fades / title resources
 *     0x07       startup hold (helper ends with the game's own 0x85F118 cleanup)
 *     0x0e       health notice + opening movie
 *     0x0f       "Press A" title screen (helper uses title+5 as its sub-state)
 *     0x10       transition into the Main Menu
 *     0x11       the Main Menu
 *
 *   State 0x07's two updates are kept. While the one-shot boot skip is armed,
 *   state 0x0e is redirected to 0x0f and the title's fade-busy query (0x5F85FC)
 *   is treated as "done". In states 0x0f and 0x10 the action mask at
 *   system+0x6BFC gets the game's own Confirm bit (0x2000) for that update
 *   only, so the game runs its normal title-screen construction and Main Menu
 *   transition. The injected bit is restored immediately after the update.
 *   The boot skip switches itself off as soon as state 0x11 is reached.
 *
 * Startup splash overlay (v1.8/v1.9):
 *   Skipping all original startup displays still leaves a short period (about
 *   1-2 s on Android) where the game has not drawn the Main Menu yet, so the
 *   screen is black. To replace that black screen with a picture, this plugin
 *   draws the cropped MHGU logo itself, as a full-screen image in Forge's
 *   ImGui overlay:
 *     - forge_onNvnInit (Forge 2.0) receives nvnDeviceGetProcAddress, the
 *       NVNdevice and queue. The plugin asks NVN for the memory-pool and
 *       texture builder functions, creates a linear RGBA8 texture whose
 *       storage is the embedded 640x360 RGBA logo (in the plugin's own data
 *       segment; no game ARC/file is touched), and gets an ImTextureID from
 *       forge_graphics_registerTexture.
 *     - Some Android Forge 2.0.0 builds have forge_graphics_registerTexture
 *       as a stub that always returns 0 ("this port's overlay can't show an
 *       NVN texture yet"). For those builds v1.9 falls back to registering an
 *       ImGui 1.92 font-atlas carrier texture, using the cimgui atlas /
 *       ImTextureData entry points Forge already exports. The image is copied
 *       into memory from igMemAlloc (Forge's guest malloc, the same allocator
 *       ImGui frees texture pixels with at shutdown), then the carrier
 *       texture is pointed at it. The carrier is only created after the direct
 *       NVN registration has failed; builds with working registration never
 *       touch it.
 *     - forge_onImGuiFreeRender draws that texture full-screen while the
 *       boot skip is active (and for a few frames after the Main Menu state
 *       is reached, to cover the Main Menu's first draw). The full-screen
 *       fallback rectangle uses ImGui's ABGR color order: 0xFF5A1F0A is the
 *       opaque RGB color #0A1F5A.
 *   Nothing is drawn any more once the Main Menu is on screen. No game
 *   texture/ARC/asset file is modified.
 *
 * Save loading (v1.1/v1.2):
 *   Choosing Continue enters title state 0x13. While that save-load flow is
 *   active, the title timer at title+0x68 is cleared before each update and
 *   the fade-busy query is treated as done. No Confirm/Direction input is
 *   injected here: the player still chooses the save slot.
 *   Pose start 0x8877E4 (0x481998 pose command + 288-frame title timer) is
 *   replaced by a no-op and pose-finished flag 0xB50BCC returns 1 only while
 *   title state 0x13 + Continue fast mode is active.
 *   Sound fade wait 0x6DF270 is accelerated by clearing sound+0x1B56 and
 *   calling the game's own final cleanup 0x6DD588(sound), returning 1.
 */
#include <stdbool.h>
#include <stdint.h>

typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;
typedef uint64_t u64;

typedef struct {
    u16 major, minor, patch;
    char name[64];
} PluginInitParam;

typedef struct {
    void *target;
    void *detour;
    void *original;
    void *context;
    void **cell;
    bool has_context;
} Hook;

extern u32 forge_mem_getMainTextAddr(void);
extern Hook forge_hook_create(void *target, void *detour, void **original);
extern void forge_log(int level, const char *fmt, ...);
extern u64 forge_graphics_registerTexture(const void *texture, const void *view);

/* cimgui 1.92 APIs used only by the fallback texture carrier. Forge's older
 * Android build has no working forge_graphics_registerTexture, but it does
 * export these font-atlas / ImTextureData thunks. The atlas is a private
 * carrier (no fonts), registered so the backend uploads its texture. */
extern void *ImFontAtlas_ImFontAtlas(void);
extern int ImFontAtlas_AddCustomRect(void *atlas, int width, int height, void *out_r);
extern void igRegisterFontAtlas(void *atlas);
extern void ImTextureData_DestroyPixels(void *texdata);
extern void ImTextureData_SetStatus(void *texdata, int status);
/* Forge routes igMemAlloc/igMemFree to the game's malloc/free, the same
 * allocator ImGui uses for texture pixels. */
extern void *igMemAlloc(u32 size);
extern void igMemFree(void *ptr);

/* Forge's cimgui bridge (softfp: floats and struct words are read from the
 * base AAPCS core registers / stack; these flattened signatures match the
 * bridge's argument layout exactly). */
extern void *igGetMainViewport(void);
extern void *igGetForegroundDrawList_Nil(void);
/* Float parameters are passed in core registers (softfp) as raw IEEE-754 bit
 * patterns; declaring them as u32 keeps this plugin completely integer/NEON-
 * free and makes the exact register/stack ABI explicit. */
extern void ImDrawList_AddRectFilled(void *list, u32 x0, u32 y0, u32 x1, u32 y1,
                                     u32 col, u32 rounding, u32 flags);
extern void ImDrawList_AddImage(void *list, u32 skip, u32 tex_data, u32 tex_pad,
                                u32 tex_id_lo, u32 tex_id_hi,
                                u32 x0, u32 y0, u32 x1, u32 y1,
                                u32 u0, u32 v0, u32 u1, u32 v1, u32 col);

#define EXPORT __attribute__((visibility("default")))

/* Addresses are runtime addresses 0x00200000 + these main-text offsets. */
#define TEXT_OFF_TITLE_UPDATE 0x67B544u
#define EXPECT_TITLE_WORD0 0xE92D47F0u /* push {r4-r10, lr} */
#define EXPECT_TITLE_WORD1 0xE24DDF42u /* sub  sp, sp, #0x108 */

#define TEXT_OFF_FADE_BUSY 0x3F85FCu
#define EXPECT_FADE_WORD0 0xE5900054u /* ldr  r0, [r0, #0x54] */
#define EXPECT_FADE_WORD1 0xE3500000u /* cmp  r0, #0 */

#define TEXT_OFF_POSE_START 0x6877E4u
#define EXPECT_POSE_WORD0 0xE92D4070u /* push {r4, r5, r6, lr} */
#define EXPECT_POSE_WORD1 0xE1A04000u /* mov  r4, r0 */

#define TEXT_OFF_POSE_WAIT 0x950BCCu
#define EXPECT_WAIT_WORD0 0xE5D00006u /* ldrb r0, [r0, #6] */
#define EXPECT_WAIT_WORD1 0xE7E00150u /* ubfx r0, r0, #2, #1 */

#define TEXT_OFF_SOUND_FADE_WAIT 0x4DF270u
#define EXPECT_SOUND_WAIT_WORD0 0xE92D4070u /* push {r4, r5, r6, lr} */
#define EXPECT_SOUND_WAIT_WORD1 0xED2D8B06u /* vpush {d8, d9, d10} */

#define TEXT_OFF_SOUND_FINISH 0x4DD588u
#define EXPECT_SOUND_FINISH_WORD0 0xE92D4070u /* push {r4, r5, r6, lr} */
#define EXPECT_SOUND_FINISH_WORD1 0xE24DD008u /* sub  sp, sp, #8 */
#define SOUND_FADE_FLAG 0x1B56u

/* *(main_text + 0x188C670) is the game's cSystem object pointer. */
#define SYSTEM_POINTER_SLOT 0x188C670u
#define MENU_INPUT_OFFSET 0x6BFCu /* action mask read by the title sequence */
#define MENU_CONFIRM 0x2000u

#define TITLE_STATE_OFFSET 0x4u
#define TITLE_TIMER_OFFSET 0x68u
#define STATE_TITLE_SCREEN 0x0Fu
#define STATE_MAIN_MENU 0x11u
#define STATE_CONTINUE 0x13u
#define STATE_TITLE_DONE 0x1Du

/* Frames are counted by forge_onUpdate (about 30/s on the game's own rate). */
#define LOAD_GRACE_FRAMES 1200u /* after title stops / reaches its done state */
#define LOAD_MAX_FRAMES 3600u   /* absolute cap after Continue is opened */

/* Embedded splash image (generated from the cropped MHGU logo) and how many
 * game updates to keep it on screen after the Main Menu state is reached. */
#define SPLASH_WIDTH 640u
#define SPLASH_HEIGHT 360u
#define SPLASH_LINGER_FRAMES 3u
extern const u8 splash_image_pixels[];

static u32 main_text;
static u32 (*orig_title_update)(u32 title);
static u32 (*orig_fade_busy)(u32 owner);
static void (*orig_pose_start)(u32 title);
static u32 (*orig_pose_wait)(u32 object);
static u32 (*orig_sound_fade_wait)(u32 sound);
static void (*sound_finish_cleanup)(u32 sound);
static bool title_installed;
static bool fade_installed;
static bool pose_installed;
static bool pose_wait_installed;
static bool pose_skip_enabled;
static bool sound_wait_installed;
static bool sound_skip_enabled;

static bool boot_skip = true;
static bool load_skip;
static u32 g_title_object;
static u32 frames;
static u32 boot_done_frame;
static u32 last_title_frame;
static u32 load_start_frame;
static u32 load_done_frame;
static bool load_done_seen;
static u32 redirected_states;
static bool logged_confirm_0f;
static bool logged_confirm_10;
static bool logged_main_menu;
static bool logged_continue;
static bool logged_title_done;
static bool logged_load_end;
static bool logged_pose_skip;
static bool logged_sound_skip;

/* NVN/ImGui splash overlay state. */
static u64 splash_pool_handle;
static u64 splash_tex_handle;
static u64 splash_texture_id;
static u8 splash_pool_builder[0x20] __attribute__((aligned(8)));
static u8 splash_tex_builder[0x60] __attribute__((aligned(8)));
static bool splash_attempted;
static bool splash_logged;
static u32 splash_carrier_texdata;
static bool splash_carrier_attempted;

/* Guest-layout offsets of ImFontAtlas / ImTextureData in Forge's cimgui 1.92
 * mirror (see runtime/forge_imgui_thunks.inc). */
#define IMG_ATLAS_TEXDATA 48u
#define IMG_TEXTURE_STATUS 4u
#define IMG_TEXTURE_WIDTH 28u
#define IMG_TEXTURE_HEIGHT 32u
#define IMG_TEXTURE_BYTES_PER_PIXEL 36u
#define IMG_TEXTURE_PIXELS 40u
#define IMG_TEXTURE_USED_RECT 44u
#define IMG_TEXTURE_UPDATE_RECT 52u
#define IMG_TEXTURE_USE_COLORS 78u
#define IMG_TEXTURE_WANT_CREATE 2

static volatile u32 *addr32(u32 address)
{
    return (volatile u32 *)(uintptr_t)address;
}

static u32 read32(u32 address)
{
    return *addr32(address);
}

static void write32(u32 address, u32 value)
{
    *addr32(address) = value;
}

static u8 read8(u32 address)
{
    return *(volatile u8 *)(uintptr_t)address;
}

static void write8(u32 address, u8 value)
{
    *(volatile u8 *)(uintptr_t)address = value;
}

static bool pointer_ok(u32 value)
{
    return value >= 0x08000000u && value < 0xF0000000u && (value & 3u) == 0;
}

static u32 system_object(void)
{
    u32 system;
    if (!main_text)
        return 0;
    system = read32(main_text + SYSTEM_POINTER_SLOT);
    return pointer_ok(system) ? system : 0;
}

static void log_redirect_once(u32 state)
{
    u32 bit = 1u << (state & 31u);
    if ((redirected_states & bit) != 0)
        return;
    redirected_states |= bit;
    forge_log(1, "[quick-start] boot: title state %02x -> 0f (skip startup/movie)", state);
}

static u32 title_update_detour(u32 title)
{
    u32 before, outer, injected_system = 0, saved_input = 0;
    bool injected = false;
    u32 result, after, after_outer;

    if (!pointer_ok(title))
        return orig_title_update(title);

    g_title_object = title;

    before = read32(title + TITLE_STATE_OFFSET);
    outer = before & 0xFFu;

    if (boot_skip && outer == 0x0Eu) {
        log_redirect_once(outer);
        /* Keep the high half (unused by these states), reset both low bytes:
         * outer state 0x0f and the Press-A helper's sub-state 0. */
        before = (before & 0xFFFF0000u) | STATE_TITLE_SCREEN;
        write32(title + TITLE_STATE_OFFSET, before);
        outer = STATE_TITLE_SCREEN;
    }

    if (!boot_skip) {
        if (outer == STATE_CONTINUE) {
            if (!load_skip) {
                load_skip = true;
                load_start_frame = frames;
                load_done_seen = false;
                load_done_frame = 0;
                logged_title_done = false;
                logged_load_end = false;
                logged_pose_skip = false;
                logged_sound_skip = false;
                if (!logged_continue) {
                    logged_continue = true;
                    forge_log(1, "[quick-start] Continue opened: fast save-load transitions armed");
                }
            }
        } else if (load_skip) {
            if (outer == STATE_MAIN_MENU || outer == 0x10u || outer == 0x0Fu ||
                outer == 0x12u) {
                load_skip = false; /* backed out to the menu */
                logged_load_end = false;
                forge_log(1, "[quick-start] Continue left: fast save-load mode cleared");
            } else if (outer == STATE_TITLE_DONE && !load_done_seen) {
                load_done_seen = true;
                load_done_frame = frames;
                if (!logged_title_done) {
                    logged_title_done = true;
                    forge_log(1, "[quick-start] save load: title sequence finished; final fades skipped");
                }
            }
        }
    }

    /* Press A automatically only on the startup Press-A / menu-arrival screens.
     * The player's real input is restored before any other subsystem runs. */
    if (boot_skip && (outer == 0x0Fu || outer == 0x10u)) {
        u32 system = system_object();
        if (system) {
            u32 address = system + MENU_INPUT_OFFSET;
            u32 current = read32(address);
            if ((current & MENU_CONFIRM) != 0) {
                if (outer == 0x0Fu) {
                    if (!logged_confirm_0f) {
                        logged_confirm_0f = true;
                        forge_log(1, "[quick-start] boot: auto-Confirm on title screen (state 0f)");
                    }
                } else if (!logged_confirm_10) {
                    logged_confirm_10 = true;
                    forge_log(1, "[quick-start] boot: auto-Confirm into Main Menu (state 10)");
                }
            } else {
                write32(address, current | MENU_CONFIRM);
                injected = true;
                injected_system = system;
                saved_input = current;
            }
        }
    }

    /* Continue flow: skip the title's fixed wait timers. */
    if (load_skip && outer == STATE_CONTINUE)
        write32(title + TITLE_TIMER_OFFSET, 0u); /* float 0.0f */

    if (load_skip)
        last_title_frame = frames;

    result = orig_title_update(title);

    if (injected)
        write32(injected_system + MENU_INPUT_OFFSET, saved_input);

    after = read32(title + TITLE_STATE_OFFSET);
    after_outer = after & 0xFFu;

    if (boot_skip && after_outer == STATE_MAIN_MENU) {
        boot_skip = false;
        boot_done_frame = frames;
        if (!logged_main_menu) {
            logged_main_menu = true;
            forge_log(1, "[quick-start] boot: Main Menu reached (state 11)");
        }
    }

    if (load_skip) {
        if (after_outer == STATE_TITLE_DONE && !load_done_seen) {
            load_done_seen = true;
            load_done_frame = frames;
            if (!logged_title_done) {
                logged_title_done = true;
                forge_log(1, "[quick-start] save load: title sequence finished; final fades skipped");
            }
        } else if (after_outer == STATE_MAIN_MENU || after_outer == 0x10u ||
                   after_outer == 0x0Fu || after_outer == 0x12u) {
            load_skip = false;
            logged_load_end = false;
            forge_log(1, "[quick-start] Continue left: fast save-load mode cleared");
        }
    }

    return result;
}

/* 0x5F85FC is "is the current screen fade/transition still busy?".
 * Returning 0 makes the title state machines advance without waiting for the
 * fade, while the game's real assets and save data still load normally. */
static u32 fade_busy_detour(u32 owner)
{
    if (boot_skip || load_skip)
        return 0;
    return orig_fade_busy(owner);
}

/* 0x8877E4 starts the hunter's pose on the save-loading screen (player command
 * 0x481998) and arms a 288-frame title timer. Skipping it removes the pose;
 * the Continue state machines' wait on 0xB50BCC is satisfied by the hook below. */
static void pose_start_detour(u32 title)
{
    if (pose_skip_enabled && load_skip && pointer_ok(title) &&
        (read32(title + TITLE_STATE_OFFSET) & 0xFFu) == STATE_CONTINUE) {
        write32(title + TITLE_TIMER_OFFSET, 0u);
        if (!logged_pose_skip) {
            logged_pose_skip = true;
            forge_log(1, "[quick-start] save load: hunter pose animation and pose wait skipped");
        }
        return;
    }
    orig_pose_start(title);
}

/* 0xB50BCC(player+0x4B0) is the controlled-action stage flag; on the title's
 * save-loading transition it is polled as "pose finished". Only override it
 * while the title object is in Continue (0x13); never during gameplay. */
static u32 pose_wait_detour(u32 object)
{
    if (pose_skip_enabled && load_skip && pointer_ok(g_title_object) &&
        (read32(g_title_object + TITLE_STATE_OFFSET) & 0xFFu) == STATE_CONTINUE) {
        return 1u;
    }
    return orig_pose_wait(object);
}

/* 0x6DF270 is polled until the sound fade-out finishes. On the Continue
 * load transition, run its own final finish path immediately: clear the fade
 * flag, call 0x6DD588 (the cleanup the original calls on success) and return 1.
 * Gated to title state 0x13 + Continue fast mode and to an active fade flag. */
static u32 sound_fade_wait_detour(u32 sound)
{
    if (sound_skip_enabled && load_skip && pointer_ok(g_title_object) &&
        (read32(g_title_object + TITLE_STATE_OFFSET) & 0xFFu) == STATE_CONTINUE &&
        pointer_ok(sound) && read8(sound + SOUND_FADE_FLAG) == 1u) {
        write8(sound + SOUND_FADE_FLAG, 0u);
        sound_finish_cleanup(sound);
        if (!logged_sound_skip) {
            logged_sound_skip = true;
            forge_log(1, "[quick-start] save load: audio fade wait skipped (cleanup called)");
        }
        return 1u;
    }
    return orig_sound_fade_wait(sound);
}

/* ------------------------------------------------------------------ splash overlay */

typedef u32 (*NvnGetProc)(u32 device, const char *name);
typedef u32 (*NvnFn1)(u32 a0);
typedef u32 (*NvnFn2)(u32 a0, u32 a1);
typedef u32 (*NvnFn3)(u32 a0, u32 a1, u32 a2);

static void splash_create_texture(u32 get_proc_addr, u32 device)
{
    u32
        f_pool_set_device, f_pool_set_defaults, f_pool_set_storage, f_pool_init,
        f_tex_set_device, f_tex_defaults, f_tex_set_flags, f_tex_set_target,
        f_tex_set_size2d, f_tex_set_levels, f_tex_set_format, f_tex_set_samples,
        f_tex_set_stride, f_tex_set_storage, f_tex_init;

    splash_attempted = true;
    if (!get_proc_addr || !device) {
        forge_log(2, "[quick-start] splash: no NVN getProcAddress/device; overlay picture disabled");
        return;
    }
    NvnGetProc get = (NvnGetProc)(uintptr_t)get_proc_addr;
    f_pool_set_device = get(device, "nvnMemoryPoolBuilderSetDevice");
    f_pool_set_defaults = get(device, "nvnMemoryPoolBuilderSetDefaults");
    f_pool_set_storage = get(device, "nvnMemoryPoolBuilderSetStorage");
    f_pool_init = get(device, "nvnMemoryPoolInitialize");
    f_tex_set_device = get(device, "nvnTextureBuilderSetDevice");
    f_tex_defaults = get(device, "nvnTextureBuilderSetDefaults");
    f_tex_set_flags = get(device, "nvnTextureBuilderSetFlags");
    f_tex_set_target = get(device, "nvnTextureBuilderSetTarget");
    f_tex_set_size2d = get(device, "nvnTextureBuilderSetSize2D");
    f_tex_set_levels = get(device, "nvnTextureBuilderSetLevels");
    f_tex_set_format = get(device, "nvnTextureBuilderSetFormat");
    f_tex_set_samples = get(device, "nvnTextureBuilderSetSamples");
    f_tex_set_stride = get(device, "nvnTextureBuilderSetStride");
    f_tex_set_storage = get(device, "nvnTextureBuilderSetStorage");
    f_tex_init = get(device, "nvnTextureInitialize");

    if (!f_pool_set_device || !f_pool_set_defaults || !f_pool_set_storage || !f_pool_init ||
        !f_tex_set_device || !f_tex_defaults || !f_tex_set_flags || !f_tex_set_target ||
        !f_tex_set_size2d || !f_tex_set_levels || !f_tex_set_format || !f_tex_set_samples ||
        !f_tex_set_stride || !f_tex_set_storage || !f_tex_init) {
        forge_log(2, "[quick-start] splash: NVN texture functions unavailable; overlay picture disabled");
        return;
    }

    u32 pool_builder = (u32)(uintptr_t)splash_pool_builder;
    u32 tex_builder = (u32)(uintptr_t)splash_tex_builder;
    u32 pixels = (u32)(uintptr_t)splash_image_pixels;
    u32 bytes = SPLASH_WIDTH * SPLASH_HEIGHT * 4u;

    ((NvnFn1)f_pool_set_defaults)(pool_builder);
    ((NvnFn2)f_pool_set_device)(pool_builder, device);
    ((NvnFn3)f_pool_set_storage)(pool_builder, pixels, bytes);
    ((NvnFn2)f_pool_init)((u32)(uintptr_t)&splash_pool_handle, pool_builder);
    if (!splash_pool_handle) {
        forge_log(2, "[quick-start] splash: nvnMemoryPoolInitialize failed");
        return;
    }

    ((NvnFn1)f_tex_defaults)(tex_builder);
    ((NvnFn2)f_tex_set_device)(tex_builder, device);
    ((NvnFn2)f_tex_set_flags)(tex_builder, 0x10u); /* linear, dynamic upload */
    ((NvnFn2)f_tex_set_target)(tex_builder, 1u);   /* NVN_TEXTURE_TARGET_2D */
    ((NvnFn3)f_tex_set_size2d)(tex_builder, SPLASH_WIDTH, SPLASH_HEIGHT);
    ((NvnFn2)f_tex_set_levels)(tex_builder, 1u);
    ((NvnFn2)f_tex_set_format)(tex_builder, 0x25u); /* NVN_FORMAT_RGBA8 */
    ((NvnFn2)f_tex_set_samples)(tex_builder, 1u);
    ((NvnFn2)f_tex_set_stride)(tex_builder, SPLASH_WIDTH * 4u);
    ((NvnFn3)f_tex_set_storage)(tex_builder, (u32)(uintptr_t)&splash_pool_handle, 0u);
    if (!((NvnFn2)f_tex_init)((u32)(uintptr_t)&splash_tex_handle, tex_builder) ||
        !splash_tex_handle) {
        forge_log(2, "[quick-start] splash: nvnTextureInitialize failed");
        return;
    }

    splash_texture_id = forge_graphics_registerTexture((const void *)(uintptr_t)&splash_tex_handle, 0);
    if (splash_texture_id) {
        forge_log(1, "[quick-start] splash: overlay texture registered (%ux%u, RGBA8, id=%08x%08x)",
                  SPLASH_WIDTH, SPLASH_HEIGHT,
                  (u32)(splash_texture_id >> 32), (u32)splash_texture_id);
    } else {
        forge_log(2, "[quick-start] splash: forge_graphics_registerTexture failed");
    }
}

/* Older Android Forge 2.0.0 builds return 0 from
 * forge_graphics_registerTexture. They still expose the ImGui 1.92 texture
 * APIs, though, so a private font atlas can carry the picture:
 *   - create an ImFontAtlas with one custom rectangle (this makes the atlas
 *     build a texture and put its ImTextureData in TexList),
 *   - replace that texture's pixel pointer/dimensions with the embedded image,
 *   - register the atlas; ImGui then includes the texture in its platform
 *     texture list and the Vulkan backend uploads it.
 * The read-back catches builds whose cimgui mirror no longer lets a plugin
 * write Pixels/Width/Height. Those builds are the ones with a working direct
 * registerTexture, so the fallback is never needed there. */
static void splash_carrier_try(void)
{
    void *atlas;
    u8 *pixels;
    u32 texdata;
    u32 bytes = SPLASH_WIDTH * SPLASH_HEIGHT * 4u;
    u32 i, words = bytes / 4u;
    const u32 *src;
    u32 *dst;
    int rect_id;

    splash_carrier_attempted = true;
    atlas = ImFontAtlas_ImFontAtlas();
    if (!atlas) {
        forge_log(2, "[quick-start] splash: ImFontAtlas_ImFontAtlas failed; overlay picture disabled");
        return;
    }
    rect_id = ImFontAtlas_AddCustomRect(atlas, 1, 1, 0);
    if (rect_id < 0) {
        forge_log(2, "[quick-start] splash: ImFontAtlas_AddCustomRect failed; overlay picture disabled");
        return;
    }
    texdata = read32((u32)(uintptr_t)atlas + IMG_ATLAS_TEXDATA);
    if (!texdata) {
        forge_log(2, "[quick-start] splash: carrier atlas has no texture data; overlay picture disabled");
        return;
    }

    /* The texture's pixel buffer must come from ImGui's allocator: at
     * shutdown ImGui frees every texture's Pixels with it. A pointer into the
     * plugin's own .data would be an invalid free. */
    pixels = (u8 *)igMemAlloc(bytes);
    if (!pixels) {
        forge_log(2, "[quick-start] splash: igMemAlloc(%u) failed; overlay picture disabled", bytes);
        return;
    }
    src = (const u32 *)(const void *)splash_image_pixels;
    dst = (u32 *)(void *)pixels;
    for (i = 0; i < words; ++i)
        dst[i] = src[i];

    ImTextureData_DestroyPixels((void *)(uintptr_t)texdata);
    write32(texdata + IMG_TEXTURE_WIDTH, SPLASH_WIDTH);
    write32(texdata + IMG_TEXTURE_HEIGHT, SPLASH_HEIGHT);
    write32(texdata + IMG_TEXTURE_BYTES_PER_PIXEL, 4u);
    write32(texdata + IMG_TEXTURE_PIXELS, (u32)(uintptr_t)pixels);
    write32(texdata + IMG_TEXTURE_USED_RECT,
            ((u32)SPLASH_HEIGHT << 16) | SPLASH_WIDTH);
    write32(texdata + IMG_TEXTURE_UPDATE_RECT,
            ((u32)SPLASH_HEIGHT << 16) | SPLASH_WIDTH);
    write8(texdata + IMG_TEXTURE_USE_COLORS, 1u);
    ImTextureData_SetStatus((void *)(uintptr_t)texdata, IMG_TEXTURE_WANT_CREATE);

    /* m_after() in the thunk pulled the host fields back into the mirror. If
     * the writes were refused (newer bridge marks these fields read-only) the
     * texture is not ours and must not be drawn. */
    if (read32(texdata + IMG_TEXTURE_WIDTH) != SPLASH_WIDTH ||
        read32(texdata + IMG_TEXTURE_HEIGHT) != SPLASH_HEIGHT ||
        read32(texdata + IMG_TEXTURE_PIXELS) != (u32)(uintptr_t)pixels) {
        forge_log(2, "[quick-start] splash: ImGui carrier texture is read-only on this Forge build; overlay picture disabled");
        igMemFree(pixels);
        return;
    }

    igRegisterFontAtlas(atlas);
    splash_carrier_texdata = texdata;
    forge_log(1, "[quick-start] splash: fallback ImGui texture carrier registered (%ux%u RGBA8, texdata=%08x)",
              SPLASH_WIDTH, SPLASH_HEIGHT, texdata);
}

EXPORT void forge_onNvnInit(u32 get_proc_addr, u32 device, u32 queue)
{
    (void)queue;
    if (!splash_attempted)
        splash_create_texture(get_proc_addr, device);
}

EXPORT void forge_onImGuiFreeRender(void)
{
    bool show = boot_skip || (frames - boot_done_frame) < SPLASH_LINGER_FRAMES;
    u32 wbits = 0x44A00000u; /* 1280.0f */
    u32 hbits = 0x44340000u; /* 720.0f */
    u8 *vp;
    void *dl;

    if (!show)
        return;
    if (!splash_texture_id && !splash_carrier_texdata && splash_attempted &&
        !splash_carrier_attempted)
        splash_carrier_try();
    if (!splash_logged && (splash_texture_id || splash_carrier_texdata)) {
        splash_logged = true;
        forge_log(1, "[quick-start] splash: overlay picture shown during startup black screen");
    }
    vp = (u8 *)igGetMainViewport();
    if (vp && (u32)(uintptr_t)vp >= 0x1000u && (u32)(uintptr_t)vp < 0xF0000000u) {
        u32 vw = read32((u32)(uintptr_t)vp + 16);
        u32 vh = read32((u32)(uintptr_t)vp + 20);
        /* Positive IEEE-754 floats compare like their bit patterns. */
        if (vw > 0x3F800000u && vh > 0x3F800000u) {
            wbits = vw;
            hbits = vh;
        }
    }
    dl = igGetForegroundDrawList_Nil();
    if (!dl)
        return;
    /* Navy cover first: even if the texture is not ready, the black startup
     * screen is still replaced by a clean dark-blue background. */
    /* ImGui colors are ABGR: this is RGB #0A1F5A (opaque navy). */
    ImDrawList_AddRectFilled(dl, 0u, 0u, wbits, hbits, 0xFF5A1F0Au, 0u, 0u);
    if (splash_texture_id) {
        ImDrawList_AddImage(dl, 0u, 0u, 0u,
                            (u32)splash_texture_id, (u32)(splash_texture_id >> 32),
                            0u, 0u, wbits, hbits,
                            0u, 0u, 0x3F800000u, 0x3F800000u, 0xFFFFFFFFu);
    } else if (splash_carrier_texdata) {
        /* ImTextureRef = { _TexData = carrier, _TexID = 0 }. The backend
         * resolves the uploaded descriptor set through TexData->TexID. */
        ImDrawList_AddImage(dl, 0u, splash_carrier_texdata, 0u, 0u, 0u,
                            0u, 0u, wbits, hbits,
                            0u, 0u, 0x3F800000u, 0x3F800000u, 0xFFFFFFFFu);
    }
}

/* ------------------------------------------------------------------ Forge entry points */

EXPORT void forge_onLoad(PluginInitParam *params)
{
    static const char plugin_name[] = "Quick Start (Skip Boot & Fast Save Load)";
    const char *src = plugin_name;
    char *dst = params->name;
    u32 i;

    params->major = 2;
    params->minor = 0;
    params->patch = 0;
    for (i = 0; i < sizeof(params->name); ++i) {
        char c = src[i];
        dst[i] = c;
        if (c == 0)
            break;
    }
}

EXPORT void forge_onInit(void)
{
    u32 main_text_addr = forge_mem_getMainTextAddr();
    u32 target;
    volatile const u32 *entry;
    Hook hook;

    main_text = main_text_addr;
    if (!main_text) {
        forge_log(3, "[quick-start] main text address is 0: not installed");
        return;
    }

    target = main_text + TEXT_OFF_TITLE_UPDATE;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] != EXPECT_TITLE_WORD0 || entry[1] != EXPECT_TITLE_WORD1) {
        forge_log(3, "[quick-start] unexpected title update at %08x: %08x %08x: not installed",
                  target, entry[0], entry[1]);
        return;
    }
    hook = forge_hook_create((void *)(uintptr_t)target, (void *)title_update_detour,
                             (void **)&orig_title_update);
    (void)hook;
    if (!orig_title_update) {
        forge_log(3, "[quick-start] title hook failed at %08x: not installed", target);
        return;
    }
    title_installed = true;

    target = main_text + TEXT_OFF_FADE_BUSY;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_FADE_WORD0 && entry[1] == EXPECT_FADE_WORD1) {
        hook = forge_hook_create((void *)(uintptr_t)target, (void *)fade_busy_detour,
                                 (void **)&orig_fade_busy);
        (void)hook;
        if (orig_fade_busy) {
            fade_installed = true;
        } else {
            forge_log(2, "[quick-start] fade hook failed at %08x (startup/load still skip states, but keep fades)",
                      target);
        }
    } else {
        forge_log(2, "[quick-start] unexpected fade function at %08x: %08x %08x (fade skip disabled)",
                  target, entry[0], entry[1]);
    }

    target = main_text + TEXT_OFF_POSE_START;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_POSE_WORD0 && entry[1] == EXPECT_POSE_WORD1) {
        hook = forge_hook_create((void *)(uintptr_t)target, (void *)pose_start_detour,
                                 (void **)&orig_pose_start);
        (void)hook;
        if (orig_pose_start) {
            pose_installed = true;
        } else {
            forge_log(2, "[quick-start] pose-skip hook failed at %08x", target);
        }
    } else {
        forge_log(2, "[quick-start] unexpected pose routine at %08x: %08x %08x (pose skip disabled)",
                  target, entry[0], entry[1]);
    }

    target = main_text + TEXT_OFF_POSE_WAIT;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_WAIT_WORD0 && entry[1] == EXPECT_WAIT_WORD1) {
        hook = forge_hook_create((void *)(uintptr_t)target, (void *)pose_wait_detour,
                                 (void **)&orig_pose_wait);
        (void)hook;
        if (orig_pose_wait) {
            pose_wait_installed = true;
        } else {
            forge_log(2, "[quick-start] pose-wait hook failed at %08x", target);
        }
    } else {
        forge_log(2, "[quick-start] unexpected pose-wait function at %08x: %08x %08x (pose skip disabled)",
                  target, entry[0], entry[1]);
    }

    pose_skip_enabled = pose_installed && pose_wait_installed;
    if (!pose_skip_enabled)
        forge_log(2, "[quick-start] both pose hooks are required; pose skip disabled");

    target = main_text + TEXT_OFF_SOUND_FADE_WAIT;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_SOUND_WAIT_WORD0 && entry[1] == EXPECT_SOUND_WAIT_WORD1) {
        hook = forge_hook_create((void *)(uintptr_t)target, (void *)sound_fade_wait_detour,
                                 (void **)&orig_sound_fade_wait);
        (void)hook;
        if (orig_sound_fade_wait) {
            sound_wait_installed = true;
        } else {
            forge_log(2, "[quick-start] sound-fade hook failed at %08x", target);
        }
    } else {
        forge_log(2, "[quick-start] unexpected sound-fade function at %08x: %08x %08x",
                  target, entry[0], entry[1]);
    }

    target = main_text + TEXT_OFF_SOUND_FINISH;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_SOUND_FINISH_WORD0 && entry[1] == EXPECT_SOUND_FINISH_WORD1) {
        sound_finish_cleanup = (void (*)(u32))(uintptr_t)target;
    } else {
        forge_log(2, "[quick-start] unexpected sound-finish function at %08x: %08x %08x",
                  target, entry[0], entry[1]);
    }

    sound_skip_enabled = sound_wait_installed && sound_finish_cleanup != 0;
    if (!sound_skip_enabled)
        forge_log(2, "[quick-start] sound-fade skip disabled");

    forge_log(1, "[quick-start] installed: title=%08x fade=%08x pose_skip=%u sound_skip=%u",
              title_installed ? main_text + TEXT_OFF_TITLE_UPDATE : 0u,
              fade_installed ? main_text + TEXT_OFF_FADE_BUSY : 0u,
              pose_skip_enabled ? 1u : 0u,
              sound_skip_enabled ? 1u : 0u);
}

EXPORT void forge_onUpdate(float dt)
{
    (void)dt;
    ++frames;

    if (!load_skip)
        return;

    if (load_done_seen) {
        if (frames - load_done_frame > LOAD_GRACE_FRAMES) {
            load_skip = false;
            if (!logged_load_end) {
                logged_load_end = true;
                forge_log(1, "[quick-start] save-load fast mode ended (grace after title done)");
            }
            return;
        }
    } else if (frames - last_title_frame > LOAD_GRACE_FRAMES) {
        load_skip = false;
        if (!logged_load_end) {
            logged_load_end = true;
            forge_log(1, "[quick-start] save-load fast mode ended (title stopped updating)");
        }
        return;
    }

    if (frames - load_start_frame > LOAD_MAX_FRAMES) {
        load_skip = false;
        if (!logged_load_end) {
            logged_load_end = true;
            forge_log(1, "[quick-start] save-load fast mode ended (maximum duration)");
        }
    }
}
