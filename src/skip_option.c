/*
 * Persistent "skip opening movie" option and its Forge Plugin UI checkbox.
 *
 * The preference lives in the app-private sdmc: area (not savedata:/ and not
 * the game's saves).  It defaults to OFF when the file is missing or invalid.
 * Changing it takes effect on the next game launch; the opening CG handler is
 * only modified by quick_start.c when this option is enabled.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef uint8_t u8;
typedef uint32_t u32;
typedef int64_t s64;

extern void forge_log(int level, const char *fmt, ...);
extern int forge_fs_openFile(const char *path, u32 mode, u32 *out_handle);
extern int forge_fs_getFileSize(u32 handle, s64 *out_size);
extern int forge_fs_readFile(u32 handle, s64 offset, void *buffer, u32 size);
extern void forge_fs_closeFile(u32 handle);
extern bool igCheckbox(const char *label, bool *value);
extern void igTextWrapped(const char *fmt, ...);

/* Game SDK nn::fs entry points, resolved from the loaded sdk NSO.  These are
 * the same verified create/open/write/flush/close calls used by v1.27 for its
 * app-private preference. */
extern u32 qs_fs_mount_sdcard(const char *name)
    __asm__("_ZN2nn2fs11MountSdCardEPKc");
extern u32 qs_fs_create_file(const char *path, s64 size)
    __asm__("_ZN2nn2fs10CreateFileEPKcx");
extern u32 qs_fs_open_file(u32 *out_handle, const char *path, int mode)
    __asm__("_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci");
extern u32 qs_fs_write_file(u32 handle, s64 offset, const void *buffer, u32 size,
                            const void *option)
    __asm__("_ZN2nn2fs9WriteFileENS0_10FileHandleExPKvjRKNS0_11WriteOptionE");
extern u32 qs_fs_close_file(u32 handle)
    __asm__("_ZN2nn2fs9CloseFileENS0_10FileHandleE");

#define QS_OPTION_PATH "sdmc:/quickstart_options.bin"
#define QS_OPTION_BYTES 16u

/* 16-byte layout: "QSOP", version 1, enabled (0/1), then reserved zeroes. */
static const u8 qs_option_template[QS_OPTION_BYTES] = {
    'Q', 'S', 'O', 'P', 1u, 0u, 0u, 0u,
    0u, 0u, 0u, 0u, 0u, 0u, 0u, 0u
};
static const u32 qs_write_option[4] = {1u, 0u, 0u, 0u}; /* WriteOption::Flush */

/* Non-static names are also convenient for the offline test harness. */
bool quick_skip_opening_enabled;
bool quick_skip_opening_loaded;

static void qs_option_mount(void)
{
    /* The game may already have mounted sdmc.  Ignore an idempotent mount
     * error and try the fs operation either way. */
    (void)qs_fs_mount_sdcard("sdmc");
}

static void qs_option_load_once(void)
{
    u8 data[QS_OPTION_BYTES];
    u32 handle = 0;
    s64 size = 0;
    u32 i;
    bool ok = false;

    if (quick_skip_opening_loaded)
        return;
    quick_skip_opening_loaded = true;
    quick_skip_opening_enabled = false;
    qs_option_mount();

    if (!forge_fs_openFile(QS_OPTION_PATH, 1u, &handle)) {
        forge_log(1, "[quick-start] option: Skip opening movie = OFF (default)");
        return;
    }
    if (!forge_fs_getFileSize(handle, &size) || size != (s64)QS_OPTION_BYTES) {
        forge_fs_closeFile(handle);
        forge_log(2, "[quick-start] option: Skip opening movie preference has an invalid size; using OFF");
        return;
    }
    if (!forge_fs_readFile(handle, 0, data, QS_OPTION_BYTES)) {
        forge_fs_closeFile(handle);
        forge_log(2, "[quick-start] option: Skip opening movie preference read failed; using OFF");
        return;
    }
    forge_fs_closeFile(handle);

    if (data[0] == 'Q' && data[1] == 'S' && data[2] == 'O' && data[3] == 'P' &&
        data[4] == 1u && data[5] <= 1u) {
        for (i = 6u; i < QS_OPTION_BYTES; ++i) {
            if (data[i] != 0u)
                return;
        }
        quick_skip_opening_enabled = data[5] != 0u;
        ok = true;
    }
    if (ok) {
        forge_log(1, "[quick-start] option: Skip opening movie = %s (saved)",
                  quick_skip_opening_enabled ? "ON" : "OFF");
    } else {
        forge_log(2, "[quick-start] option: Skip opening movie preference is invalid; using OFF");
    }
}

bool quick_skip_opening_get(void)
{
    qs_option_load_once();
    return quick_skip_opening_enabled;
}

bool quick_skip_opening_set(bool enabled)
{
    u8 data[QS_OPTION_BYTES];
    u32 handle = 0;
    u32 result;
    u32 i;

    for (i = 0; i < QS_OPTION_BYTES; ++i)
        data[i] = qs_option_template[i];
    data[5] = enabled ? 1u : 0u;

    qs_option_mount();
    result = qs_fs_open_file(&handle, QS_OPTION_PATH, 2);
    if (result != 0u) {
        /* OpenFile does not create a file.  Always use a fixed 16-byte file so
         * later writes simply replace the complete preference. */
        (void)qs_fs_create_file(QS_OPTION_PATH, (s64)QS_OPTION_BYTES);
        result = qs_fs_open_file(&handle, QS_OPTION_PATH, 2);
    }
    if (result != 0u) {
        forge_log(2, "[quick-start] option: could not open Skip opening movie preference (fs result %08x)",
                  result);
        return false;
    }

    result = qs_fs_write_file(handle, 0, data, QS_OPTION_BYTES,
                              (const void *)qs_write_option);
    (void)qs_fs_close_file(handle);
    if (result != 0u) {
        forge_log(2, "[quick-start] option: could not write Skip opening movie preference (fs result %08x)",
                  result);
        return false;
    }

    quick_skip_opening_enabled = enabled;
    quick_skip_opening_loaded = true;
    forge_log(1, "[quick-start] option: Skip opening movie set to %s; takes effect on the next launch",
              enabled ? "ON" : "OFF");
    return true;
}

void quick_skip_opening_menu(void)
{
    bool enabled = quick_skip_opening_get();
    const char *status = NULL;

    if (igCheckbox("Skip opening movie", &enabled)) {
        if (quick_skip_opening_set(enabled))
            status = enabled
                ? "Saved. The opening movie will be skipped on the next launch."
                : "Saved. The opening movie will play normally on the next launch.";
        else
            status = "Could not save the setting. The previous value is still active.";
    }
    if (status)
        igTextWrapped("%s", status);
    if (quick_skip_opening_get())
        igTextWrapped("ON: skip the opening movie and continue automatically (single used save).");
    else
        igTextWrapped("OFF (default): play the opening movie; press A to skip it.");
}
