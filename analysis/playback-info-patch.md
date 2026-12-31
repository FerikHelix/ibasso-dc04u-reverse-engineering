# DC04U Playback Info Screen Patch Report

Scope: implementation report for OpenSpec change
`compact-playback-ui-volume-stay` (building on the archived
`linux-flasher-and-playback-ui-fix` work). The v5 patch presents playback
fields in a compact single-font layout on the 160x80 display using the
firmware's existing compact font selector 2 (table `0x1A9B4`), shows the
format (`PCM`/`DSD`/`--`) at the left margin with the filter right-aligned
(no `AUDIO`/`COAX` token), and keeps the playback-info screen visible with
updated volume value/bar on volume up/down while preserving the original
volume OSD on other screens. Sample rate, bit depth, filter, gain, volume,
placeholders, navigation, and audio/header/MOD content are preserved. It
generates a validated offline candidate only in fresh temporary directories.
No original firmware or updater file was modified, no updater was executed,
no device was accessed, and no commit was made.

Files written by this change:

- `tools/playback_info_patch.py`
- `tests/test_playback_info_patch.py`
- `analysis/playback-ui-map.md`
- `analysis/playback-info-patch.md`
- `analysis/evidence-index.md`
- `analysis/playback-info-screen-mockup-v5.svg`
- `analysis/playback-info-screen-mockup-v5.png`
- `README.md`

`DC04U_3.76_firmware/` remains untouched.

## 1. Inputs, hashes, and patch summary

| Item | Value |
|---|---|
| Original firmware | `DC04U_3.76_firmware/DC04U_V3.76.bin` |
| Original SHA-256 | `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |
| Original updater SHA-256 | `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c` |
| Firmware size | 621008 bytes, unchanged |
| CPU section | file offset `0x0`, size `0x568B6`, load address `0x48000000` |
| Patch tool | `tools/playback_info_patch.py` (uses `dc04u_firmware_patch.py`) |
| Candidate output | 621008 bytes, SHA-256 `9a383827f02a7a648435e70bbbc9e342939a67fa87067361ffe1cd709a989417` |
| Reference candidate path (fresh temp) | `/tmp/opencode/dc04u-playback-info-9bncv_5z/DC04U_V3.76.playback-info.bin` |
| Manifest path (fresh temp) | `/tmp/opencode/dc04u-playback-info-9bncv_5z/DC04U_V3.76.playback-info.manifest.json` |
| Manifest operations | 14 requested ranges (2 entries, code cave, 7 strings, 4 volume call sites) |
| Manifest changed ranges | 128 entries |
| Manifest changed offsets | 1135 bytes in `patched_file_offsets` |
| CPU checksum field | file `0x2C..0x2F` (record offset `0x20`, field offset `0x2C`) |
| CPU checksum change | `0x021738E6` (`e6 38 17 02`) -> `0x0218A2FD` (`fd a2 18 02`) |
| Cave payload | `0x191EC..0x196CF` inclusive (1252 bytes), rest of cave zero |
| Code cave bytes | `0x191EC..0x196A3` inclusive, 1208 bytes = 302 standard RV32 words |
| Code SHA-256 | `e6d68f44ac6a98f6486124eb6421eacac9f2781604a7b6c2fda33be2ea83e4c6` |
| Cave strings | `0x196A4..0x196CF` inclusive, 44 bytes (7 NUL-terminated strings) |
| Mockup | `analysis/playback-info-screen-mockup-v5.svg` / `.png` (960x480) |

The generated manifest records every changed offset in
`patched_file_offsets`, all operations with original/replacement bytes, the
CPU checksum update, and a replayable `changed_ranges` list. The original
firmware/updater hashes are unchanged before and after generation.

## 2. Final compact-font v5 layout on 160 x 80

The layout follows `analysis/playback-info-screen-mockup-v5.svg` and the
compact font2 metrics documented in `analysis/playback-ui-map.md` section 7:

- Display `160x80`, framebuffer row stride 320 bytes (160 pixels x 2
  bytes/pixel). Cleared with fill helper `0x480042A4(0,0,160,80,0x0821)`.
- Font selector call `0x480040D0(2)` selects compact font2 at file `0x1A9B4`
  through helper `0x48004138` (`+12=16` cell height, `+13=8` cell width,
  `+14=16` glyph stride). Static verification: table has 91 glyphs ASCII
  32..122 (`0x1A9B4 + 91*16 = 0x1AF64`, next `FONT` header); `char_width`
  selector-2 branch at `0x41BC` returns constant `8` for every character
  including space; `string_width` therefore gives `8 * len(text)` with no
  extra tracking.
- Glyph bitmap decode: 16 raw bytes per glyph form two 8x8 column-major
  planes; pixel column `x` (0..7) uses bit `y` of byte `x` for rows `y=0..7`
  and bit `y-8` of byte `x+8` for rows `y=8..15`. Used layout glyphs have ink
  in rows `3..11`, except `/` in `LL/F`/`LL/S` which adds row `12`; space has
  no ink. Cell height is 16 so a cell at row `y` shows the typical ink at
  `y+3..y+11` (slash through `y+12`).
- Margins `x=4` left, `x=156` right edge (usable width 152).
- Horizontal rules are 1 px flat fills: `(4,17)-(156,18)` and
  `(4,50)-(156,51)` with divider color `0x2943`. No vertical rules are drawn.
- Text cell origins, ink bands, coordinates, and colors:

| Row | cell y | ink rows | Content (x coordinates / widths) | Color (RGB565) |
|---:|---:|---|---|---|
| header | 1 | 4..12 (slash 13) | format `PCM`/`DSD` (w24) or `--` (w16) at x=4; filter from existing table right-aligned to x=156: `Fast`/`Slow`/`LL/F`/`LL/S` (w32) x=124, `NOS` (w24) x=132, `--` (w16) x=140 | format pale blue `0xBEDD`; filter muted `0x8C0E` |
| 1 | 19 | 22..30 | `RATE` new string at x=4 (w32); `BIT DEPTH` new string at x=84 (w72) right-aligned to x=156 | muted `0x8C0E` |
| 2 | 33 | 36..44 | rate/DOP/DSD string from existing tables at x=4 (PCM w56 or 48; DOP w56/48; DSD w56/48; unsupported/out-of-range -> `--` w16); bit depth `16-BIT`/`24-BIT`/`32-BIT` right-aligned x=108 (w48) or `--` x=140 (w16) | rate warm white `0xF75B`; bit depth amber `0xFD80` |
| 3 | 52 | 55..63 | `GAIN` new string at x=4 (w32); gain value `L`/`M`/`H` from RAM table `0x1004D8` at x=44 (w8) or `--` (w16); `VOL` existing `0x1A6A0` at x=84 (w24); volume value right-aligned to x=156: 1 digit x=148 (w8), 2 digits/`--` x=140 (w16), `100` x=132 (w24) | labels muted `0x8C0E`; gain/volume warm white `0xF75B` |
| bar | rows 69..73 (h=5) | x=84..155 | background half-open `(84,69)-(156,74)`, width 72, color `0x2103`; filled width `floor(72*value/100)` starting x=84, amber `0xFD80`; 1 px segment cuts at x=102, 120, 138 using background color `0x0821` | bar bg `0x2103`, fill amber `0xFD80` |

Worst-case row width checks (verified from fixed 8 px advance and in tests):

- Header: format max end `4+24=28`; filter min start `156-32=124` (96 px gap);
  all filter labels end at x=156. No `AUDIO`/`COAX` text is drawn.
- Row 1: `RATE` ends 36, `BIT DEPTH` starts 84 (48 px gap), ends 156.
- Row 2: rate max end `4+56=60`, bit depth min start 108 (48 px gap); bit
  depth/placeholder all end at 156.
- Row 3: `GAIN` ends 36, gain value starts 44 (8 px gap); gain value max end
  52 (placeholder ends 60), `VOL` starts 84 (24+ px gap); `VOL` ends 108,
  volume min start `156-24=132` (24 px gap); all volume values end 156.
- Vertical: row ink bands `4..13`, `22..30`, `36..44`, `55..63` never
  overlap; rules at y=17 and y=50 fall in blank gaps; bar top y=69 leaves
  5 blank rows (64..68) after row 3 ink and 6 px bottom margin (rows 74..79).
- All text/bars fit within `x=0..159`, `y=0..79`.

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

The v5 mockup uses the flat near-black background, warm-white/amber/pale-blue
values, muted labels, divider rules, and 5 px segmented bar with no
glow/gradients/rounded cards/icons. It is rendered from the raw font2 glyph
bitmap bytes and shows the representative state `PCM` / `Fast`, `48000` /
`32-BIT`, `GAIN L` / `VOL 43` with a 30 px amber bar fill
(`floor(72*43/100)=30`) and segment cuts at 102/120/138.

## 3. Field sources and selection behavior

| Field | Observed source / path | Values and behavior |
|---|---|---|
| Format | `state` base `0x114394` byte `+24` (`0x1143AC`), as mapped in `analysis/playback-state-map.md` | `1` -> `PCM` (`0x1A6A4`), `2` -> `DSD` with DOP table (`0x1A6B0`/`0x1A6BC`), `3` -> `DSD` with DSD table (`0x1A6DC`); other -> `--`. Drawn pale blue at header `(4,1)` |
| Sample rate | `state` byte `+25` (`0x1143AD`) index into existing tables | format `1`: table `0x1A6FC`, 10 entries, stride 8; format `2`: table `0x1A6BC`, 4 entries; format `3`: table `0x1A6DC`, 4 entries; out-of-range index or unsupported format -> `--`. Drawn warm white at row 2 `(4,33)`. Preserves observed lookup-miss index `0` display (`44100`/`DOP64`/`DSD64`) because state+25 already carries index `0` |
| Input source | config byte `+22` via state `+12` config pointer (`0x10D437`) | Not displayed in v5 (approved removal of `AUDIO`/`COAX` token); source value and config layout are untouched |
| Filter | config pointer, byte `+4` | `0..4` -> existing stride-5 table `0x1A624` (`Fast`, `Slow`, `LL/F`, `LL/S`, `NOS`) right-aligned to x=156 at header row 1; `>=5` or null config -> `--` at x=140 |
| Bit depth | audio-format dword `0x1143D8` (`0x1143D4+4`), gated by active format `state+24` | Only when format is `1` (PCM): exact `16` -> `16-BIT`, `24` -> `24-BIT`, `32` -> `32-BIT`; any other PCM depth value (including initial/unknown `0`) -> `--`. For format `2` (DoP), `3` (DSD), or `0`/invalid/unsupported, always `--` regardless of `0x1143D8` because format updates do not rewrite bit depth. Right-aligned at x=156, row 2 y=33, amber |
| Gain / active amp mode | config pointer, byte `+7` | index `0/1/2` -> existing RAM table `0x1004D8` = `"L\0M\0H\0\0\0"` (boot copy of file `0x54318`); index `>=3` or null config -> `--`. No combined class/amp field is invented because the state map found none. Drawn at row 3 `(44,52)` warm white |
| Volume | config pointer, byte `+14` | `0..100` formatted with existing integer helper `0x48007648` into stack buffer; displayed right-aligned at row 3 y=52 (x=148/140/132 for 1/2/3 digits) and bar filled from same value. Value `>100` or null config -> `--` at x=140 with empty bar |
| Frame/theme finish | state word `+22` (`0x1143AA`) passed to color helper `0x48004088`, then `0x48004548(0)` full-screen frame call | Preserves original end-of-render frame behavior and theme color restore; state+1=100 write preserved only on extended entry |

### Placeholder behavior

Explicit placeholder string `"--"` is stored at cave file offset `0x196CD`
with NUL terminator and is used for:

- unsupported format value -> rate `--` at `(4,33)` and format `--` at
  `(4,1)`;
- valid format but rate index out of range -> rate `--` at `(4,33)` (format
  remains `PCM`/`DSD`);
- filter index `>= 5` or missing config pointer -> filter `--` at `(140,1)`;
- active format not PCM (`0`, `2` DoP, `3` DSD, or unsupported) -> bit depth
  `--` at `(140,33)` regardless of `0x1143D8`, preventing stale values because
  format updates do not rewrite bit depth;
- PCM format but bit depth not exactly `16`, `24`, or `32` -> bit depth `--`
  at `(140,33)`;
- gain index not `0`, `1`, or `2` or missing config pointer -> gain `--` at
  `(44,52)`;
- volume missing config pointer or `> 100` -> volume `--` at `(140,52)` and
  empty bar;
- all placeholders fit the right-aligned/row positions in the layout table
  above and never show stale or guessed values.

### Font and string widths observed and verified

The compact font2 table at file `0x1A9B4` has 91 glyphs (ASCII 32..122,
stride 16 bytes, fixed 8 px advance, 8 px wide x 16-row cell) and was decoded
and checked for every possible displayed string/value:

| String(s) | width (px) | Verification |
|---|---:|---|
| `PCM` / `DSD` | 24 each | existing `0x1A6A4` / `0x1A6B0`; ink rows 3..11 |
| `--` | 16 | cave string; `-` ink row 7 only |
| `RATE` / `BIT DEPTH` / `GAIN` / `VOL` | 32 / 72 / 32 / 24 | cave strings / existing `VOL`; ink rows 3..11 |
| `16-BIT` / `24-BIT` / `32-BIT` | 48 each | cave strings; ink rows 3..11 |
| `L` / `M` / `H` | 8 each | gain RAM values; ink rows 3..11 |
| `0`..`9` / `10`..`99` / `100` | 8 / 16 / 24 | digits/volume widths; ink rows 3..11 |
| `Fast` / `Slow` / `LL/F` / `LL/S` / `NOS` | 32 / 32 / 32 / 32 / 24 | existing filter table `0x1A624`; `/` adds ink row 12 |
| PCM rate table entries | 56 for `" 44100 "` etc., 48 for `176400` etc. | `0x1A6FC`, 10 entries |
| DOP table entries | 56, 48, 48, 48 | `0x1A6BC`, 4 entries (last is six spaces) |
| DSD table entries | 56, 48, 48, 48 | `0x1A6DC`, 4 entries |

The complete used glyph character set is
` -/0123456789ABCDEFGHILMNOPRSTValostw`; all are in ASCII 32..122. Every
non-space glyph used by the layout has ink inside rows `3..11` of its cell
(except `/` through row 12), and all font0/font1/font2 glyph bytes are
unchanged in the candidate. Tests assert the coverage/widths above, raw
two-plane glyph ink bounds, absence of `AUDIO`/`COAX`/`PLAYBACK`, and
worst-case no-overlap margins.

## 4. Exact byte and function changes

The only changes are two 4-byte renderer entry redirects, four 4-byte volume
call-site redirects, the zero cave renderer/stubs/strings, and the resulting
CPU checksum field. All existing helpers and their custom/`.insn` instruction
boundaries are left byte-identical.

### 4.1 Entry redirects

| File offset | Virtual address | Original bytes | Replacement bytes | Decoded target |
|---|---|---|---:|---|
| `0x5940..0x5943` | `0x48005940` | `01 11 06 ce` | `6f 30 11 0c` | `jal x0, 0x48019200` -> shared renderer `COMMON` |
| `0x5ADC..0x5ADF` | `0x48005ADC` | `79 71 06 d6` | `6f 30 01 71` | `jal x0, 0x480191EC` -> extended stub `EXT_STUB` |

Both use standard RV32 `JAL x0` tail jumps so the caller's `ra` return is
preserved. Original caller/target checks:

- Compact renderer callers `0x5A2C` (`jal` at `0x5A40`) and `0x5A4C` timer
  (`jal` at `0x5AB4`) call `0x48005940`; redirecting exits to the new renderer
  with the existing return path.
- Extended renderer callers `0x5D8C` (`jal` at `0x5DA0`) and `0x5DAC` timer
  (`jal` at `0x5E14`) call `0x48005ADC`; redirecting reaches `EXT_STUB`.
- Theme selector `0x5558`/`0x5578` still reads config `+21` and wraps
  `0x5A2C`/`0x5A4C` (compact default) or `0x5D8C`/`0x5DAC` (extended/theme);
  these wrappers and timer paths are untouched, so both themes reach the new
  screen through the existing path. No navigation code is changed.
- No branch/call targets `0x48005942` or `0x48005ADE` (only entries), so
  replacing the two 2-byte prologue instructions with a 4-byte JAL is safe.

### 4.2 Volume call-site redirects and gated cave stubs

Static trace (recorded in `analysis/playback-ui-map.md` section 7.2):
state byte `0x114394` low 3 bits identify screen mode: mode 3 is the
playback/status screen, mode 4 is the original volume OSD screen; bit 3 is an
activity/wake flag. Key dispatcher `0x502c` receives key codes `10`/`11`
(volume up/down) and opens the full volume screen via `jal 0x77b0` at
`0x516c`/`0x5184`, then normally writes mode 4. `0x77f8` is the mode-4
handler reached at `0x5088`; it updates `config+14` with clamp `0..100`, calls
`0x76ac(0)` at `0x7830`/`0x7864` to redraw the volume OSD, calls `0x5fe0` to
apply volume, and calls `0x73ec` to consume the key.

Four call sites are retargeted with standard RV32 `jal x1` (rd=`ra`) so the
original call return semantics are preserved:

| File offset | Virtual address | Original bytes | Replacement bytes | Original target -> new target |
|---|---|---|---:|---|
| `0x7830..0x7833` | `0x48007830` | `ef f0 df e7` | `ef 10 d1 5e` | `0x76ac` -> `VOL_REDRAW_STUB` |
| `0x7864..0x7867` | `0x48007864` | `ef f0 9f e4` | `ef 10 91 5b` | `0x76ac` -> `VOL_REDRAW_STUB` |
| `0x516C..0x516F` | `0x4800516C` | `ef 20 40 64` | `ef 40 81 4e` | `0x77b0` -> `VOL_OPEN_STUB` |
| `0x5184..0x5187` | `0x48005184` | `ef 20 c0 62` | `ef 40 01 4d` | `0x77b0` -> `VOL_OPEN_STUB` |

`VOL_REDRAW_STUB` (cave `0x4801961C`, 56 bytes): loads state byte `0x114394`
and masks low 3 bits. If mode `== 3`, saves/restores `ra` on a 16-byte stack
frame and calls existing playback redraw wrapper `0x5558`, returning to the
volume handler without drawing the volume OSD. Otherwise it sets `a0=0` and
tail-jumps to original `0x76ac` (`jal x0`), preserving the original framed
volume OSD redraw on other screens and the caller's `ra`.

`VOL_OPEN_STUB` (cave `0x48019654`, 80 bytes): loads state byte and masks low
3 bits. If mode `== 3`, calls existing volume handler `0x77f8` (which performs
the unchanged volume clamp/update of `config+14`, calls the now-gated redraw
at `0x7830`/`0x7864`, calls unchanged volume apply `0x5fe0`, and calls
unchanged key consume `0x73ec`), then reloads state: if bit 3 is clear it
calls `0x4068` (backlight/wake path) and sets bit 3. Finally it jumps to the
original key-dispatcher epilogue `0x5164` so mode stays 3 and the caller does
not write mode 4. For any other mode it tail-jumps to original `0x77b0`
(`jal x0`), preserving the original full-screen volume OSD open, caller mode-4
write, wake, and consume behavior.

Preserved unchanged: volume handler clamp logic and `config+14` storage at
`0x7818`/`0x7848`; volume apply `0x5fe0`; key consume `0x73ec`; generic key
path `0x50a4`; all other screen handlers (`0x7168`, `0x69ac`), audio, DSP,
MOD, header, and helpers. Stubs use only caller-saved `t` registers and
`a0`; `VOL_REDRAW_STUB` explicitly preserves `ra`, and `VOL_OPEN_STUB`
returns through the original stack-frame epilogue (or tail-jumps preserving
`ra`). No state byte values other than setting bit 3 in the guarded mode-3
open path are modified.

### 4.3 Extended entry stub, shared renderer, and strings in zero cave

Cave `0x191EB..0x19FFF` is verified all zero in the source. Payload:

| Range (file) | Virtual | Bytes | Purpose |
|---|---|---:|---|
| `0x191EC..0x191FF` | `0x480191EC` | 20 | `EXT_STUB`: `lui/addi` to `0x114394`, `li 0x64`, `sb 100,1(a5)` (writes `0x114395` = `state+1=100` like original extended renderer), `j COMMON` |
| `0x19200..0x1961B` | `0x48019200` | 1052 | `COMMON` renderer: clear, horizontal paint mode `0x4090(0)`, font select `2`, state/config, filter and row labels, format, divider rules y=17/50, rate/format selection, PCM-gated bit depth, gain, volume, bar, colour restore and `0x4548(0)` frame |
| `0x1961C..0x19653` | `0x4801961C` | 56 | `VOL_REDRAW_STUB` mode-3 playback redraw vs original `0x76ac(0)` |
| `0x19654..0x196A3` | `0x48019654` | 80 | `VOL_OPEN_STUB` mode-3 volume handler/epilogue vs original `0x77b0` |
| `0x196A4..0x196CF` | `0x480196A4` | 44 | New strings below (7 NUL-terminated strings) |

New strings (all NUL-terminated):

| Name | File offset | Bytes hex | Text |
|---|---:|---|---|
| `RATE` | `0x196A4` | `5241544500` | `RATE\0` |
| `BIT_DEPTH` | `0x196A9` | `42495420444550544800` | `BIT DEPTH\0` |
| `GAIN` | `0x196B3` | `4741494e00` | `GAIN\0` |
| `BIT_16` | `0x196B8` | `31362d42495400` | `16-BIT\0` |
| `BIT_24` | `0x196BF` | `32342d42495400` | `24-BIT\0` |
| `BIT_32` | `0x196C6` | `33322d42495400` | `32-BIT\0` |
| `PLACEHOLDER` | `0x196CD` | `2d2d00` | `--\0` |

All 302 cave words are standard 32-bit RV32I/M instructions (none of the
custom/long vendor encodings, no compressed instructions, no edits to existing
vendor custom instructions); tests verify opcode words and execution in a
mocked out-of-tree simulation, and objdump static review decodes all 302 words
with zero `.insn` entries.

Helpers reused unchanged at their entry points:

`0x480042A4` fill rectangle, `0x48004088` color, `0x48004090` paint/rotation
state, `0x480040D0` font select, `0x48004C54` draw text,
`0x48004258` string width, `0x48007648` integer formatter,
`0x48004548` frame/rect helper, `0x48005558` playback redraw wrapper,
`0x480077F8` mode-4 volume handler, `0x480077B0` original volume open,
`0x480076AC` original volume OSD, `0x48004068` backlight/wake helper,
`0x48005164` key-dispatcher epilogue.

### 4.4 Header, audio, MOD, and checksum preservation

- `SPV@` header and section layout fields unchanged; original CPU metadata
  fields, build date/time, and `MOD`/`PBK`/`EXT` content/checksums unchanged
  (MOD file `0x80000..0x979D0` byte-identical).
- CPU audio negotiation/DSP/filter code outside changed offsets is
  byte-identical; no audio negotiation/DSP/MOD/header/section changes were
  made. All font tables `0x1A9B4..0x203DB` are also byte-identical.
- Only generated checksum field change is CPU checksum at `0x2C..0x2F`
  (`0x021738E6` -> `0x0218A2FD`, bytes `e6 38 17 02` -> `fd a2 18 02`),
  automatically computed by `dc04u_firmware_patch.py` from the CPU byte sum
  excluding the checksum field. `MOD` checksum stays `0x00ACFC34`.
- Modified/created function behavior is confined to the two playback entry
  redirects, four volume OSD/open call redirects, and cave renderer/stubs/
  strings; helper/custom-instruction bytes remain untouched.

## 5. Manifest and output provenance

Generated by `PYTHONDONTWRITEBYTECODE=1 python3 tools/playback_info_patch.py
DC04U_3.76_firmware/DC04U_V3.76.bin --temp-root /tmp/opencode --json`:

- Source SHA-256: `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`
- Output SHA-256: `9a383827f02a7a648435e70bbbc9e342939a67fa87067361ffe1cd709a989417`
- Output size: 621008 bytes
- Requested operations (14): entry compact `0x5940` 4 bytes, entry extended
  `0x5ADC` 4 bytes, cave code `0x191EC` 1208 bytes, cave strings (`0x196A4` 5,
  `0x196A9` 10, `0x196B3` 5, `0x196B8` 7, `0x196BF` 7, `0x196C6` 7,
  `0x196CD` 3 bytes), volume-up/down redraw redirects `0x7830`/`0x7864`
  4 bytes each, and volume open redirects `0x516C`/`0x5184` 4 bytes each.
- Manifest replay/verification: `matches_manifest: true`, `parser_valid:
  true`, `output_file_matches: true`; every changed byte lies in a recorded
  operation range or the CPU checksum field `0x2C..0x2F`. The manifest
  records 14 operations, 128 changed ranges, and 1135 changed offsets.
- Checksum updates: one update, `CPU` field `0x2C..0x2F`,
  `0x021738E6` -> `0x0218A2FD`, reason `patched_section`; `MOD` unchanged.

The exact output digest is deterministic for the original image and patch
spec (verified twice in tests; different fresh temp directory each run).

## 6. Observed / inferred / unknown evidence

### Observed (direct bytes, instructions, tables, or generated artifacts)

- Original firmware/updater SHA-256 before and after; CPU section load base
  `0x48000000`, size `0x568B6`.
- Zero cave `0x191EB..0x19FFF` (3605 zero bytes; source check all zero).
- Entry bytes `0x5940` `01 11 06 ce` and `0x5ADC` `79 71 06 d6`; callers
  `0x5A40`/`0x5AB4` target `0x48005940`, `0x5DA0`/`0x5E14` target
  `0x48005ADC`; theme wrappers `0x5558`/`0x5578` and timer paths unchanged.
- Volume call bytes `0x7830` `ef f0 df e7`, `0x7864` `ef f0 9f e4`,
  `0x516C` `ef 20 40 64`, `0x5184` `ef 20 c0 62`, decoded as `jal ra` to
  `0x76ac`/`0x77b0` before patching; state base `0x114394`, mode 3 playback
  vs mode 4 volume OSD, mode-4 handler `0x77f8` reached at `0x5088`, and
  key-dispatcher epilogue `0x5164` (see `analysis/playback-ui-map.md` 7.2).
- Font helper `0x480040D0`: selector `0` -> font0 special 20x20 at
  `0x1EACC`; selector `2` -> compact font2 at `0x1A9B4` via `0x48004138`
  (`+12=16` height, `+13=8` width, `+14=16` stride); other nonzero including
  selector `1` -> 20x20 ASCII at `0x1AF6C` stride 61 (`0x40DE` loads 20,
  `0x40F8..0x4104` computes 61). Selector-2 `char_width` branch `0x41BC`
  returns fixed `8`; table coverage ASCII 32..122 (`0x1A9B4+91*16=0x1AF64`);
  raw two-plane glyph decode ink rows 3..11 (slash 12); new layout selects
  selector `2`.
- State/config addresses: state `0x114394` config pointer at `+12`
  (`0x1143A0`), format `+24` (`0x1143AC`), rate index `+25` (`0x1143AD`),
  config `0x10D437`, bit depth dword `0x1143D8` (`0x1143D4+4`), filter
  config+4, gain config+7, volume config+14, source config+22, gain RAM
  table `0x1004D8` copied from file `0x54318` (`4c 00 4d 00 48 00 00 00`).
- Existing tables/strings unchanged: filter `0x1A624`, rate tables
  `0x1A6FC`/`0x1A6BC`/`0x1A6DC`, `VOL`/`PCM`/`DSD` at `0x1A6A0`/`0x1A6A4`/
  `0x1A6B0`; all font table bytes `0x1A9B4..0x203DB` unchanged in candidate.
- Generated cave payload, code SHA-256, candidate SHA-256, CPU checksum, and
  manifest counts listed in sections 1, 4, and 5; disassembly of the 1208-byte
  code cave yields 302 standard RV32I/M words and zero `.insn`/compressed
  words; parser/manifest replay valid.
- Mockup SVG/PNG generation: `magick -background none
  RSVG:analysis/playback-info-screen-mockup-v5.svg -alpha off
  PNG24:analysis/playback-info-screen-mockup-v5.png` produced 960x480 RGB
  with the flat palette and v5 coordinates above.

### Inferred

- RGB565 palette values and flat near-black background `0x0821` approximate
  the v5 SVG hex colors on the 16-bit color path.
- Fill rectangle helper `0x480042A4` treats bounds as half-open upper x/y
  (`(0,0,160,80)` clears full screen; `(4,17)-(156,18)` and
  `(4,50)-(156,51)` are 1 px rules; `(84,69)-(156,74)` is the 5 px bar), based
  on calls and loop writes.
- `0x4088` sets draw color and `0x4090` sets horizontal/rotation paint state
  from existing call placement.
- The `0x4548(0)` final frame call in both old renderers preserves theme
  frame behavior; we preserve that call and restore color from state+22.
- Mode-3 gating in the stubs follows the statically observed mode values
  (mode 3 playback, mode 4 volume OSD) and bit-3 wake behavior; the existing
  volume handler/apply/consume functions are reused unchanged.

### Unknown / limits

- Exact semantics of every vendor 4-byte custom encoding remain unknown; the
  patch never touches or encodes them, only calls verified helper entries.
- On-device volume-key behavior after this patch (state mode 3 gating,
  wake/backlight call `0x4068`, redraw cadence/flicker) has not been observed;
  tests emulate the stubs with mocked helper entry points and static call
  targets, not real device execution.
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
  is out of scope and was not performed. The v5 mockup is a representative
  offline illustration (state PCM/Fast, 48000, 32-BIT, L, 43) rendered from
  raw font2 glyph bytes, not a device photo or full firmware emulator output.
- Static tests and a tiny RV32 simulator with mocked helper semantics verify
  branch/layout/stub behavior but not actual device pixels, custom helper
  effects, or updater/device acceptance.
- Runtime custom helper semantics in the released image (for example
  `0x42A4` internals and `0x4548` frame behavior) are inferred from call
  placement/disassembly, not runtime-observed.

## 7. Verification commands and results

All offline; no original file modified; temporary outputs only under fresh
temp directories.

1. `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`
   - Result: `Ran 89 tests ... OK` (19 playback patch tests, plus parser,
     patch-tool, and Linux flasher tests). Playback tests cover compact
     layout constants/rules/bar gaps, verified font2 glyph decode/widths and
     absence of `AUDIO`/`COAX`/`PLAYBACK`, worst-case no-overlap widths and
     emulated row bounds, PCM-gated bit depth, placeholders/bounds,
     volume-stub mode gating, a full-chain emulated volume handler test
     (`0x516c -> VOL_OPEN_STUB -> 0x77f8 -> patched 0x7830/0x7864 ->
     VOL_REDRAW_STUB -> 0x5558` with volume up/down/clamps, apply/consume),
     deterministic candidate SHA-256/code
     SHA-256/manifest counts, manifest replay, source-SHA refusal,
     temp-name/temp-root error handling, preserved header/MOD/audio/font
     bytes, and unchanged original/updater hashes.
2. `python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json`
   - Result: `valid: true`, `errors: []`; CPU `0x568B6` stored `0x021738E6`;
     MOD `0x179D0` stored `0x00ACFC34`; header/build metadata unchanged.
3. `PYTHONDONTWRITEBYTECODE=1 python3 tools/playback_info_patch.py
   DC04U_3.76_firmware/DC04U_V3.76.bin --temp-root /tmp/opencode --json`
   - Result: fresh temp output
     `/tmp/opencode/dc04u-playback-info-9bncv_5z/DC04U_V3.76.playback-info.bin`,
     SHA-256 `9a383827f02a7a648435e70bbbc9e342939a67fa87067361ffe1cd709a989417`,
     `matches_manifest: true`, `parser_valid: true`, 14 operations,
     128 changed ranges, 1135 changed offsets, cave payload length 1252.
4. `PYTHONDONTWRITEBYTECODE=1 python3 tools/dc04u_firmware_patch.py
   DC04U_3.76_firmware/DC04U_V3.76.bin --verify-manifest
   /tmp/opencode/dc04u-playback-info-9bncv_5z/DC04U_V3.76.playback-info.manifest.json
   --output /tmp/opencode/dc04u-playback-info-9bncv_5z/DC04U_V3.76.playback-info.bin --json`
   - Result: `ok: true`, `matches_manifest: true`, `parser_valid: true`,
     `output_file_matches: true`; source/output digests match manifest and
     reproduced digest is `9a383827...9417`.
5. `python3 tools/dc04u_firmware.py
   /tmp/opencode/dc04u-playback-info-9bncv_5z/DC04U_V3.76.playback-info.bin --json`
   - Result: `valid: true`, `errors: []`; CPU stored `0x0218A2FD`, MOD stored
     `0x00ACFC34`, PBK/EXT size 0.
6. `sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin
   DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe
   /tmp/opencode/dc04u-playback-info-9bncv_5z/DC04U_V3.76.playback-info.bin`
   - Result: firmware `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`,
     updater `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c`,
     candidate `9a383827f02a7a648435e70bbbc9e342939a67fa87067361ffe1cd709a989417`
     (originals unchanged).
7. Static generated-code review: candidate cave code (`0x191EC` length 1208)
   disassembled with
   `objdump -D -b binary -m riscv:rv32 --adjust-vma=0x480191ec
   /tmp/opencode/playback-v5-cave-code.bin`; all 302 words decode as standard
   RV32I/M (`{0x03,0x13,0x23,0x33,0x37,0x63,0x67,0x6F}` low-7 opcode set),
   zero `.insn`/custom/compressed words; tests assert the same opcode set.
8. Mockup build: `magick -background none
   RSVG:analysis/playback-info-screen-mockup-v5.svg -alpha off
   PNG24:analysis/playback-info-screen-mockup-v5.png`; result 960x480 RGB PNG
   with flat background/palette and v5 layout matching sections 2/6.
9. OpenSpec validation: `openspec validate
   "compact-playback-ui-volume-stay" --strict` -> change valid.
