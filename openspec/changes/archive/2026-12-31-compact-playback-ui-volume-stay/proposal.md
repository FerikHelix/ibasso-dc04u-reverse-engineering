# Proposal

**Tier:** M - changes playback-info screen behavior inside the existing firmware UI boundary, without auth/data/migration or rollback risk beyond the existing patch workflow.

## Why

The first on-device playback-info screen validated the concept but the 20x20 font1 layout is dense on the 160x80 display, and the volume up/down keys still invoke the original volume OSD instead of keeping the new screen visible. A compact single-font layout with clearer grouping and live volume feedback will be easier to read and test on hardware.

## What Changes

- Replace the four-row font1 layout with a pixel-accurate compact-font (font selector 2) v5 layout using the existing 8 px wide glyph table (`0x1A9B4`), with three separated bands: header/status, stream metrics, and device settings.
- Header row: show the format (`PCM` / `DSD` / `--`) at the left margin and the filter right-aligned; remove the `AUDIO`/`COAX` source token from the playback info screen.
- Keep the same displayed fields and placeholder rules: sample rate, bit depth, gain value, volume, format, filter, and `--` fallbacks.
- On volume up/down key events, stop invoking the original volume OSD (`0x76ac(0)`) and redraw the playback-info screen instead so the updated `VOL` value and bar remain visible on the same screen. Do not change volume apply/audio behavior.
- Update the offline patch generator, mockup, tests, and reports for the new layout and behavior.

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `dc04u-playback-info-screen`: update the legibility/layout requirement for the compact single-font v5 layout and header simplification, and add live volume-update behavior that keeps the playback-info screen visible on volume key events.

## Non-Goals

- No custom font scaling or new glyph tables; use the existing firmware compact font2 unless static verification shows it cannot render required glyphs.
- No changes to volume/gain audio calculations, DSP, audio negotiation, MOD bytes, or other firmware screens/menus.
- No change to the Linux flasher/protocol or Windows updater, and no live flashing/hardware validation without separate explicit approval.
- No `AUDIO`/`COAX` source indicator preservation or restoration in this change.

## Impact

- `tools/playback_info_patch.py`, `tests/test_playback_info_patch.py`, and generated firmware candidate/manifest.
- Playback renderer cave/entry code and volume up/down call-site retargeting in the CPU section.
- `analysis/playback-ui-map.md`, `analysis/playback-info-patch.md`, `analysis/evidence-index.md`, `README.md`, and v5 mockup artifacts.

## Decisions

| Question | Chosen | Turned down | Decided by |
|---|---|---|---|
| How to reduce font size/space pressure? | Use existing compact font selector 2 (8 px advance, ~9 px ink height) for one uniform size | Keeping font1, custom font scaling | user |
| Header source token | Remove `AUDIO`/`COAX` and place format `PCM`/`DSD`/`--` on the left; filter remains right-aligned | Keeping `AUDIO` in center/left | user |
| Volume key behavior | Keep playback-info screen active and redraw updated volume instead of original volume OSD | Leave volume OSD as-is | user |
