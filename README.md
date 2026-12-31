# iBasso DC04U V3.76 Reverse Engineering

Offline reverse engineering of the iBasso DC04U V3.76 firmware and Windows updater, a native Linux flasher for device testing, and an offline playback info screen patch for the existing playback/status screen.

## Highlights

- Parses and validates the `SPV@` firmware container (header, section table, checksums, build metadata).
- Maps the playback/status renderer, display geometry, fonts, state/config fields, gain path, and bit-depth source.
- Adds a compact-font v5 playback info screen on the 0.96-inch 160x80 display using firmware selector 2, with format on the left, filter right-aligned, sample rate, bit depth, active gain/amp mode (`L/M/H`), and volume; volume keys keep this screen visible with live value/bar updates instead of the original volume OSD.
- Shows explicit `--` placeholders for unavailable/non-applicable values; bit depth is numeric only for PCM streams with `16/24/32` depth.
- Recovers the official updater's firmware-upload protocol and provides a native Linux CLI flasher using system `libusb-1.0` via `ctypes`, with device selection, validation, dry-run, confirmation, progress, and fake-transport tests.
- Provides safe offline patch/repack tooling with checksum updates, manifest replay, and output-path refusal.
- Documents findings with observed/inferred/unknown separation and OpenSpec change artifacts.

## Release

The current `v3.76-playback-info-v5` release contains the compact-font v5 layout, live volume-screen behavior, and Linux flasher. The archived v4 four-row work was also flashed for testing; the earlier `v3.76-playback-info` release contains the first five-row candidate (`0cbbc2...ca6b12`).

- **Current v5 release tag:** https://github.com/FerikHelix/ibasso-dc04u-reverse-engineering/releases/tag/v3.76-playback-info-v5
- **Current v5 ZIP bundle:** https://github.com/FerikHelix/ibasso-dc04u-reverse-engineering/releases/download/v3.76-playback-info-v5/DC04U_V3.76.playback-info.zip
- **Earlier release tag:** https://github.com/FerikHelix/ibasso-dc04u-reverse-engineering/releases/tag/v3.76-playback-info
- **Earlier ZIP bundle:** https://github.com/FerikHelix/ibasso-dc04u-reverse-engineering/releases/download/v3.76-playback-info/DC04U_V3.76.playback-info.zip

Current v5 candidate (generated deterministically by `tools/playback_info_patch.py`):

- **File:** `DC04U_V3.76.playback-info.bin`
- **Size:** `621008` bytes
- **SHA-256:** `9a383827f02a7a648435e70bbbc9e342939a67fa87067361ffe1cd709a989417`
- **Mockup:** `analysis/playback-info-screen-mockup-v5.svg` / `.png`

Original firmware:

- **File:** `DC04U_3.76_firmware/DC04U_V3.76.bin`
- **SHA-256:** `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`

> **Warning:** Flashing firmware is a critical operation and can brick the device. The v5 candidate and Linux flasher were flashed and confirmed working on a physical DC04U by the maintainer, in addition to offline verification (parser, tests, emulated renderer, disassembly, fake USB transport). Keep the original firmware available for recovery. See `analysis/linux-flasher.md` for Linux usage and the release ZIP `FLASHING.md` for Windows instructions.

## Linux flashing

`tools/dc04u_linux_flash.py` implements the statically recovered updater protocol over USB using Python 3 standard library + system `libusb-1.0`:

```bash
# List matching devices (bootrom 0666:0888 or documented normal 0661:0883)
python3 tools/dc04u_linux_flash.py --list

# Validate image and inspect plan without writing
python3 tools/dc04u_linux_flash.py --firmware DC04U_3.76_firmware/DC04U_V3.76.bin --dry-run

# Interactive confirmation; add --yes for explicit non-interactive flash
python3 tools/dc04u_linux_flash.py --device BUS:ADDRESS \
  --firmware DC04U_3.76_firmware/DC04U_V3.76.bin
```

See `analysis/linux-flasher.md` for libusb/udev permissions (`udev/99-dc04u.rules`), `--expected-sha256`, recovery with the original V3.76 image, protocol details, and known hardware-validation limits. Tests use fake transports only; live USB behavior (ACK payloads/timing, normal-mode reset effect, endpoint packet sizes) remains unvalidated until separately approved hardware testing.

## Repository layout

| Path | Purpose |
|---|---|
| `DC04U_3.76_firmware/` | Original V3.76 firmware, official Windows updater, and readme (unmodified) |
| `tools/dc04u_firmware.py` | Read-only `SPV@` parser, validator, and safe section extractor |
| `tools/dc04u_firmware_patch.py` | Safe offline patch/repacker with checksum updates, manifest replay, and output refusal |
| `tools/playback_info_patch.py` | Deterministic playback info screen candidate generator |
| `tools/dc04u_linux_flash.py` | Native Linux libusb flasher with fake-transport tests |
| `udev/99-dc04u.rules` | Example udev permissions for bootrom/normal DC04U VID:PID pairs |
| `tests/` | `unittest` suites covering parsing, patching, manifest verification, emulated RV32 renderer behavior, and fake-device Linux flashing |
| `analysis/` | Evidence reports: firmware image, CPU firmware, MOD blob, updater/Linux protocol, playback UI/state maps, patch details, v5 mockup, flasher usage, and evidence index |
| `openspec/` | Archived change planning/review artifacts and synced main specifications |

Key reports:

- `analysis/evidence-index.md`
- `analysis/linux-flasher-protocol.md`
- `analysis/linux-flasher.md`
- `analysis/playback-ui-map.md`
- `analysis/playback-state-map.md`
- `analysis/playback-info-patch.md`
- `analysis/playback-info-screen-mockup-v5.svg` / `.png`

## Verification

Requires Python 3 and standard-library `unittest` only; Linux flashing additionally requires system `libusb-1.0` at runtime.

```bash
python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json
python3 -m unittest discover -s tests -v
python3 tools/dc04u_linux_flash.py --help
sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe
```

Generate a corrected candidate image into a fresh temporary directory:

```bash
python3 tools/playback_info_patch.py DC04U_3.76_firmware/DC04U_V3.76.bin --temp-root /tmp/opencode --json
```

The generator validates the source digest, requires the original zeroed cave and original entry/volume-call bytes, writes only to a fresh temporary directory, updates the CPU checksum, and emits a JSON manifest. The current compact-font v5 candidate is deterministic and matches SHA-256 `9a383827f02a7a648435e70bbbc9e342939a67fa87067361ffe1cd709a989417`.

## Safety boundary

- Original firmware/updater files are treated as read-only evidence.
- The Windows updater is not executed; original artifacts under `DC04U_3.76_firmware/` are unmodified.
- The Linux flasher only opens/claims a device when explicitly run by the user; its automated tests use fake transports and never touch hardware.
- Firmware flashing is destructive; live hardware validation and manual recovery remain separately approval-gated.
- Runtime firmware behavior, live USB acknowledgements/timing, normal-mode reset behavior, and device recovery remain outside offline verification.
