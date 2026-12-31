# Design

## Context

See `proposal.md` for motivation. Current constraints:

- The repository has a read-only `SPV@` parser/validator (`tools/dc04u_firmware.py`) and safe patch tooling (`tools/dc04u_firmware_patch.py`), but no Linux flashing path.
- `analysis/updater-protocol.md` currently stops at metadata/static declarations and still lists wire framing, command constants, CRC, transport, and upload sequence as unknowns. The official updater payload can be extracted to a temporary directory with `7z` without execution; the managed main executable is `odt_usb_earphone.exe` (`spv40_odt`) with native bridge `odt_hid.dll`.
- The current playback patch uses 20x20 font1 on 160x80 with five rows at cell origins `0,15,30,45,59`, leaving only 1 px between ink rows. Hardware photo evidence also shows the font1 glyphs used for `Y` and `K` in `PLAYBACK` render malformed/overlapping shapes. The physical display is 0.96 inch at 160x80.
- Existing safety boundary: originals under `DC04U_3.76_firmware/` stay unmodified; no Windows updater execution; no hardware access in automated tests.

## Goals / Non-Goals

**Goals:**
- Recover enough of the official updater's static protocol to implement a native Linux libusb flasher with deterministic fake-device tests.
- Make Linux flashing safe and convenient: device listing/selection, image validation, dry-run, explicit confirmation, progress, bounded errors, and recovery guidance.
- Correct the playback UI to a readable, non-overlapping 160x80 layout using verified glyphs, regenerate the candidate image and reports, and keep all existing fields/placeholders intact.

**Non-Goals:**
- Do not execute the Windows updater, bundle Wine, or auto-flash a device during tests.
- Do not add undocumented recovery-mode procedures, support other devices/firmware, or change audio/DSP/MOD/header content.
- Do not replace the existing playback screen navigation or invent combined amp/class fields.

## Decisions

### Protocol recovery and flasher architecture

1. **Recover protocol statically before coding transfer logic.** Use REA managed/native inspection and raw offsets on temporary extracted updater payloads to recover:
   - `msg_head_type`, `msg_body_type`, `message` layout and serialization from `odt_api.odt_transmit` and `odt_cmd_*`;
   - magic, command codes, `msg_seq`/flag rules, CRC algorithm/coverage and chunk size (`usb_pack_size`);
   - endpoint/report framing and `spv40_usb_open_with_pid_vid`/`spv40_claim_interface`/`spv40_hid_read`/`spv40_hid_write`/`spv40_control_transfer` behavior from `DeviceManagement`, `Hid`, `spv40_hid` P/Invoke declarations and `odt_hid.dll`;
   - ordered download flow (handshake, flash write area/data, status/verification, reboot) and whether firmware bytes are sent raw or transformed from `main_form`/upload config.
   - Note the recovered bootrom target `0x0666:0x0888` versus the README-selected normal-mode `0x0661:0x0883`; support direct bootrom flashing and an optional normal-mode reset attempt using the recovered static reset request (`0x40/0x0F`) with clear failure guidance if bootrom does not enumerate.
   - Record every recovered fact with evidence IDs/offsets in `analysis/updater-protocol.md` and `analysis/linux-flasher-protocol.md`; keep unverified runtime behavior explicitly unknown. Do not code guessed constants.

2. **Python 3 standard library + system `libusb-1.0` via `ctypes`.** This matches the Windows updater's native bridge without pip dependencies. A small internal `LibusbTransport` binds only the needed libusb calls plus device descriptors/enumeration; an abstract transport interface permits `FakeTransport` tests. Handle kernel-driver detach/attach, interface claim/release, interrupt/bulk reads/writes, clear-halt/reset where required, and clean close on every exit path. `--list` and `--dry-run` must work without writing.

3. **Explicit CLI safety.** Provide `tools/dc04u_linux_flash.py` with `--list`, `--device` (bus/address or unambiguous selector), `--firmware`, `--dry-run`, `--yes`, timeout/progress options. Default flash requires interactive confirmation showing device identity, firmware SHA-256, and size; `--yes` is explicitly required for non-interactive flashing. Validation reuses the read-only `SPV@` parser/checksum logic and refuses malformed/truncated images before opening the device; optionally accept an expected SHA-256 guard. Never write to source files or network.

4. **Protocol execution with bounded failure handling.** Encode frames from recovered fields, maintain sequence numbers, chunk the validated image according to recovered chunk size, validate each acknowledgement's command/status/CRC, and abort on rejection or timeout instead of infinite retry. Report progress and last acknowledged chunk; send the recovered completion/reboot step only after all chunks are acknowledged. Keep raw protocol errors and device responses visible for debugging.

5. **Hardware-free tests + documented permissions.** Fake transport simulates device responses and failure injection so tests cover packet bytes/CRC vectors, command order, chunk boundaries/last chunk, rejection/status errors, timeout, disconnect, missing/ambiguous device, permission errors, invalid firmware, no-confirmation refusal, dry-run, and original-file preservation. Provide udev rule examples for the recovered bootrom `0x0666:0x0888` and documented normal-mode `0x0661:0x0883` (e.g. group `plugdev`) and documentation; live device validation requires separate explicit user approval.

### Playback UI layout fix

1. **Keep the 20x20 font1 visual character but change to four rows.** Raw font1 table inspection shows the glyphs for `Y`/`K` are malformed and unsuitable; remove the `PLAYBACK` header and use verified strings. Proposed layout on 160x80:
   - Row 0 (cell y=0, ink 3..16): left status token `AUDIO` (verified glyphs, width 59) at x=4, replaced by `COAX` when source config+22==2; format `PCM`/`DSD`/`--` at x=68; filter right-aligned to x=156 (existing strings widths 20–39).
   - Row 1 (cell y=18, ink 21..34): `RATE` at x=4; `BIT DEPTH` right-aligned to x=156 (x=67, width 89).
   - Row 2 (cell y=36, ink 39..52): rate value at x=4 (max width 69); bit depth right-aligned to x=156 (numeric width 56 at x=100 or `--` width 20 at x=136).
   - Row 3 (cell y=54, ink 57..70): `GAIN` at x=4, gain value at x=54 (`L`/`M`/`H`/`--`); `VOL` at x=88, volume value right-aligned to x=156 (widths 10/20/30 or `--` 20).
   - Volume bar at y=74..77, `x=88..156` (3 px gap after row 3, 2 px bottom margin), same amber/background style.
   - Thin divider rules at y=17 and y=53 (1 px) between rows, staying in the gaps.
   - All strings use only verified font1 glyphs; all width extremes checked so no label/value overlaps. The existing placeholder, format/filter/gain/volume selection logic and helper calls remain unchanged; only strings/coordinates/bar geometry and code layout change.

2. **Update artifacts/tests deterministically.** Update `tools/playback_info_patch.py`, cave strings (`AUDIO` replacing `PLAYBACK`; keep `RATE`, `BIT DEPTH`, `GAIN`, bit-depth labels, `--`), mockup (`analysis/playback-info-screen-mockup-v4.svg`/`.png` or updated approved asset reference), patch report, UI map, tests (emulated draw positions/row spacing/bounds and glyph verification), candidate hash/manifest, README release/candidate references, and evidence index. Verify cave fits zero space, standard RV32 words only, header/MOD/audio unchanged, parser valid, and original hashes unchanged.

## Risks / Trade-offs

- **Protocol static recovery may miss runtime timing/ack details** → Require evidence-backed wire/command report, test CRC/frame vectors against recovered constants, keep unknowns explicit, make flasher abort on unexpected responses, and gate live hardware validation behind explicit approval.
- **libusb permissions/kernel driver conflicts on Linux** → Handle kernel-driver detach/claim errors cleanly, document udev/group/root permissions, test all error paths with fake transport.
- **Firmware write failure can leave device temporarily unusable** → Validate before opening, require confirmation/--yes, bounded retries, preserve original V3.76 recovery path in docs; never automate hardware flashing in tests.
- **UI still needs real device confirmation** → Use verified font bitmaps/widths and conservative spacing, generate candidate and offline emulator tests; request a hardware photo check after user-approved flashing.
- **New candidate changes checksum/cave offsets** → Recompute candidate SHA/manifest/checksum deterministically; tests compare all changed offsets and original preservation.

## Migration Plan

- Add Linux flasher tool, fake-transport tests, protocol report, udev/permission docs, and README/usage updates; no data migration. Installing the optional udev rule is manual and reversible by removing it and reloading udev.
- Update playback patch generator/tests/docs/mockup; old release/candidate remains available for rollback. To roll back code changes, revert the change commit/files; to recover a device, flash the original `DC04U_3.76_firmware/DC04U_V3.76.bin` (SHA-256 `fc8914cb...af851ed`) with either updater.
- Do not modify `DC04U_3.76_firmware/` originals; verify their SHA-256 before/after each implementation/verification run.

## Open Questions

- Exact runtime timing/status-code variants beyond what static CIL/native inspection establishes will remain documented unknowns until an approved live run; they do not change the fake-transport architecture or specs.
- Whether to publish a new GitHub release asset for the corrected firmware candidate after verification will be handled as a follow-up user action; this change only produces and validates the local candidate/docs.
