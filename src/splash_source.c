/*
 * Directory source for quickStart splash images.
 *
 * Images are taken only from the dedicated "app:/splash" folder (the mod's
 * romfs/splash directory).  File names are arbitrary; the first regular file
 * returned by nn::fs directory order is tried first and the scan stops at the
 * first file that the image decoder accepts.  Other locations are not scanned.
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
} QsSplashDirectoryEntry;

_Static_assert(sizeof(QsSplashDirectoryEntry) == 0x310u,
               "unexpected nn::fs::DirectoryEntry layout");

#define QS_SPLASH_DIRECTORY "app:/splash"
#define QS_SPLASH_DIRECTORY_PREFIX "app:/splash/"
#define QS_SPLASH_DIRECTORY_ENTRIES 256u
#define QS_SPLASH_PATH_CAP 1024u

extern void forge_log(int level, const char *fmt, ...);
extern void *igMemAlloc(u32 size);
extern void igMemFree(void *ptr);

/* Game SDK nn::fs entry points, resolved by Forge from the loaded sdk NSO. */
extern u32 qs_fs_open_directory(u32 *out_handle, const char *path, int mode)
    __asm__("_ZN2nn2fs13OpenDirectoryEPNS0_15DirectoryHandleEPKci");
extern u32 qs_fs_read_directory(s64 *out_count, QsSplashDirectoryEntry *entries,
                                u32 handle, s64 max_entries)
    __asm__("_ZN2nn2fs13ReadDirectoryEPxPNS0_14DirectoryEntryENS0_15DirectoryHandleEx");
extern u32 qs_fs_close_directory(u32 handle)
    __asm__("_ZN2nn2fs14CloseDirectoryENS0_15DirectoryHandleE");

static QsSplashDirectoryEntry *qs_directory_entries;
static s64 qs_directory_count;
static u32 qs_directory_index;

static u32 qs_name_length(const char *name)
{
    u32 n = 0;
    while (n < 0x300u && name[n])
        ++n;
    return n;
}

void quick_splash_candidates_end(void)
{
    if (qs_directory_entries)
        igMemFree(qs_directory_entries);
    qs_directory_entries = NULL;
    qs_directory_count = 0;
    qs_directory_index = 0;
}

bool quick_splash_candidates_begin(void)
{
    QsSplashDirectoryEntry *entries;
    u32 handle = 0;
    u32 result;
    s64 count = 0;

    quick_splash_candidates_end();

    result = qs_fs_open_directory(&handle, QS_SPLASH_DIRECTORY, 3);
    if (result != 0) {
        forge_log(2, "[quick-start] splash: OpenDirectory(%s) failed (fs result %08x)",
                  QS_SPLASH_DIRECTORY, result);
        return false;
    }

    entries = (QsSplashDirectoryEntry *)igMemAlloc(
        (u32)(sizeof(QsSplashDirectoryEntry) * QS_SPLASH_DIRECTORY_ENTRIES));
    if (!entries) {
        forge_log(2, "[quick-start] splash: not enough memory to list %s",
                  QS_SPLASH_DIRECTORY);
        (void)qs_fs_close_directory(handle);
        return false;
    }

    result = qs_fs_read_directory(&count, entries, handle,
                                  (s64)QS_SPLASH_DIRECTORY_ENTRIES);
    (void)qs_fs_close_directory(handle);
    if (result != 0) {
        forge_log(2, "[quick-start] splash: ReadDirectory(%s) failed (fs result %08x)",
                  QS_SPLASH_DIRECTORY, result);
        igMemFree(entries);
        return false;
    }

    if (count < 0)
        count = 0;
    if (count > (s64)QS_SPLASH_DIRECTORY_ENTRIES)
        count = (s64)QS_SPLASH_DIRECTORY_ENTRIES;

    qs_directory_entries = entries;
    qs_directory_count = count;
    qs_directory_index = 0;
    forge_log(1, "[quick-start] splash: %s: %u entries",
              QS_SPLASH_DIRECTORY, (u32)count);
    if (count == (s64)QS_SPLASH_DIRECTORY_ENTRIES)
        forge_log(2, "[quick-start] splash: only the first %u entries of %s are considered",
                  QS_SPLASH_DIRECTORY_ENTRIES, QS_SPLASH_DIRECTORY);
    return true;
}

bool quick_splash_candidate_next(char *path, u32 cap)
{
    static const char prefix[] = QS_SPLASH_DIRECTORY_PREFIX;
    const u32 prefix_len = (u32)(sizeof(prefix) - 1u);

    while (qs_directory_index < (u32)qs_directory_count) {
        const QsSplashDirectoryEntry *entry =
            &qs_directory_entries[qs_directory_index++];
        const char *name = entry->name;
        u32 name_len;
        u32 i;

        if (entry->type != 1u)
            continue;
        if (name[0] == 0 ||
            (name[0] == '.' && (name[1] == 0 || (name[1] == '.' && name[2] == 0))))
            continue;

        name_len = qs_name_length(name);
        if (name_len == 0 || name_len == 0x300u)
            continue;
        if (!path || prefix_len + name_len + 1u > cap) {
            forge_log(2, "[quick-start] splash: image path is too long; skipped");
            continue;
        }

        for (i = 0; i < prefix_len; ++i)
            path[i] = prefix[i];
        for (i = 0; i < name_len; ++i)
            path[prefix_len + i] = name[i];
        path[prefix_len + name_len] = 0;
        return true;
    }
    return false;
}
