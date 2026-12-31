"""Offline ARM emulation test for the quick-start Forge plugin.

Runs the built ELF against recording forge_* stubs in Unicorn and checks:
- hook installation and target word validation
- CAPCOM startup logo 0x06 gets temporary Confirm and runs the original handler
- health notice 0x0e is skipped through the original helper's done sub-state
- opening CG 0x0f is NOT auto-skipped by default; the player's A passes through
- Forge Plugin UI "Skip opening movie": default OFF, ON skips 0x0f and continues
- title screen 0x10 is skipped programmatically (no key injected) via an interior branch hook
- inner branch detour reproduces the original tst/beq and can force the confirm path
- main-menu Continue (state 0x11 -> 0x13) is forced through a second interior branch hook
- save-slot probe through Forge fs: 0 saves -> Main Menu, 1 -> auto Continue/auto load,
  multiple -> auto Continue with the save-slot selection left to the player
- alternate startup notice 0x0b timer cleared plus temporary Confirm
- temporary Confirm injection only in states 0x06 / 0x0b, plus optional 0x0f
- one-shot boot skip ending at the Main Menu after the CG is skipped
- fade transitions completed through the original transition update (callbacks intact)
- fade-busy bypass during Continue save loading; real value during boot
- overlay only when Skip opening movie is ON; OFF does not scan, decode, cache,
  query NVN, upload or draw any startup image
- ON shows the splash during pre-opening startup, hidden from the CG onward
- external startup image: app:/splash arbitrary-name directory scan,
  PNG/JPEG/WebP decode, 640x360 center-cropped cover, fallback, direct NVN
  storage and ImGui carrier pixel copy
- Continue timer clearing, leaving Continue, and timeout cleanup
"""
import base64
import pathlib
import struct
import sys

from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_MODE_LITTLE_ENDIAN, UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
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
REC_TRANSITION_CALLS = 0x140
REC_TRANSITION_STATUS_SEEN = 0x144
REC_TRANSITION_CALLBACKS = 0x148
REC_TRANSITION_CALLBACK_ARG = 0x14C
REC_GUI3_CALLS = 0x260
REC_GUI3_ARG = 0x264
REC_SAVE_FLAGS = 0x270
REC_SAVE_OPEN_OK = 0x274
REC_SAVE_SIZE_OK = 0x278
REC_SAVE_READ_OK = 0x27C
REC_SAVE_OPENS = 0x280
REC_SAVE_READS = 0x284
REC_SAVE_MOUNT_OK = 0x288
REC_SAVE_MOUNTS = 0x28C
REC_SAVE_UNMOUNTS = 0x290
REC_SAVE_UI_CALLS = 0x294
REC_SAVE_UI_INPUT = 0x298
REC_SAVE_UI_SLOT = 0x29C
REC_SAVE_UI_PAGE = 0x2A0
REC_SAVE_UI_RETURN = 0x2A4
REC_CONTINUE_PROMPT_STATE = 0x2A8
REC_EXT_APP_OPENS = 0x380
REC_EXT_ACCEPT_INDEX = 0x384
REC_EXT_IMAGE_PRESENT = 0x388
REC_EXT_IMAGE_SIZE = 0x38C
REC_EXT_IMAGE_ADDR = 0x390
REC_OPTION_CLICK = 0x3A0
REC_OPTION_TOGGLE = 0x3A4
REC_OPTION_WRITES = 0x3A8
REC_OPTION_FLUSH = 0x3AC
REC_OPTION_FILE = 0x3B0
REC_OPTION_PRESENT = 0x3C0
REC_OPTION_SIZE = 0x3C4
# External-image tests use this scratch word for their bump allocator.  It was
# originally 0x3A0, which now belongs to the UI checkbox test toggle.
REC_EXT_BUMP = 0x3C8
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
FAKE_GUI_ARRAY = RECORD + 0x1C00
FAKE_GUI3 = RECORD + 0x1D00
ALLOC_BASE = 0x71000000
ALLOC_SIZE = 0x200000
EXTIMAGE_BASE = 0x72000000
EXTIMAGE_SIZE = 0x20000
SPLASH_CACHE_PATH = "sdmc:/quickstart_splash_cache_v2.bin"
SPLASH_CACHE_BYTES = 640 * 360 * 4

# Tiny 2x2 test images. PNG/lossless WebP are RGBA quadrants
# (red, green, blue, yellow alpha 128); JPEG is solid red.
TEST_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAFElEQVR4nGP4z8DwHwSZGME0QyMAP24Gf5yFloAAAAAASUVORK5CYII=")
TEST_WEBP_LOSSLESS = base64.b64decode(
    "UklGRjAAAABXRUJQVlA4TCMAAAAvAUAAEB8gEEjeHzqN+RcQFPk/moCg6LrlIk8Owg0YIvofAgA=")
TEST_WEBP_LOSSY = base64.b64decode(
    "UklGRkAAAABXRUJQVlA4IDQAAAAwAgCdASoCAAIAAMASJaACdLoB+AH4AARoAAD++iGX/3easNN39a3/9aOfron+tHP/WVgA")
TEST_JPG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAIBAQEBAQIBAQECAgICAgQDAgICAgUEBAMEBgUGBgYFBgYGBwkIBgcJBwYGCAsICQoKCgoKBggLDAsKDAkKCgr/2wBDAQICAgICAgUDAwUKBwYHCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgr/wAARCAACAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD4vooor+Uz/fw//9k=")

# 4x8 PNG: green top row, red middle six rows, blue bottom row.  Covering a
# 16:9 canvas uses the width and center-crops vertically, so the green/blue
# rows must disappear and all four canvas corners must be opaque red.
TEST_TALL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAICAYAAADeM14FAAAAFklEQVR42mNg+I8BGf4jY9oIoPH/AwDkhD/BmuxctwAAAABJRU5ErkJggg==")

# Keep test stubs beyond the plugin image. quick_external_splash_pixels is
# large and lives in BSS, so the old 0x180000 offset overlapped that buffer.
STUB_BASE = PLUGIN_BASE + 0x200000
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
STUB_TRANSITION_ORIG = STUB_BASE + 0x2100
STUB_TRANSITION_CALLBACK = STUB_BASE + 0x2200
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
STUB_BUMP_ALLOC = STUB_BASE + 0x2080
STUB_FS_OPEN = STUB_BASE + 0x0800
STUB_FS_SIZE = STUB_BASE + 0x0900
STUB_FS_READ = STUB_BASE + 0x0A00
# The read stub needs more than 0x100 bytes after the option-file branch.
STUB_FS_CLOSE = STUB_BASE + 0x2B00
STUB_FS_MOUNT = STUB_BASE + 0x0C00
STUB_FS_UNMOUNT = STUB_BASE + 0x0D00
STUB_FS_OPEN_DIR = STUB_BASE + 0x2500
STUB_FS_READ_DIR = STUB_BASE + 0x2600
STUB_FS_CLOSE_DIR = STUB_BASE + 0x2700
STUB_FS_MOUNT_SD = STUB_BASE + 0x2800
STUB_FS_CREATE = STUB_BASE + 0x2820
STUB_FS_OPEN_SD = STUB_BASE + 0x2840
# The recording write stub is larger than the other SDK stubs; keep it clear of
# the adjacent close/allocation slots.
STUB_FS_WRITE = STUB_BASE + 0x2A00
STUB_FS_CLOSE_SD = STUB_BASE + 0x2880
STUB_UI = STUB_BASE + 0x2900
STUB_CHECKBOX = STUB_BASE + 0x2940
STUB_SAVE_UI_ORIG = STUB_BASE + 0x0E00
NVN_STUB_BASE = STUB_BASE + 0x3000
NVN_GETPROC = NVN_STUB_BASE + 0x00
NVN_FN_BASE = NVN_STUB_BASE + 0x10

TITLE_TARGET = MAIN_BASE + 0x67B544
TITLE_BRANCH_TARGET = MAIN_BASE + 0x67BBEC
TITLE_CONFIRM_PATH = MAIN_BASE + 0x67BBF4
TITLE_NO_CONFIRM_PATH = MAIN_BASE + 0x67D384
TITLE_CONTINUE_BRANCH_TARGET = MAIN_BASE + 0x67D44C
TITLE_CONTINUE_CONFIRM_PATH = MAIN_BASE + 0x67D454
TITLE_CONTINUE_NO_CONFIRM_PATH = MAIN_BASE + 0x67D7FC
TITLE_SAVE_UI_TARGET = MAIN_BASE + 0x681F50
CHARSELECT_BRANCH_TARGET = MAIN_BASE + 0x3E2A4C
CHARSELECT_CONFIRM_PATH = MAIN_BASE + 0x3E2A54
CHARSELECT_NO_CONFIRM_PATH = MAIN_BASE + 0x3E2C18
UI_MANAGER_SLOT = MAIN_BASE + 0x1838BD8
FAKE_UI_GLOBAL = RECORD + 0x3000
FAKE_UI_MANAGER = RECORD + 0x3040
FAKE_UI_BASE = RECORD + 0x3200
FAKE_UI_LIST = RECORD + 0x3300
FAKE_UI_DIALOG = RECORD + 0x3400
FAKE_DIALOG_VTABLE = MAIN_BASE + 0x1778E54
FADE_TARGET = MAIN_BASE + 0x3F85FC
POSE_TARGET = MAIN_BASE + 0x6877E4
WAIT_TARGET = MAIN_BASE + 0x950BCC
SOUND_TARGET = MAIN_BASE + 0x4DF270
SOUND_FINISH_ADDR = MAIN_BASE + 0x4DD588
FADE_IN_TARGET = MAIN_BASE + 0x3F8534
FADE_OUT_TARGET = MAIN_BASE + 0x3F856C
TRANSITION_TARGET = MAIN_BASE + 0x539578
GUI3_TARGET = MAIN_BASE + 0x6B8094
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
        m.mem_map(PLUGIN_BASE, 0x300000)
        m.mem_map(MAIN_BASE, MAIN_SIZE)
        m.mem_map(TITLE, 0x10000)
        m.mem_map(SYSTEM, 0x10000)
        m.mem_map(SOUND, 0x10000)
        m.mem_map(STACK, 0x20000)
        m.mem_map(RECORD, 0x4000)
        m.mem_map(ALLOC_BASE, ALLOC_SIZE)
        m.mem_map(EXTIMAGE_BASE, EXTIMAGE_SIZE)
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
        self.write32(TITLE_BRANCH_TARGET, 0xE1150006)      # tst r5, r6
        self.write32(TITLE_BRANCH_TARGET + 4, 0x0A0005E3)  # beq 0x87d384
        self.write32(TITLE_CONTINUE_BRANCH_TARGET, 0xE3500001)      # cmp r0, #1
        self.write32(TITLE_CONTINUE_BRANCH_TARGET + 4, 0x1A0000E9)  # bne 0x87d7fc
        self.write32(TITLE_SAVE_UI_TARGET, 0xE92D41F0)      # push {r4-r8, lr}
        self.write32(TITLE_SAVE_UI_TARGET + 4, 0xE24DD008)  # sub sp, sp, #8
        self.write32(CHARSELECT_BRANCH_TARGET, 0xE3150A02)      # tst r5, #0x2000
        self.write32(CHARSELECT_BRANCH_TARGET + 4, 0x0A000070)  # beq 0x5e2c18
        # Fake UI-manager chain ending in the cUIOWindowDialog object.
        self.write32(UI_MANAGER_SLOT, FAKE_UI_GLOBAL)
        self.write32(FAKE_UI_GLOBAL, FAKE_UI_MANAGER)
        self.write32(FAKE_UI_MANAGER + 0x148, FAKE_UI_BASE)
        self.write32(FAKE_UI_BASE + 0x34, FAKE_UI_LIST)
        self.write32(FAKE_UI_LIST + 8 * 4, FAKE_UI_DIALOG)
        self.write32(FAKE_UI_DIALOG, FAKE_DIALOG_VTABLE)
        self.write32(FAKE_UI_DIALOG + 0x4C, 0)
        self.write32(FAKE_UI_DIALOG + 0x50, 0)
        self.write32(FAKE_UI_DIALOG + 0x54, 0)
        self.write32(FAKE_UI_DIALOG + 0x58, 0)
        self.write32(FAKE_UI_DIALOG + 0x6C, 0)
        self.write32(FADE_TARGET, 0xE5900054)
        self.write32(FADE_TARGET + 4, 0xE3500000)
        self.write32(TRANSITION_TARGET, 0xE92D4830)
        self.write32(TRANSITION_TARGET + 4, 0xE1A04000)
        self.write32(GUI3_TARGET, 0xE92D4010)
        self.write32(GUI3_TARGET + 4, 0xE1A04000)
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
        self.write32(RECORD + REC_SAVE_FLAGS, 0)       # no saves by default
        self.write32(RECORD + REC_SAVE_OPEN_OK, 1)
        self.write32(RECORD + REC_SAVE_SIZE_OK, 1)
        self.write32(RECORD + REC_SAVE_READ_OK, 1)
        self.write32(RECORD + REC_SAVE_MOUNT_OK, 1)
        self.write32(RECORD + REC_SAVE_UI_RETURN, 0)
        self.write32(RECORD + REC_CONTINUE_PROMPT_STATE, 0)
        self.write32(RECORD + REC_EXT_APP_OPENS, 0)
        self.write32(RECORD + REC_EXT_ACCEPT_INDEX, 0)
        self.write32(RECORD + REC_EXT_IMAGE_PRESENT, 0)
        self.write32(RECORD + REC_EXT_IMAGE_SIZE, 0)
        self.write32(RECORD + REC_EXT_IMAGE_ADDR, EXTIMAGE_BASE)
        self.write32(RECORD + REC_OPTION_CLICK, 0)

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
            f"movw r2, {lo16(TRANSITION_TARGET)}\n"
            f"movt r2, {hi16(TRANSITION_TARGET)}\n"
            "cmp r5, r2\n"
            f"movw r1, {lo16(STUB_TRANSITION_ORIG)}\n"
            f"movt r1, {hi16(STUB_TRANSITION_ORIG)}\n"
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
            f"movw r2, {lo16(TITLE_SAVE_UI_TARGET)}\n"
            f"movt r2, {hi16(TITLE_SAVE_UI_TARGET)}\n"
            "cmp r5, r2\n"
            f"movw r1, {lo16(STUB_SAVE_UI_ORIG)}\n"
            f"movt r1, {hi16(STUB_SAVE_UI_ORIG)}\n"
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

        # Fake Forge fs APIs for the save-probe. The game's system save is
        # 5,159,100 bytes; bytes 0x28..0x2A are the slot-in-use flags. The test
        # config word at RECORD+REC_SAVE_FLAGS supplies those four bytes.
        m.mem_write(STUB_FS_OPEN, asm(
            "push {r4, r5, lr}\n"
            "mov r4, r2\n"
            # External startup images are opened from app:/ (the mod's RomFS
            # layer). No test image is configured by default, so fail these
            # opens without counting them as save-probe opens.
            "ldr r1, [r0]\n"
            "movw r3, #0x7061\n"
            "movt r3, #0x3a70\n"
            "cmp r1, r3\n"
            "beq fs_open_app_path\n"
            # App-private option files use sdmc:.  They are not savedata and
            # must never be counted as save-probe opens.
            "movw r3, #0x6473\n"
            "movt r3, #0x636d\n"
            "cmp r1, r3\n"
            "beq fs_open_sdmc_path\n"
            f"movw r5, {lo16(RECORD + REC_SAVE_OPENS)}\n"
            f"movt r5, {hi16(RECORD + REC_SAVE_OPENS)}\n"
            "ldr r0, [r5]\n"
            "add r0, r0, #1\n"
            "str r0, [r5]\n"
            f"movw r0, {lo16(RECORD + REC_SAVE_OPEN_OK)}\n"
            f"movt r0, {hi16(RECORD + REC_SAVE_OPEN_OK)}\n"
            "ldr r0, [r0]\n"
            "cmp r0, #0\n"
            "beq fs_open_fail\n"
            "mov r0, #0x5a\n"
            "str r0, [r4]\n"
            "mov r0, #1\n"
            "pop {r4, r5, pc}\n"
            "fs_open_fail:\n"
            "mov r0, #0\n"
            "pop {r4, r5, pc}\n"
            "fs_open_app_fail:\n"
            "mov r0, #0\n"
            "pop {r4, r5, pc}\n"
            "fs_open_app_path:\n"
            f"movw r5, {lo16(RECORD + REC_EXT_APP_OPENS)}\n"
            f"movt r5, {hi16(RECORD + REC_EXT_APP_OPENS)}\n"
            "ldr r1, [r5]\n"
            "add r1, r1, #1\n"
            "str r1, [r5]\n"
            f"movw r3, {lo16(RECORD + REC_EXT_ACCEPT_INDEX)}\n"
            f"movt r3, {hi16(RECORD + REC_EXT_ACCEPT_INDEX)}\n"
            "ldr r3, [r3]\n"
            "cmp r1, r3\n"
            "bne fs_open_app_fail\n"
            f"movw r3, {lo16(RECORD + REC_EXT_IMAGE_PRESENT)}\n"
            f"movt r3, {hi16(RECORD + REC_EXT_IMAGE_PRESENT)}\n"
            "ldr r3, [r3]\n"
            "cmp r3, #0\n"
            "beq fs_open_app_fail\n"
            "mov r0, #0x5b\n"
            "str r0, [r4]\n"
            "mov r0, #1\n"
            "pop {r4, r5, pc}\n"
            "fs_open_sdmc_path:\n"
            f"movw r3, {lo16(RECORD + REC_OPTION_PRESENT)}\n"
            f"movt r3, {hi16(RECORD + REC_OPTION_PRESENT)}\n"
            "ldr r3, [r3]\n"
            "cmp r3, #0\n"
            "beq fs_open_app_fail\n"
            "mov r0, #0x5c\n"
            "str r0, [r4]\n"
            "mov r0, #1\n"
            "pop {r4, r5, pc}", STUB_FS_OPEN))

        m.mem_write(STUB_FS_SIZE, asm(
            "push {r4, lr}\n"
            "mov r4, r1\n"
            "cmp r0, #0x5b\n"
            "beq fs_size_ext\n"
            "cmp r0, #0x5c\n"
            "beq fs_size_option\n"
            f"movw r0, {lo16(RECORD + REC_SAVE_SIZE_OK)}\n"
            f"movt r0, {hi16(RECORD + REC_SAVE_SIZE_OK)}\n"
            "ldr r0, [r0]\n"
            "cmp r0, #0\n"
            "beq fs_size_fail\n"
            f"movw r0, {lo16(5159100)}\n"
            f"movt r0, {hi16(5159100)}\n"
            "str r0, [r4]\n"
            "mov r0, #0\n"
            "str r0, [r4, #4]\n"
            "mov r0, #1\n"
            "pop {r4, pc}\n"
            "fs_size_fail:\n"
            "mov r0, #0\n"
            "pop {r4, pc}\n"
            "fs_size_ext:\n"
            f"movw r0, {lo16(RECORD + REC_EXT_IMAGE_SIZE)}\n"
            f"movt r0, {hi16(RECORD + REC_EXT_IMAGE_SIZE)}\n"
            "ldr r0, [r0]\n"
            "str r0, [r4]\n"
            "mov r0, #0\n"
            "str r0, [r4, #4]\n"
            "mov r0, #1\n"
            "pop {r4, pc}\n"
            "fs_size_option:\n"
            f"movw r0, {lo16(RECORD + REC_OPTION_SIZE)}\n"
            f"movt r0, {hi16(RECORD + REC_OPTION_SIZE)}\n"
            "ldr r0, [r0]\n"
            "str r0, [r4]\n"
            "mov r0, #0\n"
            "str r0, [r4, #4]\n"
            "mov r0, #1\n"
            "pop {r4, pc}", STUB_FS_SIZE))

        m.mem_write(STUB_FS_READ, asm(
            "push {r4, r5, r6, lr}\n"
            "ldr r4, [sp, #16]\n"  # buffer (STK0 at the call)
            "cmp r0, #0x5b\n"
            "beq fs_read_ext\n"
            "cmp r0, #0x5c\n"
            "beq fs_read_option\n"
            f"movw r0, {lo16(RECORD + REC_SAVE_READ_OK)}\n"
            f"movt r0, {hi16(RECORD + REC_SAVE_READ_OK)}\n"
            "ldr r0, [r0]\n"
            "cmp r0, #0\n"
            "beq fs_read_fail\n"
            f"movw r6, {lo16(RECORD + REC_SAVE_READS)}\n"
            f"movt r6, {hi16(RECORD + REC_SAVE_READS)}\n"
            "ldr r0, [r6]\n"
            "add r0, r0, #1\n"
            "str r0, [r6]\n"
            "mov r6, #0\n"
            "str r6, [r4, #0]\n"
            "str r6, [r4, #4]\n"
            "str r6, [r4, #8]\n"
            "str r6, [r4, #12]\n"
            "str r6, [r4, #16]\n"
            "str r6, [r4, #20]\n"
            "str r6, [r4, #24]\n"
            "str r6, [r4, #28]\n"
            "str r6, [r4, #32]\n"
            "str r6, [r4, #36]\n"
            "str r6, [r4, #40]\n"
            f"movw r5, {lo16(RECORD + REC_SAVE_FLAGS)}\n"
            f"movt r5, {hi16(RECORD + REC_SAVE_FLAGS)}\n"
            "ldr r5, [r5]\n"
            "str r5, [r4, #40]\n"  # flags at 0x28..0x2A, last-played at 0x2B
            "mov r0, #1\n"
            "pop {r4, r5, r6, pc}\n"
            "fs_read_fail:\n"
            "mov r0, #0\n"
            "pop {r4, r5, r6, pc}\n"
            "fs_read_ext:\n"
            f"movw r0, {lo16(RECORD + REC_EXT_IMAGE_ADDR)}\n"
            f"movt r0, {hi16(RECORD + REC_EXT_IMAGE_ADDR)}\n"
            "ldr r0, [r0]\n"
            f"movw r2, {lo16(RECORD + REC_EXT_IMAGE_SIZE)}\n"
            f"movt r2, {hi16(RECORD + REC_EXT_IMAGE_SIZE)}\n"
            "ldr r2, [r2]\n"
            "mov r3, #0\n"
            "fs_read_ext_loop:\n"
            "cmp r3, r2\n"
            "bhs fs_read_ext_done\n"
            "ldrb r1, [r0, r3]\n"
            "strb r1, [r4, r3]\n"
            "add r3, r3, #1\n"
            "b fs_read_ext_loop\n"
            "fs_read_ext_done:\n"
            "mov r0, #1\n"
            "pop {r4, r5, r6, pc}\n"
            "fs_read_option:\n"
            f"movw r5, {lo16(RECORD + REC_OPTION_FILE)}\n"
            f"movt r5, {hi16(RECORD + REC_OPTION_FILE)}\n"
            f"movw r6, {lo16(RECORD + REC_OPTION_SIZE)}\n"
            f"movt r6, {hi16(RECORD + REC_OPTION_SIZE)}\n"
            "ldr r6, [r6]\n"
            "mov r1, #0\n"
            "fs_read_option_loop:\n"
            "cmp r1, r6\n"
            "bhs fs_read_option_done\n"
            "ldrb r2, [r5, r1]\n"
            "strb r2, [r4, r1]\n"
            "add r1, r1, #1\n"
            "b fs_read_option_loop\n"
            "fs_read_option_done:\n"
            "mov r0, #1\n"
            "pop {r4, r5, r6, pc}", STUB_FS_READ))

        m.mem_write(STUB_FS_CLOSE, asm("bx lr", STUB_FS_CLOSE))
        # External-splash directory stubs fail by default (no test image
        # folder configured).  The external-splash tests install Python hooks
        # that emulate a successful app:/splash listing.
        m.mem_write(STUB_FS_OPEN_DIR, asm("mov r0, #1\nbx lr", STUB_FS_OPEN_DIR))
        m.mem_write(STUB_FS_READ_DIR, asm("mov r0, #1\nbx lr", STUB_FS_READ_DIR))
        m.mem_write(STUB_FS_CLOSE_DIR, asm("mov r0, #0\nbx lr", STUB_FS_CLOSE_DIR))
        # App-private option storage stubs.  sdmc is not the game save area;
        # these always succeed and record the exact 16-byte option file.
        m.mem_write(STUB_FS_MOUNT_SD, asm("mov r0, #0\nbx lr", STUB_FS_MOUNT_SD))
        m.mem_write(STUB_FS_CREATE, asm("mov r0, #0\nbx lr", STUB_FS_CREATE))
        m.mem_write(STUB_FS_OPEN_SD, asm(
            "mov r1, #0x61\n"
            "str r1, [r0]\n"
            "mov r0, #0\n"
            "bx lr", STUB_FS_OPEN_SD))
        m.mem_write(STUB_FS_WRITE, asm(
            "push {r4, r5, r6, lr}\n"
            # AAPCS: handle r0; s64 offset aligns to r2:r3; then buffer,
            # size and option pointer are stack arguments.
            "ldr r4, [sp, #16]\n"  # option data buffer
            "ldr r5, [sp, #20]\n"  # u32 size
            f"movw r6, {lo16(RECORD + REC_OPTION_FILE)}\n"
            f"movt r6, {hi16(RECORD + REC_OPTION_FILE)}\n"
            "mov r1, #0\n"
            "opt_write_loop:\n"
            "cmp r1, r5\n"
            "bhs opt_write_done\n"
            "ldrb r2, [r4, r1]\n"
            "strb r2, [r6, r1]\n"
            "add r1, r1, #1\n"
            "b opt_write_loop\n"
            "opt_write_done:\n"
            f"movw r1, {lo16(RECORD + REC_OPTION_WRITES)}\n"
            f"movt r1, {hi16(RECORD + REC_OPTION_WRITES)}\n"
            "ldr r2, [r1]\n"
            "add r2, r2, #1\n"
            "str r2, [r1]\n"
            "ldr r2, [sp, #24]\n"  # const WriteOption*
            "ldr r2, [r2]\n"
            f"movw r1, {lo16(RECORD + REC_OPTION_FLUSH)}\n"
            f"movt r1, {hi16(RECORD + REC_OPTION_FLUSH)}\n"
            "str r2, [r1]\n"
            "mov r0, #0\n"
            "pop {r4, r5, r6, pc}", STUB_FS_WRITE))
        m.mem_write(STUB_FS_CLOSE_SD, asm("mov r0, #0\nbx lr", STUB_FS_CLOSE_SD))
        # Forge Plugin UI text/checkbox stubs: do not draw, checkbox unchecked.
        m.mem_write(STUB_UI, asm("mov r0, #0\nbx lr", STUB_UI))
        m.mem_write(STUB_CHECKBOX, asm(
            "push {r4, lr}\n"
            "mov r4, r1\n"  # bool *value
            f"movw r3, {lo16(RECORD + REC_OPTION_TOGGLE)}\n"
            f"movt r3, {hi16(RECORD + REC_OPTION_TOGGLE)}\n"
            "ldr r2, [r3]\n"
            "strb r2, [r4]\n"
            f"movw r3, {lo16(RECORD + REC_OPTION_CLICK)}\n"
            f"movt r3, {hi16(RECORD + REC_OPTION_CLICK)}\n"
            "ldr r0, [r3]\n"
            "pop {r4, pc}", STUB_CHECKBOX))

        # Forge requires a save mount around any savedata:/ access. Record both
        # calls so tests can check that every probe pairs them and that a failed
        # mount never reaches openFile (which would abort with NotMounted).
        m.mem_write(STUB_FS_MOUNT, asm(
            "push {r4, lr}\n"
            f"movw r4, {lo16(RECORD + REC_SAVE_MOUNTS)}\n"
            f"movt r4, {hi16(RECORD + REC_SAVE_MOUNTS)}\n"
            "ldr r0, [r4]\n"
            "add r0, r0, #1\n"
            "str r0, [r4]\n"
            f"movw r0, {lo16(RECORD + REC_SAVE_MOUNT_OK)}\n"
            f"movt r0, {hi16(RECORD + REC_SAVE_MOUNT_OK)}\n"
            "ldr r0, [r0]\n"
            "pop {r4, pc}", STUB_FS_MOUNT))

        m.mem_write(STUB_FS_UNMOUNT, asm(
            "push {r4, lr}\n"
            f"movw r4, {lo16(RECORD + REC_SAVE_UNMOUNTS)}\n"
            f"movt r4, {hi16(RECORD + REC_SAVE_UNMOUNTS)}\n"
            "ldr r0, [r4]\n"
            "add r0, r0, #1\n"
            "str r0, [r4]\n"
            "mov r0, #0\n"
            "pop {r4, pc}", STUB_FS_UNMOUNT))

        # Fake save-slot selection UI. Records the input mask and the slot
        # field the plugin wrote, then returns a test-configured status.
        m.mem_write(STUB_SAVE_UI_ORIG, asm(
            "push {r4, r5, r6, lr}\n"
            "mov r4, r0\n"
            f"movw r5, {lo16(RECORD)}\n"
            f"movt r5, {hi16(RECORD)}\n"
            "ldr r0, [r5, #0x294]\n"
            "add r0, r0, #1\n"
            "str r0, [r5, #0x294]\n"
            f"movw r0, {lo16(SYSTEM + 0x6BFC)}\n"
            f"movt r0, {hi16(SYSTEM + 0x6BFC)}\n"
            "ldr r0, [r0]\n"
            "str r0, [r5, #0x298]\n"
            "ldrb r0, [r4, #0x679]\n"
            "str r0, [r5, #0x29c]\n"
            "ldrb r0, [r4, #0x67c]\n"
            "str r0, [r5, #0x2a0]\n"
            "ldr r0, [r5, #0x2a4]\n"
            "pop {r4, r5, r6, pc}", STUB_SAVE_UI_ORIG))

        title_force_addr = PLUGIN_BASE + self.sym["title_force_confirm_path"]
        title_continue_force_addr = PLUGIN_BASE + self.sym["title_force_continue_path"]
        charselect_force_addr = PLUGIN_BASE + self.sym["charselect_force_confirm"]
        charselect_installed_addr = PLUGIN_BASE + self.sym["charselect_branch_installed"]

        # Minimal game-title state machine: transitions driven by state and the
        # system's action mask. It records what the original update observed.
        m.mem_write(STUB_TITLE_ORIG, asm(
            "push {r4, r5, r6, r7, r8, lr}\n"
            "mov r4, r0\n"
            f"movw r5, {lo16(RECORD)}\n"
            f"movt r5, {hi16(RECORD)}\n"
            "ldr r0, [r5, #0x104]\n"
            "add r0, r0, #1\n"
            "str r0, [r5, #0x104]\n"
            "ldr r7, [r4, #4]\n"
            "str r7, [r5, #0x108]\n"
            f"movw r6, {lo16(SYSTEM + 0x6BFC)}\n"
            f"movt r6, {hi16(SYSTEM + 0x6BFC)}\n"
            "ldr r6, [r6]\n"
            "str r6, [r5, #0x10c]\n"
            "ldr r0, [r4, #0x68]\n"
            "str r0, [r5, #0x110]\n"
            "uxth r8, r7\n"
            "and r0, r7, #0xff\n"
            "cmp r0, #0\n"
            "moveq r8, #2\n"
            "beq title_store\n"
            "cmp r0, #2\n"
            "moveq r8, #3\n"
            "beq title_store\n"
            "cmp r0, #3\n"
            "moveq r8, #7\n"
            "beq title_store\n"
            "cmp r0, #7\n"
            "moveq r8, #0x0e\n"
            "beq title_store\n"
            "cmp r0, #6\n"
            "bne title_check0b\n"
            # State 0x06: CAPCOM startup logo gate. Leaves only with Confirm.
            "tst r6, #0x2000\n"
            "moveq r8, #6\n"
            "movne r8, #7\n"
            "b title_store\n"
            "title_check0b:\n"
            "cmp r0, #0x0b\n"
            "bne title_check0e\n"
            # State 0x0b: startup notice. Leaves only with Confirm held and
            # the title timer at or below zero.
            "tst r6, #0x2000\n"
            "moveq r8, #0x0b\n"
            "beq title_store\n"
            "ldr r0, [r4, #0x68]\n"
            "cmp r0, #0\n"
            "movw r8, #0x0b\n"
            "movweq r8, #0x0e\n"
            "b title_store\n"
            "title_check0e:\n"
            "cmp r0, #0x0e\n"
            "bne title_check0f\n"
            # Simulate the title/helper fade-busy query. While boot skip is
            # armed this must reach the original (transitions are accelerated
            # through the original completion path instead of being bypassed).
            "mov r0, r4\n"
            f"movw r12, {lo16(PLUGIN_BASE + self.sym['fade_busy_detour'])}\n"
            f"movt r12, {hi16(PLUGIN_BASE + self.sym['fade_busy_detour'])}\n"
            "blx r12\n"
            # State 0x0e: simulated helper 0x87ED84 sub-state progression.
            # The mod under test is what clears the health timer / skips on A.
            "lsr r3, r7, #8\n"
            "and r3, r3, #0xff\n"
            "cmp r3, #0\n"
            "movw r8, #0x030e\n"
            "beq title_store\n"
            "cmp r3, #2\n"
            "movw r8, #0x030e\n"
            "beq title_store\n"
            "cmp r3, #4\n"
            "movw r8, #0x070e\n"
            "beq title_store\n"
            "cmp r3, #3\n"
            "bne title_opening_check7\n"
            "tst r6, #0x2000\n"
            "movwne r8, #0x080e\n"
            "bne title_store\n"
            "ldr r0, [r4, #0x68]\n"
            "cmp r0, #0\n"
            "movw r8, #0x030e\n"
            "movweq r8, #0x070e\n"
            "b title_store\n"
            "title_opening_check7:\n"
            "cmp r3, #7\n"
            "bne title_opening_check8\n"
            # Substate 7 waits for A (handled by the original helper at the
            # game's real rate) or for the movie timer to expire.
            "tst r6, #0x2000\n"
            "movwne r8, #0x080e\n"
            "bne title_store\n"
            "ldr r0, [r4, #0x68]\n"
            "cmp r0, #0\n"
            "movw r8, #0x070e\n"
            "movweq r8, #0x080e\n"
            "b title_store\n"
            "title_opening_check8:\n"
            "cmp r3, #8\n"
            "moveq r8, #0x0f\n"
            "beq title_store\n"
            "b title_store\n"
            "title_check0f:\n"
            "cmp r0, #0x0f\n"
            "bne title_check10\n"
            "tst r6, #0x2000\n"
            "moveq r8, #0x0f\n"
            "movne r8, #0x10\n"
            "b title_store\n"
            "title_check10:\n"
            "cmp r0, #0x10\n"
            "bne title_check11\n"
            # State 0x10: the real plugin forces the title handler's inner
            # confirm branch through an interior hook. Reproduce that flag here
            # without putting Confirm into the input mask.
            f"movw r1, {lo16(title_force_addr)}\n"
            f"movt r1, {hi16(title_force_addr)}\n"
            "ldr r1, [r1]\n"
            "cmp r1, #0\n"
            "movne r8, #0x11\n"
            "bne title_store\n"
            "tst r6, #0x2000\n"
            "moveq r8, #0x10\n"
            "movne r8, #0x11\n"
            "b title_store\n"
            "title_check11:\n"
            "cmp r0, #0x11\n"
            "bne title_check13\n"
            # State 0x11: the real plugin's second interior hook selects
            # Continue (index 1) and forces the original confirm path when this
            # flag is set. Reproduce the state transition here.
            f"movw r1, {lo16(title_continue_force_addr)}\n"
            f"movt r1, {hi16(title_continue_force_addr)}\n"
            "ldr r1, [r1]\n"
            "cmp r1, #0\n"
            "movne r8, #0x13\n"
            "bne title_store\n"
            "tst r6, #0x2000\n"
            "moveq r8, #0x11\n"
            "movne r8, #0x13\n"
            "b title_store\n"
            "title_check13:\n"
            "cmp r0, #0x13\n"
            "bne title_store\n"
            "mov r0, r7\n"
            "lsr r0, r0, #8\n"
            "and r0, r0, #0xff\n"
            "cmp r0, #1\n"
            "bne title_check13_other\n"
            # Continue helper sub-state 1 is the Character Select list.
            # v1.25 (charselect branch hook installed): the plugin forces the
            # UI's own confirm branch and directly answers the modal with YES.
            # No input bit is involved.
            f"movw r0, {lo16(charselect_installed_addr)}\n"
            f"movt r0, {hi16(charselect_installed_addr)}\n"
            "ldrb r0, [r0]\n"
            "cmp r0, #0\n"
            "beq title_prompt_fallback\n"
            "ldr r1, [r5, #0x2a8]\n"
            "cmp r1, #0\n"
            "bne title_prompt_prog_wait\n"
            # No prompt yet: only the plugin's force flag opens it.
            f"movw r0, {lo16(charselect_force_addr)}\n"
            f"movt r0, {hi16(charselect_force_addr)}\n"
            "ldr r0, [r0]\n"
            "cmp r0, #0\n"
            "movw r8, #0x0113\n"
            "beq title_store\n"
            "mov r2, #1\n"
            "str r2, [r5, #0x2a8]\n"
            f"movw r0, {lo16(FAKE_UI_DIALOG)}\n"
            f"movt r0, {hi16(FAKE_UI_DIALOG)}\n"
            "mov r2, #2\n"
            "str r2, [r0, #0x4c]\n"
            "mov r2, #1\n"
            "str r2, [r0, #0x50]\n"
            "mov r2, #0\n"
            "str r2, [r0, #0x54]\n"
            "movw r8, #0x0113\n"
            "b title_store\n"
            "title_prompt_prog_wait:\n"
            "cmp r1, #1\n"
            "bne title_prompt_prog_other\n"
            f"movw r0, {lo16(FAKE_UI_DIALOG)}\n"
            f"movt r0, {hi16(FAKE_UI_DIALOG)}\n"
            "ldr r2, [r0, #0x4c]\n"
            "cmp r2, #3\n"
            "bne title_prompt_prog_stay\n"
            "ldr r2, [r0, #0x54]\n"
            "cmp r2, #1\n"
            "bne title_prompt_prog_stay\n"
            "movw r8, #0x0313\n"
            "mov r2, #0\n"
            "str r2, [r5, #0x2a8]\n"
            "b title_store\n"
            "title_prompt_prog_stay:\n"
            "movw r8, #0x0113\n"
            "b title_store\n"
            "title_prompt_prog_other:\n"
            "movw r8, #0x0113\n"
            "b title_store\n"
            # Hook unavailable: preserve the v1.24 pulse model.
            "title_prompt_fallback:\n"
            # Continue helper sub-state 1 is the Character Select list. A
            # Confirm opens the "select this character?" prompt, which needs
            # A to be released and pressed again before it accepts yes.
            "ldr r1, [r5, #0x2a8]\n"
            "cmp r1, #0\n"
            "bne title_prompt_wait\n"
            "tst r6, #0x2000\n"
            "movw r8, #0x0113\n"
            "beq title_store\n"
            "mov r2, #1\n"
            "str r2, [r5, #0x2a8]\n"
            "b title_store\n"
            "title_prompt_wait:\n"
            "cmp r1, #1\n"
            "bne title_prompt_ready\n"
            "tst r6, #0x2000\n"
            "bne title_prompt_held\n"
            "mov r2, #2\n"
            "str r2, [r5, #0x2a8]\n"
            "title_prompt_held:\n"
            "movw r8, #0x0113\n"
            "b title_store\n"
            "title_prompt_ready:\n"
            "tst r6, #0x2000\n"
            "movw r8, #0x0113\n"
            "beq title_store\n"
            "movw r8, #0x0313\n"
            "mov r2, #0\n"
            "str r2, [r5, #0x2a8]\n"
            "b title_store\n"
            "title_check13_other:\n"
            "cmp r0, #3\n"
            "bne title_check13_modes\n"
            # After the prompt is accepted, sub-state 3 waits for the player
            # to be ready and then continues into sub-state 4.
            "movw r8, #0x0413\n"
            "b title_store\n"
            "title_check13_modes:\n"
            "ldr r0, [r5, #0x118]\n"
            "cmp r0, #1\n"
            "moveq r8, #0x1d\n"
            "beq title_store\n"
            "cmp r0, #2\n"
            "moveq r8, #0x11\n"
            "beq title_store\n"
            "title_store:\n"
            "ldr r0, [r4, #4]\n"
            "bic r0, r0, #0xff00\n"
            "bic r0, r0, #0xff\n"
            "orr r0, r0, r8\n"
            "str r0, [r4, #4]\n"
            "mov r0, #0x55\n"
            "pop {r4, r5, r6, r7, r8, pc}", STUB_TITLE_ORIG))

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

        # The real transition update (0x739578) interpolates unless status has
        # bit 4 (reached target); its completion branch (0x739660) then sets
        # current=target and calls the vtable+0x40 callback when +0x61 is set.
        m.mem_write(STUB_TRANSITION_ORIG, asm(
            "push {r4, r5, r6, lr}\n"
            "mov r4, r0\n"
            f"movw r5, {lo16(RECORD)}\n"
            f"movt r5, {hi16(RECORD)}\n"
            "ldr r0, [r5, #0x140]\n"
            "add r0, r0, #1\n"
            "str r0, [r5, #0x140]\n"
            "ldrb r0, [r4, #0x60]\n"
            "str r0, [r5, #0x144]\n"
            "tst r0, #1\n"
            "beq transition_done\n"
            "tst r0, #4\n"
            "beq transition_done\n"
            "mov r1, #2\n"
            "strb r1, [r4, #0x60]\n"
            "ldr r0, [r4, #0x54]\n"
            "str r0, [r4, #0x3c]\n"
            "str r0, [r4, #0x40]\n"
            "str r0, [r4, #0x44]\n"
            "str r0, [r4, #0x48]\n"
            "ldrb r1, [r4, #0x61]\n"
            "cmp r1, #0\n"
            "beq transition_no_callback\n"
            "ldr r0, [r4]\n"
            "ldr r1, [r0, #0x40]\n"
            "mov r0, r4\n"
            "blx r1\n"
            "transition_no_callback:\n"
            "ldr r0, [r4, #0x54]\n"
            "lsr r0, r0, #24\n"
            "cmp r0, #0\n"
            "bne transition_done\n"
            "ldr r0, [r4, #0x0c]\n"
            "bic r0, r0, #0x800\n"
            "str r0, [r4, #0x0c]\n"
            "transition_done:\n"
            "pop {r4, r5, r6, pc}", STUB_TRANSITION_ORIG))

        m.mem_write(STUB_TRANSITION_CALLBACK, asm(
            f"movw r1, {lo16(RECORD)}\n"
            f"movt r1, {hi16(RECORD)}\n"
            "ldr r2, [r1, #0x148]\n"
            "add r2, r2, #1\n"
            "str r2, [r1, #0x148]\n"
            "str r0, [r1, #0x14c]\n"
            "bx lr", STUB_TRANSITION_CALLBACK))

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
            "forge_fs_openFile": STUB_FS_OPEN,
            "forge_fs_getFileSize": STUB_FS_SIZE,
            "forge_fs_readFile": STUB_FS_READ,
            "forge_fs_closeFile": STUB_FS_CLOSE,
            "_ZN2nn2fs13OpenDirectoryEPNS0_15DirectoryHandleEPKci": STUB_FS_OPEN_DIR,
            "_ZN2nn2fs13ReadDirectoryEPxPNS0_14DirectoryEntryENS0_15DirectoryHandleEx": STUB_FS_READ_DIR,
            "_ZN2nn2fs14CloseDirectoryENS0_15DirectoryHandleE": STUB_FS_CLOSE_DIR,
            "_ZN2nn2fs11MountSdCardEPKc": STUB_FS_MOUNT_SD,
            "_ZN2nn2fs10CreateFileEPKcx": STUB_FS_CREATE,
            "_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci": STUB_FS_OPEN_SD,
            "_ZN2nn2fs9WriteFileENS0_10FileHandleExPKvjRKNS0_11WriteOptionE": STUB_FS_WRITE,
            "_ZN2nn2fs9CloseFileENS0_10FileHandleE": STUB_FS_CLOSE_SD,
            "forge_fs_mountSaveData": STUB_FS_MOUNT,
            "forge_fs_unmountSaveData": STUB_FS_UNMOUNT,
            "igCheckbox": STUB_CHECKBOX,
            "igTextWrapped": STUB_UI,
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

        # After onInit has validated the real movie-GUI request handler, replace
        # it with a recording stub that mimics consuming the pending request.
        m.mem_write(GUI3_TARGET, asm(
            "push {r4, lr}\n"
            "mov r4, r0\n"
            f"movw r1, {lo16(RECORD)}\n"
            f"movt r1, {hi16(RECORD)}\n"
            "ldr r2, [r1, #0x260]\n"
            "add r2, r2, #1\n"
            "str r2, [r1, #0x260]\n"
            "str r4, [r1, #0x264]\n"
            "mov r2, #0\n"
            "str r2, [r4, #0x4c]\n"
            "pop {r4, pc}", GUI3_TARGET))

    def write32(self, address, value):
        self.mu.mem_write(address, struct.pack("<I", value & 0xFFFFFFFF))

    def read32(self, address):
        return struct.unpack("<I", self.mu.mem_read(address, 4))[0]

    def call(self, entry, a0=0, a1=0, a2=0, a3=0, count=5_000_000):
        m = self.mu
        m.reg_write(UC_ARM_REG_SP, STACK_TOP)
        m.reg_write(UC_ARM_REG_LR, SENTINEL)
        m.reg_write(UC_ARM_REG_R0, a0)
        m.reg_write(UC_ARM_REG_R1, a1)
        m.reg_write(UC_ARM_REG_R2, a2)
        m.reg_write(UC_ARM_REG_R3, a3)
        m.mem_write(STACK_TOP, struct.pack("<I", 0))
        m.emu_start(entry, SENTINEL, count=count)
        return m.reg_read(UC_ARM_REG_R0)

    def set_title_state(self, state, sub=0):
        self.write32(TITLE + 4, (sub << 8) | state)
        self.write32(TITLE + 0x68, 0x3F800000)  # float 1.0f

    def title_state(self):
        return self.read32(TITLE + 4) & 0xFF

    def title_update(self):
        return self.call(PLUGIN_BASE + self.sym["title_update_detour"], TITLE)

    def save_ui(self):
        return self.call(PLUGIN_BASE + self.sym["save_ui_detour"], TITLE)

    def fade_busy(self):
        return self.call(PLUGIN_BASE + self.sym["fade_busy_detour"], TITLE)

    def fade_in(self, owner=SYSTEM):
        return self.call(PLUGIN_BASE + self.sym["fade_in_detour"], owner, 0, 1, 0)

    def fade_out(self, owner=SYSTEM):
        return self.call(PLUGIN_BASE + self.sym["fade_out_detour"], owner, 0, 1, 0)

    def transition_update(self, transition):
        return self.call(PLUGIN_BASE + self.sym["transition_update_detour"], transition)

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


def force_post_opening(m, state=0x10):
    """Place the simulated title machine after the 0x0E opening sequence."""
    m.set_title_state(state)
    m.write32(PLUGIN_BASE + m.sym["g_title_object"], TITLE)


def enable_skip_opening_overlay(m):
    """Mark the persistent option as loaded+ON for tests that need the overlay."""
    m.mu.mem_write(PLUGIN_BASE + m.sym["quick_skip_opening_enabled"], b"\x01")
    m.mu.mem_write(PLUGIN_BASE + m.sym["quick_skip_opening_loaded"], b"\x01")


def test_startup_07():
    m = Machine()
    check(m.read32(RECORD + REC_HOOKS) == 10,
          "startup: seven function-entry hooks and three interior branch hooks installed")
    check(m.sym["forge_onInit"] != 0 and m.sym["forge_onUpdate"] != 0, "plugin lifecycle symbols present")
    check(m.sym.get("forge_onNvnInit", 0) != 0 and m.sym.get("forge_onImGuiFreeRender", 0) != 0,
          "overlay entry points exported")
    check(m.sym.get("forge_onImGuiRender", 0) != 0,
          "Forge Plugin UI entry point exported for the option checkbox")
    m.call(PLUGIN_BASE + m.sym["forge_onImGuiRender"])
    check(m.mu.mem_read(PLUGIN_BASE + m.sym["quick_skip_opening_enabled"], 1) == b"\x00" and
          m.mu.mem_read(PLUGIN_BASE + m.sym["quick_skip_opening_loaded"], 1) == b"\x01",
          "Skip opening movie option defaults to OFF when no preference exists")
    check(m.read32(RECORD + REC_SAVE_OPENS) == 0,
          "reading the app-private option is not counted as a save probe")
    check(m.mu.mem_read(PARAMS, 2) == b"\x02\x00", "ABI version is 2.0")
    name = bytes(m.mu.mem_read(PARAMS + 6, 48)).split(b"\0", 1)[0].decode("latin1")
    check(name == "Quick Start (Skip Boot & Fast Save Load)", "plugin name set")
    check(m.read32(SYSTEM + 0x6BFC) == 0, "test system action mask starts clear")

    m.set_title_state(0x07)
    m.write32(SYSTEM + 0x6BFC, 0x1234)  # unrelated held action bits
    check(m.fade_busy() == 0, "fade-busy reports the original value before the opening")
    check(m.read32(RECORD + REC_FADE_CALLS) == 1, "pre-opening fade query calls the original")

    # State 0x07 must run normally so its helper calls the startup cleanup.
    m.title_update()
    check(m.title_state() == 0x0E, "startup 0x07: normal cleanup update advances to 0x0e")
    check(m.read32(RECORD + REC_TITLE_STATE) & 0xFF == 0x07,
          "original update ran state 0x07 instead of being skipped")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "no Confirm injected in state 0x07")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234, "player input preserved after state 0x07")

    # The next update is state 0x0E: the mod forces the health-notice helper
    # to its cleanup sub-state 8, so the original helper returns done and the
    # title enters the CG state 0x0F. No Confirm is injected.
    m.title_update()
    check(m.title_state() == 0x0F,
          "health notice skip advances 0x0E straight into CG state 0x0F")
    check((m.read32(RECORD + REC_TITLE_STATE) & 0xFFFF) == 0x080E,
          "health notice helper saw forced cleanup sub-state 8")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "health notice skip injects no Confirm")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "player input preserved after health notice skip")

    # State 0x0F is the opening CG. Without player input the mod must leave it
    # running (not auto-advance, not inject Confirm, not touch its timer).
    m.title_update()
    check(m.title_state() == 0x0F,
          "opening CG is not auto-skipped in the full boot path")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "opening CG receives only the player's real input")

    # Simulate the player pressing A to skip the CG. The real A must reach the
    # original CG handler, which then enters the title state 0x10.
    m.write32(SYSTEM + 0x6BFC, 0x2000)
    m.title_update()
    check(m.title_state() == 0x10,
          "player's A skips the CG and enters title state 0x10")
    check((m.read32(RECORD + REC_TITLE_STATE) & 0xFF) == 0x0F,
          "original CG handler ran on the player's A")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x2000,
          "player's A reaches the CG handler unmodified")

    # State 0x10 is the title screen after the CG. The mod skips it by forcing
    # the handler's own confirm branch programmatically; it must not inject
    # Confirm into the player's input mask.
    m.write32(SYSTEM + 0x6BFC, 0x1234)
    m.title_update()
    check(m.title_state() == 0x11,
          "title state 0x10 is skipped programmatically into Main Menu after the CG")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "title state 0x10 receives no injected Confirm")
    check(m.read32(PLUGIN_BASE + m.sym["title_force_confirm_path"]) == 0,
          "title branch force flag is cleared after the title update")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "input mask restored after Main Menu transition")
    check(m.read32(RECORD + REC_FADE_CALLS) > 0,
          "startup fade queries passed through to the original")

    # After reaching Main Menu the fade query still passes through.
    fade_calls = m.read32(RECORD + REC_FADE_CALLS)
    m.write32(RECORD + REC_FADE_BUSY_VALUE, 1)
    check(m.fade_busy() == 1, "fade hook accepts the original value after boot skip ends")
    check(m.read32(RECORD + REC_FADE_CALLS) == fade_calls + 1,
          "post-boot fade query reaches the original")
    # Main Menu must not receive an injected Confirm.
    m.title_update()
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "Main Menu receives only the player's real input")


def test_capcom_logo():
    # State 0x06 is the CAPCOM startup logo gate. The mod supplies Confirm for
    # this update only; the original handler then runs its own cleanup and
    # enters state 0x07. No other pre-CG state is redirected.
    m = Machine()
    m.set_title_state(0x06)
    m.write32(SYSTEM + 0x6BFC, 0x1234)
    m.title_update()
    check(m.title_state() == 0x07,
          "CAPCOM logo auto-confirm advances 0x06 into 0x07")
    check(m.read32(RECORD + REC_TITLE_STATE) & 0xFF == 0x06,
          "original handler ran for CAPCOM logo state 0x06 instead of being bypassed")
    check(m.read32(RECORD + REC_TITLE_INPUT) == (0x1234 | 0x2000),
          "CAPCOM logo handler sees temporary Confirm")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "player input restored after CAPCOM logo skip")

    # A player's own Confirm is passed through unmodified and is not doubled.
    m2 = Machine()
    m2.set_title_state(0x06)
    m2.write32(SYSTEM + 0x6BFC, 0x2000)
    m2.title_update()
    check(m2.title_state() == 0x07,
          "player's own Confirm advances the CAPCOM logo")
    check(m2.read32(RECORD + REC_TITLE_STATE) & 0xFF == 0x06,
          "CAPCOM logo handler still ran when the player pressed A")
    check(m2.read32(RECORD + REC_TITLE_INPUT) == 0x2000,
          "player's Confirm reaches the CAPCOM logo handler unmodified")
    check(m2.read32(SYSTEM + 0x6BFC) == 0x2000,
          "player's Confirm remains in the mask after the CAPCOM logo")

def test_health_notice_skip():
    # State 0x0E is the health notice/pre-roll helper, not the CG. The mod
    # forces the helper to its cleanup sub-state 8 before the original update,
    # so GUI3 is closed, the helper returns done, and the title enters the CG
    # state 0x0F immediately. No health notice is opened and no timer is kept
    # for an artificial warmup.
    m = Machine()
    m.set_title_state(0x0E, sub=0)
    m.write32(TITLE + 0x68, 0x42F00000)  # 120.0f notice timer
    m.write32(SYSTEM + 0x6BFC, 0x1234)
    m.title_update()
    check(m.title_state() == 0x0F,
          "health notice helper is sent straight to CG state 0x0f")
    check((m.read32(RECORD + REC_TITLE_STATE) & 0xFFFF) == 0x080E,
          "original helper ran with forced cleanup sub-state 8")
    check(m.read32(RECORD + REC_TITLE_TIMER) == 0x42F00000,
          "health notice timer is not held or zeroed for a warmup")
    check(m.read32(TITLE + 0x68) == 0x42F00000,
          "title timer is untouched when the health notice is skipped")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "health notice skip injects no Confirm")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "player input unchanged while the health notice is skipped")

    # Held A during the health notice does not matter: the helper is already in
    # cleanup and the CG state is entered regardless. The real A survives for
    # the CG handler on the next update.
    m2 = Machine()
    m2.set_title_state(0x0E, sub=3)
    m2.write32(SYSTEM + 0x6BFC, 0x2000)
    m2.title_update()
    check(m2.title_state() == 0x0F,
          "health notice is skipped even when the player holds A")
    check(m2.read32(RECORD + REC_TITLE_INPUT) == 0x2000,
          "A is not masked during the health-notice skip")
    check(m2.read32(SYSTEM + 0x6BFC) == 0x2000,
          "held A remains for the original CG handler")


def test_cg_not_autoskip():
    # State 0x0F is the opening CG. The mod must not inject Confirm here; the
    # CG waits for the player's A (handled by the original state helper).
    m = Machine()
    m.set_title_state(0x0F)
    m.write32(TITLE + 0x68, 0x42F00000)  # CG's own wait timer
    m.write32(SYSTEM + 0x6BFC, 0x1234)
    m.title_update()
    check(m.title_state() == 0x0F,
          "opening CG is not auto-skipped without player input")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "no Confirm is injected into the opening CG")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "player input is untouched during the opening CG")
    check(m.read32(TITLE + 0x68) == 0x42F00000,
          "opening CG timer is untouched by the mod")

    # The player's own A reaches the original CG handler and skips to 0x10.
    m.write32(SYSTEM + 0x6BFC, 0x2000)
    m.title_update()
    check(m.title_state() == 0x10,
          "player's A skips the opening CG via the original handler")
    check(m.read32(RECORD + REC_TITLE_STATE) & 0xFF == 0x0F,
          "original CG handler ran on the player's A")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x2000,
          "player's A reaches the opening CG handler unmodified")
    check(m.read32(SYSTEM + 0x6BFC) == 0x2000,
          "player's held A remains after the CG skip")


def test_skip_opening_option():
    # Option ON: the opening CG receives one temporary Confirm, just like the
    # historical v1.2 skip.  The original CG handler then enters 0x10, and the
    # normal title/save routing continues automatically into single-save load.
    m = Machine()
    m.mu.mem_write(PLUGIN_BASE + m.sym["quick_skip_opening_enabled"], b"\x01")
    m.mu.mem_write(PLUGIN_BASE + m.sym["quick_skip_opening_loaded"], b"\x01")
    m.write32(RECORD + REC_SAVE_FLAGS, 0x00000100)  # exactly one used save (slot 1)
    m.set_title_state(0x0F)
    m.write32(TITLE + 0x68, 0x42F00000)  # CG's own wait timer
    m.write32(SYSTEM + 0x6BFC, 0x1234)
    m.title_update()
    check(m.title_state() == 0x10,
          "option ON: opening CG is skipped into title state 0x10")
    check((m.read32(RECORD + REC_TITLE_STATE) & 0xFF) == 0x0F and
          m.read32(RECORD + REC_TITLE_INPUT) == (0x1234 | 0x2000),
          "option ON: original CG handler runs its skip path on temporary Confirm")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "option ON: player input is restored after the CG auto-skip")
    check(m.read32(TITLE + 0x68) == 0x42F00000,
          "option ON: CG wait timer is not modified by the skip")

    m.title_update()
    check(m.title_state() == 0x13,
          "option ON: one save is routed straight into Continue after the CG skip")
    check(m.read32(RECORD + REC_SAVE_OPENS) >= 1 and
          m.read32(RECORD + REC_SAVE_MOUNTS) == 1 and
          m.read32(RECORD + REC_SAVE_UNMOUNTS) == 1,
          "option ON: existing save probe runs once and still touches only savedata")


def test_skip_opening_persistence():
    m = Machine()
    enabled = PLUGIN_BASE + m.sym["quick_skip_opening_enabled"]
    loaded = PLUGIN_BASE + m.sym["quick_skip_opening_loaded"]
    check(m.mu.mem_read(enabled, 1) == b"\x00" and m.mu.mem_read(loaded, 1) == b"\x00",
          "option storage: plugin starts with no loaded preference and OFF")

    # Click the Forge Plugin UI checkbox while it is OFF.  The checkbox stub
    # returns clicked=true and sets the out value to ON.
    m.write32(RECORD + REC_OPTION_TOGGLE, 1)
    m.write32(RECORD + REC_OPTION_CLICK, 1)
    m.call(PLUGIN_BASE + m.sym["forge_onImGuiRender"])
    image = bytes(m.mu.mem_read(RECORD + REC_OPTION_FILE, 16))
    check(image == b"QSOP\x01\x01" + b"\x00" * 10,
          "option storage: UI click ON writes the 16-byte versioned sdmc file")
    on_image = image
    check(m.mu.mem_read(enabled, 1) == b"\x01" and m.mu.mem_read(loaded, 1) == b"\x01",
          "option storage: ON is active immediately in the plugin and saved for next launch")
    check(m.read32(RECORD + REC_OPTION_WRITES) == 1 and
          m.read32(RECORD + REC_OPTION_FLUSH) == 1,
          "option storage: write is flushed exactly once")
    check(m.read32(RECORD + REC_SAVE_OPENS) == 0 and
          m.read32(RECORD + REC_SAVE_MOUNTS) == 0,
          "option storage: sdmc preference writes never touch savedata or save counters")

    # Click again: checkbox stub sets the out value to OFF and the complete
    # preference is rewritten with enabled=0.
    m.write32(RECORD + REC_OPTION_TOGGLE, 0)
    m.call(PLUGIN_BASE + m.sym["forge_onImGuiRender"])
    image = bytes(m.mu.mem_read(RECORD + REC_OPTION_FILE, 16))
    check(image == b"QSOP\x01\x00" + b"\x00" * 10,
          "option storage: UI click OFF rewrites enabled to zero")
    check(m.mu.mem_read(enabled, 1) == b"\x00" and
          m.read32(RECORD + REC_OPTION_WRITES) == 2,
          "option storage: OFF is active immediately and written again")

    # A new launch reads the saved ON file back through Forge's sdmc layer and
    # arms the actual CG skip; no manual plugin-global writes are involved.
    m2 = Machine()
    m2.mu.mem_write(RECORD + REC_OPTION_FILE, on_image)
    m2.write32(RECORD + REC_OPTION_PRESENT, 1)
    m2.write32(RECORD + REC_OPTION_SIZE, 16)
    m2.call(PLUGIN_BASE + m2.sym["forge_onImGuiRender"])
    check(m2.mu.mem_read(enabled, 1) == b"\x01" and
          m2.mu.mem_read(loaded, 1) == b"\x01",
          "option storage: next launch reads the saved ON preference")
    check(m2.read32(RECORD + REC_SAVE_OPENS) == 0 and
          m2.read32(RECORD + REC_SAVE_MOUNTS) == 0,
          "option storage: reading the sdmc file is not a savedata access")
    m2.set_title_state(0x0F)
    m2.write32(TITLE + 0x68, 0x42F00000)
    m2.write32(SYSTEM + 0x6BFC, 0x1234)
    m2.title_update()
    check(m2.title_state() == 0x10 and
          m2.read32(RECORD + REC_TITLE_INPUT) == (0x1234 | 0x2000),
          "option storage: saved ON preference skips the CG on a fresh launch")

    # Invalid magic is rejected and must fall back to OFF.
    m3 = Machine()
    m3.mu.mem_write(RECORD + REC_OPTION_FILE, b"BAD!\x01\x01" + b"\x00" * 10)
    m3.write32(RECORD + REC_OPTION_PRESENT, 1)
    m3.write32(RECORD + REC_OPTION_SIZE, 16)
    m3.call(PLUGIN_BASE + m3.sym["forge_onImGuiRender"])
    check(m3.mu.mem_read(enabled, 1) == b"\x00" and
          m3.mu.mem_read(loaded, 1) == b"\x01" and
          m3.read32(RECORD + REC_OPTION_WRITES) == 0,
          "option storage: invalid magic falls back to OFF without rewriting")

    # Wrong length is rejected as well.
    m4 = Machine()
    m4.mu.mem_write(RECORD + REC_OPTION_FILE, on_image)
    m4.write32(RECORD + REC_OPTION_PRESENT, 1)
    m4.write32(RECORD + REC_OPTION_SIZE, 15)
    m4.call(PLUGIN_BASE + m4.sym["forge_onImGuiRender"])
    check(m4.mu.mem_read(enabled, 1) == b"\x00" and
          m4.mu.mem_read(loaded, 1) == b"\x01",
          "option storage: a truncated preference falls back to OFF")


def test_title_direct_skip():
    # The title screen (state 0x10) is skipped by forcing the original
    # handler's own confirm branch, not by adding Confirm to system input.
    m = Machine()
    m.set_title_state(0x10)
    m.write32(SYSTEM + 0x6BFC, 0x1234)
    m.title_update()
    check(m.title_state() == 0x11,
          "title state 0x10 is skipped programmatically into Main Menu")
    check(m.read32(RECORD + REC_TITLE_STATE) & 0xFF == 0x10,
          "original title-screen handler ran instead of being bypassed")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "title-screen handler sees only the player's real input (no Confirm)")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "player input unchanged after the programmatic title skip")
    check(m.read32(PLUGIN_BASE + m.sym["title_force_confirm_path"]) == 0,
          "title branch force flag is cleared after the original update")

    # After boot_skip has ended (Main Menu reached), returning to the title
    # screen must behave normally: no programmatic skip without Confirm.
    m.set_title_state(0x10)
    m.title_update()
    check(m.title_state() == 0x10,
          "title screen is not auto-skipped after boot_skip has ended")
    check(m.read32(RECORD + REC_TITLE_INPUT) == 0x1234,
          "post-boot title screen receives only the player's input")
    m.write32(SYSTEM + 0x6BFC, 0x2000)
    m.title_update()
    check(m.title_state() == 0x11,
          "post-boot title screen still leaves on the player's Confirm")


def test_branch_detour():
    # Exercise the naked title_skip.S routine directly in Unicorn.
    m = Machine()
    sym = m.sym
    flag_addr = PLUGIN_BASE + sym["title_force_confirm_path"]
    detour = PLUGIN_BASE + sym["title_confirm_branch_detour"]
    # Sentinels at the two real jump destinations. The detour tail-jumps to
    # them and they return to the sentinel LR.
    m.mu.mem_write(TITLE_CONFIRM_PATH, asm("mov r0, #0x52\n bx lr", TITLE_CONFIRM_PATH))
    m.mu.mem_write(TITLE_NO_CONFIRM_PATH, asm("mov r0, #0x51\n bx lr", TITLE_NO_CONFIRM_PATH))

    def call_detour(force, input_bits, mask):
        m.write32(flag_addr, force)
        m.mu.reg_write(UC_ARM_REG_SP, STACK_TOP)
        m.mu.reg_write(UC_ARM_REG_LR, SENTINEL)
        m.mu.reg_write(UC_ARM_REG_R5, input_bits)
        m.mu.reg_write(UC_ARM_REG_R6, mask)
        m.mu.mem_write(STACK_TOP, struct.pack("<I", 0))
        m.mu.emu_start(detour, SENTINEL, count=1_000_000)
        return m.mu.reg_read(UC_ARM_REG_R0)

    check(call_detour(0, 0, 0x2000) == 0x51,
          "branch detour: no force and no Confirm takes the original idle path")
    check(call_detour(0, 0x2000, 0x2000) == 0x52,
          "branch detour: no force and Confirm taken takes the original confirm path")
    check(call_detour(1, 0, 0x2000) == 0x52,
          "branch detour: forced flag jumps to the confirm path without input")
    check(call_detour(1, 0x2000, 0x2000) == 0x52,
          "branch detour: forced flag also works when Confirm is held")
    m.write32(flag_addr, 0)


def test_continue_branch_detour():
    # Exercise the second naked routine: it must reproduce cmp/bne when not
    # forced and set title+0x60d to Continue (1) when forced.
    m = Machine()
    sym = m.sym
    flag_addr = PLUGIN_BASE + sym["title_force_continue_path"]
    detour = PLUGIN_BASE + sym["title_continue_branch_detour"]
    m.mu.mem_write(TITLE_CONTINUE_CONFIRM_PATH,
                   asm("mov r0, #0x62\n bx lr", TITLE_CONTINUE_CONFIRM_PATH))
    m.mu.mem_write(TITLE_CONTINUE_NO_CONFIRM_PATH,
                   asm("mov r0, #0x61\n bx lr", TITLE_CONTINUE_NO_CONFIRM_PATH))

    def call_detour(force, value):
        m.write32(flag_addr, force)
        m.mu.mem_write(TITLE + 0x60D, b"\x00")
        m.mu.reg_write(UC_ARM_REG_SP, STACK_TOP)
        m.mu.reg_write(UC_ARM_REG_LR, SENTINEL)
        m.mu.reg_write(UC_ARM_REG_R0, value)
        m.mu.reg_write(UC_ARM_REG_R4, TITLE)
        m.mu.mem_write(STACK_TOP, struct.pack("<I", 0))
        m.mu.emu_start(detour, SENTINEL, count=1_000_000)
        return m.mu.reg_read(UC_ARM_REG_R0)

    check(call_detour(0, 0) == 0x61,
          "Continue detour: no force and r0=0 takes the original cursor path")
    check(m.mu.mem_read(TITLE + 0x60D, 1) == b"\x00",
          "Continue detour: cursor path does not change the menu index")
    check(call_detour(0, 1) == 0x62,
          "Continue detour: no force and r0=1 takes the original confirm path")
    check(m.mu.mem_read(TITLE + 0x60D, 1) == b"\x00",
          "Continue detour: original confirm path does not rewrite the menu index")
    check(call_detour(1, 0) == 0x62,
          "Continue detour: forced flag selects the confirm path without a key")
    check(m.mu.mem_read(TITLE + 0x60D, 1) == b"\x01",
          "Continue detour: forced flag selects the Continue menu index")
    check(call_detour(1, 1) == 0x62,
          "Continue detour: forced flag still selects the confirm path with r0=1")
    check(m.mu.mem_read(TITLE + 0x60D, 1) == b"\x01",
          "Continue detour: forced Continue index remains 1")
    m.write32(flag_addr, 0)


def test_charselect_branch_detour():
    # Exercise the third naked routine: it must reproduce tst/beq normally and
    # make the list's confirm path run without input when the plugin forces it.
    m = Machine()
    sym = m.sym
    flag_addr = PLUGIN_BASE + sym["charselect_force_confirm"]
    detour = PLUGIN_BASE + sym["charselect_confirm_branch_detour"]
    m.mu.mem_write(CHARSELECT_CONFIRM_PATH,
                   asm("mov r0, #0x72\n bx lr", CHARSELECT_CONFIRM_PATH))
    m.mu.mem_write(CHARSELECT_NO_CONFIRM_PATH,
                   asm("mov r0, #0x71\n bx lr", CHARSELECT_NO_CONFIRM_PATH))

    def call_detour(force, input_bits):
        m.write32(flag_addr, force)
        m.mu.reg_write(UC_ARM_REG_SP, STACK_TOP)
        m.mu.reg_write(UC_ARM_REG_LR, SENTINEL)
        m.mu.reg_write(UC_ARM_REG_R5, input_bits)
        m.mu.mem_write(STACK_TOP, struct.pack("<I", 0))
        m.mu.emu_start(detour, SENTINEL, count=1_000_000)
        return m.mu.reg_read(UC_ARM_REG_R0), m.mu.reg_read(UC_ARM_REG_R5)

    result, r5 = call_detour(0, 0)
    check(result == 0x71 and r5 == 0,
          "Character Select detour: no force and no Confirm takes the original idle path")
    result, r5 = call_detour(0, 0x2000)
    check(result == 0x72 and r5 == 0x2000,
          "Character Select detour: no force and real Confirm takes the original confirm path")
    result, r5 = call_detour(1, 0)
    check(result == 0x72 and r5 == 0x2000,
          "Character Select detour: forced flag takes the confirm path without input")
    result, r5 = call_detour(1, 0x2000)
    check(result == 0x72 and r5 == 0x2000,
          "Character Select detour: forced flag also works when Confirm is held")
    m.write32(flag_addr, 0)


def test_save_route():
    # No saves: stay on the Main Menu.
    m = Machine()
    m.set_title_state(0x10)
    m.title_update()
    check(m.title_state() == 0x11,
          "save route: zero saves leaves the boot flow at Main Menu")
    check(m.read32(RECORD + REC_SAVE_OPENS) >= 1 and
          m.read32(RECORD + REC_SAVE_READS) >= 1,
          "save route: zero-save path actually probes the system save")
    check(m.read32(RECORD + REC_SAVE_MOUNTS) == 1 and
          m.read32(RECORD + REC_SAVE_UNMOUNTS) == 1,
          "save route: zero-save probe mounts savedata first and unmounts after reading")
    check(m.read32(RECORD + REC_SAVE_UI_CALLS) == 0 and
          m.read32(RECORD + REC_TITLE_INPUT) == 0,
          "save route: no-character save file goes to Main Menu without Continue/Confirm injection")

    # Exactly one save (slot 1): auto-Continue and auto-select/Confirm that slot.
    m1 = Machine()
    m1.write32(RECORD + REC_SAVE_FLAGS, 0x00000100)  # slot 1 used
    m1.write32(SYSTEM + 0x6BFC, 0)
    m1.set_title_state(0x10)
    m1.title_update()
    check(m1.title_state() == 0x13,
          "save route: one save auto-enters Continue in the same title update")
    check(m1.read32(PLUGIN_BASE + m1.sym["title_force_continue_path"]) == 0,
          "save route: Continue force flag is cleared after the update")

    m1.set_title_state(0x13, sub=5)
    m1.mu.mem_write(TITLE + 0x3E, b"\x03")
    m1.write32(RECORD + REC_CONTINUE_MODE, 0)
    m1.write32(SYSTEM + 0x6BFC, 0)
    m1.title_update()
    check(m1.title_state() == 0x13,
          "save route: single-save fake Continue UI remains active")
    check(m1.read32(RECORD + REC_TITLE_INPUT) == 0,
          "save route: title update leaves selection to the hooked save UI")

    # The real save-slot UI is hooked at its function entry. Its detour must
    # put the only used slot in the selected-slot field and hold Confirm while
    # the original UI runs.
    m1.save_ui()
    check(m1.read32(RECORD + REC_SAVE_UI_CALLS) >= 1,
          "save route: single-save save-slot UI hook was called")
    check(m1.read32(RECORD + REC_SAVE_UI_INPUT) == 0x2000,
          "save route: single-save auto-load injects Confirm into the save UI")
    check(m1.read32(RECORD + REC_SAVE_UI_SLOT) == 1,
          "save route: single-save auto-load selects the only used slot (slot 1)")
    check(m1.read32(SYSTEM + 0x6BFC) == 0,
          "save route: injected Confirm is restored after the update")

    # Reaching title-done clears auto-load mode; a later manual Continue must
    # not keep injecting Confirm.
    m1.write32(RECORD + REC_CONTINUE_MODE, 1)
    m1.write32(SYSTEM + 0x6BFC, 0)
    m1.title_update()
    check(m1.title_state() == 0x1D,
          "save route: single-save flow can reach title done (state 1d)")
    m1.write32(RECORD + REC_CONTINUE_MODE, 0)
    m1.set_title_state(0x13, sub=5)
    m1.mu.mem_write(TITLE + 0x3E, b"\x03")
    m1.write32(RECORD + REC_SAVE_UI_INPUT, 0xFFFFFFFF)
    m1.write32(RECORD + REC_SAVE_UI_SLOT, 0xFFFFFFFF)
    m1.mu.mem_write(TITLE + 0x679, b"\x00")
    m1.write32(SYSTEM + 0x6BFC, 0)
    m1.title_update()
    m1.save_ui()
    check(m1.read32(RECORD + REC_SAVE_UI_INPUT) == 0,
          "save route: auto-load does not repeat on a later manual Continue")
    check(m1.mu.mem_read(TITLE + 0x679, 1) == b"\x00",
          "save route: later manual Continue does not overwrite the slot")

    # If the save-UI hook could not be installed, the older helper-state
    # fallback still selects the slot and injects Confirm for that one update.
    mf = Machine()
    mf.write32(RECORD + REC_SAVE_FLAGS, 0x00000100)
    mf.set_title_state(0x10)
    mf.title_update()
    mf.write32(PLUGIN_BASE + mf.sym["save_ui_installed"], 0)
    mf.set_title_state(0x13, sub=5)
    mf.mu.mem_write(TITLE + 0x3E, b"\x03")
    mf.write32(RECORD + REC_CONTINUE_MODE, 0)
    mf.write32(SYSTEM + 0x6BFC, 0)
    mf.title_update()
    check(mf.read32(RECORD + REC_TITLE_INPUT) == 0x2000,
          "save route: helper-state fallback injects Confirm when the save UI hook is unavailable")
    check(mf.mu.mem_read(TITLE + 0x679, 1) == b"\x01",
          "save route: helper-state fallback selects the only used slot")

    # Hardware v1.21 log: the save-slot list is Continue helper sub-state 1
    # (helper=01, title+0x3d=03 -> 00), not the 0x881F50 UI. With one save in
    # slot 1 and the list cursor on row 1, Confirm must be injected through the
    # original input mask and the helper must advance to sub-state 3.
    m5 = Machine()
    # Force the v1.24 key-pulse fallback for this scenario.
    m5.write32(PLUGIN_BASE + m5.sym["charselect_branch_installed"], 0)
    m5.write32(RECORD + REC_SAVE_FLAGS, 0x00000100)  # slot 1 used
    m5.set_title_state(0x10)
    m5.title_update()
    check(m5.title_state() == 0x13,
          "save route: save-list test starts in Continue with one save")
    m5.set_title_state(0x13, sub=1)
    m5.mu.mem_write(TITLE + 0x3D, b"\x01")
    m5.mu.mem_write(TITLE + 0x679, b"\x00")
    m5.write32(RECORD + REC_CONTINUE_MODE, 0)
    m5.write32(RECORD + REC_CONTINUE_PROMPT_STATE, 0)
    m5.write32(SYSTEM + 0x6BFC, 0)
    # First pulse opens the "select this character?" prompt. The injected A
    # must remain for the whole game frame, then be released.
    m5.title_update()
    check(((m5.read32(TITLE + 4) >> 8) & 0xFF) == 1,
          "save route: first save-list pulse opens the character prompt but stays in helper 1")
    check(m5.read32(RECORD + REC_TITLE_INPUT) == 0x2000,
          "save route: first save-list pulse injects Confirm for the original list handler")
    check(m5.read32(SYSTEM + 0x6BFC) == 0x2000,
          "save route: save-list pulse stays set through the title update for the prompt handler")
    check(m5.read32(RECORD + REC_CONTINUE_PROMPT_STATE) == 1,
          "save route: fake character prompt opened")
    m5.on_update()
    check(m5.read32(SYSTEM + 0x6BFC) == 0,
          "save route: save-list pulse is restored after the full game frame")
    check(m5.mu.mem_read(TITLE + 0x679, 1) == b"\x01",
          "save route: save-list auto-load selects the only used slot (slot 1)")

    # The prompt needs release frames before accepting another press.
    m5.title_update()
    check(((m5.read32(TITLE + 4) >> 8) & 0xFF) == 1,
          "save route: prompt stays open during the release gap")
    check(m5.read32(RECORD + REC_TITLE_INPUT) == 0,
          "save route: release frame sends no Confirm")
    m5.on_update()
    second_pulse = False
    helper = 1
    for _ in range(25):
        m5.title_update()
        if m5.read32(RECORD + REC_TITLE_INPUT) == 0x2000:
            second_pulse = True
        helper = (m5.read32(TITLE + 4) >> 8) & 0xFF
        m5.on_update()
        if helper != 1:
            break
    check(second_pulse,
          "save route: a second Confirm pulse is sent after the release gap")
    check(helper == 3,
          "save route: character prompt auto-confirm advances the helper to sub-state 3")
    m5.title_update()
    check(((m5.read32(TITLE + 4) >> 8) & 0xFF) == 4,
          "save route: after the prompt, helper sub-state 3 continues to load sub-state 4")
    m5.write32(RECORD + REC_CONTINUE_MODE, 1)
    m5.title_update()
    check(m5.title_state() == 0x1D,
          "save route: auto-confirmed load reaches title done (state 1d)")

    # v1.25 programmatic path: force the Character Select UI's own confirm
    # branch through the interior hook, then answer cUIOWindowDialog YES by
    # writing its result fields. No key bit is added to the input mask.
    m7 = Machine()
    m7.write32(RECORD + REC_SAVE_FLAGS, 0x00000100)  # slot 1 used
    m7.set_title_state(0x10)
    m7.title_update()
    check(m7.title_state() == 0x13,
          "save route: programmatic test starts in Continue with one save")
    m7.set_title_state(0x13, sub=1)
    m7.mu.mem_write(TITLE + 0x3D, b"\x01")
    m7.mu.mem_write(TITLE + 0x679, b"\x00")
    m7.write32(RECORD + REC_CONTINUE_MODE, 0)
    m7.write32(RECORD + REC_CONTINUE_PROMPT_STATE, 0)
    m7.write32(FAKE_UI_DIALOG + 0x4C, 0)
    m7.write32(FAKE_UI_DIALOG + 0x50, 0)
    m7.write32(FAKE_UI_DIALOG + 0x54, 0)
    m7.write32(FAKE_UI_DIALOG + 0x58, 0)
    m7.write32(FAKE_UI_DIALOG + 0x6C, 0)
    m7.write32(SYSTEM + 0x6BFC, 0)
    m7.title_update()
    check(m7.read32(RECORD + REC_TITLE_INPUT) == 0 and
          m7.read32(SYSTEM + 0x6BFC) == 0,
          "save route: programmatic Character Select confirm injects no input")
    check(((m7.read32(TITLE + 4) >> 8) & 0xFF) == 1,
          "save route: forced Character Select branch opens the prompt and stays in helper 1")
    check(m7.read32(RECORD + REC_CONTINUE_PROMPT_STATE) == 1,
          "save route: programmatic path opened the character prompt")
    check(m7.read32(FAKE_UI_DIALOG + 0x4C) == 2 and
          m7.read32(FAKE_UI_DIALOG + 0x50) == 1,
          "save route: character prompt is the game's yes/no message window")
    check(m7.mu.mem_read(TITLE + 0x679, 1) == b"\x01",
          "save route: programmatic path selects the only used slot (slot 1)")
    check(m7.read32(PLUGIN_BASE + m7.sym["charselect_force_confirm"]) == 0,
          "save route: Character Select force flag is cleared after the update")
    m7.on_update()
    m7.title_update()
    check(m7.read32(RECORD + REC_TITLE_INPUT) == 0 and
          m7.read32(SYSTEM + 0x6BFC) == 0,
          "save route: direct prompt answer also injects no input")
    check(((m7.read32(TITLE + 4) >> 8) & 0xFF) == 3,
          "save route: direct YES answer advances the helper to sub-state 3")
    check(m7.read32(FAKE_UI_DIALOG + 0x4C) == 3 and
          m7.read32(FAKE_UI_DIALOG + 0x54) == 1,
          "save route: message window is marked answered YES")
    check(m7.read32(FAKE_UI_DIALOG + 0x58) == 0x2000 and
          m7.mu.mem_read(FAKE_UI_DIALOG + 0x6C, 1) == b"\x00",
          "save route: direct YES also sets the A button/choice fields")
    m7.title_update()
    check(((m7.read32(TITLE + 4) >> 8) & 0xFF) == 4,
          "save route: programmatic prompt answer continues to load sub-state 4")
    m7.write32(RECORD + REC_CONTINUE_MODE, 1)
    m7.title_update()
    check(m7.title_state() == 0x1D,
          "save route: programmatic path reaches title done (state 1d)")

    # The cursor has not settled on the only used slot yet: do not press
    # Confirm on row 0 (empty) and risk starting something else.
    m6 = Machine()
    m6.write32(RECORD + REC_SAVE_FLAGS, 0x00000100)
    m6.set_title_state(0x10)
    m6.title_update()
    m6.set_title_state(0x13, sub=1)
    m6.mu.mem_write(TITLE + 0x3D, b"\x00")
    m6.write32(RECORD + REC_CONTINUE_MODE, 0)
    m6.write32(SYSTEM + 0x6BFC, 0)
    m6.title_update()
    check(((m6.read32(TITLE + 4) >> 8) & 0xFF) == 1,
          "save route: save-list waits when the cursor is not on the only used slot")
    check(m6.read32(RECORD + REC_TITLE_INPUT) == 0,
          "save route: save-list injects no Confirm while the cursor row is unsuited")

    # Multiple saves: auto-Continue, but leave the save-slot selection to the
    # player (no Confirm injection and no auto-chosen slot).
    m2 = Machine()
    m2.write32(RECORD + REC_SAVE_FLAGS, 0x00000101)  # slots 0 and 2 used
    m2.write32(SYSTEM + 0x6BFC, 0)
    m2.set_title_state(0x10)
    m2.title_update()
    check(m2.title_state() == 0x13,
          "save route: multiple saves auto-enter Continue")
    m2.set_title_state(0x13, sub=1)
    m2.mu.mem_write(TITLE + 0x3D, b"\x00")
    m2.write32(RECORD + REC_CONTINUE_MODE, 0)
    m2.write32(SYSTEM + 0x6BFC, 0)
    m2.title_update()
    check(((m2.read32(TITLE + 4) >> 8) & 0xFF) == 1 and
          m2.read32(RECORD + REC_TITLE_INPUT) == 0,
          "save route: multiple saves receive no auto-Confirm in the save list")
    m2.set_title_state(0x13, sub=5)
    m2.mu.mem_write(TITLE + 0x3E, b"\x03")
    m2.write32(RECORD + REC_CONTINUE_MODE, 0)
    m2.write32(SYSTEM + 0x6BFC, 0)
    m2.title_update()
    m2.save_ui()
    check(m2.read32(RECORD + REC_SAVE_UI_INPUT) == 0,
          "save route: multiple saves receive no auto-Confirm from the save UI hook")
    check(m2.read32(RECORD + REC_SAVE_UI_SLOT) == 0,
          "save route: multiple saves keep the game's own slot selection")

    # Probe failure is treated as "no saves" and stays on the Main Menu.
    m3 = Machine()
    m3.write32(RECORD + REC_SAVE_OPEN_OK, 0)
    m3.set_title_state(0x10)
    m3.title_update()
    check(m3.title_state() == 0x11,
          "save route: probe failure keeps the Main Menu fallback")
    check(m3.read32(RECORD + REC_SAVE_OPENS) >= 2,
          "save route: probe failure tries system and system_backup")
    check(m3.read32(RECORD + REC_SAVE_MOUNTS) == 1 and
          m3.read32(RECORD + REC_SAVE_UNMOUNTS) == 1,
          "save route: open/read failure still unmounts its save mount")

    # A failed mount is already cleaned up by Forge. It must not try openFile
    # on an unmounted savedata:/ and must safely fall back to the Main Menu.
    m4 = Machine()
    m4.write32(RECORD + REC_SAVE_MOUNT_OK, 0)
    m4.set_title_state(0x10)
    m4.title_update()
    check(m4.title_state() == 0x11,
          "save route: mount failure keeps the Main Menu fallback")
    check(m4.read32(RECORD + REC_SAVE_MOUNTS) == 1 and
          m4.read32(RECORD + REC_SAVE_UNMOUNTS) == 0,
          "save route: mount failure does not unmount the failed mount")
    check(m4.read32(RECORD + REC_SAVE_OPENS) == 0 and
          m4.read32(RECORD + REC_SAVE_READS) == 0,
          "save route: mount failure never opens savedata:/")


def test_opening_no_fade():
    # State 0x0B is the startup notice. Its timer is cleared as well as the
    # temporary Confirm being supplied, so it advances immediately regardless
    # of the timer's units and without a physical button.
    m = Machine()
    m.set_title_state(0x0B)
    m.write32(SYSTEM + 0x6BFC, 0x1234)
    m.write32(TITLE + 0x68, 0x42F00000)  # the game's 120.0f notice timeout
    m.title_update()
    check(m.title_state() == 0x0E,
          "startup notice auto-advances into the opening sequence immediately")
    check(m.read32(RECORD + REC_TITLE_TIMER) == 0,
          "startup notice timer is cleared before the original update")
    check(m.read32(RECORD + REC_TITLE_INPUT) == (0x1234 | 0x2000),
          "startup notice sees temporary Confirm")
    check(m.read32(SYSTEM + 0x6BFC) == 0x1234,
          "player input restored after notice auto-advance")

    # A player's own Confirm is passed through unmodified.
    m2 = Machine()
    m2.set_title_state(0x0B)
    m2.write32(SYSTEM + 0x6BFC, 0x2000)
    m2.write32(TITLE + 0x68, 0x42F00000)
    m2.title_update()
    check(m2.title_state() == 0x0E,
          "player's own Confirm advances the startup notice")
    check(m2.read32(RECORD + REC_TITLE_TIMER) == 0,
          "startup notice timer is also cleared when the player presses A")
    check(m2.read32(RECORD + REC_TITLE_INPUT) == 0x2000,
          "player's Confirm is passed to the startup notice unmodified")
    check(m2.read32(SYSTEM + 0x6BFC) == 0x2000,
          "player's Confirm remains after the startup notice")

    # Fade transitions are completed through the original completion branch.
    # That sets the target immediately and still invokes the registered
    # callback, so GUI/movie hand-overs are not skipped.
    mt = Machine()
    fake_vtable = RECORD + 0x1600
    mt.write32(fake_vtable + 0x40, STUB_TRANSITION_CALLBACK)
    transition = RECORD + 0x1500
    mt.write32(transition, fake_vtable)
    for off in (0x3c, 0x40, 0x44, 0x48, 0x50):
        mt.write32(transition + off, 0xFF000000)
    mt.write32(transition + 0x54, 0)             # fade-in target: transparent
    mt.write32(transition + 0x58, 0x41F00000)    # 30.0f duration
    mt.write32(transition + 0x5c, 0)             # elapsed 0
    mt.write32(transition + 0x60, 1)             # busy
    mt.write32(transition + 0x61, 1)             # completion callback flag
    mt.write32(transition + 0x0c, 0x800)         # active fade flag
    mt.transition_update(transition)
    check(mt.read32(RECORD + REC_TRANSITION_STATUS_SEEN) == 5,
          "accelerated transition is marked busy+at-target before the original")
    check(mt.mu.mem_read(transition + 0x60, 1) == b"\x02",
          "accelerated transition is idle/completed after one update")
    for off in (0x3c, 0x40, 0x44, 0x48):
        check(mt.read32(transition + off) == 0,
              f"accelerated fade jumped current colour at +0x{off:x} to target")
    check(mt.read32(transition + 0x5c) == 0x41F00000,
          "accelerated transition elapsed time jumped to the duration")
    check(mt.read32(RECORD + REC_TRANSITION_CALLBACKS) == 1,
          "accelerated fade ran its completion callback")
    check(mt.read32(RECORD + REC_TRANSITION_CALLBACK_ARG) == transition,
          "fade completion callback received the transition object")
    check((mt.read32(transition + 0x0c) & 0x800) == 0,
          "transparent target clears the active fade flag")

    # An already-idle transition is passed through without repeating callbacks.
    mt.write32(transition + 0x60, 2)
    mt.transition_update(transition)
    check(mt.read32(RECORD + REC_TRANSITION_CALLBACKS) == 1,
          "idle transition does not repeat its completion callback")

    # A fade-out (opaque target) completes too but keeps the active 0x800 flag.
    mt2 = Machine()
    transition2 = RECORD + 0x1500
    for off in (0x3c, 0x40, 0x44, 0x48, 0x50):
        mt2.write32(transition2 + off, 0)
    mt2.write32(transition2 + 0x54, 0xFF000000)  # opaque black
    mt2.write32(transition2 + 0x58, 0x41F00000)
    mt2.write32(transition2 + 0x60, 1)
    mt2.write32(transition2 + 0x0c, 0x800)
    mt2.transition_update(transition2)
    check(mt2.mu.mem_read(transition2 + 0x60, 1) == b"\x02",
          "opening fade-out completes in one update")
    check(mt2.read32(transition2 + 0x3c) == 0xFF000000,
          "opening fade-out jumps to its opaque target colour")
    check((mt2.read32(transition2 + 0x0c) & 0x800) != 0,
          "opaque target keeps the active fade flag as the original does")

    # After boot_skip clears, transitions get the original interface only and
    # are no longer accelerated.
    mt.set_title_state(0x10)
    mt.write32(SYSTEM + 0x6BFC, 0)
    mt.title_update()  # programmatic title skip: 0x10 -> 0x11
    check(mt.title_state() == 0x11, "transition test reached Main Menu")
    mt.write32(transition + 0x60, 1)
    mt.write32(transition + 0x61, 1)
    mt.write32(transition + 0x0c, 0x800)
    mt.transition_update(transition)
    check(mt.read32(RECORD + REC_TRANSITION_STATUS_SEEN) == 1,
          "post-boot transition is not marked at-target")
    check(mt.mu.mem_read(transition + 0x60, 1) == b"\x01",
          "post-boot transition remains busy in the fake update")
    check(mt.read32(RECORD + REC_TRANSITION_CALLBACKS) == 1,
          "post-boot transition does not complete or call back")


def test_continue(m):
    fade_baseline = m.read32(RECORD + REC_FADE_CALLS)
    # Enter Continue and keep the loading transition active for this update.
    m.write32(RECORD + REC_CONTINUE_MODE, 0)
    m.write32(SYSTEM + 0x6BFC, 0x0040)
    m.set_title_state(0x13, sub=4)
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
    m.set_title_state(0x13, sub=4)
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
        if m.title_state() == 0x0F:
            # Simulate the player skipping the opening CG with A. The mod itself
            # must never auto-confirm state 0x0F.
            m.write32(SYSTEM + 0x6BFC, 0x2000)
        m.title_update()
        if m.title_state() == 0x11:
            break
    m.write32(SYSTEM + 0x6BFC, 0)
    check(m.title_state() == 0x11, "auto splash boot reaches Main Menu before timeout test")
    m.write32(RECORD + REC_FADE_BUSY_VALUE, 1)
    m.write32(RECORD + REC_CONTINUE_MODE, 1)
    m.set_title_state(0x13, sub=4)
    m.title_update()
    check(m.title_state() == 0x1D, "load transition done in timeout test")
    check(m.fade_busy() == 0, "load fast mode active before timeout")
    for _ in range(1200):
        m.on_update()
    check(m.fade_busy() == 0, "load fast mode survives through grace frames")
    for _ in range(2):
        m.on_update()
    check(m.fade_busy() == 1, "load fast mode ends after grace frames")


def test_overlay_option_gate():
    m = Machine()
    sym = m.sym
    getproc_hits = []
    m.mu.mem_write(NVN_GETPROC, asm("mov r0, #0\nbx lr", NVN_GETPROC))

    def getproc_probe(uc, address, size, user):
        if address == NVN_GETPROC:
            getproc_hits.append(address)

    m.mu.hook_add(UC_HOOK_CODE, getproc_probe, begin=NVN_GETPROC,
                  end=NVN_GETPROC + 4)
    m.write32(PLUGIN_BASE + sym["splash_texture_id"], 0x55667788)
    m.write32(PLUGIN_BASE + sym["splash_texture_id"] + 4, 0x11223344)
    m.set_title_state(0x07)
    m.write32(PLUGIN_BASE + sym["g_title_object"], TITLE)
    m.call(PLUGIN_BASE + sym["forge_onNvnInit"], NVN_GETPROC, 0x50000000, 0x60000000)
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(not getproc_hits and m.read32(RECORD + REC_REG_CALLS) == 0,
          "option OFF: NVN init does not query NVN or start overlay texture setup")
    check(m.read32(RECORD + REC_RECT_CALLS) == 0 and
          m.read32(RECORD + REC_IMG_CALLS) == 0,
          "option OFF: no overlay rectangle or image is drawn")
    check(m.read32(RECORD + REC_CARRIER_RECT) == 0 and
          m.read32(RECORD + REC_CARRIER_REG) == 0,
          "option OFF: no ImGui carrier texture is attempted")
    check(m.read32(RECORD + REC_EXT_APP_OPENS) == 0 and
          m.read32(RECORD + REC_SAVE_OPENS) == 0,
          "option OFF: no app:/ image scan or save read starts")

    enable_skip_opening_overlay(m)
    m.call(PLUGIN_BASE + sym["forge_onNvnInit"], NVN_GETPROC, 0x50000000, 0x60000000)
    check(len(getproc_hits) == 15,
          "option ON: NVN init proceeds to overlay texture setup")
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_RECT_CALLS) == 1 and
          m.read32(RECORD + REC_IMG_CALLS) == 1,
          "option ON: pre-opening overlay is drawn once the option is enabled")


def test_overlay():
    m = Machine()
    sym = m.sym
    enable_skip_opening_overlay(m)
    check("splash_texture_id" in sym, "splash_texture_id symbol present")
    check(m.read32(RECORD + REC_RECT_CALLS) == 0, "no overlay drawn before first free render")
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_RECT_CALLS) == 1,
          "overlay covers the startup black screen before the title object exists")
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
    check(m.read32(RECORD + REC_IMG_CALLS) == 1,
          "overlay image drawn once texture is registered during pre-opening black")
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
    # It stays visible through the pre-opening startup states and disappears
    # as soon as the opening CG state 0x0F is reached.
    m.set_title_state(0x07)
    m.write32(PLUGIN_BASE + sym["g_title_object"], TITLE)
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_IMG_CALLS) == 2,
          "overlay stays visible through pre-opening startup states")
    m.set_title_state(0x0E)
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_IMG_CALLS) == 3,
          "overlay remains visible on the pre-CG health-notice state 0x0E")
    m.set_title_state(0x0F)
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_IMG_CALLS) == 3,
          "overlay disappears when the opening CG state 0x0F is reached")
    m.set_title_state(0x10)
    m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_IMG_CALLS) == 3,
          "overlay is not shown on the post-CG title screen state 0x10")

    # A full post-CG path has no overlay and no Main-Menu linger.
    m2 = Machine()
    enable_skip_opening_overlay(m2)
    m2.set_title_state(0x0F)
    m2.title_update()
    check(m2.title_state() == 0x10, "overlay timing test: CG is auto-skipped by the option")
    m2.write32(SYSTEM + 0x6BFC, 0)
    m2.title_update()  # programmatic title skip -> 0x11
    check(m2.title_state() == 0x11,
          "title programmatic skip reaches Main Menu in overlay timing test")
    m2.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
    check(m2.read32(RECORD + REC_RECT_CALLS) == 0 and
          m2.read32(RECORD + REC_IMG_CALLS) == 0,
          "overlay is not shown after the CG or on the Main Menu (no linger)")


def test_overlay_viewport_aspect():
    def float_bits(value):
        return struct.unpack("<I", struct.pack("<f", value))[0]

    def bit_float(bits):
        return struct.unpack("<f", struct.pack("<I", bits))[0]

    # The texture is 16:9.  A narrower or wider viewport must receive a
    # center-cropped UV rectangle, while the destination stays the full
    # viewport so there are no bars.  The visible UV aspect must equal the
    # viewport aspect exactly (within float precision), which is what proves
    # the on-screen image is not stretched.
    for label, width, height, expected in [
        ("tablet 3040x1904", 3040, 1904,
         (3104 / 60928, 0.0, 57824 / 60928, 1.0)),
        ("ultrawide 2560x1080", 2560, 1080,
         (0.0, 5760 / 46080, 1.0, 40320 / 46080)),
    ]:
        m = Machine()
        enable_skip_opening_overlay(m)
        sym = m.sym
        m.write32(RECORD + 0x310, float_bits(width))
        m.write32(RECORD + 0x314, float_bits(height))
        m.write32(PLUGIN_BASE + sym["splash_texture_id"], 0x55667788)
        m.write32(PLUGIN_BASE + sym["splash_texture_id"] + 4, 0x11223344)
        m.call(PLUGIN_BASE + sym["forge_onImGuiFreeRender"])
        check(m.read32(RECORD + REC_IMG_CALLS) == 1 and
              m.read32(RECORD + 0x1a8) == 0 and m.read32(RECORD + 0x1ac) == 0 and
              m.read32(RECORD + 0x1b0) == float_bits(width) and
              m.read32(RECORD + 0x1b4) == float_bits(height),
              f"overlay {label}: image destination still covers the full viewport")
        got = (bit_float(m.read32(RECORD + 0x1b8)),
               bit_float(m.read32(RECORD + 0x1bc)),
               bit_float(m.read32(RECORD + 0x1f0)),
               bit_float(m.read32(RECORD + 0x1f4)))
        check(all(abs(a - b) < 1e-6 for a, b in zip(got, expected)),
              f"overlay {label}: UV rectangle is center-cropped for the viewport")
        u0, v0, u1, v1 = got
        visible_aspect = (u1 - u0) * 640.0 / ((v1 - v0) * 360.0)
        check(abs(visible_aspect - width / height) < 1e-5,
              f"overlay {label}: visible image aspect matches the viewport (no stretch)")


def test_overlay_opening():
    pre = Machine()
    enable_skip_opening_overlay(pre)
    pre.set_title_state(0x07)
    pre.write32(PLUGIN_BASE + pre.sym["g_title_object"], TITLE)
    pre.call(PLUGIN_BASE + pre.sym["forge_onImGuiFreeRender"])
    check(pre.read32(RECORD + REC_RECT_CALLS) == 1,
          "splash overlay is visible on the pre-opening startup screen")

    logo = Machine()
    enable_skip_opening_overlay(logo)
    logo.set_title_state(0x06)
    logo.write32(PLUGIN_BASE + logo.sym["g_title_object"], TITLE)
    logo.call(PLUGIN_BASE + logo.sym["forge_onImGuiFreeRender"])
    check(logo.read32(RECORD + REC_RECT_CALLS) == 1,
          "splash overlay covers the pre-opening CAPCOM/startup state 0x06")

    # The health notice (0x0E) is still before the opening CG, so it is covered.
    # It is skipped into the CG (0x0F); the overlay must disappear there.
    m = Machine()
    enable_skip_opening_overlay(m)
    m.set_title_state(0x0E, sub=0)
    m.write32(PLUGIN_BASE + m.sym["g_title_object"], TITLE)
    m.write32(SYSTEM + 0x6BFC, 0x1234)
    m.call(PLUGIN_BASE + m.sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_RECT_CALLS) == 1,
          "splash overlay covers the pre-CG health-notice state 0x0E")
    m.title_update()
    check(m.title_state() == 0x0F,
          "overlay opening test: health notice skip enters CG state 0x0F")
    m.call(PLUGIN_BASE + m.sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_RECT_CALLS) == 1 and m.read32(RECORD + REC_IMG_CALLS) == 0,
          "splash overlay is hidden during the opening CG state 0x0F")

    # The player's A skips the CG and enters title state 0x10; the overlay
    # never returns after the CG.
    m.write32(SYSTEM + 0x6BFC, 0x2000)
    m.title_update()
    check(m.title_state() == 0x10,
          "overlay opening test: player's A skips the CG into state 0x10")
    m.call(PLUGIN_BASE + m.sym["forge_onImGuiFreeRender"])
    check(m.read32(RECORD + REC_RECT_CALLS) == 1 and m.read32(RECORD + REC_IMG_CALLS) == 0,
          "splash overlay does not return after the opening CG finishes or is skipped")


def test_nvn_init():
    m = Machine()
    enable_skip_opening_overlay(m)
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
    enable_skip_opening_overlay(m)
    sym = m.sym
    m.write32(RECORD + REC_REG_SUCCESS, 0)
    m.call(PLUGIN_BASE + sym["forge_onNvnInit"], 0, 0, 0)
    check(m.read32(RECORD + REC_CARRIER_RECT) == 0,
          "carrier is not created before the direct NVN path has failed")
    m.set_title_state(0x07)
    m.write32(PLUGIN_BASE + sym["g_title_object"], TITLE)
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
    enable_skip_opening_overlay(m)
    sym = m.sym
    m.write32(RECORD + REC_REG_SUCCESS, 0)
    m.write32(RECORD + REC_CARRIER_READONLY, 1)
    m.call(PLUGIN_BASE + sym["forge_onNvnInit"], 0, 0, 0)
    m.set_title_state(0x07)
    m.write32(PLUGIN_BASE + sym["g_title_object"], TITLE)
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


def test_external_splash():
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
    memalloc_got = next(off for off, name in dynamic_imports(ELF.read_bytes()).items()
                        if name == "igMemAlloc")

    def nvn_init_with_image(image, accept_index=1, register_success=True,
                            file_names=("splash.png",), directory_open_ok=True,
                            cache=None):
        m = Machine()
        enable_skip_opening_overlay(m)
        sym = m.sym
        if cache is None:
            cache = {}
        cache.setdefault("data", None)
        cache.setdefault("writes", 0)
        cache.setdefault("pixel_writes", 0)
        cache.setdefault("pixel_reads", 0)
        cache.setdefault("calls", [])
        if not register_success:
            m.write32(RECORD + REC_REG_SUCCESS, 0)
        # The default test allocator always returns the same address. stb and
        # libwebp keep several temporary buffers alive at once, so give these
        # tests a bump allocator while leaving the other tests unchanged.
        m.mu.mem_write(STUB_BUMP_ALLOC, asm(
            "push {r4, r5, lr}\n"
            "mov r4, r0\n"
            f"movw r5, {lo16(RECORD + REC_EXT_BUMP)}\n"
            f"movt r5, {hi16(RECORD + REC_EXT_BUMP)}\n"
            "ldr r1, [r5]\n"
            "cmp r1, #0\n"
            "bne bump_have\n"
            f"movw r1, {lo16(ALLOC_BASE)}\n"
            f"movt r1, {hi16(ALLOC_BASE)}\n"
            "bump_have:\n"
            "mov r0, r1\n"
            "add r1, r1, r4\n"
            "add r1, r1, #7\n"
            "bic r1, r1, #7\n"
            "str r1, [r5]\n"
            "pop {r4, r5, pc}", STUB_BUMP_ALLOC))
        m.mu.mem_write(PLUGIN_BASE + memalloc_got, struct.pack("<I", STUB_BUMP_ALLOC))

        if image is not None:
            m.mu.mem_write(EXTIMAGE_BASE, image)
            m.write32(RECORD + REC_EXT_IMAGE_SIZE, len(image))
            m.write32(RECORD + REC_EXT_IMAGE_ADDR, EXTIMAGE_BASE)
            m.write32(RECORD + REC_EXT_IMAGE_PRESENT, 1)
            m.write32(RECORD + REC_EXT_ACCEPT_INDEX, accept_index)

        entries = []
        for name in file_names:
            raw_name = name.encode("utf-8")
            assert 0 < len(raw_name) < 0x300
            entry = bytearray(0x310)
            entry[:len(raw_name)] = raw_name
            entry[0x304] = 1  # nn::fs::DirectoryEntryType::File
            entry[0x308:0x310] = struct.pack("<q", 0)
            entries.append(bytes(entry))
        directory_calls = []

        def dir_hook(uc, address, size, user):
            if address == STUB_FS_OPEN_DIR:
                out_handle = uc.reg_read(UC_ARM_REG_R0)
                path_ptr = uc.reg_read(UC_ARM_REG_R1)
                path = bytes(uc.mem_read(path_ptr, 64)).split(b"\0", 1)[0].decode("latin1")
                directory_calls.append(("open", path))
                if directory_open_ok and path == "app:/splash":
                    uc.mem_write(out_handle, struct.pack("<I", 0x1234))
                    uc.reg_write(UC_ARM_REG_R0, 0)
                else:
                    uc.reg_write(UC_ARM_REG_R0, 1)
            elif address == STUB_FS_READ_DIR:
                out_count = uc.reg_read(UC_ARM_REG_R0)
                entries_ptr = uc.reg_read(UC_ARM_REG_R1)
                for index, entry in enumerate(entries):
                    uc.mem_write(entries_ptr + index * 0x310, entry)
                uc.mem_write(out_count, struct.pack("<q", len(entries)))
                directory_calls.append(("read", len(entries)))
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif address == STUB_FS_CLOSE_DIR:
                directory_calls.append(("close", uc.reg_read(UC_ARM_REG_R0)))
                uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        def cache_io_hook(uc, address, size, user):
            def cstr(ptr, cap=128):
                return bytes(uc.mem_read(ptr, cap)).split(b"\0", 1)[0].decode("latin1")

            if address == STUB_FS_MOUNT_SD:
                cache["calls"].append(("mount", cstr(uc.reg_read(UC_ARM_REG_R0))))
                uc.reg_write(UC_ARM_REG_R0, 0)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            if address == STUB_FS_CREATE:
                path = cstr(uc.reg_read(UC_ARM_REG_R0))
                total = uc.reg_read(UC_ARM_REG_R2) | (uc.reg_read(UC_ARM_REG_R3) << 32)
                cache["calls"].append(("create", path, total))
                if path == SPLASH_CACHE_PATH and total > 0:
                    cache["data"] = bytearray(total)
                    uc.reg_write(UC_ARM_REG_R0, 0)
                else:
                    uc.reg_write(UC_ARM_REG_R0, 1)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            if address == STUB_FS_OPEN_SD:
                out_handle = uc.reg_read(UC_ARM_REG_R0)
                path = cstr(uc.reg_read(UC_ARM_REG_R1))
                mode = uc.reg_read(UC_ARM_REG_R2)
                cache["calls"].append(("sdk_open", path, mode))
                if path == SPLASH_CACHE_PATH and mode == 2 and cache["data"] is not None:
                    uc.mem_write(out_handle, struct.pack("<I", 0x5C))
                    uc.reg_write(UC_ARM_REG_R0, 0)
                else:
                    uc.reg_write(UC_ARM_REG_R0, 2)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            if address == STUB_FS_WRITE:
                sp = uc.reg_read(UC_ARM_REG_SP)
                buf, count = struct.unpack("<II", uc.mem_read(sp, 8))
                offset = uc.reg_read(UC_ARM_REG_R2) | (uc.reg_read(UC_ARM_REG_R3) << 32)
                cache["calls"].append(("sdk_write", offset, count))
                data = cache["data"]
                if (uc.reg_read(UC_ARM_REG_R0) == 0x5C and data is not None and
                        offset + count <= len(data)):
                    data[offset:offset + count] = bytes(uc.mem_read(buf, count))
                    cache["writes"] += 1
                    if count == SPLASH_CACHE_BYTES:
                        cache["pixel_writes"] += 1
                    uc.reg_write(UC_ARM_REG_R0, 0)
                else:
                    uc.reg_write(UC_ARM_REG_R0, 1)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            if address == STUB_FS_CLOSE_SD:
                uc.reg_write(UC_ARM_REG_R0, 0)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            if address == STUB_FS_OPEN:
                path = cstr(uc.reg_read(UC_ARM_REG_R0))
                if path.startswith("sdmc:"):
                    cache["calls"].append(("forge_open", path))
                    if path == SPLASH_CACHE_PATH and cache["data"] is not None:
                        uc.mem_write(uc.reg_read(UC_ARM_REG_R2), struct.pack("<I", 0x5C))
                        uc.reg_write(UC_ARM_REG_R0, 1)
                    else:
                        uc.reg_write(UC_ARM_REG_R0, 0)
                    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                    return
            if address == STUB_FS_SIZE and uc.reg_read(UC_ARM_REG_R0) == 0x5C:
                data = cache["data"]
                if data is not None:
                    uc.mem_write(uc.reg_read(UC_ARM_REG_R1), struct.pack("<q", len(data)))
                    uc.reg_write(UC_ARM_REG_R0, 1)
                else:
                    uc.reg_write(UC_ARM_REG_R0, 0)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return
            if address == STUB_FS_READ and uc.reg_read(UC_ARM_REG_R0) == 0x5C:
                sp = uc.reg_read(UC_ARM_REG_SP)
                buf, count = struct.unpack("<II", uc.mem_read(sp, 8))
                offset = uc.reg_read(UC_ARM_REG_R2) | (uc.reg_read(UC_ARM_REG_R3) << 32)
                data = cache["data"]
                cache["calls"].append(("forge_read", offset, count))
                if data is not None and offset + count <= len(data):
                    uc.mem_write(buf, bytes(data[offset:offset + count]))
                    if count == SPLASH_CACHE_BYTES:
                        cache["pixel_reads"] += 1
                    uc.reg_write(UC_ARM_REG_R0, 1)
                else:
                    uc.reg_write(UC_ARM_REG_R0, 0)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
                return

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
        m.mu.hook_add(UC_HOOK_CODE, dir_hook, begin=STUB_FS_OPEN_DIR,
                      end=STUB_FS_CLOSE_DIR)
        # Keep the two cache-hook ranges disjoint.  STUB_FS_CLOSE moved above
        # the newer SDK write stub, so using it as the first range's end would
        # overlap the mount/sdk range and invoke the mount handler twice.
        m.mu.hook_add(UC_HOOK_CODE, cache_io_hook, begin=STUB_FS_OPEN,
                      end=STUB_FS_READ)
        m.mu.hook_add(UC_HOOK_CODE, cache_io_hook, begin=STUB_FS_MOUNT_SD,
                      end=STUB_FS_WRITE + 4)
        m.directory_calls = directory_calls
        m.splash_cache = cache
        # Covering the 640x360 canvas (230,400 bilinear pixels) is far more
        # interpreted instructions than the normal lifecycle tests.
        m.call(PLUGIN_BASE + sym["forge_onNvnInit"], NVN_GETPROC, 0x50000000, 0x60000000,
               count=200_000_000)
        return m, {c[0]: c for c in calls}

    def pixel(m, base, x, y):
        return tuple(m.mu.mem_read(base + (y * 640 + x) * 4, 4))

    for label, data, accept_index, kind, file_names in [
        ("PNG", TEST_PNG, 1, "quadrants", ("任意截图",)),
        ("WebP lossless", TEST_WEBP_LOSSLESS, 2, "quadrants",
         ("first file", "second file")),
        ("WebP lossy", TEST_WEBP_LOSSY, 1, "red", ("clip",)),
        ("JPEG", TEST_JPG, 2, "red", ("photo-01", "holiday 2026")),
        ("tall PNG", TEST_TALL_PNG, 1, "tall", ("tall")),
    ]:
        m, by_name = nvn_init_with_image(data, accept_index, file_names=file_names)
        ext = PLUGIN_BASE + m.sym["quick_external_splash_pixels"]
        check(m.read32(PLUGIN_BASE + m.sym["splash_pixels"]) == ext,
              f"external {label}: splash_pixels points at the decoded RGBA buffer")
        check(by_name["nvnMemoryPoolBuilderSetStorage"][2] == ext and
              by_name["nvnMemoryPoolBuilderSetStorage"][3] == 640 * 360 * 4,
              f"external {label}: NVN texture is built over the decoded RGBA buffer")
        check(m.read32(RECORD + REC_EXT_APP_OPENS) == accept_index,
              f"external {label}: arbitrary-name scan reaches file {accept_index} in directory order")
        check(("open", "app:/splash") in m.directory_calls and
              ("read", len(file_names)) in m.directory_calls and
              any(call[0] == "close" for call in m.directory_calls),
              f"external {label}: dedicated app:/splash folder is read and closed")
        check(m.read32(RECORD + REC_SAVE_OPENS) == 0,
              f"external {label}: app:/ image open does not look like a save probe")
        if kind == "quadrants":
            check(pixel(m, ext, 0, 0) == (255, 0, 0, 255) and
                  pixel(m, ext, 639, 0) == (0, 255, 0, 255) and
                  pixel(m, ext, 0, 359) == (0, 0, 255, 255) and
                  pixel(m, ext, 639, 359) == (255, 255, 0, 128),
                  f"external {label}: square image fills 640x360 with center-cropped quadrant corners")
            check(pixel(m, ext, 0, 180)[3] == 255 and
                  pixel(m, ext, 639, 180)[3] > 0,
                  f"external {label}: no transparent side bars remain")
        elif kind == "tall":
            check(pixel(m, ext, 0, 0) == (255, 0, 0, 255) and
                  pixel(m, ext, 639, 0) == (255, 0, 0, 255) and
                  pixel(m, ext, 0, 359) == (255, 0, 0, 255) and
                  pixel(m, ext, 639, 359) == (255, 0, 0, 255) and
                  pixel(m, ext, 320, 180) == (255, 0, 0, 255),
                  f"external {label}: overlay result: center crop removes the top green and bottom blue rows and fills the canvas")
        else:
            center = pixel(m, ext, 320, 180)
            check(center[3] == 255 and center[0] >= 250 and center[1] <= 5 and center[2] <= 5,
                  f"external {label}: solid red fills the center of the canvas")
            check(pixel(m, ext, 0, 0)[3] == 255 and
                  pixel(m, ext, 639, 0)[3] == 255 and
                  pixel(m, ext, 0, 359)[3] == 255 and
                  pixel(m, ext, 639, 359)[3] == 255,
                  f"external {label}: no transparent side bars remain")

    m, by_name = nvn_init_with_image(
        b"not an image", 1, file_names=("broken one", "broken two", "broken three"))
    embedded = PLUGIN_BASE + m.sym["splash_image_pixels"]
    check(m.read32(PLUGIN_BASE + m.sym["splash_pixels"]) == embedded and
          by_name["nvnMemoryPoolBuilderSetStorage"][2] == embedded,
          "external image failure falls back to the embedded splash")
    check(m.read32(RECORD + REC_EXT_APP_OPENS) == 3,
          "external image failure tries every file in directory order before fallback")
    check(m.read32(RECORD + REC_SAVE_OPENS) == 0,
          "failed app:/ image probing does not touch the save-probe counters")

    m, by_name = nvn_init_with_image(
        TEST_PNG, file_names=("ignored",), directory_open_ok=False)
    embedded = PLUGIN_BASE + m.sym["splash_image_pixels"]
    check(m.read32(PLUGIN_BASE + m.sym["splash_pixels"]) == embedded and
          m.read32(RECORD + REC_EXT_APP_OPENS) == 0 and
          ("open", "app:/splash") in m.directory_calls,
          "missing/unreadable app:/splash falls back to embedded without scanning another folder")

    # This is the route the actual Android Forge 2.0.0 build takes:
    # forge_graphics_registerTexture returns 0, so the overlay uses an ImGui
    # texture carrier which must copy the externally decoded pixels.
    m, by_name = nvn_init_with_image(TEST_PNG, register_success=False,
                                     file_names=("carrier",))
    ext = PLUGIN_BASE + m.sym["quick_external_splash_pixels"]
    check(m.read32(RECORD + REC_REG_CALLS) == 1 and
          m.read32(RECORD + REC_CARRIER_RECT) == 0,
          "external image + failed NVN registration waits for the ImGui carrier")
    m.set_title_state(0x07)
    m.write32(PLUGIN_BASE + m.sym["g_title_object"], TITLE)
    m.call(PLUGIN_BASE + m.sym["forge_onImGuiFreeRender"], count=20_000_000)
    carrier = m.read32(RECORD + REC_CARRIER_PIXELS)
    check(carrier != 0 and m.read32(RECORD + REC_CARRIER_REG) == 1 and
          m.read32(RECORD + REC_IMG_CALLS) == 1,
          "external image + failed NVN registration registers and draws the carrier")
    check(bytes(m.mu.mem_read(carrier, 640 * 360 * 4)) ==
          bytes(m.mu.mem_read(ext, 640 * 360 * 4)),
          "ImGui carrier copies the externally decoded 640x360 RGBA image")

    # Persistent thumbnail cache: keyed by the original file's content
    # (FNV-1a 32 + source size), never by its name.  A hit still reads and
    # hashes the source but must not decode it or rewrite the cache.
    cache = {}
    m, _ = nvn_init_with_image(TEST_PNG, file_names=("photo",), cache=cache)
    check(cache["data"] is not None and len(cache["data"]) == 28 + SPLASH_CACHE_BYTES and
          cache["pixel_writes"] == 1,
          "cache: first successful decode stores header and 640x360 thumbnail")
    check(m.read32(RECORD + REC_SAVE_OPENS) == 0 and
          m.read32(RECORD + REC_SAVE_MOUNTS) == 0,
          "cache: thumbnail store uses app-private sdmc, never savedata")
    ext = PLUGIN_BASE + m.sym["quick_external_splash_pixels"]
    cached_pixels = bytes(m.mu.mem_read(ext, SPLASH_CACHE_BYTES))
    check(tuple(cached_pixels[:4]) == (255, 0, 0, 255),
          "cache: stored thumbnail contains the decoded image pixels")

    cache["pixel_reads"] = 0
    cache_writes = cache["writes"]
    m, _ = nvn_init_with_image(TEST_PNG, file_names=("photo",), cache=cache)
    ext = PLUGIN_BASE + m.sym["quick_external_splash_pixels"]
    check(cache["pixel_reads"] == 1 and cache["writes"] == cache_writes and
          bytes(m.mu.mem_read(ext, SPLASH_CACHE_BYTES)) == cached_pixels,
          "cache: unchanged content hits without decoding or rewriting")

    cache["pixel_reads"] = 0
    cache_writes = cache["writes"]
    m, _ = nvn_init_with_image(TEST_PNG, file_names=("renamed-photo",), cache=cache)
    check(cache["pixel_reads"] == 1 and cache["writes"] == cache_writes,
          "cache: same content under a different filename still hits")

    cache["pixel_reads"] = 0
    cache_writes = cache["writes"]
    m, _ = nvn_init_with_image(TEST_JPG, file_names=("photo",), cache=cache)
    ext = PLUGIN_BASE + m.sym["quick_external_splash_pixels"]
    center = tuple(m.mu.mem_read(ext + (180 * 640 + 320) * 4, 4))
    check(cache["pixel_reads"] == 0 and cache["writes"] > cache_writes and
          center[3] == 255 and center[0] >= 250 and center[1] <= 5 and center[2] <= 5,
          "cache: same filename with changed content misses, decodes and rewrites")

    cache["pixel_reads"] = 0
    cache_writes = cache["writes"]
    m, _ = nvn_init_with_image(TEST_JPG, file_names=("another-name",), cache=cache)
    check(cache["pixel_reads"] == 1 and cache["writes"] == cache_writes,
          "cache: refreshed content hits under a different filename")


def main():
    check(ELF.is_file(), "built ELF exists")
    test_startup_07()
    test_capcom_logo()
    test_health_notice_skip()
    test_cg_not_autoskip()
    test_skip_opening_option()
    test_skip_opening_persistence()
    test_title_direct_skip()
    test_branch_detour()
    test_continue_branch_detour()
    test_charselect_branch_detour()
    test_save_route()
    test_opening_no_fade()
    test_overlay_option_gate()
    test_overlay()
    test_overlay_viewport_aspect()
    test_overlay_opening()
    test_nvn_init()
    test_external_splash()
    test_fallback_overlay()
    test_fallback_readonly()
    m = Machine()
    # Full normal startup path through the preserved opening CG. The mod never
    # auto-skips 0x0F; simulate the player's A to skip the CG, then the title
    # screen 0x10 is skipped programmatically without input.
    m.set_title_state(0x00)
    for _ in range(200):
        if m.title_state() == 0x0F:
            m.write32(SYSTEM + 0x6BFC, 0x2000)
        m.title_update()
        if m.title_state() == 0x11:
            break
    m.write32(SYSTEM + 0x6BFC, 0)
    check(m.title_state() == 0x11, "normal boot path reaches Main Menu within a few updates")
    check(m.read32(SYSTEM + 0x6BFC) == 0, "player input mask unchanged by auto boot")
    check(m.read32(RECORD + REC_FADE_CALLS) > 0,
          "full boot fade queries passed through to the original")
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
