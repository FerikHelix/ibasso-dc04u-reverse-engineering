import hashlib
import json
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
TOOL = TOOLS / "dc04u_firmware.py"
EXPECTED_SHA256 = "fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed"

sys.path.insert(0, str(TOOLS))
import dc04u_firmware as fw  # noqa: E402


def _repair_cpu_checksum(data: bytes) -> bytes:
    """Return a copy with the CPU stored checksum updated to match its bytes."""
    mutable = bytearray(data)
    cpu_end = 0x568B6
    observed = sum(mutable[0:cpu_end]) - sum(mutable[44:48])
    struct.pack_into("<I", mutable, 44, observed)
    return bytes(mutable)


class Dc04uFirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = FIRMWARE.read_bytes()

    def test_original_firmware_digest_expected(self):
        self.assertEqual(len(self.original), 621008)
        self.assertEqual(hashlib.sha256(self.original).hexdigest(), EXPECTED_SHA256)

    def test_valid_image_header_sections_checksums_and_metadata(self):
        report = fw.analyze_file(FIRMWARE)

        self.assertTrue(report["ok"])
        self.assertTrue(report["valid"])
        self.assertEqual(report["input"]["size"], 621008)
        self.assertEqual(report["input"]["sha256"], EXPECTED_SHA256)

        header = report["header"]
        self.assertEqual(header["unknown_offset0"]["offset"], 0)
        self.assertEqual(header["unknown_offset0"]["value"], 0x0A40006F)
        self.assertEqual(header["unknown_offset0"]["hex"], "0x0A40006F")
        self.assertFalse(header["unknown_offset0"]["known"])
        self.assertEqual(header["magic"]["offset"], 4)
        self.assertEqual(header["magic"]["value"], 0x40565053)
        self.assertEqual(header["user_flag"]["offset"], 12)
        self.assertEqual(header["user_flag"]["value"], 0x4F414D41)
        self.assertEqual(header["code_region_address"]["offset"], 8)
        self.assertEqual(header["code_region_address"]["value"], 0x48001000)
        self.assertEqual(header["code_region_size"]["offset"], 16)
        self.assertEqual(header["code_region_size"]["value"], 0x19000)
        self.assertEqual(header["build_date_pointer"]["offset"], 20)
        self.assertEqual(header["build_date_pointer"]["value"], 0x4802CDF4)
        self.assertEqual(header["build_time_pointer"]["offset"], 24)
        self.assertEqual(header["build_time_pointer"]["value"], 0x4802CE00)
        self.assertEqual(header["section_count"]["offset"], 28)
        self.assertEqual(header["section_count"]["value"], 4)

        sections = report["sections"]
        self.assertEqual([s["name"] for s in sections], ["CPU", "MOD", "PBK", "EXT"])
        cpu, mod, pbk, ext = sections
        self.assertEqual((cpu["file_offset"], cpu["size"], cpu["load_address"]), (0, 0x568B6, 0x48000000))
        self.assertEqual(cpu["stored_checksum"], 0x021738E6)
        self.assertEqual(cpu["checksum"]["observed"], 0x021738E6)
        self.assertTrue(cpu["checksum"]["match"])
        self.assertEqual(cpu["checksum"]["excluded_image_range"]["offset"], 44)
        self.assertEqual(cpu["checksum"]["excluded_image_range"]["length"], 4)
        self.assertEqual((mod["file_offset"], mod["size"], mod["load_address"]), (0x80000, 0x179D0, 0x48080000))
        self.assertEqual(mod["stored_checksum"], 0x00ACFC34)
        self.assertEqual(mod["checksum"]["observed"], 0x00ACFC34)
        self.assertTrue(mod["checksum"]["match"])
        for section in (pbk, ext):
            self.assertEqual(section["file_offset"], 0x98000)
            self.assertEqual(section["size"], 0)
            self.assertEqual(section["stored_checksum"], 0)
            self.assertTrue(section["range_valid"])
            self.assertTrue(section["checksum"]["match"])
        self.assertTrue(all(s["range_valid"] for s in sections))
        self.assertTrue(report["checks"]["sections_in_bounds"])
        self.assertTrue(report["checks"]["checksums_match"])
        self.assertEqual(report["errors"], [])
        self.assertTrue(any("offset 0" in w for w in report["warnings"]))

        metadata = report["build_metadata"]
        self.assertEqual(metadata["date"]["value"], "Dec 16 2026")
        self.assertEqual(metadata["date"]["file_offset"], 0x2CDF4)
        self.assertEqual(metadata["date"]["status"], "ok")
        self.assertEqual(metadata["time"]["value"], "14:18:02")
        self.assertEqual(metadata["time"]["file_offset"], 0x2CE00)
        self.assertEqual(metadata["time"]["status"], "ok")
        self.assertTrue(metadata["all_resolved"])

    def test_cli_json_outputs_valid_report(self):
        result = subprocess.run(
            [sys.executable, str(TOOL), str(FIRMWARE), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["valid"])
        self.assertEqual(report["header"]["magic"]["value"], 0x40565053)
        self.assertEqual(report["header"]["user_flag"]["value"], 0x4F414D41)
        self.assertEqual(report["header"]["code_region_address"]["value"], 0x48001000)
        self.assertEqual(report["header"]["code_region_size"]["value"], 0x19000)
        self.assertEqual(len(report["sections"]), 4)
        self.assertEqual(report["build_metadata"]["date"]["value"], "Dec 16 2026")
        self.assertEqual(report["build_metadata"]["time"]["value"], "14:18:02")

    def test_malformed_magic_rejected(self):
        mutated = bytearray(self.original)
        mutated[4:8] = b"BAD!"
        with self.assertRaises(fw.FirmwareError) as ctx:
            fw.parse_firmware(bytes(mutated))
        self.assertIn("magic", str(ctx.exception).lower())
        self.assertIn("offset 4", str(ctx.exception))

        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "bad_magic.bin"
            bad_path.write_bytes(bytes(mutated))
            result = subprocess.run(
                [sys.executable, str(TOOL), str(bad_path), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 1)
            error_report = json.loads(result.stdout)
            self.assertFalse(error_report["ok"])
            self.assertFalse(error_report["valid"])
            self.assertIn("magic", error_report["error"].lower())
            self.assertNotIn("sections", error_report)

    def test_malformed_user_flag_rejected(self):
        mutated = bytearray(self.original)
        mutated[12:16] = b"XXXX"
        with self.assertRaises(fw.FirmwareError) as ctx:
            fw.parse_firmware(bytes(mutated))
        self.assertIn("user flag", str(ctx.exception).lower())
        self.assertIn("AMAO", str(ctx.exception))

    def test_truncated_section_table_rejected(self):
        mutated = bytearray(self.original)
        struct.pack_into("<I", mutated, 28, 100000)
        with self.assertRaises(fw.FirmwareError) as ctx:
            fw.parse_firmware(bytes(mutated))
        self.assertIn("section table", str(ctx.exception).lower())

    def test_out_of_bounds_section_reported_invalid_and_not_extracted(self):
        mutated = bytearray(self.original)
        struct.pack_into("<I", mutated, 48 + 8, 0x100000)  # MOD size beyond file
        mutated_bytes = _repair_cpu_checksum(bytes(mutated))
        report = fw.parse_firmware(mutated_bytes)
        mod = report["sections"][1]
        self.assertFalse(mod["range_valid"])
        self.assertIsNotNone(mod["range_error"])
        self.assertFalse(mod["checksum"]["evaluated"])
        self.assertFalse(mod["checksum"]["match"])
        self.assertIsNone(mod["sha256"])
        self.assertFalse(report["checks"]["sections_in_bounds"])
        self.assertFalse(report["valid"])
        self.assertTrue(any("MOD" in error for error in report["errors"]))

        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "oob.bin"
            bad_path.write_bytes(mutated_bytes)
            out_dir = Path(tmp) / "extract"
            with self.assertRaises(fw.ExtractionError) as ctx:
                fw.extract_sections(bad_path, out_dir, ["MOD"])
            self.assertIn("out-of-bounds", str(ctx.exception).lower())
            self.assertFalse(out_dir.exists())

    def test_checksum_mismatch_reports_affected_section(self):
        mutated = bytearray(self.original)
        mutated[0x80010] ^= 0x01  # inside MOD, outside CPU
        report = fw.parse_firmware(bytes(mutated))
        cpu, mod = report["sections"][0], report["sections"][1]
        self.assertTrue(cpu["checksum"]["match"])
        self.assertFalse(mod["checksum"]["match"])
        self.assertNotEqual(mod["checksum"]["observed"], mod["stored_checksum"])
        self.assertFalse(report["checks"]["checksums_match"])
        self.assertFalse(report["valid"])
        self.assertTrue(
            any("Checksum mismatch" in error and "MOD" in error for error in report["errors"])
        )

    def test_invalid_metadata_pointer_unknown_with_warning(self):
        mutated = bytearray(self.original)
        struct.pack_into("<I", mutated, 20, 0x48FFFFFF)
        mutated_bytes = _repair_cpu_checksum(bytes(mutated))
        report = fw.parse_firmware(mutated_bytes)
        date = report["build_metadata"]["date"]
        self.assertEqual(date["status"], "unknown")
        self.assertIsNone(date["value"])
        self.assertIn("outside image bounds", date["error"])
        self.assertTrue(any("Build date" in warning for warning in report["warnings"]))
        time = report["build_metadata"]["time"]
        self.assertEqual(time["status"], "ok")
        self.assertEqual(time["value"], "14:18:02")
        self.assertEqual(len(report["sections"]), 4)
        self.assertTrue(report["checks"]["sections_in_bounds"])
        self.assertTrue(report["checks"]["checksums_match"])
        self.assertTrue(report["valid"])
        self.assertFalse(report["checks"]["metadata_resolved"])

    def test_safe_extraction_digest_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "fresh_extract"
            report = fw.analyze_file(FIRMWARE)
            extraction = fw.extract_sections(FIRMWARE, out_dir, report=report)

            self.assertTrue(out_dir.is_dir())
            self.assertTrue(extraction["all_digests_match"])
            self.assertTrue(extraction["source_image"]["unchanged"])
            self.assertEqual(extraction["source_image"]["sha256_before"], EXPECTED_SHA256)
            self.assertEqual(extraction["source_image"]["sha256_after"], EXPECTED_SHA256)
            self.assertEqual([item["name"] for item in extraction["sections"]], ["CPU", "MOD"])

            by_name = {section["name"]: section for section in report["sections"]}
            for item in extraction["sections"]:
                extracted_path = Path(item["output_path"])
                self.assertTrue(extracted_path.is_file())
                self.assertEqual(extracted_path.parent, out_dir)
                extracted_bytes = extracted_path.read_bytes()
                section = by_name[item["name"]]
                expected_bytes = self.original[
                    section["file_offset"] : section["file_offset"] + section["size"]
                ]
                self.assertEqual(extracted_bytes, expected_bytes)
                digest = hashlib.sha256(extracted_bytes).hexdigest()
                self.assertEqual(item["source_sha256"], digest)
                self.assertEqual(item["extracted_sha256"], digest)
                self.assertEqual(item["source_sha256"], section["sha256"])
                self.assertTrue(item["digests_match"])

            self.assertEqual(
                hashlib.sha256(FIRMWARE.read_bytes()).hexdigest(), EXPECTED_SHA256
            )

    def test_extract_selected_zero_length_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "selected_extract"
            extraction = fw.extract_sections(FIRMWARE, out_dir, ["PBK"])
            self.assertEqual(len(extraction["sections"]), 1)
            item = extraction["sections"][0]
            self.assertEqual(item["name"], "PBK")
            self.assertEqual(item["size"], 0)
            self.assertEqual(Path(item["output_path"]).read_bytes(), b"")
            self.assertTrue(item["digests_match"])

    def test_duplicate_section_request_refused_without_partial_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "duplicate_extract"
            result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    str(FIRMWARE),
                    "--json",
                    "--extract-dir",
                    str(out_dir),
                    "--section",
                    "CPU",
                    "--section",
                    "CPU",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 1)
            report = json.loads(result.stdout)
            self.assertIn("more than once", report["extraction_error"])
            self.assertFalse(out_dir.exists())

    def test_missing_firmware_cli_json_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.bin"
            result = subprocess.run(
                [sys.executable, str(TOOL), str(missing), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 1)
            report = json.loads(result.stdout)
            self.assertFalse(report["ok"])
            self.assertFalse(report["valid"])
            self.assertIn("unable to read", report["error"].lower())
            self.assertEqual(result.stderr, "")

    def test_failed_extraction_write_cleans_partial_output(self):
        real_open = open

        class FailingWriter:
            def __init__(self, handle):
                self._handle = handle

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                self._handle.close()
                return False

            def write(self, data):
                raise OSError("simulated disk full")

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "partial_extract"

            def fake_open(file, mode="r", *args, **kwargs):
                if mode == "xb" and Path(file).parent == out_dir:
                    return FailingWriter(real_open(file, mode, *args, **kwargs))
                return real_open(file, mode, *args, **kwargs)

            with mock.patch("builtins.open", side_effect=fake_open):
                with self.assertRaises(fw.ExtractionError) as ctx:
                    fw.extract_sections(FIRMWARE, out_dir, ["CPU"])
            self.assertIn("i/o failed", str(ctx.exception).lower())
            self.assertFalse(out_dir.exists())

    def test_control_characters_in_section_names_are_escaped_for_display(self):
        mutated = bytearray(self.original)
        mutated[32:36] = b"\x1b[2J"
        mutated_bytes = _repair_cpu_checksum(bytes(mutated))
        report = fw.parse_firmware(mutated_bytes)
        summary = fw._human_summary(report)
        self.assertNotIn("\x1b", summary)
        self.assertIn("\\x1b[2J", summary)

        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "escaped_name.bin"
            bad_path.write_bytes(mutated_bytes)
            out_dir = Path(tmp) / "never_created"
            with self.assertRaises(fw.ExtractionError) as ctx:
                fw.extract_sections(bad_path, out_dir, ["NOPE"])
            self.assertNotIn("\x1b", str(ctx.exception))
            self.assertIn("\\x1b[2J", str(ctx.exception))
            self.assertFalse(out_dir.exists())

    def test_existing_output_refusal_leaves_files_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "already_exists"
            existing.mkdir()
            sentinel = existing / "sentinel.txt"
            sentinel.write_text("keep me", encoding="utf-8")

            with self.assertRaises(fw.ExtractionError) as ctx:
                fw.extract_sections(FIRMWARE, existing)
            self.assertIn("refusing", str(ctx.exception).lower())
            self.assertIn("existing", str(ctx.exception).lower())
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep me")
            self.assertEqual(sorted(p.name for p in existing.iterdir()), ["sentinel.txt"])

            result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    str(FIRMWARE),
                    "--json",
                    "--extract-dir",
                    str(existing),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 1)
            report = json.loads(result.stdout)
            self.assertIn("refusing", report["extraction_error"].lower())
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep me")
            self.assertEqual(sorted(p.name for p in existing.iterdir()), ["sentinel.txt"])
            self.assertEqual(
                hashlib.sha256(FIRMWARE.read_bytes()).hexdigest(), EXPECTED_SHA256
            )


if __name__ == "__main__":
    unittest.main()
