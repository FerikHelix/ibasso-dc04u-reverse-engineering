# Review

**Verdict:** PASS
**Tier:** L
**Approval:** approved by user, 2026-12-31
**Rounds:** 1
**Independent:** yes
**Reviewed:** Baseline `7061cc1917820ea156bd0baf96ec766b279479e0` plus pre-existing archive/spec-sync/mockup changes -> current working tree. Excluded the pre-existing archived/synced `reverse-engineer-dc04u-firmware` move/sync files. Three fresh independent reviewers reviewed the pre-fix tree; a second set of three fresh independent reviewers checked the application-code fixes and residual MINORs. After the last reviewer look, only wording/count corrections in `analysis/playback-info-patch.md` and task evidence/numbers in `tasks.md` were made; no required behavior or tests changed.

## Findings

| # | Severity | Location | Problem and failure scenario | Status | Resolution or evidence |
|---|---|---|---|---|---|
| 1 | MAJOR | `tools/playback_info_patch.py:558-592`; spec `dc04u-playback-info-screen/spec.md:31-40` | Bit depth was displayed whenever `0x1143D8` was 16/24/32, even when active format was DoP/DSD/invalid or after a stale PCM value remained; this violated the explicit-placeholder/no-stale-value requirement. | fixed | Renderer now defaults bit depth to `--` and displays numeric depth only when `state+24 == 1` (PCM) and `0x1143D8` is exactly 16/24/32. Tests cover PCM 16/24/32/8 and formats 0/2/3 with stale depths (`tests/test_playback_info_patch.py:826-863`); report/evidence updated. |
| 2 | MINOR | `analysis/playback-ui-map.md:98-108,186` | UI map incorrectly stated all nonzero font selectors use 20x20 font1; actual selector `2` selects compact font2 (16x8 at `0x1A9B4` via `0x48004138`), and existing renderers use selector `2`. | fixed | UI map corrected to describe selectors 0 (font0), 1 (font1 20x20 stride 61), and 2 (compact font2); verified against raw bytes/disassembly. |
| 3 | MINOR | `analysis/playback-ui-map.md:586-592` | Custom `0x7f` instruction inventory mislabeled 4-byte custom words as multiword `.insn` and swallowed following real instructions (`0x42A4`, `0x488E`, `0x4904`, `0x4922`, `0x767C`). | fixed | Inventory corrected to 4-byte custom words with correct following standard/compressed instruction boundaries; verified against raw bytes and disassembly. |
| 4 | MINOR | `tools/playback_info_patch.py:849-861` | CLI leaked an uncaught `PermissionError`/`OSError` for an unusable `--temp-root` instead of reporting normal failure. | fixed | `mkdtemp` and source-read `OSError` are wrapped as `PatchError`; deterministic test at `tests/test_playback_info_patch.py:895-910`; manual unwritable-root CLI check returns clean error JSON. |
| 5 | MINOR | `tools/playback_info_patch.py:864-870`; `tools/dc04u_firmware_patch.py:632-648,698-700` | Source validation/apply TOCTOU could allow a changed source image before patch application. | fixed | `apply_patch` validates expected source SHA-256 after reading and re-checks source after write; `generate_candidate` passes the fixed original digest; mismatch refusal tested. |
| 6 | MINOR | `tools/dc04u_firmware_patch.py:807-1042` | Manifest verification accepted omitted/emptied/falsified `operations`, `patched_file_offsets`, `checksum_updates`, or `validation` fields. | fixed | Verifier now requires and validates all documented fields, including operation bytes against source/replay, exact offsets, checksum updates, and literal `True` validation flags; tests cover omitted/emptied/reordered/falsified cases. |
| 7 | MINOR | `tools/playback_info_patch.py:812-828` | `output_name`/`manifest_name` could escape the fresh temporary directory via absolute or traversal names. | fixed | Names are validated before `mkdtemp`: rejects empty/non-string/NUL/absolute/separators/`.`/`..`/basename mismatch; tests at `tests/test_playback_info_patch.py:865-893`. |
| 8 | MINOR | `tools/dc04u_firmware_patch.py:189-212` | Parent-directory check-then-open race could redirect output/cleanup in an attacker-writable parent directory (final component still protected by `O_EXCL`). | open | Documented hardening limitation at `analysis/playback-info-patch.md:303-310`; requires local attacker-writable destination parent; non-blocking MINOR. |
| 9 | MINOR | `tools/dc04u_firmware_patch.py:882-886,1017-1027` | Crafted manifest could set `checksum_updates: []` while covering the 4-byte CPU checksum field with a normal operation, bypassing checksum-provenance classification. | open | Residual MINOR hardening gap; generated manifest records the checksum update correctly and changed bytes remain constrained by source/output hashes and changed ranges; non-blocking. |
| 10 | MINOR | `tools/dc04u_firmware_patch.py:1029-1042` | Manifest verification checks validation booleans are true without recomputing protected-range/header/build-metadata preservation, so a crafted forged manifest with falsified validation flags could pass verification. | open | Residual MINOR hardening gap; `apply_patch` still enforces protection policy when generating patches and output bytes remain hash/manifest constrained; non-blocking. |
| 11 | MINOR | `analysis/playback-info-patch.md:76` | Layout table said rate/DOP/DSD entries all have width 60; actual DOP widths are 69,69,69,30 and DSD widths are 66 each. | fixed | Table corrected to list per-table widths and unsupported placeholder width. |
| 12 | MINOR | `analysis/playback-info-patch.md:331-332` | Test breakdown said 15 parser / 9 patch-tool tests; actual counts are 16 parser / 8 patch-tool / 12 playback (36 total). | fixed | Breakdown corrected to 16 / 8 / 12. |

## Spec Coverage

| Requirement / Scenario | Code | Test | Met |
|---|---|---|---|
| Show playback fields together — PCM fields visible | `tools/playback_info_patch.py:384-685` draws rate, bit depth, gain, volume, format, filter together | `tests/test_playback_info_patch.py:622-675` emulated layout | Yes |
| Show playback fields together — playback values update | Renderer clears whole 160x80 screen and re-reads live state/config/depth each invocation; existing refresh paths unchanged | Emulated field-state scenarios; no stale retention path | Yes |
| Preserve existing playback screen — existing screen accessible | Both existing renderer entries redirect to shared renderer; wrappers/timer paths unchanged | Entry JAL tests and changed-offset confinement tests | Yes |
| Preserve existing playback screen — audio behavior unchanged | Only two 4-byte entries, zero cave/strings, CPU checksum changed; audio/DSP/MOD bytes preserved | `tests/test_dc04u_firmware_patch.py` and `tests/test_playback_info_patch.py:483-552` preservation tests | Yes |
| Handle unavailable values — bit depth unavailable | Format-gated PCM check and exact 16/24/32 check else `--` | `tests/test_playback_info_patch.py:826-863` | Yes |
| Handle unavailable values — gain mode unavailable | Null config or gain index outside 0..2 -> `--` | `tests/test_playback_info_patch.py` gain boundary scenarios | Yes |
| Map playback UI renderer | `analysis/playback-ui-map.md` entries/callers/helpers/fonts/geometry/cave/instruction inventory | Raw-byte/disassembly checks by reviewers | Yes |
| Map playback state | `analysis/playback-state-map.md` state/config/format/rate/depth/gain paths plus unknowns | Raw instruction/file checks | Yes |
| Document patch strategy | `analysis/playback-info-patch.md` layout, sources, exact changes, placeholders, evidence ledger, limits | Manifest/output comparison and 282-word disassembly | Yes |
| Evidence ledger maintained | `analysis/evidence-index.md` links artifacts, confirmed findings, open questions | All 16 referenced artifacts verified present | Yes |
| Generate validated modified firmware copies — generated copy validates | `tools/dc04u_firmware_patch.py` + `tools/playback_info_patch.py`; candidate SHA-256 `0cbbc2f1...f3629ca6b12` | 36-test suite; parser valid; fresh temp candidate verified | Yes |
| Existing output path refused | Fresh output only with existing file/directory/symlink/broken-symlink/manifest refusal | `tests/test_dc04u_firmware_patch.py:206-285` | Yes |
| Unrelated image content preserved | Header/MOD/PBK/EXT/layout/audio protection and validation | Preservation tests in both suites and candidate diff | Yes |
| Record auditable patch provenance — manifest matches image | Manifest records source/output SHA-256, 11 operations, checksum update, 116 changed ranges (1060 offsets); replay matches output | Manifest replay/field-validation tests; fresh verification run | Yes |
