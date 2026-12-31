/*
 * Saved splash-image preference for quickStart.
 *
 * The Forge plugin itself has no writable settings API.  Store the chosen
 * image path in the app's own SD-card area, which the game exposes as
 * "sdmc:" on this port.  This is a tiny plugin preference file, not game save
 * data: the game's save files live in savedata:/ and are never opened here.
 *
 * The file is created by the plugin on first use, so the mod package needs no
 * placeholder and updating the NRO cannot overwrite the player's selection.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef uint32_t u32;
typedef uint64_t u64;
typedef int64_t s64;

extern void forge_log(int level, const char *fmt, ...);
extern int forge_fs_openFile(const char *path, u32 mode, u32 *out_handle);
extern int forge_fs_getFileSize(u32 handle, s64 *out_size);
extern int forge_fs_readFile(u32 handle, s64 offset, void *buffer, u32 size);
extern void forge_fs_closeFile(u32 handle);

/* Game SDK nn::fs entry points.  Forge resolves these imports from the
 * already-loaded sdk NSO (they are not HLE functions). */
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

extern void *memcpy(void *dst, const void *src, size_t n);
extern size_t strlen(const char *s);
extern int strncmp(const char *a, const char *b, size_t n);

#define QS_SELECTION_PATH "sdmc:/quickstart_splash.txt"
#define QS_SELECTION_CAP 1024u
#define QS_SELECTION_FILE_SIZE 1024

static char qs_selected_path[QS_SELECTION_CAP];
static bool qs_selection_loaded;
/* WriteOption::Flush (bit 0).  nn::fs keeps a dirty write state when a write
 * is not flushed, and FileAccessor's destructor deliberately aborts when it is
 * destroyed in that state.  Our preference is tiny, so flush it explicitly. */
static const u32 qs_write_option[4] = {1u, 0u, 0u, 0u};

static bool qs_selection_path_valid(const char *path)
{
    if (!path || !path[0])
        return false;
    if (strlen(path) >= QS_SELECTION_CAP)
        return false;
    return strncmp(path, "app:/", 5) == 0;
}

static void qs_selection_load_once(void)
{
    u32 handle = 0;
    s64 file_size = 0;
    u32 want;
    bool ok = false;

    if (qs_selection_loaded)
        return;
    qs_selection_loaded = true;

    /* "sdmc" is the app-private SD-card directory exposed by the port.  If
     * the game already mounted it this call returns an error and changes
     * nothing; ignore that result and use the existing mount. */
    (void)qs_fs_mount_sdcard("sdmc");

    if (!forge_fs_openFile(QS_SELECTION_PATH, 1u, &handle))
        return;
    if (!forge_fs_getFileSize(handle, &file_size) || file_size <= 0) {
        forge_fs_closeFile(handle);
        return;
    }
    want = (u32)file_size;
    if (want >= QS_SELECTION_CAP)
        want = QS_SELECTION_CAP - 1u;
    if (want && forge_fs_readFile(handle, 0, qs_selected_path, want)) {
        qs_selected_path[want] = 0;
        ok = qs_selection_path_valid(qs_selected_path);
    }
    forge_fs_closeFile(handle);
    if (!ok) {
        qs_selected_path[0] = 0;
        return;
    }
    forge_log(1, "[quick-start] splash: saved image preference: %s", qs_selected_path);
}

const char *quick_selected_splash_path(void)
{
    qs_selection_load_once();
    return qs_selected_path;
}

bool quick_selected_splash_save(const char *path)
{
    u32 handle = 0;
    u32 result;
    size_t len;

    if (!path)
        path = "";
    len = strlen(path);
    if (len >= QS_SELECTION_CAP)
        return false;
    if (len && !qs_selection_path_valid(path))
        return false;

    (void)qs_fs_mount_sdcard("sdmc");
    result = qs_fs_open_file(&handle, QS_SELECTION_PATH, 2);
    if (result != 0) {
        /* OpenFile never creates a file.  Create it at a fixed size so every
         * later write can overwrite just the used prefix (NUL terminated). */
        (void)qs_fs_create_file(QS_SELECTION_PATH, QS_SELECTION_FILE_SIZE);
        result = qs_fs_open_file(&handle, QS_SELECTION_PATH, 2);
    }
    if (result != 0) {
        forge_log(2, "[quick-start] splash: could not open the saved-image preference (fs result %08x)", result);
        return false;
    }

    result = qs_fs_write_file(handle, 0, path, (u32)len + 1u, (const void *)qs_write_option);
    (void)qs_fs_close_file(handle);
    if (result != 0) {
        forge_log(2, "[quick-start] splash: could not write the saved-image preference (fs result %08x)", result);
        return false;
    }

    memcpy(qs_selected_path, path, len + 1u);
    qs_selection_loaded = true;
    forge_log(1, "[quick-start] splash: saved image preference set to %s",
              len ? path : "(automatic)");
    return true;
}
