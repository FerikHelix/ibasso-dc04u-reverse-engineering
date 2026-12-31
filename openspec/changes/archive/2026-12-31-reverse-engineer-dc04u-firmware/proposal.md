# Proposal

**Tier:** L - Spans the SPV@ firmware container, RISC-V CPU image, MOD data blob, and Windows updater/USB protocol; it may later touch hardware only behind explicit approval.

## Why

The DC04U firmware and its updater have yielded useful static findings, but they currently live only in analysis output. This change turns that work into a reproducible, evidence-backed reverse-engineering baseline so later investigation can build on confirmed facts instead of redoing discovery.

## What Changes

- Add a read-only offline parser/validator for the DC04U `SPV@` firmware image that reports header fields, section records, bounds, checksums, build metadata, and extracted section hashes.
- Add a durable analysis record and tooling for the RISC-V CPU image, including memory layout, code/data regions, configuration strings, and the MOD blob classification.
- Add a static analysis record for the Windows updater, its `.NET` app, native HID bridge, and USB/HID command surface; document what is observed versus inferred.
- Add repeatable verification checks and safety boundaries so originals are never modified, the updater is never executed, and hardware access or flashing remains out of scope unless separately approved.
- Record confirmed findings, evidence IDs/offsets, and open unknowns for the next investigation pass.

## Capabilities

### New Capabilities

- `dc04u-firmware-image`: Parses and validates the `SPV@` firmware container, its header, section table, offsets, sizes, checksums, and build metadata.
- `dc04u-cpu-firmware-analysis`: Analyzes the RISC-V CPU section, code/data layout, configuration strings, and the MOD data blob with evidence-preserving output.
- `dc04u-updater-protocol`: Documents the updater package, managed/native boundaries, HID exports, and firmware-upload protocol surface through static analysis.

### Modified Capabilities

None.

## Non-Goals

- Decrypting or bypassing protected vendor firmware, extracting secrets, or providing device keys.
- Executing the Windows updater, flashing hardware, or interacting with a connected DC04U device.
- Claiming runtime firmware behavior from static evidence alone.
- Reconstructing or redistributing vendor firmware or updater binaries.

## Impact

- New read-only analysis tooling, tests, and Markdown findings under the project workspace.
- No changes to the original files in `DC04U_3.76_firmware/`.
- Requires Python 3 for offline parsing/checks; REA and Binwalk remain optional evidence tools.
- No public API, deployment, or hardware interaction is introduced.

## Decisions

| Question | Chosen | Turned down | Decided by |
|---|---|---|---|
| What does this change cover? | Full reverse-engineering roadmap: firmware image, CPU analysis, MOD analysis, and updater protocol | Parser-only or documentation-only scope | user |
| How should analysis run? | Offline and static by default; no updater execution, flashing, or device access | Running the Windows updater or probing hardware now | user |
| What are the artifacts? | A small offline parser/validator, tests, and an evidence-backed analysis record | Manual ad-hoc notes only | assumed |
| How should the encrypted-region metadata be treated? | Treat the released image as plaintext unless a future check proves otherwise; document the encryption tool separately | Assuming the header means the code region is encrypted | assumed |
