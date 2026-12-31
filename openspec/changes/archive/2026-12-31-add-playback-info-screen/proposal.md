# Proposal

**Tier:** L - Changes firmware UI and audio-state rendering with an offline repack and deferred hardware-flash risk; no device recovery path is established.

## Why

The released DC04U firmware already contains a playback/status renderer and the strings needed for volume, PCM/DSD/DOP format, and sample-rate display (`VOL` at `0x1A6A0`, format labels at `0x1A6A4..0x1A6F4`, sample-rate labels at `0x1A6FC..0x1A74B`, referenced by code around `0x48005ADC..0x48005D88`). It does not visibly expose bit depth or the active gain/amp mode on that same screen.

The requested feature puts the current playback format, bit depth, active gain/amp mode, and volume together so the user can see how the DAC is processing the current stream without navigating separate menus. We should extend the existing screen rather than build a new UI stack, and first map the exact state fields and drawing path so the patch does not guess at layout or data sources.

## What Changes

- Statically map the existing playback/status renderer, its screen state structure, drawing helpers, font/layout metrics, and refresh path.
- Map where the firmware stores negotiated sample rate, bit depth, input format, volume, and active gain/amp mode; identify whether any missing value needs a minimal UAC/audio-state hook.
- Extend the existing playback status screen so sample rate, bit depth, active gain/amp mode, and volume appear together, with explicit fallback display for unavailable values.
- Add safe offline firmware patch/repack generation that writes a new validated image copy, recomputes section checksums, preserves unrelated bytes, and refuses to overwrite originals or existing outputs.
- Record observed/inferred/unknown findings and the exact patch strategy in analysis reports; hardware flashing and on-device visual validation remain a separately approved follow-up.

## Capabilities

### New Capabilities

- `dc04u-playback-info-screen`: Defines the playback information shown together on the existing firmware screen, including sample rate, bit depth, active gain/amp mode, volume, accuracy, and unavailable-value behavior.

### Modified Capabilities

- `dc04u-cpu-firmware-analysis`: Adds the requirement to map the playback/status UI renderer and the audio/display state fields needed by the playback info screen, with cited evidence and unknowns.
- `dc04u-firmware-image`: Adds safe offline generation of modified firmware copies with updated checksums and original-artifact preservation.

## Non-Goals

- Executing the Windows updater, flashing hardware, opening a USB/HID device, or claiming on-device behavior without explicit approval.
- Adding the music visualizer, changing audio DSP/filter behavior, or modifying the MOD blob.
- Building a separate playback screen or redesigning navigation; the existing playback screen is the integration point.
- Recovering or redistributing vendor secrets, keys, or firmware binaries.

## Impact

- New static analysis reports and patch/repack tooling under `tools/` and `analysis/`.
- Additional tests for deterministic patching, checksum updates, output refusal, and original-file preservation.
- The generated modified firmware image is an offline artifact; flashing it is outside this change and would require a later explicit approval and recovery plan.
- Existing read-only parser behavior and original files under `DC04U_3.76_firmware/` remain unchanged.

## Decisions

| Question | Chosen | Turned down | Decided by |
|---|---|---|---|
| What should the gain field show? | The active gain/amp mode tracked by firmware (for example the selected gain/voltage/class mode) | Numeric dB/register value only; showing both mode and numeric value | user |
| Where should the playback info appear? | Extend the existing playback/status screen that already shows volume, format, sample rate, and filter | New dedicated screen with separate navigation; full redesign of the existing screen | user |
| Is hardware validation part of this change? | No; produce and validate the offline patch first, with hardware flashing/validation requiring separate explicit approval | Flashing or device testing during apply | assumed |
| Should OpenSpec archive guidance check `review.md`? | Add the recommended archive guidance to `openspec/config.yaml` | Leave config unchanged | user |
