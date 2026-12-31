# Tasks

**Baseline:** a8c9fc53e4d241689e7cc59208ca5c31a66a0686 + uncommitted linux-flasher-and-playback-ui-fix changes, compact-playback-ui-volume-stay planning artifacts, and v5 mockup

## 1. Verify compact font and volume handlers; finalize v5 mockup

> depends: none | files: analysis/playback-ui-map.md, analysis/playback-info-screen-mockup-v5.svg, analysis/playback-info-screen-mockup-v5.png | parallel: no

- [x] 1.1 Verify compact font selector 2 behavior statically from raw font table `0x1A9B4` and helper code (`0x40D0`, `0x4838`, `0x41A8`/`0x4258`, `0x4C54`): advance width, glyph decode orientation, ink rows, and required glyph coverage; record observed/unknown facts in `analysis/playback-ui-map.md` and verify with raw byte/offset checks.
- [x] 1.2 Trace volume up/down handlers `0x7818`/`0x7848` and the volume OSD call sites `0x7830`/`0x7864` (`0x76ac`, `0x76ac(1)` callers) to determine active-screen conditions; record a safe retarget/gating plan in `analysis/playback-ui-map.md` without guessing runtime behavior.
- [x] 1.3 Update `analysis/playback-info-screen-mockup-v5.svg`/`.png` to show `PCM`/format at left `x=4`, filter right-aligned, no `AUDIO`/`COAX` token, and the verified v5 coordinates; render and check pixel/geometry bounds against the layout.

## 2. Implement compact v5 patch and live-volume redraw

> depends: 1 | files: tools/playback_info_patch.py, tests/test_playback_info_patch.py | parallel: no

- [x] 2.1 Update `tools/playback_info_patch.py` to render the compact-font v5 layout (selector 2, format left, filter right, grouped rules/bar, placeholders/fields preserved) and verify deterministic candidate generation/parser validation.
- [x] 2.2 Patch the volume up/down OSD call sites to redraw the playback-info screen (or gate safely per task 1.2), preserving volume apply `0x5fe0`, redraw tick `0x73ec`, register ABI, and other screen behavior; verify the exact byte changes and manifest operations.
- [x] 2.3 Extend `tests/test_playback_info_patch.py` to cover compact glyph metrics/placement/bounds/overlaps/header/placeholder behavior, volume handler call targets/gating, preserved audio/header/MOD/untouched bytes, checksum/manifest replay, and deterministic candidate generation; run the full unittest suite and verify it passes.

## 3. Update reports and integration verification

> depends: 2 | files: analysis/playback-info-patch.md, analysis/evidence-index.md, README.md | parallel: no

- [x] 3.1 Update `analysis/playback-info-patch.md`, `analysis/evidence-index.md`, and `README.md` with the v5 compact-font layout, final cave/entry/volume-handler changes, candidate digest/size, mockup reference, and remaining hardware unknowns; verify referenced artifacts exist and commands match.
- [x] 3.2 Run integration verification: `openspec validate "compact-playback-ui-volume-stay" --strict`, read-only parser/JSON check, full `python3 -m unittest discover -s tests -v`, original firmware/updater SHA-256 checks, fresh-temp candidate generation with parser/manifest replay, and confirm no original files changed or hardware accessed.

## 4. Review gate

> depends: all | files: review.md | parallel: no

- [x] 4.1 Review the change following `openspec instructions review --change "compact-playback-ui-volume-stay" --json` and verify review.md has verdict PASS or PASS WITH ACCEPTED RISK, plus recorded user approval if the selected tier requires it.
