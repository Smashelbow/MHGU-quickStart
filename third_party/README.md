# Third-party decoder code

quickStart v1.26 includes only the code needed to decode user-supplied splashes.
The decoder sources are compiled as part of the plugin NRO; they are not separate
runtime libraries.

## stb_image

- File: `stb_image.h` (278,442 bytes, SHA-256
  `dfc2aadda6295f67f677587773f25e5bf8c8ad427ed0db7c518525c91e72e020`)
- Source: <https://github.com/nothings/stb>
- License: dual-licensed Public Domain / MIT; the full text is at the bottom of
  `stb_image.h` (Copyright (c) 2017 Sean Barrett).
- Usage: PNG and JPEG only. `image_decode.c` defines `STBI_ONLY_PNG`,
  `STBI_ONLY_JPEG`, `STBI_NO_STDIO`, `STBI_NO_HDR`, `STBI_NO_LINEAR`,
  `STBI_NO_FAILURE_STRINGS` and `STBI_NO_THREAD_LOCALS` before including it.

## libwebp

- Directory: `libwebp-1.3.2/`
- Source: <https://github.com/webmproject/libwebp> tag `v1.3.2`
- Source archive SHA-256:
  `c2c2f521fa468e3c5949ab698c2da410f5dce1c5e99f5ad9e70e0e8446b86505`
- License: BSD-3-Clause; see `libwebp-1.3.2/COPYING`, `PATENTS` and `AUTHORS`.
- Included: the `src/dec`, `src/dsp`, `src/utils`, `src/webp` and `src/enc`
  trees, so the decoder builds against the stock headers (`src/enc` supplies
  headers pulled in by `src/dsp/lossless.h`). `build.py` compiles only the
  decoder files it needs; encoder, SIMD/NEON, demux/mux and example programs
  are not compiled.
- The stock `src/utils/random_utils.c` is not compiled because its
  `VP8InitRandom` uses floating-point math that the Forge interpreter must not
  see. `src/image_decode.c` provides an integer-only implementation with the
  same initialized state.

All decoder and scaling objects are built with soft-float and vectorization
disabled. The final ELF is checked to contain no VFP/NEON instructions.
