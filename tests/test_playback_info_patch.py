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
    }

    def __init__(self, image_bytes, *, state_byte1=0):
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
        self.color = 0
        self.frames_count = 0
        self.steps = 0

        # Reproduce the boot copy of the gain letters table into low RAM.
        self._write(GAIN_TABLE_ADDR, b"L\x00M\x00H\x00\x00\x00")
        # State/config/audio defaults for a scenario.
        self._write32(STATE_BASE + 12, CONFIG_BASE)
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
    ):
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
            if self.pc in self.HELPERS:
                self._exec_helper(self.HELPERS[self.pc])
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
        self.assertEqual(len(operations), 2 + 1 + len(p.CAVE_STRINGS))
        self.assertEqual(operations[0]["offset"], 0x5940)
        self.assertEqual(operations[0]["replacement_hex"], p.COMPACT_ENTRY_PATCH.hex())
        self.assertEqual(operations[0]["replacement_hex"], "6f30110c")
        self.assertEqual(operations[1]["offset"], 0x5ADC)
        self.assertEqual(operations[1]["replacement_hex"], "6f300171")
        self.assertEqual(operations[2]["offset"], 0x191EC)
        self.assertEqual(operations[2]["replacement_hex"], p._CODE_BYTES.hex())
        self.assertEqual(len(p._CODE_BYTES) % 4, 0)

        # Entry JAL x0 instructions must decode to the cave labels.
        for offset, vma, target in (
            (0x5940, 0x48005940, p._CAVE_LABELS["COMMON"]),
            (0x5ADC, 0x48005ADC, p._CAVE_LABELS["EXT_STUB"]),
        ):
            op = next(item for item in operations if item["offset"] == offset)
            word = struct.unpack("<I", bytes.fromhex(op["replacement_hex"]))[0]
            self.assertEqual(word & 0x7F, 0x6F)
            self.assertEqual((word >> 7) & 31, 0)  # jal x0 (tail jump)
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
            ("PLAYBACK", b"PLAYBACK\x00"),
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
        self.assertLessEqual(cave_end, 0x19FFF + 1)
        self.assertTrue(all(self.original[cave_start:cave_end][i] == 0 for i in range(p._CAVE_PAYLOAD_LENGTH)))

        self.assertIn("PLAYBACK", "".join(n for n, _ in p.CAVE_STRINGS))
        self.assertIn("PLACEHOLDER", dict(p.CAVE_STRINGS))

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
        self.assertEqual(
            hashlib.sha256(p._CODE_BYTES).hexdigest(),
            "4e1bb827d1f3c5f9b583562f3e025fa526f202afedc407daed59d320ccaa25cf",
        )
        # Entry stubs: extended stub writes 100 to state+1; compact jumps to common.
        self.assertEqual(p._CAVE_LABELS["STR_PLACEHOLDER"], 0x48019686)
        self.assertEqual(p._CAVE_LABELS["STR_PLAYBACK"], 0x48019654)
        self.assertEqual(p._CAVE_LABELS["STR_RATE"], 0x4801965D)
        self.assertEqual(p._CAVE_LABELS["STR_BIT_DEPTH"], 0x48019662)
        self.assertEqual(p._CAVE_LABELS["STR_GAIN"], 0x4801966C)
        self.assertEqual(p._CAVE_LABELS["STR_BIT_16"], 0x48019671)
        self.assertEqual(p._CAVE_LABELS["STR_BIT_24"], 0x48019678)
        self.assertEqual(p._CAVE_LABELS["STR_BIT_32"], 0x4801967F)
        self.assertEqual(
            {name: offset for name, offset in p._STRING_OFFSETS.items()},
            {
                "PLAYBACK": 0x19654,
                "RATE": 0x1965D,
                "BIT_DEPTH": 0x19662,
                "GAIN": 0x1966C,
                "BIT_16": 0x19671,
                "BIT_24": 0x19678,
                "BIT_32": 0x1967F,
                "PLACEHOLDER": 0x19686,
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

    def test_emulated_pcm_layout_and_colors(self):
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
        self.assertEqual(sim.fonts, [1])
        self.assertEqual(sim.rotations, [0])
        expected_rate = self.original[0x1A714:0x1A71C].split(b"\x00")[0].decode()
        self.assertEqual(expected_rate, " 96000 ")

        draws = {(x, y, text): color for x, y, text, color in sim.draws}
        self.assertEqual(draws[(4, 0, "PLAYBACK")], p.COLOR_MUTED)
        self.assertEqual(draws[(123, 0, "Fast")], p.COLOR_MUTED)
        self.assertEqual(draws[(4, 15, "RATE")], p.COLOR_MUTED)
        self.assertEqual(draws[(67, 15, "BIT DEPTH")], p.COLOR_MUTED)
        self.assertEqual(draws[(60, 45, "GAIN")], p.COLOR_MUTED)
        self.assertEqual(draws[(120, 45, "VOL")], p.COLOR_MUTED)
        self.assertEqual(draws[(4, 30, " 96000 ")], p.COLOR_WARM_WHITE)
        self.assertEqual(draws[(4, 45, "PCM")], p.COLOR_PALE_BLUE)
        self.assertEqual(draws[(32, 59, "COAX")], p.COLOR_PALE_BLUE)
        self.assertEqual(draws[(100, 30, "24-BIT")], p.COLOR_AMBER)
        self.assertEqual(draws[(4, 59, "H")], p.COLOR_WARM_WHITE)
        self.assertEqual(draws[(136, 59, "72")], p.COLOR_WARM_WHITE)

        self.assertEqual(
            sim.fills,
            [
                (0, 0, 160, 80, p.COLOR_BACKGROUND),
                (4, 17, 156, 18, p.COLOR_DIVIDER),
                (4, 47, 156, 48, p.COLOR_DIVIDER),
                (88, 76, 156, 80, p.COLOR_BAR_BACKGROUND),
                (88, 76, 136, 80, p.COLOR_AMBER),
                (105, 76, 106, 80, p.COLOR_BACKGROUND),
                (122, 76, 123, 80, p.COLOR_BACKGROUND),
                (139, 76, 140, 80, p.COLOR_BACKGROUND),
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
        self.assertIn((136, 0, "--"), draws)  # filter
        self.assertIn((4, 30, "--"), draws)  # sample rate
        self.assertIn((4, 45, "--"), draws)  # format
        self.assertIn((136, 30, "--"), draws)  # bit depth
        self.assertIn((4, 59, "--"), draws)  # gain
        self.assertIn((136, 59, "--"), draws)  # volume
        self.assertFalse(any(text == "COAX" for _, _, text, _ in sim.draws))
        # Empty bar: background and segment lines only, no amber fill call.
        self.assertEqual(
            sim.fills,
            [
                (0, 0, 160, 80, p.COLOR_BACKGROUND),
                (4, 17, 156, 18, p.COLOR_DIVIDER),
                (4, 47, 156, 48, p.COLOR_DIVIDER),
                (88, 76, 156, 80, p.COLOR_BAR_BACKGROUND),
                (105, 76, 106, 80, p.COLOR_BACKGROUND),
                (122, 76, 123, 80, p.COLOR_BACKGROUND),
                (139, 76, 140, 80, p.COLOR_BACKGROUND),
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
        self.assertIn((136, 0, "--"), draws2)
        self.assertIn((4, 59, "--"), draws2)
        self.assertIn((136, 59, "--"), draws2)
        self.assertIn((4, 45, "PCM"), draws2)
        self.assertIn((100, 30, "16-BIT"), draws2)
        self.assertIn((4, 30, " 96000 "), draws2)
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
                "volume_x": 126,
                "bar_fill": (88, 76, 156, 80, p.COLOR_AMBER),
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
                "volume_x": 146,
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
                "volume_x": 146,
                "bar_fill": (88, 76, 91, 80, p.COLOR_AMBER),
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
                self.assertIn((4, 0, "PLAYBACK"), draws)
                self.assertIn((122, 0, "LL/F"), draws)  # 34px in font1, right aligned
                self.assertIn((4, 30, case["expect_rate"]), draws)
                self.assertIn((4, 45, case["expect_format"]), draws)
                bit_x = 156 - self._font1_text_width(image, case["expect_bit"])
                self.assertIn((bit_x, 30, case["expect_bit"]), draws)
                self.assertIn((4, 59, case["expect_gain"]), draws)
                volume_x = 156 - self._font1_text_width(
                    image, case["expect_volume"]
                )
                self.assertEqual(volume_x, case["volume_x"])
                self.assertIn((volume_x, 59, case["expect_volume"]), draws)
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
                bit_x = 156 - self._font1_text_width(image, expected)
                self.assertIn((bit_x, 30, expected), draws)
                for label in ("16-BIT", "24-BIT", "32-BIT"):
                    if label != expected:
                        self.assertNotIn(
                            (156 - self._font1_text_width(image, label), 30, label),
                            draws,
                        )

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
    def _font1_text_width(image_bytes, text):
        return sum(
            image_bytes[0x1AF6C + (ord(char) - 32) * 61] for char in text
        )


if __name__ == "__main__":
    unittest.main()
