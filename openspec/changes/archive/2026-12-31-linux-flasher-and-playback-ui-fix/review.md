# Review

**Verdict:** PASS
**Tier:** L
**Approval:** approved by user, 2026-12-31
**Rounds:** 1 (CRITICAL/MAJOR fix round; subsequent fixes were MINOR-only)
**Independent:** yes
**Reviewed:** baseline `a8c9fc53e4d241689e7cc59208ca5c31a66a0686` + untracked planning artifacts -> working tree. Reviewers covered `openspec/changes/linux-flasher-and-playback-ui-fix/**`, `tools/dc04u_linux_flash.py`, `tests/test_dc04u_linux_flash.py`, `analysis/linux-flasher.md`, `analysis/linux-flasher-protocol.md`, `udev/99-dc04u.rules`, `analysis/updater-protocol.md`, `tools/playback_info_patch.py`, `tests/test_playback_info_patch.py`, `analysis/playback-ui-map.md`, `analysis/playback-info-patch.md`, `analysis/playback-info-screen-mockup-v4.svg`/`.png`, `analysis/evidence-index.md`, and `README.md`. After the reviewers' last full pass, only MINOR fixes were added and verified by the security reviewer; test count is now 86.

## Findings

| # | Severity | Location | Problem and failure scenario | Status | Resolution or evidence |
|---|---|---|---|---|---|
| 1 | MAJOR | `tools/dc04u_linux_flash.py:1987-2007`, `tools/dc04u_linux_flash.py:1612-1695` | Selecting normal-mode device B while pre-existing bootrom device A is connected: if B's reset fails, polling accepted A as the only bootrom and flashed a device the user did not select/confirm. | fixed | Snapshot `initial_devices` before reset; ignore pre-existing bootrom `(bus,address)` identities and accept only a newly enumerated bootrom; refuse if pre-reset enumeration fails. Tests `test_normal_mode_reset_ignores_preexisting_bootrom_device` and `test_normal_mode_reset_flashes_only_newly_enumerated_bootrom`. |
| 2 | MINOR | `tools/dc04u_linux_flash.py:1136-1139` | A checksum-valid section with `load_address + size > 0x100000000` produced a wrapped 32-bit set-write-area descriptor. | fixed | `load_firmware` rejects wrapping section address+size before transport creation; test `test_firmware_section_address_plus_size_wrap_is_rejected`. |
| 3 | MINOR | `tools/dc04u_linux_flash.py:626-677`, `tools/dc04u_linux_flash.py:1633-1665`, `tools/dc04u_linux_flash.py:2028-2030`, `tools/dc04u_linux_flash.py:2063-2097` | Kernel-driver release/re-attach failures were ignored, then later lost on open/flash failure paths, contrary to cleanup documentation. | fixed | `LibusbTransport.close` records failures in `cleanup_warnings`; warnings surface on success results, reset warnings, and JSON/text error output; tests `test_libusb_close_records_attach_failure_warning` and `test_cleanup_warnings_surface_on_flash_failure_json_and_text`. |
| 4 | MINOR | `tools/dc04u_linux_flash.py:1317-1335` | `--retries` used the full remaining command deadline per read; with real blocking libusb reads, timeouts left no time for retry attempts. | fixed | Remaining command budget is split across `retries_left + 1`; test `test_retries_split_command_deadline_when_transport_advances_clock` confirms two 250 ms attempts over 500 ms. |
| 5 | MINOR | `tools/dc04u_linux_flash.py:1667`, `tools/dc04u_linux_flash.py:1691` | `reset.poll_seconds` was hardcoded to `0.0` regardless of elapsed polling time. | fixed | Computed from `clock() - poll_start`; test `test_normal_mode_reset_reports_actual_poll_seconds`. |
| 6 | MINOR | `analysis/linux-flasher.md:98-102` | `--list` docs said multiple devices without `--device` exit non-zero, but CLI lists all matches, exits 0, and rejects `--list --device`. | fixed | Documentation corrected to match tested CLI behavior. |
| 7 | MINOR | `tests/test_dc04u_linux_flash.py:796-930` | Libusb read/write/control/enumeration bindings and ctypes argtypes/restype declarations were not exercised by tests. | fixed | Added binding tests for transfer argument order/buffers, descriptor enumeration, cleanup warnings, and `test_libusb_configure_functions_declares_ctypes_abi`; all use mocks/fakes, no hardware. |
| 8 | MINOR | `analysis/playback-ui-map.md:141-143` | Pre-existing font1 common-width line in the updated map gave wrong `M`/`S`/`O` advances (16/12/16 vs raw 17/10/15). | fixed | Corrected to raw font-table advances; layout widths/tests were already using the correct values. |
| 9 | MINOR | `analysis/updater-protocol.md:185-187` | Stale paragraph stated framing/CRC were not recovered, contradicting section 6 of the same updated report. | fixed | Paragraph now points to section 6 recovery while keeping live ACK/timing unknowns explicit. |

## Pre-existing Issues

None open. The two pre-existing report inaccuracies encountered in files this change updated are listed as findings 8 and 9 and corrected.

## Spec Coverage

| Requirement / Scenario | Code | Test | Met |
|---|---|---|---|
| Recover protocol: message format | `analysis/linux-flasher-protocol.md`, `analysis/updater-protocol.md` | Evidence offsets/REA IDs; CRC vectors in `test_crc32_vectors_match_recovered_protocol_report` | yes |
| Recover protocol: transport and flash sequence | Same reports; `tools/dc04u_linux_flash.py` | `test_exact_handshake_frame_and_packet_zero_padding`, `test_exact_command_order_area_bodies_chunks_and_zero_padding` | yes |
| Recover protocol: live unknowns explicit | Reports, `analysis/linux-flasher.md` | Documentation review; no hardware claims | yes |
| Enumerate/select devices: no matching device | `select_device`, `LibusbTransport.list_devices` | device-selection CLI tests | yes |
| Enumerate/select devices: ambiguous selection | `select_device`, `--list`, `--device` | multiple-device/selector tests | yes |
| Enumerate/select devices: insufficient permissions | `_raise_for_result`, `open`, `PERMISSION_GUIDANCE` | permission/udev guidance tests | yes |
| Validate firmware: valid candidate accepted | `load_firmware` via `dc04u_firmware.py` | original/candidate load tests | yes |
| Validate firmware: invalid refused | `load_firmware` | malformed/truncated/checksum/wrap tests; dry-run/cli invalid tests | yes |
| Validate firmware: dry run no write | `main` `--dry-run` branch | dry-run no-open/no-write tests | yes |
| Flash: successful flash | `ProtocolClient`, `flash_firmware`, `execute_flash` | exact command/chunk/end-to-end fake transport tests incl. V3.76 counts | yes |
| Flash: rejection or timeout | `ProtocolClient`, `FlashFailure` | status rejection/timeout tests; no reboot on failure | yes |
| Flash: disconnect during write | transport error mapping, progress summary | disconnect tests | yes |
| Confirmation: missing confirmation | `_confirm_flash`, `--yes` gate | missing TTY/declined confirmation no-open/no-write tests | yes |
| Test without hardware: fake suite | `FakeTransport`, lazy libusb loading | 86 tests; no-CDL/no-hardware guards | yes |
| Test without hardware: live approval boundary | docs/tasks | static/offline only; no live flash performed | yes |
| Document Linux usage | `analysis/linux-flasher.md`, `udev/99-dc04u.rules`, `README.md` | documented commands/paths exist; `--help` test | yes |
| UI: rows do not collide or clip | `tools/playback_info_patch.py` four-row layout | placement/overlap/emulated renderer tests | yes |
| UI: all displayed glyphs readable | Verified glyph set; no `Y`/`K`/`PLAYBACK` | glyph/width/font tests | yes |
| UI: fields and placeholders intact | Renderer reads rate/bit-depth/gain/volume/format/filter | RV32-emulated behavior and preservation tests; candidate SHA `5dbe...787a0` | yes |

## Accepted Risks

None. User approval for tier L is still pending.
