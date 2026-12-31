# Tasks

**Baseline:** 7061cc1917820ea156bd0baf96ec766b279479e0 + pre-existing uncommitted changes in `openspec/config.yaml`, the archived/synced `reverse-engineer-dc04u-firmware` artifacts, `openspec/specs/`, and `analysis/playback-info-screen-mockup*.{svg,png}`

## 1. Display and playback renderer map

> depends: none | files: analysis/playback-ui-map.md | parallel: yes

- [x] 1.1 Map the existing playback/status renderer around `0x48005ADC..0x48005D88`, including entry points, callers, text-drawing helper `0x48004C54`, string/table references, and refresh or event paths; verify every claim cites file/virtual offsets and raw bytes or disassembly, including verification of `.insn` regions
  - Evidence: `analysis/playback-ui-map.md` maps wrappers/callers, helper `0x48004C54`, string/table refs, refresh paths, and verified 4-byte `0x7f` custom instruction inventories; independent raw-byte checks passed for renderer/string/font bytes
- [x] 1.2 Determine the display geometry, font metrics, coordinate limits, and available screen/code/string space from call sites and helper implementations, mapping them against the approved v3 mockup at `analysis/playback-info-screen-mockup-v3.svg`; verify `analysis/playback-ui-map.md` identifies concrete adapted layout coordinates and any blocker to a same-size CPU-section patch
  - Evidence: report confirms 160x80 display, 320-byte stride, compact font2 (16x8, stride 16) used by existing renderers and 20x20 font1 selected for v3 patch, zero cave `0x191EB..0x19FFF`, and concrete adapted v3 coordinates; key byte checks passed

## 2. Playback state and audio-field map

> depends: none | files: analysis/playback-state-map.md | parallel: yes

- [x] 2.1 Map the playback state structure fields consumed by the renderer, including volume, format, sample rate, filter, and related pointers; verify `analysis/playback-state-map.md` identifies each observed field's offset/source or marks it unknown with a next probe
  - Evidence: `analysis/playback-state-map.md` maps state base `0x114394`, config `0x10D437` (+14 volume, +7 gain, +4 filter), state +24 format/+25 rate, plus lookup helpers; key raw-byte checks passed
- [x] 2.2 Trace UAC/audio negotiation, stream-format state, and settings/amp paths for bit depth and active gain/amp mode; verify the report records each field location and update/read path or marks a missing value unknown without guessing
  - Evidence: report maps bit depth at `0x1143D8` with observed 16/24/32 writes and `>>3` consumers, plus gain/DAC-PS/AMP paths and explicit unknowns; raw instruction checks passed

## 3. Safe offline firmware patch tooling

> depends: none | files: tools/dc04u_firmware_patch.py, tests/test_dc04u_firmware_patch.py | parallel: yes

- [x] 3.1 Implement an offline patch/repacker that applies explicit offset replacements to the original image, updates the affected section checksums, refuses existing/symlink output paths, keeps originals unchanged, and emits a JSON provenance manifest; verify tests cover fresh output, original preservation, checksum updates, unrelated-byte equality, and output refusal
  - Evidence: `tools/dc04u_firmware_patch.py` + `tests/test_dc04u_firmware_patch.py`; `python3 -m unittest discover -s tests -v` -> 36 tests OK; parser valid; originals unchanged
- [x] 3.2 Implement manifest replay/verification and patch-spec bounds validation; verify tests prove replay reproduces the patched image digest and malformed/out-of-range patch specs fail before writing output
  - Evidence: manifest replay/verification and malformed/out-of-range rejection covered by 36-test suite; required manifest fields revalidated; generated output checksum/header/layout validation verified

## 4. Playback info screen patch implementation

> depends: 1, 2, 3 | files: tools/playback_info_patch.py, tests/test_playback_info_patch.py, analysis/playback-info-patch.md | parallel: no

- [x] 4.1 Implement the playback info screen patch plan from the UI/state maps and approved v3 mockup (`analysis/playback-info-screen-mockup-v3.svg`), using the existing renderer, active gain/amp mode, bit depth source or minimal state hook, flat typographic layout, and explicit placeholders for unavailable values; verify generating a candidate image to a fresh temporary path validates with the parser and produces a manifest covering every changed offset
  - Evidence: `tools/playback_info_patch.py` generates candidate SHA-256 `0cbbc2f1...f3629ca6b12` in fresh temp dir; parser valid; manifest replay matches and covers 1060 changed offsets (11 operations + CPU checksum); both renderer entries redirect to shared cave renderer; bit depth gated by active PCM format
- [x] 4.2 Add focused tests for deterministic patch generation, expected layout/label/placeholder bytes, preserved header/audio/MOD content outside recorded ranges, and manifest replay; verify the suite passes
  - Evidence: `python3 -m unittest discover -s tests -v` -> 36 tests OK; emulated layout/placeholder/PCM-gating/boundary tests, hardening refusals, and byte-preservation/manifest tests pass
- [x] 4.3 Write `analysis/playback-info-patch.md` documenting the final adapted v3 layout, field sources, byte/function changes, placeholder behavior, observed/inferred/unknown evidence, and runtime-validation limits; verify every recorded change matches the generated manifest, mapped evidence, and `analysis/playback-info-screen-mockup-v3.svg`
  - Evidence: `analysis/playback-info-patch.md` matches generated manifest/output (header/MOD/audio preserved; cave 282 standard RV32 words verified by objdump; entry/string offsets and PCM-gated placeholder behavior match)

## 5. Integration and verification

> depends: 1, 2, 3, 4 | files: analysis/evidence-index.md | parallel: no

- [x] 5.1 Update `analysis/evidence-index.md` with links to the playback UI map, playback state map, patch report, confirmed findings, and remaining open questions; verify every referenced file exists
  - Evidence: `analysis/evidence-index.md` updated with new tools/reports/mockup, playback findings, and open questions; 16 referenced artifacts verified present
- [x] 5.2 Run `python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json`, `python3 -m unittest discover -s tests -v`, verify original firmware/updater SHA-256 digests remain unchanged, and generate/validate the candidate patch in a fresh temporary directory; confirm all checks pass
  - Evidence: parser valid (4 sections, metadata resolved); 36 tests OK; candidate `0cbbc2f1...f3629ca6b12` verified with 116 changed ranges/replay match; original hashes `fc8914cb...af851ed` and `13fdb9cf...b4778c` unchanged

## 6. Review gate

> depends: all | files: review.md | parallel: no

- [x] 6.1 Review the change following `openspec instructions review --change "add-playback-info-screen" --json` and verify `review.md` has verdict PASS or PASS WITH ACCEPTED RISK, plus recorded user approval for tier L
  - Evidence: `review.md` records verdict PASS, tier L, 12 findings (1 MAJOR fixed, remaining non-blocking MINORs), independent reviews, and `approved by user, 2026-12-31`

## Workflow follow-up

- After the review gate is approved and the change is complete, archive the change and verify the main specs.
