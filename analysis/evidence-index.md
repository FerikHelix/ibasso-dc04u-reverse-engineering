# DC04U v3.76 Reverse-Engineering Evidence Index

## Scope and safety boundary

This index links the static-analysis artifacts produced for the DC04U v3.76
firmware and Windows updater. All work was offline and read-only:

- No file under `DC04U_3.76_firmware/` was modified.
- The Windows updater and its extracted payloads were never executed.
- No USB/HID device was opened, no hardware was accessed, and nothing was
  flashed.
- Runtime firmware behavior and live protocol traffic remain unknown.

Original-artifact digests checked at integration:

| Artifact | SHA-256 |
|---|---|
| `DC04U_3.76_firmware/DC04U_V3.76.bin` | `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |
| `DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe` | `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c` |

## Artifact map

| Artifact | Purpose |
|---|---|
| `tools/dc04u_firmware.py` | Read-only Python 3 standard-library parser, validator, and safe section extractor for the `SPV@` container. |
| `tests/test_dc04u_firmware.py` | Deterministic `unittest` suite covering valid parsing, malformed headers, bounds/checksum failures, metadata-pointer failures, and extraction safety. |
| `analysis/firmware-image.md` | Header field/offset table, section table, checksum convention and results, build metadata, extraction digest behavior, and unknown offset-0 field. |
| `analysis/cpu-firmware.md` | RISC-V architecture, entry path, memory/code/data map, observed configuration strings, plaintext/encryption status, and evidence ledger. |
| `analysis/mod-blob.md` | MOD entropy, Binwalk, strings, architecture-candidate results, unclassified-data decision, unknowns, and next static probes. |
| `analysis/updater-protocol.md` | SFX/7z package inventory, `.NET` and native HID analysis, command/message surface, encryption form, safety boundary, and open protocol unknowns. |
| `tools/dc04u_firmware_patch.py` | Safe offline patch/repacker with checksum updates, validation, manifest generation, and replay/verification. |
| `tests/test_dc04u_firmware_patch.py` | Tests for safe patching, output refusal, checksum propagation, bounds validation, and manifest replay. |
| `analysis/playback-ui-map.md` | Playback/status renderer map, 160x80 display geometry, font metrics, helper paths, custom instruction inventory, zero-space map, and adapted v3 coordinates. |
| `analysis/playback-state-map.md` | Playback state/config fields, format/sample-rate flow, bit-depth storage, gain/amp paths, and placeholders/unknowns. |
| `tools/playback_info_patch.py` | Deterministic playback-info screen patch generator using the existing display helpers and zero cave. |
| `tests/test_playback_info_patch.py` | Patch structure, static code/string checks, RV32-emulated layout/placeholder behavior, preservation, and manifest replay tests. |
| `analysis/playback-info-patch.md` | Final adapted v3 layout, exact entry/cave/string changes, field sources, placeholder behavior, evidence, and limits. |
| `analysis/playback-info-screen-mockup-v3.svg` / `.png` | Approved flat typographic playback-info UI visual target. |
| `analysis/evidence-index.md` | This integration index of confirmed findings and open questions. |

## Confirmed findings

### Firmware container and parser

- The firmware is `621008` bytes (`0x979D0`) with SHA-256
  `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`.
- The header has magic `SPV@` at offset `4`, user flag `AMAO` at offset `12`,
  metadata address `0x48001000` at offset `8`, metadata size `0x19000` at
  offset `16`, build-date pointer `0x4802CDF4`, build-time pointer `0x4802CE00`,
  and four 16-byte section records starting at offset `32`.
- Build metadata pointers resolve to `Dec 16 2026` and `14:18:02`.
- Sections: `CPU` at file offset `0x0`, load `0x48000000`, size `0x568B6`,
  checksum `0x021738E6`; `MOD` at file offset `0x80000`, load `0x48080000`,
  size `0x179D0`, checksum `0x00ACFC34`; `PBK` and `EXT` are zero-length.
- Both stored checksums match byte-sum validation; the CPU sum excludes its own
  checksum field at image offsets `44..47`.
- The first header word at offset `0` is `0x0A40006F` and remains unknown.
- Evidence: `analysis/firmware-image.md`, parser JSON output, and
  `python3 -m unittest discover -s tests -v`.

### CPU / RISC-V image

- The CPU section is `354486` bytes (`0x568B6`) at file offset `0`, load
  address `0x48000000`, SHA-256
  `c822422e024e26f32431b7301753c5fa41b13860bb10043f5e8f4d1ce8cb5119`.
- Direct disassembly at virtual address `0x48001000` decodes coherent RISC-V
  32-bit little-endian instructions with compressed-instruction support and
  CSR operations, supported by REA architecture-candidate evidence.
- The startup path at `0x48000000` leads to `0x48001000`; the region map
  distinguishes the header/table, preamble stub, zero fill, the
  `0x1000..0x1A000` code window, and post-window data/strings.
- Observed UTF-16LE configuration/audio/message strings include `Settings`,
  `Filter`, `Balance`, `Rotation`, `Volume`, `Backlight`, `Language`,
  `Version`, `UAC2 HiFi`, and
  `Settings have been updated, please reconnect.` with recorded offsets. Their
  runtime meaning remains unknown.
- The released code region is plaintext RISC-V and disassembles directly despite
  container encryption metadata. The updater contains a separate user-keyed
  32-byte-block encryption form; no key was required or recovered for the
  released image.
- Evidence: `analysis/cpu-firmware.md` and REA evidence IDs recorded there,
  including `ev_0d927bbafdc6741a26d2788dc752e1d2fbf3f0ac8187cbef7c61a67953749f19`,
  `ev_4459d6211032d36f912b396fc203a4c4fa3f9e51ecf9a18bf10bbc9bdf8090bb`,
  `ev_70ff8675b9439097211daef5a1b9e8e8acec459746b8ce6df70a0c3987664b52`, and
  `ev_914c93ea54c915cd9f1cb8eab6c6d164df71bbb977a1ea4207289b54eed2607e`.

### MOD blob

- The `MOD` section is at file offset `0x80000`, size `96720` (`0x179D0`), load
  address `0x48080000`, SHA-256
  `c704d1f01c10088c9b5430eaca075f090dcdee6d13055ccf28d7dad26b2be86c`; its
  byte-sum checksum `0x00ACFC34` matches.
- Whole-file entropy is `7.1692` bits/byte with three high-entropy runs at
  relative offsets/sizes `(32768, 20480)`, `(57344, 12288)`, and
  `(86016, 8192)`.
- Binwalk 3.1.0 recognizes zero regions; architecture candidates are unknown
  with no candidates and no common executable/archive headers.
- The only printed string is `20251212` at relative offset `200` (`0xC8`).
- MOD remains unclassified data, not code or a recognized archive, pending
  executable/format evidence.
- Evidence: `analysis/mod-blob.md` and REA evidence IDs
  `ev_b890cbd4ebb9697278a1f065f22dedc56bfab019a765fa839557d433229b4d17`,
  `ev_3eec35546827193f26a06cf261a9b03066349ba4590cb474acbb3884998c7daa`,
  `ev_e70cd0ed1d66e3d207a02853638e1fc44352db5d67827a34621f85bc397cbd9c`, and
  `ev_f32637c4bc8064bd0172a138a8c6381fce3181a4ab05f80a63f90f820b593180`.

### Updater and HID protocol surface

- The updater is a PE32 x86 7-Zip SFX package with overlay at `393728`, 7z
  archive at `394094`, 124 files, method `LZMA2/LZMA/BCJ2`, and total unpacked
  size `31,648,354` bytes.
- Managed payload `odt_usb_earphone.exe` has SHA-256
  `f690cae151e6bdf074367c92fe47cb5da1b93a205b1bc1b605eecda0d88dd6df`,
  targets `.NET Framework 4.6.1`, namespace `spv40_odt`, and contains 46 types,
  221 methods, 395 user strings, 34 P/Invoke declarations, and 6 resources.
- Native `odt_hid.dll` has SHA-256
  `7b3a711b4203a0c1c21133ccc2f765e6781cf8bf9db3a692787c3fd6d664e6b5`
  with 15 `spv40_*` exports covering USB device management and HID/control
  transfers.
- Static declarations describe `odt_cmd_*` operations, `msg_head_type` /
  `msg_body_type` fields, CRC helpers, flash/RAM/jump/reboot command names, and
  a `do_encrypt` transform on 32-byte blocks using a caller-supplied hex key.
- Evidence: `analysis/updater-protocol.md` and REA evidence IDs recorded there,
  including `ev_a31948d590f1e531114da794f239472dfab0c725d656807848da7e54d6d8ee9c`,
  `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db`,
  `ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9`,
  `ev_4a6eff461087a0982d144e0217aaa2028da2bcde662830046aaeeace4641b4f9`,
  `ev_c75dd24fce980b3a0b627ba72fcb74ff33967f2f3632e6713fd27f8ee9db2519`,
  `ev_9c324c5df7ddfbe689845ab113e59aa4be51c9090fc7fd88d4073b970dac0c86`.

### Playback info screen mapping and patch

- The display is `160x80` with a `320`-byte row stride (inferred RGB565 16-bit pixels). The existing playback/status renderers are at `0x48005940` (compact) and `0x48005ADC` (extended), with wrappers/timer paths selecting them by theme/config state. Font selector `0x480040D0` has three paths: `0` selects 20x20 font0 at `0x1EACC`/stride 401, `2` selects compact 16x8 font2 at `0x1A9B4`/stride 16 via helper `0x48004138` (the old renderers' `li a0,2` selection), and other nonzero (`1`) selects 20x20 ASCII font1 at `0x1AF6C`/stride 61 (used by the patch's adapted layout).
- Existing playback data sources: state base `0x114394`, config pointer at state `+12` to `0x10D437`, volume `config+14`, gain `config+7` (`0/1/2` -> `L/M/H` via RAM `0x1004D8`), filter `config+4`, format `state+24` (`1 PCM`, `2 DoP`, `3 DSD`), rate index `state+25`, source `config+22`, and bit depth dword at `0x1143D8` with observed `16/24/32` writes.
- Bit depth display is gated by active format: `16-BIT`/`24-BIT`/`32-BIT` appears only when `state+24 == 1` (PCM) and `0x1143D8` is exactly 16/24/32; format `2` (DoP), `3` (DSD), and `0`/invalid/unsupported always show `--` regardless of `0x1143D8` because format updates do not rewrite bit depth.
- No combined amp/class mode field exists; the patch displays the observed gain selection (`L/M/H`) and uses explicit `--` placeholders for missing/unavailable values (`--` also covers unsupported format/rate/filter/depth/volume states and non-PCM bit depth).
- The approved v3 flat typographic layout is implemented offline by redirecting both playback renderer entries to a shared standard-RV32I/M renderer in the verified zero cave `0x191EC..0x19653` (1128 bytes, 282 words), plus new strings at `0x19654..0x19688` (cave payload `0x191EC..0x19688`, 1181 bytes). All existing helpers, custom 4-byte instructions, audio/DSP code, header, section layout, and MOD remain byte-identical.
- Candidate generation uses `dc04u_firmware_patch.py`: 11 explicit operations + CPU checksum update (`0x021738E6` -> `0x02189028`), output size `621008`, 116 changed ranges / 1060 changed offsets, output SHA-256 `0cbbc2f141a445ae0cd33c8aabe94a0ad2a0c2627c3bbc5e0ca69f3629ca6b12`, parser valid, manifest replay matching. Manifest verification requires complete `operations`, exact `patched_file_offsets`, validated `checksum_updates`, and true `validation` flags; candidate generation checks expected source SHA-256 on read and restricts temp output names to plain basenames. No original firmware/updater bytes were modified and no hardware action was performed.
- Evidence: `analysis/playback-ui-map.md`, `analysis/playback-state-map.md`, `analysis/playback-info-patch.md`, `tools/playback_info_patch.py`, and `python3 -m unittest discover -s tests -v` (36 tests OK).

## Open questions

| Area | Open question | Next static probe | Source |
|---|---|---|---|
| Container | Meaning/authority of offset-0 value `0x0A40006F` | Preserve as unknown; compare against documented images/tooling if available | `analysis/firmware-image.md`, `analysis/cpu-firmware.md` |
| CPU | Runtime meaning and callers of observed configuration strings | Cross-reference string addresses in a full static disassembly/call graph | `analysis/cpu-firmware.md` |
| CPU | Full function boundaries and SoC MMIO semantics | Annotated RISC-V disassembly plus SoC datasheet mapping | `analysis/cpu-firmware.md` |
| CPU / updater | Exact role of header metadata and updater `do_encrypt` cipher identity | Static IL/algorithm comparison and cross-version comparison; no execution or hardware access | `analysis/cpu-firmware.md`, `analysis/updater-protocol.md` |
| MOD | Container format, leading-table semantics, `20251212` meaning, and cause of entropy runs | Parse candidate offsets, finer entropy/byte statistics, alignment-aware instruction census | `analysis/mod-blob.md` |
| MOD | Whether CPU or updater consumes the MOD load range | Static cross-reference searches for `0x48080000..0x480979CF` and related offsets | `analysis/mod-blob.md` |
| Updater | Exact wire framing, numeric command values, CRC coverage, ACK/status codes, and key handling | Inspect CIL of `odt_transmit`, `odt_cmd_*`, `crc32`, and message structs; disassemble native exports | `analysis/updater-protocol.md` |
| Updater | VID/PID, report lengths, endpoints, and interface selection | Static inspection of `DeviceManagement`, `Hid`, `spv40_hid`, and native export call graph | `analysis/updater-protocol.md` |
| Playback UI | Runtime semantics of vendor custom display helpers (`0x480042A4`, `0x48004088`, `0x48004090`, `0x48004548`) and real clip/color behavior | Static helper semantics proof or separately approved hardware validation | `analysis/playback-ui-map.md`, `analysis/playback-info-patch.md` |
| Playback state | Initial bit-depth value before first UAC write; exact UAC request IDs mapping to 16/24/32 selectors | Trace startup/BSS and UAC request routing statically; no guessing | `analysis/playback-state-map.md` |
| Playback state | No combined amp/class field; DAC analog PS and AMP voltage exist separately | Confirm whether any amp-mode label/derivation exists; else keep gain `L/M/H` and placeholders | `analysis/playback-state-map.md`, `analysis/playback-info-patch.md` |
| Playback state | Sample-rate lookup miss falls back to table index 0 (`44100`/`DOP64`/`DSD64`) | Add validity check only in a future patch if confirmed safe | `analysis/playback-state-map.md`, `analysis/playback-info-patch.md` |
| Device | Live packet sequencing, acknowledgements, timing, and hardware behavior | Requires separate explicit user approval before any live capture or hardware work | `analysis/updater-protocol.md` |
| Device | On-device rendering, color order/orientation, updater/device acceptance of modified image, and recovery path | Separate explicitly approved hardware validation/backup plan; not part of this offline change | `analysis/playback-info-patch.md` |

## Verification

Integration checks run from the repository root:

- `python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json`
- `python3 -m unittest discover -s tests -v`
- `python3 tools/playback_info_patch.py DC04U_3.76_firmware/DC04U_V3.76.bin --temp-root /tmp/opencode --json`
- `sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe`

All referenced analysis, tool, and test files exist in this workspace. See the
individual reports for detailed commands, offsets, and evidence IDs.
