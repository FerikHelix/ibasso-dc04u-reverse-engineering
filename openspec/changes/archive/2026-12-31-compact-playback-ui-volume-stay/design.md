# Design

## Context

See `proposal.md` for motivation. The current v4 patch redirects both playback/status entries (`0x5940`, `0x5ADC`) to a cave renderer using font1 (20x20 cell). The firmware also contains an existing compact font selected by `0x40D0(2)` from table `0x1A9B4` (91 glyphs, 16-byte stride); static verification shows 8 px horizontal advance, an 8 px wide x 16-row cell, and used-glyph ink rows 3..11 (row 12 only for `/`). Volume up/down handlers at `0x7818`/`0x7848` update `config+14`, call `0x76ac(0)` at `0x7830`/`0x7864` to redraw the volume OSD, call `0x5fe0` to apply volume, and call `0x73ec` to consume the key. Separately, the shared key dispatcher `0x502c` opens the full-screen volume OSD through `0x77b0` at `0x516c`/`0x5184` when playback screen mode 3 is active (state byte `0x114394` low 3 bits); `0x77f8` is the mode-4 volume handler reached from `0x5088`. Both the open path and the redraw path therefore need mode-3 gating to keep the playback screen visible.

## Goals / Non-Goals

**Goals:**
- Produce a deterministic, same-size v5 firmware candidate with the compact-font layout and volume-up/down behavior, validated offline with fake/emulated tests and manifest replay.
- Keep the patch confined to the existing cave/entry/string changes plus the minimal volume-handler call-site redirects.

**Non-Goals:**
- No custom font scaling or new glyph tables; no changes to audio/DSP/MOD or non-playback screens beyond preserving their behavior.

## Decisions

- **Use compact font selector 2 uniformly** (`0x1A9B4`, 8 px advance, ink rows 3..11). It is the only existing smaller ASCII font; using it avoids custom scaling and gives enough vertical room for three bands and centered rules.
- **v5 layout**: margins `x=4..156`; header row format (`PCM`/`DSD`/`--`) at `x=4`, filter right-aligned to `x=156` (drop `AUDIO`/`COAX` token); stream labels/values in left/right rails (`RATE`/value at `x=4`, `BIT DEPTH`/value right-aligned to `x=156`); bottom settings `GAIN`/value left and `VOL`/value right-aligned with the bar under the volume group. Rules sit centered in the group gaps. Representative mockup: `analysis/playback-info-screen-mockup-v5.svg`/`.png`.
- **Volume key behavior**: add two gated cave stubs and retarget four call sites in the CPU image. `VOL_OPEN_STUB` replaces the `jal 0x77b0` volume-screen open calls at `0x516c`/`0x5184`: when state byte `0x114394` low 3 bits equal 3 (playback screen), it calls the existing `0x77f8` volume handler (clamp/update `config+14`, nested redraw call site, `0x5fe0` apply, `0x73ec` consume), performs the original wake (`0x4068` + bit 3 set) if bit 3 was clear, and returns through the `0x502c` epilogue at `0x5164` without writing mode 4. For other screen modes it tail-jumps original `0x77b0`, preserving the original full-screen volume OSD and caller mode-4 update. `VOL_REDRAW_STUB` replaces the `jal 0x76ac` OSD redraw calls at `0x7830`/`0x7864`: when mode is 3 it calls the existing `0x5558` playback redraw wrapper (reaching the patched compact renderer); otherwise it tail-jumps original `0x76ac(0)` so other screens keep their volume OSD. `0x5fe0`, `0x73ec`, and the handler clamp logic stay unchanged.
- **Verification approach**: extend the existing deterministic patch tests/emulator to validate font2 glyph/advance/row values, header/field/placeholder/bar layout, preservation of untouched bytes, manifest replay, and volume-handler call targets; do not rely on hardware validation in tests.

## Risks / Trade-offs

- [Compact font advance/row offsets may differ from the manual decode or helper width handling] → Verified statically: selector-2 `char_width` returns fixed 8 px and raw glyph bytes decode as 8x16 cells with used ink rows 3..11 (12 for `/`); emulated layout tests assert widths/bounds.
- [Retargeting volume handler calls could affect volume keys on non-playback screens] → Both stubs gate strictly on active screen mode `state[0]&7 == 3`; non-mode-3 paths tail-jump the original firmware targets and tests cover mode 4/6 preservation. Residual risk is runtime hardware behavior, not statically covered.
- [Smaller 8 px glyphs may be harder to read on hardware] → Use verified high-contrast palette and clear bands; hardware validation remains separately approval-gated.
- [Writing/redrawing on every volume repeat may flicker] → Keep the existing redraw helper/flush path and verify call frequency; no audio path change.
- [Volume screen mode may differ from the statically traced values] → Mode 3 playback / mode 4 OSD and bit-3 wake flag are derived from static control flow; if device behavior disagrees, gating can be revised in a follow-up without changing audio/apply code.
