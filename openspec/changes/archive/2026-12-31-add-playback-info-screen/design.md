# Design

## Context

See `proposal.md` for motivation and the capability specs for required behavior.

Observed in the released image:

- The CPU section is plaintext RV32LE+C at load base `0x48000000`; the SPV@ header parser and checksum validator already exist.
- A playback/status renderer appears around `0x48005ADC..0x48005D88`, calling helper `0x48004C54` with string pointers and positions that look like `draw_text(x, y, string)`.
- That code references `VOL` (`0x1A6A0`), `PCM` (`0x1A6A4`), `DSD` (`0x1A6B0`), DOP/DSD labels (`0x1A6BC..0x1A6F4`), and sample-rate strings (`0x1A6FC..0x1A74B`). It also references the filter label table at `0x1A624`.
- A rectangle call around `0x48005948` passes `160` and `80`; the actual display geometry and framebuffer/font capabilities are not yet established.
- `Gain` strings exist at `0x21048`/`0x21058`, and amp-mode labels (`AMP Voltage`, `Class AB`, `Class H`, `DAC Analog PS`) exist around `0x215EA..0x21746`; their callers and state representation are unmapped.
- Some UI-adjacent instructions decode as `.insn` in local `objdump`; mapping must verify byte-level encoding and use REA/other evidence before patching.
- The user approved the flat typographic **v3 mockup** at `analysis/playback-info-screen-mockup-v3.svg` (PNG: `analysis/playback-info-screen-mockup-v3.png`) as the visual target. It is intentionally different from the existing segmented amber tile layout: header line, large sample rate/PCM left, bit depth right, and gain/volume along the bottom, using a flat near-black, warm-white, amber, and pale-blue palette with sharp edges and no glow/gradients/rounded cards.

The existing container parser is read-only. Firmware patch generation must therefore be a separate, auditable path that reuses parser/validator routines without weakening the original-file safety guarantees.

## Goals / Non-Goals

**Goals:**

- Map the existing playback screen and its state inputs before choosing patch bytes.
- Reuse the existing renderer, string/table conventions, and screen path; prefer in-place changes within the CPU section.
- Add sample rate, bit depth, active gain/amp mode, and volume in one visible layout, with explicit placeholders when a value is unavailable.
- Produce a deterministic offline patch, a validated modified image copy, and a reversible patch manifest.
- Preserve original firmware/updater files and keep all hardware actions outside this change.

**Non-Goals:**

- Building a new graphics stack, changing navigation, or redesigning unrelated menus.
- Changing audio processing, filters, USB descriptors, or MOD content beyond the minimal state hook needed to display a requested field.
- Flashing, executing the updater, or validating pixels on a physical device.
- General-purpose firmware editing beyond the patch operations needed for this screen.

## Decisions

| Decision | Choice | Rationale / alternatives |
|---|---|---|
| Integration point | Extend existing playback/status renderer around `0x48005ADC` | User chose extending the existing screen. Avoids new screen lifecycle/navigation work; a dedicated screen or full redesign was rejected. |
| Gain field semantics | Show active gain/amp mode from firmware state | User chose mode over numeric dB/register value. Numeric gain may not exist and needs more decoding. |
| Layout strategy | Implement the approved v3 typographic layout as the visual target, adapted to the actual display geometry and font metrics: header, large sample rate/PCM left, bit depth right, gain/volume bottom | Existing code already draws volume, format, sample rate, and filter, but its segmented amber tiles are not the desired new layout. Reuse drawing helpers while changing the composition to the approved v3 mockup; exact coordinates wait for renderer mapping. |
| Missing-value behavior | Display an explicit placeholder such as `--` | Avoids stale or guessed values when bit depth is unavailable/not applicable or gain mode is unknown. |
| Firmware modification strategy | Prefer same-size in-place changes within the CPU section; stop and revise if space or instruction boundaries are unsafe | Preserves the header, section layout, `MOD` address, and checksum model. Relocating code into MOD or changing section layout would add large risk. |
| Patch tooling boundary | Add a separate offline patch/repack tool that reuses the parser/validator and refuses existing outputs | Keeps `tools/dc04u_firmware.py` read-only behavior intact. Direct in-place editing of the original is forbidden. |
| Validation | Offline container parse, checksum, unrelated-byte comparison, manifest round-trip, and static disassembly review; hardware validation separate | No device access or updater execution is allowed in this change. Static validation can catch layout/encoding/integrity errors but not runtime rendering. |
| Output provenance | Emit a JSON manifest with source/output hashes and changed offsets/bytes | Makes the patch auditable and reversible and supports reviewer verification. |

## Risks / Trade-offs

- **Display geometry/layout unknown** → Map `0x48004C54` metrics and screen clamp/rectangle calls before placing fields; if the layout cannot fit all four fields legibly, revise the layout plan rather than shrinking unknown metrics blindly.
- **Bit depth may not be stored in an accessible field** → Trace UAC descriptors and stream-format state first. If absent, add only the smallest state-capture hook needed and document the exact affected bytes; if that cannot be done same-size, stop and replan.
- **Gain mode state may be represented as an enum or multiple separate settings** → Map settings load/save and renderer paths together; show the active mode only when its source is unambiguous, otherwise use the placeholder requirement.
- **Custom/undecoded RISC-V instructions or compressed-instruction boundaries** → Verify every patch location against raw bytes, targeted disassembly, and REA evidence; do not patch strings/data that overlap executable instructions.
- **Unavailable code/string space inside CPU section** → Search existing padding/string tables and reuse existing labels where possible. Do not extend sections or move `MOD` without a revised design.
- **Modified image may fail updater/device validation beyond checksum** → Offline changes may not be flashable. Keep hardware flashing out of scope until updater protocol/device validation is resolved and explicitly approved.
- **No hardware rollback path proven** → Keep originals and generated outputs separate, keep the manifest reversible, and do not flash until a backup/recovery path exists.
- **Static tests cannot prove rendered pixels** → Use source-level disassembly/layout checks and manifest tests offline; defer on-device visual acceptance to a separately approved validation step.

## Migration Plan

This change produces an offline firmware patch artifact; it does not deploy to hardware.

1. Map the existing renderer, state structure, audio/UAC fields, and available CPU code/string space; record findings in `analysis/`.
2. Design the extended layout and exact patch regions; add any minimal display-state hook only if required.
3. Implement the deterministic patch tool and manifest generation; generate a modified image into a new output path while leaving originals untouched.
4. Validate the output with the existing parser, checksum checks, unrelated-byte comparison, manifest replay, and tests; complete the review gate.
5. Deployment to a device is a separate explicitly approved step. Before any flash, obtain a verified backup/readback path and a recovery procedure; until then, the generated image remains an offline artifact.

Rollback while offline: discard the generated output and use the manifest/source SHA-256 to confirm the original image; the original is never overwritten. Rollback after any future hardware flash: restore the verified original image through an approved recovery path; no such path is confirmed in this change.

## Open Questions

- What are the actual screen geometry, font metrics, and coordinate bounds? Resolve during renderer mapping before finalizing layout.
- Where exactly are bit depth and active gain/amp mode stored or derived? If absent, the mapping task will identify the smallest static state hook needed.
- Does the CPU section contain enough unused/padding/string space for new labels and layout without moving existing data? Resolve before generating the final patch; if not, replan rather than extend sections silently.
