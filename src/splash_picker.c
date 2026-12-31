/*
 * In-Forge image picker for quickStart.
 *
 * Forge 2.0.0 has no Android file-picker API and exposes no directory-listing
 * HLE.  Plugins may import the game's own nn::fs symbols, though, so this file
 * draws a small browser in Forge's "Plugin UI" section and reads app:/ (the
 * game's RomFS with every enabled mod's romfs/ layered over it) with
 * nn::fs::OpenDirectory / ReadDirectory.
 *
 * Only folders and PNG/JPEG/WebP files are shown.  Clicking an image saves its
 * app:/ path for the next launch.  The actual image decode is still done by
 * image_decode.c at startup.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef uint32_t u32;
typedef int64_t s64;
typedef uint8_t u8;

typedef struct {
    char name[0x300];
    u8 pad0[4];
    u8 type; /* 0: directory, 1: file */
    u8 pad1[3];
    s64 file_size;
} QsDirectoryEntry;

#define QS_PICKER_MAX_ENTRIES 256u
#define QS_PICKER_PATH_CAP 1024u

extern void forge_log(int level, const char *fmt, ...);
extern const char *quick_selected_splash_path(void);
extern bool quick_selected_splash_save(const char *path);
extern void *igMemAlloc(u32 size);
extern void igMemFree(void *ptr);

extern int igButton(const char *label, u32 width, u32 height);
extern void igText(const char *fmt, ...);
extern void igTextWrapped(const char *fmt, ...);
extern void igTextDisabled(const char *fmt, ...);
extern void igSeparator(void);

extern u32 qs_fs_open_directory(u32 *out_handle, const char *path, int mode)
    __asm__("_ZN2nn2fs13OpenDirectoryEPNS0_15DirectoryHandleEPKci");
extern u32 qs_fs_read_directory(s64 *out_count, QsDirectoryEntry *entries,
                                u32 handle, s64 max_entries)
    __asm__("_ZN2nn2fs13ReadDirectoryEPxPNS0_14DirectoryEntryENS0_15DirectoryHandleEx");
extern u32 qs_fs_close_directory(u32 handle)
    __asm__("_ZN2nn2fs14CloseDirectoryENS0_15DirectoryHandleE");

static bool qs_browser_open;
static bool qs_browser_ready;
static QsDirectoryEntry *qs_entries;
static u32 qs_entry_count;
static char qs_browser_dir[QS_PICKER_PATH_CAP];
static const char *qs_ui_status;

static u32 qs_text_len(const char *s)
{
    u32 n = 0;
    if (s)
        while (s[n])
            ++n;
    return n;
}

static bool qs_text_copy(char *dst, u32 cap, const char *src)
{
    u32 i = 0;
    if (!dst || cap < 1u || !src)
        return false;
    while (src[i] && i + 1u < cap) {
        dst[i] = src[i];
        ++i;
    }
    dst[i] = 0;
    return src[i] == 0;
}

static bool qs_text_append(char *dst, u32 cap, const char *src)
{
    u32 n = qs_text_len(dst);
    u32 i = 0;
    if (!dst || cap < 1u || !src || n >= cap)
        return false;
    while (src[i] && n + i + 1u < cap) {
        dst[n + i] = src[i];
        ++i;
    }
    dst[n + i] = 0;
    return src[i] == 0;
}

static u8 qs_lower_ascii(u8 c)
{
    if (c >= 'A' && c <= 'Z')
        return (u8)(c - 'A' + 'a');
    return c;
}

static bool qs_name_is_image(const char *name)
{
    u32 n = qs_text_len(name);
    u32 i;
    const char *ext;

    if (n < 5u)
        return false;
    i = n;
    while (i > 0 && name[i - 1] != '.')
        --i;
    if (i == 0)
        return false;
    ext = name + i;
    if (qs_lower_ascii((u8)ext[0]) == 'p' && qs_lower_ascii((u8)ext[1]) == 'n' &&
        qs_lower_ascii((u8)ext[2]) == 'g' && ext[3] == 0)
        return true;
    if (qs_lower_ascii((u8)ext[0]) == 'j' && qs_lower_ascii((u8)ext[1]) == 'p' &&
        qs_lower_ascii((u8)ext[2]) == 'g' && ext[3] == 0)
        return true;
    if (qs_lower_ascii((u8)ext[0]) == 'j' && qs_lower_ascii((u8)ext[1]) == 'p' &&
        qs_lower_ascii((u8)ext[2]) == 'e' && qs_lower_ascii((u8)ext[3]) == 'g' &&
        ext[4] == 0)
        return true;
    if (qs_lower_ascii((u8)ext[0]) == 'w' && qs_lower_ascii((u8)ext[1]) == 'e' &&
        qs_lower_ascii((u8)ext[2]) == 'b' && qs_lower_ascii((u8)ext[3]) == 'p' &&
        ext[4] == 0)
        return true;
    return false;
}

static bool qs_join_dir_file(char *out, u32 cap, const char *dir, const char *name)
{
    if (!qs_text_copy(out, cap, dir))
        return false;
    if (out[0] && out[qs_text_len(out) - 1u] != '/') {
        if (!qs_text_append(out, cap, "/"))
            return false;
    }
    return qs_text_append(out, cap, name);
}

static bool qs_parent_dir(char *path)
{
    u32 n = qs_text_len(path);
    if (n <= 5u)
        return false; /* already app:/ */
    while (n > 0 && path[n - 1u] != '/')
        --n;
    if (n == 0)
        return false;
    if (n == 5u)
        path[5] = 0; /* app:/A -> app:/ */
    else
        path[n - 1u] = 0; /* app:/A/B -> app:/A */
    return true;
}

static bool qs_read_directory_view(const char *path)
{
    QsDirectoryEntry *buf;
    u32 handle = 0;
    u32 result;
    s64 count = 0;
    const char *try_path = path;

    buf = (QsDirectoryEntry *)igMemAlloc((u32)(sizeof(QsDirectoryEntry) * QS_PICKER_MAX_ENTRIES));
    if (!buf) {
        qs_ui_status = "Not enough memory to open the folder.";
        return false;
    }

    result = qs_fs_open_directory(&handle, try_path, 3);
    if (result != 0 && path[0] == 'a' && path[1] == 'p' && path[2] == 'p' &&
        path[3] == ':' && path[4] == '/' && path[5] == 0) {
        /* Some nn::fs builds accept the bare mount name for a root. */
        try_path = "app:";
        result = qs_fs_open_directory(&handle, try_path, 3);
    }
    if (result != 0) {
        igMemFree(buf);
        qs_ui_status = "This folder could not be opened.";
        forge_log(2, "[quick-start] picker: OpenDirectory(%s) failed (fs result %08x)",
                  path, result);
        return false;
    }

    result = qs_fs_read_directory(&count, buf, handle, (s64)QS_PICKER_MAX_ENTRIES);
    (void)qs_fs_close_directory(handle);
    if (result != 0) {
        igMemFree(buf);
        qs_ui_status = "This folder could not be read.";
        forge_log(2, "[quick-start] picker: ReadDirectory(%s) failed (fs result %08x)",
                  path, result);
        return false;
    }
    if (count < 0)
        count = 0;
    if (count > (s64)QS_PICKER_MAX_ENTRIES)
        count = (s64)QS_PICKER_MAX_ENTRIES;

    if (qs_entries)
        igMemFree(qs_entries);
    qs_entries = buf;
    qs_entry_count = (u32)count;
    qs_browser_ready = true;
    forge_log(1, "[quick-start] picker: %s: %u entries", path, (u32)count);
    if (!qs_text_copy(qs_browser_dir, (u32)sizeof(qs_browser_dir), path)) {
        qs_browser_dir[0] = 0;
        qs_ui_status = "The folder path is too long.";
        return false;
    }
    qs_ui_status = NULL;
    return true;
}

static void qs_close_browser(void)
{
    if (qs_entries)
        igMemFree(qs_entries);
    qs_entries = NULL;
    qs_entry_count = 0;
    qs_browser_ready = false;
    qs_browser_open = false;
    qs_ui_status = NULL;
}

void quick_splash_picker_ui(void)
{
    const char *selected = quick_selected_splash_path();
    u32 i;
    bool clicked = false;

    igText("Startup splash image (quickStart)");
    if (selected && selected[0])
        igTextWrapped("%s", selected);
    else
        igTextWrapped("Automatic: splash.png/.jpg/.webp in mod romfs, else built-in logo.");

    if (!qs_browser_open) {
        if (qs_ui_status)
            igTextWrapped("%s", qs_ui_status);
        if (igButton("Browse images in mod romfs...", 0u, 0u)) {
            qs_browser_open = true;
            (void)qs_read_directory_view("app:/");
        }
        if (selected && selected[0] &&
            igButton("Use automatic splash / built-in logo", 0u, 0u)) {
            qs_ui_status = quick_selected_splash_save("")
                               ? "Using the automatic splash again."
                               : "Could not clear the saved preference.";
        }
        return;
    }

    igSeparator();
    if (igButton("Close", 0u, 0u)) {
        qs_close_browser();
        return;
    }
    if (qs_text_len(qs_browser_dir) > 5u && igButton("Up one folder", 0u, 0u)) {
        char parent[QS_PICKER_PATH_CAP];
        qs_text_copy(parent, (u32)sizeof(parent), qs_browser_dir);
        if (qs_parent_dir(parent))
            (void)qs_read_directory_view(parent);
    }
    if (qs_browser_ready && igButton("Refresh", 0u, 0u))
        (void)qs_read_directory_view(qs_browser_dir);

    igTextWrapped("Folder: %s", qs_browser_dir[0] ? qs_browser_dir : "app:/");
    if (qs_ui_status)
        igTextWrapped("%s", qs_ui_status);
    if (!qs_browser_ready)
        return;
    igTextDisabled("Tap a folder to enter it. Tap an image to use it on the next launch.");
    igSeparator();

    for (i = 0; i < qs_entry_count; ++i) {
        QsDirectoryEntry *entry = &qs_entries[i];
        char label[0x310];
        char target[QS_PICKER_PATH_CAP];
        bool is_dir = entry->type == 0;

        if (!entry->name[0])
            continue;
        if (!is_dir && !qs_name_is_image(entry->name))
            continue;

        qs_text_copy(label, (u32)sizeof(label), is_dir ? "[dir] " : "[img] ");
        qs_text_append(label, (u32)sizeof(label), entry->name);
        if (!igButton(label, 0u, 0u))
            continue;

        clicked = true;
        if (is_dir) {
            if (qs_join_dir_file(target, (u32)sizeof(target), qs_browser_dir, entry->name))
                (void)qs_read_directory_view(target);
            else
                qs_ui_status = "The folder path is too long.";
        } else {
            if (qs_join_dir_file(target, (u32)sizeof(target), qs_browser_dir, entry->name)) {
                qs_ui_status = quick_selected_splash_save(target)
                                   ? "Saved. This image will be used on the next launch."
                                   : "Could not save the selected image.";
            } else {
                qs_ui_status = "The image path is too long.";
            }
        }
        break; /* qs_entries may have been replaced or the selection saved */
    }

    if (!clicked) {
        if (qs_entry_count == QS_PICKER_MAX_ENTRIES)
            igTextDisabled("Only the first 256 entries are shown; use a smaller folder.");
        else if (qs_entry_count == 0)
            igTextDisabled("This folder is empty.");
    }
}
