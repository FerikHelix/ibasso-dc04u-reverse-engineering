# Tasks

**Baseline:** a8c9fc53e4d241689e7cc59208ca5c31a66a0686 + untracked planning artifacts in `openspec/changes/linux-flasher-and-playback-ui-fix/`

## 1. Recover Linux upload protocol

> depends: none | files: analysis/updater-protocol.md, analysis/linux-flasher-protocol.md | parallel: yes

- [x] 1.1 Recover the managed upload protocol from `odt_usb_earphone.exe` CIL: message head/body layout, magic, command codes/order, sequence/flag rules, CRC algorithm/coverage, chunk size, and download/reboot flow; verify each claim cites file offsets or REA Evidence IDs and record unresolved runtime behavior as unknown
  - Evidence: `analysis/linux-flasher-protocol.md`/`analysis/updater-protocol.md` record 14-byte LE `BUXX` frame, CRC-32/ISO-HDLC, command map, 256-byte chunks/512-byte packets, ordered flow; independently checked REA constants (`msg_magic=0x58585542`, `0x0110/0x0120/0x0121/0x0124`, `usb_pack_size=512`)
- [x] 1.2 Recover the USB/native transport from `odt_hid.dll` and managed P/Invoke wrappers: VID/PID, interface/endpoints, transfer types/report lengths, kernel-driver detach/claim behavior, and HID read/write/control framing; verify against raw exports/disassembly/strings and record unknowns
  - Evidence: `analysis/linux-flasher-protocol.md` records bootrom `0x0666:0x0888`, interface 0, IN `0x81`/OUT `0x02`, interrupt type 3, 512-byte packets/timeouts, no report-ID prefix, no kernel detach in native bridge, control setup layout; original updater hash verified unchanged
- [x] 1.3 Consolidate findings in `analysis/linux-flasher-protocol.md` and update `analysis/updater-protocol.md` with observed/inferred/unknown separation and evidence; verify all cited artifacts exist and original updater SHA-256 remains `13fdb9cf...b4778c`
  - Evidence: both reports updated with evidence ledger, CRC/packet vectors, ordered upload sequence, and runtime unknowns; source artifacts present; updater/firmware hashes unchanged (`13fdb9cf...b4778c`, `fc8914cb...af851ed`)

## 2. Implement native Linux flasher

> depends: 1 | files: tools/dc04u_linux_flash.py, tests/test_dc04u_linux_flash.py, analysis/linux-flasher.md, udev/99-dc04u.rules | parallel: no

- [x] 2.1 Implement the libusb-1.0 `ctypes` transport abstraction, fake transport, matching-device enumeration, explicit device selection, and clear no-device/multiple-device/permission errors; verify fake-transport tests never open USB hardware
  - Evidence: `tools/dc04u_linux_flash.py` has `LibusbTransport`/`FakeTransport`, bootrom `0666:0888` + normal `0661:0883` enumeration/selection/permission errors; 46 new flasher tests pass, including no-real-USB/CDLL guards and libusb cleanup/ABI mocks
- [x] 2.2 Implement CLI input validation, dry-run mode, confirmation/`--yes` gate, and plan/progress reporting: validate `SPV@` image/checksums via the read-only parser, refuse invalid inputs, and verify no-write behavior for dry-run and missing confirmation while original files remain unchanged
  - Evidence: CLI validates `SPV@`/checksums before transport creation, supports `--dry-run`, interactive `yes`/`--yes`, expected-SHA guard, JSON/progress; tests cover invalid images, dry-run/no-confirmation/no-TTY no-write, and original-file preservation
- [x] 2.3 Implement recovered frame encoding/CRC, command sequencing, chunked transfer, acknowledgement/status validation, bounded timeout/retry handling, disconnect handling, and reboot/completion step; verify deterministic fake-device tests cover packet vectors, chunk boundaries, rejection/timeout, disconnect, and success
  - Evidence: recovered `BUXX` 14-byte header/CRC vectors, 512-byte padded packets, handshake/set-area/256-byte chunks/end-reboot sequence, status byte 0 check, bounded retries/timeouts, disconnect progress and no-reboot-on-failure verified by 46 flasher tests
- [x] 2.4 Document Linux flasher usage, libusb/udev permissions, `--list`/`--dry-run`/flash/recovery commands, and supported scope in `analysis/linux-flasher.md` and `udev/99-dc04u.rules`; verify documented commands and references exist and tests cover CLI help/error paths
  - Evidence: `analysis/linux-flasher.md` and `udev/99-dc04u.rules` exist with libusb/udev/permission sources, list/dry-run/flash/recovery commands and limitations; `--help` exits 0; CLI help/error/exit-code tests pass

## 3. Fix playback info UI layout

> depends: none | files: tools/playback_info_patch.py, tests/test_playback_info_patch.py, analysis/playback-ui-map.md, analysis/playback-info-patch.md, analysis/playback-info-screen-mockup-v4.svg, analysis/playback-info-screen-mockup-v4.png | parallel: yes

- [x] 3.1 Verify font1 glyph/width data for the proposed four-row layout (`AUDIO`/`COAX`, format, filter, `RATE`, `BIT DEPTH`, `GAIN`, `VOL`, values/placeholders), confirm malformed `Y`/`K` are avoided, document non-overlapping coordinates/bar/rules in `analysis/playback-ui-map.md` and `analysis/playback-info-patch.md`, and create the corrected v4 mockup SVG/PNG; verify every displayed string width/row gap stays within 160x80
  - Evidence: `analysis/playback-ui-map.md`/`analysis/playback-info-patch.md` record verified widths/gaps and no `PLAYBACK`/`Y`/`K`; `analysis/playback-info-screen-mockup-v4.svg/.png` exist (960x480); `test_verified_font1_glyphs_widths_and_no_playback` and `test_worst_case_widths_stay_within_margins_without_overlap` pass
- [x] 3.2 Update `tools/playback_info_patch.py` to the four-row layout, new header/labels/coordinates/rules/bar, and corrected cave strings while preserving state selection, placeholders, navigation, and unchanged audio/MOD/header; verify fresh candidate generation validates with the parser, manifest replay matches, and cave disassembly uses standard RV32 words only
  - Evidence: fresh candidate SHA-256 `5dbe031a9509461db1da8bbfde845e5ca88a4a4f438a69c376ea264876b787a0` (621008 bytes, 11 operations/111 ranges/1086 offsets) verifies parser+manifest; cave `0x191EC..0x1966F` = 289 words, 0 `.insn`; originals unchanged
- [x] 3.3 Update `tests/test_playback_info_patch.py` for new layout/string expectations, emulated row positions/gaps/placeholders, worst-case width no-overlap, verified glyph usage/no `PLAYBACK` word, deterministic candidate/manifest, and preservation checks; verify `python3 -m unittest discover -s tests -v` passes
  - Evidence: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` -> 40 tests OK; new layout/width/glyph/overlap tests pass
- [x] 3.4 Update `analysis/playback-info-patch.md` with final layout, exact offsets/strings/code size/hash/checksum/manifest counts, glyph evidence, and observed/inferred/unknown limits; verify report matches generated candidate/manifest and mockup v4
  - Evidence: `analysis/playback-info-patch.md` + `analysis/playback-ui-map.md` match candidate `5dbe...787a0`, code SHA `f6489271...f4d356`, cave/string offsets, checksum `0x02189CF8`, mockup v4, and 40-test results

## 4. Integration and documentation

> depends: 1, 2, 3 | files: analysis/evidence-index.md, README.md | parallel: no

- [x] 4.1 Update `analysis/evidence-index.md` and `README.md` with Linux flasher usage/protocol links, corrected UI mockup/report/candidate details, and remaining unknowns; verify every referenced artifact exists and release/candidate instructions match the new generated outputs
  - Evidence: README/evidence index updated with Linux flasher/protocol/v4 mockup/candidate `5dbe...787a0` and remaining unknowns; all 23 referenced artifact paths exist; README distinguishes earlier release candidate from current corrected candidate
- [x] 4.2 Run integration verification: `openspec validate --strict`, parser JSON check, full `python3 -m unittest discover -s tests -v`, original firmware/updater SHA-256 checks, fresh-temp corrected candidate generation with manifest replay/parser validation, and fake-device Linux flasher tests; verify all pass without opening USB hardware
  - Evidence: `openspec validate "linux-flasher-and-playback-ui-fix" --strict` valid; parser valid 4 sections; 86 tests OK; fresh candidate `5dbe...787a0` parser+manifest verified (111 ranges/1086 offsets); flasher `--help` ok; firmware/updater hashes unchanged; tests use fake transports only

## 5. Review gate

> depends: all | files: review.md | parallel: no

- [x] 5.1 Review the change following `openspec instructions review --change "linux-flasher-and-playback-ui-fix" --json` and verify review.md has verdict PASS or PASS WITH ACCEPTED RISK, plus recorded user approval for tier L
  - Evidence: `openspec/changes/linux-flasher-and-playback-ui-fix/review.md` records PASS, three independent tier L reviews, one fix round, resolved findings, 86 offline tests, and `approved by user, 2026-12-31`

## Workflow follow-up

- Archive the change after the tier L review is approved and required checks are complete, then sync and validate main specs.
