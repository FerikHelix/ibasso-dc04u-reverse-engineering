# DC04U v3.76 Playback/Status UI Map

Scope: static, offline mapping of the existing playback/status renderer,
display/font geometry, coordinate limits, and available space. Sections 1-6
below are the historical v4 four-row font1 record for the archived
`linux-flasher-and-playback-ui-fix` change; section 7 records the current
compact-font v5 analysis and the current candidate details are in
`analysis/playback-info-patch.md`.
No original firmware/updater was modified, no updater was executed, and no
hardware was accessed. This report was updated for OpenSpec change
`linux-flasher-and-playback-ui-fix` Group 3 (tasks 3.1/3.4): section 6 and the
evidence ledger now document the verified four-row layout, the new `AUDIO`
string replacing the malformed `PLAYBACK` header, and the v4 mockup/patch
evidence.

## Source and address mapping

| Item | Value |
|---|---|
| Original image | `DC04U_3.76_firmware/DC04U_V3.76.bin` |
| Image SHA-256 | `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |
| CPU section | file offset `0x000000`, size `0x568B6` (354486), load address `0x48000000` |
| CPU slice SHA-256 | `c822422e024e26f32431b7301753c5fa41b13860bb10043f5e8f4d1ce8cb5119` |
| Derived slice | `/tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin` |
| Mapping | file/image offset = virtual address - `0x48000000` for the CPU section |

All virtual addresses below are paired with file offsets in the evidence
tables. The CPU-section header-declared code window is `0x1000..0x19FFF`
(`code_region_address` `0x48001000`, size `0x19000`; see
`analysis/firmware-image.md`). The CPU section contains more executable/data
outside that declared window, including the renderer at `0x5ADC..0x5E20` and
tables/fonts after `0x1A000`.

## 1. Display geometry and coordinates

### Observed

- **Display size is 160 x 80 pixels.** At virtual `0x48005948..0x48005954`
  (file `0x5948..0x5954`) the clear call sets `a3=80`, `a2=160`, `a1=0`,
  `a0=0` and calls `0x480042A4`:
  `li a3,80` (`05000693`), `li a2,160` (`0a000613`), `li a1,0` (`4581`),
  `li a0,0` (`4501`), `jal 480042a4` (`951fe0ef`).
- The context initialization at `0x4800415C` (file `0x415C`) stores
  `160` at object offset `+28` (`0x48004180..0x48004184`: `li a5,160` `0a000793`,
  `sw a5,28(s0)` `cc5c`) and `80` at `+32`
  (`0x4800418A..0x4800418E`: `li a5,80` `05000793`, `sw a5,32(s0)` `d01c`).
- The rectangle helper `0x48004448` is called with full-screen bounds
  `(0,0)-(160,80)` from `0x48004574..0x48004580`
  (`a3=80`, `a2=160`, `a1=0`, `a0=0`; raw bytes at `0x4574..0x4580` include
  `05000693 0a000613 4581 4501 ec9ff0ef`).
- Framebuffer stride is **320 bytes per row**, consistent with 160 pixels at
  2 bytes/pixel. At `0x48005670` (file `0x5670`) `li a5,320` (`14000793`),
  `mul a4,s2,a5` (`02f90733`); row advance adds `320` at
  `0x480056C4` (`14078793`). The clear loop at `0x480042A4` also advances the
  row pointer by `320` (`0x42F0: 14070713`) and writes 16-bit values with
  `sh a6,0(a5)` (`0x42E0`). This is RGB565-style 16-bit pixel storage
  (inferred from width/stride and the `sh` writes; pixel format naming is an
  inference, not a runtime observation).
- `0x480041A0` (file `0x41A0`) is a one-instruction getter:
  raw bytes `0b a5 0a 35` = `.insn 4, 0x350aa50b`, followed by `ret`
  (`8082`). It is called at `0x48005C18` and subtracted from a screen-space
  value. Combined with the 160-wide context initialization, its return value
  is **inferred** to be screen width 160; exact custom-instruction semantics
  are **Unknown**.
- Both glyph blitters perform per-pixel bounds checks against a four-field
  clip structure. In `0x48004588` (1 bpp) the checks are at
  `0x480045CC..0x480045D4` (compares against `[t5+4]` and `[t5+12]`) and
  `0x480045FC..0x48004610` (compares against `[t5+0]` and `[t5+8]`), before
  the pixel write at `0x480045EE..0x480045F6`. In `0x48004710` (8 bpp) the
  corresponding checks are at `0x48004788..0x48004794`. The clip rectangle
  values themselves are supplied through a context/custom instruction and are
  **Unknown** at byte level.

### Inferred

- Logical render coordinates are top-left origin, `x in [0,159]`,
  `y in [0,79]`; text arguments are passed directly to the glyph blitters
  (`0x480048C0..0x480048C8`: `a0=s3` x, `a1=s2` y, then `jal 0x48004588`;
  `0x48004954..0x4800495C` similarly for `0x48004710`). Out-of-bounds pixels
  are clipped rather than causing a wrapper-level error.
- The existing playback renderers select font selector `2` (`li a0,2` before
  `jal 0x480040D0` at `0x5968`, `0x5B1C`, and `0x5B88`), which takes the
  compact font2 helper at `0x48004138` and stores context fields `+12=16`,
  `+13=8`, and glyph stride `+14=16` for table `0x1A9B4`. The raw 16-byte
  glyph decode is **8 pixels wide x 16 rows tall** with a fixed 8-pixel
  advance (see section 7.1); earlier text in this report called this a
  "16x8" cell with width/height swapped and is corrected here. Under the
  8x16 cell, `VOL` at `(12,72)` has its 16-row cell clipped to rows `72..79`,
  which matches the observed compact layout; exact runtime clip rectangle
  values remain Unknown (see above).
- No font scaling or arbitrary rotation helper was found in the mapped text
  path. Font0/font1 use native 20x20 glyph cells, while selector `2` uses the
  compact 8x16 font2 cell. The v2 mockup's rotated/vertical text tiles
  therefore have no observed existing renderer support.

### Unknown

- Exact hardware panel orientation, color order, pixel byte order, and whether
  any custom instruction or display controller applies a rotation/offset.
- Exact runtime clip rectangle values (the comparison fields are observed, but
  their initialization path was not fully traced).

## 2. Fonts, text metrics, and layout capacity

### 2.1 Font headers and tables (Observed)

Font selection is `0x480040D0` (file `0x40D0`). It has three selector
paths: `a0 == 0` selects font0; `a0 == 2` selects compact font2 via the
helper at `0x48004138`; any other nonzero selector (`a0 == 1` or other) selects
font1. All paths store context fields `+8` glyph-table pointer, `+12` height
(rows), `+13` width (columns), and `+14` glyph byte stride.

| Font | Header / raw bytes | Glyph table | Count | Cell / stride | Raw-byte evidence |
|---|---|---|---:|---|---|
| font1 (ASCII) | `0x1AF64`: `46 4f 4e 54 04 14 f9 00` (`FONT`, +4=`04`, +5=`14`=20, +6=`f9`=249) | `0x1AF6C` | 249 | 20x20 1bpp, 61 bytes/glyph | `0x480040DE` loads byte at `0x1AF69` (`14`=20); `0x480040F8..0x48004104` computes `((20+7)/8)*20 + 1 = 61` and stores `sh 61,14(a4)`. |
| font0 (special glyphs) | `0x1EAC4`: `46 4f 4e 54 04 14 10 00` (`FONT`, +4=`04`, +5=`14`=20, +6=`10`=16) | `0x1EACC` | 16 | 20x20 8bpp alpha, 401 bytes/glyph | `0x48004110` loads byte `0x1EAC9` (`14`=20); `0x4800412A..0x48004130` computes `20*20 + 1 = 401` and stores `sh 401,14(a4)`. |
| font2 (compact glyphs, selector 2) | No `FONT` header; helper at `0x48004138` (`0x4800413C..0x48004156`) sets the context directly | `0x1A9B4` | 91 (ASCII 32..122) | 8 px wide x 16 rows, 8 px fixed advance, 16 bytes/glyph | `0x4800413C` `li a3,16` -> `sb a3,12(a5)` and `sh a3,14(a5)`; `0x48004142..0x4800414A` loads table `0x1A9B4` into `+8`; `0x4800414C` `li a4,8` -> `sb a4,13(a5)`. Raw table extent `0x1A9B4 + 91*16 = 0x1AF64` (next `FONT` header). Existing renderers' `li a0,2` selects this compact font2, not 20x20 font1. |

Font table extent checks (file offsets):

- font1: `0x1AF6C + 249*61 = 0x1EAC1`; bytes `0x1EAC1..0x1EAC3` are a 3-byte
  gap before the font0 header at `0x1EAC4`.
- font0: `0x1EACC + 16*401 = 0x203DC`, exactly where the `RESD` resource table
  begins (`52 45 53 44` at `0x203DC`).
- Font0's 16 special glyph characters are stored as UTF-16LE at `0x1A604`:
  `30 00 31 00 ... 39 00 50 00 43 00 4d 00 44 00 53 00 4f 00`
  = `0 1 2 3 4 5 6 7 8 9 P C M D S O`. The search routine is at
  `0x48004008..0x48004036` (file `0x4008`): it scans the 16-entry table at
  `0x1A604`, with `li a2,16` at `0x48004016` and `lhu` at `0x48004018`.

### 2.2 Font1 glyph decoding and metrics (Observed from table bytes)

The per-glyph helper `0x48004838` (file `0x4838`) subtracts ASCII `32` from the
character (`0x48004848: addi a5,a2,-32`, raw `fe060793`) and has a range guard
`li a4,480` / `bltu a4,a5,...` at `0x48004850..0x48004854`
(`1e000713`, `02f76063`). The font1 table entry is at
`0x1AF6C + (ASCII-32)*61`:

- byte 0 = advance width;
- bytes 1..60 = 60 bytes of 20 columns x 3 row bands of 8 bits
  (column-major bands; bit 0 is the top row of each 8-row band).
- Example bytes: `0x1AF6C` starts `05 00 00 00 ...` (space advance 5);
  `0x1AF6C + 16*61` begins the `'0'` glyph with advance 10
  (`0a`); decoded `'0'` rows 3..16 are:
  `y=3 ...#####..`, `y=4 ..##...##.`, ..., `y=16 ...#####..`.
- Across all 249 entries, advances range from 4 to 20 bytes. Common widths:
  space `5`, digits `10` (`'0'`..`'9'` all 10), `'P'`=11, `'C'`=12,
  `'M'`=17, `'D'`=13, `'S'`=10, `'O'`=15. Uppercase/digit ink is
  characteristically cell rows `3..16` (14 visible rows), while lowercase
  letters and punctuation can use rows `0..19` (for example `'Q'` has a
  descender through row 19). Font1's cell is still 20 rows high.

String widths were measured by summing font1 advance bytes over the string
(using the same lookup as `0x48004258`; see below):

| String | Width (font1, pixels) | Notes |
|---|---:|---|
| `AUDIO` | 59 | new v4 row-0 token replacing `PLAYBACK`; verified glyphs `A=13,U=13,D=13,I=5,O=15`, ink rows `3..16` |
| `PLAYBACK` | 109 | historical v3 header, **removed in v4**: contains malformed font1 `Y` (advance 20, ink rows `2..17`) and `K` (advance 20, ink rows `1..18`) |
| `FAST ROLL-OFF` | 134 | too wide with a row-0 token; not currently an ASCII string |
| `Fast` / `Slow` / `LL/F` / `LL/S` / `NOS` | 33 / 39 / 34 / 35 / 39 | existing filter strings at `0x1A624..0x1A638`; lowercase ink rows `5..16`/`7..16`, uppercase/digits/slash `3..16` |
| `COAX` | 51 | existing at `0x1A660`; `C=12,O=15,A=13,X=11`, ink rows `3..16` |
| `SAMPLE RATE` | 119 | no existing ASCII copy; not used in v4 |
| `RATE` | 44 | new label; ink rows `3..16` |
| `BIT DEPTH` | 89 | new label; ink rows `3..16` |
| `16-BIT` / `24-BIT` / `32-BIT` | 56 each | new cave strings; placeholder `--` is 20 (ink row `11`) |
| `PCM` / `DSD` | 40 / 36 | existing at `0x1A6A4` / `0x1A6B0` |
| `GAIN` / `AMP` / `MODE` | 45 / 41 / 55 | `GAIN / AMP MODE` is 163 (does not fit 160); v4 uses `GAIN` |
| `L` / `M` / `H` | 9 / 17 / 14 | RAM gain value glyphs from `0x1004D8` (`L\0M\0H\0`); ink rows `3..16` |
| `Class H` / `Class AB` / `DAC Analog PS` | 61 / 71 / 129 | historical v3 mockup values; not displayed by the patch |
| `VOL` / `VOLUME` | 36 / 76 | `VOL` existing at `0x1A6A0` |
| `0`..`9` / `10`..`99` / `100` / `--` | 10 / 20 / 30 / 20 | volume number widths; all digits ink rows `3..16` |
| sample-rate table entries | 60 each | `0x1A6FC`: ` 44100 ` through `768000` (8-byte entries) |
| DOP table entries | 69, 69, 69, 30 | `0x1A6BC`: ` DOP64 `, `DOP128`, `DOP256`, six spaces |
| DSD table entries | 66 each | `0x1A6DC`: ` DSD64 `, `DSD128`, `DSD256`, `DSD512` |

Verified v4 glyph evidence (raw bytes at file `0x1AF6C + (ASCII-32)*61`): the
complete glyph character set used by all four rows and their possible values
is ` -/0123456789ABCDEFGHILMNOPRSTUVXalostw`; it contains neither `Y` nor `K`.
All non-space glyphs used by the layout have ink strictly inside cell rows
`3..16` (uppercase/digits/slash/`-`/lowercase filter glyphs; `-` is row `11`,
lowercase `a,o,s,w` start at row `7`, `t` at row `5`), and the glyph bitmaps
remain byte-identical in the generated candidate. Malformed `Y`/`K` are
therefore never displayed, and the `PLAYBACK` literal is absent from the cave
strings and generated candidate.

### 2.3 Font0 metrics (Observed from table bytes)

Font0's 16 glyphs are 20x20 8-bit alpha bitmaps stored after a 1-byte advance
at `0x1EACC + index*401`. Measured advances in table order
`0..9,P,C,M,D,S,O` are:
`13,7,12,13,14,12,13,12,13,12,13,14,16,15,12,16`.
All 16 glyphs have ink rows `y=3..16` and alpha maximum `255`. Font0 is wider
for most digit strings than font1 (for example `96000` measures 64 pixels
using font0 digits versus 50 with font1), so font1 is the better choice for the
compact four-row v4 layout; font0's narrowest glyph is `'1'` at advance 7.

### 2.4 Text, width, and formatting helpers (Observed)

| Helper | Address / file | Raw bytes / behavior |
|---|---|---|
| `draw_text(x, y, ascii_string)` | `0x48004C54` / `0x4C54` | Prologue `79 71 06 d6...`; stores `a0` x in `s2`, `a1` y in `s1`, `a2` string in `s0` (`0x4C60..0x4C64`). Custom words at `0x4C66` (`.insn 4, 0x354aa7ab`) and `0x4C6A` (`.insn 4, 0x43a7df5b`) precede the loop. Loop at `0x4C6E..0x4C94`: `lbu a2,0(a2)`; stops at NUL; calls `0x48004838(x,y,char,&advance)` with `a0=x`, `a1=y`, `a2=char`, `a3=sp+15` (`0x4C78..0x4C80`: `00f10693`, `85a6`, `854a`, `bb9ff0ef`); adds returned byte advance at `0x4C84..0x4C88` (`lbu a0,15(sp)` `00f14503`, `add s2,s2,a0` `992a`). It does not insert inter-character spacing beyond each glyph's advance byte and has no y-scaling. |
| `draw_glyph(x, y, char, *advance_out)` | `0x48004838` / `0x4838` | Selects font1 path and calls 1 bpp blitter `0x48004588` at `0x48C8` (`cc1ff0ef`), or font0 path and calls 8 bpp blitter `0x48004710` at `0x495C` (`db5ff0ef`). Writes advance byte to `0(s1)` and copies glyph advance at `0x4960..0x4964` (`00044783`, `00f48023`). |
| `char_width(char)` | `0x480041A8` / `0x41A8` | Subtract 32 (`fe050793`), range check with `li a4,480` at `0x480041B0`; loads font advance from table/context (custom context word `0x34aaa78b` at `0x41B8`; 4-byte custom `0xc4f6977f` at `0x41DC` followed by `lbu a0,0(a4)` at `0x41E0` and short instructions up to `ret` at `0x41E8`, not a 12-byte instruction). |
| `string_width(ascii)` | `0x48004258` / `0x4258` | Loops bytes: `lbu a0,0(a0)` at `0x4264`, calls `0x480041A8` at `0x4270` (`f39ff0ef`), adds to accumulator `s1` (`0x4274: 94aa`), repeats until NUL. |
| integer formatter | `0x48007648` / `0x7648` | Binary-decimal ASCII writer into a caller buffer. `0x7648..0x765A`: values `0..9` -> one digit (`li a5,9`, `bltu`); `0x765C..0x768C`: values `10..99` -> two digits (`li a5,99` at `0x765C`); `0x7690..0x76A4`: value >=100 writes `"100\0"` (`li a5,49` `'1'`, then `48` `'0'` twice). Thus values 0..100 are handled. |
| font select | `0x480040D0` / `0x40D0` | `a0==0` selects font0 (`0x1EAC4`/`0x1EACC`) with cell `20,20` and stride `401`; `a0==2` selects compact font2 (`0x1A9B4`) via `0x48004138` with 8-px-wide x 16-row cell, 8-px fixed advance and stride `16`; other nonzero (including `1`) selects font1 (`0x1AF64`/`0x1AF6C`) with cell `20,20` and stride `61`. |
| color/paint-like helpers | `0x48004088` / `0x4088`, `0x48004090` / `0x4090` | `0x4088` raw bytes `2b 83 aa 34` (`.insn 4, 0x34aa832b`) + `ret`; `0x4090` raw bytes `2b ca aa 34` (`.insn 4, 0x34aaca2b`) + `ret`. Callers pass RGB565-like constants or object fields to `0x4088` and pass `90`/`0` to `0x4090` around text. Exact custom semantics are **Unknown**; roles are inferred as color/pen or paint-state setters from call placement. |
| screen width getter | `0x480041A0` / `0x41A0` | `.insn 4, 0x350aa50b`; inferred width 160. |
| fill/clear rectangle | `0x480042A4` / `0x42A4` | Starts with 4-byte custom word `0xad87077f` (raw `7f 07 87 ad`), followed by standard branch instructions at `0x42A8` (`0x04c55863`) and `0x42AC` (`0x04d5d663`), then loops rows with stride 320 and `sh a6` writes. Stock objdump mislabels the custom word plus following instructions as one 10-byte `.insn`; the branches are real instructions. Called from `0x5940` with `(0,0,160,80)` and from other screens. |
| rectangle/frame helper | `0x48004448` / `0x4448` | Takes four bound arguments; observed calls pass `(0,0,160,80)` at `0x4574..0x4580` and `(36,2,156,48)` at `0x5D74..0x5D84` (`a0=36`,`a1=2`,`a2=156`,`a3=48`). Contains 4-byte custom words (for example `0xc4e914ff` at `0x44EE`) and compressed/standard instructions; exact fill/outline behavior at custom branches is **Unknown**, but coordinate interpretation as bounds is inferred consistently from call sites. |
| rect-struct helper | `0x48004548` / `0x4548` | If `a0==0` calls `0x48004448(0,0,160,80)` (`0x4574..0x4580`); otherwise reads four words from `a0` (`lw a5,0(a0)`, `lw a1,4(a0)`, `lw a3,12(a0)`, `lw a2,8(a0)` at `0x454E..0x4558`) and passes transformed bounds to `0x44448`. |
| rect-struct initializer | `0x4800763C` / `0x763C` | Four stores: `sw a1,0(a0)`, `sw a2,4(a0)`, `sw a3,8(a0)`, `sw a4,12(a0)` (`c10c c150 c514 c558 8082`). Call at `0x5C08` writes `(a1=70, a2=3, a3=156, a4=49)` into stack struct `sp+8`, i.e. observed bounds `(70,3)-(156,49)`. |
| asset lookup | `0x48006A9C` / `0x6A9C` | Reads `RESD` count at `0x480203E4`, base `0x480203DC`, and returns a descriptor pointer via a custom/standard instruction sequence at `0x6A9C..0x6AD2`; returns 0 if id >= count (`0x6AA4: bgeu a0,a5,0x6AD4`). Exact pointer arithmetic uses custom words at `0x6AB4..0x6AC4`; descriptor layout below is observed directly from table bytes. |

### 2.5 Resource/asset evidence (Observed)

Resource table header at file `0x203DC`:

```text
0203dc: 52 45 53 44 20 00 00 00 ec 00 00 00 76 c7 00 00  RESD .......v...
0203ec: 20 00 00 00 30 0b 00 00 01 00 00 00 03 00 00 00   ...0...........
```

- `0x203DC` = `"RESD"`.
- `0x203E4` = `0xEC` (236) count (also read at `0x48006AA0`).
- `0x203F0` = `0x0B30`, data base relative to the header -> `0x203DC + 0xB30 =
  0x20F0C`.
- 12-byte directory entries start at `0x20408` (id 0 entry bytes there).
  Entries for the screen assets are:

| Asset id | Directory entry (file offset) | Directory fields | Descriptor (file offset) | Descriptor header / pixel start |
|---:|---|---|---|---|
| 232 | `0x20EE8` | offset `0x6F22`, next `0xACC`, type `2` | `0x27E2E` (`0x20F0C+0x6F22`) | width `86` (`56 00 00 00`), height `16` (`10 00 00 00`), flags `0x00100001` (`01 00 10 00`); pixel data starts `+12` = `0x27E3A` |
| 233 | `0x20EF4` | offset `0x79EE`, next `0x104C`, type `2` | `0x288FA` (`0x20F0C+0x79EE`) | width `160` (`a0 00 00 00`), height `13` (`0d 00 00 00`), flags `0x00100001`; pixel data starts `+12` = `0x28906` |
| 234 | `0x20F00` | offset `0x8A3A`, next `0x320C`, type `2` | `0x29946` (`0x20F0C+0x8A3A`) | width `160` (`a0 00 00 00`), height `40` (`28 00 00 00`), flags `0x00100001`; pixel data starts `+12` = `0x29952` |

Observed callers:

- `0x48005914` loads asset `234` (`0x5918: 13 05 a0 0e` =
  `li a0,234`), obtains its descriptor via `0x48006A9C`, and
  calls `0x48004368` with `x=0`, `y=4`, width/height from descriptor fields
  `+0/+4`, and source pointer `descriptor+12` (`0x5924..0x5934`).
- `0x48005A2C` and `0x48005D8C` load asset `232` via `0x48004098` before
  calling the status renderers (`li a0,232` `13 05 80 0e` at `0x5A30`/
  `0x5D90`).
- `0x48005ADC` block at `0x5AF4..0x5B10` loads asset `232` via `0x48006A9C`,
  then calls `0x48004368` with `x=0`, `y=0`, width/height from descriptor
  `+0/+4`, source `descriptor+12`, and `a5` from `lhu 18(s0)`
  (`0x5AFC: 01245783`). Asset 232 is 86x16, so this draws a top-left
  86x16 asset.

## 3. Renderer control flow and event paths (Observed, with inferred roles)

### 3.1 Entry wrappers and callers

`0x48005558` (file `0x5558`; raw `41 11 06 c6`) obtains an object through the
custom word at `0x555C` (raw bytes `ab 27 87 77` = `.insn 4, 0x778727ab`), reads
`lbu a5,21(a5)` (`0x5560: 0157c783`), and branches:

```text
48005558: prologue
4800555c: .insn 4, 0x778727ab
48005560: lbu a5,21(a5)       # byte [object+21]
48005564: bnez a5, 48005570   # e791
48005566: jal  48005a2c       # 21d9 (RV32 c.jal; see decoder note)
48005568: epilogue/ret
48005570: jal  48005d8c       # 01d000ef
48005574: j    48005568
```

`0x48005578` has the same shape: it obtains the object via `0x557C`
(`.insn 4, 0x778727ab`), reads `lbu a5,21(a5)` at `0x5580`, and branches to
`0x48005A4C` when zero (`0x5586: 21d9`) or `0x48005DAC` when nonzero
(`0x5590: 01d000ef`).

Observed callers of `0x48005558` (`jal 0x48005558`):

- `0x48004EDC` (`67c000ef`), `0x48004F54` (`604000ef`),
  `0x48005010` (`548000ef`), `0x48005118` (`440000ef`),
  `0x48006900` (`c59fe0ef`), `0x48006988` (`bd1fe0ef`),
  `0x480069F8` (`b61fe0ef`).
- These call sites appear inside UI/event-processing functions (for example
  `0x48004EDC` follows `li a5,1` / `bgeu` and is followed by writes to
  screen-object flags at `s0` offsets; `0x48006900`/`0x48006988` are in
  time-checked handlers calling `0x48007280`). The exact user event names are
  **Unknown**; the observed roles are redraw triggers after state/navigation
  changes.

Observed callers of `0x48005578` (tick/poll path):

- `0x48004FAC` (`5cc000ef`) and `0x48004FE8` (`590000ef`). Nearby code at
  `0x48004FBC..0x48004FE4` reads/writes object flag bits, adjusts `andi` mask
  `192`, and calls `0x48004068`/`0x48007288`. Exact timer/event semantics are
  **Unknown**; `0x48005578` selects the periodic/compact or periodic/extended
  polling handler.

### 3.2 Compact/main status renderer `0x48005940`

At `0x48005940` (file `0x5940`), prologue `1101 ce06...`; clear call at
`0x5948..0x5954`:

```text
48005948: li a3,80       # 05000693
4800594c: li a2,160      # 0a000613
48005950: li a1,0        # 4581
48005952: li a0,0        # 4501
48005954: jal 480042a4   # clear 160x80
48005958: jal 48005914   # draw asset 234 (160x40) at (0,4)
4800595c: lui a0,0x3
48005960: addi a0,a0,390 # 0x3186
48005964: jal 48004088   # color/paint helper
48005968: li a0,2
4800596c: jal 480040d0   # select compact font2 (selector 2)
48005970: .insn 4, 0x76c7140b  # raw 0b 14 c7 76; likely obtain object in s0 (inferred)
48005974: lw a5,12(s0)   # state pointer
48005978: lbu a0,14(a5)  # state byte +14
4800597c: jal 48007648   # format integer into stack buffer
48005980..48005988: draw text at (10,3)
```

Then:

- `0x4800598C..0x480059A0` loads state byte `+7`
  (`0x598E: 0077c603 lbu a2,7(a5)`), executes custom words
  `0x5992` (`8b 97 1f 8b` = `.insn 4, 0x8b1f978b`) and `0x5996`
  (`5b 86 c7 0a` = `.insn 4, 0x0ac7865b`), and draws text at `(50,3)`.
- `0x480059A4..0x480059CC` loads state byte `+22`
  (`0x59A8: 0167c783 lbu a5,22(a5)`), executes custom `0x0627d45b`
  (`0x59AC`, raw `5b d4 27 06`), custom `0x778727ab` (`0x59B0`), loads
  `lbu a2,4(a5)` (`0x59B4: 0047c603`), executes custom `0x0cc6065b`
  (`0x59B8`, raw `5b 06 c6 0c`), adds `a2` to base `0x4801A624`
  (`0x59BC..0x59C4`), and draws text at `(120,3)`.
- `0x480059D0..0x480059DC` sets color `0xCE79` via `0x48004088`, then draws
  `L` from `0x1A640` at `(5,32)` and `R` from `0x1A644` at `(5,52)`
  (`0x59DC..0x5A00`).
- `0x48005A04`: `li a0,0`; `jal 0x48004548` -> full-screen rect/frame call
  `0x48004448(0,0,160,80)`.

### 3.3 Extended playback renderer `0x48005ADC`

`0x48005ADC` (file `0x5ADC`) contains the main existing playback screen. The
following is the observed instruction path, with custom words identified
exactly.

**Prologue/background/asset (`0x5ADC..0x5B10`)**

- `0x5ADC..0x5AE4`: stack prologue (`7179 d606 22d4 26d2 03212023`).
- `0x5AE8`: `.insn 4, 0x76c7140b` (raw `0b 14 c7 76`). It is followed by
  stores/loads using `s0` (`0x5AEC: li a5,100`, `0x5AF0: sb a5,1(s0)`;
  later `lw a5,12(s0)`, `lhu a5,18(s0)`, `lhu a0,22(s0)`), so the custom
  instruction is **inferred** to obtain the current screen/UI object in `s0`.
  Exact semantics are **Unknown**.
- `0x5AEC..0x5AF0`: sets object byte `+1 = 100` (`sb a5,1(s0)`, raw
  `a3 00 f4 00` at `0x5AF0`).
- `0x5AF4..0x5B10`: `li a0,232` (`13 05 80 0e`), `jal 0x48006A9C`
  (`7a5000ef`), loads `lhu a5,18(s0)`, descriptor width/height from `+0/+4`,
  source pointer `a4 = descriptor+12`, `x=0`, `y=0`, calls `0x48004368`.
  This draws the 86x16 asset 232 at `(0,0)` with object field `+18` as an
  extra draw/color parameter (exact parameter role inferred).

**Volume/label/value block (`0x5B14..0x5B84`)**

- `0x5B14..0x5B18`: `lhu a0,22(s0)` (`01645503`), `jal 0x48004088`
  (`d70fe0ef`) -> color/paint helper receives object field `+22`.
- `0x5B1C..0x5B20`: `li a0,2`; `jal 0x480040D0` -> select compact font2 (selector 2).
- `0x5B24..0x5B28`: `li a0,90` (`05a00513`); `jal 0x48004090`
  (`d68fe0ef`). Draws `VOL` from `0x1A6A0` at `(12,72)`:
  `0x5B34 li a1,72` (`04800593`), `0x5B38 li a0,12` (`00c00513`),
  `0x5B3C jal 0x48004C54` (`918ff0ef`).
- `0x5B40..0x5B44`: `li a0,0`; `jal 0x480040D0` -> select font0.
- `0x5B48..0x5B50`: `lw a5,12(s0)` state pointer; `lbu a0,14(a5)`
  (`00e7c503`); `jal 0x48007648` (`2f9010ef`) formats state byte `+14` into
  stack buffer at `sp+24`.
- `0x5B54..0x5B58`: `addi a0,sp,24`; `jal 0x48004258` (`f00fe0ef`) gets
  string width.
- `0x5B5C..0x5B70`: computes `y = 40 - (32 - width)/2` using arithmetic
  half-rounding:
  `li a1,32`, `sub a0,a1,a0`, `srli a1,a0,31`, `add a1,a1,a0`,
  `srai a1,a1,1`, `neg a1,a1`, `addi a1,a1,40`.
  For widths 20/30, this gives y=34/39; the x argument is fixed `8` at
  `0x5B7A` (`4521`).
- `0x5B74..0x5B7C`: `addi a2,sp,24`; custom `.insn 4, 0x3c05b5db` at
  `0x5B76` (raw `db b5 05 3c`); `li a0,8`; `jal 0x48004C54`
  (`8d8ff0ef`) draws the formatted value at `(8, y)` in font0.
- `0x5B80..0x5B84`: `li a0,0`; `jal 0x48004090` restores prior paint state.

**Format/sample label and filter (`0x5B88..0x5BD8`)**

- `0x5B88..0x5B8C`: `li a0,2`; `jal 0x480040D0` -> compact font2 (selector 2).
- `0x5B90..0x5B94`: state pointer; `lbu a2,7(a5)` (`0077c603`).
- `0x5B98`: `.insn 4, 0x8b1f978b` (raw `8b 97 1f 8b`); `0x5B9C`:
  `.insn 4, 0x0ac7865b` (raw `5b 86 c7 0a`). Then `0x5BA0 li a1,58`
  (`03a00593`), `0x5BA4 li a0,46` (`02e00513`), `0x5BA8 jal 0x48004C54`
  (`8acff0ef`) draws a string at `(46,58)`.
- `0x5BAC..0x5BB0`: state pointer; `lbu a5,22(a5)` (`0167c783`).
- `0x5BB4`: `.insn 4, 0x0827d45b` (raw `5b d4 27 08`);
  `0x5BB8`: `.insn 4, 0x76c7140b` (raw `0b 14 c7 76`).
- `0x5BBC..0x5BC2`: state pointer; `lbu a2,4(a5)` (`0047c603`); custom
  `.insn 4, 0x0cc6065b` at `0x5BC2` (raw `5b 06 c6 0c`).
- `0x5BC6..0x5BCE`: adds `a2` to base `0x4801A624` (`lui a5,0x4801a` /
  `addi a5,a5,1572` at `0x5BC6..0x5BCA`), `add a2,a2,a5` (`963e`).
- `0x5BD0..0x5BD8`: `li a1,58`, `li a0,114`, `jal 0x48004C54` draws filter
  text at `(114,58)`.

**Color restore and geometry/selection block (`0x5BDC..0x5CA8`)**

- `0x5BDC..0x5BE0`: `lhu a0,22(s0)` -> `jal 0x48004088` restores color.
- `0x5BE4..0x5BE8`: `li a0,0` -> `jal 0x480040D0` selects font0.
- `0x5BEC..0x5BF0`: `lbu s1,24(s0)` (`01844483`), `lbu s2,25(s0)`
  (`01944903`) read two object bytes into registers later consumed by the
  custom geometry sequence.
- `0x5BF4..0x5BF6`: `li a4,-1` (`577d`) and custom `.insn 4, 0x9eefb88b`
  (raw `8b b8 ef 9e`).
- `0x5BFA..0x5C0C`: sets up stack rect via `0x4800763C`:
  `a4=49` (`03100713` at `0x5BFA`), `a3=156` (`09c00693` at `0x5BFE`),
  `a2=3` (`460d` at `0x5C02`), `a1=70` (`04600593` at `0x5C04`),
  `a0=sp+8` (`00810513` at `0x5C08`), `jal 0x4800763C` (`231010ef` at
  `0x5C0C`). Stored struct: `(70,3)-(156,49)`.
- `0x5C10..0x5C14`: `lw a0,20(sp)` (=49), `lw s0,12(sp)` (=3),
  `add s0,s0,a0` (=52).
- `0x5C18..0x5C24`: `jal 0x480041A0` (screen width, inferred 160);
  `sub a0,s0,a0`; arithmetic sign correction (`srli`/`add`).
- `0x5C26..0x5C36`: five custom words in sequence:
  `0x5C26` `.insn 4, 0x4015345b` (`5b 34 15 40`),
  `0x5C2A` `.insn 4, 0x0824dd5b` (`5b dd 24 08`),
  `0x5C2E` `.insn 4, 0x0e34d75b` (`5b d7 34 0e`),
  `0x5C32` `.insn 4, 0x0214d15b` (`5b d1 14 02`),
  `0x5C36` `.insn 4, 0x9e0fb88b` (`8b b8 0f 9e`), followed by
  `j 0x48005CA8` at `0x5C3A` (`a0bd`).
  Exact custom semantics are **Unknown**; observed effects in context are
  selection/geometry preparation for the rate/format text blocks below.

**Alternative/rate table blocks**

- `0x5A14`: draws `COAX` (`0x1A660`) at `(68,58)` using `a1=58` (`0x5A1C`),
  `a0=68` (`0x5A20`), `jal 0x4C54` (`0x5A24`), then `j 0x48005BB8`
  (`0x5A28: b761`). This block is not reached by a visible standard branch in
  `0x5ADC`; it is an alternative target separated by the earlier `ret` at
  `0x5A12` and is **inferred** to be reached through a custom control-flow
  selector.
- `0x5C3C`: draws `COAX` (`0x1A660`) at `(68,58)` (`0x5C44 li a1,58`,
  `0x5C48 li a0,68`, `0x5C4C jal 0x4C54`), then `j 0x48005BB8` (`f69ff06f`
  at `0x5C50`). Inferred to be the coaxial-source branch selected by an
  earlier custom conditional/selector; exact selector semantics **Unknown**.
- `0x5C54`: loads base `0x4801A6FC` (sample-rate table) at `0x5C54..0x5C58`
  (`4801a7b7` / `6fc78793`), custom `.insn 4, 0x0f27895b` at `0x5C5C`
  (`5b 89 27 0f`), calls `0x48004258` at `0x5C64`, computes a position from
  stack rect fields (`lw a5,16(sp)`, `lw a4,8(sp)`, add/sub/sign),
  custom `.insn 4, 0x4015355b` at `0x5C7C` (`5b 35 15 40`), then calls
  `0x48004C54` at `0x5C80` (`a2=s2`, `a1=s0`, computed `a0`). Then sets
  `a0=90`/`jal 0x48004090` (`0x5C84..0x5C88`), draws `PCM` from `0x1A6A4` at
  `(40,46)` (`0x5C94 li a1,46`, `0x5C98 li a0,40`, `0x5C9C jal 0x4C54`), and
  sets `a0=0`/`jal 0x48004090` (`0x5CA0..0x5CA4`).
- `0x5CC4`: same geometry pattern with base `0x4801A6BC` (DOP table) at
  `0x5CC4..0x5CC8`, custom `0x0f27895b` at `0x5CCC`, width call at
  `0x5CD4`, custom `0x4015355b` at `0x5CEC`, draw at `0x5CF0`, then
  `0x4090(90)`, draw `DSD` from `0x1A6B0` at `(40,46)`, `0x4090(0)`, and
  jump to `0x5CA8` (`f91ff06f`).
- `0x5D1C`: same pattern with base `0x4801A6DC` (DSD table) at
  `0x5D1C..0x5D20`, custom `0x0f27895b` at `0x5D24`, width call `0x5D2C`,
  custom `0x4015355b` at `0x5D44`, draw at `0x5D48`, then `0x4090(90)`,
  draw `DSD` at `(40,46)`, `0x4090(0)`, jump to `0x5CA8` (`f39ff06f`).
- `0x5CA8`: `.insn 4, 0x76c7678b` (raw `8b 67 c7 76`), then standard
  `beqz a5,0x48005D74` (`63 84 07 0c` at `0x5CAC`). If nonzero:
  `0x5CB0 li a0,0`; `0x5CB4 jal 0x48004548` (`895fe0ef`) -> full-screen
  rect/frame; then epilogue/ret at `0x5CB8..0x5CC2`.
- `0x5D74`: `li a3,48` (`93 06 00 03`), `li a2,156` (`13 06 c0 09`),
  `li a1,2` (`93 05 20 00`), `li a0,36` (`13 05 40 02`), `jal 0x48004448`
  (`ec4fe0ef`) -> rectangle bounds `(36,2)-(156,48)`; then `j 0x5CB8`.

### 3.4 Wrappers around the extended renderer

- `0x48005A2C` (raw `41 11 06 c6...`): prologue; `li a0,232`; calls
  `0x48004098` (`0x5A34: e64fe0ef`); sets position args `a1=-1`, `a0=-1`
  (`0x5A38..0x5A3A`) and calls `0x480040AC` (`e70fe0ef`); calls `0x48005940`
  (`f01ff0ef`); returns. `0x48005D8C` is the same shape but calls
  `0x48005ADC` (`0x5DA0: d3dff0ef`).
- `0x48005A4C` (raw `41 11 06 c6...`): prologue; calls `0x48007280`
  (`02d010ef`) and saves result in `s0`; custom `0x76c7278b` at `0x5A5A`;
  masks custom result with `192` (`0x5A5E: 0c07f793`) and branches:
  `beqz -> 0x5A7C`; `beq 192 -> 0x5AA0`; otherwise custom `0x76c7178b`,
  increments byte at `[a5]` by 64 (`0x5A70..0x5A78`), computes a quotient
  via magic constant `0x51eb851f` / `srli 4` at `0x5A7C..0x5A88`, custom
  `0x9effa7ab`/`0x9e1fa78b`, and if condition at `0x5A96` reaches `0x5AD0`
  calls `0x48005710` (`c3dff0ef` at `0x5AD4`). At `0x5AA0..0x5ACC` it
  handles the `192` case: custom words, adds `200` to a counter
  (`0x5AAC: 0c878793`), compares (`bgeu`), and conditionally calls
  `0x48005940` (`0x5AB4: e8dff0ef`) and clears bits in object bytes.
  Exact custom meanings and timer units are **Unknown**; observed role is
  periodic/time-based status refresh.
- `0x48005DAC` has the same timer/selector structure but uses constant
  `0x10624dd3` (`lui a0,0x10625` / `addi a0,a0,-557` at
  `0x5DDC..0x5DE0`) with `mulhu` at `0x5DE4`, custom `0x3465255b` at
  `0x5DE8`, custom `0x9f1fe78b` at `0x5DEC`, compare with
  `0x5DF0`, custom `0x9eaff88b` at `0x5DF4`; in the `192` path it adds
  `200` to counter (`0x5E0C`) and if `bgeu` passes calls `0x48005ADC`
  at `0x5E14` (`cc9ff0ef`). This is the observed redraw path for the
  extended playback screen.

### 3.5 Observed state/object fields

All offsets below are direct loads/stores visible in standard instructions;
custom-instruction transformations around them are called out.

**Screen/UI object in `s0` (from custom `0x76c7140b` / related custom getters)**

| Offset | Access / evidence | Observed role | Status |
|---:|---|---|---|
| `+1` | `0x5AEC..0x5AF0`: `li a5,100; sb a5,1(s0)` | written constant 100 before backdrop | Observed write; semantic meaning Unknown |
| `+12` | `0x5974`, `0x5B48`, `0x5B90`, `0x5BAC`, `0x5BBC`: `lw a5,12(s0)` then byte loads | pointer to playback/audio state | Observed pointer; field meaning inferred |
| `+18` | `0x5AFC`: `lhu a5,18(s0)` passed to `0x48004368` | draw/tint parameter for asset 232 | Observed load; exact semantic Unknown |
| `+21` | `0x5560`/`0x5580`: `lbu a5,21(a5)` before wrapper branch | selects compact vs extended renderer | Observed; semantic name Unknown |
| `+22` | `0x5B14`/`0x5BDC`: `lhu a0,22(s0)` passed to `0x48004088` | color/paint parameter | Observed load; exact semantic Unknown |
| `+24`, `+25` | `0x5BEC`: `lbu s1,24(s0)`; `0x5BF0`: `lbu s2,25(s0)` | loaded before geometry/custom sequence and later used as text/geometry values | Observed reads; meaning Unknown because custom sequence intervenes |

**Playback/state object at `[screen_object+12]`**

| Offset | Access / evidence | Observed role | Status |
|---:|---|---|---|
| `+4` | `0x59B4` and `0x5BBE`: `lbu a2,4(a5)` then custom `0x0cc6065b`, add base `0x1A624` | filter-table selector | Observed byte used as filter label index; custom index scaling unknown |
| `+7` | `0x598E` and `0x5B94`: `lbu a2,7(a5)` then custom `0x8b1f978b`/`0x0ac7865b` | sample-rate/format text source for draw at `(50,3)`/`(46,58)` | Observed input; exact lookup semantics Unknown |
| `+14` | `0x5978` and `0x5B4C`: `lbu a0,14(a5)` into `0x48007648` | numeric value formatted for top status/draw at centered volume position | Observed numeric byte; value range 0..100 inferred from formatter and centered block |
| `+22` | `0x59A8` and `0x5BB0`: `lbu a5,22(a5)` then custom `0x0627d45b`/`0x0827d45b` | selector/control input before filter/format branch | Observed read; exact role Unknown (possibly source/format selector) |

### 3.6 String/table references (Observed exact bytes)

- `0x1A624`: `46 61 73 74 00` = `"Fast\0"` (ends `0x1A628`).
- `0x1A629`: `53 6C 6F 77 00` = `"Slow\0"` (ends `0x1A62D`).
- `0x1A62E`: `4C 4C 2F 46 00` = `"LL/F\0"` (ends `0x1A632`).
- `0x1A633`: `4C 4C 2F 53 00` = `"LL/S\0"` (ends `0x1A637`).
- `0x1A638`: `4E 4F 53 00` = `"NOS\0"` (ends `0x1A63B`).
- `0x1A63C..0x1A63F`: four zero bytes.
- `0x1A640`: `4C 00 00 00` = `"L\0"`; `0x1A644`: `52 00 00 00` =
  `"R\0"`.
- `0x1A660`: `43 4F 41 58 00` = `"COAX\0"`.
- `0x1A6A0`: `56 4F 4C 00` = `"VOL\0"`; `0x1A6A4`: `50 43 4D 00` =
  `"PCM\0"`; zero padding `0x1A6A8..0x1A6AF` (8 bytes); `0x1A6B0`:
  `44 53 44 00` = `"DSD\0"`; zero padding `0x1A6B4..0x1A6BB` (8 bytes).
- DOP table base `0x1A6BC`, 8-byte slots:
  - `0x1A6BC`: `20 44 4f 50 36 34 20 00` = `" DOP64 \0"`;
  - `0x1A6C4`: `44 4f 50 31 32 38 00 00` = `"DOP128\0\0"`;
  - `0x1A6CC`: `44 4f 50 32 35 36 00 00` = `"DOP256\0\0"`;
  - `0x1A6D4`: `20 20 20 20 20 20 00 00` = `"      \0\0"`.
- DSD table base `0x1A6DC`, 8-byte slots:
  - `0x1A6DC`: `" DSD64 \0"`; `0x1A6E4`: `"DSD128\0\0"`;
    `0x1A6EC`: `"DSD256\0\0"`; `0x1A6F4`: `"DSD512\0\0"`.
- Sample-rate table base `0x1A6FC`, ten 8-byte slots:
  `0x1A6FC " 44100 \0"`, `0x1A704 " 48000 \0"`,
  `0x1A70C " 88200 \0"`, `0x1A714 " 96000 \0"`,
  `0x1A71C "176400\0\0"`, `0x1A724 "192000\0\0"`,
  `0x1A72C "352800\0\0"`, `0x1A734 "384000\0\0"`,
  `0x1A73C "705600\0\0"`, `0x1A744 "768000\0\0"`.
  The table ends at `0x1A74C`; `0x1A74C` is immediately nonzero data
  (`8a f8 25 fd ...`).

## 4. `.insn` verification and decoder evidence

### 4.1 Why an ELF32 wrapper was used

Plain `objdump -D -b binary -m riscv:rv32 --adjust-vma=0x48000000` on the CPU
slice mis-decodes RV32 compressed `c.jal` (quadrant 1, funct3=001) as RV64
`c.addiw`. Example at file/virtual `0x55566` raw bytes `d9 21`:

```text
plain binary objdump:  48005566: 21d9  addiw gp,gp,22
ELF32 objdump:         48005566: 21d9  jal   48005a2c
```

The ELF32 wrapper was built with `/tmp/opencode/cpu32.s` containing:

```text
.section .text,"ax",@progbits
.incbin "/tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin"
```

compiled with:

```sh
clang --target=riscv32 -march=rv32imafc -c /tmp/opencode/cpu32.s -o /tmp/opencode/cpu32.o
objdump -D --adjust-vma=0x48000000 /tmp/opencode/cpu32.o > /tmp/opencode/cpu32.dis
```

Other confirmed RV32 `c.jal` instances relevant to the wrappers:
`0x48005586` (`21d9` -> `jal 0x48005a4c`), `0x480041C6` (`3589` ->
`jal 0x48004008`), and `0x4800456A` (`3df9` -> `jal 0x48004448`).

### 4.2 Vendor custom instructions and objdump long-`.insn` artifacts (Observed; semantics Unknown)

Two categories of non-standard encodings occur:

1. **4-byte custom words** whose low opcode bits are vendor custom encodings
   (observed low bytes include `0x0b` custom-0, `0x2b` custom-1, `0x5b`
   custom-2, `0x7b` custom-3, and `0x7f`). Non-`0x7f` custom words are decoded
   by objdump as `.insn 4, 0x...`; the 4-byte `0x7f`-opcode words are also
   custom instructions but stock objdump mislabels them as long `.insn`
   sequences as described below. Raw bytes are shown in the tables above and
   below.
2. **Stock objdump long-`.insn` artifacts.** The observed `0x7f`-opcode words
   are 4-byte custom instructions, not multiword instruction prefixes. Stock
   objdump interprets the `0x7f` low bits as a variable-length instruction and
   then mislabels subsequent ordinary instructions as `.insn 6/8/10/12/...`,
   swallowing them. Those swallowed bytes are real standard or compressed
   instructions and must not be treated as operand bytes of a long custom
   instruction. Explicit corrected examples:

| Virtual / file | Actual 4-byte custom word | Following real instructions (not long-insn operands) |
|---|---|---|
| `0x480042A4` / `0x42A4` | `0xad87077f` (raw `7f 07 87 ad`) | Standard branches at `0x42A8` (`0x04c55863`) and `0x42AC` (`0x04d5d663`); stock objdump's 10-byte `.insn` + `0x42AE addi s1,s1,21` boundary is wrong. |
| `0x4800488E` / `0x488E` | `0xc547147f` (raw `7f 14 47 c5`) | `lbu a2,0(s0)` at `0x4892` (`0x00044603`) and `lbu a4,12(a5)` at `0x4896` (`0x00c7c703`), then real code; stock objdump's 12-byte `.insn` swallows them. |
| `0x48004904` / `0x4904` | `0xc545967f` (raw `7f 96 45 c5`) | Real compressed/standard instructions at `0x4908` (`0x85ca`), `0x490A` (`0x854e`), and `jal` at `0x490C` (`0xc7dff0ef`); not operand bytes. |
| `0x48004922` / `0x4922` | `0xc4a7147f` (raw `7f 14 a7 c4`) | `lbu a2,0(s0)` at `0x4926` (`0x00044603`) and `lbu a4,12(a5)` at `0x492A` (`0x00c7c703`), then real code; not operand bytes. |
| `0x4800767C` / `0x767C` | `0xc6e7957f` (raw `7f 95 e7 c6`) | `addi a0,a0,48` at `0x7680` (`0x03050513`), `sb a0,1(a1)` at `0x7684` (`0x00a580a3`), and `sb zero,2(a1)` at `0x7688` (`0x00058123`); stock objdump's 12-byte `.insn` boundary is wrong. |

Also note 4-byte custom words at helper starts/inside `0x4C54`, `0x4838`,
`0x4588`, `0x4710`, `0x4448`, `0x4548`, `0x4088`, `0x4090`, `0x40D0`,
`0x41A8`, `0x41A0`, `0x42A4`, `0x4368`, `0x6A9C`, `0x7280`, and the target
region `0x5ADC..0x5E20`. They must not be patched as if they were ordinary
32-bit RISC-V instructions unless their exact boundaries and semantics are
verified. Do not repeat stock objdump's false multiword boundaries.

### 4.3 Target custom-instruction inventory (Observed raw bytes)

These are the observed 4-byte custom words (decoded as `.insn 4` entries) in
`0x48004C54..0x48004DA0` and `0x48005ADC..0x48005E20` from the ELF32
disassembly; each is a raw 4-byte little-endian word at the stated
virtual/file offset:

```text
0x48004C66  0x354aa7ab  (raw ab a7 4a 35)
0x48004C6A  0x43a7df5b  (raw 5b df a7 43)
0x48004C8A  0x3c09395b  (raw 5b 39 09 3c)
0x48004CB0  0x3c0629db  (raw db 29 06 3c)
0x48004CC0  0x3c04a4db  (raw db a4 04 3c)
0x48004CD2  0x3c05b5db  (raw db b5 05 3c)
0x48004CE2  0x3c04b4db  (raw db b4 04 3c)
0x48004CFA  0x9e0fb08b  (raw 8b b0 0f 9e)
0x48004CFE  0x76c7140b  (raw 0b 14 c7 76)
0x48005AE8  0x76c7140b  (raw 0b 14 c7 76)
0x48005B76  0x3c05b5db  (raw db b5 05 3c)
0x48005B98  0x8b1f978b  (raw 8b 97 1f 8b)
0x48005B9C  0x0ac7865b  (raw 5b 86 c7 0a)
0x48005BB4  0x0827d45b  (raw 5b d4 27 08)
0x48005BB8  0x76c7140b  (raw 0b 14 c7 76)
0x48005BC2  0x0cc6065b  (raw 5b 06 c6 0c)
0x48005BF6  0x9eefb88b  (raw 8b b8 ef 9e)
0x48005C26  0x4015345b  (raw 5b 34 15 40)
0x48005C2A  0x0824dd5b  (raw 5b dd 24 08)
0x48005C2E  0x0e34d75b  (raw 5b d7 34 0e)
0x48005C32  0x0214d15b  (raw 5b d1 14 02)
0x48005C36  0x9e0fb88b  (raw 8b b8 0f 9e)
0x48005C5C  0x0f27895b  (raw 5b 89 27 0f)
0x48005C7C  0x4015355b  (raw 5b 35 15 40)
0x48005CA8  0x76c7678b  (raw 8b 67 c7 76)
0x48005CCC  0x0f27895b  (raw 5b 89 27 0f)
0x48005CEC  0x4015355b  (raw 5b 35 15 40)
0x48005D24  0x0f27895b  (raw 5b 89 27 0f)
0x48005D44  0x4015355b  (raw 5b 35 15 40)
0x48005DBA  0x76c7278b  (raw 8b 27 c7 76)
0x48005DCC  0x76c7178b  (raw 8b 17 c7 76)
0x48005DE8  0x3465255b  (raw 5b 25 65 34)
0x48005DEC  0x9f1fe78b  (raw 8b e7 1f 9f)
0x48005DF4  0x9eaff88b  (raw 8b f8 af 9e)
0x48005E00  0x76c7678b  (raw 8b 67 c7 76)
0x48005E04  0x4047e8db  (raw db e8 47 40)
0x48005E08  0x770727ab  (raw ab 27 07 77)
0x48005E18  0x76c7178b  (raw 8b 17 c7 76)
```

Also `0x4800555C`/`0x4800557C`: `.insn 4, 0x778727ab` (raw
`ab 27 87 77`), and `0x48005A5A`/`0x48005A8A`/`0x48005A92`/`0x48005AB8`/
`0x48005E1C` in the timer/refresh selectors.

Observed contextual roles: custom words cluster around context-object
acquisition (`76c7140b`, `778727ab`), text/glyph setup (`3c05b5db`,
`354aa7ab`, `43a7df5b`), table/label selection (`8b1f978b`, `0ac7865b`,
`0cc6065b`), condition/branch selectors (`0827d45b`, `0f27895b`,
`76c7678b`), and time/geometry math (`3465255b`, `4015355b`). **Exact
semantics of every vendor custom opcode remain Unknown**; the roles above are
inferences from adjacent standard loads/stores and call arguments, not
verified CPU behavior.

## 5. Available CPU-section space and same-size patch feasibility

### Observed free/padding bytes

Search over the full CPU slice (`0x00000..0x568B5`) for zero runs >= 16 bytes
found the following large contiguous regions (file offsets):

| Range | Length | Context |
|---|---:|---|
| `0x000C1..0x00FFF` | 3903 bytes | Follows boot/preamble stub ending at `0x00C0` (`0x00C0` is `00` after `ret` at `0x00BA` etc.); zero fill before code window `0x1000`. |
| `0x191EB..0x19FFF` | 3605 bytes | Zero fill at end of declared code window `0x1000..0x19FFF`; immediately before `0x1A000` data (`ff ff ff ff...`). |
| `0x1A300..0x1A33B` | 60 bytes | Later data region; context bytes around `0x1A2E0` are nonzero; not verified as unused by cross-references. |
| `0x1A56C..0x1A593` | 40 bytes | Later data region; adjacent bytes nonzero; not verified as unused. |
| `0x1A63C..0x1A63F` | 4 bytes | Alignment padding after filter strings. |
| `0x1A6A8..0x1A6AF` | 8 bytes | Alignment padding between `PCM` and `DSD`. |
| `0x1A6B4..0x1A6BB` | 8 bytes | Alignment padding between `DSD` and DOP table. |
| `0x1EAC1..0x1EAC3` | 3 bytes | Gap between font1 table end and font0 header. |

Other reported zero runs inside `0x1AF6C..0x203DB` are mostly zeros inside
glyph bitmaps, not free space. The target string/table block
`0x1A624..0x1A74B` has no free contiguous region beyond the small alignment
gaps listed above; `0x1A74C` is immediately nonzero data.

### Feasibility / blockers

**No CPU-section size or code/string-space blocker exists for the adapted
four-row v4 layout.** The two large zero caves (`0x00C1..0x0FFF` and
`0x191EB..0x19FFF`) provide 3903 + 3605 zero bytes inside the same
`0x568B6`-byte CPU section, enough for new ASCII labels (`AUDIO`, `RATE`,
`BIT DEPTH`, `GAIN`, `16/24/32-BIT`, `--`; labels are strings, not glyph
bitmaps), helper functions, and rendered-layout code (final payload 1206
bytes in the `0x191EB..0x19FFF` cave). `0x191EB..0x19FFF` lies inside the
header-declared code window and is the cleanest same-size code cave. New
strings could also be placed in `0x00C1..0x0FFF`, but that cave is outside the
`0x1000..0x19FFF` code-region metadata and lies in the boot/preamble area; its
runtime execution is **Unknown** and should be treated as a risk until
validated. Reusing the existing string tables is possible only for existing
labels (`VOL`, `PCM`, `DSD`, `COAX`, filter labels, rate/DOP/DSD entries);
labels not present as ASCII (`AUDIO`, `RATE`, `BIT DEPTH`, `GAIN`,
`16-BIT`/`24-BIT`/`32-BIT`, `--`) must be added to a cave or another unused
region. Note that UTF-16LE strings elsewhere (for example `Gain` at `0x21048`,
`Class H` around `0x21726`) are not directly consumable by the 8-bit ASCII
text helper without a conversion/wrapper and are not contiguous ASCII string
literals.

**Non-space constraints/risks:**

1. **Geometry/font constraint (design blocker, not a section-size blocker):**
   observed fonts are fixed 20x20 cells (font0/font1) and a compact 8x16
   cell (font2, selector 2), with no scaling/rotation helper. 160x80 cannot
   reproduce the earlier mockup's tiny labels, large values, and six visual
   text lines simultaneously; the concrete adapted four-row layout is given
   in section 6. Labels such as `GAIN / AMP MODE` (width 163) and
   `DAC Analog PS` (129) exceed available columns at 160 pixels and are
   abbreviated to `GAIN`/`Gain value` or replaced with a placeholder/short
   string in the implemented layout.
2. **Custom-instruction boundary constraint:** the existing renderer and
   helpers contain vendor custom 4-byte instructions (including `0x7f`-opcode
   words that stock objdump mislabels as long `.insn` with following real
   instructions swallowed) whose semantics are Unknown. Any patch must
   preserve instruction boundaries and avoid modifying bytes inside custom
   instructions; a same-size patch should reuse existing helper entry points
   or replace only verified standard instruction sequences / redirect
   verified standard calls to code in a zero cave. A full rewrite of `0x5ADC`
   that changes custom-control-flow blocks is not safe without runtime/ISA
   semantics validation.
3. **State-data constraint (Group 2 dependency):** bit depth and active
   gain/amp mode sources are not established by this renderer map; they are
   outside Group 1. The renderer only exposes observed state bytes `+4`, `+7`,
   `+14`, `+22` and screen-object fields listed above. The layout can reserve
   explicit placeholder cells (`--`) for unavailable values; field hook
   location must come from the Group 2 state map.
4. **Checksum/model requirement:** because the CPU section begins at file
   offset 0, any same-size byte changes alter the CPU section checksum stored
   at file offsets `44..47` (`0x2C..0x2F`; stored value `0x021738E6` in the
   original image). The patch tooling must update that checksum field and
   revalidate the container without moving `MOD` or changing section sizes.
   This is a repacking requirement, not a layout blocker.

**Conclusion:** same-size in-place CPU-section patch is feasible from a
space/geometry perspective using `0x191EB..0x19FFF` as a code/label cave and
the adapted coordinates below, subject to preserving/validating custom
`.insn` instructions and resolving Group 2 field sources. No section-size
extension or `MOD` relocation is required.

## 6. Historical v4 adapted four-row layout on 160 x 80 (superseded by v5 in section 7)

> Historical record for the archived `linux-flasher-and-playback-ui-fix`
> change. The current compact-font v5 layout and candidate are documented in
> section 7 and `analysis/playback-info-patch.md`.

The approved v4 mockup (`analysis/playback-info-screen-mockup-v4.svg` and
`.png`) and the patch renderer use **four** 20x20 font1 rows with cell origins
`y=0,18,36,54`, replacing the cramped v3 five-row layout and the malformed
`PLAYBACK` header. Font1 is selected via font selector `1` (`0x480040D0(1)`),
glyph table `0x1AF6C`, stride 61; margins are `x=4` left and `x=156` right
(usable width 152). Every displayed glyph is a verified font1 glyph with ink
inside cell rows `3..16` (space has no ink; lowercase filter glyphs occupy
rows `5..16`/`7..16`; `-` row `11`), so all adjacent ink bands are separated
even though adjacent 20px cell boxes overlap by 2 rows. No descenders and no
malformed `Y`/`K` glyphs are used.

| Row | Cell origin (x, y) | Visible ink rows | Content and x coordinates | Worst-case width / gap check |
|---:|---|---|---|---|
| 0 (header/status) | `x=4, y=0` | `3..16` | `AUDIO` at `x=4` (w59) muted, replaced by `COAX` at `x=4` (w51) pale blue when config+22==2; format `PCM`/`DSD`/`--` at `x=68` pale blue (w40/36/20); filter label from existing table `0x1A624` right-aligned to `x=156` muted: `Fast` x=123 (w33), `Slow`/`NOS` x=117 (w39), `LL/F` x=122 (w34), `LL/S` x=121 (w35), `--` x=136 (w20) | token max end `4+59=63` < format start 68 (gap 5); format max end `68+40=108` < filter min start `156-39=117` (gap 9); filter right edge 156 |
| 1 (labels) | `x=4, y=18` | `21..34` | `RATE` at `x=4` (w44) muted; `BIT DEPTH` right-aligned at `x=156-89=67` muted | `4+44=48` < 67 (gap 19); `BIT DEPTH` ends 156 |
| 2 (main values) | `x=4, y=36` | `39..52` | sample-rate/DOP/DSD string from existing tables (`0x1A6FC`/`0x1A6BC`/`0x1A6DC`) at `x=4` warm white (PCM w60; DOP w69,69,69,30; DSD w66; `--` w20); bit-depth value `16-BIT`/`24-BIT`/`32-BIT` (w56) right-aligned at `x=100` amber, or `--` (w20) at `x=136` | rate max end `4+69=73` < bit-depth min start 100 (gap 27); bit-depth right edge 156 |
| 3 (bottom labels/values) | `x=4, y=54` | `57..70` | `GAIN` at `x=4` (w45) muted; gain value at `x=54` warm white (`L` w9 / `M` w17 / `H` w14 / `--` w20); `VOL` at `x=88` (w36) muted; volume value right-aligned to `x=156` warm white (`0`..`9` x=146 w10; `10`..`99`/`--` x=136 w20; `100` x=126 w30) | `GAIN` end 49 < value x54 (gap 5); gain max end `54+20=74` < `VOL` x88 (gap 14); `VOL` end `88+36=124` < min volume start 126 (gap 2); right edge 156 |
| rules | `y=17` and `y=53`, 1 px | 1px rows `17` and `53` | horizontal rules half-open `(4,17)-(156,18)` and `(4,53)-(156,54)` with divider color `0x2943` | inside blank gaps: row0 ink ends 16 / row1 ink starts 21; row2 ink ends 52 / row3 ink starts 57; no ink overlap |
| volume bar | `y=74..77` (4 px), `x=88..155` | bar rows `74..77` | background `x=88..155`, width 68, color `0x2103`; filled width `floor(68*value/100)` starting x=88, amber `0xFD80` (value 72 -> 48 px fill x=88..135); 1 px segment cuts at x=105, 122, 139 color background `0x0821` | 3 px gap after row3 ink ends 70 (rows 71..73 blank); 2 px bottom margin (rows 78..79); aligns right edge x=156 |

Additional v4 details:

- **Preserved behavior:** row-0 `AUDIO` vs `COAX` preserves the existing
  source condition `config+22==2` (COAX keeps its original pale-blue color;
  `AUDIO` is muted); format/filter/rate/bit-depth/GAIN/volume selection,
  placeholder `--`, navigation/wrappers, frame/color restore, header/MOD/audio
  bytes, and all existing helpers are unchanged.
- **Volume value/bar source:** existing state byte `+14` formatted with
  `0x48007648` (font1 widths 10/20/30 for 1/2/3 digits) and bar width from
  the same value; unavailable or `>100` shows `--` at x=136 and empty bar.
  Unlike v3, the value now shares row 3 at `y=54` with `VOL` at `x=88`.
- **Sample-rate/format source:** existing table selection at
  `0x1A6FC`/`0x1A6BC`/`0x1A6DC` and strings `PCM`/`DSD`/`COAX`/`VOL`/filter
  labels remain unchanged in the firmware; only placement moved into row 0
  (`x=68` for format, `x=4` for AUDIO/COAX token, right edge for filter).
- **Glyph/width evidence:** all widths above were measured from the raw font
  table advance bytes at `0x1AF6C + (ASCII-32)*61`; the complete used glyph
  set contains neither `Y` nor `K`, the `PLAYBACK` literal is removed from
  cave strings, and all font1/font0 glyph bytes remain unchanged in the
  candidate. Worst-case boxes per row were checked both statically and via
  emulated RV32 draws in `tests/test_playback_info_patch.py`.
- **Mockup:** `analysis/playback-info-screen-mockup-v4.svg` (960x480 viewBox
  160x80, crisp edges, flat `#070605` near-black, warm-white `#f3ebdd`,
  amber `#ffb000`, pale-blue `#b9d9e8`, muted `#8a8172`, divider `#2f281e`,
  bar background `#242018`; no glow/gradients/rounded cards/icons) is
  rendered to `analysis/playback-info-screen-mockup-v4.png` (960x480 RGB)
  for the representative state AUDIO / PCM / Fast / 96000 / 24-BIT / H / 72
  with a 48 px amber bar fill (and the three 1 px segment cuts).
- **Generated patch summary:** final candidate SHA-256
  `5dbe031a9509461db1da8bbfde845e5ca88a4a4f438a69c376ea264876b787a0`,
  code SHA-256
  `f6489271819956a173771a9b74d5ab7ba82935f44c06113f006a8952dfa4d356`,
  cave payload `0x191EC..0x196A1` (1206 bytes), 289 cave words (1156 bytes),
  CPU checksum `0x021738E6` -> `0x02189CF8`, manifest 11 operations / 111
  changed ranges / 1086 changed offsets. Exact string offsets and bytes are in
  `analysis/playback-info-patch.md` section 4.2.

## 7. Compact font2 v5 analysis and volume-screen handling (change `compact-playback-ui-volume-stay`)

### 7.1 Verified compact font2 behavior (task 1.1)

Observed facts from raw bytes of `DC04U_3.76_firmware/DC04U_V3.76.bin` and the
helper disassembly (`0x40D0`, `0x4138`, `0x41A8`, `0x4258`, `0x4838`,
`0x4588` 1bpp blitter, `0x4C54`):

- Selector `2` in `0x480040D0` takes the branch at `0x40D6`
  (`nds.beqc a0,2,0x4138`) to helper `0x48004138`. The helper writes
  context `+8 = 0x4801A9B4` (table), `+12 = 16`, `+13 = 8`, `+14 = 16`;
  raw bytes `46 c1` (`li a3,16`), `23 86 d7 00` (`sb a3,12(a5)`), table
  address setup at `0x4142..0x414A`, `21 47` (`li a4,8`), `23 86 e7 00`
  (`sb a4,13(a5)`), `23 97 d7 00` (`sh a3,14(a5)`), `ret`.
- **Coverage:** table `0x1A9B4` has exactly 91 glyph entries of 16 bytes
  (`0x1A9B4 + 91*16 = 0x1AF64`), matching ASCII 32 (`space`) through 122
  (`z`) inclusive; `0x1AF64` is the font1 `FONT` header. Selector-2
  `draw_glyph` still uses the shared `char-32 <= 480` guard, so callers must
  restrict displayed characters to ASCII 32..122 (all v5 strings are in
  this range).
- **Cell/advance:** glyphs are 8 columns wide and 16 rows tall. `char_width`
  `0x41A8` branches at `0x41BC` (`nds.beqc a5,2,0x41F0`) when the current
  font selector is `2`, and returns constant `8` (`0x41F0: li a0,8; ret`).
  Space therefore also advances 8 pixels; `string_width` `0x4258` sums
  `char_width` over bytes, so every selector-2 string has width
  `8 * len(s)` and there is no extra tracking.
- **Bitmap orientation:** for a glyph entry bytes `b[0..15]`, pixel column
  `x` (0..7) is bit `y` of `b[x]` for rows `y=0..7` and bit `y-8` of
  `b[x+8]` for rows `y=8..15` (two 8x8 column-major planes: low byte plane
  for rows 0..7, high byte plane for rows 8..15). Example `A` at
  `0x1ABC4`: columns `00 e0 f0 18 18 f0 e0 00` / `00 0f 0f 01 01 0f 0f 00`
  decode to a readable 8x16 `A` with ink rows `3..11`; `P`, `V`, `0`, `-`,
  `a`, `z` decode consistently as printed ASCII. `draw_glyph` selector-2
  path `0x48D0..0x4914` calls `char_width`, computes glyph address
  `0x1A9B4 + (char-32)*16`, calls the 1bpp blitter `0x4588` (`jal` at
  `0x490C`; `0x4710` is the 8bpp font0 blitter used by the other branch),
  and stores advance `8`.
- **Ink bounds:** all 90 non-space table glyphs have ink; the whole table
  spans ink rows `1..14` (lowercase/descenders). The v5 display set (cave
  labels, `PCM`/`DSD`, `--`, filters, rate/DOP/DSD entries, bit depths,
  gains, digits) uses rows `3..11`, except `/` in `LL/F`/`LL/S` which adds
  row `12`; `--` has ink only at row `7`. No used glyph exceeds columns
  `0..7` of its 8-pixel cell. Space glyph bytes are all zero.
- **Unknown:** hardware rendering of selector 2 was not re-tested live in
  this static task; blitter `0x4588` internals are not needed for the
  layout, which is verified from raw glyph bytes and the helper contract.

### 7.2 Volume key handlers, OSD call sites, and safe retarget plan (task 1.2)

Observed UI state and call flow (raw bytes + disassembly, no runtime
assumption):

- UI state byte at `0x114394` (`state+0`): bits `0..2` select the UI mode.
  Mode `3` is written after playback/status redraws (`0x4EDC`, `0x4F54`,
  `0x5010`, `0x6900`, `0x6988`, `0x69F8` around `0x5558` wrapper calls);
  mode `4` is written only at `0x517A` and `0x5192` after `0x77B0` opens the
  volume screen; mode `6` is written at `0x4F20`/`0x4F74`. Bit `3` (`0x08`)
  is an activity/wake flag set after redraws and key handling (`0x4EE8`,
  `0x5000`, `0x514C`), and cleared in error/current paths at `0x4F98` and
  `0x5110`. Mode `3` identifies the playback/status screen; mode `4`
  identifies the original volume OSD screen.
- Key handler `0x502C` (called from main loop `0x2508`) gets key code via
  `0x7348`; key codes `10` = volume up and `11` = volume down (compared at
  `0x7808`/`0x780C`). With mode `>2`, the bit-3 branch at `0x506A`/`0x506E`:
  mode `3` branches to `0x50A4` (`jal 0x5598`, where `0x5598` is just
  `ret`) then generic key handling at `0x50A8`; mode `4` calls `0x77F8` at
  `0x5088`; mode `5` calls `0x7168`; mode `6` calls `0x69AC`.
- Generic key handling `0x50A8..0x5164`: keys `10`/`11` branch to `0x5130`.
  At `0x5130` the state byte is reloaded; if bit 3 is clear it checks mode
  and takes `0x516C` when mode `!=4`; if bit 3 is set it takes `0x5154`
  and `0x5184` when mode `!=4`. Both `0x516C` and `0x5184` are `jal x1,
  0x77B0`; `0x77B0` calls `0x76AC(1)` (full-screen volume screen) and the
  callers then write mode `4` (`0x517A`/`0x5192`). Mode `4` instead skips
  opening at `0x5160` (`jal 0x73EC`, key consume).
- `0x76AC(0)` is the framed volume-OSD redraw path (builds rect via
  `0x763C`, uses asset `235`, font1, formats volume, draws text; returns
  without the full-screen clear path). `0x76AC(1)` is the full-screen
  volume screen path (fills `0,0,160,80`, draws asset/volume text); its
  direct callers are `0x77B0` (`jal 0x76AC` at `0x77B8`) and `0x77C4`
  (`jal 0x76AC` at `0x77D8`, periodic refresh path).
- `0x77F8` is reached only from `0x5088` (mode `4` + bit 3). It calls
  `0x7348`, loads config pointer from `[0x1143A0]` (`state+12`) with
  `lwgp s0,0x1143a0` at `0x7804`, and branches on key `10` -> `0x7818`
  and key `11` -> `0x7848`:
  - `0x7818`: `lbu a5,14(s0)`; `0x781C` `nds.beqc a5,100,0x7828` clamps at
    100; `0x7820` increments; `0x7824` zero-extends; `0x7828` stores to
    `config+14`; `0x782C li a0,0`; `0x7830 jal x1,0x76AC` (call bytes
    `ef f0 df e7`), then `0x7834 li a1,1`; `0x7838 lbu a0,14(s0)`;
    `0x783C jal 0x5FE0` (apply); `0x7840 jal 0x73EC` (consume key).
  - `0x7848`: `lbu a0,14(s0)`; if zero skip decrement (`0x784C`), else
    decrement/zero-extend; `0x7854 sb a0,14(s0)`; `0x7858 li a1,1`;
    `0x785C jal 0x5FE0`; `0x7860 li a0,0`; `0x7864 jal x1,0x76AC` (bytes
    `ef f0 9f e4`); `0x7868 jal 0x73EC`.
- Therefore retargeting only `0x7830`/`0x7864` fixes repeated-key OSD
  redraws while mode `4` is active, but **does not** stop the first volume
  key on the playback screen (mode `3`) from opening the full volume
  screen through `0x77B0` at `0x516C`/`0x5184`. A safe patch needs both the
  redraw gate and the open gate.

Planned minimal retarget (implemented in Group 2):

- Keep `0x5FE0` (volume/audio apply), `0x73EC` (key consume), clamps
  `100`/`0`, config pointer load, and all other screens/helpers unchanged.
- Replace `0x7830` and `0x7864` (`jal x1,0x76AC`) with `jal x1,
  VOL_REDRAW_STUB` in the cave. The stub checks `state[0]&7`:
  - `==3` (playback screen active): calls existing `0x5558` wrapper
    (which selects compact/extended via config+21 and reaches the patched
    renderer) and returns; does not call `0x76AC`.
  - `!=3` (including mode `4` volume OSD from another screen): sets
    `a0=0` and tail-jumps original `0x76AC`, preserving the original
    framed volume OSD behavior.
- Replace `0x516C` and `0x5184` (`jal x1,0x77B0`, bytes `ef 20 40 64` /
  `ef 20 c0 62`) with `jal x1, VOL_OPEN_STUB`:
  - `state[0]&7 ==3`: call existing `0x77F8` (which performs clamp,
    config+14 update, its `0x76AC` calls now hit the redraw gate above,
    `0x5FE0` apply, and `0x73EC` consume); if state bit 3 was clear, call
    `0x4068` and set bit 3 to match the original wake path; then jump to
    the `0x502C` epilogue at `0x5164` so mode `3` is not overwritten to
    `4` and no second key consume is needed.
  - other modes: tail-jump original `0x77B0` with caller `ra` unchanged,
    preserving original volume-screen open and subsequent mode `4` write.
- Both stubs use only caller-saved `t` registers; `VOL_REDRAW_STUB` saves
  and restores `ra` around the `0x5558` call, and `VOL_OPEN_STUB` relies
  on existing callee-saved register ABI. No state/config layout, audio,
  DSP, MOD, or screen-mode values other than the guarded mode-3 branch are
  changed. Static verification covers mode `3` playback vs other modes;
  runtime hardware behavior remains unverified here (no hardware access).

## 8. Evidence ledger

| Evidence item | Command / method | Result |
|---|---|---|
| Firmware SHA-256 | `sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin` | `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |
| CPU slice SHA-256 | `sha256sum /tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin` | `c822422e024e26f32431b7301753c5fa41b13860bb10043f5e8f4d1ce8cb5119` |
| Parse/validator | `python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json` | `valid: true`; sections `CPU 0x568b6 stored 0x21738e6`, `MOD 0x179d0 stored 0x0acfc34`, `PBK`/`EXT` size 0 (matches `analysis/firmware-image.md`) |
| Correct RV32C decode | `/tmp/opencode/cpu32.s` with `.incbin` of CPU slice; `clang --target=riscv32 -march=rv32imafc -c`; `objdump -D --adjust-vma=0x48000000 /tmp/opencode/cpu32.o` | Correct `c.jal` at `0x55566` (`21d9` -> `jal 0x48005a2c`); plain binary objdump misdecoded as `addiw gp,gp,22` |
| Renderer disassembly | `objdump -D --adjust-vma=0x48000000 --start-address=0x48005558 --stop-address=0x48005e20 /tmp/opencode/cpu32.o` | Verified wrappers, call sites, coordinates, custom `.insn` inventory in section 4.3 |
| Helper disassembly | `objdump` ranges `0x48004000..0x48004980`, `0x48004c54..0x48004da0`, `0x48006a9c..0x48006ad8`, `0x48007280..0x480072b0`, `0x4800763c..0x480076c0` | Verified text/glyph/blitter/font/asset/rectangle/number helper bytes and arguments |
| Font/string/table extraction | Python reads of `/tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin` at `0x1AF64/0x1AF6C`, `0x1EAC4/0x1EACC`, `0x1A9B4` (selector-2 compact table), `0x1A604`, `0x1A624..0x1A74B`, `0x203DC..0x29955`, plus `0x4138` helper bytes | Verified headers, 61/401-byte strides, compact 8x16 table/context fields (`+12=16`,`+13=8`,`+14=16`), fixed 8-px advance, glyph ink metrics, exact string starts/widths, RESD directory/descriptors (232/233/234) |
| Resource descriptors | Python reads + disassembly `0x48006a9c..0x48006ad8` | Asset 232: `0x27E2E`, 86x16, pixels `0x27E3A`; 233: `0x288FA`, 160x13, pixels `0x28906`; 234: `0x29946`, 160x40, pixels `0x29952` |
| Free-space scan | Python scan for zero runs >=16 over CPU slice | `0x00C1..0x0FFF` 3903 zero bytes; `0x191EB..0x19FFF` 3605 zero bytes; small gaps listed in section 5; target string block ends at `0x1A74B`, next byte `0x1A74C` nonzero |
| Same-size patch assessment | Geometry/width calculations + zero-run inventory + `.insn` boundary check | Adapted layout fits 160x80 at coordinates above; no space/section-size blocker; custom semantics/Group 2 fields and checksum update are the constraints |
| v4 glyph/width verification | Python reads of raw font1 table `0x1AF6C` for all displayed strings/values; decode bitmap ink rows and advance bytes | Used glyph set excludes malformed `Y`/`K`; all non-space used glyphs have ink rows within `3..16`; exact widths: `AUDIO`59, `COAX`51, `PCM`40, `DSD`36, `--`20, `RATE`44, `BIT DEPTH`89, `GAIN`45, `VOL`36, `16/24/32-BIT`56, filters 33/39/34/35/39, rate 60/69/66, volume 10/20/30; worst-case row gaps 5/9, 19, 27, 5/14/2 px |
| v4 candidate/manifest | `PYTHONDONTWRITEBYTECODE=1 python3 tools/playback_info_patch.py DC04U_3.76_firmware/DC04U_V3.76.bin --temp-root /tmp/opencode --json`; manifest verify CLI; parser JSON | Output `5dbe031a9509461db1da8bbfde845e5ca88a4a4f438a69c376ea264876b787a0` (621008 bytes); code SHA `f6489271819956a173771a9b74d5ab7ba82935f44c06113f006a8952dfa4d356`; cave payload 1206 bytes `0x191EC..0x196A1`; CPU checksum `0x021738E6` -> `0x02189CF8`; 11 operations, 111 changed ranges, 1086 changed offsets; `matches_manifest: true`, `parser_valid: true`, original/updater SHA-256 unchanged |
| v4 cave disassembly | `objdump -D -b binary -m riscv:rv32 --adjust-vma=0x480191ec /tmp/opencode/playback-v4-cave-code.bin` (1156-byte cave code extracted from fresh candidate) | 289 standard RV32I/M words; 0 `.insn`/compressed words; opcode set `{0x03,0x13,0x23,0x33,0x37,0x63,0x67,0x6F}` |
| v4 mockup | SVG hand-authored; `magick -background none RSVG:analysis/playback-info-screen-mockup-v4.svg -alpha off PNG24:analysis/playback-info-screen-mockup-v4.png` | 960x480 SVG/PNG (RGB), four rows, representative AUDIO/PCM/Fast/96000/24-BIT/H/72, rules y17/y53, bar y74..77 with segments x105/122/139; flat palette, no glow/gradients/rounded cards/icons |

### Repository files changed

- Current Group 3 playback UI update writes `tools/playback_info_patch.py`,
  `tests/test_playback_info_patch.py`, `analysis/playback-ui-map.md`,
  `analysis/playback-info-patch.md`, and
  `analysis/playback-info-screen-mockup-v4.svg`/`analysis/playback-info-screen-mockup-v4.png`.
- No changes were made to `tasks.md`, firmware originals, updater, README, or
  evidence index by this task. Temporary disassembly/candidate artifacts remain
  under `/tmp/opencode/` outside the repository; originals keep SHA-256
  `fc8914cb...af851ed` (firmware) and `13fdb9cf...b4778c` (updater).
