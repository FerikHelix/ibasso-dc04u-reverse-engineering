# iBasso DC04U V3.76 Reverse Engineering

Offline reverse engineering of the iBasso DC04U V3.76 firmware and Windows updater, plus an offline-generated playback info screen patch for the existing playback/status screen.

## Highlights

- Parses and validates the `SPV@` firmware container (header, section table, checksums, build metadata).
- Maps the playback/status renderer, display geometry, fonts, state/config fields, gain path, and bit-depth source.
- Adds a flat typographic playback info screen showing sample rate, bit depth, active gain/amp mode (`L/M/H`), and volume on the existing playback screen.
- Shows explicit `--` placeholders for unavailable/non-applicable values; bit depth is numeric only for PCM streams with `16/24/32` depth.
- Provides safe offline patch/repack tooling with checksum updates, manifest replay, and output-path refusal.
- Documents findings with observed/inferred/unknown separation and OpenSpec change artifacts.

## Release

The modified firmware candidate and flashing bundle are available in the latest release:

- **Release:** https://github.com/FerikHelix/ibasso-dc04u-reverse-engineering/releases/tag/v3.76-playback-info
- **ZIP bundle:** https://github.com/FerikHelix/ibasso-dc04u-reverse-engineering/releases/download/v3.76-playback-info/DC04U_V3.76.playback-info.zip

Candidate firmware:

- **File:** `DC04U_V3.76.playback-info.bin`
- **Size:** `621008` bytes
- **SHA-256:** `0cbbc2f141a445ae0cd33c8aabe94a0ad2a0c2627c3bbc5e0ca69f3629ca6b12`

Original firmware:

- **File:** `DC04U_3.76_firmware/DC04U_V3.76.bin`
- **SHA-256:** `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`

> **Warning:** Flashing firmware is a critical operation and can brick the device. The modified image has been verified offline (parser, tests, emulated renderer, disassembly) but has **not** been tested on hardware. Keep the original firmware available for recovery. See `FLASHING.md` inside the release ZIP for step-by-step Windows instructions.

## Repository layout

| Path | Purpose |
|---|---|
| `DC04U_3.76_firmware/` | Original V3.76 firmware, official Windows updater, and readme (unmodified) |
| `tools/dc04u_firmware.py` | Read-only `SPV@` parser, validator, and safe section extractor |
| `tools/dc04u_firmware_patch.py` | Safe offline patch/repacker with checksum updates, manifest replay, and output refusal |
| `tools/playback_info_patch.py` | Deterministic playback info screen candidate generator |
| `tests/` | `unittest` suites covering parsing, patching, manifest verification, and emulated RV32 renderer behavior |
| `analysis/` | Evidence reports: firmware image, CPU firmware, MOD blob, updater protocol, playback UI/state maps, patch details, approved v3 mockup, and evidence index |
| `openspec/` | Archived change planning/review artifacts and synced main specifications |

Key analysis reports:

- `analysis/evidence-index.md`
- `analysis/playback-ui-map.md`
- `analysis/playback-state-map.md`
- `analysis/playback-info-patch.md`
- `analysis/playback-info-screen-mockup-v3.svg` / `.png`

## Verification

Requires Python 3 and standard-library `unittest` only.

```bash
python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json
python3 -m unittest discover -s tests -v
sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe
```

Generate a candidate image into a fresh temporary directory:

```bash
python3 tools/playback_info_patch.py DC04U_3.76_firmware/DC04U_V3.76.bin --temp-root /tmp/opencode --json
```

The generator validates the source digest, requires the original zeroed cave, writes only to a fresh temporary directory, updates the CPU checksum, and emits a JSON manifest. The final reviewed candidate is deterministic and matches the release SHA-256 above.

## Safety boundary

- Original firmware/updater files are treated as read-only evidence.
- The Windows updater is not executed and no USB/HID device is accessed by this repository's tooling.
- No flashing automation is included; flashing is a manual Windows operation described by the original updater readme and the release `FLASHING.md`.
- Hardware validation, device recovery behavior, and live updater protocol details remain outside this offline change.
