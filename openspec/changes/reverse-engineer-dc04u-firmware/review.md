# Review

**Verdict:** PASS
**Tier:** L
**Approval:** approved by user, 2026-12-31
**Rounds:** 0
**Independent:** yes
**Reviewed:** No usable git baseline (baseline is `no git`); reviewed all files named in task groups: `tools/dc04u_firmware.py`, `tests/test_dc04u_firmware.py`, `analysis/firmware-image.md`, `analysis/cpu-firmware.md`, `analysis/mod-blob.md`, `analysis/updater-protocol.md`, `analysis/evidence-index.md`, and the OpenSpec artifacts under `openspec/changes/reverse-engineer-dc04u-firmware/`. Post-review MINOR fixes were checked by a separate independent verification reviewer.

## Findings

| # | Severity | Location | Problem and failure scenario | Status | Resolution or evidence |
|---|---|---|---|---|---|
| 1 | MINOR | `tools/dc04u_firmware.py:352` | Repeating the same `--section` name caused an uncaught `FileExistsError` traceback when the second identical output file was opened. | fixed | Duplicate requests are refused as `ExtractionError` before output creation; covered by `test_duplicate_section_request_refused_without_partial_output`. |
| 2 | MINOR | `tools/dc04u_firmware.py:332`, `:391`, `:421`, `:489` | Missing input files or output I/O failures escaped the CLI error handler as tracebacks instead of structured errors. | fixed | Read/create/write I/O failures are wrapped as `FirmwareError`/`ExtractionError`; verified with missing-input, unwritable-output, and failed-write paths. |
| 3 | MINOR | `tools/dc04u_firmware.py:432`, `:458` | A write failure left a partially written section untracked, so cleanup could not remove the file or empty output directory. | fixed | Target is tracked immediately after exclusive creation and cleanup runs on `OSError`; covered by `test_failed_extraction_write_cleans_partial_output`. |
| 4 | MINOR | `tools/dc04u_firmware.py:45`, `:358`, `:533`, `:557` | Control characters in untrusted section names could be emitted to terminal output or selection errors. | fixed | `_display_text` escapes control/non-ASCII characters and remaining interpolations use `!r`; covered by `test_control_characters_in_section_names_are_escaped_for_display`. |
| 5 | MINOR | `analysis/evidence-index.md:109` | Recorded `odt_hid.dll` SHA-256 had an extra character and was incorrect. | fixed | Corrected to `7b3a711b4203a0c1c21133ccc2f765e6781cf8bf9db3a692787c3fd6d664e6b5`; matches extracted file. |
| 6 | MINOR | `analysis/updater-protocol.md:195` | UI literals were transcribed with ASCII `!` instead of the observed fullwidth `！`. | fixed | Updated to exact UTF-16LE literals `Need A Valid CipherKey(Hex)！` and `Invalid Encrypted Bin Size！`; matches offsets `0x1218E` and `0x12336`. |
| 7 | MINOR | `analysis/cpu-firmware.md:89` | Preamble disassembly omitted `0x480000ba: 375d addiw a4,a4,-9` without an ellipsis. | fixed | Instruction inserted; verified by `objdump` against CPU bytes. |
| 8 | MINOR | `analysis/cpu-firmware.md:240` | `do_encrypt` summary described eight little-endian input words instead of eight bit-planes transposed from 32 bytes. | fixed | Summary now matches the detailed updater report: bit-plane transpose, chained XOR, and `BitConverter.GetBytes` serialization. |
| 9 | MINOR | `analysis/mod-blob.md:70` | Wording conflated the first 16 bytes with the first 16 `u32` values. | fixed | Text now identifies the 16 little-endian `u32` values as the first 64 bytes. |
| 10 | MINOR | `analysis/firmware-image.md:190`, `tasks.md:12`, `tasks.md:54` | Test count/evidence still reflected the pre-fix suite. | fixed | Updated to 16 tests; verifier ran `python3 -m unittest discover -s tests -v` -> `Ran 16 tests ... OK`. |

## Spec Coverage

| Requirement / Scenario | Code | Test | Met |
|---|---|---|---|
| SPV@ header / Valid SPV@ header | `tools/dc04u_firmware.py` header parser; `analysis/firmware-image.md` | `test_valid_image_header_sections_checksums_and_metadata`, CLI JSON check | Yes |
| SPV@ header / Unrecognized header | `tools/dc04u_firmware.py` magic/flag validation | `test_malformed_magic_rejected`, `test_malformed_user_flag_rejected` | Yes |
| Enumerate section records / Valid section table | `_parse_sections`; `analysis/firmware-image.md` | `test_valid_image_header_sections_checksums_and_metadata` | Yes |
| Enumerate section records / Out-of-bounds section | `_parse_sections` bounds reporting; extraction refusal | `test_out_of_bounds_section_reported_invalid_and_not_extracted` | Yes |
| Validate section checksums / Checksums match | `_parse_sections` byte-sum validation | `test_valid_image_header_sections_checksums_and_metadata` | Yes |
| Validate section checksums / Checksum mismatch | `_parse_sections` mismatch reporting | `test_checksum_mismatch_reports_affected_section` | Yes |
| Extract without modifying originals / Fresh extraction | `extract_sections` exclusive creation and digest reporting | `test_safe_extraction_digest_behavior`, `test_extract_selected_zero_length_section` | Yes |
| Extract without modifying originals / Existing output path | `extract_sections` lexical existence refusal | `test_existing_output_refusal_leaves_files_unchanged` | Yes |
| Report build metadata / Valid metadata pointers | `_resolve_metadata`; `analysis/firmware-image.md` | `test_valid_image_header_sections_checksums_and_metadata` | Yes |
| Report build metadata / Invalid metadata pointer | `_resolve_metadata` unknown+warnings path | `test_invalid_metadata_pointer_unknown_with_warning` | Yes |
| Identify CPU architecture / Coherent RISC-V code | `analysis/cpu-firmware.md` architecture section and disassembly evidence | Direct `objdump` and REA evidence IDs recorded in report | Yes |
| Identify CPU architecture / Region without executable evidence | `analysis/cpu-firmware.md` unknown-region rule; `analysis/mod-blob.md` unclassified classification | Static inspection evidence (no qualifying CPU candidate in MOD) | Yes |
| Map CPU memory and code regions / CPU region map | `analysis/cpu-firmware.md` entry chain and region map | Direct `objdump` and byte-offset checks | Yes |
| Document configuration strings / Settings and audio labels found | `analysis/cpu-firmware.md` string table | Direct UTF-16LE byte-offset verification | Yes |
| Document configuration strings / Runtime meaning not established | `analysis/cpu-firmware.md` observed strings marked runtime meaning unknown | Report review | Yes |
| Classify MOD blob / MOD has no executable evidence | `analysis/mod-blob.md` classification, entropy, Binwalk, strings, candidate checks | Local entropy/strings checks and REA evidence IDs | Yes |
| Classify MOD blob / Future executable evidence appears | `analysis/mod-blob.md` next-probe rule requiring reclassification on qualifying evidence | N/A (future condition documented) | Yes |
| Plaintext/encryption status / Released image disassembles directly | `analysis/cpu-firmware.md` plaintext disassembly section | Direct `objdump` and hash checks | Yes |
| Plaintext/encryption status / Region cannot be decoded | `analysis/cpu-firmware.md` rule to record future undecodable regions as encrypted/unknown only with evidence | N/A (future condition documented) | Yes |
| Evidence ledger / Report includes evidence ledger | `analysis/cpu-firmware.md` Section 4; `analysis/evidence-index.md` | Report review and evidence-ID verification | Yes |
| Updater package inventory / Package inventory | `analysis/updater-protocol.md` Section 1 | `7z l`, SHA-256 checks, extracted-file inventory | Yes |
| Updater package inventory / Original updater unchanged | `analysis/updater-protocol.md`; temporary extraction boundary | SHA-256 before/after and integration check | Yes |
| Managed application metadata / Managed surface reported | `analysis/updater-protocol.md` Section 2 | Static metadata inspection and REA evidence IDs | Yes |
| Managed application metadata / No execution evidence | `analysis/updater-protocol.md` observed/inferred/unknown labels | Report review and no-execution boundary | Yes |
| HID export surface / HID exports mapped | `analysis/updater-protocol.md` export/P-Invoke mapping | Static export table and metadata inspection | Yes |
| Firmware-upload/encryption tooling / Static command model recorded | `analysis/updater-protocol.md` Sections 3-4 | Static metadata/CIL inspection and UI literal verification | Yes |
| Firmware-upload/encryption tooling / No live protocol capture | `analysis/updater-protocol.md` unknowns and safety boundary | Report review; no hardware access performed | Yes |
| Read-only safety boundary / Safe static inspection | Temporary extraction only under `/tmp/opencode/odt-updater`; original files read-only | SHA-256 preservation checks; no payloads added to workspace | Yes |
| Read-only safety boundary / Hardware action requested without approval | `analysis/updater-protocol.md` Section 7 approval gate | Report review; no execution, flashing, or device access occurred | Yes |
| Maintain protocol unknowns / Open protocol questions remain | `analysis/updater-protocol.md` Sections 6 and 8; `analysis/evidence-index.md` open questions | Report review | Yes |

## Review Notes

- Three independent tier L reviewers covered correctness, security/data
  safety, and spec compliance. No CRITICAL or MAJOR findings were reported.
- Ten MINOR findings were fixed and re-checked by an independent verification
  reviewer; no remaining findings were reported.
- Verification after fixes: `python3 tools/dc04u_firmware.py
  DC04U_3.76_firmware/DC04U_V3.76.bin --json` reports `valid: true` with four
  sections and resolved metadata; `python3 -m unittest discover -s tests -v`
  reports `Ran 16 tests ... OK`; firmware SHA-256 remains
  `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` and
  updater SHA-256 remains
  `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c`.
