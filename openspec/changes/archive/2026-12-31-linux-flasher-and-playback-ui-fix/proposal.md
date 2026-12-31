# Proposal

**Tier:** L - adds a native Linux tool that writes firmware over USB/HID (destructive, hard to roll back) and recovers the protocol required for that public hardware boundary.

## Why

Testing firmware candidates currently requires a Windows machine and the official updater, which slows iteration on the device. The first hardware test of the playback info patch also exposed UI defects that offline emulation missed: the 20x20 font rows are too tightly packed for the 160x80 (0.96-inch) screen, and the font1 glyph data used by `PLAYBACK` renders the `Y` and `K` characters as malformed/overlapping shapes. A native Linux flasher and a corrected layout make further device testing practical and safe.

## What Changes

- Recover the official updater's static firmware-upload protocol: message framing, CRC, command codes/sequence, chunking, transport/endpoints, acknowledgement handling, and reboot/complete sequence, documenting observed facts and remaining unknowns.
- Add a native Linux CLI firmware flasher using Python 3 standard library plus system `libusb-1.0` via `ctypes`:
  - enumerate/list matching DC04U devices and select by explicit device/address;
  - validate the firmware image before opening/writing;
  - support `--dry-run` planning and require explicit confirmation (or explicit non-interactive confirmation) before writing;
  - transfer using the recovered updater protocol with progress, bounded retries/timeouts, response validation, and clear recovery errors;
  - never execute the Windows updater or modify source files.
- Add a transport abstraction and deterministic fake-device tests covering framing, CRC/command sequencing, chunking, acknowledgements/errors/timeouts, device selection, and input refusal without touching hardware.
- Add Linux usage/permission documentation (including libusb permission/udev guidance) and update updater protocol analysis/evidence.
- Fix the playback info screen layout: use a four-row 20x20-font layout with non-overlapping spacing and only verified glyphs, replacing the malformed `PLAYBACK` header (for example with a verified header such as `AUDIO` plus format/filter) while preserving sample rate, bit depth, gain, volume, format/filter, placeholders, and bar.
- Update the mockup/report/tests and emit a deterministic corrected candidate image.

## Capabilities

### New Capabilities

- `dc04u-linux-firmware-flasher`: native Linux USB/libusb flashing tool and recovered firmware-upload protocol, with safe validation, progress, error handling, and hardware-free testability.

### Modified Capabilities

- `dc04u-playback-info-screen`: add legibility/rendering requirements for the small 160x80 display so text rows do not collide and all displayed glyphs are verified/readable, while preserving the existing playback fields and placeholder behavior.

## Non-Goals

- No Windows updater execution, no Wine wrapper, and no changes to the official updater package.
- No automated access to a physical DC04U device or hardware validation without separate explicit user approval; tests use fake transports.
- No support for other firmware formats/devices, undocumented bootloader recovery, custom keys, or flashing other firmware versions.
- No new navigation stack or replacement of the existing playback/status screen architecture beyond the corrected layout.

## Impact

- New `tools/dc04u_linux_flash.py` (or equivalent) and tests under `tests/`, plus USB documentation/udev guidance.
- Updated `analysis/updater-protocol.md`, new Linux flasher/protocol report, `analysis/playback-ui-map.md`, `analysis/playback-info-patch.md`, evidence index, README, and release notes.
- Updated `tools/playback_info_patch.py`, `tests/test_playback_info_patch.py`, mockup assets, and a new firmware candidate hash/manifest.
- Runtime dependency: Linux `libusb-1.0` system library; Python standard library only (no pip dependency). Device permissions/udev may be required.

## Decisions

| Question | Chosen | Turned down | Decided by |
|---|---|---|---|
| Linux USB transport | Native Python 3 CLI using system `libusb-1.0` via `ctypes` | hidraw-only tool; Wine-wrapped Windows updater | user |
| UI fix direction | Four-row 20x20-font layout with verified glyphs and proper spacing, accounting for the 0.96-inch 160x80 screen | compact 16x8 font2 rewrite; keeping the cramped five-row layout | assumed from user's screen-size input and recommended option |
| Hardware validation | Fake-transport/static tests during implementation; live device flashing only with separate explicit user approval | Automatic hardware tests during implementation | assumed from project safety boundary |
