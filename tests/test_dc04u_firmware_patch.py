import copy
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
FIRMWARE = ROOT / "DC04U_3.76_firmware" / "DC04U_V3.76.bin"
TOOL = TOOLS / "dc04u_firmware_patch.py"
EXPECTED_SHA256 = "fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed"

sys.path.insert(0, str(TOOLS))
import dc04u_firmware as fw  # noqa: E402
import dc04u_firmware_patch as patch  # noqa: E402


class Dc04uFirmwarePatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = FIRMWARE.read_bytes()

    def _copy_source(self, tmp: Path) -> Path:
        source = tmp / "source.bin"
        source.write_bytes(self.original)
        return source

    def _assert_original_preserved(self, source: Path):
        self.assertEqual(source.read_bytes(), self.original)
        self.assertEqual(
            hashlib.sha256(FIRMWARE.read_bytes()).hexdigest(), EXPECTED_SHA256
        )

    def test_generate_patched_copy_updates_checksum_and_preserves_unrelated_bytes(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source = self._copy_source(tmp)
            output = tmp / "patched.bin"
            manifest_path = tmp / "manifest.json"
            offset = 0x100
            old_byte = self.original[offset]
            new_byte = old_byte ^ 0x01
            spec = {
                "operations": [
                    {
                        "offset": offset,
                        "replacement_hex": bytes([new_byte]).hex(),
                    }
                ]
            }

            manifest = patch.apply_patch(
                source, output, spec, manifest_path=manifest_path
            )
            out_bytes = output.read_bytes()

            self.assertTrue(output.is_file())
            self.assertTrue(manifest_path.is_file())
            self.assertEqual(manifest, json.loads(manifest_path.read_text(encoding="utf-8")))
            self._assert_original_preserved(source)

            manifest_source = manifest["source"]
            self.assertEqual(manifest_source["sha256"], EXPECTED_SHA256)
            self.assertEqual(manifest_source["size"], len(self.original))
            output_sha = hashlib.sha256(out_bytes).hexdigest()
            self.assertEqual(manifest["output"]["sha256"], output_sha)
            self.assertEqual(manifest["output"]["size"], len(out_bytes))

            report = fw.parse_firmware(out_bytes)
            self.assertTrue(report["valid"])
            self.assertEqual(report["errors"], [])
            cpu = report["sections"][0]
            mutable = bytearray(self.original)
            mutable[offset] = new_byte
            expected_cpu_checksum = sum(mutable[0:0x568B6]) - sum(mutable[44:48])
            self.assertNotEqual(expected_cpu_checksum, 0x021738E6)
            self.assertEqual(cpu["stored_checksum"], expected_cpu_checksum)
            self.assertEqual(
                struct.unpack_from("<I", out_bytes, 44)[0], expected_cpu_checksum
            )
            self.assertTrue(cpu["checksum"]["match"])

            diff_offsets = [
                index
                for index, (before, after) in enumerate(
                    zip(self.original, out_bytes)
                )
                if before != after
            ]
            allowed_offsets = {offset} | set(range(44, 48))
            self.assertTrue(set(diff_offsets).issubset(allowed_offsets))
            self.assertIn(offset, diff_offsets)
            self.assertTrue(any(44 <= index < 48 for index in diff_offsets))
            self.assertEqual(manifest["patched_file_offsets"], diff_offsets)

            original_report = fw.parse_firmware(self.original)
            for key, original_field in original_report["header"].items():
                self.assertEqual(report["header"][key]["value"], original_field["value"])
            self.assertEqual(report["build_metadata"]["date"]["value"], "Dec 16 2026")
            self.assertEqual(report["build_metadata"]["time"]["value"], "14:18:02")
            for name in ("MOD", "PBK", "EXT"):
                original_section = next(
                    section
                    for section in original_report["sections"]
                    if section["name"] == name
                )
                output_section = next(
                    section
                    for section in report["sections"]
                    if section["name"] == name
                )
                start = original_section["file_offset"]
                end = start + original_section["size"]
                self.assertEqual(
                    out_bytes[start:end], self.original[start:end]
                )
                self.assertEqual(
                    output_section["stored_checksum"],
                    original_section["stored_checksum"],
                )

            self.assertEqual(len(manifest["operations"]), 1)
            operation = manifest["operations"][0]
            self.assertEqual(operation["offset"], offset)
            self.assertEqual(operation["length"], 1)
            self.assertEqual(operation["original_hex"], bytes([old_byte]).hex())
            self.assertEqual(
                operation["replacement_hex"], bytes([new_byte]).hex()
            )
            self.assertTrue(operation["changed"])

            updates = manifest["checksum_updates"]
            self.assertEqual(len(updates), 1)
            update = updates[0]
            self.assertEqual(update["section_name"], "CPU")
            self.assertEqual(update["field_offset"], 44)
            self.assertEqual(update["previous_value"], 0x021738E6)
            self.assertEqual(update["new_value"], expected_cpu_checksum)
            self.assertTrue(update["changed"])
            self.assertTrue(update["stored_checksum_excluded_from_sum"])

    def test_mod_patch_updates_mod_and_dependent_cpu_checksum(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source = self._copy_source(tmp)
            output = tmp / "mod_patched.bin"
            offset = 0x80010
            old_byte = self.original[offset]
            new_byte = old_byte ^ 0x01
            spec = {
                "operations": [
                    {
                        "offset": offset,
                        "replacement_hex": bytes([new_byte]).hex(),
                    }
                ]
            }

            manifest = patch.apply_patch(source, output, spec)
            out_bytes = output.read_bytes()
            self._assert_original_preserved(source)

            report = fw.parse_firmware(out_bytes)
            self.assertTrue(report["valid"])
            cpu, mod = report["sections"][0], report["sections"][1]
            expected_mod_checksum = sum(out_bytes[0x80000 : 0x80000 + 0x179D0])
            expected_cpu_checksum = (
                sum(out_bytes[0:0x568B6]) - sum(out_bytes[44:48])
            )
            self.assertNotEqual(expected_mod_checksum, 0x00ACFC34)
            self.assertEqual(mod["stored_checksum"], expected_mod_checksum)
            self.assertEqual(cpu["stored_checksum"], expected_cpu_checksum)
            self.assertEqual(out_bytes[60:64], struct.pack("<I", expected_mod_checksum))
            self.assertEqual(out_bytes[44:48], struct.pack("<I", expected_cpu_checksum))

            updates = {
                update["field_offset"]: update
                for update in manifest["checksum_updates"]
            }
            self.assertEqual(set(updates), {44, 60})
            self.assertEqual(updates[60]["new_value"], expected_mod_checksum)
            self.assertEqual(updates[44]["new_value"], expected_cpu_checksum)
            self.assertEqual(updates[44]["reason"], "contains_updated_checksum_field")

            diff_offsets = {
                index
                for index, (before, after) in enumerate(
                    zip(self.original, out_bytes)
                )
                if before != after
            }
            self.assertTrue(
                diff_offsets.issubset(
                    {offset} | set(range(44, 48)) | set(range(60, 64))
                )
            )
            self.assertIn(offset, diff_offsets)

    def test_apply_patch_expected_source_sha256_is_enforced(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source = self._copy_source(tmp)
            old_byte = self.original[0x100]
            spec = {
                "operations": [
                    {
                        "offset": 0x100,
                        "replacement_hex": bytes([old_byte ^ 0x01]).hex(),
                    }
                ]
            }
            output = tmp / "sha_mismatch.bin"
            manifest_path = tmp / "sha_mismatch.json"
            with self.assertRaises(patch.PatchError) as ctx:
                patch.apply_patch(
                    source,
                    output,
                    spec,
                    manifest_path=manifest_path,
                    expected_source_sha256="0" * 64,
                )
            self.assertIn("does not match expected", str(ctx.exception))
            self.assertFalse(output.exists())
            self.assertFalse(manifest_path.exists())

            with self.assertRaises(patch.PatchError):
                patch.apply_patch(
                    source,
                    output,
                    spec,
                    manifest_path=manifest_path,
                    expected_source_sha256="not-a-digest",
                )
            self.assertFalse(output.exists())
            self.assertFalse(manifest_path.exists())

            manifest = patch.apply_patch(
                source,
                output,
                spec,
                manifest_path=manifest_path,
                expected_source_sha256=EXPECTED_SHA256,
            )
            self.assertEqual(manifest["source"]["sha256"], EXPECTED_SHA256)
            self.assertTrue(output.is_file())
            self.assertTrue(manifest_path.is_file())
            self._assert_original_preserved(source)

    def test_manifest_verification_requires_complete_consistent_fields(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source = self._copy_source(tmp)
            output = tmp / "manifest_fields.bin"
            manifest_path = tmp / "manifest_fields.json"
            old_byte = self.original[0x180]
            spec = {
                "operations": [
                    {
                        "offset": 0x180,
                        "replacement_hex": bytes([old_byte ^ 0x01]).hex(),
                    },
                    {
                        "offset": 0x200,
                        "replacement_hex": "a55a",
                    },
                ]
            }
            manifest = patch.apply_patch(
                source, output, spec, manifest_path=manifest_path
            )

            def assert_rejected(mutator, label):
                tampered = copy.deepcopy(manifest)
                mutator(tampered)
                with self.subTest(case=label):
                    with self.assertRaises(patch.PatchError):
                        patch.verify_manifest(source, tampered, output_path=output)

            assert_rejected(lambda m: m.pop("operations"), "missing operations")
            assert_rejected(lambda m: m.__setitem__("operations", []), "empty operations")
            assert_rejected(
                lambda m: m["operations"].pop(), "missing operation entry"
            )
            assert_rejected(
                lambda m: m["operations"][0].__setitem__("offset", 0x181),
                "operation offset mismatch",
            )
            assert_rejected(
                lambda m: m["operations"][0].__setitem__("offset_hex", "0x9999"),
                "operation offset_hex mismatch",
            )
            assert_rejected(
                lambda m: m["operations"][0].__setitem__("length", 2),
                "operation length mismatch",
            )
            assert_rejected(
                lambda m: m["operations"][0].__setitem__("original_hex", "ff"),
                "operation original mismatch",
            )
            assert_rejected(
                lambda m: m["operations"][0].__setitem__("replacement_hex", "ff"),
                "operation replacement mismatch",
            )
            assert_rejected(
                lambda m: m["operations"][0].__setitem__(
                    "changed", not m["operations"][0]["changed"]
                ),
                "operation changed mismatch",
            )
            assert_rejected(lambda m: m.pop("patched_file_offsets"), "missing offsets")
            assert_rejected(
                lambda m: m.__setitem__("patched_file_offsets", []),
                "empty offsets",
            )
            assert_rejected(
                lambda m: m["patched_file_offsets"].reverse(),
                "reordered offsets",
            )
            assert_rejected(lambda m: m.pop("checksum_updates"), "missing checksum updates")
            assert_rejected(
                lambda m: m.__setitem__("checksum_updates", []),
                "empty checksum updates",
            )
            assert_rejected(
                lambda m: m["checksum_updates"].pop(),
                "missing checksum update entry",
            )
            assert_rejected(
                lambda m: m["checksum_updates"][0].__setitem__("new_value", 0),
                "checksum new_value mismatch",
            )
            assert_rejected(
                lambda m: m["checksum_updates"][0].__setitem__(
                    "new_hex_bytes", "00000000"
                ),
                "checksum new bytes mismatch",
            )
            assert_rejected(
                lambda m: m["checksum_updates"][0].__setitem__(
                    "stored_checksum_excluded_from_sum", False
                ),
                "checksum exclusion flag mismatch",
            )
            assert_rejected(
                lambda m: m["checksum_updates"][0].__setitem__(
                    "reason", "contains_updated_checksum_field"
                ),
                "checksum reason mismatch",
            )
            assert_rejected(lambda m: m.pop("validation"), "missing validation")
            assert_rejected(lambda m: m.__setitem__("validation", {}), "empty validation")
            assert_rejected(
                lambda m: m["validation"].__setitem__("parser_valid", False),
                "validation false flag",
            )
            assert_rejected(
                lambda m: m["validation"].pop("untouched_bytes_preserved"),
                "validation missing field",
            )
            assert_rejected(
                lambda m: m.__setitem__("changed_ranges", m["changed_ranges"][:-1]),
                "changed ranges incomplete",
            )

            verification = patch.verify_manifest(
                source, manifest, output_path=output
            )
            self.assertTrue(verification["ok"])
            self._assert_original_preserved(source)

    def test_existing_file_directory_and_symlink_outputs_refused(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source = self._copy_source(tmp)
            old_byte = self.original[0x100]
            spec = {
                "operations": [
                    {
                        "offset": 0x100,
                        "replacement_hex": bytes([old_byte ^ 0x01]).hex(),
                    }
                ]
            }

            existing_file = tmp / "existing.bin"
            sentinel = b"keep existing file"
            existing_file.write_bytes(sentinel)
            manifest_one = tmp / "manifest_one.json"
            with self.assertRaises(patch.PatchError) as ctx:
                patch.apply_patch(
                    source, existing_file, spec, manifest_path=manifest_one
                )
            self.assertIn("refusing", str(ctx.exception).lower())
            self.assertEqual(existing_file.read_bytes(), sentinel)
            self.assertFalse(manifest_one.exists())

            existing_dir = tmp / "existing_dir"
            existing_dir.mkdir()
            (existing_dir / "sentinel.txt").write_text("keep", encoding="utf-8")
            manifest_two = tmp / "manifest_two.json"
            with self.assertRaises(patch.PatchError) as ctx:
                patch.apply_patch(
                    source, existing_dir, spec, manifest_path=manifest_two
                )
            self.assertIn("directory", str(ctx.exception).lower())
            self.assertEqual(
                sorted(path.name for path in existing_dir.iterdir()),
                ["sentinel.txt"],
            )
            self.assertEqual(
                (existing_dir / "sentinel.txt").read_text(encoding="utf-8"), "keep"
            )
            self.assertFalse(manifest_two.exists())

            target = tmp / "symlink_target.bin"
            target.write_bytes(sentinel)
            symlink = tmp / "output_link.bin"
            os.symlink(target, symlink)
            with self.assertRaises(patch.PatchError) as ctx:
                patch.apply_patch(source, symlink, spec)
            self.assertIn("symlink", str(ctx.exception).lower())
            self.assertTrue(os.path.islink(symlink))
            self.assertEqual(target.read_bytes(), sentinel)

            broken = tmp / "broken_link.bin"
            os.symlink(tmp / "missing_target.bin", broken)
            with self.assertRaises(patch.PatchError):
                patch.apply_patch(source, broken, spec)
            self.assertTrue(os.path.islink(broken))
            self.assertFalse((tmp / "missing_target.bin").exists())

            existing_manifest = tmp / "existing_manifest.json"
            existing_manifest.write_text('{"sentinel": true}\n', encoding="utf-8")
            fresh_output = tmp / "fresh_output.bin"
            with self.assertRaises(patch.PatchError) as ctx:
                patch.apply_patch(
                    source,
                    fresh_output,
                    spec,
                    manifest_path=existing_manifest,
                )
            self.assertIn("refusing", str(ctx.exception).lower())
            self.assertFalse(fresh_output.exists())
            self.assertEqual(
                existing_manifest.read_text(encoding="utf-8"),
                '{"sentinel": true}\n',
            )
            self._assert_original_preserved(source)

    def test_manifest_replay_and_verification_reproduce_digest(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source = self._copy_source(tmp)
            output = tmp / "patched.bin"
            manifest_path = tmp / "manifest.json"
            old_byte = self.original[0x180]
            spec = {
                "operations": [
                    {
                        "offset": 0x180,
                        "replacement_hex": bytes([old_byte ^ 0x01]).hex(),
                    },
                    {
                        "offset": "0x200",
                        "replacement_hex": "a55a",
                    },
                ]
            }
            manifest = patch.apply_patch(
                source, output, spec, manifest_path=manifest_path
            )
            output_bytes = output.read_bytes()
            loaded_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

            replayed = patch.replay_manifest(source, loaded_manifest)
            self.assertEqual(replayed, output_bytes)
            self.assertEqual(
                hashlib.sha256(replayed).hexdigest(),
                manifest["output"]["sha256"],
            )
            replayed_from_path = patch.replay_manifest(source, manifest_path)
            self.assertEqual(replayed_from_path, output_bytes)

            verification = patch.verify_manifest(
                source, loaded_manifest, output_path=output
            )
            self.assertTrue(verification["ok"])
            self.assertTrue(verification["matches_manifest"])
            self.assertTrue(verification["parser_valid"])
            self.assertTrue(verification["output_file_matches"])
            self.assertEqual(
                verification["reproduced_sha256"], manifest["output"]["sha256"]
            )
            verification_from_path = patch.verify_manifest(
                source, manifest_path, output_path=output
            )
            self.assertTrue(verification_from_path["matches_manifest"])

            tampered = copy.deepcopy(loaded_manifest)
            tampered["changed_ranges"][0]["offset"] = 10**9
            with self.assertRaises(patch.PatchError):
                patch.verify_manifest(source, tampered)

            tampered = copy.deepcopy(loaded_manifest)
            tampered["output"]["sha256"] = "0" * 64
            with self.assertRaises(patch.PatchError):
                patch.verify_manifest(source, tampered)

            tampered = copy.deepcopy(loaded_manifest)
            entry = tampered["changed_ranges"][0]
            entry["original_hex"] = (
                "ff" * entry["length"]
                if entry["original_hex"] != "ff" * entry["length"]
                else "00" * entry["length"]
            )
            with self.assertRaises(patch.PatchError):
                patch.verify_manifest(source, tampered)

            wrong_output = tmp / "different.bin"
            wrong_output.write_bytes(output_bytes[:-1] + bytes([output_bytes[-1] ^ 1]))
            with self.assertRaises(patch.PatchError):
                patch.verify_manifest(source, loaded_manifest, output_path=wrong_output)
            self._assert_original_preserved(source)

    def test_malformed_and_out_of_range_specs_rejected_without_output(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source = self._copy_source(tmp)
            valid_op = {"offset": 0x100, "replacement_hex": "00"}
            metadata_offset = 0x2CDF4
            metadata_old = self.original[metadata_offset]
            cases = [
                ("not object", []),
                ("missing operations", {}),
                ("empty operations", {"operations": []}),
                ("operations not list", {"operations": {}}),
                ("operation not object", {"operations": ["bad"]}),
                ("missing offset", {"operations": [{"replacement_hex": "00"}]}),
                ("missing replacement", {"operations": [{"offset": 0x100}]}),
                ("malformed hex", {"operations": [{"offset": 0x100, "replacement_hex": "zz"}]}),
                ("odd hex", {"operations": [{"offset": 0x100, "replacement_hex": "abc"}]}),
                ("empty hex", {"operations": [{"offset": 0x100, "replacement_hex": ""}]}),
                ("whitespace hex", {"operations": [{"offset": 0x100, "replacement_hex": "00 11"}]}),
                ("negative offset", {"operations": [{"offset": -1, "replacement_hex": "00"}]}),
                ("boolean offset", {"operations": [{"offset": True, "replacement_hex": "00"}]}),
                ("float offset", {"operations": [{"offset": 1.5, "replacement_hex": "00"}]}),
                ("invalid hex offset", {"operations": [{"offset": "0xZZ", "replacement_hex": "00"}]}),
                ("decimal string offset", {"operations": [{"offset": "256", "replacement_hex": "00"}]}),
                ("offset at EOF", {"operations": [{"offset": len(self.original), "replacement_hex": "00"}]}),
                ("range crosses EOF", {"operations": [{"offset": len(self.original) - 1, "replacement_hex": "0000"}]}),
                (
                    "overlapping operations",
                    {
                        "operations": [
                            {"offset": 0x100, "replacement_hex": "0000"},
                            {"offset": 0x101, "replacement_hex": "00"},
                        ]
                    },
                ),
                (
                    "duplicate offsets",
                    {
                        "operations": [
                            {"offset": 0x100, "replacement_hex": "00"},
                            {"offset": 0x100, "replacement_hex": "11"},
                        ]
                    },
                ),
                (
                    "unsupported operation",
                    {
                        "operations": [
                            {
                                "offset": 0x100,
                                "replacement_hex": "00",
                                "op": "delete",
                            }
                        ]
                    },
                ),
                (
                    "unknown operation field",
                    {"operations": [{**valid_op, "extra": 1}]},
                ),
                (
                    "unknown top-level field",
                    {"operations": [valid_op], "version": 2},
                ),
                ("protected header", {"operations": [{"offset": 0, "replacement_hex": "00"}]}),
                (
                    "protected section table",
                    {"operations": [{"offset": 44, "replacement_hex": "00000000"}]},
                ),
                (
                    "build metadata change",
                    {
                        "operations": [
                            {
                                "offset": metadata_offset,
                                "replacement_hex": bytes([metadata_old ^ 0x01]).hex(),
                            }
                        ]
                    },
                ),
            ]

            for index, (label, spec) in enumerate(cases):
                output = tmp / f"rejected_{index}.bin"
                manifest_path = tmp / f"rejected_{index}.json"
                with self.subTest(case=label):
                    with self.assertRaises(patch.PatchError):
                        patch.apply_patch(
                            source, output, spec, manifest_path=manifest_path
                        )
                    self.assertFalse(output.exists())
                    self.assertFalse(manifest_path.exists())

            bad_json_spec = tmp / "bad_spec.json"
            bad_json_spec.write_text('{"operations": [', encoding="utf-8")
            output = tmp / "malformed_json_output.bin"
            manifest_path = tmp / "malformed_json_manifest.json"
            with self.assertRaises(patch.PatchError):
                patch.load_patch_spec(bad_json_spec)
            with self.assertRaises(patch.PatchError):
                patch.apply_patch(
                    source, output, bad_json_spec, manifest_path=manifest_path
                )
            self.assertFalse(output.exists())
            self.assertFalse(manifest_path.exists())

            non_object_spec = tmp / "non_object.json"
            non_object_spec.write_text("[]", encoding="utf-8")
            output = tmp / "non_object_output.bin"
            with self.assertRaises(patch.PatchError):
                patch.apply_patch(source, output, non_object_spec)
            self.assertFalse(output.exists())

            self._assert_original_preserved(source)

    def test_cli_patch_verify_and_refusals(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source = self._copy_source(tmp)
            old_byte = self.original[0x140]
            spec_path = tmp / "spec.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "operations": [
                            {
                                "offset": 0x140,
                                "replacement_hex": bytes([old_byte ^ 0x01]).hex(),
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            output = tmp / "cli_output.bin"
            manifest_path = tmp / "cli_manifest.json"
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}

            patch_result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    str(source),
                    "--spec",
                    str(spec_path),
                    "--output",
                    str(output),
                    "--manifest",
                    str(manifest_path),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
            self.assertEqual(patch_result.returncode, 0, patch_result.stderr)
            self.assertEqual(patch_result.stderr, "")
            manifest = json.loads(patch_result.stdout)
            self.assertEqual(
                manifest,
                json.loads(manifest_path.read_text(encoding="utf-8")),
            )
            self.assertTrue(output.is_file())
            self.assertTrue(fw.parse_firmware(output.read_bytes())["valid"])

            verify_result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    str(source),
                    "--verify-manifest",
                    str(manifest_path),
                    "--output",
                    str(output),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
            self.assertEqual(verify_result.returncode, 0, verify_result.stderr)
            verification = json.loads(verify_result.stdout)
            self.assertTrue(verification["ok"])
            self.assertTrue(verification["matches_manifest"])
            self.assertTrue(verification["output_file_matches"])
            self.assertEqual(
                verification["reproduced_sha256"],
                manifest["output"]["sha256"],
            )

            bad_spec = tmp / "bad_cli_spec.json"
            bad_spec.write_text("{not valid json", encoding="utf-8")
            rejected_output = tmp / "rejected_cli.bin"
            rejected_manifest = tmp / "rejected_cli_manifest.json"
            malformed_result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    str(source),
                    "--spec",
                    str(bad_spec),
                    "--output",
                    str(rejected_output),
                    "--manifest",
                    str(rejected_manifest),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
            self.assertEqual(malformed_result.returncode, 1)
            malformed_report = json.loads(malformed_result.stdout)
            self.assertFalse(malformed_report["ok"])
            self.assertIn("json", malformed_report["error"].lower())
            self.assertFalse(rejected_output.exists())
            self.assertFalse(rejected_manifest.exists())

            existing = tmp / "existing_cli.bin"
            existing.write_bytes(b"keep")
            existing_result = subprocess.run(
                [
                    sys.executable,
                    str(TOOL),
                    str(source),
                    "--spec",
                    str(spec_path),
                    "--output",
                    str(existing),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
            self.assertEqual(existing_result.returncode, 1)
            existing_report = json.loads(existing_result.stdout)
            self.assertFalse(existing_report["ok"])
            self.assertIn("refusing", existing_report["error"].lower())
            self.assertEqual(existing.read_bytes(), b"keep")
            self._assert_original_preserved(source)


if __name__ == "__main__":
    unittest.main()
