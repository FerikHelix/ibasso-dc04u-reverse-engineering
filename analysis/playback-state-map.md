# DC04U v3.76 Playback State and Audio-Field Map

Scope: static, offline mapping for OpenSpec change `add-playback-info-screen`
(Group 2 tasks 2.1 and 2.2). This report covers the playback-state fields
consumed by the existing renderer, the nested settings/config structure, the
UAC/stream-format state, bit-depth handling, and the active gain/amp command
paths. No original firmware or updater file was modified, no updater was run,
no hardware was accessed, and no task checkbox was changed. Only this file was
written.

Classification used throughout:

- **Observed**: read directly from firmware bytes, a decoded instruction, or a
  raw table entry at the cited offset.
- **Inferred**: a behavior or meaning deduced from observed instructions/data
  and stated with its basis; not a runtime observation.
- **Unknown**: not established by the static evidence, with a concrete next
  static probe where relevant.

## Source, address mapping, and disassembly caveats

| Item | Value |
|---|---|
| Original image | `DC04U_3.76_firmware/DC04U_V3.76.bin` |
| Image SHA-256 | `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |
| CPU section | file offset `0x000000`, size `0x568B6`, load virtual address `0x48000000` |
| CPU slice inspected | `/tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin` |
| CPU mapping | for `0x48000000 <= VA < 0x480568B6`, file offset = `VA - 0x48000000` |
| Low-RAM copy | `0x100000..0x100588` is copied from CPU file `0x53E40..0x543C8` by `0x4800A10C..0x4800A13C` (`a0=0x100000`, `a1=0x48053E40`, size `0x588`, call `0x80318`) |
| Gain table example | RAM `0x1004D8` maps to CPU file `0x54318` (`0x53E40 + 0x4D8`) |

All addresses below are virtual addresses unless marked `file`. For CPU-section
addresses, the file offset is also listed in the evidence tables. Low-RAM
objects (`0x10D...`, `0x114...`, `0x100...`) are runtime RAM addresses; their
initial contents are not raw bytes at a direct firmware-file offset. Writes and
reads of those objects are therefore cited through the code that accesses them
or through the observed copy source.

Disassembly note: GNU objdump 2.47 misdecodes the RV32 compressed instruction
`c.jal` as an RV64 `c.addiw` in this image (for example the bytes `6d 35` at
`0x48003302`), and leaves Andes custom words as `.insn`. The findings below
resolve those words with the Andes V5/LLVM instruction definitions. In
particular, `nds.addigp/lwgp/lbugp/sbgp/swgp` use `GP` (`x3`) =
`0x00100C28`, established at `0x48001020..0x48001024`:

```text
48001020: b8100197  auipc gp,0xb8100
48001024: c0818193  addi  gp,gp,-1016    # 0x100c28
```

`nds.lea.w` computes `rs1 + rs2*4`, `nds.lea.h` computes `rs1 + rs2*2`, and
`nds.lea.d` computes `rs1 + rs2*8`; `nds.bfos`/`nds.beqc`/`nds.bnec` and the
`nds.bbs`/`nds.bbc` bit branches were decoded from the same instruction set.
The temporary decoder used for quoted disassembly was `/tmp/opencode/clean_dis.py`
(invoked as `python3 /tmp/opencode/clean_dis.py <start> <end>`).

---

## 1. Renderer-consumed playback state (task 2.1)

### 1.1 Global playback/UI state base `0x114394`

The existing playback renderer `0x48005ADC..0x48005D88` (file
`0x5ADC..0x5D88`) obtains its state base at `0x48005AE8` (file `0x5AE8`):

```text
48005AE8: 76c7140b  nds.addigp s0,0x1376c -> 0x114394
```

With `GP=0x100C28`, `0x100C28 + 0x1376C = 0x114394`. The pointer to the nested
settings/config block is stored at state `+0x0C` (`0x1143A0`) and is set during
initialization `0x48006390` (file `0x6390`):

```text
48006396: 0010d7b7  lui       a5,0x10d
4800639a: 00f8d78b  nds.addigp a5,0xc80f -> 0x10d437
4800639e: 76f74c2b  nds.swgp  a5,0x13778 -> 0x1143a0
```

Raw bytes at file `0x6396` (12 bytes through `0x63A1`) are
`b7 d7 10 00 8b d7 f8 00 2b 4c f7 76`. Thus the config base is **`0x10D437`**
(Observed), and state `+0x0C` = `0x1143A0` is a 4-byte pointer to it
(`state_base + 0x0C = 0x1143A0`; `state_base + 0x10 = 0x1143A4`).

### 1.2 State fields read or written by the renderer

The renderer's complete body `0x48005ADC..0x48005D88` was inspected. Its
state/config accesses and uses are:

| State/global field | Address | Size | Observed read/write site and raw evidence | Use in renderer | Status |
|---|---|---:|---|---|---|
| `state+0x01` | `0x114395` | byte | Written `100` at `0x48005AF0` (`a3 00 f4 00`: `sb a5,1(s0)` after `li a5,100` at `0x48005AEC`); read at `0x48005CA8..0x48005CAC` (`8b 67 c7 76`, `lbugp a5,0x1376d -> 0x114395`) and `0x48005CAC` branches `beqz a5,0x48005D74` | If zero, branches to `0x48005D74..0x48005D88` which draws `(36,2)-(156,48)` via `0x48004448`; if nonzero, calls `0x48004548(0)` at `0x48005CB4` (prior UI map: `a0==0` forwards to `0x48004448(0,0,160,80)`). Also tested by the update/tick path at `0x48005E00..0x48005E14`. | Observed load/store and branch; exact counter/timer semantics == Unknown (inferred status/refresh flag or counter from `100` initialization and decrement sites elsewhere) |
| `state+0x12` | `0x1143A6` | word (`lhu`) | `0x48005AFC`: `83 57 24 01` = `lhu a5,18(s0)`; passed as the 5th argument (`a5`) to asset blitter `0x48004368` at `0x48005B10` (`859fe0ef`) | Asset-draw/tint/key parameter for the status banner (asset 232). `0x48004368` uses `a5` at `0x48004374..0x48004384`: `srli t4,a5,8; andi t4,t4,248; srli t5,a5,3; andi t5,t5,252; nds.bfoz t3,a5,msb=3,lsb=7` | Observed load/use; exact bit layout semantics == Unknown |
| `state+0x16` | `0x1143AA` | word (`lhu`) | `0x48005B14` and `0x48005BDC`: `03 55 64 01` = `lhu a0,22(s0)`; both call `0x48004088` at `0x5B18` and `0x5BE0` | Passed to helper `0x48004088`, whose body is `nds.shgp a0,0xd346 -> 0x10DF6E` (`34aa832b`) + `ret`; call placement indicates a color/paint parameter (`0x48004088` is called with constants elsewhere) | Observed load and call; exact custom-instruction semantics == Unknown (color/attribute role is Inferred) |
| `state+0x18` | `0x1143AC` | byte | `0x48005BEC`: `83 44 84 01` = `lbu s1,24(s0)` | Playback format enum driving the format/rate text branches (`1`, `2`, `3` described below) | Observed |
| `state+0x19` | `0x1143AD` | byte | `0x48005BF0`: `03 49 94 01` = `lbu s2,25(s0)` | Sample-rate/DOP table index used by `nds.lea.d` into the selected table | Observed |
| `state+0x0C` config pointer | `0x1143A0` | 4-byte pointer | Loaded repeatedly: `0x48005B48` (`5c 44` = `lw a5,12(s0)`), `0x48005B90` (`83 27 c4 00`), `0x48005BAC` (`5c 44`), `0x48005BBC` (`5c 44`) | Each load dereferences config fields `+14`, `+7`, `+22`, and `+4` respectively | Observed |

The renderer does not read bit depth (`0x1143D8`), `config+16` (DAC analog PS),
`config+19` (AMP voltage), or `config+24` (master volume). Those fields are
outside its consumed set and are traced in Sections 2-4.

### 1.3 Nested settings/config fields (`0x10D437`)

The config block at `0x10D437` is an array of byte fields accessed through the
pointer at `state+0x0C`. The menu getter LUT is at file `0x1A768` (22 dwords,
index `0..21`) and is dispatched by `0x48006ADC` via `nds.lea.w`; the setter
LUT is at file `0x1A7C0` (22 dwords) and is dispatched by `0x48006BD0`. Raw
dump excerpts:

```text
file 0x1A768 getter LUT (22 dwords):
  f4 6a 00 48 c8 6b 00 48 0c 6b 00 48 00 6b 00 48
  24 6b 00 48 30 6b 00 48 4c 6b 00 48 5c 6b 00 48
  c8 6b 00 48 68 6b 00 48 74 6b 00 48 a4 6b 00 48
  c8 6b 00 48 c8 6b 00 48 80 6b 00 48 18 6b 00 48
  3c 6b 00 48 8c 6b 00 48 98 6b 00 48 c8 6b 00 48
  b0 6b 00 48 bc 6b 00 48

file 0x1A7C0 setter LUT (22 dwords):
  f0 6b 00 48 f8 6b 00 48 18 6c 00 48 0c 6c 00 48
  30 6c 00 48 3c 6c 00 48 58 6c 00 48 68 6c 00 48
  f8 6b 00 48 98 6c 00 48 a4 6c 00 48 ec 6c 00 48
  f8 6b 00 48 f8 6b 00 48 c0 6c 00 48 24 6c 00 48
  48 6c 00 48 e0 6c 00 48 00 6c 00 48 f8 6b 00 48
  f8 6c 00 48 8c 6c 00 48
```

The 18 eight-byte menu records are at file `0x1A818..0x1A8A7` (raw bytes
below); each record supplies a getter index in byte 0, a label/resource id in
byte 1, a value count in byte 2, a control type in byte 3, and a 4-byte
payload/option field at bytes 4-7:

```text
file 0x1A818..0x1A8A7:
  00 0d 05 00 04 05 10 00   02 0e 03 00 0c 05 10 00
  0f 3c 02 00 e8 04 10 00   12 43 03 00 00 05 10 00
  03 38 15 03 0c 05 10 00   04 2c 0b 00 a8 a8 01 48
  05 0f 15 01 f0 a8 01 48   10 3f 02 00 fc 04 10 00
  06 10 02 00 fc 04 10 00   15 4d 02 00 fc 04 10 00
  07 11 02 00 fc 04 10 00   0e 39 03 00 ec 04 10 00
  09 13 04 00 f8 04 10 00   14 49 0a 01 b4 a8 01 48
  11 40 02 00 e4 04 10 00   0b 14 07 01 b4 a8 01 48
  0a 15 03 00 f0 04 10 00   0c 16 00 02 f8 04 10 00
```

Mapping of the observed config fields (all config offsets relative to
`0x10D437`; getter/setter addresses are file-address = virtual minus
`0x48000000`):

| Config offset | Getter (LUT idx) | Setter (LUT idx) | Observed effect/use | Status |
|---:|---|---|---|---|
| `+4` | `0x48006AF4` (idx0): `lbu a0,4(a5)` | `0x48006BF0` -> `0x48006148`: calls `0x48003228`, stores `sb s1,4(a5)` at `0x4800615C` | Filter selection rendered at `0x48005BBE`; menu record 0 has 5 choices; `0x48003228` builds command byte 9 with table byte `0x1004D0[index] \| 2` | Observed |
| `+5` | `0x48006B30` (idx5): `lbu a0,5(a5)` | `0x48006C3C` -> `0x480061D0`: stores `sb a0,5(a4)` at `0x480061DC`; also recomputes `+18` at `0x480061E2..0x480061EA` as `lbu +5 + 32` -> `sb +18` | Balance; derived field `+18 = balance + 32` (Observed) | Observed |
| `+7` | `0x48006B0C` (idx2): `lbu a0,7(a5)` | `0x48006C18` -> `0x48005E64`: applies gain via `0x480032C4`, then stores `sb s2,7(a5)` at `0x48005E82` | Active gain selection rendered as `L`/`M`/`H`; 3 values in menu record 1 | Observed |
| `+8` | `0x48006B24` (idx4): `lbu a0,8(a5)` | `0x48006C30` -> `0x48005F50`: stores `sb a0,8(a5)` at `0x48005F5E` | EQ setting | Observed |
| `+9` | `0x48006B5C` (idx7): `lbu a0,9(a5)` | `0x48006C68` -> `0x480062E4`: stores `sb a0,9(a5)` at `0x480062F0` | Rotation setting | Observed |
| `+11` | `0x48006B68` (idx9): `lbu a0,11(a5)` | `0x48006C98` -> `0x48006228`: stores `sb a0,11(a5)` at `0x4800622C` | Backlight setting | Observed |
| `+12` | `0x48006B74` (idx10): `lbu a0,12(a5)` | `0x48006CA4` -> `0x4800662C`: stores `sb a0,12(a5)` at `0x48006630` | Language selector used by resource lookup (`1 + (id-1)*3 + config+12`) | Observed |
| `+13` | `0x48006BA4` (idx11): `lbu a0,13(a5)` | `0x48006CEC` -> `0x48006320`: stores `sb a0,13(a4)` at `0x48006326` | Color setting | Observed |
| `+14` | no menu LUT entry | `0x48005FE0`: original volume stored at `0x480060EC` (`sb s1,14(s3)`); also writes derived bytes to `state+16`/`state+17` at `0x480060D6`/`0x480060E2` | Volume (0..100) rendered by `0x48005B4C`; inc/dec handlers at `0x48007818..0x4800785C` clamp to `100` / `0` then call `0x48005FE0` | Observed |
| `+15` | `0x48006B80` (idx14): `lbu a0,15(a5)` | `0x48006CC0` -> `0x4800669C`: stores `sb a0,15(a5)` at `0x480066A8` | UAC Version setting | Observed |
| `+16` | `0x48006B18` (idx15): `lbu a0,16(a5)` | `0x48006C24` -> `0x48005EB0`: applies via `0x480032C4`, then stores `sb s0,16(a5)` at `0x48005ED4` | DAC analog PS selector (2 values in menu record 2); read by gain setter as `a1` to `0x480032C4` | Observed load/store; product label / electrical meaning Inferred |
| `+17` | `0x48006B98` (idx18): `lbu a0,17(a5)` | `0x48006C00` -> `0x4800618C`: stores `sb s1,17(a5)` at `0x480061A0` | DRE setting | Observed |
| `+18` | none | written by `0x480061D0`: `lbu +5; addi 32; sb +18` at `0x480061E2..0x480061EA` | Derived from balance `+5` | Observed |
| `+19` | `0x48006B00` (idx3): `lbu a0,19(a5)` | `0x48006C0C` -> `0x48005F04`: applies via `0x48003024`, then stores `sb s0,19(a5)` at `0x48005F20` | AMP voltage selection; menu record 4 count 21; setter passes `value+40` | Observed load/store; amp electrical meaning Inferred |
| `+21` | `0x48006B8C` (idx17): `lbu a0,21(a5)` | `0x48006CE0` -> `0x48006664`: stores `sb a0,21(a5)` at `0x48006668` | Theme setting; also selects `0x48005D8C` vs `0x48005A2C` path in `0x48005558`/`0x48005578` (`lbu a5,21(a5)`) | Observed |
| `+22` | idx16 `0x48006B3C`: `lbu +22; addi -1; seqz` (true for value 1); idx6 `0x48006B4C`: `lbu +22; addi -2; seqz` (true for value 2) | idx16 `0x48006C48` -> `0x48006260` with `a0 = (value != 0)`; idx6 `0x48006C58` maps a nonzero input to `2` at `0x48006C5A` and calls `0x48006260`; `0x48006260` stores `sb a0,22(a5)` at `0x48006294` | Input source: observed values `1` (MIC) and `2` (COAX). Renderer branches on `==2` to draw `COAX`; value `1` has no text draw in `0x48005ADC` | Observed value/use; `1=MIC` label meaning Inferred from getter/menu roles |
| `+23` | `0x48006BB0` (idx20): `lbu a0,23(a5)` | `0x48006CF8` -> `0x480065CC`: stores `sb a0,23(a4)` at `0x480065DC` | Brightness | Observed |
| `+24` | `0x48006BBC` (idx21): `lbu a0,24(a5)` | `0x48006C8C` -> `0x480066CC`: stores `sb a0,24(a5)` at `0x480066E0`, then calls `0x48005FE0` with config+14 | Master volume | Observed |

The renderer consumes only config fields **`+4`, `+7`, `+14`, and `+22`** (plus
the config pointer itself). The remaining config fields are settings/audio
controls, not renderer-consumed playback display fields.

### 1.4 Renderer field-by-field draw path

`0x48004C54` is the text draw helper: `draw_text(x=a0, y=a1, ascii_string=a2)`
(confirmed from the existing renderer calls and prior helper analysis). All
text strings below are NUL-terminated ASCII in the CPU file.

| Field | Source and read instructions | Value/layout evidence | Renderer draw site | Status |
|---|---|---|---|---|
| Volume label/value | `state+0x0C` -> config `+14`; `0x48005B48` `lw a5,12(s0)` (`5c 44`), `0x48005B4C` `lbu a0,14(a5)` (`03 c5 e7 00`) | Byte range 0..100 enforced by setter/changers (`0x48005FF8..0x48006008`, `0x48007818..0x4800785C`); formatted by `0x48007648` (`0x7648..0x76A4`: 0..9, 10..99, >=100 writes `"100\0"`) into `sp+24` | `"VOL"` at `0x4801A6A0` (bytes `56 4f 4c 00`) drawn at `(12,72)` by `0x48005B2C..0x48005B3C`; value drawn by `0x48005B7C` at x=`8`, y computed from string width and the `32`-wide centered field (`0x5B5C..0x5B76`) | Observed source/value/draw; y geometry is Observed instructions |
| Gain letter | config `+7`; `0x48005B90` `lw a5,12(s0)` (`83 27 c4 00`), `0x48005B94` `lbu a2,7(a5)` (`03 c6 77 00`) | `0x48005B98` `nds.addigp a5,-0x750 -> 0x1004D8` (`8b 97 1f 8b`); `0x48005B9C` `nds.lea.h a2,a5,a2` (`5b 86 c7 0a`) selects byte offset `2*gain`. RAM `0x1004D8` is copied from file `0x54318`, whose bytes are `4c 00 4d 00 48 00 00 00` = zero-terminated 2-byte-spaced `L`, `M`, `H`; gains `0,1,2` select `L,M,H` | Drawn at `(46,58)` by `0x48005BA0..0x48005BA8` (`a1=58`, `a0=46`, `jal 0x48004C54`) | Observed |
| Input/source text | config `+22`; `0x48005BAC` loads config, `0x48005BB0` `lbu a5,22(a5)` (`83 c7 67 01`) | `0x48005BB4` `nds.beqc a5,2,0x48005C3C` (`5b d4 27 08`). Only value `2` branches to string at `0x4801A660` = `43 4f 41 58 00` (`"COAX\0"`). Value `1` (MIC) falls through without drawing any source text | `COAX` drawn at `(68,58)` by `0x48005C3C..0x48005C4C`; no MIC draw site exists in this function | Observed branch/string/draw; label `1=MIC` Inferred from config getter/setter roles |
| Filter text | config `+4`; `0x48005BBC` config load, `0x48005BBE` `lbu a2,4(a5)` (`03 c6 47 00`) | `0x48005BC2` `nds.lea.w a2,a2,a2` (`5b 06 c6 0c`) -> `a2 = 5*index`; base `0x4801A624` (`lui 0x4801a; addi 0x624` at `0x5BC6..0x5BCA`). Raw table at file `0x1A624`: `46 61 73 74 00 53 6c 6f 77 00 4c 4c 2f 46 00 4c 4c 2f 53 00 4e 4f 53 00` = stride-5 strings `Fast`, `Slow`, `LL/F`, `LL/S`, `NOS` | Drawn at `(114,58)` by `0x48005BD0..0x48005BD8` (`a1=58`, `a0=114`) | Observed |
| Format label + rate text table | `state+0x18` format byte and `state+0x19` rate index; `0x48005BEC` `lbu s1,24(s0)` (`83 44 84 01`), `0x48005BF0` `lbu s2,25(s0)` (`03 49 94 01`) | Branches at `0x48005C2A..0x48005C32`: `s1==2 -> 0x5CC4`, `s1==3 -> 0x5D1C`, `s1==1 -> 0x5C54`; any other value clears RAM `0x100618` and skips both rate and format label (`0x5C36..0x5C3A`). Tables and labels: `s1=1` uses table `0x4801A6FC` and `"PCM"` at `0x4801A6A4` (`50 43 4d 00`); `s1=2` (DoP) uses table `0x4801A6BC` and `"DSD"` at `0x4801A6B0` (`44 53 44 00`); `s1=3` (DSD) uses table `0x4801A6DC` and the same `"DSD"` string. All three index tables with `nds.lea.d` (stride 8): `0x48005C5C`, `0x48005CCC`, `0x48005D24` | Rate string is drawn using width-centered coordinates computed from the rect struct initialized at `0x48005BFA..0x48005C0C` (`0x4800763C` with `a1=70,a2=3,a3=156,a4=49`); format label `"PCM"`/`"DSD"` drawn at `(40,46)` by `0x48005C8C..0x48005C9C`, `0x48005CFC..0x48005D0C`, or `0x48005D54..0x48005D64` | Observed for format branches, strings, tables, draw sites; semantic names `PCM/DoP/DSD` assigned by the writer/table values (Inferred for enum meanings, Observed for branches and literal UI strings) |
| Rate-table contents | state+25 indexes one of the 8-byte string tables | PCM table file `0x1A6FC`: ten 8-byte entries ` 44100 `, ` 48000 `, ` 88200 `, ` 96000 `, `176400`, `192000`, `352800`, `384000`, `705600`, `768000` (NUL-padded). DoP table file `0x1A6BC`: four 8-byte entries ` DOP64 `, `DOP128`, `DOP256`, six spaces. DSD table file `0x1A6DC`: four 8-byte entries ` DSD64 `, `DSD128`, `DSD256`, `DSD512` | Selected table entry is drawn by the same rate-string draw call (`0x48005C80`, `0x48005CF0`, `0x48005D48`) | Observed table/string bytes and indexing |
| Frame/status flag | `state+0x01` (`0x114395`) | Set to 100 at `0x48005AF0`; checked at `0x48005CA8` | If zero, draws rect `(36,2)-(156,48)` via `0x48004448` at `0x48005D74..0x48005D84`; if nonzero, calls `0x48004548(0)` at `0x48005CB4` (full-screen bounds forwarding per prior UI map) | Observed branch/draw |

### 1.5 Sample-rate tables and lookup functions used to produce `state+25`

Two lookup functions map a raw sample-rate value (Hz, from audio state `+0`)
to a table index in `state+25`:

| Function | Table (file offset, raw bytes, values) | Search/count | Return behavior |
|---|---|---|---|
| `0x480073F4` (file `0x73F4..0x744E`) | `0x1A970`: `44 ac 00 00` (`44100`), `80 bb 00 00` (`48000`), `88 58 01 00` (`88200`), `00 77 01 00` (`96000`), `10 b1 02 00` (`176400`), `00 ee 02 00` (`192000`), `20 62 05 00` (`352800`), `00 dc 05 00` (`384000`), `40 c4 0a 00` (`705600`), `00 b8 0b 00` (`768000`) | Copies 10 dwords to stack (`0x48007400..0x48007426`), loops `a0=0..9`, `a2=10` (`0x4800742C`) | Returns matching index if `index <= 9`; otherwise returns `0` (`0x4800743E..0x4800744C`). Exact match only; no rounding. |
| `0x48007450` (file `0x7450..0x7492`) | `0x1A998`: `88 58 01 00` (`88200`), `10 b1 02 00` (`176400`), `20 62 05 00` (`352800`), `40 c4 0a 00` (`705600`) | Copies 4 dwords; loops `a0=0..3`, `a2=4` (`0x4800746C..0x48007482`) | Returns matching index if `index <= 3`; otherwise returns `0` (`0x48007488..0x48007490`). |

**Inferred consequence:** if the rate lookup misses, the lookup returns index
`0`, so the renderer displays the first table string (`44100`, `DOP64`, or
`DSD64` depending on the format branch) rather than a placeholder. This is a
display consequence of the observed `return 0` paths; it was not run on
hardware.

---

## 2. Stream format, UAC/audio negotiation, and bit depth (task 2.2)

### 2.1 Stream state at `0x10D520`

The stream/interface state block is at `0x10D520`. Its reset/initializer
`0x480025D4..0x48002612` (file `0x25D4..0x2612`) zeroes the dword fields and
sets a few defaults. Raw disassembly excerpt:

```text
480025D4: sw zero,0(a0)
480025D8: sw zero,4(a0)
480025DC: sw zero,8(a0)
480025E0: sw zero,20(a0)
480025E4: sw zero,12(a0)
480025E8: sw zero,24(a0)
480025EC: sw zero,28(a0)
480025F0: sw zero,16(a0)
480025F4: sw zero,36(a0)
480025F8: sw zero,40(a0)
480025FC: li a5,1
480025FE: sb a5,48(a0)
48002602: sw zero,44(a0)
48002606: sw zero,52(a0)
4800260A: sw zero,56(a0)
4800260E: sb zero,60(a0)
48002612: ret
```

Observed fields (offsets relative to `0x10D520`):

| Offset | Size | Observed initialization/use | Status |
|---:|---:|---|---|
| `+0` | dword | Initialized `0` at `0x480025D4`; format update checks `+0 == 1` in `0x48007560`; request handler sets `+0=2` at `0x48050E72`; reset/state handling also forces `+0=2` at `0x48050EBC..0x48050EC0` | Observed state enum/phase; exact transition names Unknown |
| `+36` | dword | Initialized `0` at `0x480025F4`; `0x4800755A..0x4800755C` requires `+36 == 2` to evaluate format; cleared to `0` at `0x48050E74`; reset-path clears it at `0x48050ECC`; `0x48050E2C..0x48050E30` tests `(+36 & ~2)==0` | Observed stream alt/interface selector; semantic name Inferred |
| `+40` | dword | Initialized `0` at `0x480025F8`; read in `0x48007592..0x48007598` to choose transport format: `1` -> DoP branch `0x480075AC`, `2` -> DSD branch `0x480075BC`, any other value -> PCM branch `0x4800759C`; cleared at `0x48050EC8`; handled in `0x48050E28..0x48050E38` | Observed format mode selector (`0 PCM, 1 DoP, 2 DSD` is Inferred from downstream format branches) |
| `+44` | dword | Initialized `0` at `0x48002602`; cleared at `0x48050E78`, `0x48050ED0` | Observed reset/zeroed field; role Unknown |
| `+48` | byte | Initialized `1` at `0x480025FE` | Observed default; role Unknown |
| `+52` | dword | Initialized `0` at `0x48002606`; further handler writes were not isolated in this pass | Observed field; role Unknown |
| `+56` | dword | Initialized `0` at `0x4800260A` | Observed default; role Unknown |
| `+60` | byte | Initialized `0` at `0x4800260E` | Observed default; role Unknown |

### 2.2 Audio-format structure at `0x1143D4`

The shared audio-format structure base is **`0x1143D4`**. Initialization
`0x48007870..0x48007966` (file `0x7870..0x7966`) sets its rate-related fields.
Raw bytes and disassembly at the head:

```text
file 0x7876: 8b 17 c7 7a 31 67 13 07 07 b8 98 c3

48007876: nds.addigp a5,0x137ac -> 0x1143d4
4800787A: 6731                 lui  a4,0xc
4800787C: b8070713             addi a4,a4,-1152   # 0xbb80 = 48000
48007880: c398                 sw   a4,0(a5)
48007882: 0007a423             sw   zero,8(a5)
48007886: c7d8                 sw   a4,12(a5)
48007888: cb98                 sw   a4,16(a5)
4800788A: 4685                 li   a3,1
4800788C: 02d79423             sh   a3,40(a5)
48007890: 777d                 lui  a4,0xfffff
48007892: 80070713             addi a4,a4,-2048   # 0xffffe800
48007896: 02e79523             sh   a4,42(a5)
4800789A: 02079623             sh   zero,44(a5)
4800789E: 18000713             li   a4,384
480078A2: 02e79723             sh   a4,46(a5)
480078A6: 02d79823             sh   a3,48(a5)
480078AA: 7771                 lui  a4,0xffffc
480078AC: 40070713             addi a4,a4,1024   # 0xffffc400
480078B0: 02e79923             sh   a4,50(a5)
480078B4: 02079a23             sh   zero,52(a5)
480078B8: 08000713             li   a4,128
480078BC: 02e79b23             sh   a4,54(a5)
480078C0: 02079d23             sh   zero,58(a5)
480078C4: 02079e23             sh   zero,60(a5)
480078C8: 02079c23             sh   zero,56(a5)
```

Relevant fields:

| Offset | Size | Initial value / writer | Use | Status |
|---:|---:|---|---|---|
| `+0` | dword | `0x0000BB80` (48000) written at `0x48007880` | Current sample rate in Hz; read in `0x48007554`-path format update via `lw a0,0(a1)` at `0x4800759C`, `0x480075AC`, `0x480075BC` | Observed |
| `+4` | dword | **Bit depth in bits**; not written by `0x48007870` init. Written at `+4` by the handler writes listed in Section 2.3 (e.g. `0x48050DE6` `swgp a4,0x137b0 -> 0x1143d8`). Read by `0x4805028C` and many audio paths; values `16`, `24`, `32` | Bit depth; `0x1143D4 + 4 = 0x1143D8` | Observed write/read; initial value before first writer == Unknown (not initialized in the observed init; BSS/zero-init behavior not yet proven) |
| `+8` | dword | Zeroed at `0x48007882` | Not consumed by renderer; audio-side role Unknown | Observed zero init; role Unknown |
| `+12` | dword | `48000` at `0x48007886` | Second rate-like field; audio-side role Unknown | Observed init; role Unknown |
| `+16` | dword | `48000` at `0x48007888` | Audio-side rate/block field; role Unknown | Observed init; role Unknown |
| `+40..+62` | `sh`/bytes | Values observed at `0x4800788C..0x480078EC`: `+40=1`, `+42=0xffffe800`, `+44=0`, `+46=384`, `+48=1`, `+50=0xffffc400`, `+52=0`, `+54=128`, `+56=0`, `+58=0`, `+60=0`; later `+62` written at `0x480078EC` from config-like value | Audio/DAC control fields; not renderer-consumed; exact meanings Unknown | Observed values; role Unknown |

### 2.3 UAC/request bit-depth writes to `0x1143D8`

The request/control handler begins at `0x48050A1C` (file `0x50A1C`). It
dispatches on the byte at `a1+1` (`lbu a4,1(a1)` at `0x48050A28`) through a
jump table based at `0x48032EAC` (`0x48050A38..0x48050A46`). Within the
format/stream handling paths it reads a request selector (`lhu` at `a1+2` in
the `0x48050EE8`/`0x48050DC0` paths) and compares/writes bit depth at
`0x1143D8`.

Directly observed writes to `0x1143D8` (all use `nds.addigp a4/a5,0x137ac ->
0x1143d4` then `lw 4(...)` to compare before overwriting):

| Path / selector | Compare/read | Write to `0x1143D8` | Additional write | Evidence |
|---|---|---|---|---|
| `0x48050F44..0x48050F50` (selector `1` in `0x48050EF0..0x48050EF8` path) | `0x48050F48: lw a4,4(a4)`; `0x48050F4A: nds.beqc a4,16,0x48051134` | `0x48050F4E: li a4,16` (`4741`); `0x48050F50: nds.swgp a4,0x137b0 -> 0x1143d8` (`7ae7482b`) | None directly on this branch | Observed |
| `0x48050F58..0x48050F64` (selector `2`) | `0x48050F5C: lw a4,4(a4)`; `0x48050F5E: nds.beqc a4,24,0x48051104` | `0x48050F62: li a4,24` (`4761`); `0x48050F64: nds.swgp a4,0x137b0 -> 0x1143d8` (`7ae7482b`) | None directly on this branch | Observed |
| `0x48050F6C..0x48050F7A` (selector `3`) | `0x48050F70: lw a4,4(a4)`; `0x48050F72: nds.beqc a4,32,0x48051128` | `0x48050F76: li a4,32` (`02000713`); `0x48050F7A: nds.swgp a4,0x137b0 -> 0x1143d8` (`7ae7482b`) | None directly on this branch | Observed |
| `0x48050DCC..0x48050E00` (selector `2` in `0x48050DC0` path; branch from `0x48050DD6`) | `0x48050DDA` adds `0x1143d4`; `0x48050DDE: lw a5,4(a5)`; `0x48050DE0: nds.beqc a5,24,0x48050DF0` | `0x48050DE4: li a4,24` (`4761`); `0x48050DE6: nds.swgp a4,0x137b0 -> 0x1143d8` (`7ae7482b`) | Sets `0x10D528 = 1` at `0x48050DEC`; clears/sets `0x10D544` at `0x48050DF6..0x48050DF8`; clears `0x10D548` at `0x48050DFC` | Observed |
| `0x48050DCC..0x48050E00` (selector `4`; branch `0x48050E04`) | `0x48050E0E` adds `0x1143d4`; `0x48050E12: lw a5,4(a5)`; `0x48050E14: nds.beqc a5,32,0x48050E28` | `0x48050E18: li a4,32` (`02000713`); `0x48050E1C: nds.swgp a4,0x137b0 -> 0x1143d8` (`7ae7482b`) | Writes `0x10D548 = 2` at `0x48050E0A`; writes `0x10D528 = 1` at `0x48050E24`; tests stream `+36` at `0x48050E28..0x48050E30` and optionally writes `0x10D544 = 1` at `0x48050E34` | Observed |
| `0x48050E3C..0x48050E60` (selector `1`) | `0x48050E40: lw a5,4(a5)`; `0x48050E42: nds.beqc a5,16,0x48050E54` | `0x48050E46: li a4,16` (`4741`); `0x48050E48: nds.swgp a4,0x137b0 -> 0x1143d8` (`7ae7482b`) | Sets `0x10D528 = 1` at `0x48050E50`; clears/sets `0x10D544`; clears `0x10D548` at `0x48050E60` | Observed |
| `0x48050E80..0x48050E98` (selector `3`; branch `0x48050DC8`) | `0x48050E84: lw a5,4(a5)`; `0x48050E86: nds.beqc a5,32,0x48050E98` | `0x48050E8A: li a4,32` (`02000713`); `0x48050E8E: nds.swgp a4,0x137b0 -> 0x1143d8` (`7ae7482b`) | Sets `0x10D528 = 1` at `0x48050E94`; clears/sets `0x10D544`; clears `0x10D548` at `0x48050EA4` | Observed |

Summary of observed selector mapping in these handlers: **`1 -> 16` bits,
`2 -> 24` bits, `3 -> 32` bits, `4 -> 32` bits**; each write is guarded by a
comparison against the current `*(uint32_t*)0x1143D8`. The helper flags
`0x10D528` (byte/dword), `0x10D544`, and `0x10D548` record update/notification
state; their exact behavior is outside the renderer and their names are
Unknown.

### 2.4 Bit-depth consumers in the audio paths

The field at `0x1143D8` is read in several audio/buffer paths. Examples
(all read `0x1143D8` and shift right by 3, showing that the stored value is in
**bits** and the audio code converts to **bytes/sample**):

| Address/file | Raw/disassembly | Use | Status |
|---|---|---|---|
| `0x4805028C` / file `0x5028C` | `7b07272b` `nds.lwgp a4,0x137b0 -> 0x1143d8`; `830d` `srli a4,a4,0x3`; `02eb5b33` `divu s6,s6,a4` | Divides a byte count by bytes/sample (`depth >> 3`) to obtain sample count | Observed |
| `0x480520C2` / file `0x520C2` | `7b0725ab` load `0x1143d8`; `818d` `srli a1,a1,0x3`; `0ab56c63` `bltu a0,a1,...` | Compares buffer length with bytes/sample | Observed |
| `0x48052198` / file `0x52198` | `7b072c2b` load `0x1143d8`; `003c5793` `srli a5,s8,0x3`; `02fc5c33` `divu s8,s8,a5` | Converts buffer byte count to sample count | Observed |
| `0x4805223A` / file `0x5223A` | `004b2783` `lw a5,4(s6)` after `addigp s6,0x137ac -> 0x1143d4`; `0037d713` `srli a4,a5,0x3`; `485c` `lw a5,20(s0)`; `02e7d7b3` `divu a5,a5,a4` | Reads field directly from `0x1143D4+4` and converts to bytes/sample | Observed |
| `0x4804F9D4` / file `0x4F9D4` | `7b07252b` load `0x1143d8`; `818d` `srli a1,a1,0x3`; `divu a1,a1,a5` | Same bits-to-bytes conversion in another audio path | Observed |
| `0x4800300C..0x4800301A` / file `0x300C` | `7b0727ab` load `0x1143d8`; `0792` `slli a5,a5,0x4`; `0027e793` `ori a5,a5,2`; `00f50023` `sb a5,0(a0)` | Uses depth in a different encoding (`(depth << 4) \| 2`) into a caller output buffer | Observed; semantic target Unknown |

Thus **bit depth is not missing from the audio/stream state**: it is stored at
`0x1143D8` as a 32-bit bit count with observed values `16/24/32`. It is simply
**not read by the renderer** `0x48005ADC` and **not present in config**
`0x10D437` (no menu getter/setter reads/writes it). A renderer extension can
read `0x1143D8` directly, or the patch can add a minimal hook if it needs a
cached/copy value; no existing hook copies it into the renderer's `state`
block.

### 2.5 UAC format descriptor builders

Two large descriptor-building routines emit repeated UAC format blocks with
bit-resolution immediates:

- `0x48007984..0x48008118` (file `0x7984..0x8118`): writes constant byte
  fields and includes:
  - `0x48007BE4: li t6,16` (`4fc1`), `0x48007BE6: sb t6,412(a0)`
    (`19f50e23`)
  - `0x48007CC8: li s0,24` (`01800413`), `0x48007CCC: sb s0,479(a0)`
    (`1c850fa3`)
  - `0x48007ED8: li t1,32` (`02000313`), `0x48007EDC: sb t1,295(a0)`
    (`126503a3`); `0x48007EE4: li t3,16` (`4e41`),
    `0x48007EE6: sb t3,297(a0)` (`13c504a3`)
  - `0x48007FB6: li t1,32` (`02000313`), `0x48007FBA: sb t1,348(a0)`
    (`14650e23`); `0x48007FC2: li a7,16` (`48c1`),
    `0x48007FC4: sb a7,350(a0)` (`15150f23`)
- `0x48008138..0x480088EC` (file `0x8138..0x88EC`): includes:
  - `0x480083B6: li t6,16` (`4fc1`), `0x480083B8: sb t6,436(a0)`
    (`1bf50a23`)
  - `0x4800849A: li s0,24` (`4461`), `0x4800849C: sb s0,503(a0)`
    (`1e850ba3`)
  - `0x480086A8: li t3,32` (`02000e13`), `0x480086AC: sb t3,319(a0)`
    (`13c50fa3`); `0x480086B4: li t1,16` (`4341`),
    `0x480086B6: sb t1,321(a0)` (`146500a3`)
  - `0x4800878A: li t1,32` (`02000313`), `0x4800878E: sb t1,372(a0)`
    (`16650a23`); `0x48008796: li a7,16` (`48c1`),
    `0x48008798: sb a7,374(a0)` (`17150b23`)

**Inferred:** these are UAC Format Type I descriptor builders storing
`bSubslotSize`/`bBitResolution`-style pairs alongside descriptor header
constants `0x06`, `0x24`, `0x02`, `0x01`; the code contains no literal
contiguous `06 24 02 01 ...` bytes because the descriptor is assembled by
byte stores into `a0`. The observed resolution writes cover 16-, 24-, and
32-bit variants. No direct `jal` or aligned pointer reference to
`0x48007984` or `0x48008138` was found in the scanned CPU code, so their
runtime invocation path is **Unknown**; they are evidence of negotiated
format support/policy, not proof of which descriptor is selected at runtime.

### 2.6 Format/rate update from stream state into renderer state

`0x48007530..0x48007634` (file `0x7530..0x7634`) is the observed connector
between UAC stream state and renderer format fields. Its only direct `jal`
caller in the CPU section is `0x48002500` (file `0x2500`), with arguments
prepared at `0x480024F8` and `0x480024FC`:

```text
480024F8: nds.addigp a1,0x137ac -> 0x1143d4
480024FC: nds.addigp a0,0xc8f8  -> 0x10d520
48002500: jal 0x48007530
```

Observed behavior:

- `0x48007536..0x48007550`: reads RAM `0x10054C`, multiplies by magic
  `0xd1b71759`, shifts right 13, and stores the result to RAM `0x100624` if
  changed. (`0xd1b71759` is loaded at `0x4800753E`:
  `75970713`; `mulhu` at `0x48007542`; `srli 13` at `0x48007546`.)
- `0x48007554`: reads renderer format `state+24` into `s0`
  (`lbugp s0,0x13784 -> 0x1143ac`); if already nonzero, branches to
  `0x48007604` and clears/updates through `0x48007610..0x48007618` unless
  the stream state remains in the matching update path.
- `0x4800755A..0x4800755C`: requires stream `+36 == 2` before examining the
  format selector.
- `0x48007560`: reads stream `+0`; when it equals `1`, enters the format
  selection at `0x48007588`.
- `0x48007592`: reads stream `+40`:
  - value `1` -> `0x480075AC`: load audio rate `0x1143D4+0`, shift right 1
    (`0x480075AE: srli a0,a0,0x1`), call `0x48007450`, set format byte `2`
    (DoP branch) and rate index.
  - value `2` -> `0x480075BC`: load audio rate, call `0x48007450` without
    halving, set format byte `3` (DSD branch) and rate index.
  - otherwise -> `0x4800759C`: load audio rate, call `0x480073F4`, set
    format byte `1` (PCM branch) and rate index.
- The results are written to renderer state `+24` (`0x1143AC`) and `+25`
  (`0x1143AD`): e.g. PCM/normal path stores `sb a5,24(a3)` and
  `sb a4,25(a3)` at `0x4800757C..0x48007580`; DoP path sets fields at
  `0x480075B4..0x480075BA` then flows through the common store; DSD path
  writes `li a4,3; sb a4,24(a5)` and `sb a0,25(a5)` at
  `0x480075CC..0x480075D8`.
- Changed-state path calls `0x4800407C` (`jal` at `0x48007620`) and
  `0x4800519C(2,100)` (`li a1,100; li a0,2; jal` at `0x48007624..0x4800762C`).

**Observed/inferred summary:** UI format byte `state+24` is derived from
stream `+40` with `1=PCM`, `2=DoP`, `3=DSD`; rate index `state+25` is derived
from audio rate `0x1143D4+0` using the PCM or DoP/DSD tables. The stream
selector values and rate-halving for DoP are directly observed instructions;
the human-readable names PCM/DoP/DSD are inferred from the literal UI strings
and table values.

---

## 3. Active gain and amp/settings paths (task 2.2)

### 3.1 Gain (`config+7`) and DAC analog PS (`config+16`) apply path

The gain setter is `0x48005E64..0x48005EAE` (file `0x5E64..0x5EAE`). Its
caller from setter LUT index 2 is `0x48006C18`:

```text
48006C18: li a1,1
48006C1A: mv a0,s0
48006C1C: jal 0x48005e64
```

Observed gain setter body:

```text
48005E64: prologue
48005E6E: mv s2,a0                 ; gain value
48005E70: mv s1,a1                 ; caller update/notification flag
48005E72: nds.addigp s0,0x1376c -> 0x114394
48005E76: lw a5,12(s0)             ; config pointer
48005E78: lbu a1,16(a5)            ; DAC analog PS (config+16)
48005E7C: jal 0x480032c4           ; apply(gain=a0, dac_ps=a1)
48005E80: lw a5,12(s0)
48005E82: sb s2,7(a5)              ; store gain to config+7
48005E86: bnez s1,0x48005E94
...
48005E94: li a0,380
48005E98: auipc ra,0xf7ffb
48005E9C: jalr 80(ra)              # 0x40000ee8
48005EA0: nds.bnec s1,1,0x48005E88 ; require flag == 1
48005EA4: li a0,48
48005EA8: jal 0x48005440           ; 0x48005440(0x30)
```

At `0x48005E74` the original `a0` (the new gain value) is still in `a0`
through the call at `0x48005E7C`, because `a0` is not overwritten before
`jal 0x480032C4`; `s2` preserves the value for the store at `0x48005E82`.
The post-update calls are literal: `0x40000EE8(0x17C=380)` (external helper;
purpose Unknown), then if the flag equals `1`, `0x48005440(0x30)`. The latter
function ORs bit `1 << (0x30 >> 4) = 1 << 3` into `state+9`
(`0x11439D`) at `0x48005444..0x48005454`.

The DAC analog PS setter is `0x48005EB0..0x48005F00` (file
`0x5EB0..0x5F00`), called by setter LUT index 15 via `0x48006C24`:

```text
48005EB0: prologue
48005EBA: mv s0,a0                 ; new DAC PS value
48005EBC: mv s2,a1                 ; update flag
48005EBE: nds.addigp s1,0x1376c -> 0x114394
48005EC2: lw a5,12(s1)             ; config pointer
48005EC4: mv a1,a0                 ; DAC PS becomes a1 argument
48005EC8: lbu a0,7(a5)             ; current gain becomes a0 argument
48005ECC: jal 0x480032c4           ; apply(gain=current, dac_ps=new)
48005ED0: lw a5,12(s1)
48005ED4: sb s0,16(a5)             ; store DAC PS to config+16
...
48005EE8: li a0,380; ... jalr -> 0x40000ee8
48005EF4: nds.bnec s2,1,0x48005EDC
48005EF8: li a0,0x50
48005EFC: jal 0x48005440           ; 0x48005440(0x50) => state+9 bit 5
```

Thus both setters first apply the pair `(gain, DAC analog PS)` through
`0x480032C4`, then store their own byte in config. The gain rendered by the
playback screen is only `config+7`; the DAC-PS state (`config+16`) changes the
hardware command payload but is not displayed by the existing renderer.

### 3.2 AMP voltage (`config+19`) apply path

Setter LUT index 3 calls `0x48005F04` via `0x48006C0C`:

```text
48005F04: prologue
48005F0C: mv s0,a0                 ; raw config value
48005F0E: mv s1,a1                 ; update flag
48005F10: addi a0,a0,40
48005F14: zext.b a0,a0
48005F18: jal 0x48003024           ; apply_amp_voltage(raw+40)
48005F1C: nds.lwgp a5,0x13778 -> 0x1143a0
48005F20: sb s0,19(a5)             ; store raw value in config+19
...
48005F38: ... 0x40000ee8(380)
48005F40: nds.bnec s1,1,0x48005F28
48005F44: li a0,0x40
48005F48: jal 0x48005440           ; 0x48005440(0x40) => state+9 bit 4
```

`0x48003024..0x4800307C` (file `0x3024..0x307C`) clamps its byte input to
`40..60` and makes two external calls to `0x540`:

```text
48003028: mv a5,a0                 ; value = raw+40
4800302C: li a4,60
48003030: bgeu a4,a0,0x48003038    ; if 60 >= value skip
48003034: li a5,60                 ; clamp max 60
48003038: mv a2,a5
4800303C: zext.b a5,a5
48003040: li a4,40
48003044: bgeu a4,a5,0x4800304C    ; if 40 >= value skip
48003048: li a2,40                 ; clamp min 40
4800304C: addi a2,a2,-40
48003050: zext.b a2,a2             ; offset 0..20
48003054: li a4,2
48003056: mv a3,a2
48003058: li a1,0
4800305C: li a0,62
48003060: jalr 1344(zero)          # 0x540(62,0,offset,offset,2)
48003064: li a4,1
48003066: li a3,0
48003068: li a2,71
4800306C: li a1,3
48003070: li a0,62
48003074: jalr 1344(zero)          # 0x540(62,3,71,0,1)
48003078: ret
```

`config+19` is a raw menu value (record 4 has value count `21`, matching
`0..20`); `+40` converts it to the clamped `40..60` range. The external target
`0x540` and the two calls' field meanings are **Unknown** (outside the
CPU-section implementation); the instruction-level arguments are Observed.

### 3.3 Gain/DAC-PS command packet encoding (`0x480032C4`)

`0x480032C4..0x48003316` (file `0x32C4..0x3316`) takes `a0 = gain`,
`a1 = DAC analog PS` and emits two 5-byte packets through `0x480031AC`:

```text
480032CA: snez a4,a1               ; a4 = (dac_ps != 0)
480032CE: neg  a4,a4               ; 0 or -1
480032D2: andi a4,a4,24            ; 0 or 24
480032D4: addi a4,a4,4             ; 4 or 28 (0x04 / 0x1C)
480032D6: li s0,32                 ; default gain=1 payload 0x20
480032DA: nds.beqc a0,1,0x480032EC ; gain==1 leaves s0=32
480032DE: mv s0,a0                 ; gain==0 => 0; gain==2 => 2
480032E0: nds.beqc a0,2,0x4800330C ; gain==2 goes to special case
480032E4: beqz a0,0x480032EC       ; gain==0 keeps s0=0
480032E8: li s0,48                 ; any other gain => 0x30
480032EC: a3=0; a2=0; a1=11; a0=15
480032F4: jal 0x480031AC           ; packet1: [0x0B, 0, 0, 0, a4]
480032F8: mv a4,s0; a3=0; a2=0; a1=8; a0=15
48003302: c.jal 0x480031AC         ; packet2: [0x08, 0, 0, 0, s0]
...
4800330C: ori a4,a4,2              ; gain==2: payload |= 2
48003310: li s0,49                 ; gain==2: second payload 0x31
48003314: j 0x480032EC
```

Observed resulting payload table:

| Gain (`config+7`) | DAC PS (`config+16`) | Packet 1 byte 4 (`cmd 0x0B`) | Packet 2 byte 4 (`cmd 0x08`) |
|---:|---:|---|---|
| 0 | 0 | `0x04` | `0x00` |
| 1 | 0 | `0x04` | `0x20` (`32`) |
| 2 | 0 | `0x06` (`0x04 \| 2`) | `0x31` (`49`) |
| other (e.g. >2) | 0 | `0x04` | `0x30` (`48`) |
| 0 | nonzero | `0x1C` (`28`) | `0x00` |
| 1 | nonzero | `0x1C` | `0x20` |
| 2 | nonzero | `0x1E` (`0x1C \| 2`) | `0x31` |
| other | nonzero | `0x1C` | `0x30` |

`0x480031AC..0x480031D0` (file `0x31AC..0x31D0`) packs the 5 bytes at
`sp+8..sp+12` (`a1,a2,a3,0,a4`) with length `5` and calls
`0x48003160(mask=a0=15, ptr=sp+8, len=5)`.

`0x48003160..0x480031A8` (file `0x3160..0x31A8`) checks mask bits 0 and 2.
Both are set for mask `15`, so for each packet it performs two sends:

```text
48003184: li a4,0x30; nds.sbgp a4,-0x638 -> 0x1005f0
4800318C: a1 = len; a0 = ptr; jal 0x4800311C
48003198: li a4,0x33; nds.sbgp a4,-0x638 -> 0x1005f0
480031A0: a1 = len; a0 = ptr; jal 0x4800311C
```

`0x4800311C..0x4800315C` (file `0x311C..0x315C`) implements the send by
loading selector byte `0x1005F0` and calling external helpers:

```text
48003128: nds.lbugp a1,-0x638 -> 0x1005f0
4800312C: li a0,0
48003130: auipc ra,0xb8006
48003134: jalr -1992(ra)           # 0x8968(0, selector)
48003138: mv a2,s1                 # len
4800313A: mv a1,s0                 # packet pointer
4800313C: li a0,0
48003140: auipc ra,0xb8006
48003144: jalr -1748(ra)           # 0x8A6C(0, ptr, len)
48003148: li a0,0
4800314C: auipc ra,0xb8006
48003150: jalr -1624(ra)           # 0x8AF4(0)
```

**Observed facts:** gain and DAC PS encode two 5-byte packets with command
bytes `0x0B` and `0x08`, selectors `0x30` and `0x33`, and the payload table
above. **Inferred:** these are hardware/audio command frames; **Unknown:**
the actual target/transport semantics of `0x8968`, `0x8A6C`, `0x8AF4`,
`0x540`, `0x35C`, and `0x40000EE8`, and whether any separate "Class AB/Class
H" mode is encoded beyond the gain/DAC-PS/amp-voltage values. No single
combined amp-mode field was found in `state` or `config`.

### 3.4 Active gain/amp values available for a playback-info display

| Value | Observed source | Values | Existing renderer | Missing / limitation |
|---|---|---|---|---|
| Gain | config `+7` (`0x10D437+7`) | `0/1/2` -> `L/M/H` via file `0x54318` table | Yes, drawn at `(46,58)` | Menu/UI names beyond `L/M/H` are not stored in firmware; any semantic label expansion is patch-defined/Unknown |
| DAC analog PS | config `+16` | menu record 2 count `2`; boolean-like `0/nonzero` in packet 1 | No | Not in renderer; read-only use requires reading `0x1143A0` -> `+16` |
| AMP voltage | config `+19` | menu record 4 count `21`; setter passes `raw+40`; clamped `40..60` | No | Not in renderer; electrical meaning and relation to class/mode Unknown |
| Combined amp mode | none observed | — | No | No combined enum found; External `0x540`/send-helper semantics Unknown |
| UAC version | config `+15` | menu getter/setter present | No | Settings field, not a playback renderer field |

---

## 4. Existing vs missing playback fields

| Required field | Existing storage | Values / range | Renderer consumes? | Status / missing-value note |
|---|---|---|---|---|
| Format | `state+24` (`0x1143AC`) byte | `1=PCM`, `2=DoP`, `3=DSD`, `0/other` no draw | **Yes** (`0x48005BEC`; branches at `0x5C2A..0x5C32`) | Exists; enum names Inferred from tables/UI strings |
| Sample rate | audio rate `0x1143D4+0` dword; derived index at `state+25` (`0x1143AD`) | rate in Hz; index table PCM 0..9, DoP/DSD 0..3 | **Yes** (`state+25` at `0x48005BF0`; strings indexed with `nds.lea.d`) | Exists; raw rate is not in `state`, only the index; unmatched rate falls back to index 0 (Observed lookup return 0, display consequence Inferred) |
| Bit depth | `0x1143D8` (`0x1143D4+4` dword) | observed writes `16`, `24`, `32` bits; audio code uses `>>3` bytes/sample | **No** (no read in `0x48005ADC..0x48005D88`; no config/menu field; no bit-depth label/table) | **Exists but not currently exposed to renderer.** Can be read directly at `0x1143D8` or copied by a minimal state hook; initial value before first writer Unknown |
| Volume | config `+14` (`0x10D437+14`) byte | `0..100` (clamped by changers; formatter supports 0..100) | **Yes** (`0x48005B4C`; formatted by `0x48007648`; drawn at `0x5B7C`) | Exists |
| Filter | config `+4` (`0x10D437+4`) byte | `0..4` -> `Fast/Slow/LL/F/LL/S/NOS` | **Yes** (`0x48005BBE`; table `0x4801A624`) | Exists |
| Gain / active amp mode | config `+7` byte (gain); config `+16` (DAC PS); config `+19` (AMP voltage) | gain `0/1/2` -> `L/M/H`; DAC PS 2 choices; AMP raw `0..20` -> clamped `40..60` | **Gain yes** (`0x48005B94..0x48005BA8`); DAC PS/AMP voltage **No** | Gain exists and is rendered. No combined "active amp mode" field exists; DAC PS and AMP voltage exist as separate settings and drive external helpers whose semantics are Unknown |
| Input source (auxiliary playback field) | config `+22` (`0x10D437+22`) byte | `1=MIC`, `2=COAX` | Partially: only `==2` draws `"COAX"`; `1` draws nothing | Exists; `1=MIC` label Inferred from getter/menu; no MIC string draw in current renderer |
| Master volume (settings-adjacent) | config `+24` byte | setting field, setter also calls `0x48005FE0` with config+14 | No | Exists but not a renderer-consumed playback value |

### Missing-value / placeholder guidance from static evidence

- Bit depth is **available** at `0x1143D8` but has no existing renderer
  display path. If a patch chooses not to hook it, a placeholder is required;
  if it reads it directly, values should be handled as `16`, `24`, or `32`
  with a fallback for `0`/unexpected values (initial value is Unknown).
- Combined amp mode is **not available** as a single field. Available
  component values are `config+7` (gain), `config+16` (DAC PS), and
  `config+19` (AMP voltage); a patch that cannot establish hardware semantics
  should display gain as observed (or placeholder for unsupported composite
  modes) rather than invent a class label.
- Sample-rate lookup misses return index 0, so a patch that displays the
  existing `state+25` index cannot distinguish a true `44100`/`DOP64`/`DSD64`
  from a lookup miss unless it adds a validity check or reads the raw rate at
  `0x1143D4+0`.

---

## 5. Concrete next static probes

1. **Bit-depth request routing:** follow the `0x48050A1C` jump-table entries
   at file `0x32EAC` and the callers of `0x48050A1C` to map exact UAC request
   IDs/values that reach `0x48050DC0` and `0x48050EE0`; verify which standard
   UAC SET_INTERFACE/format negotiation emits each selector `1..4`.
2. **Initial bit-depth value:** inspect startup/BSS clear code covering
   `0x1143D4..0x1143E0` (or all writes to `0x1143D8` outside the request
   handler) to determine whether the initial value is zero/uninitialized
   before the first UAC request.
3. **Descriptor builder invocation:** search indirect function-pointer tables
   or RAM callbacks for `0x48007984` and `0x48008138`; verify which of the
   emitted 16/24/32-bit descriptors is selected from stream `+36/+40` and
   `0x10D548`/`0x10D528` at runtime.
4. **External amp/gain helpers:** resolve the targets `0x540`, `0x8968`,
   `0x8A6C`, `0x8AF4`, `0x35C`, and `0x40000EE8` in the remaining image
   sections or boot overlays, and correlate the observed command bytes
   `0x0B`/`0x08` and payloads (`0x04/0x1C/0x06/0x1E`, `0x00/0x20/0x31/0x30`,
   selectors `0x30`/`0x33`, amp calls `0x540`) with a hardware protocol
   description.
5. **Amp-mode naming:** check whether resource strings for class/mode labels
   (if present) are referenced only by menu UI or by a state field; confirm
   whether any code derives a class name from `config+16` and/or `config+19`.
6. **Renderer source/sink helper semantics:** decode the exact meaning of
   `0x48004088` (custom `nds.shgp`) and `0x48004368`'s `a5`/state+18 flag
   bits, and identify the consumer of `0x100618` (set to `-1`/`0` around the
   format table branches) to ensure a patch does not disturb its cache/state.
7. **Rate fallback behavior:** confirm whether `state+25` is ever set without
   a matching lookup result (for example direct writes elsewhere) by tracing
   all additional writes to `0x1143AD`/`0x1143AC`.

---

## 6. Evidence ledger

Classification: **O** = Observed, **I** = Inferred, **U** = Unknown.

| ID | Claim | Offsets / raw evidence / command | Class |
|---|---|---|---|
| E1 | CPU section maps virtual `0x48000000` to file `0x000000`; size `0x568B6`; image SHA-256 above | `analysis/firmware-image.md`, `analysis/cpu-firmware.md`; `sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin /tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin` | O |
| E2 | `GP=0x00100C28` from boot preamble | VA `0x48001020` file `0x1020`: bytes `97 01 10 b8` (`auipc gp,0xb8100`); `0x48001024` file `0x1024`: bytes `93 81 81 c0` (`addi gp,gp,-1016 # 0x100c28`); `python3 /tmp/opencode/clean_dis.py 0x48001000 0x48001090` | O |
| E3 | Low-RAM copy `0x100000..0x100588` from file `0x53E40..0x543C8`; gain letters at RAM `0x1004D8` = file `0x54318` | `0x4800A10C..0x4800A13C` (`addigp a4,-0xc28 -> 0x100000`; `a1=0x48053E40`; `size=0x588`; call `0x80318`); file `0x54318`: `4c 00 4d 00 48 00 00 00` | O |
| E4 | Renderer state base `0x114394`; config pointer stored at `state+0x0C` (`0x1143A0`) initialized to `0x10D437` | VA `0x48005AE8` file `0x5AE8`: `0b 14 c7 76` -> `nds.addigp s0,0x1376c -> 0x114394`; VA `0x48006396` file `0x6396`, 12 bytes: `b7 d7 10 00 8b d7 f8 00 2b 4c f7 76` | O |
| E5 | Renderer reads config+14 volume, config+7 gain, config+22 source, config+4 filter; state+24 format and state+25 rate index; state+12 pointer, state+18 flags, state+22 word, state+1 status | VA `0x48005AF0`, `0x5AFC`, `0x5B14`, `0x5B48..0x5BBE`, `0x5BDC`, `0x5BEC`, `0x5BF0`, `0x5CA8` (see Section 1.2/1.4); `clean_dis.py 0x48005adc 0x48005d88` | O |
| E6 | Gain display table at file `0x54318` is `L/M/H`; filter strings at `0x1A624` are `Fast/Slow/LL/F/LL/S/NOS`; source string `0x1A660` is `COAX`; format labels `0x1A6A4/0x1A6B0` are `PCM/DSD`; rate tables at `0x1A6FC/0x1A6BC/0x1A6DC` | Raw file dump commands around `0x1A624`, `0x1A660`, `0x1A6A0..0x1A74C`, `0x54318`; `nds.lea.h/w/d` instructions at `0x5B9C`, `0x5BC2`, `0x5C5C/5CCC/5D24` | O |
| E7 | Config field offsets and getter/setter LUT mapping (`+4,+5,+7,+8,+9,+11,+12,+13,+14,+15,+16,+17,+18,+19,+21,+22,+23,+24`) | Menu table file `0x1A818..0x1A8A7`; getter LUT file `0x1A768`; setter LUT file `0x1A7C0`; functions `0x6AF4..0x6CBC`, `0x5E64..0x5F50`, `0x5FE0`, `0x61D0`, `0x6260`, `0x6320`, `0x662C`, `0x669C`, `0x66CC`; `clean_dis.py` ranges quoted in Section 1.3 | O |
| E8 | Volume field config+14 range/format: volume setter writes original value to config+14 and supports formatter 0..100; renderer draws `VOL` at `(12,72)` and value at x=8 with y computed from width | `0x48005FE0..0x48006124` (`sb s1,14(s3)` at `0x60EC`, derived state+16/17 at `0x60D6`/`0x60E2`); `0x48007648..0x480076A4`; `0x48005B2C..0x48005B7C` | O |
| E9 | Stream state `0x10D520` initializer and fields `+0,+36,+40,+44,+48,+52,+56,+60` | `0x480025D4..0x48002612`; `0x48050E64..0x48050EDC`; `clean_dis.py 0x480025d4 0x48002614` and `0x48050d60 0x48050e98` | O |
| E10 | Audio state `0x1143D4`: rate `+0` initialized 48000; bit-depth field `+4` at `0x1143D8`; initialization of surrounding fields | `0x48007876..0x48007966` raw bytes/first lines quoted; `0x48007876` file bytes `8b 17 c7 7a 31 67 13 07 07 b8 98 c3`; `clean_dis.py 0x48007870 0x48007984` | O |
| E11 | UAC/request handlers write bit depth at `0x1143D8` with values 16/24/32, compare-before-write; selector 4 writes 32 plus `0x10D548=2` | `0x48050DCC..0x48050E98`, `0x48050EE0..0x48050F7E`; specific instructions `li a4,16/24/32`, `nds.swgp a4,0x137b0 -> 0x1143d8` at `0x50DE6`, `0x50E1C`, `0x50E48`, `0x50E8E`, `0x50F50`, `0x50F64`, `0x50F7A`; `clean_dis.py 0x48050d60 0x48050f84` | O |
| E12 | Bit-depth readers convert `bits >> 3` to bytes/sample in audio paths | `0x4805028C..0x4805029C`, `0x480520C2..0x480520C8`, `0x48052198..0x480521A4`, `0x4805223A..0x48052244`, `0x4804F9D4..0x4804F9DE`; `0x4800300C..0x48003016` | O |
| E13 | Format/rate update function maps stream `+36==2`, `+0==1`, `+40` -> format `1/2/3` and rate index via tables, writes `state+24/+25` | `0x48007530..0x48007634`; only `jal 0x48007530` at `0x48002500`; tables `0x1A970` (10 dwords) and `0x1A998` (4 dwords); `clean_dis.py 0x48007530 0x48007640`, `0x480073f4 0x48007494` | O |
| E14 | Descriptor builders contain 16/24/32 resolution immediate stores | `0x48007BE4/7BE6`, `0x48007CC8/7CCC`, `0x48007ED8/7EDC/7EE4/7EE6`, `0x48007FB6/7FBA/7FC2/7FC4`, `0x480083B6/83B8`, `0x4800849A/849C`, `0x480086A8/86AC/86B4/86B6`, `0x4800878A/878E/8796/8798`; `clean_dis.py` ranges in Section 2.5 | O (code bytes) / I (descriptor/format role) / U (runtime invocation) |
| E15 | Gain setter `0x48005E64` reads DAC PS config+16, calls `0x480032C4(gain,ps)`, stores gain config+7, post flag path `0x40000EE8(380)` / `0x48005440(0x30)` | `0x48005E64..0x48005EAE`; setter LUT index2 `0x48006C18`; disassembly quoted in Section 3.1 | O |
| E16 | DAC analog PS setter `0x48005EB0` reads gain config+7, calls `0x480032C4(gain,new_ps)`, stores config+16, post path `0x48005440(0x50)` | `0x48005EB0..0x48005F00`; setter LUT index15 `0x48006C24` | O |
| E17 | AMP voltage setter `0x48005F04` calls `0x48003024(raw+40)`, stores raw config+19, post path `0x48005440(0x40)`; `0x48003024` clamps 40..60 and calls external `0x540` twice | `0x48005F04..0x48005F4C`, `0x48003024..0x4800307C`; setter LUT index3 `0x48006C0C` | O (instructions/arguments); U (`0x540`/`0x40000EE8` implementation and electrical semantics) |
| E18 | `0x480032C4` emits command packets `0x0B` and `0x08` with observed payload values; `0x31AC`->`0x3160` sets selector `0x30`/`0x33` and calls external `0x8968`/`0x8A6C`/`0x8AF4` | `0x4800311C..0x480031D0`, `0x480032C4..0x48003316`; decoded instructions quoted in Section 3.3; `clean_dis.py 0x4800311c 0x48003316` | O (control flow/payloads); U (bus/transport semantics) |
| E19 | No bit-depth access in renderer `0x48005ADC..0x48005D88`; no bit-depth config/menu field; no combined amp-mode field found in state/config | Full renderer range scan; getter/setter LUT and menu table scan; config offsets table; `clean_dis.py 0x48005adc 0x48005d88`, raw table dumps | O (absence in inspected ranges); U (initial bit depth / external amp semantics) |

## 7. Verification and files changed

Static verification commands used (all offline; no firmware modification):

- `sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin /tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin`
- `python3 /tmp/opencode/clean_dis.py <start> <end>` over the ranges listed in
  Sections 1-3 and the ledger (Andes custom/compressed-safe disassembly).
- Python raw-byte/struct checks against
  `/tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin` for the menu,
  getter/setter, string, rate, and gain tables.

Files changed in the repository: **`analysis/playback-state-map.md`** only.
`tasks.md` and all other files were left untouched. No commit was made.

## 8. Remaining open questions

- `0x1143D8` initial value before the first UAC handler write (probe in
  Section 5 item 2).
- Exact request IDs/control types that lead to the four bit-depth selector
  paths (probe item 1).
- Runtime invocation path and selection between the two UAC descriptor
  builders (probe item 3).
- Implementation and hardware meaning of external helpers `0x540`, `0x8968`,
  `0x8A6C`, `0x8AF4`, `0x35C`, `0x40000EE8` (probe item 4).
- Whether any separate class/amp-mode name is derivable from config `+16` or
  `+19`, rather than being only UI/documentation terminology (probe item 5).
