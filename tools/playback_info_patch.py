#!/usr/bin/env python3
"""Offline playback-info screen patch generator for DC04U v3.76 firmware.

This module builds a deterministic, same-size CPU-section patch for the
compact-font v5 playback-info screen. It uses the firmware's existing compact
font (selector 2, table ``0x1A9B4``, 8-pixel advance, 16-row cell), the
observed playback state fields, and explicit ``--`` placeholders for
unavailable values. It also gates the volume OSD redraw/open call sites so
volume keys redraw the playback-info screen when that screen is active while
preserving the original volume OSD on other screens. Image generation,
checksum updates, validation, and manifest provenance are delegated to
``dc04u_firmware_patch.py``; candidates are always written into a fresh
temporary directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile

import dc04u_firmware as fw
import dc04u_firmware_patch as fw_patch

EXPECTED_SOURCE_SHA256 = (
    "fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed"
)
EXPECTED_SOURCE_SIZE = 621008

CPU_LOAD_BASE = 0x48000000
CPU_ENTRY_COMPACT = 0x48005940
CPU_ENTRY_EXTENDED = 0x48005ADC
ENTRY_COMPACT_FILE_OFFSET = 0x5940
ENTRY_EXTENDED_FILE_OFFSET = 0x5ADC

ORIGINAL_COMPACT_ENTRY_HEX = "011106ce"
ORIGINAL_EXTENDED_ENTRY_HEX = "797106d6"

CAVE_START_FILE_OFFSET = 0x191EB
CAVE_END_FILE_OFFSET = 0x19FFF  # inclusive
CAVE_START_VADDR = CPU_LOAD_BASE + CAVE_START_FILE_OFFSET
CAVE_CODE_FILE_OFFSET = 0x191EC  # 4-byte aligned inside the zero cave
CAVE_CODE_VADDR = CPU_LOAD_BASE + CAVE_CODE_FILE_OFFSET

# Display geometry, font selection, and shared helpers.
SCREEN_WIDTH = 160
SCREEN_HEIGHT = 80
HELPER_FILL_RECT = 0x480042A4
HELPER_SET_COLOR = 0x48004088
HELPER_SET_ROTATION = 0x48004090
HELPER_SELECT_FONT = 0x480040D0
HELPER_DRAW_TEXT = 0x48004C54
HELPER_STRING_WIDTH = 0x48004258
HELPER_FORMAT_INT = 0x48007648
HELPER_FRAME_RECT = 0x48004548
HELPER_PLAYBACK_REDRAW = 0x48005558
HELPER_VOLUME_HANDLER = 0x480077F8
HELPER_VOLUME_OPEN = 0x480077B0
HELPER_VOLUME_OSD = 0x480076AC
HELPER_BACKLIGHT_ON = 0x48004068
VOLUME_KEY_EPILOGUE = 0x48005164
FONT_COMPACT = 2  # 0x40D0 selector 2 -> compact table 0x1A9B4/stride 16
FONT2_ADVANCE = 8
FONT2_ROWS = 16

# Existing firmware strings/tables reused in place.
STR_VOL_ADDR = 0x4801A6A0
STR_PCM_ADDR = 0x4801A6A4
STR_DSD_ADDR = 0x4801A6B0
FILTER_TABLE_ADDR = 0x4801A624
FILTER_STRIDE = 5
FILTER_COUNT = 5
RATE_TABLE_PCM_ADDR = 0x4801A6FC
RATE_TABLE_DOP_ADDR = 0x4801A6BC
RATE_TABLE_DSD_ADDR = 0x4801A6DC
RATE_STRIDE = 8
RATE_COUNT_PCM = 10
RATE_COUNT_DOP = 4
RATE_COUNT_DSD = 4

# Playback state and settings sources.
STATE_BASE_ADDR = 0x00114394
CONFIG_POINTER_OFFSET = 12
FORMAT_OFFSET = 24
RATE_INDEX_OFFSET = 25
BIT_DEPTH_ADDR = 0x001143D8
GAIN_TABLE_RAM_ADDR = 0x001004D8
GAIN_STRIDE = 2
GAIN_COUNT = 3
VOLUME_MAX = 100

# Flat RGB565 palette approximating the approved v3 mockup.
COLOR_BACKGROUND = 0x0821  # ~#070605
COLOR_MUTED = 0x8C0E  # ~#8A8172
COLOR_WARM_WHITE = 0xF75B  # ~#F3EBDD
COLOR_AMBER = 0xFD80  # ~#FFB000
COLOR_PALE_BLUE = 0xBEDD  # ~#B9D9E8
COLOR_DIVIDER = 0x2943  # ~#2F281E
COLOR_BAR_BACKGROUND = 0x2103  # ~#242018

# Compact-font v5 layout on 160x80 using selector 2 (table 0x1A9B4, 8-pixel
# fixed advance, 8-pixel-wide x 16-row cell). Used glyph ink stays in cell
# rows 3..11 (only '/' in LL/F and LL/S reaches row 12). Margins x=4..156.
MARGIN_LEFT = 4
MARGIN_RIGHT = 156
ROW_HEADER_Y = 1  # format left, filter right; ink rows 4..12/13
ROW_LABELS_Y = 19  # RATE, BIT DEPTH; ink rows 22..30
ROW_VALUES_Y = 33  # rate, bit depth; ink rows 36..44
ROW_BOTTOM_LABELS_Y = 52  # GAIN/value, VOL/value; ink rows 55..63
RULE_HEADER_Y = 17  # 1 px divider in the row 0/1 gap
RULE_MID_Y = 50  # 1 px divider in the row 2/3 gap
BIT_DEPTH_LABEL_X = MARGIN_RIGHT - len("BIT DEPTH") * FONT2_ADVANCE  # 84
FORMAT_X = MARGIN_LEFT
GAIN_LABEL_X = 4
GAIN_VALUE_X = 44
VOL_LABEL_X = 84
VOLUME_BAR_X0 = 84
VOLUME_BAR_X1 = 156
VOLUME_BAR_Y0 = 69
VOLUME_BAR_Y1 = 74  # 5 px bar rows 69..73, 6 px bottom margin
VOLUME_BAR_WIDTH = VOLUME_BAR_X1 - VOLUME_BAR_X0  # 72
VOLUME_BAR_SEGMENTS = (102, 120, 138)

# Volume-handler call sites retargeted to the gated cave stubs.
VOLUME_UP_CALL_FILE_OFFSET = 0x7830
VOLUME_DOWN_CALL_FILE_OFFSET = 0x7864
VOLUME_OPEN_CALL_1_FILE_OFFSET = 0x516C
VOLUME_OPEN_CALL_2_FILE_OFFSET = 0x5184
ORIGINAL_VOLUME_UP_CALL_HEX = "eff0dfe7"
ORIGINAL_VOLUME_DOWN_CALL_HEX = "eff09fe4"
ORIGINAL_VOLUME_OPEN_CALL_1_HEX = "ef204064"
ORIGINAL_VOLUME_OPEN_CALL_2_HEX = "ef20c062"

# New ASCII strings stored in the verified CPU zero cave.
CAVE_STRINGS: tuple[tuple[str, bytes], ...] = (
    ("RATE", b"RATE\x00"),
    ("BIT_DEPTH", b"BIT DEPTH\x00"),
    ("GAIN", b"GAIN\x00"),
    ("BIT_16", b"16-BIT\x00"),
    ("BIT_24", b"24-BIT\x00"),
    ("BIT_32", b"32-BIT\x00"),
    ("PLACEHOLDER", b"--\x00"),
)
PLACEHOLDER_TEXT = "--"

_REGISTERS = {
    "zero": 0,
    "ra": 1,
    "sp": 2,
    "t0": 5,
    "t1": 6,
    "t2": 7,
    "t3": 28,
    "t4": 29,
    "t5": 30,
    "t6": 31,
    "s0": 8,
    "s1": 9,
    "a0": 10,
    "a1": 11,
    "a2": 12,
    "a3": 13,
    "a4": 14,
    "a5": 15,
    "s2": 18,
    "s3": 19,
    "s4": 20,
    "s5": 21,
}


def _r(name: str) -> int:
    return _REGISTERS[name]


def _encode_i(opcode: int, rd: int, funct3: int, rs1: int, imm: int) -> int:
    if not -2048 <= imm <= 2047:
        raise ValueError(f"Immediate out of 12-bit signed range: {imm}")
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode


def _encode_s(funct3: int, rs1: int, rs2: int, imm: int) -> int:
    if not -2048 <= imm <= 2047:
        raise ValueError(f"Store immediate out of range: {imm}")
    value = imm & 0xFFF
    return (
        ((value >> 5) << 25)
        | (rs2 << 20)
        | (rs1 << 15)
        | (funct3 << 12)
        | ((value & 0x1F) << 7)
        | 0x23
    )


def _encode_b(funct3: int, rs1: int, rs2: int, offset: int) -> int:
    if offset % 2:
        raise ValueError("Branch offset must be even")
    if not -4096 <= offset <= 4094:
        raise ValueError(f"Branch offset out of range: {offset}")
    return (
        (((offset >> 12) & 1) << 31)
        | (((offset >> 5) & 0x3F) << 25)
        | (rs2 << 20)
        | (rs1 << 15)
        | (funct3 << 12)
        | (((offset >> 1) & 0xF) << 8)
        | (((offset >> 11) & 1) << 7)
        | 0x63
    )


def _encode_j(rd: int, offset: int) -> int:
    if offset % 2:
        raise ValueError("JAL offset must be even")
    if not -(1 << 20) <= offset <= (1 << 20) - 2:
        raise ValueError(f"JAL offset out of range: {offset}")
    return (
        (((offset >> 20) & 1) << 31)
        | (((offset >> 1) & 0x3FF) << 21)
        | (((offset >> 11) & 1) << 20)
        | (((offset >> 12) & 0xFF) << 12)
        | (rd << 7)
        | 0x6F
    )


def _encode_u(opcode: int, rd: int, upper20: int) -> int:
    return ((upper20 & 0xFFFFF) << 12) | (rd << 7) | opcode


def _encode_r(funct7: int, funct3: int, rd: int, rs1: int, rs2: int) -> int:
    return (funct7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | 0x33


def _split_constant(value: int) -> tuple[int, int]:
    value &= 0xFFFFFFFF
    if value >= 0x80000000:
        signed = value - 0x100000000
    else:
        signed = value
    if -2048 <= signed <= 2047:
        return 0, signed
    hi = ((value + 0x800) >> 12) & 0xFFFFF
    hi_value = (hi << 12) & 0xFFFFFFFF
    if hi_value >= 0x80000000:
        hi_value -= 0x100000000
    lo = signed - hi_value
    if not -2048 <= lo <= 2047:
        raise ValueError(f"Unable to split constant {value:#x}")
    return hi, lo


class _Assembler:
    """Small deterministic standard-RV32I/M assembler for the cave code."""

    def __init__(self, base_address: int) -> None:
        self.base = base_address
        self.words: list[int] = []
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[str, object]] = []

    @property
    def pc(self) -> int:
        return self.base + 4 * len(self.words)

    def label(self, name: str) -> None:
        if name in self.labels:
            raise ValueError(f"Duplicate label {name}")
        self.labels[name] = self.pc

    def add_external_label(self, name: str, address: int) -> None:
        if name in self.labels and self.labels[name] != address:
            raise ValueError(f"Conflicting label {name}")
        self.labels[name] = address

    def emit(self, word: int) -> None:
        self.words.append(word & 0xFFFFFFFF)

    def addi(self, rd: str, rs1: str, imm: int) -> None:
        self.emit(_encode_i(0x13, _r(rd), 0, _r(rs1), imm))

    def andi(self, rd: str, rs1: str, imm: int) -> None:
        self.emit(_encode_i(0x13, _r(rd), 7, _r(rs1), imm))

    def ori(self, rd: str, rs1: str, imm: int) -> None:
        self.emit(_encode_i(0x13, _r(rd), 6, _r(rs1), imm))

    def li(self, rd: str, value: int) -> None:
        hi, lo = _split_constant(value)
        if hi == 0:
            self.addi(rd, "zero", lo)
            return
        self.emit(_encode_u(0x37, _r(rd), hi))
        if lo:
            self.addi(rd, rd, lo)

    def li_label(self, rd: str, label: str) -> None:
        index = len(self.words)
        self.emit(_encode_u(0x37, _r(rd), 0))
        self.addi(rd, rd, 0)
        self.fixups.append(("abs", (index, _r(rd), label)))

    def lbu(self, rd: str, rs1: str, imm: int) -> None:
        self.emit(_encode_i(0x03, _r(rd), 4, _r(rs1), imm))

    def lhu(self, rd: str, rs1: str, imm: int) -> None:
        self.emit(_encode_i(0x03, _r(rd), 5, _r(rs1), imm))

    def lw(self, rd: str, rs1: str, imm: int) -> None:
        self.emit(_encode_i(0x03, _r(rd), 2, _r(rs1), imm))

    def sb(self, rs2: str, rs1: str, imm: int) -> None:
        self.emit(_encode_s(0, _r(rs1), _r(rs2), imm))

    def sw(self, rs2: str, rs1: str, imm: int) -> None:
        self.emit(_encode_s(2, _r(rs1), _r(rs2), imm))

    def mv(self, rd: str, rs1: str) -> None:
        self.addi(rd, rs1, 0)

    def add(self, rd: str, rs1: str, rs2: str) -> None:
        self.emit(_encode_r(0, 0, _r(rd), _r(rs1), _r(rs2)))

    def sub(self, rd: str, rs1: str, rs2: str) -> None:
        self.emit(_encode_r(0x20, 0, _r(rd), _r(rs1), _r(rs2)))

    def slli(self, rd: str, rs1: str, shamt: int) -> None:
        self.emit(_encode_i(0x13, _r(rd), 1, _r(rs1), shamt))

    def mul(self, rd: str, rs1: str, rs2: str) -> None:
        self.emit(_encode_r(1, 0, _r(rd), _r(rs1), _r(rs2)))

    def divu(self, rd: str, rs1: str, rs2: str) -> None:
        self.emit(_encode_r(1, 5, _r(rd), _r(rs1), _r(rs2)))

    def _branch(self, funct3: int, rs1: str, rs2: str, label: str) -> None:
        index = len(self.words)
        self.emit(_encode_b(funct3, _r(rs1), _r(rs2), 0))
        self.fixups.append(("branch", (index, label)))

    def beq(self, rs1: str, rs2: str, label: str) -> None:
        self._branch(0, rs1, rs2, label)

    def bne(self, rs1: str, rs2: str, label: str) -> None:
        self._branch(1, rs1, rs2, label)

    def blt(self, rs1: str, rs2: str, label: str) -> None:
        self._branch(4, rs1, rs2, label)

    def bgeu(self, rs1: str, rs2: str, label: str) -> None:
        self._branch(7, rs1, rs2, label)

    def bltu(self, rs1: str, rs2: str, label: str) -> None:
        self._branch(6, rs1, rs2, label)

    def bltz(self, rs1: str, label: str) -> None:
        self.blt(rs1, "zero", label)

    def j(self, label: str) -> None:
        index = len(self.words)
        self.emit(_encode_j(0, 0))
        self.fixups.append(("jal", (index, 0, label)))

    def call_label(self, rd: str, label: str) -> None:
        index = len(self.words)
        self.emit(_encode_j(_r(rd), 0))
        self.fixups.append(("jal", (index, _r(rd), label)))

    def call_abs(self, rd: str, target: int) -> None:
        offset = target - self.pc
        self.emit(_encode_j(_r(rd), offset))

    def jalr(self, rd: str, rs1: str, imm: int) -> None:
        self.emit(_encode_i(0x67, _r(rd), 0, _r(rs1), imm))

    def finalize(self) -> bytes:
        resolved = list(self.words)
        for kind, payload in self.fixups:
            if kind == "branch":
                (index, label) = payload
                offset = self.labels[label] - (self.base + 4 * index)
                funct3 = (resolved[index] >> 12) & 7
                rs1 = (resolved[index] >> 15) & 31
                rs2 = (resolved[index] >> 20) & 31
                resolved[index] = _encode_b(funct3, rs1, rs2, offset)
            elif kind == "jal":
                (index, rd, label) = payload
                offset = self.labels[label] - (self.base + 4 * index)
                resolved[index] = _encode_j(rd, offset)
            elif kind == "abs":
                (index, rd, label) = payload
                address = self.labels[label]
                hi, lo = _split_constant(address)
                if hi == 0:
                    raise ValueError(f"Absolute label {label} unexpectedly fits 12 bits")
                resolved[index] = _encode_u(0x37, rd, hi)
                resolved[index + 1] = _encode_i(0x13, rd, 0, rd, lo)
            else:  # pragma: no cover - internal guard
                raise ValueError(f"Unknown fixup kind {kind}")
        return b"".join(word.to_bytes(4, "little") for word in resolved)


def _build_code() -> tuple[bytes, dict[str, int], dict[str, int], dict[str, bytes], int]:
    """Assemble the renderer, entry/volume stubs, and strings in the cave."""
    asm = _Assembler(CAVE_CODE_VADDR)
    asm.add_external_label("H_FILL", HELPER_FILL_RECT)
    asm.add_external_label("H_COLOR", HELPER_SET_COLOR)
    asm.add_external_label("H_ROT", HELPER_SET_ROTATION)
    asm.add_external_label("H_FONT", HELPER_SELECT_FONT)
    asm.add_external_label("H_TEXT", HELPER_DRAW_TEXT)
    asm.add_external_label("H_WIDTH", HELPER_STRING_WIDTH)
    asm.add_external_label("H_FMT", HELPER_FORMAT_INT)
    asm.add_external_label("H_FRAME", HELPER_FRAME_RECT)
    asm.add_external_label("H_REDRAW", HELPER_PLAYBACK_REDRAW)
    asm.add_external_label("H_VOL_HANDLER", HELPER_VOLUME_HANDLER)
    asm.add_external_label("H_VOL_OPEN", HELPER_VOLUME_OPEN)
    asm.add_external_label("H_VOL_OSD", HELPER_VOLUME_OSD)
    asm.add_external_label("H_BACKLIGHT", HELPER_BACKLIGHT_ON)
    asm.add_external_label("VOL_KEY_EPILOGUE", VOLUME_KEY_EPILOGUE)

    # Extended-path entry side effect: original 0x5ADC writes state+1 = 100.
    asm.label("EXT_STUB")
    asm.li("a5", STATE_BASE_ADDR)
    asm.li("a4", 100)
    asm.sb("a4", "a5", 1)
    asm.j("COMMON")

    asm.label("COMMON")
    asm.addi("sp", "sp", -64)
    asm.sw("ra", "sp", 60)
    asm.sw("s0", "sp", 56)
    asm.sw("s1", "sp", 52)
    asm.sw("s2", "sp", 48)
    asm.sw("s3", "sp", 44)
    asm.sw("s4", "sp", 40)

    # Clear the full 160x80 display to the flat near-black background.
    asm.li("a4", COLOR_BACKGROUND)
    asm.li("a3", SCREEN_HEIGHT)
    asm.li("a2", SCREEN_WIDTH)
    asm.li("a1", 0)
    asm.li("a0", 0)
    asm.call_label("ra", "H_FILL")

    # Force horizontal paint state and select the compact 8x16 font (selector 2).
    asm.li("a0", 0)
    asm.call_label("ra", "H_ROT")
    asm.li("a0", FONT_COMPACT)
    asm.call_label("ra", "H_FONT")

    # Playback state base and nested config pointer.
    asm.li("s0", STATE_BASE_ADDR)
    asm.lw("s1", "s0", CONFIG_POINTER_OFFSET)

    # Muted labels and filter token (right-aligned to the right margin).
    asm.li("a0", COLOR_MUTED)
    asm.call_label("ra", "H_COLOR")

    asm.li_label("s2", "STR_PLACEHOLDER")
    asm.beq("s1", "zero", "FILTER_RIGHT")
    asm.lbu("t0", "s1", 4)
    asm.li("t1", FILTER_COUNT)
    asm.bgeu("t0", "t1", "FILTER_RIGHT")
    asm.li("t2", FILTER_TABLE_ADDR)
    asm.slli("t3", "t0", 2)
    asm.add("t3", "t3", "t0")
    asm.add("s2", "t2", "t3")

    asm.label("FILTER_RIGHT")
    asm.mv("a0", "s2")
    asm.call_label("ra", "H_WIDTH")
    asm.li("t0", MARGIN_RIGHT)
    asm.sub("a0", "t0", "a0")
    asm.mv("a2", "s2")
    asm.li("a1", ROW_HEADER_Y)
    asm.call_label("ra", "H_TEXT")

    asm.li_label("a2", "STR_RATE")
    asm.li("a1", ROW_LABELS_Y)
    asm.li("a0", MARGIN_LEFT)
    asm.call_label("ra", "H_TEXT")

    asm.li_label("a2", "STR_BIT_DEPTH")
    asm.li("a1", ROW_LABELS_Y)
    asm.li("a0", BIT_DEPTH_LABEL_X)
    asm.call_label("ra", "H_TEXT")

    asm.li_label("a2", "STR_GAIN")
    asm.li("a1", ROW_BOTTOM_LABELS_Y)
    asm.li("a0", GAIN_LABEL_X)
    asm.call_label("ra", "H_TEXT")

    asm.li("a2", STR_VOL_ADDR)
    asm.li("a1", ROW_BOTTOM_LABELS_Y)
    asm.li("a0", VOL_LABEL_X)
    asm.call_label("ra", "H_TEXT")

    # Flat 1 px divider rules drawn in the row gaps.
    asm.li("a4", COLOR_DIVIDER)
    asm.li("a3", RULE_HEADER_Y + 1)
    asm.li("a2", MARGIN_RIGHT)
    asm.li("a1", RULE_HEADER_Y)
    asm.li("a0", MARGIN_LEFT)
    asm.call_label("ra", "H_FILL")

    asm.li("a4", COLOR_DIVIDER)
    asm.li("a3", RULE_MID_Y + 1)
    asm.li("a2", MARGIN_RIGHT)
    asm.li("a1", RULE_MID_Y)
    asm.li("a0", MARGIN_LEFT)
    asm.call_label("ra", "H_FILL")

    # Select rate and format strings from state+24 format / state+25 index.
    asm.li_label("s2", "STR_PLACEHOLDER")
    asm.li_label("s3", "STR_PLACEHOLDER")
    asm.lbu("t0", "s0", FORMAT_OFFSET)
    asm.lbu("t1", "s0", RATE_INDEX_OFFSET)
    asm.li("t2", 1)
    asm.beq("t0", "t2", "FMT_PCM")
    asm.li("t2", 2)
    asm.beq("t0", "t2", "FMT_DOP")
    asm.li("t2", 3)
    asm.beq("t0", "t2", "FMT_DSD")
    asm.j("FMT_DONE")

    asm.label("FMT_PCM")
    asm.li("s3", STR_PCM_ADDR)
    asm.li("t2", RATE_COUNT_PCM)
    asm.bgeu("t1", "t2", "FMT_DONE")
    asm.li("t2", RATE_TABLE_PCM_ADDR)
    asm.slli("t3", "t1", 3)
    asm.add("s2", "t2", "t3")
    asm.j("FMT_DONE")

    asm.label("FMT_DOP")
    asm.li("s3", STR_DSD_ADDR)
    asm.li("t2", RATE_COUNT_DOP)
    asm.bgeu("t1", "t2", "FMT_DONE")
    asm.li("t2", RATE_TABLE_DOP_ADDR)
    asm.slli("t3", "t1", 3)
    asm.add("s2", "t2", "t3")
    asm.j("FMT_DONE")

    asm.label("FMT_DSD")
    asm.li("s3", STR_DSD_ADDR)
    asm.li("t2", RATE_COUNT_DSD)
    asm.bgeu("t1", "t2", "FMT_DONE")
    asm.li("t2", RATE_TABLE_DSD_ADDR)
    asm.slli("t3", "t1", 3)
    asm.add("s2", "t2", "t3")

    asm.label("FMT_DONE")
    asm.li("a0", COLOR_WARM_WHITE)
    asm.call_label("ra", "H_COLOR")
    asm.mv("a2", "s2")
    asm.li("a1", ROW_VALUES_Y)
    asm.li("a0", MARGIN_LEFT)
    asm.call_label("ra", "H_TEXT")

    asm.li("a0", COLOR_PALE_BLUE)
    asm.call_label("ra", "H_COLOR")
    asm.mv("a2", "s3")
    asm.li("a1", ROW_HEADER_Y)
    asm.li("a0", FORMAT_X)
    asm.call_label("ra", "H_TEXT")

    # Bit depth is only meaningful for PCM (format 1); DoP/DSD/unknown formats
    # show "--" regardless of 0x1143D8 because format updates do not rewrite it.
    asm.li_label("s2", "STR_PLACEHOLDER")
    asm.lbu("t0", "s0", FORMAT_OFFSET)
    asm.li("t1", 1)
    asm.bne("t0", "t1", "BD_DRAW")
    # For PCM, show 16/24/32 from 0x1143D8; anything else -> "--".
    asm.li("t0", BIT_DEPTH_ADDR)
    asm.lw("t1", "t0", 0)
    asm.li("t2", 16)
    asm.beq("t1", "t2", "BD_16")
    asm.li("t2", 24)
    asm.beq("t1", "t2", "BD_24")
    asm.li("t2", 32)
    asm.beq("t1", "t2", "BD_32")
    asm.j("BD_DRAW")
    asm.label("BD_16")
    asm.li_label("s2", "STR_BIT_16")
    asm.j("BD_DRAW")
    asm.label("BD_24")
    asm.li_label("s2", "STR_BIT_24")
    asm.j("BD_DRAW")
    asm.label("BD_32")
    asm.li_label("s2", "STR_BIT_32")

    asm.label("BD_DRAW")
    asm.li("a0", COLOR_AMBER)
    asm.call_label("ra", "H_COLOR")
    asm.mv("a0", "s2")
    asm.call_label("ra", "H_WIDTH")
    asm.li("t0", MARGIN_RIGHT)
    asm.sub("a0", "t0", "a0")
    asm.mv("a2", "s2")
    asm.li("a1", ROW_VALUES_Y)
    asm.call_label("ra", "H_TEXT")

    # Active gain/amp mode from config+7 via existing L/M/H table -> "--".
    asm.li_label("s2", "STR_PLACEHOLDER")
    asm.beq("s1", "zero", "GAIN_DRAW")
    asm.lbu("t0", "s1", 7)
    asm.li("t1", GAIN_COUNT)
    asm.bgeu("t0", "t1", "GAIN_DRAW")
    asm.li("t2", GAIN_TABLE_RAM_ADDR)
    asm.slli("t3", "t0", 1)
    asm.add("s2", "t2", "t3")

    asm.label("GAIN_DRAW")
    asm.li("a0", COLOR_WARM_WHITE)
    asm.call_label("ra", "H_COLOR")
    asm.mv("a2", "s2")
    asm.li("a1", ROW_BOTTOM_LABELS_Y)
    asm.li("a0", GAIN_VALUE_X)
    asm.call_label("ra", "H_TEXT")

    # Volume from config+14: 0..100 valid, anything else -> "--" / empty bar.
    asm.li("s4", -1)
    asm.beq("s1", "zero", "VOL_SELECTED")
    asm.lbu("t0", "s1", 14)
    asm.li("t1", VOLUME_MAX)
    asm.bltu("t1", "t0", "VOL_SELECTED")
    asm.mv("s4", "t0")

    asm.label("VOL_SELECTED")
    asm.li("a0", COLOR_WARM_WHITE)
    asm.call_label("ra", "H_COLOR")
    asm.bltz("s4", "VOL_PLACEHOLDER")
    asm.mv("a0", "s4")
    asm.addi("a1", "sp", 0)
    asm.call_label("ra", "H_FMT")
    asm.addi("s2", "sp", 0)
    asm.mv("a0", "s2")
    asm.call_label("ra", "H_WIDTH")
    asm.li("t0", MARGIN_RIGHT)
    asm.sub("a0", "t0", "a0")
    asm.mv("a2", "s2")
    asm.li("a1", ROW_BOTTOM_LABELS_Y)
    asm.call_label("ra", "H_TEXT")
    asm.j("VOL_BAR")

    asm.label("VOL_PLACEHOLDER")
    asm.li_label("s2", "STR_PLACEHOLDER")
    asm.mv("a0", "s2")
    asm.call_label("ra", "H_WIDTH")
    asm.li("t0", MARGIN_RIGHT)
    asm.sub("a0", "t0", "a0")
    asm.mv("a2", "s2")
    asm.li("a1", ROW_BOTTOM_LABELS_Y)
    asm.call_label("ra", "H_TEXT")

    asm.label("VOL_BAR")
    asm.li("a4", COLOR_BAR_BACKGROUND)
    asm.li("a3", VOLUME_BAR_Y1)
    asm.li("a2", VOLUME_BAR_X1)
    asm.li("a1", VOLUME_BAR_Y0)
    asm.li("a0", VOLUME_BAR_X0)
    asm.call_label("ra", "H_FILL")

    asm.bltz("s4", "VOL_SEGMENTS")
    asm.li("t0", VOLUME_BAR_WIDTH)
    asm.mul("t1", "s4", "t0")
    asm.li("t0", VOLUME_MAX)
    asm.divu("t1", "t1", "t0")
    asm.beq("t1", "zero", "VOL_SEGMENTS")
    asm.li("a4", COLOR_AMBER)
    asm.li("a3", VOLUME_BAR_Y1)
    asm.li("a1", VOLUME_BAR_Y0)
    asm.li("a0", VOLUME_BAR_X0)
    asm.add("a2", "a0", "t1")
    asm.call_label("ra", "H_FILL")

    asm.label("VOL_SEGMENTS")
    for x in VOLUME_BAR_SEGMENTS:
        asm.li("a4", COLOR_BACKGROUND)
        asm.li("a3", VOLUME_BAR_Y1)
        asm.li("a2", x + 1)
        asm.li("a1", VOLUME_BAR_Y0)
        asm.li("a0", x)
        asm.call_label("ra", "H_FILL")

    # Restore theme colour from state+22 and preserve the original frame call.
    asm.lhu("a0", "s0", 22)
    asm.call_label("ra", "H_COLOR")
    asm.li("a0", 0)
    asm.call_label("ra", "H_FRAME")

    asm.lw("ra", "sp", 60)
    asm.lw("s0", "sp", 56)
    asm.lw("s1", "sp", 52)
    asm.lw("s2", "sp", 48)
    asm.lw("s3", "sp", 44)
    asm.lw("s4", "sp", 40)
    asm.addi("sp", "sp", 64)
    asm.jalr("zero", "ra", 0)

    # Volume OSD redraw call gate (retargeted from 0x7830/0x7864 jal 0x76ac).
    asm.label("VOL_REDRAW_STUB")
    asm.li("t0", STATE_BASE_ADDR)
    asm.lbu("t1", "t0", 0)
    asm.andi("t1", "t1", 7)
    asm.li("t2", 3)
    asm.bne("t1", "t2", "VOL_REDRAW_OSD")
    asm.addi("sp", "sp", -16)
    asm.sw("ra", "sp", 12)
    asm.call_label("ra", "H_REDRAW")
    asm.lw("ra", "sp", 12)
    asm.addi("sp", "sp", 16)
    asm.jalr("zero", "ra", 0)

    asm.label("VOL_REDRAW_OSD")
    asm.li("a0", 0)
    asm.j("H_VOL_OSD")

    # Volume screen open gate (retargeted from 0x516c/0x5184 jal 0x77b0).
    asm.label("VOL_OPEN_STUB")
    asm.li("t0", STATE_BASE_ADDR)
    asm.lbu("t1", "t0", 0)
    asm.andi("t2", "t1", 7)
    asm.li("t3", 3)
    asm.bne("t2", "t3", "VOL_OPEN_OSD")
    asm.call_label("ra", "H_VOL_HANDLER")
    asm.li("t0", STATE_BASE_ADDR)
    asm.lbu("t1", "t0", 0)
    asm.andi("t2", "t1", 8)
    asm.bne("t2", "zero", "VOL_OPEN_WOKEN")
    asm.call_label("ra", "H_BACKLIGHT")
    asm.li("t0", STATE_BASE_ADDR)
    asm.lbu("t1", "t0", 0)
    asm.ori("t1", "t1", 8)
    asm.sb("t1", "t0", 0)
    asm.label("VOL_OPEN_WOKEN")
    asm.j("VOL_KEY_EPILOGUE")

    asm.label("VOL_OPEN_OSD")
    asm.call_label("zero", "H_VOL_OPEN")

    code_length = 4 * len(asm.words)
    string_offsets: dict[str, int] = {}
    cursor = code_length
    for name, data in CAVE_STRINGS:
        string_offsets[name] = CAVE_CODE_FILE_OFFSET + cursor
        asm.add_external_label("STR_" + name, CAVE_CODE_VADDR + cursor)
        cursor += len(data)
    code_bytes = asm.finalize()
    total_length = code_length + cursor - code_length
    if CAVE_CODE_FILE_OFFSET + total_length > CAVE_END_FILE_OFFSET + 1:
        raise ValueError(
            f"Cave payload ({total_length} bytes) exceeds verified zero cave"
        )
    labels = {
        name: asm.labels[name]
        for name in (
            "EXT_STUB",
            "COMMON",
            "VOL_REDRAW_STUB",
            "VOL_OPEN_STUB",
            *(f"STR_{n}" for n, _ in CAVE_STRINGS),
        )
    }
    string_bytes = {name: data for name, data in CAVE_STRINGS}
    return (code_bytes, labels, string_offsets, string_bytes, total_length)


_CODE_BYTES, _CAVE_LABELS, _STRING_OFFSETS, _STRING_BYTES, _CAVE_PAYLOAD_LENGTH = (
    _build_code()
)


def _jal_bytes(rd: int, entry_address: int, target_address: int) -> bytes:
    word = _encode_j(rd, target_address - entry_address)
    return word.to_bytes(4, "little")


def _entry_jal_bytes(entry_address: int, target_address: int) -> bytes:
    return _jal_bytes(0, entry_address, target_address)


COMPACT_ENTRY_PATCH = _entry_jal_bytes(
    CPU_ENTRY_COMPACT, _CAVE_LABELS["COMMON"]
)
EXTENDED_ENTRY_PATCH = _entry_jal_bytes(
    CPU_ENTRY_EXTENDED, _CAVE_LABELS["EXT_STUB"]
)
VOLUME_UP_REDRAW_CALL_PATCH = _jal_bytes(
    1, CPU_LOAD_BASE + VOLUME_UP_CALL_FILE_OFFSET,
    _CAVE_LABELS["VOL_REDRAW_STUB"],
)
VOLUME_DOWN_REDRAW_CALL_PATCH = _jal_bytes(
    1, CPU_LOAD_BASE + VOLUME_DOWN_CALL_FILE_OFFSET,
    _CAVE_LABELS["VOL_REDRAW_STUB"],
)
VOLUME_OPEN_CALL_1_PATCH = _jal_bytes(
    1, CPU_LOAD_BASE + VOLUME_OPEN_CALL_1_FILE_OFFSET,
    _CAVE_LABELS["VOL_OPEN_STUB"],
)
VOLUME_OPEN_CALL_2_PATCH = _jal_bytes(
    1, CPU_LOAD_BASE + VOLUME_OPEN_CALL_2_FILE_OFFSET,
    _CAVE_LABELS["VOL_OPEN_STUB"],
)


def _volume_call_operations() -> list[dict]:
    return [
        {
            "offset": VOLUME_UP_CALL_FILE_OFFSET,
            "replacement_hex": VOLUME_UP_REDRAW_CALL_PATCH.hex(),
            "comment": (
                "Volume-up OSD redraw call 0x48007830 -> gated playback redraw "
                "or original 0x76ac in cave"
            ),
        },
        {
            "offset": VOLUME_DOWN_CALL_FILE_OFFSET,
            "replacement_hex": VOLUME_DOWN_REDRAW_CALL_PATCH.hex(),
            "comment": (
                "Volume-down OSD redraw call 0x48007864 -> gated playback "
                "redraw or original 0x76ac in cave"
            ),
        },
        {
            "offset": VOLUME_OPEN_CALL_1_FILE_OFFSET,
            "replacement_hex": VOLUME_OPEN_CALL_1_PATCH.hex(),
            "comment": (
                "Volume OSD open call 0x4800516c -> gated playback volume "
                "handler or original 0x77b0 in cave"
            ),
        },
        {
            "offset": VOLUME_OPEN_CALL_2_FILE_OFFSET,
            "replacement_hex": VOLUME_OPEN_CALL_2_PATCH.hex(),
            "comment": (
                "Volume OSD open call 0x48005184 -> gated playback volume "
                "handler or original 0x77b0 in cave"
            ),
        },
    ]


def build_patch_spec(source_bytes: bytes | None = None) -> dict:
    """Return the deterministic patch spec for the playback info screen."""
    if source_bytes is not None:
        validate_source_bytes(source_bytes)
    operations: list[dict] = [
        {
            "offset": ENTRY_COMPACT_FILE_OFFSET,
            "replacement_hex": COMPACT_ENTRY_PATCH.hex(),
            "comment": (
                "Compact/default playback entry 0x48005940 -> shared playback "
                "info renderer in zero cave"
            ),
        },
        {
            "offset": ENTRY_EXTENDED_FILE_OFFSET,
            "replacement_hex": EXTENDED_ENTRY_PATCH.hex(),
            "comment": (
                "Extended/theme playback entry 0x48005ADC -> state+1=100 stub "
                "-> shared playback info renderer"
            ),
        },
        {
            "offset": CAVE_CODE_FILE_OFFSET,
            "replacement_hex": _CODE_BYTES.hex(),
            "comment": (
                "Shared compact-font playback info renderer, extended entry "
                "stub, and gated volume OSD/open stubs using standard RV32 "
                "instructions in verified zero cave"
            ),
        },
    ]
    for name, data in CAVE_STRINGS:
        file_offset = _STRING_OFFSETS[name]
        operations.append(
            {
                "offset": file_offset,
                "replacement_hex": data.hex(),
                "comment": f"New playback info string {name} in zero cave",
            }
        )
    operations.extend(_volume_call_operations())
    return {"operations": operations}


def validate_source_bytes(source_bytes: bytes) -> dict:
    """Validate that source bytes match the expected original and cave layout."""
    if len(source_bytes) != EXPECTED_SOURCE_SIZE:
        raise fw_patch.PatchError(
            f"Unexpected source size {len(source_bytes)}; expected "
            f"{EXPECTED_SOURCE_SIZE}"
        )
    digest = hashlib.sha256(source_bytes).hexdigest()
    if digest != EXPECTED_SOURCE_SHA256:
        raise fw_patch.PatchError(
            f"Source SHA-256 {digest} does not match expected original "
            f"{EXPECTED_SOURCE_SHA256}"
        )
    try:
        report = fw.parse_firmware(source_bytes)
    except fw.FirmwareError as exc:
        raise fw_patch.PatchError(f"Source firmware failed parsing: {exc}") from exc
    if not report["ok"] or not report["valid"]:
        details = "; ".join(report["errors"]) or "source failed validation"
        raise fw_patch.PatchError(f"Source firmware failed validation: {details}")
    if source_bytes[ENTRY_COMPACT_FILE_OFFSET : ENTRY_COMPACT_FILE_OFFSET + 4].hex() != ORIGINAL_COMPACT_ENTRY_HEX:
        raise fw_patch.PatchError("Original compact playback entry bytes changed")
    if source_bytes[ENTRY_EXTENDED_FILE_OFFSET : ENTRY_EXTENDED_FILE_OFFSET + 4].hex() != ORIGINAL_EXTENDED_ENTRY_HEX:
        raise fw_patch.PatchError("Original extended playback entry bytes changed")
    for label, offset, expected in (
        ("volume-up OSD redraw call", VOLUME_UP_CALL_FILE_OFFSET, ORIGINAL_VOLUME_UP_CALL_HEX),
        ("volume-down OSD redraw call", VOLUME_DOWN_CALL_FILE_OFFSET, ORIGINAL_VOLUME_DOWN_CALL_HEX),
        ("volume-screen open call 1", VOLUME_OPEN_CALL_1_FILE_OFFSET, ORIGINAL_VOLUME_OPEN_CALL_1_HEX),
        ("volume-screen open call 2", VOLUME_OPEN_CALL_2_FILE_OFFSET, ORIGINAL_VOLUME_OPEN_CALL_2_HEX),
    ):
        if source_bytes[offset : offset + 4].hex() != expected:
            raise fw_patch.PatchError(f"Original {label} bytes changed at {offset:#x}")
    cave = source_bytes[CAVE_START_FILE_OFFSET : CAVE_END_FILE_OFFSET + 1]
    if any(cave):
        raise fw_patch.PatchError("Verified zero cave contains nonzero source bytes")
    return report


def _validate_temp_output_name(name: str, label: str) -> str:
    """Reject output names that could escape the fresh temp directory."""
    if not isinstance(name, str) or not name:
        raise fw_patch.PatchError(f"{label} must be a non-empty file name")
    if "\x00" in name:
        raise fw_patch.PatchError(f"{label} must not contain NUL bytes: {name!r}")
    if (
        os.path.isabs(name)
        or "/" in name
        or "\\" in name
        or name in {".", ".."}
        or os.path.basename(name) != name
    ):
        raise fw_patch.PatchError(
            f"{label} must be a plain file name inside the temp directory: {name!r}"
        )
    return name


def generate_candidate(
    source_path: str | os.PathLike[str],
    *,
    temp_root: str | os.PathLike[str] | None = None,
    output_name: str = "DC04U_V3.76.playback-info.bin",
    manifest_name: str = "DC04U_V3.76.playback-info.manifest.json",
) -> dict:
    """Generate a validated candidate image and manifest in a fresh temp dir."""
    source = os.fspath(source_path)
    _validate_temp_output_name(output_name, "output_name")
    _validate_temp_output_name(manifest_name, "manifest_name")
    root = None if temp_root is None else os.fspath(temp_root)
    if root is None:
        preferred = "/tmp/opencode"
        if os.path.isdir(preferred) and os.access(preferred, os.W_OK):
            root = preferred
    if root is not None and not os.path.isdir(root):
        raise fw_patch.PatchError(f"Temporary root directory does not exist: {root}")
    try:
        with open(source, "rb") as handle:
            source_bytes = handle.read()
    except OSError as exc:
        raise fw_patch.PatchError(f"Unable to read source firmware {source!r}: {exc}") from exc
    validate_source_bytes(source_bytes)
    spec = build_patch_spec(source_bytes)
    try:
        temp_dir = tempfile.mkdtemp(prefix="dc04u-playback-info-", dir=root)
    except OSError as exc:
        raise fw_patch.PatchError(
            f"Unable to create temporary directory in {root!r}: {exc}"
        ) from exc
    output_path = os.path.join(temp_dir, output_name)
    manifest_path = os.path.join(temp_dir, manifest_name)
    manifest = fw_patch.apply_patch(
        source,
        output_path,
        spec,
        manifest_path=manifest_path,
        expected_source_sha256=EXPECTED_SOURCE_SHA256,
    )
    verification = fw_patch.verify_manifest(
        source, manifest_path, output_path=output_path
    )
    with open(output_path, "rb") as handle:
        output_bytes = handle.read()
    return {
        "source_path": source,
        "temp_dir": temp_dir,
        "output_path": output_path,
        "manifest_path": manifest_path,
        "manifest": manifest,
        "verification": verification,
        "output_sha256": hashlib.sha256(output_bytes).hexdigest(),
        "output_size": len(output_bytes),
        "cave_payload_length": _CAVE_PAYLOAD_LENGTH,
        "operations": len(spec["operations"]),
        "changed_ranges": len(manifest["changed_ranges"]),
        "changed_offsets": len(manifest["patched_file_offsets"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a validated offline DC04U playback-info screen candidate "
            "image and provenance manifest in a fresh temporary directory"
        )
    )
    parser.add_argument(
        "firmware",
        nargs="?",
        default="DC04U_3.76_firmware/DC04U_V3.76.bin",
        help="Path to the original firmware image",
    )
    parser.add_argument(
        "--temp-root",
        help="Existing parent directory under which to create a fresh temp dir",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)
    try:
        result = generate_candidate(args.firmware, temp_root=args.temp_root)
    except (fw_patch.PatchError, ValueError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1
    summary = {
        "ok": True,
        "source": {
            "path": result["source_path"],
            "sha256": EXPECTED_SOURCE_SHA256,
        },
        "output": {
            "path": result["output_path"],
            "size": result["output_size"],
            "sha256": result["output_sha256"],
        },
        "manifest_path": result["manifest_path"],
        "temp_dir": result["temp_dir"],
        "verification": result["verification"],
        "cave_payload_length": result["cave_payload_length"],
        "manifest_summary": {
            "operations": result["operations"],
            "changed_ranges": result["changed_ranges"],
            "changed_offsets": result["changed_offsets"],
        },
    }
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"Source: {result['source_path']} (SHA-256 {EXPECTED_SOURCE_SHA256})")
        print(
            f"Output: {result['output_path']} "
            f"({result['output_size']} bytes, SHA-256 {result['output_sha256']})"
        )
        print(f"Manifest: {result['manifest_path']}")
        print(
            "Verified: parser valid, manifest replay matches, output file matches"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
