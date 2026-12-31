# dc04u-cpu-firmware-analysis Specification

## Purpose

Defines evidence-backed analysis deliverables for the DC04U RISC-V CPU image, its readable configuration data, and the MOD data blob.

## Requirements

### Requirement: Identify CPU architecture from executable evidence
The analysis SHALL report the CPU section architecture as RISC-V 32-bit little-endian only when supported by disassembly or architecture-candidate evidence, and SHALL record the evidence and confidence for that conclusion.

#### Scenario: Coherent RISC-V code
- **WHEN** the analysis decodes the CPU code region at virtual address `0x48001000`
- **THEN** it reports RISC-V 32-bit little-endian with compressed-instruction support and cites the disassembly or candidate evidence

#### Scenario: Region without executable evidence
- **WHEN** a region has no qualifying instruction or format evidence
- **THEN** the analysis reports the architecture as unknown for that region instead of inferring one from nearby code

### Requirement: Map CPU memory and code regions
The analysis SHALL record the CPU load address and the boundaries of the code region starting at `0x48001000`, and SHALL distinguish executable code from header and data areas using cited offsets.

#### Scenario: CPU region map
- **WHEN** the analysis maps the CPU section
- **THEN** it records the section load base `0x48000000`, code start `0x48001000`, code-region boundary from the header, and data areas including the readable strings region after the code window

### Requirement: Document configuration strings
Readable strings in the CPU section SHALL be reported as observed byte strings with file offsets and grouped by apparent feature without claiming runtime behavior from their presence alone.

#### Scenario: Settings and audio labels found
- **WHEN** the analysis extracts printable CPU strings
- **THEN** it reports observed labels such as `Settings`, `Filter`, `Backlight`, `UAC2 HiFi`, and `Settings have been updated, please reconnect.` with offsets

#### Scenario: Runtime meaning not established
- **WHEN** a label appears in the image but no execution trace or caller mapping is available
- **THEN** the analysis lists it as an observed string and marks its runtime meaning unknown

### Requirement: Classify MOD blob without code claims
The MOD section SHALL be classified separately from CPU code using entropy, signature, string, and architecture checks, and SHALL remain unclassified data when no executable evidence is found.

#### Scenario: MOD has no executable evidence
- **WHEN** the MOD section is inspected
- **THEN** the analysis reports no recognized code architecture or archive signatures, reports the sole observed string `20251212`, reports its entropy, and keeps its format and purpose unknown

#### Scenario: Future executable evidence appears
- **WHEN** a later inspection finds valid executable headers or qualifying code signatures in MOD
- **THEN** the analysis updates the classification and records the new evidence rather than retaining the earlier data classification

### Requirement: Record plaintext and encryption status accurately
The analysis SHALL state that the released code region is plaintext RISC-V when direct disassembly succeeds, even if the container carries encryption address and size metadata, and SHALL document the updater encryption tool separately.

#### Scenario: Released image disassembles directly
- **WHEN** the analysis disassembles the region identified by the header encryption-address metadata
- **THEN** it records that the released image contains plaintext RISC-V code and does not require a key to analyze that region

#### Scenario: Region cannot be decoded
- **WHEN** a future image's corresponding region cannot be decoded or does not disassemble coherently
- **THEN** the analysis records the region as encrypted or unknown only with supporting evidence and does not claim a key was recovered

### Requirement: Keep an evidence ledger and unknowns
Each analysis claim SHALL record supporting evidence identifiers or byte offsets and SHALL separate observed facts, inferences, and unknown statements.

#### Scenario: Report includes evidence ledger
- **WHEN** the analysis report is generated
- **THEN** each confirmed finding carries an evidence ID or file offset and each unresolved question is listed as unknown with a next probe

### Requirement: Map playback UI renderer and state
The analysis SHALL identify and document the existing playback/status renderer, its drawing helpers, screen layout, update path, and the firmware state fields or sources for format, sample rate, bit depth, volume, and active gain/amp mode, citing file or virtual offsets.

#### Scenario: Renderer is mapped
- **WHEN** the playback/status screen code is analyzed
- **THEN** the analysis identifies its entry points, callers, text-drawing helper, layout coordinates, string/table references, and refresh or event path with cited offsets

#### Scenario: Playback state is mapped
- **WHEN** the state structure and audio/UAC paths are analyzed
- **THEN** the analysis records where sample rate, bit depth, format, volume, and active gain/amp mode are stored or marks any missing value as unknown with a concrete next static probe

### Requirement: Document playback screen patch strategy
The analysis SHALL record the exact functions, bytes, layout adjustments, and any minimal state hook required to extend the existing playback screen, and SHALL separate observed facts, inferences, and unresolved assumptions.

#### Scenario: Patch strategy is actionable
- **WHEN** the playback screen mapping is complete
- **THEN** the analysis records the target functions and byte ranges to change, the source of each displayed field, the fallback behavior for unavailable values, and any assumptions that still require evidence

#### Scenario: Evidence ledger is maintained
- **WHEN** new playback screen findings are added
- **THEN** each claim carries a file or virtual offset or an REA evidence ID and is classified as observed, inferred, or unknown
