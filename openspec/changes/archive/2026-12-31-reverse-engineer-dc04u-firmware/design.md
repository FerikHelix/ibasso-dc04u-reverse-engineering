# Design

## Context

See `proposal.md` for motivation. The workspace contains the uploaded DC04U v3.76 image, its Windows updater, and README. Static work has already established an `SPV@` container layout, a plaintext RISC-V CPU code window at `0x48001000`, readable CPU strings, a high-entropy MOD blob, and a `.NET` updater with a native HID bridge. Those findings need to become reproducible repository artifacts without turning the project into a live-device or firmware-modification workflow.

## Goals / Non-Goals

**Goals:**

- Produce a deterministic offline report for the `SPV@` container and its sections.
- Keep every analysis claim traceable to a file offset, digest, or evidence identifier.
- Separate confirmed findings from unknown or inferred behavior.
- Add a read-only test suite that detects parser and report regressions.

**Non-Goals:**

- Full decompilation of every RISC-V routine or recovery of undocumented algorithms.
- Emulating the CPU or executing/emulating the updater.
- Recovering vendor keys or interacting with a DC04U device.

## Decisions

- **Offline Python 3 standard-library parser** for the `SPV@` header and section table. This avoids adding dependencies and keeps report generation reproducible; external Binwalk/Unblob/Ghidra are evidence tools, not required runtime dependencies. Alternative: rely only on ad-hoc REA output, rejected because it leaves findings non-reproducible.
- **New outputs only**: implement parser/tests in `tools/` and `tests/`, and write findings under `analysis/`. Never edit files under `DC04U_3.76_firmware/`. Alternative: write reports next to firmware files, rejected because it risks confusing evidence with derived output.
- **JSON report plus Markdown findings**: the parser emits machine-readable JSON (and human summary) while durable notes live in Markdown. Alternative: Markdown-only, rejected because checksums and section boundaries should be machine-checkable.
- **Disassembly-backed architecture claim**: state RISC-V 32-bit little-endian only where the inspected bytes decode as RISC-V (notably the CPU code region at virtual `0x48001000`), and cite the evidence. Alternative: infer architecture from the device/chip product name, rejected because it is not byte-level evidence.
- **Separate encryption tool from released image**: document `encrypt_form`/`do_encrypt` as updater functionality, but mark the released image as plaintext where direct disassembly succeeds. Alternative: treat encryption metadata as proof of encryption, rejected because the actual bytes are readable code.
- **Static-only updater analysis**: extract the SFX payload to a temporary directory and inspect metadata/exports/strings; no execution, device opening, or flashing. Any later capture or hardware step requires a new explicit approval.

## Risks / Trade-offs

- [Parser encodes one observed variant of the `AMAO` header] → include explicit unknown-field warnings and fail clearly on unsupported variants rather than guessing.
- [Byte-sum checksum rule excludes the CPU checksum field] → test both valid and corrupted images and document the exact convention in the report.
- [MAP/architecture inference from byte signatures can be wrong] → require coherent disassembly or multiple evidence types, preserve confidence labels, and report unknown regions.
- [Temporary extracted updater files may contain sensitive or untrusted content] → keep them under a temporary directory, never execute them, and treat strings/files as evidence only.
- [MOD blob may be mislabeled as code or compressed data] → keep it explicitly unclassified until executable or format evidence is found.

## Migration Plan

This change has no deployment step. Apply it by adding `tools/dc04u_firmware.py`, `tests/test_dc04u_firmware.py`, and `analysis/` reports, then running the parser and test suite against the original firmware. Rollback is deletion of those added files; original files under `DC04U_3.76_firmware/` are never modified, so no data migration is required.

## Open Questions

- What do the first four bytes at image offset 0 (`0x0A40006F`) represent? The parser should preserve them as an unknown field without blocking section parsing.
- What is the format and purpose of the MOD blob, and can future static probes classify it?
- What are the live USB/HID packet sequences, device acknowledgements, and key-handling rules? These remain unknown until a separately approved capture or runtime investigation.
