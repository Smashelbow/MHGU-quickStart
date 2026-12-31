"""Build the quickStart Forge plugin NRO.

Works both in the workspace (.research/quick-start-src -> mods/quickStart) and
in a standalone checkout (project root -> ./romfs/nativeNX/plugins/).

quickStart contains the boot skip, save-load fast path, and a default-OFF
"Skip opening movie" option in Forge's Plugin UI.  The old startup-overlay
image, image decoders, and thumbnail cache were removed in v1.31.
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
if (PROJECT / "romfs").is_dir():
    OUTPUT = PROJECT / "romfs" / "nativeNX" / "plugins" / "quick_start.nro"
else:
    MOD_DIR = PROJECT.parent.parent / "mods" / "quickStart"
    OUTPUT = MOD_DIR / "romfs" / "nativeNX" / "plugins" / "quick_start.nro"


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
    image[0x40:0x60] = b"MHGU.QuickStart.v33".ljust(32, b"\0")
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
        linker = [
            tool, "-nostdlib", "-shared",
            "-Wl,-T," + str(SOURCE / "nro.ld"), "-Wl,--hash-style=both",
            "-Wl,--version-script=" + str(SOURCE / "exports.map"),
            "-Wl,--build-id=none", "-Wl,-z,noexecstack", "-Wl,-init,init", "-Wl,-fini,fini",
        ]

    objects: list[Path] = []
    obj = BUILD / "quick_start.o"
    compile_file(kind, tool, main_flags, SOURCE / "quick_start.c", obj)
    objects.append(obj)
    obj = BUILD / "skip_option.o"
    compile_file(kind, tool, main_flags, SOURCE / "skip_option.c", obj)
    objects.append(obj)
    for name in ["nro_start.S", "title_skip.S"]:
        obj = BUILD / (Path(name).stem + ".o")
        compile_file(kind, tool, asm_flags, SOURCE / name, obj)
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
