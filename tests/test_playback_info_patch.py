import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
FIRMWARE = ROOT / "DC04U_3.76_firmware" / "DC04U_V3.76.bin"
UPDATER = ROOT / "DC04U_3.76_firmware" / "odt_usb_downloader_v1.2.6.exe"
TOOL = TOOLS / "playback_info_patch.py"
EXPECTED_FIRMWARE_SHA256 = (
    "fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed"
)
EXPECTED_UPDATER_SHA256 = (
    "13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c"
)
EXPECTED_CANDIDATE_SHA256 = (
    "9a383827f02a7a648435e70bbbc9e342939a67fa87067361ffe1cd709a989417"
)
EXPECTED_CODE_SHA256 = (
    "e6d68f44ac6a98f6486124eb6421eacac9f2781604a7b6c2fda33be2ea83e4c6"
)
CPU_SIZE = 0x568B6
STATE_BASE = 0x00114394
CONFIG_BASE = 0x0010D437
BIT_DEPTH_ADDR = 0x001143D8
GAIN_TABLE_ADDR = 0x001004D8


class _Rv32Simulator:
    """Tiny standard-RV32I/M simulator with mocked firmware helpers."""

    HELPERS = {
        0x480042A4: "fill",
        0x48004088: "color",
        0x48004090: "rotation",
        0x480040D0: "font",
        0x48004C54: "text",
        0x48004258: "width",
        0x48007648: "format_int",
        0x48004548: "frame",
        0x48005558: "playback_redraw",
        0x480077F8: "volume_handler",
        0x480077B0: "volume_open",
        0x480076AC: "volume_osd",
        0x48004068: "backlight",
        0x48005164: "volume_epilogue",
        0x48007348: "get_key",
        0x48005FE0: "apply_volume",
        0x480073EC: "consume_key",
    }

    def __init__(self, image_bytes, *, state_byte1=0, state_byte0=0):
        self.cpu = image_bytes[:CPU_SIZE]
        self.ram = bytearray(0x20000)  # 0x00100000 .. 0x0011FFFF
        self.stack = bytearray(0x2000)  # 0x20000000 .. 0x20001FFF
        self.regs = [0] * 32
        self.regs[2] = 0x20001FF0
        self.pc = 0x48005940
        self.return_sentinel = 0xDEADBEEC
        self.regs[1] = self.return_sentinel
        self.draws = []
        self.fills = []
        self.colors = []
        self.fonts = []
        self.rotations = []
        self.frames = []
        self.playback_redraw_calls = []
        self.volume_handler_calls = []
        self.volume_open_calls = []
        self.volume_osd_calls = []
        self.backlight_calls = []
        self.volume_epilogue_calls = []
        self.apply_volume_calls = []
        self.consume_key_calls = []
        self.key_value = 10
        self.mock_volume_handler = True
        self.pc_hooks = {}
        self.color = 0
        self.frames_count = 0
        self.steps = 0

        # Reproduce the boot copy of the gain letters table into low RAM.
        self._write(GAIN_TABLE_ADDR, b"L\x00M\x00H\x00\x00\x00")
        # State/config/audio defaults for a scenario.
        self._write32(STATE_BASE + 12, CONFIG_BASE)
        self._write(STATE_BASE, bytes([state_byte0 & 0xFF]))
        self._write(STATE_BASE + 1, bytes([state_byte1 & 0xFF]))
        self._write32(BIT_DEPTH_ADDR, 0)
        self._write32(STATE_BASE + 22, 0)
        self._write(CONFIG_BASE + 4, b"\x00")
        self._write(CONFIG_BASE + 7, b"\x00")
        self._write(CONFIG_BASE + 14, b"\x00")
        self._write(CONFIG_BASE + 22, b"\x00")
        self._write(STATE_BASE + 24, b"\x00\x00")

    def configure(
        self,
        *,
        filter_index=0,
        gain_index=0,
        volume=0,
        source=0,
        format_value=1,
        rate_index=0,
        bit_depth=24,
        state_word22=0x1234,
        config_present=True,
        state_byte0=None,
    ):
        if state_byte0 is not None:
            self._write(STATE_BASE, bytes([state_byte0 & 0xFF]))
        if config_present:
            self._write32(STATE_BASE + 12, CONFIG_BASE)
            self._write(CONFIG_BASE + 4, bytes([filter_index & 0xFF]))
            self._write(CONFIG_BASE + 7, bytes([gain_index & 0xFF]))
            self._write(CONFIG_BASE + 14, bytes([volume & 0xFF]))
            self._write(CONFIG_BASE + 22, bytes([source & 0xFF]))
        else:
            self._write32(STATE_BASE + 12, 0)
        self._write(STATE_BASE + 24, bytes([format_value & 0xFF, rate_index & 0xFF]))
        self._write32(BIT_DEPTH_ADDR, bit_depth & 0xFFFFFFFF)
        self._write(STATE_BASE + 22, struct.pack('<H', state_word22 & 0xFFFF))

    def _region(self, addr):
        if 0x48000000 <= addr < 0x48000000 + len(self.cpu):
            return "rom", addr - 0x48000000
        if 0x00100000 <= addr < 0x00120000:
            return "ram", addr - 0x00100000
        if 0x20000000 <= addr < 0x20002000:
            return "stack", addr - 0x20000000
        raise AssertionError(f"Unmapped memory access at {addr:#x}")

    def _read(self, addr, size):
        out = bytearray()
        for i in range(size):
            kind, offset = self._region(addr + i)
            if kind == "rom":
                out.append(self.cpu[offset])
            elif kind == "ram":
                out.append(self.ram[offset])
            else:
                out.append(self.stack[offset])
        return bytes(out)

    def _write(self, addr, data):
        for i, value in enumerate(data):
            kind, offset = self._region(addr + i)
            if kind == "rom":
                raise AssertionError("Attempted ROM write")
            if kind == "ram":
                self.ram[offset] = value
            else:
                self.stack[offset] = value

    def _write32(self, addr, value):
        self._write(addr, struct.pack("<I", value))

    def _read32(self, addr):
        return struct.unpack("<I", self._read(addr, 4))[0]

    def _read_string(self, addr):
        out = bytearray()
        for i in range(256):
            byte = self._read(addr + i, 1)[0]
            if byte == 0:
                break
            out.append(byte)
        else:
            raise AssertionError("Unterminated string")
        return out.decode("ascii")

    @staticmethod
    def _s32(value):
        value &= 0xFFFFFFFF
        return value - 0x100000000 if value & 0x80000000 else value

    def _setreg(self, rd, value):
        if rd:
            self.regs[rd] = value & 0xFFFFFFFF

    def _exec_helper(self, kind):
        a0, a1, a2 = self.regs[10], self.regs[11], self.regs[12]
        if kind == "fill":
            self.fills.append(
                (a0, a1, a2, self.regs[13], self.regs[14] & 0xFFFF)
            )
        elif kind == "color":
            self.color = a0 & 0xFFFF
            self.colors.append(self.color)
        elif kind == "rotation":
            self.rotations.append(a0)
        elif kind == "font":
            self.fonts.append(a0)
        elif kind == "frame":
            self.frames.append(a0)
        elif kind == "playback_redraw":
            self.playback_redraw_calls.append(a0)
        elif kind == "volume_handler":
            self.volume_handler_calls.append(a0)
        elif kind == "volume_open":
            self.volume_open_calls.append(a0)
        elif kind == "volume_osd":
            self.volume_osd_calls.append(a0)
        elif kind == "backlight":
            self.backlight_calls.append(a0)
        elif kind == "volume_epilogue":
            raise AssertionError("volume_epilogue handled in run()")
        elif kind == "get_key":
            self._setreg(10, self.key_value)
        elif kind == "apply_volume":
            self.apply_volume_calls.append((a0, a1))
        elif kind == "consume_key":
            self.consume_key_calls.append(True)
        elif kind == "width":
            text = self._read_string(a0)
            font = self.fonts[-1] if self.fonts else 1
            if font == 1:
                total = 0
                for char in text:
                    index = ord(char) - 32
                    if not 0 <= index < 249:
                        raise AssertionError(f"Non-ASCII glyph {char!r}")
                    total += self.cpu[0x1AF6C + index * 61]
                self.regs[10] = total
            else:
                self.regs[10] = len(text) * 8
        elif kind == "text":
            text = self._read_string(a2)
            self.draws.append((a0, a1, text, self.color))
        elif kind == "format_int":
            value = a0
            if value <= 9:
                data = bytes([48 + value, 0])
            elif value <= 99:
                data = bytes([48 + value // 10, 48 + value % 10, 0])
            else:
                data = b"100\x00"
            self._write(a1, data)
        else:  # pragma: no cover
            raise AssertionError(kind)
        self.pc = self.regs[1]

    def run(self, entry, max_steps=20000):
        self.pc = entry
        while self.pc != self.return_sentinel:
            self.steps += 1
            if self.steps > max_steps:
                raise AssertionError("Simulator step limit exceeded")
            if self.pc in self.pc_hooks:
                self.pc = self.pc_hooks[self.pc](self) & 0xFFFFFFFF
                continue
            if self.pc in self.HELPERS and not (
                self.pc == 0x480077F8 and not self.mock_volume_handler
            ):
                kind = self.HELPERS[self.pc]
                if kind == "volume_epilogue":
                    self.volume_epilogue_calls.append(True)
                    sp = self.regs[2]
                    self.regs[1] = self._read32(sp + 12)
                    self.regs[2] = (sp + 16) & 0xFFFFFFFF
                    self.pc = self.regs[1]
                    continue
                self._exec_helper(kind)
                continue
            pc = self.pc
            word = struct.unpack("<I", self._read(pc, 4))[0]
            opcode = word & 0x7F
            rd = (word >> 7) & 31
            funct3 = (word >> 12) & 7
            rs1 = (word >> 15) & 31
            rs2 = (word >> 20) & 31
            funct7 = (word >> 25) & 0x7F
            next_pc = (pc + 4) & 0xFFFFFFFF
            if opcode == 0x37:  # LUI
                self._setreg(rd, word & 0xFFFFF000)
            elif opcode == 0x13:  # OP-IMM
                imm = self._s32((word >> 20) | (0xFFFFF000 if word & 0x80000000 else 0))
                if funct3 == 0:
                    self._setreg(rd, self.regs[rs1] + imm)
                elif funct3 == 1:
                    self._setreg(rd, self.regs[rs1] << (imm & 31))
                elif funct3 == 5:
                    self._setreg(rd, self.regs[rs1] >> (imm & 31))
                elif funct3 == 6:
                    self._setreg(rd, self.regs[rs1] | imm)
                elif funct3 == 7:
                    self._setreg(rd, self.regs[rs1] & imm)
                else:
                    raise AssertionError(f"Unsupported OP-IMM funct3 {funct3}")
            elif opcode == 0x33:  # OP
                x, y = self.regs[rs1], self.regs[rs2]
                if funct3 == 0 and funct7 == 0:
                    self._setreg(rd, x + y)
                elif funct3 == 0 and funct7 == 0x20:
                    self._setreg(rd, x - y)
                elif funct3 == 0 and funct7 == 1:
                    self._setreg(rd, (x * y) & 0xFFFFFFFF)
                elif funct3 == 5 and funct7 == 1:
                    self._setreg(rd, 0xFFFFFFFF if y == 0 else x // y)
                else:
                    raise AssertionError(
                        f"Unsupported OP funct7={funct7} funct3={funct3}"
                    )
            elif opcode == 0x63:  # BRANCH
                imm = (
                    (((word >> 31) & 1) << 12)
                    | (((word >> 7) & 1) << 11)
                    | (((word >> 25) & 0x3F) << 5)
                    | (((word >> 8) & 0xF) << 1)
                )
                if imm & 0x1000:
                    imm -= 0x2000
                x, y = self.regs[rs1], self.regs[rs2]
                sx, sy = self._s32(x), self._s32(y)
                if funct3 == 0:
                    taken = x == y
                elif funct3 == 1:
                    taken = x != y
                elif funct3 == 4:
                    taken = sx < sy
                elif funct3 == 6:
                    taken = x < y
                elif funct3 == 7:
                    taken = x >= y
                else:
                    raise AssertionError(f"Unsupported branch funct3 {funct3}")
                if taken:
                    next_pc = (pc + imm) & 0xFFFFFFFF
            elif opcode == 0x03:  # LOAD
                imm = self._s32((word >> 20) | (0xFFFFF000 if word & 0x80000000 else 0))
                addr = (self.regs[rs1] + imm) & 0xFFFFFFFF
                if funct3 == 0:
                    val = self._s32(self._read(addr, 1)[0])
                elif funct3 == 4:
                    val = self._read(addr, 1)[0]
                elif funct3 == 1:
                    val = struct.unpack("<h", self._read(addr, 2))[0]
                elif funct3 == 5:
                    val = struct.unpack("<H", self._read(addr, 2))[0]
                elif funct3 == 2:
                    val = struct.unpack("<i", self._read(addr, 4))[0]
                else:
                    raise AssertionError(f"Unsupported load funct3 {funct3}")
                self._setreg(rd, val)
            elif opcode == 0x23:  # STORE
                imm = ((word >> 25) << 5) | ((word >> 7) & 0x1F)
                if imm & 0x800:
                    imm -= 0x1000
                addr = (self.regs[rs1] + imm) & 0xFFFFFFFF
                value = self.regs[rs2]
                if funct3 == 0:
                    self._write(addr, bytes([value & 0xFF]))
                elif funct3 == 1:
                    self._write(addr, struct.pack("<H", value & 0xFFFF))
                elif funct3 == 2:
                    self._write(addr, struct.pack("<I", value & 0xFFFFFFFF))
                else:
                    raise AssertionError(f"Unsupported store funct3 {funct3}")
            elif opcode == 0x6F:  # JAL
                imm = (
                    (((word >> 31) & 1) << 20)
                    | (((word >> 12) & 0xFF) << 12)
                    | (((word >> 20) & 1) << 11)
                    | (((word >> 21) & 0x3FF) << 1)
                )
                if imm & 0x100000:
                    imm -= 0x200000
                self._setreg(rd, next_pc)
                next_pc = (pc + imm) & 0xFFFFFFFF
            elif opcode == 0x67:  # JALR
                imm = self._s32((word >> 20) | (0xFFFFF000 if word & 0x80000000 else 0))
                target = (self.regs[rs1] + imm) & ~1
                self._setreg(rd, next_pc)
                next_pc = target
            else:
                raise AssertionError(f"Unsupported opcode {opcode:#x} at {pc:#x}")
            self.pc = next_pc
        return self


class PlaybackInfoPatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = FIRMWARE.read_bytes()

    @staticmethod
    def _hashes():
        return {
            "firmware": hashlib.sha256(FIRMWARE.read_bytes()).hexdigest(),
            "updater": hashlib.sha256(UPDATER.read_bytes()).hexdigest(),
        }

    def test_patch_spec_structure_entry_jumps_caves_and_strings(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        spec_one = p.build_patch_spec(self.original)
        spec_two = p.build_patch_spec(self.original)
        self.assertEqual(spec_one, spec_two)
        operations = spec_one["operations"]
        self.assertEqual(len(operations), 2 + 1 + len(p.CAVE_STRINGS) + 4)
        self.assertEqual(operations[0]["offset"], 0x5940)
        self.assertEqual(operations[0]["replacement_hex"], p.COMPACT_ENTRY_PATCH.hex())
        self.assertEqual(operations[0]["replacement_hex"], "6f30110c")
        self.assertEqual(operations[1]["offset"], 0x5ADC)
        self.assertEqual(operations[1]["replacement_hex"], "6f300171")
        self.assertEqual(operations[2]["offset"], 0x191EC)
        self.assertEqual(operations[2]["replacement_hex"], p._CODE_BYTES.hex())
        self.assertEqual(len(p._CODE_BYTES) % 4, 0)

        # Entry JAL x0 instructions and volume call-site JAL x1 replacements
        # must decode to their cave labels and replace the exact original bytes.
        for offset, vma, rd, target, expected_original in (
            (0x5940, 0x48005940, 0, p._CAVE_LABELS["COMMON"], "011106ce"),
            (0x5ADC, 0x48005ADC, 0, p._CAVE_LABELS["EXT_STUB"], "797106d6"),
            (
                0x7830,
                0x48007830,
                1,
                p._CAVE_LABELS["VOL_REDRAW_STUB"],
                p.ORIGINAL_VOLUME_UP_CALL_HEX,
            ),
            (
                0x7864,
                0x48007864,
                1,
                p._CAVE_LABELS["VOL_REDRAW_STUB"],
                p.ORIGINAL_VOLUME_DOWN_CALL_HEX,
            ),
            (
                0x516C,
                0x4800516C,
                1,
                p._CAVE_LABELS["VOL_OPEN_STUB"],
                p.ORIGINAL_VOLUME_OPEN_CALL_1_HEX,
            ),
            (
                0x5184,
                0x48005184,
                1,
                p._CAVE_LABELS["VOL_OPEN_STUB"],
                p.ORIGINAL_VOLUME_OPEN_CALL_2_HEX,
            ),
        ):
            op = next(item for item in operations if item["offset"] == offset)
            self.assertEqual(self.original[offset:offset + 4].hex(), expected_original)
            word = struct.unpack("<I", bytes.fromhex(op["replacement_hex"]))[0]
            self.assertEqual(word & 0x7F, 0x6F)
            self.assertEqual((word >> 7) & 31, rd)
            imm = (
                (((word >> 31) & 1) << 20)
                | (((word >> 12) & 0xFF) << 12)
                | (((word >> 20) & 1) << 11)
                | (((word >> 21) & 0x3FF) << 1)
            )
            if imm & 0x100000:
                imm -= 0x200000
            self.assertEqual(vma + imm, target)

        # Every new string is present at its recorded cave offset and is NUL-terminated.
        original = self.original
        for name, expected in (
            ("RATE", b"RATE\x00"),
            ("BIT_DEPTH", b"BIT DEPTH\x00"),
            ("GAIN", b"GAIN\x00"),
            ("BIT_16", b"16-BIT\x00"),
            ("BIT_24", b"24-BIT\x00"),
            ("BIT_32", b"32-BIT\x00"),
            ("PLACEHOLDER", b"--\x00"),
        ):
            op = next(
                item
                for item in operations
                if item["comment"] == f"New playback info string {name} in zero cave"
            )
            self.assertEqual(bytes.fromhex(op["replacement_hex"]), expected)
            self.assertEqual(op["offset"], p._STRING_OFFSETS[name])
            self.assertTrue(
                all(
                    original[offset] == 0
                    for offset in range(op["offset"], op["offset"] + len(expected))
                )
            )
        # Cave payload stays inside the verified zero cave.
        cave_start = p.CAVE_CODE_FILE_OFFSET
        cave_end = cave_start + p._CAVE_PAYLOAD_LENGTH
        self.assertEqual(p._CAVE_PAYLOAD_LENGTH, 1252)
        self.assertEqual(cave_end, 0x196D0)
        self.assertLessEqual(cave_end, 0x19FFF + 1)
        self.assertTrue(all(self.original[cave_start:cave_end][i] == 0 for i in range(p._CAVE_PAYLOAD_LENGTH)))

        self.assertNotIn("AUDIO", "".join(n for n, _ in p.CAVE_STRINGS))
        self.assertNotIn(b"AUDIO\x00", p._CODE_BYTES)
        self.assertNotIn("PLAYBACK", "".join(n for n, _ in p.CAVE_STRINGS))
        self.assertNotIn(b"PLAYBACK\x00", p._CODE_BYTES)
        self.assertIn("PLACEHOLDER", dict(p.CAVE_STRINGS))
        self.assertEqual(len(operations), 14)

    def test_expected_assembled_code_words_and_no_compressed_insns(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        words = [
            struct.unpack("<I", p._CODE_BYTES[i : i + 4])[0]
            for i in range(0, len(p._CODE_BYTES), 4)
        ]
        # The cave code consists solely of 32-bit standard instructions; none
        # of the custom/long vendor encodings (0x7f low bits or .insn forms).
        for index, word in enumerate(words):
            low7 = word & 0x7F
            self.assertNotEqual(low7, 0x7F, f"custom/long word at index {index}")
            self.assertIn(
                low7,
                {0x37, 0x13, 0x03, 0x23, 0x63, 0x67, 0x6F, 0x33},
                f"unexpected opcode at index {index}: {word:#010x}",
            )
        self.assertEqual(len(p._CODE_BYTES), 1208)
        self.assertEqual(len(words), 302)
        self.assertEqual(hashlib.sha256(p._CODE_BYTES).hexdigest(), EXPECTED_CODE_SHA256)
        # Entry stubs: extended stub writes 100 to state+1; compact jumps to common.
        self.assertEqual(p._CAVE_LABELS["VOL_REDRAW_STUB"], 0x4801961C)
        self.assertEqual(p._CAVE_LABELS["VOL_OPEN_STUB"], 0x48019654)
        self.assertEqual(p._CAVE_LABELS["STR_PLACEHOLDER"], 0x480196CD)
        self.assertEqual(p._CAVE_LABELS["STR_RATE"], 0x480196A4)
        self.assertEqual(p._CAVE_LABELS["STR_BIT_DEPTH"], 0x480196A9)
        self.assertEqual(p._CAVE_LABELS["STR_GAIN"], 0x480196B3)
        self.assertEqual(p._CAVE_LABELS["STR_BIT_16"], 0x480196B8)
        self.assertEqual(p._CAVE_LABELS["STR_BIT_24"], 0x480196BF)
        self.assertEqual(p._CAVE_LABELS["STR_BIT_32"], 0x480196C6)
        self.assertNotIn("STR_AUDIO", p._CAVE_LABELS)
        self.assertNotIn("STR_PLAYBACK", p._CAVE_LABELS)
        self.assertEqual(
            {name: offset for name, offset in p._STRING_OFFSETS.items()},
            {
                "RATE": 0x196A4,
                "BIT_DEPTH": 0x196A9,
                "GAIN": 0x196B3,
                "BIT_16": 0x196B8,
                "BIT_24": 0x196BF,
                "BIT_32": 0x196C6,
                "PLACEHOLDER": 0x196CD,
            },
        )

    def test_generate_candidate_validates_preserves_and_replays(self):
        sys.path.insert(0, str(TOOLS))
        import dc04u_firmware as fw
        import dc04u_firmware_patch as patch
        import playback_info_patch as p

        hashes_before = self._hashes()
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            result = p.generate_candidate(FIRMWARE, temp_root=tmp)
            output = Path(result["output_path"])
            manifest_path = Path(result["manifest_path"])
            self.assertTrue(str(output).startswith(str(tmp)))
            self.assertTrue(str(manifest_path).startswith(str(tmp)))
            self.assertNotEqual(output, FIRMWARE)
            self.assertTrue(output.is_file())
            self.assertTrue(manifest_path.is_file())

            output_bytes = output.read_bytes()
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest, result["manifest"])
            self.assertEqual(manifest["source"]["sha256"], EXPECTED_FIRMWARE_SHA256)
            self.assertEqual(
                manifest["output"]["sha256"], hashlib.sha256(output_bytes).hexdigest()
            )
            self.assertEqual(result["output_sha256"], EXPECTED_CANDIDATE_SHA256)
            self.assertEqual(len(manifest["operations"]), 14)
            self.assertEqual(len(manifest["changed_ranges"]), 128)
            self.assertEqual(len(manifest["patched_file_offsets"]), 1135)
            self.assertEqual(result["cave_payload_length"], 1252)
            report = fw.parse_firmware(output_bytes)
            self.assertTrue(report["valid"])
            self.assertEqual(report["errors"], [])

            original_report = fw.parse_firmware(self.original)
            for key, original_field in original_report["header"].items():
                self.assertEqual(report["header"][key]["value"], original_field["value"])
            self.assertEqual(report["build_metadata"], original_report["build_metadata"])
            for name in ("MOD", "PBK", "EXT"):
                before = next(
                    s for s in original_report["sections"] if s["name"] == name
                )
                after = next(s for s in report["sections"] if s["name"] == name)
                self.assertEqual(before["stored_checksum"], after["stored_checksum"])
                start = before["file_offset"]
                end = start + before["size"]
                self.assertEqual(output_bytes[start:end], self.original[start:end])
            # Font tables, including every verified font1 glyph bitmap, are untouched.
            self.assertEqual(output_bytes[0x1AF64:0x1EAC4], self.original[0x1AF64:0x1EAC4])
            self.assertEqual(output_bytes[0x1EAC4:0x203DC], self.original[0x1EAC4:0x203DC])

            allowed_offsets = set()
            for operation in manifest["operations"]:
                allowed_offsets.update(
                    range(
                        operation["offset"],
                        operation["offset"] + operation["length"],
                    )
                )
            checksum_offsets = set(range(44, 48))
            changed = [
                index
                for index, (before, after) in enumerate(
                    zip(self.original, output_bytes)
                )
                if before != after
            ]
            self.assertEqual(changed, manifest["patched_file_offsets"])
            self.assertTrue(all(o in allowed_offsets | checksum_offsets for o in changed))
            self.assertTrue(any(o in checksum_offsets for o in changed))
            self.assertTrue(any(o in allowed_offsets for o in changed))
            # Every operation is within the recorded manifest operations, and
            # the entire CPU audio/negotiation area outside them is preserved.
            for operation in manifest["operations"]:
                start = operation["offset"]
                end = start + operation["length"]
                self.assertEqual(
                    output_bytes[start:end], bytes.fromhex(operation["replacement_hex"])
                )

            replayed = patch.replay_manifest(FIRMWARE, manifest_path)
            self.assertEqual(replayed, output_bytes)
            verification = patch.verify_manifest(
                FIRMWARE, manifest_path, output_path=output
            )
            self.assertTrue(verification["ok"])
            self.assertTrue(verification["matches_manifest"])
            self.assertTrue(verification["parser_valid"])
            self.assertTrue(verification["output_file_matches"])
            self.assertEqual(
                verification["reproduced_sha256"], manifest["output"]["sha256"]
            )

            # Deterministic image bytes across a second fresh temp directory.
            second = p.generate_candidate(FIRMWARE, temp_root=tmp)
            self.assertNotEqual(result["temp_dir"], second["temp_dir"])
            self.assertEqual(
                Path(second["output_path"]).read_bytes(), output_bytes
            )
            self.assertEqual(second["output_sha256"], result["output_sha256"])
            self.assertEqual(
                second["manifest"]["operations"], manifest["operations"]
            )

        self.assertEqual(self._hashes(), hashes_before)
        self.assertEqual(hashes_before["firmware"], EXPECTED_FIRMWARE_SHA256)
        self.assertEqual(hashes_before["updater"], EXPECTED_UPDATER_SHA256)

    def test_cli_generates_fresh_temp_dirs_and_valid_manifest(self):
        sys.path.insert(0, str(TOOLS))
        import dc04u_firmware as fw

        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            results = []
            for _ in range(2):
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(TOOL),
                        str(FIRMWARE),
                        "--temp-root",
                        str(tmp),
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    env=env,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stderr, "")
                result = json.loads(proc.stdout)
                self.assertTrue(result["ok"])
                self.assertTrue(result["output"]["path"].startswith(str(tmp)))
                self.assertTrue(result["manifest_path"].startswith(str(tmp)))
                self.assertTrue(Path(result["output"]["path"]).is_file())
                self.assertTrue(Path(result["manifest_path"]).is_file())
                self.assertTrue(fw.parse_firmware(Path(result["output"]["path"]).read_bytes())["valid"])
                results.append(result)
            self.assertNotEqual(results[0]["temp_dir"], results[1]["temp_dir"])
            self.assertEqual(results[0]["output"]["sha256"], results[1]["output"]["sha256"])
            self.assertEqual(results[0]["output"]["sha256"], EXPECTED_CANDIDATE_SHA256)
        self.assertEqual(self._hashes()["firmware"], EXPECTED_FIRMWARE_SHA256)
        self.assertEqual(self._hashes()["updater"], EXPECTED_UPDATER_SHA256)

    def test_invalid_sources_and_temp_roots_are_refused(self):
        sys.path.insert(0, str(TOOLS))
        import dc04u_firmware_patch as patch
        import playback_info_patch as p

        bad_entry = bytearray(self.original)
        bad_entry[0x5940] ^= 1
        with self.assertRaises(patch.PatchError):
            p.build_patch_spec(bytes(bad_entry))

        bad_cave = bytearray(self.original)
        bad_cave[0x19500] = 1
        with self.assertRaises(patch.PatchError):
            p.build_patch_spec(bytes(bad_cave))

        for offset in (0x7830, 0x7864, 0x516C, 0x5184):
            bad_volume_call = bytearray(self.original)
            bad_volume_call[offset] ^= 1
            with self.assertRaises(patch.PatchError):
                p.build_patch_spec(bytes(bad_volume_call))

        with self.assertRaises(patch.PatchError):
            p.build_patch_spec(self.original[:-1])
        with tempfile.TemporaryDirectory() as tmp_name:
            missing_root = Path(tmp_name) / "missing"
            with self.assertRaises(patch.PatchError):
                p.generate_candidate(FIRMWARE, temp_root=missing_root)
        self.assertEqual(self._hashes()["firmware"], EXPECTED_FIRMWARE_SHA256)

    def _generated_image(self, tmp):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        result = p.generate_candidate(FIRMWARE, temp_root=tmp)
        return Path(result["output_path"]).read_bytes()

    def test_emulated_compact_pcm_layout_and_colors(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            image = self._generated_image(Path(tmp_name))
        sim = _Rv32Simulator(image, state_byte1=0x33)
        sim.configure(
            filter_index=0,
            gain_index=2,
            volume=72,
            source=2,
            format_value=1,
            rate_index=3,
            bit_depth=24,
            state_word22=0x4321,
        )
        sim.run(0x48005940)
        # Compact entry must not perform the extended renderer's state+1=100 write.
        self.assertEqual(sim._read(STATE_BASE + 1, 1)[0], 0x33)
        self.assertEqual(sim.fonts, [2])
        self.assertEqual(sim.rotations, [0])
        expected_rate = self.original[0x1A714:0x1A71C].split(b"\x00")[0].decode()
        self.assertEqual(expected_rate, " 96000 ")

        draws = {(x, y, text): color for x, y, text, color in sim.draws}
        self.assertEqual(draws[(124, 1, "Fast")], p.COLOR_MUTED)
        self.assertEqual(draws[(4, 1, "PCM")], p.COLOR_PALE_BLUE)
        self.assertEqual(draws[(4, 19, "RATE")], p.COLOR_MUTED)
        self.assertEqual(draws[(84, 19, "BIT DEPTH")], p.COLOR_MUTED)
        self.assertEqual(draws[(4, 33, " 96000 ")], p.COLOR_WARM_WHITE)
        self.assertEqual(draws[(108, 33, "24-BIT")], p.COLOR_AMBER)
        self.assertEqual(draws[(4, 52, "GAIN")], p.COLOR_MUTED)
        self.assertEqual(draws[(44, 52, "H")], p.COLOR_WARM_WHITE)
        self.assertEqual(draws[(84, 52, "VOL")], p.COLOR_MUTED)
        self.assertEqual(draws[(140, 52, "72")], p.COLOR_WARM_WHITE)
        self.assertFalse(any(text == "AUDIO" for _, _, text, _ in sim.draws))
        self.assertFalse(any(text == "COAX" for _, _, text, _ in sim.draws))

        self.assertEqual(
            sim.fills,
            [
                (0, 0, 160, 80, p.COLOR_BACKGROUND),
                (4, 17, 156, 18, p.COLOR_DIVIDER),
                (4, 50, 156, 51, p.COLOR_DIVIDER),
                (84, 69, 156, 74, p.COLOR_BAR_BACKGROUND),
                (84, 69, 135, 74, p.COLOR_AMBER),
                (102, 69, 103, 74, p.COLOR_BACKGROUND),
                (120, 69, 121, 74, p.COLOR_BACKGROUND),
                (138, 69, 139, 74, p.COLOR_BACKGROUND),
            ],
        )
        self.assertEqual(sim.frames, [0])
        self.assertEqual(sim.color, 0x4321)

    def test_emulated_placeholders_and_bounds_fallbacks(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            image = self._generated_image(Path(tmp_name))
        sim = _Rv32Simulator(image, state_byte1=0x00)
        sim.configure(
            filter_index=5,
            gain_index=3,
            volume=101,
            source=1,
            format_value=0,
            rate_index=12,
            bit_depth=0,
            state_word22=0xABCD,
        )
        sim.run(0x48005ADC)
        # Extended entry retains the original state+1 = 100 side effect.
        self.assertEqual(sim._read(STATE_BASE + 1, 1)[0], 100)
        draws = {(x, y, text) for x, y, text, _ in sim.draws}
        self.assertIn((140, 1, "--"), draws)  # filter
        self.assertIn((4, 1, "--"), draws)  # format
        self.assertIn((4, 33, "--"), draws)  # sample rate
        self.assertIn((140, 33, "--"), draws)  # bit depth
        self.assertIn((44, 52, "--"), draws)  # gain
        self.assertIn((140, 52, "--"), draws)  # volume
        self.assertFalse(any(text in {"AUDIO", "COAX"} for _, _, text, _ in sim.draws))
        # Empty bar: background and segment lines only, no amber fill call.
        self.assertEqual(
            sim.fills,
            [
                (0, 0, 160, 80, p.COLOR_BACKGROUND),
                (4, 17, 156, 18, p.COLOR_DIVIDER),
                (4, 50, 156, 51, p.COLOR_DIVIDER),
                (84, 69, 156, 74, p.COLOR_BAR_BACKGROUND),
                (102, 69, 103, 74, p.COLOR_BACKGROUND),
                (120, 69, 121, 74, p.COLOR_BACKGROUND),
                (138, 69, 139, 74, p.COLOR_BACKGROUND),
            ],
        )
        self.assertEqual(sim.color, 0xABCD)

        # Missing config pointer -> config-dependent placeholders, while
        # bit depth and format/rate fields remain available from state.
        sim2 = _Rv32Simulator(image)
        sim2.configure(
            config_present=False,
            format_value=1,
            rate_index=3,
            bit_depth=16,
            state_word22=0,
        )
        sim2.run(0x48005940)
        draws2 = {(x, y, text) for x, y, text, _ in sim2.draws}
        self.assertIn((4, 1, "PCM"), draws2)
        self.assertIn((140, 1, "--"), draws2)
        self.assertIn((44, 52, "--"), draws2)
        self.assertIn((140, 52, "--"), draws2)
        self.assertIn((108, 33, "16-BIT"), draws2)
        self.assertIn((4, 33, " 96000 "), draws2)
        # No amber bar fill with an unavailable volume.
        self.assertFalse(any(fill[4] == p.COLOR_AMBER for fill in sim2.fills))

    def test_emulated_format_rates_gain_volume_boundaries(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            image = self._generated_image(Path(tmp_name))
        cases = [
            {
                "format_value": 2,
                "rate_index": 1,
                "bit_depth": 32,
                "gain_index": 0,
                "volume": 100,
                "expect_rate": "DOP128",
                "expect_format": "DSD",
                "expect_bit": "--",
                "expect_gain": "L",
                "expect_volume": "100",
                "volume_x": 132,
                "bar_fill": (84, 69, 156, 74, p.COLOR_AMBER),
            },
            {
                "format_value": 3,
                "rate_index": 3,
                "bit_depth": 16,
                "gain_index": 1,
                "volume": 0,
                "expect_rate": "DSD512",
                "expect_format": "DSD",
                "expect_bit": "--",
                "expect_gain": "M",
                "expect_volume": "0",
                "volume_x": 148,
                "bar_fill": None,
            },
            {
                # Out-of-range DOP index -> rate placeholder, format stays DSD.
                "format_value": 2,
                "rate_index": 4,
                "bit_depth": 8,
                "gain_index": 2,
                "volume": 5,
                "expect_rate": "--",
                "expect_format": "DSD",
                "expect_bit": "--",
                "expect_gain": "H",
                "expect_volume": "5",
                "volume_x": 148,
                "bar_fill": (84, 69, 87, 74, p.COLOR_AMBER),
            },
        ]
        for case in cases:
            with self.subTest(case=case):
                sim = _Rv32Simulator(image)
                sim.configure(
                    filter_index=2,
                    gain_index=case["gain_index"],
                    volume=case["volume"],
                    source=0,
                    format_value=case["format_value"],
                    rate_index=case["rate_index"],
                    bit_depth=case["bit_depth"],
                )
                sim.run(0x48005940)
                draws = {(x, y, text) for x, y, text, _ in sim.draws}
                self.assertIn((124, 1, "LL/F"), draws)  # 32px, right aligned
                self.assertIn((4, 33, case["expect_rate"]), draws)
                self.assertIn((4, 1, case["expect_format"]), draws)
                bit_x = 156 - len(case["expect_bit"]) * 8
                self.assertIn((bit_x, 33, case["expect_bit"]), draws)
                self.assertIn((44, 52, case["expect_gain"]), draws)
                volume_x = 156 - len(case["expect_volume"]) * 8
                self.assertEqual(volume_x, case["volume_x"])
                self.assertIn((volume_x, 52, case["expect_volume"]), draws)
                if case["bar_fill"]:
                    self.assertIn(case["bar_fill"], sim.fills)
                else:
                    self.assertFalse(
                        any(fill[4] == p.COLOR_AMBER for fill in sim.fills)
                    )

    def test_emulated_bit_depth_is_gated_by_pcm_format(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            image = self._generated_image(Path(tmp_name))

        cases = [
            (1, 16, "16-BIT"),
            (1, 24, "24-BIT"),
            (1, 32, "32-BIT"),
            (1, 8, "--"),
            (0, 24, "--"),
            (2, 16, "--"),
            (2, 24, "--"),
            (2, 32, "--"),
            (3, 16, "--"),
            (3, 24, "--"),
            (3, 32, "--"),
        ]
        for format_value, bit_depth, expected in cases:
            with self.subTest(format_value=format_value, bit_depth=bit_depth):
                sim = _Rv32Simulator(image)
                sim.configure(
                    format_value=format_value,
                    rate_index=0,
                    bit_depth=bit_depth,
                )
                sim.run(0x48005940)
                draws = {(x, y, text) for x, y, text, _ in sim.draws}
                bit_x = 156 - len(expected) * 8
                self.assertIn((bit_x, 33, expected), draws)
                for label in ("16-BIT", "24-BIT", "32-BIT"):
                    if label != expected:
                        self.assertNotIn(
                            (156 - len(label) * 8, 33, label),
                            draws,
                        )

    def test_compact_layout_constants_rules_and_bar_gaps(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        row_ys = [
            p.ROW_HEADER_Y,
            p.ROW_LABELS_Y,
            p.ROW_VALUES_Y,
            p.ROW_BOTTOM_LABELS_Y,
        ]
        self.assertEqual(row_ys, [1, 19, 33, 52])
        self.assertEqual(p.MARGIN_LEFT, 4)
        self.assertEqual(p.MARGIN_RIGHT, 156)
        self.assertEqual((p.RULE_HEADER_Y, p.RULE_MID_Y), (17, 50))
        self.assertEqual(
            (
                p.FORMAT_X,
                p.BIT_DEPTH_LABEL_X,
                p.GAIN_LABEL_X,
                p.GAIN_VALUE_X,
                p.VOL_LABEL_X,
            ),
            (4, 84, 4, 44, 84),
        )
        self.assertEqual(
            (
                p.VOLUME_BAR_X0,
                p.VOLUME_BAR_X1,
                p.VOLUME_BAR_Y0,
                p.VOLUME_BAR_Y1,
            ),
            (84, 156, 69, 74),
        )
        self.assertEqual(p.VOLUME_BAR_SEGMENTS, (102, 120, 138))
        self.assertEqual(p.VOLUME_BAR_WIDTH, 72)
        self.assertFalse(hasattr(p, "STATUS_X"))
        self.assertFalse(hasattr(p, "COAX_X"))

        # Rows use 16-row cells; used glyph ink stays in rows 3..12 (12 only
        # for '/'), asserted against raw font2 bytes below.
        ink_bands = [
            (row_ys[0] + 3, row_ys[0] + 12),
            *((y + 3, y + 11) for y in row_ys[1:]),
        ]
        for start, end in ink_bands:
            self.assertGreaterEqual(start, 0)
            self.assertLessEqual(end, 79)
        for (a0, a1), (b0, b1) in zip(ink_bands, ink_bands[1:]):
            self.assertLess(a1, b0)
            self.assertGreaterEqual(b0 - a1 - 1, 2)
        # Rules stay in the gaps and do not touch glyph ink.
        self.assertTrue(ink_bands[0][1] < p.RULE_HEADER_Y < ink_bands[1][0])
        self.assertTrue(ink_bands[2][1] < p.RULE_MID_Y < ink_bands[3][0])
        for rule_y in (p.RULE_HEADER_Y, p.RULE_MID_Y):
            self.assertFalse(
                any(start <= rule_y <= end for start, end in ink_bands)
            )
        # 5 px gap between row 3 ink and the 5-row bar, 6 px bottom margin.
        self.assertEqual(p.VOLUME_BAR_Y0 - ink_bands[3][1] - 1, 5)
        self.assertEqual(80 - p.VOLUME_BAR_Y1, 6)
        for segment in p.VOLUME_BAR_SEGMENTS:
            self.assertTrue(p.VOLUME_BAR_X0 < segment < p.VOLUME_BAR_X1)

    @classmethod
    def _c_string(cls, image_bytes, offset):
        end = image_bytes.index(0, offset)
        return image_bytes[offset:end].decode("ascii")

    @classmethod
    def _displayed_strings(cls, image_bytes):
        cave = [
            data[:-1].decode("ascii")
            for _, data in __import__("playback_info_patch").CAVE_STRINGS
            if data.endswith(b"\x00")
        ]
        filters = [
            cls._c_string(image_bytes, 0x1A624 + index * 5)
            for index in range(5)
        ]
        rates = []
        for base_offset, count in ((0x1A6FC, 10), (0x1A6BC, 4), (0x1A6DC, 4)):
            for index in range(count):
                rates.append(
                    cls._c_string(image_bytes, base_offset + index * 8)
                )
        return {
            "cave": cave,
            "filters": filters,
            "rates": rates,
            "formats": ["PCM", "DSD", "--"],
            "labels": ["RATE", "BIT DEPTH", "GAIN", "VOL"],
            "bit_depths": ["16-BIT", "24-BIT", "32-BIT", "--"],
            "gains": ["L", "M", "H", "--"],
            "volumes": [str(value) for value in range(101)] + ["--"],
        }

    @staticmethod
    def _font2_glyph_rows(image_bytes, char):
        index = ord(char) - 32
        offset = 0x1A9B4 + index * 16
        data = image_bytes[offset : offset + 16]
        rows = []
        for y in range(16):
            bit = y % 8
            plane = 0 if y < 8 else 8
            if any((data[plane + x] >> bit) & 1 for x in range(8)):
                rows.append(y)
        return rows

    def test_verified_font2_glyphs_widths_and_no_audio_token(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        image = self.original
        # Verify the selector-2 branch bytes in char_width (0x41BC branch to
        # 0x41F0) and the fixed `li a0,8; ret` bytes at 0x41F0..0x41F3.
        self.assertEqual(image[0x41BC:0x41C0].hex(), "5bda2702")
        self.assertEqual(image[0x41F0:0x41F4].hex(), "21458280")
        groups = self._displayed_strings(image)
        self.assertEqual(dict(p.CAVE_STRINGS)["RATE"], b"RATE\x00")
        self.assertNotIn("AUDIO", dict(p.CAVE_STRINGS))
        self.assertNotIn("PLAYBACK", dict(p.CAVE_STRINGS))
        self.assertNotIn("PLAYBACK", "".join(groups["cave"]))
        self.assertFalse(
            any(name in {"AUDIO", "COAX", "PLAYBACK"} for name, _ in p.CAVE_STRINGS)
        )
        self.assertEqual(
            groups["cave"],
            [
                "RATE",
                "BIT DEPTH",
                "GAIN",
                "16-BIT",
                "24-BIT",
                "32-BIT",
                "--",
            ],
        )
        self.assertEqual(
            groups["filters"], ["Fast", "Slow", "LL/F", "LL/S", "NOS"]
        )

        all_strings = set()
        for strings in groups.values():
            all_strings.update(strings)
        all_strings.add("PCM")
        self.assertNotIn("PLAYBACK", all_strings)
        self.assertNotIn("AUDIO", all_strings)
        self.assertNotIn("COAX", all_strings)
        for text in sorted(all_strings):
            self.assertTrue(text)
            for char in text:
                self.assertGreaterEqual(ord(char), 32)
                self.assertLessEqual(ord(char), 122)
            self.assertEqual(len(text) * 8, self._font2_text_width(image, text))

        # Every glyph used by the layout is covered by the 91-entry compact
        # font2 table (ASCII 32..122), has its 8x16 cell backed by 16 raw
        # bytes, and has ink inside rows 3..11 (3..12 only for '/').
        used_chars = set("".join(all_strings))
        for char in sorted(used_chars):
            index = ord(char) - 32
            self.assertGreaterEqual(index, 0)
            self.assertLess(index, 91)
            self.assertEqual(image[0x1A9B4 + 91 * 16], ord("F"))  # font1 header next
            rows = self._font2_glyph_rows(image, char)
            if char == " ":
                self.assertEqual(rows, [])
                continue
            self.assertTrue(rows)
            self.assertGreaterEqual(min(rows), 3)
            self.assertLessEqual(max(rows), 12 if char == "/" else 11)

        expected_widths = {
            "PCM": 24,
            "DSD": 24,
            "--": 16,
            "RATE": 32,
            "BIT DEPTH": 72,
            "GAIN": 32,
            "VOL": 24,
            "16-BIT": 48,
            "24-BIT": 48,
            "32-BIT": 48,
            "Fast": 32,
            "Slow": 32,
            "LL/F": 32,
            "LL/S": 32,
            "NOS": 24,
            "L": 8,
            "M": 8,
            "H": 8,
            "100": 24,
        }
        for text, expected in expected_widths.items():
            self.assertEqual(self._font2_text_width(image, text), expected)
            self.assertEqual(expected, len(text) * 8)

    def test_worst_case_widths_stay_within_margins_without_overlap(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        image = self.original
        width = lambda text: self._font2_text_width(image, text)
        groups = self._displayed_strings(image)

        def assert_boxes_in_bounds(boxes, label):
            for start, end, text in boxes:
                self.assertGreaterEqual(start, 0, (label, text))
                self.assertLessEqual(end, 160, (label, text))
                self.assertLessEqual(end, p.MARGIN_RIGHT, (label, text))

        # Header: left format token and right-aligned filter, no AUDIO/COAX.
        format_boxes = [
            (p.FORMAT_X, p.FORMAT_X + width(text), text)
            for text in groups["formats"]
        ]
        filter_boxes = [
            (p.MARGIN_RIGHT - width(text), p.MARGIN_RIGHT, text)
            for text in groups["filters"] + ["--"]
        ]
        for boxes, label in (
            (format_boxes, "row0 format"),
            (filter_boxes, "row0 filter"),
        ):
            assert_boxes_in_bounds(boxes, label)
        self.assertEqual(max(end for _, end, _ in format_boxes), 28)
        self.assertEqual(min(start for start, _, _ in filter_boxes), 124)
        self.assertLess(
            max(end for _, end, _ in format_boxes),
            min(start for start, _, _ in filter_boxes),
        )
        self.assertTrue(
            all(start == p.MARGIN_LEFT for start, _, _ in format_boxes)
        )
        self.assertTrue(
            all(end == p.MARGIN_RIGHT for _, end, _ in filter_boxes)
        )

        # Row 1: RATE and right-aligned BIT DEPTH (both always shown).
        rate_label_box = (
            p.MARGIN_LEFT,
            p.MARGIN_LEFT + width("RATE"),
            "RATE",
        )
        bit_label_box = (
            p.BIT_DEPTH_LABEL_X,
            p.BIT_DEPTH_LABEL_X + width("BIT DEPTH"),
            "BIT DEPTH",
        )
        assert_boxes_in_bounds([rate_label_box, bit_label_box], "row1")
        self.assertLessEqual(rate_label_box[1], bit_label_box[0])
        self.assertEqual(rate_label_box[1], 36)
        self.assertEqual(bit_label_box[0], 84)
        self.assertEqual(bit_label_box[1], 156)

        # Row 2: worst rate width and right-aligned bit depth/placeholder.
        rate_boxes = [
            (p.MARGIN_LEFT, p.MARGIN_LEFT + width(text), text)
            for text in groups["rates"] + ["--"]
        ]
        bit_depth_boxes = [
            (p.MARGIN_RIGHT - width(text), p.MARGIN_RIGHT, text)
            for text in groups["bit_depths"]
        ]
        assert_boxes_in_bounds(rate_boxes, "row2 rate")
        assert_boxes_in_bounds(bit_depth_boxes, "row2 bit depth")
        self.assertEqual(max(end for _, end, _ in rate_boxes), 60)
        self.assertEqual(min(start for start, _, _ in rate_boxes), 4)
        self.assertEqual(min(start for start, _, _ in bit_depth_boxes), 108)
        self.assertEqual(max(start for start, _, _ in bit_depth_boxes), 140)
        self.assertLess(
            max(end for _, end, _ in rate_boxes),
            min(start for start, _, _ in bit_depth_boxes),
        )
        self.assertTrue(
            all(end == 156 for _, end, _ in bit_depth_boxes)
        )

        # Row 3: GAIN label/value, VOL label, right-aligned volume value.
        gain_label_box = (
            p.GAIN_LABEL_X,
            p.GAIN_LABEL_X + width("GAIN"),
            "GAIN",
        )
        gain_value_boxes = [
            (
                p.GAIN_VALUE_X,
                p.GAIN_VALUE_X + width(text),
                text,
            )
            for text in groups["gains"]
        ]
        vol_label_box = (
            p.VOL_LABEL_X,
            p.VOL_LABEL_X + width("VOL"),
            "VOL",
        )
        volume_boxes = [
            (p.MARGIN_RIGHT - width(text), p.MARGIN_RIGHT, text)
            for text in groups["volumes"]
        ]
        assert_boxes_in_bounds(
            [gain_label_box, *gain_value_boxes, vol_label_box, *volume_boxes],
            "row3",
        )
        self.assertEqual(gain_label_box[1], 36)
        self.assertEqual(min(start for start, _, _ in gain_value_boxes), 44)
        self.assertLess(
            gain_label_box[1], min(start for start, _, _ in gain_value_boxes)
        )
        self.assertEqual(
            max(
                end
                for start, end, text in gain_value_boxes
                if text in {"L", "M", "H"}
            ),
            52,
        )
        self.assertEqual(
            max(end for _, end, _ in gain_value_boxes),
            60,
        )
        self.assertEqual(p.VOL_LABEL_X, 84)
        self.assertLess(
            max(end for _, end, _ in gain_value_boxes),
            vol_label_box[0],
        )
        self.assertEqual(vol_label_box[1], 108)
        self.assertEqual(min(start for start, _, _ in volume_boxes), 132)
        self.assertEqual(max(start for start, _, _ in volume_boxes), 148)
        self.assertLess(
            vol_label_box[1], min(start for start, _, _ in volume_boxes)
        )
        self.assertTrue(
            all(end == p.MARGIN_RIGHT for _, end, _ in volume_boxes)
        )

    def test_emulated_worst_case_rows_do_not_overlap(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            image = self._generated_image(Path(tmp_name))
        cases = [
            dict(
                filter_index=4,
                gain_index=0,
                volume=100,
                source=2,
                format_value=2,
                rate_index=1,
                bit_depth=24,
            ),
            dict(
                filter_index=3,
                gain_index=1,
                volume=0,
                source=0,
                format_value=1,
                rate_index=9,
                bit_depth=24,
            ),
        ]
        for case in cases:
            with self.subTest(case=case):
                sim = _Rv32Simulator(image)
                sim.configure(**case)
                sim.run(0x48005940)
                self.assertEqual(len(sim.draws), 10)
                rows = {}
                for x, y, text, _ in sim.draws:
                    self.assertIn(y, (1, 19, 33, 52))
                    width = self._font2_text_width(image, text)
                    self.assertGreaterEqual(x, 0)
                    self.assertLessEqual(x + width, 160)
                    rows.setdefault(y, []).append((x, x + width, text))
                self.assertEqual(
                    {y: len(items) for y, items in rows.items()},
                    {1: 2, 19: 2, 33: 2, 52: 4},
                )
                for y, boxes in rows.items():
                    ordered = sorted(boxes)
                    for (_, end, left), (start, _, right) in zip(
                        ordered, ordered[1:]
                    ):
                        self.assertLessEqual(
                            end,
                            start,
                            f"row {y}: {left!r} overlaps {right!r}",
                        )
                self.assertIn((84, 69, 156, 74, p.COLOR_BAR_BACKGROUND), sim.fills)
                self.assertEqual(
                    sim.fills[1:3],
                    [
                        (4, 17, 156, 18, p.COLOR_DIVIDER),
                        (4, 50, 156, 51, p.COLOR_DIVIDER),
                    ],
                )

    def test_emulated_volume_redraw_stub_gates_by_screen_mode(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            image = self._generated_image(Path(tmp_name))

        # Playback screen mode 3: redraw playback info, never the volume OSD.
        for state_byte in (3, 3 | 8):
            sim = _Rv32Simulator(image, state_byte0=state_byte)
            sim.run(p._CAVE_LABELS["VOL_REDRAW_STUB"])
            self.assertEqual(len(sim.playback_redraw_calls), 1)
            self.assertEqual(sim.volume_osd_calls, [])
            self.assertEqual(sim.regs[1], sim.return_sentinel)
            self.assertEqual(sim.regs[2], 0x20001FF0)
            self.assertEqual(sim._read(STATE_BASE, 1)[0], state_byte)

        # Volume OSD mode 4 (or any other screen): tail-call original 0x76ac(0)
        # and preserve the caller return address without touching state.
        for state_byte in (4, 4 | 8, 6):
            sim = _Rv32Simulator(image, state_byte0=state_byte)
            sim.regs[10] = 99
            sim.run(p._CAVE_LABELS["VOL_REDRAW_STUB"])
            self.assertEqual(sim.playback_redraw_calls, [])
            self.assertEqual(sim.volume_osd_calls, [0])
            self.assertEqual(sim.regs[1], sim.return_sentinel)
            self.assertEqual(sim.regs[2], 0x20001FF0)
            self.assertEqual(sim._read(STATE_BASE, 1)[0], state_byte)

    def test_emulated_volume_open_stub_gates_by_screen_mode(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            image = self._generated_image(Path(tmp_name))

        # Mode 3 with bit3 already set: call original volume handler, keep
        # mode 3 and bit3, consume via handler, jump to original epilogue.
        sim = _Rv32Simulator(image, state_byte0=3 | 8)
        outer_return = sim.return_sentinel
        sim._write32(0x20001FF0 + 12, outer_return)
        sim.regs[1] = 0x48005170  # original post-open return address
        sim.run(p._CAVE_LABELS["VOL_OPEN_STUB"])
        self.assertEqual(len(sim.volume_handler_calls), 1)
        self.assertEqual(sim.backlight_calls, [])
        self.assertEqual(sim.volume_open_calls, [])
        self.assertEqual(sim.volume_epilogue_calls, [True])
        self.assertEqual(sim._read(STATE_BASE, 1)[0], 3 | 8)
        self.assertEqual(sim.regs[1], outer_return)
        self.assertEqual(sim.regs[2], 0x20002000)
        self.assertEqual(sim.pc, outer_return)

        # Mode 3 with bit3 clear: handler, then backlight and bit3 set, keeping
        # mode 3 and returning through the original epilogue.
        sim2 = _Rv32Simulator(image, state_byte0=3)
        sim2._write32(0x20001FF0 + 12, outer_return)
        sim2.regs[1] = 0x48005170
        sim2.run(p._CAVE_LABELS["VOL_OPEN_STUB"])
        self.assertEqual(len(sim2.volume_handler_calls), 1)
        self.assertEqual(len(sim2.backlight_calls), 1)
        self.assertEqual(sim2.volume_open_calls, [])
        self.assertEqual(sim2.volume_epilogue_calls, [True])
        self.assertEqual(sim2._read(STATE_BASE, 1)[0], 3 | 8)
        self.assertEqual(sim2.regs[1], outer_return)
        self.assertEqual(sim2.regs[2], 0x20002000)

        # Other modes (including existing mode 4 OSD): tail-call original
        # 0x77b0 with ra/a0/sp/state preserved for the caller's mode-4 write.
        for state_byte in (4, 4 | 8, 6):
            sim3 = _Rv32Simulator(image, state_byte0=state_byte)
            sim3.regs[1] = sim3.return_sentinel
            sim3.run(p._CAVE_LABELS["VOL_OPEN_STUB"])
            self.assertEqual(sim3.volume_handler_calls, [])
            self.assertEqual(sim3.backlight_calls, [])
            self.assertEqual(len(sim3.volume_open_calls), 1)
            self.assertEqual(sim3.volume_epilogue_calls, [])
            self.assertEqual(sim3.regs[1], sim3.return_sentinel)
            self.assertEqual(sim3.regs[2], 0x20001FF0)
            self.assertEqual(sim3._read(STATE_BASE, 1)[0], state_byte)

    def test_emulated_volume_full_chain_keeps_playback_mode_and_updates_volume(self):
        sys.path.insert(0, str(TOOLS))
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            image = self._generated_image(Path(tmp_name))

        # These original handler instructions are Andes custom forms; assert
        # their raw bytes and emulate only those four PC behaviors so the real
        # 0x77f8 handler + patched call sites + patched stubs execute together.
        for offset, expected_hex in (
            (0x77F8, "4111"),  # c.addi sp,-16
            (0x77FA, "06c6"),  # c.swsp ra,12(sp)
            (0x7804, "2b248777"),  # lwgp s0, state+12 config pointer
            (0x7808, "5b58a500"),  # branch key == 10 -> 0x7818
            (0x780C, "5b5eb502"),  # branch key == 11 -> 0x7848
            (0x7810, "b240"),  # c.lw ra,12(sp)
            (0x7812, "2244"),  # c.lw s0,8(sp)
            (0x7814, "4101"),  # c.addi sp,16
            (0x7816, "8280"),  # c.jr ra
            (0x781C, "dbd64740"),  # branch volume == 100 -> 0x7828
            (0x784C, "01c5"),  # c.beqz a0, 0x7854 (volume zero clamp)
            (0x784E, "7d15"),  # c.addi a0,-1
            (0x786C, "55b7"),  # c.j 0x7810
        ):
            size = 2 if offset in (0x77F8, 0x77FA, 0x7810, 0x7812,
                                   0x7814, 0x7816, 0x784C, 0x784E,
                                   0x786C) else 4
            self.assertEqual(
                self.original[offset : offset + size].hex(), expected_hex
            )

        def install_handler_hooks(sim):
            def addi_sp(delta, next_pc):
                def hook(s):
                    s.regs[2] = (s.regs[2] + delta) & 0xFFFFFFFF
                    return next_pc
                return hook

            def load_word(rd, imm, next_pc):
                def hook(s):
                    s._setreg(rd, s._read32(s.regs[2] + imm))
                    return next_pc
                return hook

            sim.pc_hooks[0x480077F8] = addi_sp(-16, 0x480077FA)
            def store_ra_sp(s):
                s._write32(s.regs[2] + 12, s.regs[1])
                return 0x480077FC
            sim.pc_hooks[0x480077FA] = store_ra_sp
            sim.pc_hooks[0x48007804] = lambda s: (
                s._setreg(8, s._read32(STATE_BASE + 12)),
                0x48007808,
            )[1]
            sim.pc_hooks[0x48007808] = lambda s: (
                0x48007818 if s.regs[10] == 10 else 0x4800780C
            )
            sim.pc_hooks[0x4800780C] = lambda s: (
                0x48007848 if s.regs[10] == 11 else 0x48007810
            )
            sim.pc_hooks[0x48007810] = load_word(1, 12, 0x48007812)
            sim.pc_hooks[0x48007812] = load_word(8, 8, 0x48007814)
            sim.pc_hooks[0x48007814] = addi_sp(16, 0x48007816)
            sim.pc_hooks[0x48007816] = lambda s: s.regs[1]
            sim.pc_hooks[0x4800781C] = lambda s: (
                0x48007828 if s.regs[15] == 100 else 0x48007820
            )
            sim.pc_hooks[0x4800784C] = lambda s: (
                0x48007854 if s.regs[10] == 0 else 0x4800784E
            )
            sim.pc_hooks[0x4800784E] = lambda s: (
                s._setreg(10, (s.regs[10] - 1) & 0xFF),
                0x48007850,
            )[1]
            sim.pc_hooks[0x4800786C] = lambda s: 0x48007810

        cases = [
            (10, 42, 43),
            (11, 43, 42),
            (10, 100, 100),
            (11, 0, 0),
        ]
        for key, initial_volume, expected_volume in cases:
            with self.subTest(key=key, initial_volume=initial_volume):
                sim = _Rv32Simulator(image, state_byte0=3 | 8)
                sim.configure(volume=initial_volume)
                sim.mock_volume_handler = False
                sim.key_value = key
                install_handler_hooks(sim)
                sim._write32(0x20001FF0 + 12, sim.return_sentinel)
                sim.regs[1] = 0x48005170
                sim.run(p._CAVE_LABELS["VOL_OPEN_STUB"])

                self.assertEqual(
                    sim._read(CONFIG_BASE + 14, 1)[0], expected_volume
                )
                self.assertEqual(sim._read(STATE_BASE, 1)[0], 3 | 8)
                self.assertEqual(len(sim.playback_redraw_calls), 1)
                self.assertEqual(sim.volume_osd_calls, [])
                self.assertEqual(
                    sim.apply_volume_calls, [(expected_volume, 1)]
                )
                self.assertEqual(len(sim.consume_key_calls), 1)
                self.assertEqual(sim.volume_handler_calls, [])
                self.assertEqual(sim.volume_open_calls, [])
                self.assertEqual(sim.backlight_calls, [])
                self.assertEqual(sim.volume_epilogue_calls, [True])
                self.assertEqual(sim.pc, sim.return_sentinel)
                self.assertEqual(sim.regs[2], 0x20002000)

    def test_temp_output_names_cannot_escape_temp_dir(self):
        sys.path.insert(0, str(TOOLS))
        import dc04u_firmware_patch as patch
        import playback_info_patch as p

        bad_names = [
            "/tmp/evil.bin",
            "../evil.bin",
            "sub/evil.bin",
            "sub\\evil.bin",
            ".",
            "..",
            "",
        ]
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            for bad in bad_names:
                with self.subTest(output_name=bad):
                    with self.assertRaises(patch.PatchError):
                        p.generate_candidate(
                            FIRMWARE, temp_root=tmp, output_name=bad
                        )
                    self.assertEqual(list(tmp.iterdir()), [])
                with self.subTest(manifest_name=bad):
                    with self.assertRaises(patch.PatchError):
                        p.generate_candidate(
                            FIRMWARE, temp_root=tmp, manifest_name=bad
                        )
                    self.assertEqual(list(tmp.iterdir()), [])

    def test_temp_root_creation_oserror_becomes_patch_error(self):
        sys.path.insert(0, str(TOOLS))
        import dc04u_firmware_patch as patch
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            with mock.patch.object(
                p.tempfile,
                "mkdtemp",
                side_effect=PermissionError("read-only temp root"),
            ):
                with self.assertRaises(patch.PatchError) as ctx:
                    p.generate_candidate(FIRMWARE, temp_root=tmp)
            self.assertIn("temporary directory", str(ctx.exception).lower())
            self.assertEqual(list(tmp.iterdir()), [])

    def test_generate_candidate_refuses_source_changed_after_validation(self):
        sys.path.insert(0, str(TOOLS))
        import dc04u_firmware_patch as patch
        import playback_info_patch as p

        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source_copy = tmp / "source.bin"
            source_copy.write_bytes(self.original)
            real_build = p.build_patch_spec

            def mutate_source_after_validation(source_bytes):
                spec = real_build(source_bytes)
                changed = bytearray(source_bytes)
                changed[0x100] ^= 1
                source_copy.write_bytes(changed)
                return spec

            with mock.patch.object(
                p,
                "build_patch_spec",
                side_effect=mutate_source_after_validation,
            ):
                with self.assertRaises(patch.PatchError) as ctx:
                    p.generate_candidate(source_copy, temp_root=tmp)
            self.assertIn("does not match expected", str(ctx.exception))

    @staticmethod
    def _font2_text_width(image_bytes, text):
        return 8 * len(text)


if __name__ == "__main__":
    unittest.main()
