"""Build the quickStart Forge plugin NRO.

Works both in the workspace (.research/quick-start-src -> mods/quickStart) and
in a standalone checkout (project root -> ./romfs/nativeNX/plugins/).

The startup-image overlay is enabled only while the persistent
"Skip opening movie" option is ON.  With the option OFF, no image is read,
decoded, cached or drawn even though the code remains available for runtime
selection on the next launch.
"""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

PROJECT = Path(__file__).resolve().parent
SOURCE = PROJECT / "src"
BUILD = PROJECT / "build"
THIRD_PARTY = PROJECT / "third_party"
WEBP = THIRD_PARTY / "libwebp-1.3.2"
FREESTANDING_INCLUDE = SOURCE / "freestanding_include"
if (PROJECT / "romfs").is_dir():
    OUTPUT = PROJECT / "romfs" / "nativeNX" / "plugins" / "quick_start.nro"
else:
    MOD_DIR = PROJECT.parent.parent / "mods" / "quickStart"
    OUTPUT = MOD_DIR / "romfs" / "nativeNX" / "plugins" / "quick_start.nro"

# libwebp decoder-only sources (the encoder and SIMD implementations are not
# built). random_utils.c is omitted: image_decode.c supplies an integer-only
# VP8InitRandom, because the stock one does floating-point math and plugin code
# is executed by Forge's interpreter.
WEBP_SOURCES = [
    *[WEBP / "src" / "dec" / name for name in [
        "alpha_dec.c", "buffer_dec.c", "frame_dec.c", "idec_dec.c", "io_dec.c",
        "quant_dec.c", "tree_dec.c", "vp8_dec.c", "vp8l_dec.c", "webp_dec.c",
    ]],
    *[WEBP / "src" / "dsp" / name for name in [
        "alpha_processing.c", "cpu.c", "dec.c", "dec_clip_tables.c", "filters.c",
        "lossless.c", "rescaler.c", "upsampling.c", "yuv.c",
    ]],
    *[WEBP / "src" / "utils" / name for name in [
        "bit_reader_utils.c", "color_cache_utils.c", "filters_utils.c",
        "huffman_utils.c", "quant_levels_dec_utils.c", "rescaler_utils.c",
        "thread_utils.c", "utils.c",
    ]],
]
DECODER_SOURCES = [SOURCE / "image_decode.c", *WEBP_SOURCES]


def page_aligned(length: int) -> int:
    return (length + 4095) & ~4095


def elf_to_nro(elf: bytes) -> bytes:
    header = struct.unpack_from("<16sHHIIIIIHHHHHH", elf)
    if not header[0].startswith(b"\x7fELF\x01\x01\x01") or header[2] != 40:
        raise ValueError("expected little-endian ARM ELF32")
    segments = []
    for index in range(header[10]):
        offset = header[5] + index * header[9]
        kind, start, address, _, stored, mapped, flags, _ = struct.unpack_from("<8I", elf, offset)
        if kind == 1:
            if stored > mapped or start + stored > len(elf):
                raise ValueError("invalid ELF load segment extent")
            segments.append((address, start, stored, mapped, flags))
    segments.sort()
    if [segment[4] for segment in segments] != [5, 4, 6]:
        raise ValueError("expected executable, read-only and writable load segments")

    image = bytearray()
    locations = []
    for address, start, stored, mapped, _ in segments:
        if address != len(image):
            raise ValueError("load segments must be contiguous after page alignment")
        padding = page_aligned(stored) - stored
        image.extend(elf[start:start + stored])
        image.extend(bytes(padding))
        locations.extend((address, stored + padding))
    module_offset, = struct.unpack_from("<I", image, 4)
    if module_offset < 0x80 or image[module_offset:module_offset + 4] != b"MOD0":
        raise ValueError("invalid NRO module record")

    writable_size = segments[-1][3]
    bss_size = page_aligned(writable_size) - locations[-1]
    struct.pack_into("<4sIII6III", image, 0x10, b"NRO0", 0, len(image), 0, *locations, bss_size, 0)
    image[0x40:0x60] = b"MHGU.QuickStart.v34".ljust(32, b"\0")
    return bytes(image)


def find_tool() -> tuple[str, str]:
    zig_candidates = []
    if os.environ.get("ZIG"):
        zig_candidates.append(Path(os.environ["ZIG"]))
    if shutil.which("zig"):
        zig_candidates.append(Path(shutil.which("zig")))
    zig_candidates.append(Path(r"C:\gu\.tools\zig\ziglang\zig.exe"))
    for candidate in zig_candidates:
        if candidate.is_file():
            return "zig", str(candidate)
    compiler = os.environ.get("ARM_CC") or shutil.which("arm-none-eabi-gcc")
    if compiler:
        return "gcc", compiler
    for candidate in (Path(r"C:\gu\.tools\arm-gcc\bin\arm-none-eabi-gcc.exe"),
                      Path(r"C:\gu\.tools\xpack-arm-none-eabi-gcc\bin\arm-none-eabi-gcc.exe")):
        if candidate.is_file():
            return "gcc", str(candidate)
    raise FileNotFoundError("Need zig on PATH (or set ZIG) or ARM_CC / arm-none-eabi-gcc")


def compile_file(kind: str, tool: str, flags: list[str], source: Path, obj: Path) -> None:
    if kind == "zig":
        cmd = [tool, "cc", *flags, "-c", str(source), "-o", str(obj)]
    else:
        cmd = [tool, *flags, "-c", str(source), "-o", str(obj)]
    subprocess.run(cmd, check=True, cwd=PROJECT)


def build() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    elf = BUILD / "quick_start.elf"
    kind, tool = find_tool()

    if kind == "zig":
        target = ["--target=arm-freestanding-eabi", "-mcpu=cortex_a57", "-marm"]
        main_flags = [
            *target, "-mfpu=vfpv3-d16", "-mfloat-abi=softfp",
            "-std=c11", "-O2", "-fPIC", "-ffreestanding", "-fno-builtin",
            "-fno-tree-vectorize", "-fno-tree-slp-vectorize",
            "-fno-stack-protector", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-fvisibility=hidden", "-mtp=soft", "-g0", "-ffunction-sections", "-fdata-sections",
            "-Wall", "-Wextra", "-Werror",
        ]
        asm_flags = [*target, "-g0"]
        # Decoder code runs in Forge's interpreter: soft-float + no SIMD keeps
        # every instruction in the integer subset.
        decoder_flags = [
            *target, "-mfloat-abi=soft",
            "-std=c11", "-O2", "-fPIC", "-ffreestanding", "-fno-builtin",
            "-fno-tree-vectorize", "-fno-tree-slp-vectorize",
            "-fno-stack-protector", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-fvisibility=hidden", "-mtp=soft", "-g0", "-ffunction-sections", "-fdata-sections",
            "-DNDEBUG", "-w",
            "-I", str(FREESTANDING_INCLUDE), "-I", str(THIRD_PARTY),
            "-I", str(WEBP), "-I", str(WEBP / "src"),
        ]
        linker = [
            tool, "ld.lld", "-m", "armelf", "-T", str(SOURCE / "nro.ld"),
            "-shared", "--gc-sections", "--hash-style=both",
            "--version-script=" + str(SOURCE / "exports.map"),
            "--build-id=none", "-z", "noexecstack", "-z", "max-page-size=0x1000",
        ]
    else:
        main_flags = [
            "-mcpu=cortex-a57", "-marm", "-mfpu=vfpv3-d16", "-mfloat-abi=softfp",
            "-std=c11", "-O2", "-fPIC", "-ffreestanding", "-fno-builtin",
            "-fno-tree-vectorize", "-fno-tree-slp-vectorize", "-fno-stack-protector",
            "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-fvisibility=hidden", "-g0", "-ffunction-sections", "-fdata-sections",
            "-Wall", "-Wextra", "-Werror",
        ]
        asm_flags = ["-mcpu=cortex-a57", "-marm", "-g0"]
        decoder_flags = [
            "-mcpu=cortex-a57", "-marm", "-mfloat-abi=soft",
            "-std=c11", "-O2", "-fPIC", "-ffreestanding", "-fno-builtin",
            "-fno-tree-vectorize", "-fno-tree-slp-vectorize", "-fno-stack-protector",
            "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-fvisibility=hidden", "-g0", "-ffunction-sections", "-fdata-sections",
            "-DNDEBUG", "-w",
            "-I", str(FREESTANDING_INCLUDE), "-I", str(THIRD_PARTY),
            "-I", str(WEBP), "-I", str(WEBP / "src"),
        ]
        linker = [
            tool, "-nostdlib", "-shared",
            "-Wl,-T," + str(SOURCE / "nro.ld"), "-Wl,--hash-style=both",
            "-Wl,--version-script=" + str(SOURCE / "exports.map"),
            "-Wl,--build-id=none", "-Wl,-z,noexecstack", "-Wl,-init,init", "-Wl,-fini,fini",
        ]

    objects: list[Path] = []
    for name in ["quick_start.c", "skip_option.c", "splash_source.c", "splash_cache.c"]:
        obj = BUILD / (Path(name).stem + ".o")
        compile_file(kind, tool, main_flags, SOURCE / name, obj)
        objects.append(obj)
    for name in ["nro_start.S", "splash_image.S", "title_skip.S"]:
        obj = BUILD / (Path(name).stem + ".o")
        compile_file(kind, tool, asm_flags, SOURCE / name, obj)
        objects.append(obj)

    for source in DECODER_SOURCES:
        obj = BUILD / ("dec_" + source.stem + ".o")
        compile_file(kind, tool, decoder_flags, source, obj)
        objects.append(obj)

    subprocess.run([*linker, *[str(obj) for obj in objects], "-o", str(elf)],
                   check=True, cwd=PROJECT)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    nro = elf_to_nro(elf.read_bytes())
    OUTPUT.write_bytes(nro)
    (BUILD / "quick_start.nro").write_bytes(nro)
    print(f"wrote {OUTPUT} ({len(nro)} bytes)")


if __name__ == "__main__":
    try:
        build()
    except Exception as exc:
        print(f"build failed: {exc}", file=sys.stderr)
        raise
