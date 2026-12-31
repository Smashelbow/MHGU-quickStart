/*
 * quick_start.c - MHGU 1.4.0 Forge plugin
 *
 * Startup (v1.18: auto-skip CAPCOM logo + health notice, preserve the CG,
 *                 skip the title screen programmatically):
 *   The title sequence object's update is main+0x67B544 (runtime 0x87B544).
 *   Its state lives at title+4; the low byte is the outer state and bits 8-15
 *   are the helper's sub-state:
 *     0x02/0x03  startup fades / title resources
 *     0x05/0x06  CAPCOM startup logo/notice. 0x05 sets up its UI; 0x06 only
 *                leaves once Confirm (0x2000) or 0x1000000 is held, then runs
 *                the game's own 0x85F118 cleanup and enters 0x07.
 *     0x07       startup hold (helper ends with the game's own 0x85F118 cleanup)
 *     0x08..0x0b alternate startup health notice with a 120-unit timer:
 *                0x08/0x0a build it, 0x0b only leaves once its timer is done
 *                AND Confirm (0x2000) or 0x1000000 is held.
 *     0x0e       health notice / pre-roll helper 0x87ED84:
 *                substates 0/2/3 = health notice (title GUI 3), 4/7 = a
 *                movie-GUI pre-roll request, 8 = close GUI 3 and return done.
 *                This is NOT the opening CG.
 *     0x0f       opening CG (helper 0x87EFC8, uses title+0x6c and title+5,
 *                plays movie06). The original helper owns playback and A-skip.
 *     0x10       title screen (Press A; its handler builds the title UI and
 *                normally enters 0x11 when Confirm is pressed)
 *     0x11       the Main Menu
 *
 *   Confirmed in-game order: CAPCOM logo (0x06) -> health notice (0x0e) ->
 *   opening CG (0x0f) -> title screen (0x10) -> Main Menu (0x11).
 *   While the one-shot boot skip is armed:
 *     - state 0x06 gets Confirm for that update only. The original handler
 *       then runs its own cleanup and enters 0x07, skipping the CAPCOM logo
 *       gate (the logo UI can be visible for at most the one setup frame);
 *     - state 0x0b has its timer cleared and gets Confirm for that update only;
 *     - state 0x0e has its helper sub-state forced to 8 BEFORE the original
 *       update. The helper closes title GUI 3 and returns 1, so the title
 *       machine immediately enters 0x0f; the health notice is never opened;
 *     - state 0x0f (the opening CG) is normally NOT modified. No Confirm is
 *       injected and no timer is touched, so the CG plays normally and the
 *       original handler remains responsible for skipping on a player's A.
 *       The default-OFF "Skip opening movie" option (Forge Plugin UI) adds a
 *       temporary Confirm here when enabled; the original CG handler performs
 *       its own skip and enters 0x10, then the normal title/save routing
 *       continues automatically;
 *     - state 0x10 is the game's own title screen. It is skipped WITHOUT
 *       injecting any key: the handler's inner "Confirm pressed" branch
 *       (0x87BBEC tst r5,r6 / beq 0x87D384, two words) is hooked and the
 *       fall-through to the confirm path 0x87BBF4 is forced for the update.
 *       This happens AFTER the original handler has built its title UI in the
 *       same update, so the game's own normal transition code (GUI/movie
 *       requests and fade setup) still runs; only the user's key press is
 *       replaced by a programmatic branch. If the interior hook cannot be
 *       installed, the plugin falls back to a temporary Confirm on 0x10 so
 *       boot never stalls;
 *     - the game's fade transition update (main+0x739578) is accelerated
 *       while boot_skip is armed: every busy transition is marked for its
 *       original completion branch before the original update runs. That
 *       branch sets the target color at once and, importantly, still invokes
 *       the transition's completion callback (vtable+0x40) before retiring
 *       it. Fades therefore complete in one transition update with no
 *       interpolation, while GUI/movie callbacks run as the game expects.
 *     - fade-busy (0x5F85FC) still reports the game's real value throughout
 *       boot, so the title state machines wait for that one completion update
 *       and never overwrite an active transition before its callback fires.
 *       This is what lets the startup notice, CG and title hand over cleanly
 *       without covering the opening with the previous screen.
 *   Every injected bit is restored immediately after the update. The boot skip
 *   switches itself off as soon as state 0x11 is reached.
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
typedef int64_t s64;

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
extern int forge_fs_openFile(const char *path, u32 mode, u32 *out_handle);
extern int forge_fs_getFileSize(u32 handle, s64 *out_size);
extern int forge_fs_readFile(u32 handle, s64 offset, void *buffer, u32 size);
extern void forge_fs_closeFile(u32 handle);
extern bool forge_fs_mountSaveData(void);
extern void forge_fs_unmountSaveData(void);
extern bool quick_skip_opening_get(void);
extern void quick_skip_opening_menu(void);

#define EXPORT __attribute__((visibility("default")))

/* Addresses are runtime addresses 0x00200000 + these main-text offsets. */
#define TEXT_OFF_TITLE_UPDATE 0x67B544u
#define EXPECT_TITLE_WORD0 0xE92D47F0u /* push {r4-r10, lr} */
#define EXPECT_TITLE_WORD1 0xE24DDF42u /* sub  sp, sp, #0x108 */

/* Inside the state-0x10 (title screen) handler:
 *   0087bbec  tst r5, r6
 *   0087bbf0  beq 0x87d384      (no Confirm -> title timer / idle path)
 *   0087bbf4  confirm path      (sets state 0x11 and runs its GUI setup)
 * The two words are replaced by Forge's interior hook. The detour in
 * title_skip.S reproduces both original instructions when no force is
 * requested, and otherwise falls into the confirm path without any key. */
#define TEXT_OFF_TITLE_INPUT_BRANCH 0x67BBECu
#define EXPECT_TITLE_BRANCH_WORD0 0xE1150006u /* tst r5, r6 */
#define EXPECT_TITLE_BRANCH_WORD1 0x0A0005E3u /* beq 0x87d384 */
#define TEXT_OFF_TITLE_CONFIRM_PATH 0x67BBF4u
#define TEXT_OFF_TITLE_NO_CONFIRM_PATH 0x67D384u

/* Inside the state-0x11 main-menu handler's shared input routine:
 *   0087d44c  cmp r0, #1
 *   0087d450  bne 0x87d7fc
 *   0087d454  confirm path: state = title+0x60d + 0x12 (index 1 -> 0x13)
 * The interior hook lets the plugin force the Continue path and set the menu
 * index to 1 without a key press. */
#define TEXT_OFF_TITLE_CONTINUE_BRANCH 0x67D44Cu
#define EXPECT_TITLE_CONTINUE_WORD0 0xE3500001u /* cmp r0, #1 */
#define EXPECT_TITLE_CONTINUE_WORD1 0x1A0000E9u /* bne 0x87d7fc */
#define TEXT_OFF_TITLE_CONTINUE_PATH 0x67D454u
#define TEXT_OFF_TITLE_NO_CONTINUE_PATH 0x67D7FCu

/* Inside the Character Select save-list UI (title Continue helper state 1
 * updates cUIODataLoadUpper/Lower, whose state-0x0d handler tests A):
 *   005e2a4c  tst r5, #0x2000
 *   005e2a50  beq 0x5e2c18      (no Confirm -> list update finishes)
 *   005e2a54  Confirm path       (validates the row and opens the
 *                                 "是否选择此角色？" cUIOWindowDialog)
 * The interior hook forces the Confirm path for the update without touching
 * the system's input mask. */
#define TEXT_OFF_CHARSELECT_CONFIRM_CHECK 0x3E2A4Cu
#define EXPECT_CHARSELECT_CONFIRM_WORD0 0xE3150A02u /* tst r5, #0x2000 */
#define EXPECT_CHARSELECT_CONFIRM_WORD1 0x0A000070u /* beq 0x5e2c18 */
#define TEXT_OFF_CHARSELECT_CONFIRM_PATH 0x3E2A54u
#define TEXT_OFF_CHARSELECT_NO_CONFIRM_PATH 0x3E2C18u

/* Shared save-slot selection UI (called by the title state-0x13 helper at
 * main+0x67FD6C). Hook its function entry so the single-save auto-load can
 * set the only valid slot and hold Confirm for every frame the UI runs,
 * regardless of which helper/UI sub-state the game reaches first. */
#define TEXT_OFF_SAVE_UI 0x681F50u
#define EXPECT_SAVE_UI_WORD0 0xE92D41F0u /* push {r4, r5, r6, r7, r8, lr} */
#define EXPECT_SAVE_UI_WORD1 0xE24DD008u /* sub  sp, sp, #8 */

#define TEXT_OFF_FADE_BUSY 0x3F85FCu
#define EXPECT_FADE_WORD0 0xE5900054u /* ldr  r0, [r0, #0x54] */
#define EXPECT_FADE_WORD1 0xE3500000u /* cmp  r0, #0 */

/* Shared fade transition update, called through its vtable. The original
 * completion branch (0x739660) sets the target color, calls the optional
 * completion callback (vtable+0x40 when byte +0x61 is set), then clears the
 * active 0x800 flag when the target alpha is zero. */
#define TEXT_OFF_TRANSITION_UPDATE 0x539578u
#define EXPECT_TRANSITION_WORD0 0xE92D4830u /* push {r4, r5, fp, lr} */
#define EXPECT_TRANSITION_WORD1 0xE1A04000u /* mov  r4, r0 */
#define TRANSITION_STATUS_OFFSET 0x60u
#define TRANSITION_ELAPSED_OFFSET 0x5Cu
#define TRANSITION_DURATION_OFFSET 0x58u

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
/* UI manager: *(*slot) is the manager, +0x148 the base screen, its +0x34 the
 * shared UI object array; entry 8 is the game's cUIOWindowDialog. */
#define UI_MANAGER_GOT_OFFSET 0x1838BD8u
#define UI_MANAGER_BASE_OFFSET 0x148u
#define UI_BASE_UI_LIST_OFFSET 0x34u
#define UI_SHARED_DIALOG_INDEX 8u
#define DIALOG_VTABLE_OFFSET 0x1778E54u
#define DIALOG_STATE_OFFSET 0x4Cu
#define DIALOG_MODE_OFFSET 0x50u
#define DIALOG_RESULT_OFFSET 0x54u
#define DIALOG_BUTTON_OFFSET 0x58u
#define DIALOG_CHOICE_OFFSET 0x6Cu
#define MENU_INPUT_OFFSET 0x6BFCu /* action mask read by the title sequence */
#define MENU_CONFIRM 0x2000u
#define TITLE_STATE_OFFSET 0x4u
#define TITLE_TIMER_OFFSET 0x68u
#define STATE_CAPCOM_LOGO 0x06u
#define STATE_NOTICE 0x0Bu
#define STATE_OPENING 0x0Eu
#define STATE_CG 0x0Fu
#define STATE_TITLE_SCREEN 0x10u
#define STATE_MAIN_MENU 0x11u
#define STATE_CONTINUE 0x13u
#define STATE_TITLE_DONE 0x1Du

/* Ms. game title / save-data state fields. */
#define TITLE_CONTINUE_INNER_OFFSET 0x3Eu
#define TITLE_SAVE_SELECTED_OFFSET 0x679u
#define TITLE_MAIN_INDEX_OFFSET 0x60Du
#define TITLE_CONTINUE_HELPER_SUBSTATE 5u
/* The actual save-slot list shown by the Continue helper 0x87F9D8 is its
 * sub-state 1 (observed on hardware: helper 01, row 03 -> 00, then helper 03
 * after the player confirms). title+0x3D is the list row (save-slot index)
 * that the helper keeps in sync with the game's cursor. */
#define TITLE_SAVE_LIST_HELPER_SUBSTATE 1u
#define TITLE_SAVE_LIST_ROW_OFFSET 0x3Du
/* The "是否选择此角色？" prompt shown by the Character Select UI while the
 * helper stays in sub-state 1. The game ignores a Confirm that stays held
 * after it opens the prompt, so send short presses separated by release
 * frames until the helper advances. */
#define AUTO_LOAD_PULSE_INTERVAL 20u
#define AUTO_LOAD_MAX_PULSES 12u
/* If the programmatic Character Select path cannot find/answer the prompt,
 * fall back to the v1.24 key pulse after this many frames. */
#define AUTO_LOAD_PROGRAMMATIC_TIMEOUT 90u

/* MHGU Switch save file ("system"): 5,159,100 bytes. After its 0x24-byte
 * container header, body+4..6 is the three-byte "slot in use" array; body+7
 * is the last-played slot. These are the absolute file offsets. */
#define SAVE_FILE_SIZE 5159100u
#define SAVE_HEADER_READ_SIZE 0x2Cu
#define SAVE_SLOT_USED_OFFSET 0x28u
#define SAVE_LAST_PLAYED_OFFSET 0x2Bu

/* Helper 0x87ED84 sub-state 8 closes title GUI 3 and returns "done". */
#define OPENING_DONE_SUBSTATE 8u

/* Frames are counted by forge_onUpdate (observed about 60/s in the title). */
#define LOAD_GRACE_FRAMES 1200u /* after title stops / reaches its done state */
#define LOAD_MAX_FRAMES 3600u   /* absolute cap after Continue is opened */

/* Referenced by the naked interior-branch detour in title_skip.S. */
volatile u32 title_force_confirm_path;
u32 title_branch_confirm_target;
u32 title_branch_no_confirm_target;
extern void title_confirm_branch_detour(void);
volatile u32 title_force_continue_path;
u32 title_continue_confirm_target;
u32 title_continue_no_confirm_target;
extern void title_continue_branch_detour(void);
volatile u32 charselect_force_confirm;
u32 charselect_confirm_target;
u32 charselect_no_confirm_target;
extern void charselect_confirm_branch_detour(void);

static u32 main_text;
static u32 (*orig_title_update)(u32 title);
static u32 (*orig_save_ui)(u32 title);
static u32 (*orig_fade_busy)(u32 owner);
static void (*orig_transition_update)(u32 transition);
static void *title_branch_orig;
static bool title_branch_installed;
static void *title_continue_orig;
static bool title_continue_hook_installed;
static void *charselect_branch_orig;
static bool charselect_branch_installed;
static void (*orig_pose_start)(u32 title);
static u32 (*orig_pose_wait)(u32 object);
static u32 (*orig_sound_fade_wait)(u32 sound);
static void (*sound_finish_cleanup)(u32 sound);
static bool title_installed;
static bool save_ui_installed;
static bool fade_installed;
static bool transition_installed;
static bool fade_fast_installed;
static bool pose_installed;
static bool pose_wait_installed;
static bool pose_skip_enabled;
static bool sound_wait_installed;
static bool sound_skip_enabled;

static bool boot_skip = true;
static bool load_skip;
static u32 g_title_object;
static u32 frames;
static u32 last_title_frame;
static u32 load_start_frame;
static u32 load_done_frame;
static bool load_done_seen;
static bool logged_confirm_06;
static bool logged_health_skip;
static bool logged_cg_seen;
static bool logged_cg_done;
static bool logged_cg_auto_skip;
static bool logged_notice_seen;
static bool logged_notice_auto;
static bool logged_title_skip;
static bool logged_main_menu;
static bool logged_continue;
static bool logged_title_done;
static bool logged_load_end;
static bool logged_pose_skip;
static bool logged_sound_skip;

/* Save-slot probe and automatic routing at the end of the opening CG. */
static bool save_probe_done;
static bool save_probe_ok;
static u32 save_slot_flags[3];
static u32 save_last_played;
static u32 save_slot_count;
static u32 save_first_slot;
static bool boot_auto_continue_pending;
static bool boot_auto_load_single;
static bool auto_load_active;
static bool logged_save_route;
static bool logged_auto_continue;
static bool logged_auto_continue_retry;
static bool logged_auto_load_start;
static bool logged_auto_load_list;
static bool logged_auto_load_phase;
static bool logged_auto_load_end;
static u32 logged_auto_load_inner = 0xFFFFFFFFu;
static bool logged_auto_load_diag;
static u32 logged_auto_load_diag_a;
static u32 logged_auto_load_diag_b;
static bool auto_load_pulse_started;
static u32 auto_load_pulse_last_frame;
static u32 auto_load_pulse_count;
static bool auto_load_pulse_pending;
static u32 auto_load_pulse_system;
static u32 auto_load_pulse_saved_input;
static bool charselect_force_started;
static u32 charselect_force_first_frame;
static bool charselect_use_pulse_fallback;
static bool logged_charselect_force;
static bool logged_charselect_answer;
static bool logged_charselect_fallback;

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

/* The fade system's owner/transition can live in the game's main data as well
 * as the heap; only reject null, misaligned and out-of-window pointers. */
static bool fade_pointer_ok(u32 value)
{
    return value >= 0x00010000u && value < 0xF0000000u && (value & 3u) == 0;
}

static u32 system_object(void)
{
    u32 system;
    if (!main_text)
        return 0;
    system = read32(main_text + SYSTEM_POINTER_SLOT);
    return pointer_ok(system) ? system : 0;
}

/* Temporarily OR Confirm into the game's action mask. Returns the system
 * object when a bit was added (0 when the player already holds Confirm or no
 * system object is available); the caller restores saved_input afterwards. */
static u32 inject_confirm_bit(u32 *saved_input)
{
    u32 system = system_object();
    u32 address, current;

    if (!system)
        return 0;
    address = system + MENU_INPUT_OFFSET;
    current = read32(address);
    if ((current & MENU_CONFIRM) != 0)
        return 0;
    write32(address, current | MENU_CONFIRM);
    *saved_input = current;
    return system;
}

/* The game's single-line modal (cUIOWindowDialog, shared UI object 8) reads a
 * yes/no answer from +0x54 and writes it through its own update to +0x4c=3.
 * During auto-load the Character Select list opens it for
 * "是否选择此角色？". Answer it directly, exactly as the modal's own A handler
 * would: result 1 (yes), A in +0x58, choice 0, and state 3 (answered). The
 * caller then closes the modal and runs its normal confirmation side effects;
 * no key is injected into sFestaPad. */
static bool answer_character_prompt_yes(void)
{
    u32 global, manager, base, list, dialog, vtable, state, mode;

    if (!main_text)
        return false;
    global = read32(main_text + UI_MANAGER_GOT_OFFSET);
    if (!fade_pointer_ok(global))
        return false;
    manager = read32(global);
    if (!fade_pointer_ok(manager))
        return false;
    base = read32(manager + UI_MANAGER_BASE_OFFSET);
    if (!fade_pointer_ok(base))
        return false;
    list = read32(base + UI_BASE_UI_LIST_OFFSET);
    if (!fade_pointer_ok(list))
        return false;
    dialog = read32(list + UI_SHARED_DIALOG_INDEX * 4u);
    if (!fade_pointer_ok(dialog))
        return false;
    vtable = read32(dialog);
    if (vtable != main_text + DIALOG_VTABLE_OFFSET)
        return false;
    state = read32(dialog + DIALOG_STATE_OFFSET);
    mode = read32(dialog + DIALOG_MODE_OFFSET);
    if (state != 2u || (mode != 1u && mode != 4u))
        return false;

    write32(dialog + DIALOG_RESULT_OFFSET, 1u);
    write32(dialog + DIALOG_BUTTON_OFFSET, MENU_CONFIRM);
    write8(dialog + DIALOG_CHOICE_OFFSET, 0u);
    write32(dialog + DIALOG_STATE_OFFSET, 3u);
    return true;
}

/* Read the first bytes of an MHGU "system" save file through Forge's nn::fs
 * wrapper. The caller must hold a Forge save mount; opening savedata:/ without
 * one aborts the game with Fs NotMounted (2002-6905). The size is checked
 * before the read because reading past EOF would abort the game inside nn::fs. */
static bool read_save_header(const char *path, u8 *header, u32 *out_size)
{
    u32 handle = 0;
    s64 size = 0;
    bool ok = false;

    if (!forge_fs_openFile(path, 1u /* read */, &handle))
        return false;
    if (forge_fs_getFileSize(handle, &size) && size == (s64)SAVE_FILE_SIZE) {
        if (forge_fs_readFile(handle, 0, header, SAVE_HEADER_READ_SIZE)) {
            *out_size = (u32)size;
            ok = true;
        }
    }
    forge_fs_closeFile(handle);
    return ok;
}

/* MHGU Switch save container: bytes 0x28..0x2A are the three "slot in use"
 * flags (0 = empty, nonzero = a save exists), 0x2B is the last-played slot.
 * The plugin only reads these bytes; it never writes the save. */
static void probe_save_slots(void)
{
    u8 header[SAVE_HEADER_READ_SIZE];
    u32 size = 0;
    const char *path = "system";
    bool ok;
    u32 i, count = 0, first = 0xFFFFFFFFu;

    if (save_probe_done)
        return;
    save_probe_done = true;
    /* The game's own save mount is refcounted and is not held at the title
     * screen. Forge only maps savedata:/ while forge_fs_mountSaveData() is
     * held, so mount first and always pair it with an unmount. A failed mount
     * has already cleaned itself up in Forge: do not unmount it and never call
     * openFile on an unmounted savedata:/ (that aborts the game). */
    if (!forge_fs_mountSaveData()) {
        save_probe_ok = false;
        save_slot_count = 0;
        save_first_slot = 0;
        forge_log(2, "[quick-start] boot: save probe failed (mount); treating as no saves");
        return;
    }
    ok = read_save_header("savedata:/system", header, &size);
    if (!ok) {
        path = "system_backup";
        ok = read_save_header("savedata:/system_backup", header, &size);
    }
    forge_fs_unmountSaveData();
    if (!ok) {
        save_probe_ok = false;
        save_slot_count = 0;
        save_first_slot = 0;
        forge_log(2, "[quick-start] boot: save probe failed (system/system_backup open, size or read); treating as no saves");
        return;
    }
    save_probe_ok = true;
    for (i = 0; i < 3u; ++i) {
        save_slot_flags[i] = header[SAVE_SLOT_USED_OFFSET + i];
        if (save_slot_flags[i] != 0) {
            ++count;
            if (first == 0xFFFFFFFFu)
                first = i;
        }
    }
    save_slot_count = count;
    save_first_slot = (first == 0xFFFFFFFFu) ? 0u : first;
    save_last_played = header[SAVE_LAST_PLAYED_OFFSET];
    forge_log(1, "[quick-start] boot: save probe %s size=%u flags=%02x/%02x/%02x last_played=%u count=%u",
              path, size, save_slot_flags[0], save_slot_flags[1], save_slot_flags[2],
              save_last_played, save_slot_count);
}

static u32 title_update_detour(u32 title)
{
    u32 before, outer, injected_system = 0, saved_input = 0;
    bool injected = false, auto_continue_attempt = false;
    bool skip_opening = quick_skip_opening_get();
    u32 result, after, after_outer;

    charselect_force_confirm = 0u;

    if (!pointer_ok(title))
        return orig_title_update(title);

    g_title_object = title;

    before = read32(title + TITLE_STATE_OFFSET);
    outer = before & 0xFFu;

    /* Temporary diagnostics for the single-save auto-load path. Log every
     * distinct title/helper/UI tuple while the automatic Continue window is
     * active, so the real sub-state used by the save-slot UI is visible even
     * if neither the UI nor the old helper-substate path can act. */
    if (auto_load_active) {
        u32 helper_state = (before >> 8) & 0xFFu;
        u32 inner_state = read8(title + TITLE_CONTINUE_INNER_OFFSET);
        u32 row = read8(title + 0x3Du);
        u32 flag49 = read8(title + 0x49u);
        u32 slot = read8(title + TITLE_SAVE_SELECTED_OFFSET);
        u32 page = read8(title + 0x67Cu);
        u32 flag42 = read8(title + 0x42u);
        u32 menu = read8(title + TITLE_MAIN_INDEX_OFFSET);
        u32 diag_a = outer | (helper_state << 8) | (inner_state << 16) | (row << 24);
        u32 diag_b = flag49 | (slot << 8) | (page << 16) | (menu << 24);

        if (!logged_auto_load_diag || diag_a != logged_auto_load_diag_a ||
            diag_b != logged_auto_load_diag_b) {
            logged_auto_load_diag = true;
            logged_auto_load_diag_a = diag_a;
            logged_auto_load_diag_b = diag_b;
            forge_log(1, "[quick-start] boot: auto-load diag outer=%02x helper=%02x inner=%02x row=%02x f49=%02x slot=%02x page=%02x f42=%02x menu=%02x",
                      outer, helper_state, inner_state, row, flag49, slot, page, flag42, menu);
        }
    }

    if (boot_skip && outer == STATE_OPENING) {
        /* State 0x0E is the health notice / pre-roll helper, not the opening
         * CG. Force its cleanup sub-state 8 before the original update runs:
         * the helper closes title GUI 3 and returns 1, and the title machine
         * advances to state 0x0F. No health notice is opened or displayed. */
        u32 sub = (before >> 8) & 0xFFu;
        if (sub != OPENING_DONE_SUBSTATE) {
            before = (before & ~0x0000FF00u) | (OPENING_DONE_SUBSTATE << 8);
            write32(title + TITLE_STATE_OFFSET, before);
        }
        if (!logged_health_skip) {
            logged_health_skip = true;
            forge_log(1, "[quick-start] boot: health notice skipped (state 0e -> 0f)");
        }
    }

    if (boot_skip && outer == STATE_CG && !logged_cg_seen) {
        logged_cg_seen = true;
        if (skip_opening)
            forge_log(1, "[quick-start] boot: opening CG reached (state 0f); Skip opening movie is ON, auto-Confirm armed");
        else
            forge_log(1, "[quick-start] boot: opening CG reached (state 0f); auto-Confirm disabled, original A-skip active");
    }

    /* The CG finished (or the player skipped it with A) and state 0x10 is the
     * title screen. Decide where to go from the number of saves in the
     * mounted MHGU "system" file: none -> Main Menu, one -> automatic Continue
     * and automatic load, more -> automatic Continue with the save-slot
     * selection left to the player. */
    if (boot_skip && outer == STATE_TITLE_SCREEN && !save_probe_done) {
        probe_save_slots();
        boot_auto_continue_pending = save_probe_ok && save_slot_count > 0;
        boot_auto_load_single = save_probe_ok && save_slot_count == 1;
        if (!logged_save_route) {
            logged_save_route = true;
            if (save_slot_count == 0)
                forge_log(1, "[quick-start] boot: save route: no saves -> Main Menu");
            else if (save_slot_count == 1)
                forge_log(1, "[quick-start] boot: save route: one save in slot %u -> skip Main Menu, auto-Continue and auto-load",
                          save_first_slot);
            else
                forge_log(1, "[quick-start] boot: save route: %u saves -> skip Main Menu, open Continue save selection",
                          save_slot_count);
        }
    }

    if (boot_skip && outer == STATE_NOTICE && !logged_notice_seen) {
        logged_notice_seen = true;
        forge_log(1, "[quick-start] boot: startup health notice seen (state 0b, timer=%08x); auto-Confirm armed",
                  read32(title + TITLE_TIMER_OFFSET));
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

    /* Press A automatically on the CAPCOM startup logo (state 0x06) and the
     * alternate startup health notice (state 0x0B). State 0x0F is the opening
     * CG and is normally deliberately NOT touched: it must play normally, and
     * the player's A is left to the original state handler so A can skip it.
     * Only when the default-OFF "Skip opening movie" option is enabled does it
     * get a temporary Confirm, making the original CG handler run its own skip
     * path and enter 0x10. The opening CG timer is still not modified.
     * State 0x10 (the title screen) is skipped programmatically through the
     * interior branch hook below, not by injecting Confirm. Only if that hook
     * could not be installed does 0x10 fall back to the temporary Confirm. The
     * startup notice's own timer is cleared below as well. The player's real
     * input is restored after the update. */
    if (boot_skip && (outer == STATE_CAPCOM_LOGO || outer == STATE_NOTICE ||
                      (outer == STATE_CG && skip_opening) ||
                      (outer == STATE_TITLE_SCREEN && !title_branch_installed))) {
        u32 system = system_object();
        if (system) {
            u32 address = system + MENU_INPUT_OFFSET;
            u32 current = read32(address);
            if ((current & MENU_CONFIRM) == 0) {
                write32(address, current | MENU_CONFIRM);
                injected = true;
                injected_system = system;
                saved_input = current;
                if (outer == STATE_CAPCOM_LOGO) {
                    if (!logged_confirm_06) {
                        logged_confirm_06 = true;
                        forge_log(1, "[quick-start] boot: CAPCOM startup logo auto-skipped (state 06 -> 07)");
                    }
                } else if (outer == STATE_CG && skip_opening) {
                    if (!logged_cg_auto_skip) {
                        logged_cg_auto_skip = true;
                        forge_log(1, "[quick-start] boot: opening CG skipped by option (state 0f, Confirm injected)");
                    }
                }
            }
        }
    }

    /* Do not make the alternate startup notice wait out its built-in timeout. */
    if (boot_skip && outer == STATE_NOTICE)
        write32(title + TITLE_TIMER_OFFSET, 0u);

    /* Continue flow: skip the title's fixed wait timers. */
    if (load_skip && outer == STATE_CONTINUE)
        write32(title + TITLE_TIMER_OFFSET, 0u); /* float 0.0f */

    if (load_skip)
        last_title_frame = frames;

    /* Force the original title handler's own Confirm path for this update.
     * The flag is read by the interior hook at 0x87BBEC (title_skip.S), which
     * branches to the normal confirm path without touching any input bit. */
    if (title_branch_installed)
        title_force_confirm_path = (boot_skip && outer == STATE_TITLE_SCREEN) ? 1u : 0u;

    /* A retry on a later frame: we are already at the Main Menu (0x11) and
     * still want to enter Continue (0x13) on behalf of the player. */
    if (boot_auto_continue_pending && outer == STATE_MAIN_MENU) {
        auto_continue_attempt = true;
        if (title_continue_hook_installed) {
            title_force_continue_path = 1u;
        } else {
            /* Fallback for a runtime without the interior hook: select the
             * Continue entry and supply Confirm for this update only. */
            write8(title + TITLE_MAIN_INDEX_OFFSET, 1u);
            injected_system = inject_confirm_bit(&saved_input);
            if (injected_system)
                injected = true;
        }
    }

    /* Single save on the actual save-slot list: the Continue helper
     * 0x87F9D8 sub-state 1 is the "Character Select" list (hardware log:
     * helper=01, title+0x3d=03 -> 00). Pressing Confirm on the character row
     * opens the game's own "是否选择此角色？" prompt while the helper is still
     * 1. v1.25 replaces that key press with an interior branch hook: the
     * Character Select UI's own Confirm path is taken for this update without
     * modifying sFestaPad. Once the prompt exists, its cUIOWindowDialog is
     * answered directly (yes result, state 3) instead of injecting a second
     * Confirm. If that hook cannot be installed, the v1.24 press/release pulse
     * mechanism below remains as a fallback. */
    if (auto_load_active && load_skip && outer == STATE_CONTINUE) {
        u32 helper_sub = (before >> 8) & 0xFFu;
        u32 row = read8(title + TITLE_SAVE_LIST_ROW_OFFSET);

        if (helper_sub == TITLE_SAVE_LIST_HELPER_SUBSTATE && row == save_first_slot &&
            save_first_slot < 3u) {
            bool use_pulse = !charselect_branch_installed;

            write8(title + TITLE_SAVE_SELECTED_OFFSET, (u8)save_first_slot);

            if (charselect_branch_installed) {
                if (!charselect_force_started) {
                    charselect_force_started = true;
                    charselect_force_first_frame = frames;
                }
                charselect_force_confirm = 1u;
                if (!logged_charselect_force) {
                    logged_charselect_force = true;
                    forge_log(1, "[quick-start] boot: auto-load single save: forcing Character Select confirm branch (helper=01 row=%02x slot=%02x; no key input)",
                              row, save_first_slot);
                }
                if (answer_character_prompt_yes() && !logged_charselect_answer) {
                    logged_charselect_answer = true;
                    forge_log(1, "[quick-start] boot: auto-load single save: answering Character Select prompt YES directly (helper=01 row=%02x slot=%02x; no key input)",
                              row, save_first_slot);
                }
                if (!charselect_use_pulse_fallback &&
                    (u32)(frames - charselect_force_first_frame) >=
                        AUTO_LOAD_PROGRAMMATIC_TIMEOUT) {
                    charselect_use_pulse_fallback = true;
                    if (!logged_charselect_fallback) {
                        logged_charselect_fallback = true;
                        forge_log(2, "[quick-start] boot: auto-load single save: programmatic Character Select path timed out; falling back to key pulses");
                    }
                }
                use_pulse = charselect_use_pulse_fallback;
            }

            if (use_pulse &&
                auto_load_pulse_count < AUTO_LOAD_MAX_PULSES &&
                (!auto_load_pulse_started ||
                 (u32)(frames - auto_load_pulse_last_frame) >= AUTO_LOAD_PULSE_INTERVAL)) {
                u32 pulse_saved_input = 0;
                u32 pulse_system = 0;

                auto_load_pulse_started = true;
                auto_load_pulse_last_frame = frames;
                ++auto_load_pulse_count;
                if (!injected)
                    pulse_system = inject_confirm_bit(&pulse_saved_input);
                if (pulse_system) {
                    auto_load_pulse_pending = true;
                    auto_load_pulse_system = pulse_system;
                    auto_load_pulse_saved_input = pulse_saved_input;
                }
                if (!logged_auto_load_list) {
                    logged_auto_load_list = true;
                    forge_log(1, "[quick-start] boot: auto-load single save: injecting Confirm in save list (helper=01 row=%02x slot=%02x)",
                              row, save_first_slot);
                } else {
                    forge_log(1, "[quick-start] boot: auto-load single save: Confirm pulse %u in save list (helper=01 row=%02x slot=%02x)",
                              auto_load_pulse_count, row, save_first_slot);
                }
            }
        }
    }

    /* Single save: while the Continue helper (0x87F9D8 substate 5) is driving
     * its shared save-slot UI (0x881F50), choose the only used slot and press
     * Confirm through the game's own menu input path. The UI's load phase
     * begins at inner sub-state 0x10; after that we never inject anything. */
    if (!save_ui_installed && auto_load_active && load_skip && outer == STATE_CONTINUE) {
        u32 helper_sub = (before >> 8) & 0xFFu;
        u32 inner = read8(title + TITLE_CONTINUE_INNER_OFFSET);

        if (helper_sub == TITLE_CONTINUE_HELPER_SUBSTATE &&
            inner >= 3u && inner <= 0x0Fu && save_first_slot < 3u) {
            write8(title + TITLE_SAVE_SELECTED_OFFSET, (u8)save_first_slot);
            if (!injected) {
                injected_system = inject_confirm_bit(&saved_input);
                if (injected_system)
                    injected = true;
            }
            if (!logged_auto_load_start) {
                logged_auto_load_start = true;
                forge_log(1, "[quick-start] boot: auto-load single save: injecting Confirm for slot %u (helper=05 inner=%02x sel=%02x page=%02x)",
                          save_first_slot, inner,
                          read8(title + TITLE_SAVE_SELECTED_OFFSET),
                          read8(title + 0x67Cu));
            }
            if (inner != logged_auto_load_inner) {
                logged_auto_load_inner = inner;
                forge_log(1, "[quick-start] boot: auto-load single save: UI sub-state %02x", inner);
            }
        } else if (helper_sub == TITLE_CONTINUE_HELPER_SUBSTATE &&
                   inner >= 0x10u && !logged_auto_load_phase) {
            logged_auto_load_phase = true;
            forge_log(1, "[quick-start] boot: auto-load single save: load phase reached (inner=%02x sel=%02x)",
                      inner, read8(title + TITLE_SAVE_SELECTED_OFFSET));
        }
    }

    result = orig_title_update(title);
    charselect_force_confirm = 0u;

    title_force_confirm_path = 0u;
    if (auto_continue_attempt)
        title_force_continue_path = 0u;

    if (injected)
        write32(injected_system + MENU_INPUT_OFFSET, saved_input);

    after = read32(title + TITLE_STATE_OFFSET);
    after_outer = after & 0xFFu;

    if (boot_skip && outer == STATE_TITLE_SCREEN &&
        after_outer == STATE_MAIN_MENU && !logged_title_skip) {
        logged_title_skip = true;
        if (title_branch_installed)
            forge_log(1, "[quick-start] boot: title screen skipped programmatically (state 10 -> 11, no key input)");
        else
            forge_log(1, "[quick-start] boot: title screen advanced by fallback Confirm (state 10 -> 11)");
    }

    /* If saves exist, do not leave the Main Menu visible for a frame: call
     * the original title update once more immediately for state 0x11 while
     * the Continue branch hook selects index 1 (Continue). Keeping boot_skip
     * armed for this second call preserves the accelerated fade behaviour. */
    if (boot_skip && outer == STATE_TITLE_SCREEN &&
        after_outer == STATE_MAIN_MENU && boot_auto_continue_pending) {
        u32 second_result, second_after, second_outer;
        u32 second_system = 0, second_saved = 0;
        bool second_injected = false;

        if (title_continue_hook_installed) {
            title_force_continue_path = 1u;
        } else {
            write8(title + TITLE_MAIN_INDEX_OFFSET, 1u);
            second_system = inject_confirm_bit(&second_saved);
            if (second_system)
                second_injected = true;
        }
        second_result = orig_title_update(title);
        title_force_continue_path = 0u;
        if (second_injected)
            write32(second_system + MENU_INPUT_OFFSET, second_saved);
        second_after = read32(title + TITLE_STATE_OFFSET);
        second_outer = second_after & 0xFFu;
        if (second_outer == STATE_CONTINUE) {
            result = second_result;
            after = second_after;
            after_outer = second_outer;
            boot_auto_continue_pending = false;
            boot_skip = false;
            auto_load_active = boot_auto_load_single;
            logged_auto_load_list = false;
            auto_load_pulse_started = false;
            auto_load_pulse_last_frame = 0;
            auto_load_pulse_count = 0;
            logged_auto_load_diag = false;
            charselect_force_started = false;
            charselect_use_pulse_fallback = false;
            logged_charselect_force = false;
            logged_charselect_answer = false;
            logged_charselect_fallback = false;
            if (!logged_auto_continue) {
                logged_auto_continue = true;
                forge_log(1, "[quick-start] boot: auto-Continue opened (state 11 -> 13%s)",
                          boot_auto_load_single ? ", single save auto-load armed" : "");
            }
        } else if (second_outer != STATE_MAIN_MENU) {
            boot_auto_continue_pending = false;
            boot_skip = false;
            forge_log(2, "[quick-start] boot: auto-Continue stopped in unexpected state %02x", second_outer);
        } else if (!logged_auto_continue_retry) {
            logged_auto_continue_retry = true;
            forge_log(2, "[quick-start] boot: auto-Continue immediate attempt stayed in state 11; retrying on the next title update");
        }
    }

    /* Retry on later frames (the state-0x11 update arrived before the menu
     * was ready to accept Continue). */
    if (auto_continue_attempt) {
        if (after_outer == STATE_CONTINUE) {
            boot_auto_continue_pending = false;
            boot_skip = false;
            auto_load_active = boot_auto_load_single;
            logged_auto_load_list = false;
            auto_load_pulse_started = false;
            auto_load_pulse_last_frame = 0;
            auto_load_pulse_count = 0;
            logged_auto_load_diag = false;
            charselect_force_started = false;
            charselect_use_pulse_fallback = false;
            logged_charselect_force = false;
            logged_charselect_answer = false;
            logged_charselect_fallback = false;
            if (!logged_auto_continue) {
                logged_auto_continue = true;
                forge_log(1, "[quick-start] boot: auto-Continue opened (state 11 -> 13%s)",
                          boot_auto_load_single ? ", single save auto-load armed" : "");
            }
        } else if (after_outer == STATE_MAIN_MENU) {
            if (!logged_auto_continue_retry) {
                logged_auto_continue_retry = true;
                forge_log(2, "[quick-start] boot: auto-Continue retry stayed in state 11; will retry");
            }
        } else {
            boot_auto_continue_pending = false;
            boot_skip = false;
            forge_log(2, "[quick-start] boot: auto-Continue stopped in unexpected state %02x", after_outer);
        }
    }

    if (boot_skip && outer == STATE_CG && after_outer != STATE_CG &&
        !logged_cg_done) {
        logged_cg_done = true;
        forge_log(1, "[quick-start] boot: opening CG finished or skipped (state 0f -> %02x)",
                  after_outer);
    }

    if (boot_skip && outer == STATE_NOTICE && after_outer == STATE_OPENING &&
        !logged_notice_auto) {
        logged_notice_auto = true;
        if (injected)
            forge_log(1, "[quick-start] boot: startup health notice auto-advanced (state 0b -> 0e)");
        else
            forge_log(1, "[quick-start] boot: startup health notice advanced by player (state 0b -> 0e)");
    }

    if (boot_skip && after_outer == STATE_MAIN_MENU &&
        !boot_auto_continue_pending) {
        boot_skip = false;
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

    if (auto_load_active && outer == STATE_CONTINUE &&
        after_outer != STATE_CONTINUE) {
        auto_load_active = false;
        if (!logged_auto_load_end) {
            logged_auto_load_end = true;
            if (after_outer == STATE_TITLE_DONE)
                forge_log(1, "[quick-start] boot: auto-load single save: title sequence finished (state 1d, selected slot %02x)",
                          read8(title + TITLE_SAVE_SELECTED_OFFSET));
            else
                forge_log(2, "[quick-start] boot: auto-load single save: left Continue into state %02x", after_outer);
        }
    }

    return result;
}

/* Shared save-slot selection UI (main+0x881F50). When the single-save boot
 * route has opened Continue, put the only used slot into the UI's selected
 * slot field and hold Confirm for the whole original UI update. Unlike the
 * earlier helper-substate heuristic this runs on every call of the actual UI,
 * so it does not depend on title+5 or title+0x3e first reaching a guessed
 * value. The input mask is restored after the original UI update returns. */
static u32 save_ui_detour(u32 title)
{
    u32 saved_input = 0, injected_system = 0, state, helper_state, inner_state, result;
    bool injected = false;

    if (pointer_ok(title) && auto_load_active && load_skip) {
        state = read32(title + TITLE_STATE_OFFSET);
        if ((state & 0xFFu) == STATE_CONTINUE && save_first_slot < 3u) {
            helper_state = (state >> 8) & 0xFFu;
            inner_state = read8(title + TITLE_CONTINUE_INNER_OFFSET);
            write8(title + TITLE_SAVE_SELECTED_OFFSET, (u8)save_first_slot);
            injected_system = inject_confirm_bit(&saved_input);
            if (injected_system)
                injected = true;
            if (!logged_auto_load_start) {
                logged_auto_load_start = true;
                forge_log(1, "[quick-start] boot: auto-load single save: injecting Confirm for slot %u (save UI helper=%02x inner=%02x sel=%02x page=%02x)",
                          save_first_slot, helper_state, inner_state,
                          read8(title + TITLE_SAVE_SELECTED_OFFSET),
                          read8(title + 0x67Cu));
            }
            if (inner_state != logged_auto_load_inner) {
                logged_auto_load_inner = inner_state;
                forge_log(1, "[quick-start] boot: auto-load single save: UI sub-state %02x",
                          inner_state);
            }
            if (inner_state >= 0x10u && !logged_auto_load_phase) {
                logged_auto_load_phase = true;
                forge_log(1, "[quick-start] boot: auto-load single save: load phase reached (helper=%02x inner=%02x sel=%02x)",
                          helper_state, inner_state,
                          read8(title + TITLE_SAVE_SELECTED_OFFSET));
            }
        }
    }

    if (!orig_save_ui)
        return 0;
    result = orig_save_ui(title);
    if (injected)
        write32(injected_system + MENU_INPUT_OFFSET, saved_input);
    return result;
}

/* 0x5F85FC is "is the current screen fade/transition still busy?". During
 * boot we let it report the game's real value while transition_update_detour
 * finishes every fade in one update. This preserves the title machine's
 * fade/ordering semantics (and completion callbacks) without the long fade.
 * Only Continue save loading keeps the old "not busy" bypass. */
static u32 fade_busy_detour(u32 owner)
{
    if (boot_skip)
        return fade_fast_installed ? orig_fade_busy(owner) : 0u;
    if (load_skip)
        return 0;
    return orig_fade_busy(owner);
}

/* 0x739578 is the shared fade transition update. Mark a busy transition as
 * "at its target" (status bit 4) and let the original run its own completion
 * branch. That branch sets current=target immediately, calls the completion
 * callback if one was registered, and clears the 0x800 active flag for a
 * transparent target. Unlike overwriting the object, this preserves every
 * callback the notice/movie/title hand-over relies on. */
static void transition_update_detour(u32 transition)
{
    if (boot_skip && fade_pointer_ok(transition)) {
        u8 status = read8(transition + TRANSITION_STATUS_OFFSET);
        if ((status & 1u) != 0) {
            u32 duration = read32(transition + TRANSITION_DURATION_OFFSET);
            write32(transition + TRANSITION_ELAPSED_OFFSET, duration);
            write8(transition + TRANSITION_STATUS_OFFSET, (u8)(status | 4u));
        }
    }
    orig_transition_update(transition);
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

    /* Interior hook inside the state-0x10 title handler. Forge replaces the
     * two words (tst r5,r6 / beq 0x87d384) with a branch to our naked detour;
     * the detour either reproduces them or jumps to the normal confirm path
     * 0x87bbf4 without any key. */
    target = main_text + TEXT_OFF_TITLE_INPUT_BRANCH;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_TITLE_BRANCH_WORD0 && entry[1] == EXPECT_TITLE_BRANCH_WORD1) {
        title_branch_confirm_target = main_text + TEXT_OFF_TITLE_CONFIRM_PATH;
        title_branch_no_confirm_target = main_text + TEXT_OFF_TITLE_NO_CONFIRM_PATH;
        hook = forge_hook_create((void *)(uintptr_t)target,
                                 (void *)title_confirm_branch_detour,
                                 (void **)&title_branch_orig);
        (void)hook;
        if (title_branch_orig) {
            title_branch_installed = true;
        } else {
            forge_log(2, "[quick-start] title confirm branch hook failed at %08x (falling back to temporary Confirm on state 10)",
                      target);
        }
    } else {
        title_branch_confirm_target = 0;
        title_branch_no_confirm_target = 0;
        forge_log(2, "[quick-start] unexpected title confirm branch at %08x: %08x %08x (falling back to temporary Confirm on state 10)",
                  target, entry[0], entry[1]);
    }

    /* Interior hook inside the shared state-0x11 menu input routine. It lets
     * the plugin choose "Continue" and jump into the original confirm path
     * without a key press. */
    target = main_text + TEXT_OFF_TITLE_CONTINUE_BRANCH;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_TITLE_CONTINUE_WORD0 && entry[1] == EXPECT_TITLE_CONTINUE_WORD1) {
        title_continue_confirm_target = main_text + TEXT_OFF_TITLE_CONTINUE_PATH;
        title_continue_no_confirm_target = main_text + TEXT_OFF_TITLE_NO_CONTINUE_PATH;
        hook = forge_hook_create((void *)(uintptr_t)target,
                                 (void *)title_continue_branch_detour,
                                 (void **)&title_continue_orig);
        (void)hook;
        if (title_continue_orig) {
            title_continue_hook_installed = true;
        } else {
            forge_log(2, "[quick-start] title Continue branch hook failed at %08x (falling back to temporary Confirm on state 11)",
                      target);
        }
    } else {
        title_continue_confirm_target = 0;
        title_continue_no_confirm_target = 0;
        forge_log(2, "[quick-start] unexpected title Continue branch at %08x: %08x %08x (falling back to temporary Confirm on state 11)",
                  target, entry[0], entry[1]);
    }

    /* Interior hook inside the Character Select save-list UI. It forces the
     * list's own Confirm path (which validates the row and opens the
     * "是否选择此角色？" dialog) for one title update without putting A in the
     * game's input mask. v1.25 keeps the old key pulses as a fallback when
     * this hook cannot be installed. */
    target = main_text + TEXT_OFF_CHARSELECT_CONFIRM_CHECK;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_CHARSELECT_CONFIRM_WORD0 && entry[1] == EXPECT_CHARSELECT_CONFIRM_WORD1) {
        charselect_confirm_target = main_text + TEXT_OFF_CHARSELECT_CONFIRM_PATH;
        charselect_no_confirm_target = main_text + TEXT_OFF_CHARSELECT_NO_CONFIRM_PATH;
        hook = forge_hook_create((void *)(uintptr_t)target,
                                 (void *)charselect_confirm_branch_detour,
                                 (void **)&charselect_branch_orig);
        (void)hook;
        if (charselect_branch_orig) {
            charselect_branch_installed = true;
        } else {
            forge_log(2, "[quick-start] Character Select branch hook failed at %08x (falling back to key pulses)",
                      target);
        }
    } else {
        charselect_confirm_target = 0;
        charselect_no_confirm_target = 0;
        forge_log(2, "[quick-start] unexpected Character Select branch at %08x: %08x %08x (falling back to key pulses)",
                  target, entry[0], entry[1]);
    }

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

    target = main_text + TEXT_OFF_TRANSITION_UPDATE;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_TRANSITION_WORD0 && entry[1] == EXPECT_TRANSITION_WORD1) {
        hook = forge_hook_create((void *)(uintptr_t)target, (void *)transition_update_detour,
                                 (void **)&orig_transition_update);
        (void)hook;
        if (orig_transition_update) {
            transition_installed = true;
        } else {
            forge_log(2, "[quick-start] fade-transition hook failed at %08x (opening fades stay gradual)",
                      target);
        }
    } else {
        forge_log(2, "[quick-start] unexpected transition routine at %08x: %08x %08x (opening fades stay gradual)",
                  target, entry[0], entry[1]);
    }
    fade_fast_installed = transition_installed;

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

    /* Single-save auto-load: the shared save-slot selection UI. If this hook
     * cannot be installed, title_update_detour keeps the earlier helper-state
     * fallback for the single-save route. */
    target = main_text + TEXT_OFF_SAVE_UI;
    entry = (volatile const u32 *)(uintptr_t)target;
    if (entry[0] == EXPECT_SAVE_UI_WORD0 && entry[1] == EXPECT_SAVE_UI_WORD1) {
        hook = forge_hook_create((void *)(uintptr_t)target, (void *)save_ui_detour,
                                 (void **)&orig_save_ui);
        (void)hook;
        if (orig_save_ui) {
            save_ui_installed = true;
        } else {
            forge_log(2, "[quick-start] save-slot UI hook failed at %08x (single-save auto-load falls back to helper-state injection)",
                      target);
        }
    } else {
        forge_log(2, "[quick-start] unexpected save-slot UI at %08x: %08x %08x (single-save auto-load falls back to helper-state injection)",
                  target, entry[0], entry[1]);
    }

    forge_log(1, "[quick-start] installed: title=%08x fade=%08x transition=%08x title_skip=%08x title_continue=%08x save_ui=%08x charselect_step=%08x pose_skip=%u sound_skip=%u",
              title_installed ? main_text + TEXT_OFF_TITLE_UPDATE : 0u,
              fade_installed ? main_text + TEXT_OFF_FADE_BUSY : 0u,
              transition_installed ? main_text + TEXT_OFF_TRANSITION_UPDATE : 0u,
              title_branch_installed ? main_text + TEXT_OFF_TITLE_INPUT_BRANCH : 0u,
              title_continue_hook_installed ? main_text + TEXT_OFF_TITLE_CONTINUE_BRANCH : 0u,
              save_ui_installed ? main_text + TEXT_OFF_SAVE_UI : 0u,
              charselect_branch_installed ? main_text + TEXT_OFF_CHARSELECT_CONFIRM_CHECK : 0u,
              pose_skip_enabled ? 1u : 0u,
              sound_skip_enabled ? 1u : 0u);
}

EXPORT void forge_onUpdate(float dt)
{
    (void)dt;
    ++frames;

    /* Auto-load Confirm pulses stay set for the rest of the game frame so
     * the Character Select prompt (updated after the title update) sees them.
     * forge_onUpdate runs after the game's frame update: restore the player's
     * original menu input now. */
    if (auto_load_pulse_pending) {
        write32(auto_load_pulse_system + MENU_INPUT_OFFSET, auto_load_pulse_saved_input);
        auto_load_pulse_pending = false;
    }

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

/* Forge's Plugin UI section asks plugins to draw here.  Only the persistent
 * "Skip opening movie" checkbox belongs to this plugin; the old image picker
 * and startup overlay are gone. */
EXPORT void forge_onImGuiRender(void)
{
    quick_skip_opening_menu();
}
