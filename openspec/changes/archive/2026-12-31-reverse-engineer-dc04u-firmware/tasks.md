# Tasks

**Baseline:** no git

## 1. Firmware image parser and format report

> depends: none | files: tools/dc04u_firmware.py, tests/test_dc04u_firmware.py, analysis/firmware-image.md | parallel: no

- [x] 1.1 Implement the read-only `SPV@` header and section parser in `tools/dc04u_firmware.py` and verify the JSON command reports the expected magic, flags, address-size metadata, build pointers, and section table for `DC04U_3.76_firmware/DC04U_V3.76.bin`
  - Evidence: `python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json` -> `valid: true`, expected magic/user flag, build metadata, and all four section records
- [x] 1.2 Implement checksum validation, bounds checks, build-metadata resolution, and safe section extraction; verify `python3 -m unittest discover -s tests -v` covers valid parsing, malformed magic, out-of-bounds sections, checksum mismatch, invalid metadata pointers, and existing-output refusal
  - Evidence: `python3 -m unittest discover -s tests -v` -> `Ran 16 tests ... OK`
- [x] 1.3 Write `analysis/firmware-image.md` with the field/offset table, validated CPU and MOD checksum evidence, and the unknown offset-0 field; verify every stated value matches the parser output and cited evidence
  - Evidence: parser output matches `analysis/firmware-image.md`; original firmware SHA-256 remains `fc8914cb...af851ed`

## 2. CPU RISC-V analysis report

> depends: 1 | files: analysis/cpu-firmware.md | parallel: yes

- [x] 2.1 Inspect the CPU section with REA and local RISC-V disassembly, then document the RISC-V 32-bit little-endian architecture, load base, reset/code entry at `0x48001000`, and code/data boundaries with evidence IDs or offsets
  - Evidence: `analysis/cpu-firmware.md` records exact `objdump` lines, region map, startup chain, and REA IDs `ev_0d927...`, `ev_4459...`, `ev_70ff...`, `ev_914c...`
- [x] 2.2 Document observed configuration strings by file offset, including the settings/audio labels, while marking runtime meaning unknown; verify every listed string is reproducible from the firmware bytes
  - Evidence: `analysis/cpu-firmware.md` string table; direct UTF-16LE byte assertions passed for `Settings`, `Filter`, `Backlight`, `UAC2 HiFi`, and reconnect message offsets
- [x] 2.3 Record that the released code region is plaintext despite the container's encryption metadata, document the updater encryption tool separately, and add an evidence ledger of observed/inferred/unknown findings
  - Evidence: `analysis/cpu-firmware.md` Sections 3 and 4; direct `objdump` decode succeeded without a key and updater `do_encrypt` is documented separately

## 3. MOD blob analysis report

> depends: 1 | files: analysis/mod-blob.md | parallel: yes

- [x] 3.1 Inspect `MOD_0x080000_0x0179d0.bin` with entropy, Binwalk, strings, and architecture-candidate checks; document the absence of executable/archive evidence, entropy result, and sole observed string `20251212`
  - Evidence: `analysis/mod-blob.md`; local entropy `7.1692`, offset-200 string verified, Binwalk zero regions, and REA IDs `ev_b890...`, `ev_3eec...`, `ev_e70c...`, `ev_f326...`
- [x] 3.2 Record the MOD blob as unclassified data rather than code and list concrete next static probes; verify the report separates observations from unknowns
  - Evidence: `analysis/mod-blob.md` retains unclassified-data classification and separates Observed, Inferred hypotheses, Unknowns, and seven next probes

## 4. Updater and HID protocol analysis

> depends: none | files: analysis/updater-protocol.md | parallel: yes

- [x] 4.1 Statically inventory the updater SFX wrapper, embedded archive, and extracted temporary files; record the archive offset, managed/native file hashes, and verify the original updater SHA-256 remains unchanged
  - Evidence: `analysis/updater-protocol.md`; `7z l` confirms offset `394094`, 124 files, and direct hashes match `f690cae1...` and `7b3a711b...`; original remains `13fdb9cf...b4778c`
- [x] 4.2 Document the `.NET` application types, user-visible command model, P/Invoke declarations, the 15 `spv40_*` HID exports, and the encryption-form transform; verify all entries are grounded in static evidence
  - Evidence: `analysis/updater-protocol.md` Sections 2-4 with static metadata/CIL/exports and REA evidence IDs
- [x] 4.3 Record open protocol unknowns, static-only safety boundaries, and the no-execution/no-hardware rule in `analysis/updater-protocol.md`; verify no task claims live device behavior
  - Evidence: `analysis/updater-protocol.md` Sections 5-7 explicitly mark live protocol/device behavior unknown and record the approval gate

## 5. Integration and verification

> depends: 1, 2, 3, 4 | files: analysis/evidence-index.md | parallel: no

- [x] 5.1 Write `analysis/evidence-index.md` linking the firmware parser, CPU report, MOD report, updater report, confirmed findings, and open questions; verify every referenced file exists
  - Evidence: `analysis/evidence-index.md` created with artifact map, confirmed findings, open-question/next-probe table, and verification commands
- [x] 5.2 Run `python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json`, `python3 -m unittest discover -s tests -v`, and verify the original firmware/updater SHA-256 digests are unchanged; confirm all checks pass
  - Evidence: parser JSON `valid: true` (4 sections); `python3 -m unittest discover -s tests -v` -> `Ran 16 tests ... OK`; firmware SHA-256 `fc8914cb...af851ed` and updater SHA-256 `13fdb9cf...b4778c` unchanged

## 6. Review gate

> depends: all | files: review.md | parallel: no

- [x] 6.1 Review the change following `openspec instructions review --change "reverse-engineer-dc04u-firmware" --json` and verify `review.md` has verdict PASS or PASS WITH ACCEPTED RISK, plus recorded user approval for tier L
  - Evidence: `review.md` records `Verdict: PASS`, three independent reviewers, all MINOR findings fixed and re-verified, and `Approval: approved by user, 2026-12-31`
