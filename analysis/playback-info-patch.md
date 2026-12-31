# DC04U Playback Info Screen Patch Report

Scope: implementation report for OpenSpec change `add-playback-info-screen`
Group 4 tasks 4.1-4.3. The patch adds bit depth and active gain/L-M-H mode to
the approved v3 flat typographic playback layout using the existing display
path, keeps audio negotiation/DSP/filters/MOD/header/section layout unchanged,
and generates a validated offline candidate only in fresh temporary
directories. No original firmware or updater file was modified, no updater was
executed, no device was accessed, and no commit was made.

Files written by this task (including review-fix updates):

- `tools/playback_info_patch.py`
- `tools/dc04u_firmware_patch.py`
- `tests/test_playback_info_patch.py`
- `tests/test_dc04u_firmware_patch.py`
- `analysis/playback-ui-map.md`
- `analysis/playback-info-patch.md`
- `analysis/evidence-index.md`

## 1. Inputs, hashes, and patch summary

| Item | Value |
|---|---|
| Original firmware | `DC04U_3.76_firmware/DC04U_V3.76.bin` |
| Original SHA-256 | `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |
| Original updater SHA-256 | `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c` |
| Firmware size | 621008 bytes, unchanged |
| CPU section | file offset `0x0`, size `0x568B6`, load address `0x48000000` |
| Patch tool | `tools/playback_info_patch.py` (uses `dc04u_firmware_patch.py`) |
| Candidate output | 621008 bytes, SHA-256 `0cbbc2f141a445ae0cd33c8aabe94a0ad2a0c2627c3bbc5e0ca69f3629ca6b12` |
| Reference candidate path (fresh temp) | `/tmp/opencode/dc04u-playback-info-*/DC04U_V3.76.playback-info.bin` |
| Manifest operations | 11 requested ranges (2 entries, code cave, 8 strings) |
| Manifest changed offsets | 1060 bytes (116 `changed_ranges` entries) |
| CPU checksum field | file `0x2C..0x2F` (record offset `0x20`, field offset `0x2C`) |
| CPU checksum change | `0x021738E6` (`e6 38 17 02`) -> `0x02189028` (`28 90 18 02`) |
| Cave payload | `0x191EC..0x19688` inclusive (1181 bytes), rest of cave zero |
| Code cave bytes | `0x191EC..0x19653`, 1128 bytes = 282 standard RV32 words |
| Code SHA-256 | `4e1bb827d1f3c5f9b583562f3e025fa526f202afedc407daed59d320ccaa25cf` |

The generated manifest records every changed offset in
`patched_file_offsets`, all operations with original/replacement bytes, the
CPU checksum update, and a replayable `changed_ranges` list. The original
firmware/updater hashes are unchanged before and after generation.

## 2. Final adapted v3 layout on 160 x 80

The layout follows `analysis/playback-info-screen-mockup-v3.svg` adapted to
the actual 160x80 framebuffer and 20x20 ASCII font metrics documented in
`analysis/playback-ui-map.md` section 6:

- Display `160x80`, framebuffer row stride 320 bytes (160 pixels x 2
  bytes/pixel). Cleared with fill helper `0x480042A4(0,0,160,80,0x0821)`.
- Font selector call `0x480040D0(1)` selects the 20x20 1 bpp ASCII font:
  glyph table file `0x1AF6C`, glyph stride 61 bytes, cell 20x20, uppercase and
  digit ink rows `cell_y+3..cell_y+16`. Advance widths are read by existing
  `0x48004258` from each glyph's first byte (byte 0 of each 61-byte entry).
- `0x480040D0(2)` selects a separate compact 16x8 font2 at file `0x1A9B4`
  through helper `0x48004138` (`+12=16` width, `+13=8` height, `+14=16`
  stride), which the old `0x48005ADC`/`0x48005940` renderers called. Selector
  `0` = special glyph font0 (20x20), selector `2` = compact 16x8 font2,
  other nonzero including selector `1` = 20x20 ASCII font1 at `0x1AF6C`/
  stride 61. This patch deliberately selects selector `1` for the 20x20
  approved v3 adaptation.
- Margins `x=4` left, `x=156` right edge (usable width 152); all text uses
  native 20x20 cells with the mapped rows below.
- Horizontal dividers are 1 px flat rules: file-local renderer calls fill
  `(4,17)-(156,18)` and `(4,47)-(156,48)` with divider color `0x2943`. No
  vertical divider is drawn to avoid touching the 3 px gaps/ink rows.
- Text cell origins and visible ink rows:

| Row | cell y | ink rows | Content (x coordinates / widths) | Color (RGB565) |
|---:|---:|---|---|---|
| header | 0 | 3..16 | `PLAYBACK` new string at x=4 (w109, ends 113); filter token from existing table `0x1A624` right-aligned to x=156: `Fast` x=123 (w33), `Slow`/`NOS` x=117 (w39), `LL/F` x=122 (w34), `LL/S` x=121 (w35), `--` x=136 (w20) | muted `0x8C0E` |
| labels | 15 | 18..31 | `RATE` new at x=4 (w44); `BIT DEPTH` new at x=67 (w89, right edge 156) | muted `0x8C0E` |
| values | 30 | 33..46 | rate/DOP/DSD string from existing tables at x=4 (PCM entries w60; DOP entries w69,69,69,30; DSD entries w66 each; unsupported/out-of-range -> `--` w20); bit depth `16-BIT`/`24-BIT`/`32-BIT` right-aligned x=100 (w56) or `--` x=136 (w20) | rate warm white `0xF75B`; bit depth amber `0xFD80` |
| bottom labels | 45 | 48..61 | format `PCM` (w40) or `DSD` (w36) at x=4, or `--` (w20); `GAIN` new at x=60 (w45); `VOL` existing at `0x1A6A0` at x=120 (w36) | format pale blue `0xBEDD`; labels muted `0x8C0E` |
| bottom values | 59 | 62..75 | gain/amp `L`/`M`/`H` from RAM table `0x1004D8` at x=4, or `--` (w20); optional existing `COAX` source indicator at x=32 (w51), preserving source config+22==2; volume value right-aligned to x=156: 1 digit x=146 (w10), 2 digits x=136 (w20), `100` x=126 (w30), `--` x=136 | gain/volume warm white `0xF75B`; `COAX` pale blue `0xBEDD` |
| volume bar | y=76..79 (h=4) | bar rows 76..79 | background x=88..155 (half-open `(88,76)-(156,80)`, width 68) color `0x2103`; filled width `floor(68*value/100)` starting x=88, amber `0xFD80`; 3 one-pixel segment gaps at x=105, 122, 139 using background color `0x0821` | bar bg `0x2103`, fill amber `0xFD80` |

Palette RGB565 values used (quantized from mockup hex):

| Role | Mockup hex | Patch RGB565 |
|---|---|---|
| background | `#070605` | `0x0821` |
| muted labels | `#8a8172` | `0x8C0E` |
| warm white values | `#f3ebdd` | `0xF75B` |
| amber | `#ffb000` | `0xFD80` |
| pale blue | `#b9d9e8` | `0xBEDD` |
| dividers | `#2f281e` | `0x2943` |
| bar background | `#242018` | `0x2103` |

## 3. Field sources and selection behavior

| Field | Observed source / path | Values and behavior |
|---|---|---|
| Format | `state` base `0x114394` byte `+24` (`0x1143AC`), as mapped in `analysis/playback-state-map.md` | `1` -> `PCM` (`0x1A6A4`), `2` -> `DSD` with DOP table (`0x1A6B0`/`0x1A6BC`), `3` -> `DSD` with DSD table (`0x1A6DC`); other -> `--` |
| Sample rate | `state` byte `+25` (`0x1143AD`) index into existing tables | format `1`: table `0x1A6FC`, 10 entries, stride 8; format `2`: table `0x1A6BC`, 4 entries; format `3`: table `0x1A6DC`, 4 entries; out-of-range index or unsupported format -> `--`. Preserves observed lookup-miss index `0` display (`44100`/`DOP64`/`DSD64`) because state+25 already carries index `0` |
| Input source (preserved existing behavior) | config byte `+22` via state `+12` config pointer (`0x10D437`) | `==2` shows existing `COAX` string `0x1A660` at (32,59); value `1`/other draws nothing, as before |
| Filter | config pointer, byte `+4` | `0..4` -> existing stride-5 table `0x1A624` (`Fast`, `Slow`, `LL/F`, `LL/S`, `NOS`); `>=5` or null config -> `--` |
| Bit depth | audio-format dword `0x1143D8` (`0x1143D4+4`), gated by active format `state+24` | Only when format is `1` (PCM): exact `16` -> `16-BIT`, `24` -> `24-BIT`, `32` -> `32-BIT`; any other PCM depth value (including initial/unknown `0`) -> `--`. For format `2` (DoP), `3` (DSD), or `0`/invalid/unsupported, always `--` regardless of `0x1143D8` because format updates do not rewrite bit depth, preventing stale PCM values from appearing for non-PCM streams |
| Gain / active amp mode | config pointer, byte `+7` | index `0/1/2` -> existing RAM table `0x1004D8` = `"L\0M\0H\0\0\0"` (boot copy of file `0x54318`); index `>=3` or null config -> `--`. No combined class/amp field is invented because the state map found none |
| Volume | config pointer, byte `+14` | `0..100` formatted with existing integer helper `0x48007648` into stack buffer; displayed right-aligned at y=59 and bar filled from same value. Value `>100` or null config -> `--` with empty bar |
| Frame/theme finish | state word `+22` (`0x1143AA`) passed to color helper `0x48004088`, then `0x48004548(0)` full-screen frame call | Preserves original end-of-render frame behavior and theme color restore; state+1=100 write preserved only on extended entry |

### Placeholder behavior

Explicit placeholder string `"--"` is stored at cave file offset `0x19686`
with NUL terminator and is used for:

- unsupported format value -> rate `--` and format `--`;
- valid format but rate index out of range -> rate `--` (format remains
  `PCM`/`DSD`);
- filter index `>= 5` or missing config pointer -> filter `--`;
- active format not PCM (`0`, `2` DoP, `3` DSD, or unsupported) -> bit depth
  `--` regardless of `0x1143D8`, preventing stale values because format updates
  do not rewrite bit depth;
- PCM format but bit depth not exactly `16`, `24`, or `32` -> bit depth `--`;
- gain index not `0`, `1`, or `2` or missing config pointer -> gain `--`;
- volume missing config pointer or `> 100` -> volume `--` and empty bar;
- all placeholders right-aligned/output positions match the layout table
  above and never show stale or guessed values.

### Font and string widths observed

The 20x20 font table at file `0x1AF6C` was checked for the new strings and
existing table labels:

| String | width (px) |
|---|---:|
| `PLAYBACK` | 109 |
| `RATE` | 44 |
| `BIT DEPTH` | 89 |
| `GAIN` | 45 |
| `VOL` | 36 |
| `PCM` / `DSD` / `COAX` | 40 / 36 / 51 |
| `16-BIT` / `24-BIT` / `32-BIT` | 56 each |
| `--` | 20 |
| `Fast` / `Slow` / `LL/F` / `LL/S` / `NOS` | 33 / 39 / 34 / 35 / 39 |
| rate/DOP/DSD table entries | 60 / 69,69,69,30 / 66 each |

## 4. Exact byte and function changes

Only two 4-byte renderer entries, the zero cave, and the resulting CPU
checksum field are changed. All existing helpers and their custom/`.insn`
instruction boundaries are left byte-identical.

### 4.1 Entry redirects

| File offset | Virtual address | Original bytes | Replacement bytes | Decoded target |
|---|---|---|---:|---|
| `0x5940..0x5943` | `0x48005940` | `01 11 06 ce` | `6f 30 11 0c` | `jal x0, 0x48019200` -> shared renderer `COMMON` |
| `0x5ADC..0x5ADF` | `0x48005ADC` | `79 71 06 d6` | `6f 30 01 71` | `jal x0, 0x480191EC` -> extended stub `EXT_STUB` |

Both use standard RV32 `JAL x0` tail jumps so the caller's `ra` return is
preserved. Original caller/target checks:

- Compact renderer callers `0x5A2C` (`jal` at `0x5A40`) and `0x5A4C` timer
  (`jal` at `0x5AB4`) call `0x48005940`; redirecting `0x5A40`/`0x5AB4` exits to
  the new renderer with the existing return path.
- Extended renderer callers `0x5D8C` (`jal` at `0x5DA0`) and `0x5DAC` timer
  (`jal` at `0x5E14`) call `0x48005ADC`; redirecting reaches `EXT_STUB`.
- Theme selector `0x5558`/`0x5578` still reads config `+21` and wraps
  `0x5A2C`/`0x5A4C` (compact default) or `0x5D8C`/`0x5DAC` (extended/theme);
  these wrappers and timer paths are untouched, so both themes reach the new
  screen through the existing path. No navigation code is changed.
- No branch/call targets `0x48005942` or `0x48005ADE` (only entries), so
  replacing the two 2-byte prologue instructions with a 4-byte JAL is safe.

### 4.2 Extended entry stub and shared renderer in zero cave

Cave `0x191EB..0x19FFF` is verified all zero in the source. Payload:

| Range (file) | Virtual | Bytes | Purpose |
|---|---|---|---:|---|
| `0x191EC..0x191FF` | `0x480191EC` | 20 | `EXT_STUB`: `lui/addi` to `0x114394`, `li 0x64`, `sb 100,1(a5)` (writes `0x114395` = `state+1=100` like original extended renderer), `j COMMON` |
| `0x19200..0x19653` | `0x48019200` | 1108 | `COMMON` renderer: clear, horizontal paint mode `0x4090(0)`, font select `1`, state/config, labels/filter, divider rules, rate/format selection, PCM-gated bit depth, gain, volume, bar, colour restore and `0x4548(0)` frame |
| `0x19654..0x19688` | `0x48019654` | 53 | New strings below |

New strings (all NUL-terminated):

| Name | File offset | Bytes hex | Text |
|---|---:|---|---|
| `PLAYBACK` | `0x19654` | `504c41594241434b00` | `PLAYBACK\0` |
| `RATE` | `0x1965D` | `5241544500` | `RATE\0` |
| `BIT_DEPTH` | `0x19662` | `42495420444550544800` | `BIT DEPTH\0` |
| `GAIN` | `0x1966C` | `4741494e00` | `GAIN\0` |
| `BIT_16` | `0x19671` | `31362d42495400` | `16-BIT\0` |
| `BIT_24` | `0x19678` | `32342d42495400` | `24-BIT\0` |
| `BIT_32` | `0x1967F` | `33322d42495400` | `32-BIT\0` |
| `PLACEHOLDER` | `0x19686` | `2d2d00` | `--\0` |

All 282 cave words are standard 32-bit RV32I/M instructions (no custom
`0x7f` words, no compressed instructions, no edits to existing vendor custom
instructions); tests verify opcode words and execution in a mocked out-of-tree
simulation.

Helpers reused unchanged at their entry points:

`0x480042A4` fill rectangle, `0x48004088` color, `0x48004090` paint/rotation
state, `0x480040D0` font select, `0x48004C54` draw text,
`0x48004258` string width, `0x48007648` integer formatter,
`0x48004548` frame/rect helper.

### 4.3 Header, audio, MOD, and checksum preservation

- `SPV@` header and section layout fields unchanged; original CPU metadata
  fields, build date/time, and `MOD`/`PBK`/`EXT` content/checksums unchanged
  (MOD file `0x80000..0x979D0` byte-identical).
- CPU audio negotiation/DSP/filter code outside changed offsets is
  byte-identical; no audio negotiation/DSP/MOD/header/section changes were
  made.
- Only generated checksum field change is CPU checksum at `0x2C..0x2F`
  (`0x021738E6` -> `0x02189028`), automatically computed by
  `dc04u_firmware_patch.py` from the CPU byte sum excluding the checksum
  field. `MOD` checksum stays `0x00ACFC34`.

## 5. Manifest and output provenance

Generated by `python3 tools/playback_info_patch.py ... --temp-root
/tmp/opencode --json`:

- Source SHA-256: `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`
- Output SHA-256: `0cbbc2f141a445ae0cd33c8aabe94a0ad2a0c2627c3bbc5e0ca69f3629ca6b12`
- Output size: 621008 bytes
- Requested operations (11): entry compact 4 bytes, entry extended 4 bytes,
  cave code `0x191EC` 1128 bytes, and 8 cave strings (`0x19654` 9,
  `0x1965D` 5, `0x19662` 10, `0x1966C` 5, `0x19671` 7, `0x19678` 7,
  `0x1967F` 7, `0x19686` 3 bytes).
- Manifest replay/verification: `matches_manifest: true`, `parser_valid:
  true`, `output_file_matches: true`; every changed byte lies in a recorded
  operation range or the CPU checksum field `0x2C..0x2F`. The manifest
  records 11 operations, 116 changed ranges, and 1060 changed offsets.
- Verification now requires the documented manifest fields to be present and
  internally consistent: non-empty `operations` (each original/replacement
  range checked against source and replayed bytes), exact
  `patched_file_offsets`, validated `checksum_updates` (including recomputed
  section checksums), and all `validation` flags true. `apply_patch` also
  accepts `expected_source_sha256`; `generate_candidate` passes the validated
  original digest so a changed second read is refused. Temp output names must
  be plain basenames, and temp-directory creation OSErrors become clean
  `PatchError`/CLI JSON errors.

The exact output digest is deterministic for the original image and patch
spec (verified twice in tests; different fresh temp directory each run).

## 6. Observed / inferred / unknown evidence

### Observed (direct bytes, instructions, or tables)

- Original firmware/updater SHA-256 before and after; CPU section load base
  `0x48000000`, size `0x568B6`.
- Zero cave `0x191EB..0x19FFF` (3605 zero bytes; source check all zero).
- Entry bytes `0x5940` `01 11 06 ce` and `0x5ADC` `79 71 06 d6`; callers
  `0x5A40`/`0x5AB4` target `0x48005940`, `0x5DA0`/`0x5E14` target
  `0x48005ADC`; theme wrappers `0x5558`/`0x5578` and timer paths unchanged.
- Font helper `0x480040D0`: selector `0` -> font0 special 20x20 at
  `0x1EACC`; selector `2` -> compact 16x8 font2 at `0x1A9B4` via `0x48004138`
  (`+12=16` width, `+13=8` height, `+14=16` stride); other nonzero including
  selector `1` -> 20x20 ASCII at `0x1AF6C` stride 61 (`0x40DE` loads 20,
  `0x40F8..0x4104` computes 61). Old renderers' `li a0,2` selects compact
  font2; new layout selects `1`.
- Font1 advance widths for all new/existing displayed strings and string
  offsets listed above.
- State/config addresses: state `0x114394` config pointer at `+12`
  (`0x1143A0`), format `+24` (`0x1143AC`), rate index `+25` (`0x1143AD`),
  config `0x10D437`, bit depth dword `0x1143D8` (`0x1143D4+4`), filter
  config+4, gain config+7, volume config+14, source config+22, gain RAM
  table `0x1004D8` copied from file `0x54318`.
- Existing tables/strings unchanged: filter `0x1A624`, rate tables
  `0x1A6FC`/`0x1A6BC`/`0x1A6DC`, `VOL`/`PCM`/`DSD`/`COAX`,
  `0x1A660`.
- Helper entry points `0x42A4`, `0x4088`, `0x4090`, `0x40D0`, `0x4C54`,
  `0x4258`, `0x7648`, `0x4548` bytes untouched; 4-byte custom instruction
  boundaries outside the two entry offsets untouched.
- Manifest validation: original hash, output hash, parser valid, header/
  section layout/build metadata preserved, unrelated bytes outside recorded
  ranges preserved.

### Inferred

- RGB565 palette values and flat near-black background `0x0821` approximate
  the approved v3 SVG hex colors on the 16-bit color path.
- Fill rectangle helper `0x480042A4` treats bounds as half-open upper x/y
  (`(0,0,160,80)` clears full screen; `(4,17)-(156,18)` is a 1 px rule), based
  on calls and loop writes.
- `0x4088` sets draw color and `0x4090` sets horizontal/rotation paint state
  from existing call placement.
- The `0x4548(0)` final frame call in both old renderers preserves theme
  frame behavior; we preserve that call and restore color from state+22.
- Placing optional `COAX` at (32,59) preserves both format label and source
  indicator without colliding with gain L/M/H at x=4 or volume right-aligned
  at x>=126.

### Unknown / limits

- Exact semantics of every vendor 4-byte custom encoding remain unknown; the
  patch never touches or encodes them, only calls verified helper entries.
- Bit-depth initial value before the first UAC writer remains unknown; the
  patch displays `--` unless the active format is PCM and the value is exactly
  16, 24, or 32. Non-PCM formats always show `--` even if `0x1143D8` retains a
  stale PCM bit depth because format updates do not rewrite that field.
- Parent-directory TOCTOU remains a documented hardening limitation: temp
  output names are restricted to plain basenames, files are created with
  exclusive-new semantics in a fresh `mkdtemp` directory, and source bytes are
  SHA-256 checked, but a hostile process able to replace the caller-selected
  temp-root/parent directory path between validation and use is not defended
  against (fixing that portably would require OS-specific directory-handle
  operations). Existing/symlink/path races are refused best-effort with
  standard-library calls and no new dependencies.
- Sample-rate lookup misses still fall back to index 0 in existing code; the
  renderer cannot distinguish a true 44100/DoP64/DSD64 from a miss.
- No combined amp/class field exists; display shows observed L/M/H gain
  values and `--` for out-of-range/absent state rather than inventing a class.
- Hardware panel orientation, pixel byte order, real clip rectangles, and
  runtime display appearance are not observed; hardware flashing/validation
  is out of scope and was not performed.
- Static tests and a tiny RV32 simulator with mocked helper semantics verify
  branch/layout behavior but not actual device pixels, custom helper effects,
  or updater/device acceptance.
- Runtime custom helper semantics in the released image (for example
  `0x42A4` internals and `0x4548` frame behavior) are inferred from call
  placement/disassembly, not runtime-observed.

## 7. Verification commands and results

All offline; no original file modified; temporary outputs only under fresh
temp directories.

1. `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`
   - Result: `Ran 36 tests ... OK` (16 parser tests, 8 patch-tool tests, 12
     playback patch tests). Tests cover deterministic patch generation, entry
     JAL targets, exact cave code SHA-256 and opcode set, string bytes/offsets,
     PCM-gated bit depth and placeholders/bounds via mocked RV32 execution,
     manifest replay/field validation, source-SHA refusal, temp-name and
     temp-root error handling, preserved header/MOD/audio bytes, and unchanged
     original/updater hashes.
2. `python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json`
   - Result: `valid: true`, `errors: []`; CPU `0x568B6` stored `0x021738E6`;
     MOD `0x179D0` stored `0x00ACFC34`; header/build metadata unchanged.
3. `PYTHONDONTWRITEBYTECODE=1 python3 tools/playback_info_patch.py
   DC04U_3.76_firmware/DC04U_V3.76.bin --temp-root <fresh-temp> --json`
   - Result: fresh temp output
     `.../dc04u-playback-info-*/DC04U_V3.76.playback-info.bin`,
     SHA-256 `0cbbc2f141a445ae0cd33c8aabe94a0ad2a0c2627c3bbc5e0ca69f3629ca6b12`,
     `matches_manifest: true`, `parser_valid: true`, 11 operations,
     116 changed ranges, 1060 changed offsets, cave payload length 1181.
4. `PYTHONDONTWRITEBYTECODE=1 python3 tools/dc04u_firmware_patch.py
   DC04U_3.76_firmware/DC04U_V3.76.bin --verify-manifest <manifest>
   --output <candidate> --json`
   - Result: `ok: true`, `matches_manifest: true`, `parser_valid: true`,
     `output_file_matches: true`; source/output digests match manifest.
5. `sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin
   DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe`
   - Result: firmware `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`,
     updater `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c`
     (unchanged).
6. Static generated-code review: candidate CPU cave bytes (`0x191EC` length
   1128) disassembled with clang RV32 ELF wrapper
   (`clang --target=riscv32 -march=rv32imac` then
   `objdump -D -j .text --adjust-vma=0x480191ec`); all 282 words decode as
   standard RV32I/M (`{0x03,0x13,0x33,0x37,0x23,0x63,0x67,0x6F}` low-7 opcode
   set), no `.insn` or compressed words; tests assert the same opcode set.
