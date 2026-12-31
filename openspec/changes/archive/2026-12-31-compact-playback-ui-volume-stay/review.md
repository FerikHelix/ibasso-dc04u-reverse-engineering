# Review

**Verdict:** PASS
**Tier:** M
**Approval:** not required (S, M)
**Rounds:** 0
**Independent:** yes
**Reviewed:** Baseline `a8c9fc53e4d241689e7cc59208ca5c31a66a0686` + prior uncommitted Linux-flasher/playback work, then working tree changes for `tools/playback_info_patch.py`, `tests/test_playback_info_patch.py`, `analysis/playback-ui-map.md`, `analysis/playback-info-patch.md`, `analysis/evidence-index.md`, `README.md`, and `analysis/playback-info-screen-mockup-v5.svg`/`.png`. After the independent reviewer's pass, only minor documentation corrections and test-strengthening changes were applied (no application code changed).

## Findings

| # | Severity | Location | Problem and failure scenario | Status | Resolution or evidence |
|---|---|---|---|---|---|
| 1 | MINOR | `analysis/playback-ui-map.md:837,865,875` | Section 7 named the 8bpp font0 blitter `0x4710` as the selector-2 glyph blitter; the selector-2 path calls the 1bpp blitter at `0x4588` (`jal` at `0x490C`). A future debugger could inspect the wrong blitter and infer incorrect two-plane bitmap semantics. | fixed | Corrected section 7 to cite `0x4588` and distinguish it from the other branch's `0x4710`. |
| 2 | MINOR | `tests/test_playback_info_patch.py:1090-1093` | Font2 width tests relied on the simulator/helper returning `8 * len(text)` without checking the firmware selector-2 `char_width` bytes, so a misread advance assumption could pass tests. | fixed | Added raw firmware checks for the selector-2 branch bytes at `0x41BC..0x41BF` and fixed `li a0,8; ret` bytes at `0x41F0..0x41F3`. |
| 3 | MINOR | `tests/test_playback_info_patch.py:1456` | Volume stubs were tested in isolation with mocked handler/redraw helpers; no test executed the full `0x516c -> VOL_OPEN_STUB -> 0x77f8 -> patched 0x7830/0x7864 -> VOL_REDRAW_STUB -> 0x5558` chain. | fixed | Added full-chain emulated test covering volume up/down, 0/100 clamps, `config+14` update, apply/consume calls, redraw invocation, no volume OSD, mode 3 preservation, and epilogue return. |
| 4 | MINOR | `analysis/evidence-index.md:143` | Linux flasher bullet listed the prior 86-test suite count while the same file reported 88, making recorded verification ambiguous. | fixed | Updated to the current 89-test suite count (with the new full-chain test) consistently in both locations. |
| 5 | MINOR | `analysis/playback-ui-map.md:1-11,768` | Sections 1-6 still called the v4 font1 layout "final" and listed the old v4 candidate digest without marking it historical against the current v5 change. | fixed | Marked sections 1-6 as historical v4 and pointed to section 7 and `analysis/playback-info-patch.md` for current v5 layout/candidate details. |

## Pre-existing Issues

None identified in code touched or relied on by this change.

## Spec Coverage

| Requirement / Scenario | Code | Test | Met |
|---|---|---|---|
| ADDED Volume up keeps playback screen visible | `VOL_OPEN_STUB` mode-3 handler path; `VOL_REDRAW_STUB` playback redraw; `0x516c`/`0x5184`/`0x7830`/`0x7864` retargets (`tools/playback_info_patch.py`) | `test_patch_spec_structure_entry_jumps_caves_and_strings`, `test_emulated_volume_open_stub_gates_by_screen_mode`, `test_emulated_volume_redraw_stub_gates_by_screen_mode`, `test_emulated_volume_full_chain_keeps_playback_mode_and_updates_volume` | yes |
| ADDED Volume down keeps playback screen visible | Same via handler `0x77f8` down path and redraw gate | Same tests, including key 11 cases in full-chain test | yes |
| ADDED No volume overlay replaces the screen | Mode-3 open path bypasses `0x77b0`; mode-3 redraw bypasses `0x76ac`; non-mode-3 tail-jumps originals | Stub tests assert no `volume_osd_calls`/`volume_open_calls` in mode 3 and preserved behavior in modes 4/6 | yes |
| MODIFIED Existing screen remains accessible | Both renderer entries redirected to shared cave renderer; wrappers/timer paths untouched | Entry target tests, emulated render through `0x48005940`/`0x48005ADC`, preservation/changed-offset checks | yes |
| MODIFIED Audio behavior stays unchanged | Only entries, cave payload/strings, four volume call sites, CPU checksum changed; `0x5fe0`, `0x73ec`, clamp/audio code unchanged | `test_generate_candidate_validates_preserves_and_replays`, deterministic hashes, preservation checks | yes |
| MODIFIED Rows do not collide or clip | Selector-2 v5 layout margins/rules/bar coordinates | Layout constants, worst-case widths, emulated row/bounds tests, mockup geometry check | yes |
| MODIFIED All displayed glyphs are readable | Selector 2 only; ASCII 32..122 strings; no malformed font1 glyphs/`AUDIO`/`COAX`/`PLAYBACK` | Raw font2 glyph decode/coverage tests, raw `char_width` byte checks, emulated font `[2]` assertions | yes |
| MODIFIED Playback fields and placeholders remain intact | Format/rate/filter/bit-depth/gain/volume/placeholder selection in cave renderer | Emulated PCM/format/rate/gain/volume/bit-depth/placeholder tests and full-chain volume redraw test | yes |

## Accepted Risks

None requiring user acceptance for tier M.
