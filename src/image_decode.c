/*
 * Optional external startup-overlay image support for quickStart.
 *
 * The image comes from the dedicated app:/splash folder in the mod's own
 * RomFS layer.  Any regular file in that folder may be used; images are tried
 * in directory order and the first one the decoder accepts wins.  Forge 2.0.0
 * mounts the game's RomFS as "app:" and layers every mod's romfs directory
 * over it, so no host path or extra Forge API is needed.
 *
 * All decoder/scaling code is integer-only. Forge executes plugin code in its
 * interpreter, so floating point / VFP instructions must not appear here.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int32_t s32;
typedef int64_t s64;

extern void *igMemAlloc(u32 size);
extern void igMemFree(void *ptr);
extern void forge_log(int level, const char *fmt, ...);
extern int forge_fs_openFile(const char *path, u32 mode, u32 *out_handle);
extern int forge_fs_getFileSize(u32 handle, s64 *out_size);
extern int forge_fs_readFile(u32 handle, s64 offset, void *buffer, u32 size);
extern void forge_fs_closeFile(u32 handle);
extern bool quick_splash_candidates_begin(void);
extern bool quick_splash_candidate_next(char *path, u32 cap);
extern void quick_splash_candidates_end(void);
extern u32 quick_splash_content_hash(const u8 *data, u32 size);
extern bool quick_splash_cache_load(u32 content_hash, u32 source_size,
                                    int *out_w, int *out_h);
extern bool quick_splash_cache_store(u32 content_hash, u32 source_size,
                                     int width, int height, const char *path);

/* ------------------------------------------------------------------ libc subset */
void *memcpy(void *dst, const void *src, size_t n)
{
    u8 *d = (u8 *)dst;
    const u8 *s = (const u8 *)src;
    size_t i;
    for (i = 0; i < n; ++i)
        d[i] = s[i];
    return dst;
}

void *memmove(void *dst, const void *src, size_t n)
{
    u8 *d = (u8 *)dst;
    const u8 *s = (const u8 *)src;
    if (d == s || n == 0)
        return dst;
    if (d < s) {
        size_t i;
        for (i = 0; i < n; ++i)
            d[i] = s[i];
    } else {
        size_t i = n;
        while (i-- != 0)
            d[i] = s[i];
    }
    return dst;
}

void *memset(void *dst, int value, size_t n)
{
    u8 *d = (u8 *)dst;
    u8 v = (u8)value;
    size_t i;
    for (i = 0; i < n; ++i)
        d[i] = v;
    return dst;
}

int memcmp(const void *a, const void *b, size_t n)
{
    const u8 *x = (const u8 *)a;
    const u8 *y = (const u8 *)b;
    size_t i;
    for (i = 0; i < n; ++i) {
        if (x[i] != y[i])
            return (int)x[i] - (int)y[i];
    }
    return 0;
}

int abs(int x)
{
    return x < 0 ? -x : x;
}

/* ARM EABI helpers that Clang may call for structure copies/clears. Keeping
 * them in the plugin avoids unresolved guest imports. */
void __aeabi_memcpy(void *dst, const void *src, size_t n)
{
    memcpy(dst, src, n);
}

void __aeabi_memcpy4(void *dst, const void *src, size_t n)
{
    memcpy(dst, src, n);
}

void __aeabi_memcpy8(void *dst, const void *src, size_t n)
{
    memcpy(dst, src, n);
}

void __aeabi_memmove(void *dst, const void *src, size_t n)
{
    memmove(dst, src, n);
}

void __aeabi_memset(void *dst, size_t n, int value)
{
    memset(dst, value, n);
}

void __aeabi_memclr(void *dst, size_t n)
{
    memset(dst, 0, n);
}

void __aeabi_memclr4(void *dst, size_t n)
{
    memset(dst, 0, n);
}

void __aeabi_memclr8(void *dst, size_t n)
{
    memset(dst, 0, n);
}

/* __aeabi_uldivmod(n, d): quotient in r0:r1, remainder in r2:r3. Only 32-bit
 * integer operations and shifts are used, which the Forge interpreter handles. */
static u64 qs_udivmod64(u64 n, u64 d, u64 *out_rem)
{
    u64 q = 0, r = 0;
    int i;
    if (d == 0) {
        *out_rem = 0;
        return 0;
    }
    for (i = 0; i < 64; ++i) {
        r = (r << 1) | (n >> 63);
        n <<= 1;
        q <<= 1;
        if (r >= d) {
            r -= d;
            q |= 1u;
        }
    }
    *out_rem = r;
    return q;
}

u64 __aeabi_uldivmod(u64 n, u64 d)
{
    u64 rem = 0;
    u64 q = qs_udivmod64(n, d, &rem);
    u32 rlo = (u32)rem;
    u32 rhi = (u32)(rem >> 32);
    __asm__ volatile("mov r2, %0\n\tmov r3, %1"
                     :: "r"(rlo), "r"(rhi) : "r2", "r3");
    return q;
}

size_t strlen(const char *s)
{
    size_t n = 0;
    while (s[n])
        ++n;
    return n;
}

int strcmp(const char *a, const char *b)
{
    while (*a && *a == *b) {
        ++a;
        ++b;
    }
    return (int)(u8)*a - (int)(u8)*b;
}

int strncmp(const char *a, const char *b, size_t n)
{
    while (n && *a && *a == *b) {
        ++a;
        ++b;
        --n;
    }
    if (!n)
        return 0;
    return (int)(u8)*a - (int)(u8)*b;
}

void *malloc(size_t size)
{
    if (size == 0 || size > 0x7fffffffu)
        return NULL;
    return igMemAlloc((u32)size);
}

void free(void *ptr)
{
    if (ptr)
        igMemFree(ptr);
}

void *calloc(size_t count, size_t size)
{
    u64 total;
    void *p;
    if (count == 0 || size == 0)
        return NULL;
    total = (u64)count * (u64)size;
    if (total > 0xffffffffu)
        return NULL;
    p = igMemAlloc((u32)total);
    if (p)
        memset(p, 0, (size_t)total);
    return p;
}

static void *qs_realloc_sized(void *old_ptr, size_t old_size, size_t new_size)
{
    void *new_ptr;
    size_t copy_size;
    if (new_size == 0) {
        free(old_ptr);
        return NULL;
    }
    new_ptr = malloc(new_size);
    if (!new_ptr)
        return NULL;
    copy_size = old_size < new_size ? old_size : new_size;
    if (old_ptr && copy_size)
        memcpy(new_ptr, old_ptr, copy_size);
    free(old_ptr);
    return new_ptr;
}

/* ------------------------------------------------------------------ decoders */
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_JPEG
#define STBI_ONLY_PNG
#define STBI_NO_STDIO
#define STBI_NO_HDR
#define STBI_NO_LINEAR
#define STBI_NO_FAILURE_STRINGS
#define STBI_NO_THREAD_LOCALS
#define STBI_ASSERT(x) ((void)0)
#define STBI_MALLOC(sz) malloc(sz)
#define STBI_FREE(p) free(p)
#define STBI_REALLOC_SIZED(p, oldsz, newsz) qs_realloc_sized((p), (oldsz), (newsz))
#include "stb_image.h"

#include "src/webp/decode.h"
#include "src/utils/random_utils.h"

/* libwebp's decoder always initializes dithering with 1.0f. Its stock
 * VP8InitRandom does float math; keep the same state but use an integer-only
 * body so the interpreter never sees a VFP instruction. */
void VP8InitRandom(VP8Random *const rg, float dithering)
{
    static const u32 table[VP8_RANDOM_TABLE_SIZE] = {
        0x0de15230, 0x03b31886, 0x775faccb, 0x1c88626a, 0x68385c55, 0x14b3b828,
        0x4a85fef8, 0x49ddb84b, 0x64fcf397, 0x5c550289, 0x4a290000, 0x0d7ec1da,
        0x5940b7ab, 0x5492577d, 0x4e19ca72, 0x38d38c69, 0x0c01ee65, 0x32a1755f,
        0x5437f652, 0x5abb2c32, 0x0faa57b1, 0x73f533e7, 0x685feeda, 0x7563cce2,
        0x6e990e83, 0x4730a7ed, 0x4fc0d9c6, 0x496b153c, 0x4f1403fa, 0x541afb0c,
        0x73990b32, 0x26d7cb1c, 0x6fcc3706, 0x2cbb77d8, 0x75762f2a, 0x6425ccdd,
        0x24b35461, 0x0a7d8715, 0x220414a8, 0x141ebf67, 0x56b41583, 0x73e502e3,
        0x44cab16f, 0x28264d42, 0x73baaefb, 0x0a50ebed, 0x1d6ab6fb, 0x0d3ad40b,
        0x35db3b68, 0x2b081e83, 0x77ce6b95, 0x5181e5f0, 0x78853bbc, 0x009f9494,
        0x27e5ed3c
    };
    (void)dithering;
    memcpy(rg->tab_, table, sizeof(table));
    rg->index1_ = 0;
    rg->index2_ = 31;
    rg->amp_ = 1 << VP8_RANDOM_DITHER_FIX;
}

#define QS_SPLASH_W 640u
#define QS_SPLASH_H 360u
#define QS_SPLASH_BYTES (QS_SPLASH_W * QS_SPLASH_H * 4u)
#define QS_MAX_FILE_BYTES (32u * 1024u * 1024u)
#define QS_MAX_DIM 8192u
#define QS_MAX_PIXELS 16000000u

u8 quick_external_splash_pixels[QS_SPLASH_BYTES] __attribute__((aligned(64)));

static bool qs_dimensions_ok(int w, int h)
{
    u32 uw = (u32)w, uh = (u32)h;
    if (w <= 0 || h <= 0)
        return false;
    if (uw > QS_MAX_DIM || uh > QS_MAX_DIM)
        return false;
    if (uw * uh > QS_MAX_PIXELS)
        return false;
    return true;
}

/* Bilinear cover into the 640x360 canvas: scale to fill the whole target,
 * center the source, and crop whichever dimension overflows.  There is no
 * transparent padding; every destination pixel is written. */
static void qs_cover_rgba(u32 sw, u32 sh, const u8 *src)
{
    u32 step, off_x, off_y, max_x, max_y;
    u32 x, y;
    u32 c;

    if ((u64)sw * QS_SPLASH_H >= (u64)sh * QS_SPLASH_W) {
        /* Wider than 16:9: fit the height, crop the left/right overflow. */
        step = (sh << 16) / QS_SPLASH_H;
        off_x = ((sw << 16) - step * QS_SPLASH_W) / 2u;
        off_y = 0;
    } else {
        /* Taller than 16:9: fit the width, crop the top/bottom overflow. */
        step = (sw << 16) / QS_SPLASH_W;
        off_x = 0;
        off_y = ((sh << 16) - step * QS_SPLASH_H) / 2u;
    }
    max_x = (sw - 1u) << 16;
    max_y = (sh - 1u) << 16;

    for (y = 0; y < QS_SPLASH_H; ++y) {
        u32 yp = off_y + y * step + (step >> 1);
        u32 sy_fp = yp > 0x8000u ? yp - 0x8000u : 0u;
        u32 y0, y1, fy;
        const u8 *row0, *row1;
        if (sy_fp > max_y) sy_fp = max_y;
        y0 = sy_fp >> 16;
        y1 = y0 + 1u < sh ? y0 + 1u : sh - 1u;
        fy = (sy_fp >> 8) & 0xffu;
        row0 = src + (size_t)y0 * sw * 4u;
        row1 = src + (size_t)y1 * sw * 4u;
        for (x = 0; x < QS_SPLASH_W; ++x) {
            u32 xp = off_x + x * step + (step >> 1);
            u32 sx_fp = xp > 0x8000u ? xp - 0x8000u : 0u;
            u32 x0, x1, fx;
            if (sx_fp > max_x) sx_fp = max_x;
            x0 = sx_fp >> 16;
            x1 = x0 + 1u < sw ? x0 + 1u : sw - 1u;
            fx = (sx_fp >> 8) & 0xffu;
            {
                const u8 *p00 = row0 + x0 * 4u;
                const u8 *p01 = row0 + x1 * 4u;
                const u8 *p10 = row1 + x0 * 4u;
                const u8 *p11 = row1 + x1 * 4u;
                u8 *out = quick_external_splash_pixels +
                          ((size_t)y * QS_SPLASH_W + x) * 4u;
                u32 inv_x = 256u - fx;
                u32 inv_y = 256u - fy;
                for (c = 0; c < 4u; ++c) {
                    u32 top = (p00[c] * inv_x + p01[c] * fx) >> 8;
                    u32 bot = (p10[c] * inv_x + p11[c] * fx) >> 8;
                    out[c] = (u8)((top * inv_y + bot * fy) >> 8);
                }
            }
        }
    }
}

static int qs_decode_and_cover(const u8 *data, u32 size,
                               const char *path, int *out_w, int *out_h)
{
    bool is_webp = size >= 12u && memcmp(data, "RIFF", 4) == 0 &&
                   memcmp(data + 8, "WEBP", 4) == 0;
    int w = 0, h = 0, comp = 0;
    u8 *rgba = NULL;

    if (is_webp) {
        if (!WebPGetInfo(data, (size_t)size, &w, &h))
            return 0;
        if (!qs_dimensions_ok(w, h)) {
            forge_log(2, "[quick-start] splash: external WebP %s is %dx%d; max is %ux%u / %u pixels; skipped",
                      path, w, h, QS_MAX_DIM, QS_MAX_DIM, QS_MAX_PIXELS);
            return 0;
        }
        rgba = WebPDecodeRGBA(data, (size_t)size, &w, &h);
    } else {
        if (!stbi_info_from_memory(data, (int)size, &w, &h, &comp))
            return 0;
        if (!qs_dimensions_ok(w, h)) {
            forge_log(2, "[quick-start] splash: external image %s is %dx%d; max is %ux%u / %u pixels; skipped",
                      path, w, h, QS_MAX_DIM, QS_MAX_DIM, QS_MAX_PIXELS);
            return 0;
        }
        rgba = stbi_load_from_memory(data, (int)size, &w, &h, &comp, 4);
    }
    if (!rgba) {
        forge_log(2, "[quick-start] splash: external image %s could not be decoded; skipped", path);
        return 0;
    }
    qs_cover_rgba((u32)w, (u32)h, rgba);
    if (is_webp)
        WebPFree(rgba);
    else
        STBI_FREE(rgba);
    *out_w = w;
    *out_h = h;
    return 1;
}

bool quick_load_external_splash(void)
{
    char path[1024];
    bool have_directory;

    have_directory = quick_splash_candidates_begin();
    while (have_directory && quick_splash_candidate_next(path, (u32)sizeof(path))) {
        u32 handle = 0;
        s64 file_size = 0;
        u8 *file_data;
        int w = 0, h = 0;
        u32 content_hash;

        if (!forge_fs_openFile(path, 1u, &handle))
            continue;
        if (!forge_fs_getFileSize(handle, &file_size) ||
            file_size <= 0 || (u64)file_size > QS_MAX_FILE_BYTES) {
            forge_log(2, "[quick-start] splash: external image %s has invalid size; skipped", path);
            forge_fs_closeFile(handle);
            continue;
        }
        file_data = (u8 *)igMemAlloc((u32)file_size);
        if (!file_data) {
            forge_log(2, "[quick-start] splash: external image %s is too big to allocate; skipped", path);
            forge_fs_closeFile(handle);
            continue;
        }
        if (!forge_fs_readFile(handle, 0, file_data, (u32)file_size)) {
            forge_log(2, "[quick-start] splash: external image %s read failed; skipped", path);
            igMemFree(file_data);
            forge_fs_closeFile(handle);
            continue;
        }
        forge_fs_closeFile(handle);

        /* Key the cached thumbnail by the bytes actually read, not by the
         * file name.  The source still has to be read, but a hit avoids the
         * much more expensive PNG/JPEG/WebP decode and 640x360 scaling. */
        content_hash = quick_splash_content_hash(file_data, (u32)file_size);
        if (quick_splash_cache_load(content_hash, (u32)file_size, &w, &h)) {
            forge_log(1, "[quick-start] splash: thumbnail cache hit: %s (%dx%d; content %08x/%u bytes; no decode)",
                      path, w, h, content_hash, (u32)file_size);
            igMemFree(file_data);
            quick_splash_candidates_end();
            return true;
        }

        if (qs_decode_and_cover(file_data, (u32)file_size, path, &w, &h)) {
            igMemFree(file_data);
            (void)quick_splash_cache_store(content_hash, (u32)file_size, w, h, path);
            forge_log(1, "[quick-start] splash: external image loaded: %s (%dx%d -> 640x360 cover crop; no key input)",
                      path, w, h);
            quick_splash_candidates_end();
            return true;
        }
        igMemFree(file_data);
    }
    quick_splash_candidates_end();
    forge_log(1, "[quick-start] splash: no usable image in app:/splash; using embedded image");
    return false;
}
