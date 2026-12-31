/*
 * Persistent 640x360 thumbnail cache for quickStart's external splash.
 *
 * The cache is keyed by the actual image content: a fast FNV-1a 32-bit
 * fingerprint plus the source size.  The file name is only used to locate the
 * source and is not compared; renaming a file with unchanged content still
 * hits, and replacing content under the same name invalidates the cache.
 *
 * Storage is the port's app-private "sdmc:" directory, not savedata:/ and not
 * the game's save files.  The format is a small fixed-size header followed by
 * 640x360 RGBA (921,600 bytes), so a hit needs no image decode or scaling.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef uint8_t u8;
typedef uint32_t u32;
typedef int64_t s64;

extern void *memset(void *dst, int value, size_t n);
extern void *memcpy(void *dst, const void *src, size_t n);
extern size_t strlen(const char *s);
extern int memcmp(const void *a, const void *b, size_t n);
extern u8 quick_external_splash_pixels[];
extern void forge_log(int level, const char *fmt, ...);
extern int forge_fs_openFile(const char *path, u32 mode, u32 *out_handle);
extern int forge_fs_getFileSize(u32 handle, s64 *out_size);
extern int forge_fs_readFile(u32 handle, s64 offset, void *buffer, u32 size);
extern void forge_fs_closeFile(u32 handle);

/* Game SDK nn::fs entry points, resolved from the already-loaded sdk NSO.
 * The names/signatures are the same ones used by the verified v1.27
 * app-private preference store. */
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

#define QS_CACHE_PATH "sdmc:/quickstart_splash_cache_v2.bin"
#define QS_CACHE_VERSION 2u
#define QS_CACHE_MAGIC "QSTHUMB2"
#define QS_CACHE_PIXEL_W 640u
#define QS_CACHE_PIXEL_H 360u
#define QS_CACHE_PIXEL_BYTES (QS_CACHE_PIXEL_W * QS_CACHE_PIXEL_H * 4u)

typedef struct {
    u8 magic[8];
    u32 version;
    u32 width;
    u32 height;
    u32 content_hash;
    u32 source_size;
} QsSplashCacheHeader;

_Static_assert(sizeof(QsSplashCacheHeader) == 28u,
               "unexpected splash cache header layout");

#define QS_CACHE_FILE_BYTES ((s64)sizeof(QsSplashCacheHeader) + (s64)QS_CACHE_PIXEL_BYTES)

/* WriteOption::Flush (bit 0).  Flush so FileAccessor's destructor never sees a
 * dirty write state; this is the same option the verified v1.27 store used. */
static const u32 qs_cache_write_option[4] = {1u, 0u, 0u, 0u};
static bool qs_cache_mount_attempted;

static void qs_cache_mount(void)
{
    if (qs_cache_mount_attempted)
        return;
    qs_cache_mount_attempted = true;
    /* The game may already have mounted sdmc.  A non-zero result from this
     * idempotent mount is harmless; try the read/write operation either way. */
    (void)qs_fs_mount_sdcard("sdmc");
}

u32 quick_splash_content_hash(const u8 *data, u32 size)
{
    u32 hash = 2166136261u;
    u32 i = 0;

    /* Unroll four bytes per iteration: the loop stays integer-only and is
     * still a full-content fingerprint, not a sample of the file. */
    while (i + 4u <= size) {
        hash = (hash ^ data[i]) * 16777619u;
        hash = (hash ^ data[i + 1u]) * 16777619u;
        hash = (hash ^ data[i + 2u]) * 16777619u;
        hash = (hash ^ data[i + 3u]) * 16777619u;
        i += 4u;
    }
    while (i < size) {
        hash = (hash ^ data[i]) * 16777619u;
        ++i;
    }
    return hash;
}

bool quick_splash_cache_load(u32 content_hash, u32 source_size,
                             int *out_w, int *out_h)
{
    QsSplashCacheHeader header;
    u32 handle = 0;
    s64 file_size = 0;

    qs_cache_mount();
    if (!forge_fs_openFile(QS_CACHE_PATH, 1u, &handle))
        return false;
    if (!forge_fs_getFileSize(handle, &file_size) ||
        file_size != QS_CACHE_FILE_BYTES) {
        forge_fs_closeFile(handle);
        return false;
    }
    if (!forge_fs_readFile(handle, 0, &header,
                           (u32)sizeof(QsSplashCacheHeader))) {
        forge_fs_closeFile(handle);
        return false;
    }
    if (memcmp(header.magic, QS_CACHE_MAGIC, 8) != 0 ||
        header.version != QS_CACHE_VERSION ||
        header.width == 0u || header.width > 8192u ||
        header.height == 0u || header.height > 8192u ||
        header.content_hash != content_hash ||
        header.source_size != source_size) {
        forge_fs_closeFile(handle);
        return false;
    }
    if (!forge_fs_readFile(handle, (s64)sizeof(QsSplashCacheHeader),
                           quick_external_splash_pixels, QS_CACHE_PIXEL_BYTES)) {
        forge_fs_closeFile(handle);
        return false;
    }
    forge_fs_closeFile(handle);
    if (out_w)
        *out_w = (int)header.width;
    if (out_h)
        *out_h = (int)header.height;
    return true;
}

bool quick_splash_cache_store(u32 content_hash, u32 source_size,
                              int width, int height, const char *path)
{
    QsSplashCacheHeader header;
    u32 handle = 0;
    u32 result;

    if (width <= 0 || height <= 0 || width > 8192 || height > 8192)
        return false;

    memset(&header, 0, sizeof(header));
    memcpy(header.magic, QS_CACHE_MAGIC, 8);
    header.version = QS_CACHE_VERSION;
    header.width = (u32)width;
    header.height = (u32)height;
    header.content_hash = content_hash;
    header.source_size = source_size;

    qs_cache_mount();
    result = qs_fs_open_file(&handle, QS_CACHE_PATH, 2);
    if (result != 0u) {
        /* OpenFile does not create a file.  The cache always has one fixed
         * total size, so later writes overwrite the whole header and pixels. */
        (void)qs_fs_create_file(QS_CACHE_PATH, QS_CACHE_FILE_BYTES);
        result = qs_fs_open_file(&handle, QS_CACHE_PATH, 2);
    }
    if (result != 0u) {
        forge_log(2, "[quick-start] splash: could not open thumbnail cache (fs result %08x)", result);
        return false;
    }

    result = qs_fs_write_file(handle, 0, &header, (u32)sizeof(header),
                              (const void *)qs_cache_write_option);
    if (result == 0u) {
        result = qs_fs_write_file(handle, (s64)sizeof(header),
                                  quick_external_splash_pixels,
                                  QS_CACHE_PIXEL_BYTES,
                                  (const void *)qs_cache_write_option);
    }
    (void)qs_fs_close_file(handle);
    if (result != 0u) {
        forge_log(2, "[quick-start] splash: could not write thumbnail cache (fs result %08x)", result);
        return false;
    }
    forge_log(1, "[quick-start] splash: thumbnail cache stored: %s (%dx%d; content %08x/%u bytes; 640x360 RGBA)",
              path, width, height, content_hash, source_size);
    return true;
}
