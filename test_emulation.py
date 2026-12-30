"""Offline ARM emulation test for the quick-start Forge plugin.

Runs the built ELF against recording forge_* stubs in Unicorn and checks:
- hook installation and target word validation
- startup redirection (0x07 / 0x0e -> 0x0f)
- temporary Confirm injection only in states 0x0f / 0x10
- one-shot boot skip ending at the Main Menu
- fade-busy bypass during boot and Continue save loading
- Continue timer clearing, leaving Continue, and timeout cleanup
"""
import pathlib
import struct
import sys

from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_MODE_LITTLE_ENDIAN, UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
)

ROOT = pathlib.Path(__file__).resolve().parent
ELF = ROOT / "build" / "quick_start.elf"

PLUGIN_BASE = 0x10000000
MAIN_BASE = 0x40000000
MAIN_SIZE = 0x2000000
TITLE = 0x50000000
SYSTEM = 0x51000000
SOUND = 0x52000000
STACK = 0x60000000
STACK_TOP = 0x60008000
SENTINEL = 0x6001F000
RECORD = 0x70000000
PARAMS = 0x70001000

REC_HOOKS = 0x00
REC_LOGS = 0x10
REC_HOOK_TARGETS = 0x20
REC_TITLE_CALLS = 0x104
REC_TITLE_STATE = 0x108
REC_TITLE_INPUT = 0x10C
REC_TITLE_TIMER = 0x110
REC_FADE_CALLS = 0x114
REC_CONTINUE_MODE = 0x118
REC_POSE_CALLS = 0x11C
REC_WAIT_CALLS = 0x120
REC_SOUND_CLEANUPS = 0x124
REC_SOUND_WAIT_CALLS = 0x128
REC_FADE_BUSY_VALUE = 0x12C
REC_FADE_IN_CALLS = 0x130
REC_FADE_OUT_CALLS = 0x134
REC_REG_CALLS = 0x180
REC_REG_TEX = 0x184
REC_REG_VIEW = 0x188
REC_IMG_CALLS = 0x18C
REC_IMG_ARGS = 0x190
REC_RECT_CALLS = 0x1C0
REC_RECT_ARGS = 0x1C4
REC_CARRIER_RECT = 0x200
REC_CARRIER_STATUS = 0x204
REC_CARRIER_REG = 0x208
REC_CARRIER_DESTROY = 0x20C
REC_CARRIER_TEX = 0x210
REC_CARRIER_WIDTH = 0x214
REC_CARRIER_HEIGHT = 0x218
REC_CARRIER_PIXELS = 0x21C
REC_CARRIER_STATUS_ARG = 0x220
REC_CARRIER_ATLAS = 0x224
REC_CARRIER_REG_ATLAS = 0x228
REC_CARRIER_USE_COLORS = 0x22C
REC_REG_SUCCESS = 0x230
REC_CARRIER_READONLY = 0x234
REC_CARRIER_ALLOC = 0x238
REC_CARRIER_FREE = 0x23C
REC_CARRIER_ATLAS_ARG = 0x240
REC_CARRIER_ALLOC_SIZE = 0x250
REC_CARRIER_FREE_PTR = 0x254
FAKE_ATLAS = RECORD + 0x1000
FAKE_TEXDATA = RECORD + 0x1200
ALLOC_BASE = 0x71000000
ALLOC_SIZE = 0x100000

STUB_BASE = PLUGIN_BASE + 0x180000
STUB_MAIN = STUB_BASE + 0x0000
STUB_HOOK = STUB_BASE + 0x0040
STUB_LOG = STUB_BASE + 0x0300
STUB_TITLE_ORIG = STUB_BASE + 0x1000
STUB_FADE_ORIG = STUB_BASE + 0x1400
STUB_POSE_ORIG = STUB_BASE + 0x1500
STUB_WAIT_ORIG = STUB_BASE + 0x1600
STUB_SOUND_ORIG = STUB_BASE + 0x1700
STUB_FADE_IN_ORIG = STUB_BASE + 0x1800
STUB_FADE_OUT_ORIG = STUB_BASE + 0x1900
STUB_GFX_REG = STUB_BASE + 0x1A00
STUB_VIEWPORT = STUB_BASE + 0x1B00
STUB_DRAWLIST = STUB_BASE + 0x1B40
STUB_RECT = STUB_BASE + 0x1C00
STUB_ADDIMAGE = STUB_BASE + 0x1D00
STUB_ATLAS_NEW = STUB_BASE + 0x1E00
STUB_ADD_CUSTOM_RECT = STUB_BASE + 0x1E40
STUB_TEX_DESTROY = STUB_BASE + 0x1EE0
STUB_TEX_SET_STATUS = STUB_BASE + 0x1F20
STUB_REG_ATLAS = STUB_BASE + 0x1FC0
STUB_MEM_ALLOC = STUB_BASE + 0x2000
STUB_MEM_FREE = STUB_BASE + 0x2040
NVN_STUB_BASE = STUB_BASE + 0x3000
NVN_GETPROC = NVN_STUB_BASE + 0x00
NVN_FN_BASE = NVN_STUB_BASE + 0x10

TITLE_TARGET = MAIN_BASE + 0x67B544
FADE_TARGET = MAIN_BASE + 0x3F85FC
POSE_TARGET = MAIN_BASE + 0x6877E4
WAIT_TARGET = MAIN_BASE + 0x950BCC
SOUND_TARGET = MAIN_BASE + 0x4DF270
SOUND_FINISH_ADDR = MAIN_BASE + 0x4DD588
FADE_IN_TARGET = MAIN_BASE + 0x3F8534
FADE_OUT_TARGET = MAIN_BASE + 0x3F856C
SYSTEM_SLOT = MAIN_BASE + 0x188C670

ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)


def lo16(value):
    return f"#0x{value & 0xFFFF:x}"


def hi16(value):
    return f"#0x{(value >> 16) & 0xFFFF:x}"


def asm(code, address):
    try:
        encoding, _ = ks.asm(code, address)
    except Exception:
        print("ASM FAILED AT", hex(address))
        print(code)
        raise
    data = bytes(encoding)
    assert data, code
    return data


def cstr(buf, off):
    return buf[off:buf.index(b"\0", off)].decode("latin1")


def sections(elf):
    e_shoff = struct.unpack_from("<I", elf, 0x20)[0]
    e_shentsize = struct.unpack_from("<H", elf, 0x2E)[0]
    e_shnum = struct.unpack_from("<H", elf, 0x30)[0]
    e_shstrndx = struct.unpack_from("<H", elf, 0x32)[0]
    sh = [struct.unpack_from("<10I", elf, e_shoff + i * e_shentsize) for i in range(e_shnum)]
    names = {}
    for s in sh:
        names[cstr(elf, sh[e_shstrndx][4] + s[0])] = s
    return sh, names


def symbols(elf):
    sh, names = sections(elf)
    s = names[".symtab"]
    strtab = sh[s[6]][4]
    result = {}
    for j in range(1, s[5] // 16):
        st_name, st_value, st_size, st_info, st_other, st_shndx = struct.unpack_from(
            "<IIIBBH", elf, s[4] + j * 16)
        result[cstr(elf, strtab + st_name)] = st_value
    return result


def dynamic_imports(elf):
    sh, names = sections(elf)
    ds = names[".dynsym"]
    dstr = sh[ds[6]][4]
    dynsym = []
    for j in range(ds[5] // 16):
        st_name = struct.unpack_from("<I", elf, ds[4] + j * 16)[0]
        dynsym.append(cstr(elf, dstr + st_name))
    rel = names[".rel.plt"]
    out = {}
    for j in range(rel[5] // 8):
        offset, info = struct.unpack_from("<II", elf, rel[4] + j * 8)
        out[offset] = dynsym[info >> 8]
    return out


def load_segments(elf):
    hdr = struct.unpack_from("<16sHHIIIIIHHHHHH", elf)
    out = []
    for index in range(hdr[10]):
        offset = hdr[5] + index * hdr[9]
        kind, start, address, _, stored, mapped, flags, _ = struct.unpack_from("<8I", elf, offset)
        if kind == 1:
            out.append((address, start, stored, mapped, flags))
    return out


class Machine:
    def __init__(self):
        elf = ELF.read_bytes()
        self.sym = symbols(elf)
        self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM | UC_MODE_LITTLE_ENDIAN)
        m = self.mu
        m.mem_map(PLUGIN_BASE, 0x200000)
        m.mem_map(MAIN_BASE, MAIN_SIZE)
        m.mem_map(TITLE, 0x10000)
        m.mem_map(SYSTEM, 0x10000)
        m.mem_map(SOUND, 0x10000)
        m.mem_map(STACK, 0x20000)
        m.mem_map(RECORD, 0x4000)
        m.mem_map(ALLOC_BASE, ALLOC_SIZE)
        for address, start, stored, mapped, flags in load_segments(elf):
            m.mem_write(PLUGIN_BASE + address, elf[start:start + stored])
        # Apply R_ARM_RELATIVE relocations (.rel.dyn) for the embedded image pointer.
        sh, names = sections(elf)
        rd = names.get(".rel.dyn")
        if rd:
            for j in range(rd[5] // 8):
                off, info = struct.unpack_from("<II", elf, rd[4] + j * 8)
                if (info & 0xFF) == 23:
                    val = struct.unpack_from("<I", m.mem_read(PLUGIN_BASE + off, 4))[0]
                    self.write32(PLUGIN_BASE + off, (val + PLUGIN_BASE) & 0xFFFFFFFF)

        # Expected hook target instruction words.
        self.write32(TITLE_TARGET, 0xE92D47F0)
        self.write32(TITLE_TARGET + 4, 0xE24DDF42)
        self.write32(FADE_TARGET, 0xE5900054)
        self.write32(FADE_TARGET + 4, 0xE3500000)
        self.write32(POSE_TARGET, 0xE92D4070)
        self.write32(POSE_TARGET + 4, 0xE1A04000)
        self.write32(WAIT_TARGET, 0xE5D00006)
        self.write32(WAIT_TARGET + 4, 0xE7E00150)
        self.write32(SOUND_TARGET, 0xE92D4070)
        self.write32(SOUND_TARGET + 4, 0xED2D8B06)
        self.write32(SOUND_FINISH_ADDR, 0xE92D4070)
        self.write32(SOUND_FINISH_ADDR + 4, 0xE24DD008)
        self.write32(FADE_IN_TARGET, 0xE92D4800)
        self.write32(FADE_IN_TARGET + 4, 0xE24DD010)
        self.write32(FADE_OUT_TARGET, 0xE92D4800)
        self.write32(FADE_OUT_TARGET + 4, 0xE24DD010)
        # The game's cSystem pointer slot.
        self.write32(SYSTEM_SLOT, SYSTEM)
        # Fake ImGui viewport: Pos (0,0) at +8, Size (1280,720) at +16.
        self.write32(RECORD + 0x300, 0)
        self.write32(RECORD + 0x304, 0)
        self.write32(RECORD + 0x308, 0)
        self.write32(RECORD + 0x30C, 0)
        self.write32(RECORD + 0x310, 0x44A00000)  # 1280.0f
        self.write32(RECORD + 0x314, 0x44340000)  # 720.0f
        # Test switches: direct registerTexture succeeds by default; the
        # carrier's guest writes are accepted by the bridge by default.
        self.write32(RECORD + REC_REG_SUCCESS, 1)
        self.write32(RECORD + REC_CARRIER_READONLY, 0)

        m.mem_write(STUB_MAIN, asm(
            f"movw r0, {lo16(MAIN_BASE)}\n"
            f"movt r0, {hi16(MAIN_BASE)}\n"
            "bx lr", STUB_MAIN))

        m.mem_write(STUB_HOOK, asm(
            "push {r4, r5, r6, r7, r8, lr}\n"
            "mov r4, r0\n"
            "mov r5, r1\n"
            "mov r6, r2\n"
            "mov r7, r3\n"
            f"movw r8, {lo16(RECORD)}\n"
            f"movt r8, {hi16(RECORD)}\n"
            "ldr r0, [r8, #0]\n"
            "add r1, r0, #1\n"
            "str r1, [r8, #0]\n"
            # Record targets (two hooks expected).
            "add r1, r8, #0x20\n"
            "str r5, [r1, r0, lsl #2]\n"
            # Choose the original stub for each of the four hook targets.
            f"movw r0, {lo16(STUB_WAIT_ORIG)}\n"
            f"movt r0, {hi16(STUB_WAIT_ORIG)}\n"
            f"movw r2, {lo16(TITLE_TARGET)}\n"
            f"movt r2, {hi16(TITLE_TARGET)}\n"
            "cmp r5, r2\n"
            f"movw r1, {lo16(STUB_TITLE_ORIG)}\n"
            f"movt r1, {hi16(STUB_TITLE_ORIG)}\n"
            "moveq r0, r1\n"
            f"movw r2, {lo16(FADE_TARGET)}\n"
            f"movt r2, {hi16(FADE_TARGET)}\n"
            "cmp r5, r2\n"
            f"movw r1, {lo16(STUB_FADE_ORIG)}\n"
            f"movt r1, {hi16(STUB_FADE_ORIG)}\n"
            "moveq r0, r1\n"
            f"movw r2, {lo16(POSE_TARGET)}\n"
            f"movt r2, {hi16(POSE_TARGET)}\n"
            "cmp r5, r2\n"
            f"movw r1, {lo16(STUB_POSE_ORIG)}\n"
            f"movt r1, {hi16(STUB_POSE_ORIG)}\n"
            "moveq r0, r1\n"
            f"movw r2, {lo16(SOUND_TARGET)}\n"
            f"movt r2, {hi16(SOUND_TARGET)}\n"
            "cmp r5, r2\n"
            f"movw r1, {lo16(STUB_SOUND_ORIG)}\n"
            f"movt r1, {hi16(STUB_SOUND_ORIG)}\n"
            "moveq r0, r1\n"
            f"movw r2, {lo16(FADE_IN_TARGET)}\n"
            f"movt r2, {hi16(FADE_IN_TARGET)}\n"
            "cmp r5, r2\n"
            f"movw r1, {lo16(STUB_FADE_IN_ORIG)}\n"
            f"movt r1, {hi16(STUB_FADE_IN_ORIG)}\n"
            "moveq r0, r1\n"
            f"movw r2, {lo16(FADE_OUT_TARGET)}\n"
            f"movt r2, {hi16(FADE_OUT_TARGET)}\n"
            "cmp r5, r2\n"
            f"movw r1, {lo16(STUB_FADE_OUT_ORIG)}\n"
            f"movt r1, {hi16(STUB_FADE_OUT_ORIG)}\n"
            "moveq r0, r1\n"
            "str r5, [r4, #0]\n"
            "str r6, [r4, #4]\n"
            "str r0, [r4, #8]\n"
            "str r0, [r7]\n"
            "pop {r4, r5, r6, r7, r8, pc}", STUB_HOOK))

        m.mem_write(STUB_LOG, asm(
            f"movw r2, {lo16(RECORD)}\n"
            f"movt r2, {hi16(RECORD)}\n"
            "ldr r3, [r2, #0x10]\n"
            "add r3, r3, #1\n"
            "str r3, [r2, #0x10]\n"
            "str r1, [r2, #0x14]\n"
            "bx lr", STUB_LOG))

        # Minimal game-title state machine: transitions driven by state and the
        # system's action mask. It records what the original update observed.
        m.mem_write(STUB_TITLE_ORIG, asm(
            "push {r4, r5, r6, lr}\n"
            "mov r4, r0\n"
            f"movw r5, {lo16(RECORD)}\n"
            f"movt r5, {hi16(RECORD)}\n"
            "ldr r0, [r5, #0x104]\n"
            "add r0, r0, #1\n"
            "str r0, [r5, #0x104]\n"
            "ldr r1, [r4, #4]\n"
            "str r1, [r5, #0x108]\n"
            f"movw r6, {lo16(SYSTEM + 0x6BFC)}\n"
            f"movt r6, {hi16(SYSTEM + 0x6BFC)}\n"
            "ldr r6, [r6]\n"
            "str r6, [r5, #0x10c]\n"
            "ldr r0, [r4, #0x68]\n"
            "str r0, [r5, #0x110]\n"
            "and r2, r1, #0xff\n"
            "mov r3, r2\n"
            "cmp r2, #0\n"
            "moveq r3, #2\n"
            "beq title_store\n"
            "cmp r2, #2\n"
            "moveq r3, #3\n"
            "beq title_store\n"
            "cmp r2, #3\n"
            "moveq r3, #7\n"
            "beq title_store\n"
            "cmp r2, #7\n"
            "moveq r3, #0x0e\n"
            "beq title_store\n"
            "cmp r2, #0x0e\n"
            "moveq r3, #0x0f\n"
            "beq title_store\n"
            "cmp r2, #0x0f\n"
            "bne title_check10\n"
            "tst r6, #0x2000\n"
            "movne r3, #0x10\n"
            "beq title_store\n"
            "title_check10:\n"
            "cmp r2, #0x10\n"
            "bne title_check13\n"
            "tst r6, #0x2000\n"
            "movne r3, #0x11\n"
            "beq title_store\n"
            "title_check13:\n"
            "cmp r2, #0x13\n"
            "bne title_store\n"
            "ldr r0, [r5, #0x118]\n"
            "cmp r0, #1\n"
            "moveq r3, #0x1d\n"
            "beq title_store\n"
            "cmp r0, #2\n"
            "moveq r3, #0x11\n"
            "beq title_store\n"
            "title_store:\n"
            "ldr r0, [r4, #4]\n"
            "bic r0, r0, #0xff00\n"
            "bic r0, r0, #0xff\n"
            "orr r0, r0, r3\n"
            "str r0, [r4, #4]\n"
            "mov r0, #0x55\n"
            "pop {r4, r5, r6, pc}", STUB_TITLE_ORIG))

        m.mem_write(STUB_FADE_ORIG, asm(
            f"movw r1, {lo16(RECORD)}\n"
            f"movt r1, {hi16(RECORD)}\n"
            "ldr r2, [r1, #0x114]\n"
            "add r2, r2, #1\n"
            "str r2, [r1, #0x114]\n"
            "ldr r0, [r1, #0x12c]\n"
            "bx lr", STUB_FADE_ORIG))

        m.mem_write(STUB_FADE_IN_ORIG, asm(
            f"movw r1, {lo16(RECORD)}\n"
            f"movt r1, {hi16(RECORD)}\n"
            "ldr r2, [r1, #0x130]\n"
            "add r2, r2, #1\n"
            "str r2, [r1, #0x130]\n"
            "bx lr", STUB_FADE_IN_ORIG))

        m.mem_write(STUB_FADE_OUT_ORIG, asm(
            f"movw r1, {lo16(RECORD)}\n"
            f"movt r1, {hi16(RECORD)}\n"
            "ldr r2, [r1, #0x134]\n"
            "add r2, r2, #1\n"
            "str r2, [r1, #0x134]\n"
            "bx lr", STUB_FADE_OUT_ORIG))

        m.mem_write(STUB_POSE_ORIG, asm(
            f"movw r1, {lo16(RECORD)}\n"
            f"movt r1, {hi16(RECORD)}\n"
            "ldr r2, [r1, #0x11c]\n"
            "add r2, r2, #1\n"
            "str r2, [r1, #0x11c]\n"
            "bx lr", STUB_POSE_ORIG))

        m.mem_write(STUB_WAIT_ORIG, asm(
            f"movw r1, {lo16(RECORD)}\n"
            f"movt r1, {hi16(RECORD)}\n"
            "ldr r2, [r1, #0x120]\n"
            "add r2, r2, #1\n"
            "str r2, [r1, #0x120]\n"
            "mov r0, #0\n"
            "bx lr", STUB_WAIT_ORIG))

        m.mem_write(STUB_SOUND_ORIG, asm(
            f"movw r1, {lo16(RECORD)}\n"
            f"movt r1, {hi16(RECORD)}\n"
            "ldr r2, [r1, #0x128]\n"
            "add r2, r2, #1\n"
            "str r2, [r1, #0x128]\n"
            "mov r0, #0\n"
            "bx lr", STUB_SOUND_ORIG))

        m.mem_write(STUB_GFX_REG, asm(
            f"movw r2, {lo16(RECORD)}\n"
            f"movt r2, {hi16(RECORD)}\n"
            "ldr r3, [r2, #0x180]\n"
            "add r3, r3, #1\n"
            "str r3, [r2, #0x180]\n"
            "str r0, [r2, #0x184]\n"
            "str r1, [r2, #0x188]\n"
            "ldr r3, [r2, #0x230]\n"
            "cmp r3, #0\n"
            "beq gfx_reg_fail\n"
            "movw r0, #0x7788\n"
            "movt r0, #0x5566\n"
            "movw r1, #0x3344\n"
            "movt r1, #0x1122\n"
            "bx lr\n"
            "gfx_reg_fail:\n"
            "mov r0, #0\n"
            "mov r1, #0\n"
            "bx lr", STUB_GFX_REG))

        m.mem_write(STUB_VIEWPORT, asm(
            f"movw r0, {lo16(RECORD + 0x300)}\n"
            f"movt r0, {hi16(RECORD + 0x300)}\n"
            "bx lr", STUB_VIEWPORT))

        m.mem_write(STUB_DRAWLIST, asm(
            f"movw r0, {lo16(RECORD + 0x600)}\n"
            f"movt r0, {hi16(RECORD + 0x600)}\n"
            "bx lr", STUB_DRAWLIST))

        m.mem_write(STUB_RECT, asm(
            "push {r4, r5, r6, lr}\n"
            "add r4, sp, #16\n"  # original sp (after push of 4 regs)
            f"movw r5, {lo16(RECORD)}\n"
            f"movt r5, {hi16(RECORD)}\n"
            "ldr r6, [r5, #0x1c0]\n"
            "add r6, r6, #1\n"
            "str r6, [r5, #0x1c0]\n"
            "str r0, [r5, #0x1c4]\n"
            "str r1, [r5, #0x1c8]\n"
            "str r2, [r5, #0x1cc]\n"
            "str r3, [r5, #0x1d0]\n"
            "ldr r6, [r4, #0]\n"
            "str r6, [r5, #0x1d4]\n"
            "ldr r6, [r4, #4]\n"
            "str r6, [r5, #0x1d8]\n"
            "ldr r6, [r4, #8]\n"
            "str r6, [r5, #0x1dc]\n"
            "ldr r6, [r4, #12]\n"
            "str r6, [r5, #0x1e0]\n"
            "pop {r4, r5, r6, pc}", STUB_RECT))

        m.mem_write(STUB_ADDIMAGE, asm(
            "push {r4, r5, r6, lr}\n"
            "add r4, sp, #16\n"  # original sp (after push of 4 regs)
            f"movw r5, {lo16(RECORD)}\n"
            f"movt r5, {hi16(RECORD)}\n"
            "ldr r6, [r5, #0x18c]\n"
            "add r6, r6, #1\n"
            "str r6, [r5, #0x18c]\n"
            "str r0, [r5, #0x190]\n"
            "str r1, [r5, #0x194]\n"
            "str r2, [r5, #0x198]\n"
            "str r3, [r5, #0x19c]\n"
            "ldr r6, [r4, #0]\n"
            "str r6, [r5, #0x1a0]\n"
            "ldr r6, [r4, #4]\n"
            "str r6, [r5, #0x1a4]\n"
            "ldr r6, [r4, #8]\n"
            "str r6, [r5, #0x1a8]\n"
            "ldr r6, [r4, #12]\n"
            "str r6, [r5, #0x1ac]\n"
            "ldr r6, [r4, #16]\n"
            "str r6, [r5, #0x1b0]\n"
            "ldr r6, [r4, #20]\n"
            "str r6, [r5, #0x1b4]\n"
            "ldr r6, [r4, #24]\n"
            "str r6, [r5, #0x1b8]\n"
            "ldr r6, [r4, #28]\n"
            "str r6, [r5, #0x1bc]\n"
            "ldr r6, [r4, #32]\n"
            "str r6, [r5, #0x1c0 + 0x30]\n"
            "ldr r6, [r4, #36]\n"
            "str r6, [r5, #0x1c0 + 0x34]\n"
            "ldr r6, [r4, #40]\n"
            "str r6, [r5, #0x1c0 + 0x38]\n"
            "pop {r4, r5, r6, pc}", STUB_ADDIMAGE))

        m.mem_write(STUB_ATLAS_NEW, asm(
            f"movw r0, {lo16(FAKE_ATLAS)}\n"
            f"movt r0, {hi16(FAKE_ATLAS)}\n"
            "bx lr", STUB_ATLAS_NEW))

        m.mem_write(STUB_ADD_CUSTOM_RECT, asm(
            "push {r4, r5, r6, lr}\n"
            "mov r4, r0\n"
            "mov r5, r1\n"
            "mov r6, r2\n"
            f"movw r0, {lo16(RECORD)}\n"
            f"movt r0, {hi16(RECORD)}\n"
            "ldr r1, [r0, #0x200]\n"
            "add r1, r1, #1\n"
            "str r1, [r0, #0x200]\n"
            "str r4, [r0, #0x240]\n"
            "str r5, [r0, #0x244]\n"
            "str r6, [r0, #0x248]\n"
            "str r3, [r0, #0x24c]\n"
            f"movw r1, {lo16(FAKE_TEXDATA)}\n"
            f"movt r1, {hi16(FAKE_TEXDATA)}\n"
            "str r1, [r4, #48]\n"
            "mov r2, #2\n"
            "str r2, [r1, #4]\n"
            "mov r2, #0\n"
            "str r2, [r1, #24]\n"
            "mov r2, #512\n"
            "str r2, [r1, #28]\n"
            "mov r2, #128\n"
            "str r2, [r1, #32]\n"
            "mov r2, #4\n"
            "str r2, [r1, #36]\n"
            "mov r2, #0\n"
            "str r2, [r1, #40]\n"
            "str r2, [r1, #44]\n"
            "str r2, [r1, #52]\n"
            "str r2, [r1, #72]\n"
            "str r2, [r1, #76]\n"
            "strb r2, [r1, #78]\n"
            "strb r2, [r1, #79]\n"
            "mov r0, #0\n"
            "pop {r4, r5, r6, pc}", STUB_ADD_CUSTOM_RECT))

        m.mem_write(STUB_TEX_DESTROY, asm(
            "push {r4, r5, r6, lr}\n"
            "mov r4, r0\n"
            f"movw r5, {lo16(RECORD)}\n"
            f"movt r5, {hi16(RECORD)}\n"
            "ldr r0, [r5, #0x20c]\n"
            "add r0, r0, #1\n"
            "str r0, [r5, #0x20c]\n"
            "mov r0, #0\n"
            "str r0, [r4, #40]\n"
            "strb r0, [r4, #78]\n"
            "pop {r4, r5, r6, pc}", STUB_TEX_DESTROY))

        m.mem_write(STUB_TEX_SET_STATUS, asm(
            "push {r4, r5, r6, lr}\n"
            "mov r4, r0\n"
            "mov r5, r1\n"
            f"movw r6, {lo16(RECORD)}\n"
            f"movt r6, {hi16(RECORD)}\n"
            "ldr r0, [r6, #0x204]\n"
            "add r0, r0, #1\n"
            "str r0, [r6, #0x204]\n"
            "str r4, [r6, #0x210]\n"
            "str r5, [r6, #0x220]\n"
            "ldr r0, [r4, #28]\n"
            "str r0, [r6, #0x214]\n"
            "ldr r0, [r4, #32]\n"
            "str r0, [r6, #0x218]\n"
            "ldr r0, [r4, #40]\n"
            "str r0, [r6, #0x21c]\n"
            "ldrb r0, [r4, #78]\n"
            "str r0, [r6, #0x22c]\n"
            "str r5, [r4, #4]\n"
            "ldr r0, [r6, #0x234]\n"
            "cmp r0, #0\n"
            "beq carrier_status_ok\n"
            "mov r0, #512\n"
            "str r0, [r4, #28]\n"
            "mov r0, #128\n"
            "str r0, [r4, #32]\n"
            "mov r0, #0\n"
            "str r0, [r4, #40]\n"
            "carrier_status_ok:\n"
            "pop {r4, r5, r6, pc}", STUB_TEX_SET_STATUS))

        m.mem_write(STUB_REG_ATLAS, asm(
            "push {r4, r5, r6, lr}\n"
            "mov r4, r0\n"
            f"movw r5, {lo16(RECORD)}\n"
            f"movt r5, {hi16(RECORD)}\n"
            "ldr r0, [r5, #0x208]\n"
            "add r0, r0, #1\n"
            "str r0, [r5, #0x208]\n"
            "str r4, [r5, #0x228]\n"
            "pop {r4, r5, r6, pc}", STUB_REG_ATLAS))

        m.mem_write(STUB_MEM_ALLOC, asm(
            "push {r4, r5, r6, lr}\n"
            "mov r5, r0\n"
            f"movw r4, {lo16(RECORD)}\n"
            f"movt r4, {hi16(RECORD)}\n"
            "ldr r0, [r4, #0x238]\n"
            "add r0, r0, #1\n"
            "str r0, [r4, #0x238]\n"
            "str r5, [r4, #0x250]\n"
            f"movw r0, {lo16(ALLOC_BASE)}\n"
            f"movt r0, {hi16(ALLOC_BASE)}\n"
            "pop {r4, r5, r6, pc}", STUB_MEM_ALLOC))

        m.mem_write(STUB_MEM_FREE, asm(
            "push {r4, r5, r6, lr}\n"
            "mov r5, r0\n"
            f"movw r4, {lo16(RECORD)}\n"
            f"movt r4, {hi16(RECORD)}\n"
            "ldr r0, [r4, #0x23c]\n"
            "add r0, r0, #1\n"
            "str r0, [r4, #0x23c]\n"
            "str r5, [r4, #0x254]\n"
            "mov r0, #0\n"
            "pop {r4, r5, r6, pc}", STUB_MEM_FREE))

        stubs = {
            "forge_mem_getMainTextAddr": STUB_MAIN,
            "forge_hook_create": STUB_HOOK,
            "forge_log": STUB_LOG,
            "forge_graphics_registerTexture": STUB_GFX_REG,
            "ImFontAtlas_ImFontAtlas": STUB_ATLAS_NEW,
            "ImFontAtlas_AddCustomRect": STUB_ADD_CUSTOM_RECT,
            "ImTextureData_DestroyPixels": STUB_TEX_DESTROY,
            "ImTextureData_SetStatus": STUB_TEX_SET_STATUS,
            "igMemAlloc": STUB_MEM_ALLOC,
            "igMemFree": STUB_MEM_FREE,
            "igGetMainViewport": STUB_VIEWPORT,
            "igGetForegroundDrawList_Nil": STUB_DRAWLIST,
            "ImDrawList_AddRectFilled": STUB_RECT,
            "ImDrawList_AddImage": STUB_ADDIMAGE,
            "igRegisterFontAtlas": STUB_REG_ATLAS,
        }
        imports = dynamic_imports(elf)
        assert set(imports.values()) == set(stubs), imports
        for offset, name in imports.items():
            m.mem_write(PLUGIN_BASE + offset, struct.pack("<I", stubs[name]))

        self.call(PLUGIN_BASE + self.sym["forge_onLoad"], PARAMS)
        self.call(PLUGIN_BASE + self.sym["forge_onInit"])
        # Replace the validation words with the recording cleanup stub only
        # after onInit has checked the real function's first two instructions.
        m.mem_write(SOUND_FINISH_ADDR, asm(
            f"movw r1, {lo16(RECORD)}\n"
            f"movt r1, {hi16(RECORD)}\n"
            "ldr r2, [r1, #0x124]\n"
            "add r2, r2, #1\n"
            "str r2, [r1, #0x124]\n"
            "bx lr", SOUND_FINISH_ADDR))

    def write32(self, address, value):
        self.mu.mem_write(address, struct.pack("<I", value & 0xFFFFFFFF))

    def read32(self, address):
        return struct.unpack("<I", self.mu.mem_read(address, 4))[0]

    def call(self, entry, a0=0, a1=0, a2=0, a3=0):
        m = self.mu
        m.reg_write(UC_ARM_REG_SP, STACK_TOP)
        m.reg_write(UC_ARM_REG_LR, SENTINEL)
        m.reg_write(UC_ARM_REG_R0, a0)
        m.reg_write(UC_ARM_REG_R1, a1)
        m.reg_write(UC_ARM_REG_R2, a2)
        m.reg_write(UC_ARM_REG_R3, a3)
        m.mem_write(STACK_TOP, struct.pack("<I", 0))
        m.emu_start(entry, SENTINEL, count=5_000_000)
        return m.reg_read(UC_ARM_REG_R0)

    def set_title_state(self, state, sub=0):
        self.write32(TITLE + 4, (sub << 8) | state)
        self.write32(TITLE + 0x68, 0x3F800000)  # float 1.0f

    def title_state(self):
        return self.read32(TITLE + 4) & 0xFF

    def title_update(self):
        return self.call(PLUGIN_BASE + self.sym["title_update_detour"], TITLE)

    def fade_busy(self):
        return self.call(PLUGIN_BASE + self.sym["fade_busy_detour"], TITLE)

    def fade_in(self, owner=SYSTEM):
        return self.call(PLUGIN_BASE + self.sym["fade_in_detour"], owner, 0, 1, 0)

    def fade_out(self, owner=SYSTEM):
        return self.call(PLUGIN_BASE + self.sym["fade_out_detour"], owner, 0, 1, 0)

    def on_update(self):
        return self.call(PLUGIN_BASE + self.sym["forge_onUpdate"], 0)

    def pose_start(self):
        return self.call(PLUGIN_BASE + self.sym["pose_start_detour"], TITLE)

    def pose_wait(self, obj=0x55550000):
        return self.call(PLUGIN_BASE + self.sym["pose_wait_detour"], obj)

    def sound_wait(self, sound=SOUND):
        return self.call(PLUGIN_BASE + self.sym["sound_fade_wait_detour"], sound)


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("PASS:", message)


def test_startup(state):
    m = Machine()
    check(m.read32(RECORD + REC_HOOKS) == 5, f"startup 0x{state:02x}: five hooks installed")
    check(m.sym["forge_onInit"] != 0 and m.sym["forge_onUpdate"] != 0, "plugin lifecycle symbols present")
    check(m.sym.get("forge_onNvnInit", 0) != 0 and m.sym.get("forge_onImGuiFreeRender", 0) != 0,
          "overlay entry points exported")
    check(m.mu.mem_read(PARAMS, 2) == b"\x02\x00", "ABI version is 2.0")
    name = bytes(m.mu.mem_read(PARAMS + 6, 48)).split(b"\0", 1)[0].decode("latin1")
    check(name == "Quick Start (Skip Boot & Fast Save Load)", "plugin name set")
    check(m.read32(SYSTEM + 0x6BFC) == 0, "test system action mask starts clear")

    m.set_title_state(state)
    m.write32(SYSTEM + 0x6BFC, 0x1234)  # unrelated held action bits
    check(m.fade_busy() == 0, "fade-busy query bypassed during boot")
    check(m.read32(RECORD + REC_FADE_CALLS) == 0, "boot fade bypass does not call original")

    if state == 0x07:
        # State 0x07 must run normally so its helper calls the startup cleanup.
        m.title_update()
        check(m.title_state() == 0x0E, "startup 0x07: normal cleanup update advances to 0x0e")
        check(m.read32(RECORD + REC_TITLE_STATE) & 0xFF == 0x07,
              "original update ran state 0x07 instead of being skipped")
        check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
              "no Confirm injected in state 0x07")
        expected_calls = 2
        m.title_update()
    else:
        expected_calls = 1
        m.title_update()

    check(m.title_state() == 0x10,
          f"startup 0x{state:02x}: redirect + injected Confirm advances 0x0f -> 0x10")
    check(m.read32(RECORD + REC_TITLE_STATE) & 0xFF == 0x0F,
          "original update received state 0x0f after redirect")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x3234,
          "Confirm bit injected for state 0f")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "player input mask restored after title update")
    check(m.read32(RECORD + REC_FADE_CALLS) == 0, "fade wait still bypassed until Main Menu")

    m.title_update()  # state 0x10 -> 0x11 (injected Confirm)
    check(m.title_state() == 0x11, "auto-Confirm advances state 0x10 -> Main Menu 0x11")
    check(m.read32(RECORD + REC_TITLE_CALLS) == expected_calls + 1,
          "expected number of original title updates ran")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "input mask restored after Main Menu transition")
    check(m.read32(RECORD + REC_FADE_CALLS) == 0, "no original fade call during boot skip")

    # After reaching Main Menu, fades are no longer bypassed.
    m.write32(RECORD + REC_FADE_BUSY_VALUE, 1)
    check(m.fade_busy() == 1, "fade hook calls original again after boot skip ends")
    check(m.read32(RECORD + REC_FADE_CALLS) == 1, "original fade query ran after boot")
    # Main Menu must not receive an injected Confirm.
    m.title_update()
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "Main Menu receives only the player's real input")
    return m

def test_continue(m):
    fade_baseline = m.read32(RECORD + REC_FADE_CALLS)
    # Enter Continue and keep the loading transition active for this update.
    m.write32(RECORD + REC_CONTINUE_MODE, 0)
    m.write32(SYSTEM + 0x6BFC, 0x0040)
    m.set_title_state(0x13, sub=3)
    m.write32(TITLE + 0x68, 0x3F800000)
    pose_baseline = m.read32(RECORD + REC_POSE_CALLS)
    wait_baseline = m.read32(RECORD + REC_WAIT_CALLS)
    m.title_update()
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x0040,
          "Continue save selection receives no injected Confirm")
    check(m.read32(RECORD + REC_TITLE_TIMER) == 0,
          "title wait timer cleared during Continue")
    check(m.title_state() == 0x13, "fake Continue transition still active")
    check(m.fade_busy() == 0, "fade bypass active for loading transition")
    check(m.read32(RECORD + REC_FADE_CALLS) == fade_baseline,
          "fade bypass did not call original")

    # The pose trigger must be replaced by a no-op and the pose-finished flag
    # must report success without running the original player state helper.
    m.pose_start()
    check(m.read32(RECORD + REC_POSE_CALLS) == pose_baseline,
          "hunter pose command skipped during Continue load")
    check(m.read32(TITLE + 0x68) == 0, "288-frame pose timer forced to zero")
    check(m.pose_wait(0x55550000) == 1, "pose-finished flag reports success")
    check(m.read32(RECORD + REC_WAIT_CALLS) == wait_baseline,
          "original player pose-wait helper not called while skipping")

    # Audio fade wait: run the game's finish cleanup immediately and return 1.
    m.mu.mem_write(SOUND + 0x1B56, b"\x01")
    cleanup_baseline = m.read32(RECORD + REC_SOUND_CLEANUPS)
    sound_wait_baseline = m.read32(RECORD + REC_SOUND_WAIT_CALLS)
    check(m.sound_wait() == 1, "sound-fade wait reports finished during load")
    check(m.read32(RECORD + REC_SOUND_CLEANUPS) == cleanup_baseline + 1,
          "game's final sound cleanup ran immediately")
    check(m.read32(RECORD + REC_SOUND_WAIT_CALLS) == sound_wait_baseline,
          "original sound-fade wait not called while bypassed")
    check(m.mu.mem_read(SOUND + 0x1B56, 1) == b"\x00",
          "sound fade flag cleared before cleanup")
    check(m.sound_wait() == 0, "without an active fade the original sound wait runs")
    check(m.read32(RECORD + REC_SOUND_WAIT_CALLS) == sound_wait_baseline + 1,
          "original sound-fade wait called when no fade is active")
    check(m.read32(RECORD + REC_SOUND_CLEANUPS) == cleanup_baseline + 1,
          "no extra cleanup when no fade is active")

    # Now finish the transition and check that pose skipping stops with title 0x13.
    m.write32(RECORD + REC_CONTINUE_MODE, 1)
    m.title_update()
    check(m.title_state() == 0x1D, "fake game title flow reached done state 0x1d")
    check(m.pose_wait(0x55550000) == 0,
          "player pose-wait helper is no longer overridden after title ends")
    check(m.read32(RECORD + REC_WAIT_CALLS) == wait_baseline + 1,
          "original player pose-wait helper resumed after title ends")
    m.pose_start()
    check(m.read32(RECORD + REC_POSE_CALLS) == pose_baseline + 1,
          "original pose helper resumed after title ends")
    m.mu.mem_write(SOUND + 0x1B56, b"\x01")
    cleanup_before = m.read32(RECORD + REC_SOUND_CLEANUPS)
    sound_before = m.read32(RECORD + REC_SOUND_WAIT_CALLS)
    check(m.sound_wait() == 0, "sound-fade override stops after title ends")
    check(m.read32(RECORD + REC_SOUND_WAIT_CALLS) == sound_before + 1,
          "original sound-fade wait resumed after title ends")
    check(m.read32(RECORD + REC_SOUND_CLEANUPS) == cleanup_before,
          "sound cleanup not forced after title ends")

    # Title in done state keeps the fast mode for its grace period.
    m.title_update()
    check(m.title_state() == 0x1D, "title done state remains stable")
    check(m.fade_busy() == 0, "fast mode still active in title done state")

    # Leaving Continue to Main Menu cancels the fast mode immediately.
    m.write32(RECORD + REC_CONTINUE_MODE, 2)
    m.write32(RECORD + REC_FADE_BUSY_VALUE, 1)
    m.set_title_state(0x13, sub=1)
    m.title_update()
    check(m.title_state() == 0x11, "fake Continue cancel returned to Main Menu")
    check(m.fade_busy() == 1, "fade bypass cancelled after leaving Continue")
    check(m.read32(RECORD + REC_FADE_CALLS) == fade_baseline + 1,
          "original fade query ran again")
    pose_before = m.read32(RECORD + REC_POSE_CALLS)
    m.pose_start()
    check(m.read32(RECORD + REC_POSE_CALLS) == pose_before + 1,
          "pose helper is untouched outside Continue")


def test_load_timeout():
    m = Machine()
    m.set_title_state(0x07)
    for _ in range(200):
        m.fade_busy()
        m.title_update()
        if m.title_state() == 0x11:
            break
    check(m.title_state() == 0x11, "auto splash boot reaches Main Menu before timeout test")
    m.write32(RECORD + REC_FADE_BUSY_VALUE, 1)
    m.write32(RECORD + REC_CONTINUE_MODE, 1)
    m.set_title_state(0x13, sub=1)
    m.title_update()
    check(m.title_state() == 0x1D, "load transition done in timeout test")
    check(m.fade_busy() == 0, "load fast mode active before timeout")
    for _ in range(1200):
        m.on_update()
    check(m.fade_busy() == 0, "load fast mode survives through grace frames")
    for _ in range(2):
        m.on_update()
    check(m.fade_busy() == 1, "load fast mode ends after grace frames")


def test_overlay():
    m = Machine()
    sym = m.sym
    check("splash_texture_id" in sym, "splash_texture_id symbol present")
    check(m.read32(RECORD + REC_RECT_CALLS) == 0, "no overlay drawn before first free render")
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_RECT_CALLS) == 1,
          "navy background rect drawn during startup black screen")
    check(m.read32(RECORD + REC_IMG_CALLS) == 0,
          "no image drawn before the NVN texture is registered")
    check(m.read32(RECORD + REC_RECT_ARGS + 4) == 0 and
          m.read32(RECORD + REC_RECT_ARGS + 8) == 0 and
          m.read32(RECORD + REC_RECT_ARGS + 12) == 0x44A00000 and
          m.read32(RECORD + REC_RECT_ARGS + 16) == 0x44340000,
          "overlay rect covers the full viewport (0,0)-(1280,720)")
    check(m.read32(RECORD + REC_RECT_ARGS + 20) == 0xFF5A1F0A,
          "fallback background color is opaque navy (#0A1F5A, ImGui ABGR)")
    # Simulate a successful NVN texture registration.
    m.write32(PLUGIN_BASE + sym["splash_texture_id"], 0x55667788)
    m.write32(PLUGIN_BASE + sym["splash_texture_id"] + 4, 0x11223344)
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_IMG_CALLS) == 1, "overlay image drawn once texture is registered")
    check(m.read32(RECORD + 0x190) == RECORD + 0x600, "AddImage uses the foreground draw list")
    check(m.read32(RECORD + 0x198) == 0 and m.read32(RECORD + 0x19c) == 0,
          "ImTextureRef _TexData is null (texture id used)")
    check(m.read32(RECORD + 0x1a0) == 0x55667788 and m.read32(RECORD + 0x1a4) == 0x11223344,
          "AddImage gets the registered 64-bit ImTextureID")
    check(m.read32(RECORD + 0x1a8) == 0 and m.read32(RECORD + 0x1ac) == 0 and
          m.read32(RECORD + 0x1b0) == 0x44A00000 and m.read32(RECORD + 0x1b4) == 0x44340000,
          "image drawn full-screen over the viewport")
    check(m.read32(RECORD + 0x1b8) == 0 and m.read32(RECORD + 0x1bc) == 0 and
          m.read32(RECORD + 0x1f0) == 0x3F800000 and m.read32(RECORD + 0x1f4) == 0x3F800000 and
          m.read32(RECORD + 0x1f8) == 0xFFFFFFFF,
          "image UVs are (0,0)-(1,1) and color is white")
    # After Main Menu is reached the overlay lingers briefly, then disappears.
    m2 = Machine()
    m2.set_title_state(0x0E)
    m2.title_update()  # 0x0e -> 0x0f -> injected Confirm -> 0x10
    m2.title_update()  # 0x10 -> 0x11
    check(m2.title_state() == 0x11, "boot skip reaches Main Menu in overlay timing test")
    m2.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m2.read32(RECORD + REC_RECT_CALLS) == 1,
          "overlay stays for the Main Menu transition frames (linger)")
    for _ in range(4):
        m2.on_update()
    m2.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m2.read32(RECORD + REC_RECT_CALLS) == 1,
          "overlay disappears after the linger frames; Main Menu is left uncovered")
    check(m2.read32(RECORD + REC_IMG_CALLS) == 0, "no image drawn after the splash ends")


def test_nvn_init():
    m = Machine()
    sym = m.sym
    names = [
        "nvnMemoryPoolBuilderSetDevice", "nvnMemoryPoolBuilderSetDefaults",
        "nvnMemoryPoolBuilderSetStorage", "nvnMemoryPoolInitialize",
        "nvnTextureBuilderSetDevice", "nvnTextureBuilderSetDefaults",
        "nvnTextureBuilderSetFlags", "nvnTextureBuilderSetTarget",
        "nvnTextureBuilderSetSize2D", "nvnTextureBuilderSetLevels",
        "nvnTextureBuilderSetFormat", "nvnTextureBuilderSetSamples",
        "nvnTextureBuilderSetStride", "nvnTextureBuilderSetStorage",
        "nvnTextureInitialize",
    ]
    table = {name: NVN_FN_BASE + 0x10 * i for i, name in enumerate(names)}
    calls = []
    for addr in [NVN_GETPROC] + list(table.values()):
        m.mu.mem_write(addr, asm("bx lr", addr))
    addr_to_name = {v: k for k, v in table.items()}

    def hook(uc, address, size, user):
        if address == NVN_GETPROC:
            name_ptr = uc.reg_read(UC_ARM_REG_R1)
            raw = bytes(uc.mem_read(name_ptr, 80))
            name = raw.split(b"\0", 1)[0].decode("latin1")
            uc.reg_write(UC_ARM_REG_R0, table.get(name, 0))
            calls.append(("getProc", name, 0, 0))
            return
        name = addr_to_name.get(address)
        if not name:
            return
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        r2 = uc.reg_read(UC_ARM_REG_R2)
        calls.append((name, r0, r1, r2))
        if name == "nvnMemoryPoolInitialize":
            uc.mem_write(r0, struct.pack("<Q", 0x1111))
            uc.reg_write(UC_ARM_REG_R0, 1)
        elif name == "nvnTextureInitialize":
            uc.mem_write(r0, struct.pack("<Q", 0x2222))
            uc.reg_write(UC_ARM_REG_R0, 1)
    m.mu.hook_add(UC_HOOK_CODE, hook, begin=NVN_GETPROC, end=NVN_FN_BASE + 0x200)
    m.call(PLUGIN_BASE + sym["forge_onNvnInit"], NVN_GETPROC, 0x50000000, 0x60000000)
    by_name = {c[0]: c for c in calls}
    for name in names:
        check(name in by_name, f"NVN calls {name}")
    pool_builder = PLUGIN_BASE + sym["splash_pool_builder"]
    tex_builder = PLUGIN_BASE + sym["splash_tex_builder"]
    pixels = PLUGIN_BASE + sym["splash_image_pixels"]
    check(by_name["nvnMemoryPoolBuilderSetStorage"][1] == pool_builder and
          by_name["nvnMemoryPoolBuilderSetStorage"][2] == pixels and
          by_name["nvnMemoryPoolBuilderSetStorage"][3] == 640 * 360 * 4,
          "NVN memory pool built over the embedded RGBA image (640x360x4 bytes)")
    check(by_name["nvnTextureBuilderSetFlags"][2] == 0x10,
          "NVN texture is linear/dynamic")
    check(by_name["nvnTextureBuilderSetSize2D"][2] == 640 and
          by_name["nvnTextureBuilderSetSize2D"][3] == 360,
          "NVN texture size is 640x360")
    check(by_name["nvnTextureBuilderSetFormat"][2] == 0x25, "NVN texture format is RGBA8")
    check(by_name["nvnTextureBuilderSetStride"][2] == 640 * 4, "NVN texture stride is 2560 bytes")
    check(by_name["nvnTextureBuilderSetStorage"][2] == PLUGIN_BASE + sym["splash_pool_handle"] and
          by_name["nvnTextureBuilderSetStorage"][3] == 0,
          "NVN texture storage is bound to the embedded image memory pool")
    check(m.read32(RECORD + REC_REG_CALLS) == 1, "forge_graphics_registerTexture called once")
    check(m.read32(RECORD + REC_REG_TEX) == PLUGIN_BASE + sym["splash_tex_handle"],
          "registerTexture gets the guest address of the NVNtexture object")
    check(m.read32(RECORD + REC_REG_VIEW) == 0, "registerTexture uses the default texture view")
    check(m.read32(PLUGIN_BASE + sym["splash_texture_id"]) == 0x55667788 and
          m.read32(PLUGIN_BASE + sym["splash_texture_id"] + 4) == 0x11223344,
          "registered ImTextureID stored for the overlay draw")
    check(m.read32(RECORD + REC_CARRIER_RECT) == 0 and
          m.read32(RECORD + REC_CARRIER_REG) == 0,
          "working direct registration never creates the ImGui carrier")


def test_fallback_overlay():
    m = Machine()
    sym = m.sym
    m.write32(RECORD + REC_REG_SUCCESS, 0)
    m.call(PLUGIN_BASE + sym["forge_onNvnInit"], 0, 0, 0)
    check(m.read32(RECORD + REC_CARRIER_RECT) == 0,
          "carrier is not created before the direct NVN path has failed")
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_RECT_CALLS) == 1,
          "fallback still paints the full-screen fallback rect")
    check(m.read32(RECORD + REC_CARRIER_RECT) == 1,
          "fallback creates one custom rect to obtain an ImGui texture")
    check(m.read32(RECORD + REC_CARRIER_ATLAS_ARG) == FAKE_ATLAS,
          "fallback operates on the newly created ImFontAtlas")
    check(m.read32(RECORD + REC_CARRIER_DESTROY) == 1,
          "carrier frees the atlas's original pixel buffer")
    check(m.read32(RECORD + REC_CARRIER_STATUS) == 1,
          "carrier pushes the changed ImTextureData fields once")
    check(m.read32(RECORD + REC_CARRIER_TEX) == FAKE_TEXDATA,
          "carrier changes the atlas texture's ImTextureData")
    check(m.read32(RECORD + REC_CARRIER_WIDTH) == 640 and
          m.read32(RECORD + REC_CARRIER_HEIGHT) == 360,
          "carrier texture is 640x360")
    check(m.read32(RECORD + REC_CARRIER_PIXELS) == ALLOC_BASE,
          "carrier texture pixels are an ImGui-allocator buffer")
    check(m.read32(RECORD + REC_CARRIER_ALLOC) == 1 and
          m.read32(RECORD + REC_CARRIER_ALLOC_SIZE) == 640 * 360 * 4,
          "carrier allocates its pixel buffer through igMemAlloc")
    pixels = bytes(m.mu.mem_read(PLUGIN_BASE + sym["splash_image_pixels"], 640 * 360 * 4))
    copied = bytes(m.mu.mem_read(ALLOC_BASE, 640 * 360 * 4))
    check(pixels == copied, "carrier copies the embedded RGBA image into that buffer")
    check(m.read32(RECORD + REC_CARRIER_FREE) == 0,
          "carrier does not free the pixel buffer while ImGui owns it")
    check(m.read32(RECORD + REC_CARRIER_STATUS_ARG) == 2,
          "carrier texture asks the backend for creation")
    check(m.read32(RECORD + REC_CARRIER_USE_COLORS) == 1,
          "carrier texture declares color pixels")
    check(m.read32(RECORD + REC_CARRIER_REG) == 1 and
          m.read32(RECORD + REC_CARRIER_REG_ATLAS) == FAKE_ATLAS,
          "carrier atlas is registered with ImGui")
    check(m.read32(RECORD + REC_IMG_CALLS) == 1,
          "fallback draws the carrier image through the overlay")
    check(m.read32(RECORD + 0x198) == FAKE_TEXDATA and
          m.read32(RECORD + 0x19c) == 0,
          "AddImage references the ImTextureData mirror in _TexData")
    check(m.read32(RECORD + 0x1a0) == 0 and m.read32(RECORD + 0x1a4) == 0,
          "AddImage leaves _TexID empty; backend resolves TexData->TexID")
    check(m.read32(RECORD + 0x1a8) == 0 and m.read32(RECORD + 0x1ac) == 0 and
          m.read32(RECORD + 0x1b0) == 0x44A00000 and m.read32(RECORD + 0x1b4) == 0x44340000,
          "carrier image is drawn full-screen")
    check(m.read32(RECORD + 0x1f0) == 0x3F800000 and m.read32(RECORD + 0x1f4) == 0x3F800000 and
          m.read32(RECORD + 0x1f8) == 0xFFFFFFFF,
          "carrier image UVs and color are correct")
    check(m.read32(RECORD + REC_RECT_ARGS + 20) == 0xFF5A1F0A,
          "fallback rect uses the corrected navy color")

    # Simulate the backend setting the uploaded texture's descriptor set.
    m.write32(FAKE_TEXDATA + 16, 0x89ABCDEF)
    m.write32(FAKE_TEXDATA + 20, 0x01234567)
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_CARRIER_RECT) == 1,
          "carrier atlas is created only once")
    check(m.read32(RECORD + REC_IMG_CALLS) == 2,
          "carrier image stays on the draw list on later frames")
    check(m.read32(RECORD + 0x198) == FAKE_TEXDATA,
          "later frames keep drawing the same registered texture data")


def test_fallback_readonly():
    m = Machine()
    sym = m.sym
    m.write32(RECORD + REC_REG_SUCCESS, 0)
    m.write32(RECORD + REC_CARRIER_READONLY, 1)
    m.call(PLUGIN_BASE + sym["forge_onNvnInit"], 0, 0, 0)
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_CARRIER_RECT) == 1,
          "read-only bridge still attempts the carrier once")
    check(m.read32(RECORD + REC_CARRIER_REG) == 0,
          "carrier is not registered when the bridge refuses its writes")
    check(m.read32(RECORD + REC_CARRIER_FREE) == 1 and
          m.read32(RECORD + REC_CARRIER_FREE_PTR) == ALLOC_BASE,
          "carrier frees its igMemAlloc buffer when the bridge refuses it")
    check(m.read32(RECORD + REC_IMG_CALLS) == 0,
          "unverified carrier image is not drawn")
    check(m.read32(RECORD + REC_RECT_CALLS) == 1,
          "navy fallback remains when the carrier is unusable")
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_CARRIER_RECT) == 1 and
          m.read32(RECORD + REC_IMG_CALLS) == 0,
          "failed carrier is not retried or drawn on later frames")


def main():
    check(ELF.is_file(), "built ELF exists")
    test_startup(0x07)
    test_startup(0x0E)
    test_overlay()
    test_nvn_init()
    test_fallback_overlay()
    test_fallback_readonly()
    m = Machine()
    # Full normal startup path with the mod's redirects.
    m.set_title_state(0x00)
    for _ in range(10):
        m.title_update()
        if m.title_state() == 0x11:
            break
    check(m.title_state() == 0x11, "normal boot path reaches Main Menu within a few updates")
    check(m.read32(SYSTEM + 0x6BFC) == 0, "player input mask unchanged by auto boot")
    check(m.read32(RECORD + REC_FADE_CALLS) == 0, "full boot bypassed fade queries")
    test_continue(m)
    test_load_timeout()
    print("ALL QUICK-START TESTS PASSED")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print("FAIL:", exc, file=sys.stderr)
        sys.exit(1)
