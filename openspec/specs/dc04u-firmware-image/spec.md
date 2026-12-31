# dc04u-firmware-image Specification

## Purpose

Defines offline parsing, validation, reporting, and safe extraction behavior for the DC04U `SPV@` firmware image without executing or modifying it.

## Requirements

### Requirement: Parse SPV@ container header
The analyzer SHALL recognize the `SPV@` magic at file offset 4, validate the `AMAO` user-flag prefix at offset 12, and report the code-region address and size, build-date pointer, build-time pointer, and section count with their source offsets.

#### Scenario: Valid SPV@ header
- **WHEN** the analyzer receives the DC04U v3.76 firmware image
- **THEN** it reports magic `0x40565053`, user flag `0x4F414D41`, code-region address `0x48001000`, code-region size `0x19000`, section count `4`, and build-date/time pointers `0x4802CDF4` and `0x4802CE00`

#### Scenario: Unrecognized header
- **WHEN** the file lacks the expected `SPV@` or `AMAO` prefix
- **THEN** the analyzer rejects the image with a clear error and does not emit parsed section records as if the header were valid

### Requirement: Enumerate section records
The analyzer SHALL read the observed 16-byte section records and report each section's name, load address, file offset, byte length, and stored checksum, marking any record whose range exceeds the input as invalid.

#### Scenario: Valid section table
- **WHEN** the analyzer validates the DC04U v3.76 image
- **THEN** it reports `CPU` at offset `0x00000` with size `0x568B6`, `MOD` at offset `0x80000` with size `0x179D0`, and zero-length `PBK` and `EXT` records

#### Scenario: Out-of-bounds section
- **WHEN** a section record claims bytes beyond the file length
- **THEN** the analyzer reports the record as invalid and does not silently truncate or extract the claimed range

### Requirement: Validate section checksums
The analyzer SHALL verify section checksums using the observed byte-sum convention, excluding the `CPU` record's own checksum field bytes from its sum, and SHALL report both expected and observed values.

#### Scenario: Checksums match
- **WHEN** the analyzer validates the DC04U v3.76 image
- **THEN** the CPU checksum matches `0x021738E6` when its checksum field is treated as excluded and the MOD checksum matches `0x00ACFC34`

#### Scenario: Checksum mismatch
- **WHEN** a section byte changes so its byte sum differs from the stored checksum
- **THEN** the analyzer reports a validation failure identifying the affected section without modifying the input

### Requirement: Extract sections without modifying originals
The analyzer SHALL extract selected sections only to a new absent output directory or keep them in the report, SHALL never overwrite input files, and SHALL record SHA-256 digests for source and extracted bytes.

#### Scenario: Fresh extraction
- **WHEN** the user requests extraction to a new directory
- **THEN** the analyzer writes section bytes and reports matching source and extracted SHA-256 digests

#### Scenario: Existing output path
- **WHEN** the user requests extraction to an existing path
- **THEN** the analyzer refuses to overwrite it and leaves existing files unchanged

### Requirement: Report build metadata as evidence
The analyzer SHALL resolve build-date and build-time pointers only within validated image bounds and SHALL report decoded strings with source offsets, leaving invalid or unreadable pointers unknown.

#### Scenario: Valid metadata pointers
- **WHEN** the analyzer validates the DC04U v3.76 image
- **THEN** it reports build date `Dec 16 2026` and build time `14:18:02` with their file offsets

#### Scenario: Invalid metadata pointer
- **WHEN** a metadata pointer lies outside image bounds
- **THEN** the analyzer reports the metadata as unknown with a warning and continues parsing unaffected sections

### Requirement: Generate validated modified firmware copies
Firmware patch tooling SHALL write a modified image only to a new nonexistent output path, leave originals byte-identical, preserve all unrelated bytes, recompute affected section checksums, and report source and output SHA-256 digests.

#### Scenario: Modified copy is generated and validates
- **WHEN** authorized patch operations are applied to the original image with a new output path
- **THEN** the output differs only in the requested ranges and affected checksum fields, parses as valid, and reports matching source-unchanged and output SHA-256 digests

#### Scenario: Existing output path is refused
- **WHEN** the requested output path already exists or is a symlink
- **THEN** the tool refuses to write, leaves the existing path untouched, and reports the refusal as an error

#### Scenario: Unrelated image content is preserved
- **WHEN** the modified image is compared with the original
- **THEN** the `SPV@` header, section layout, load addresses, build metadata, and untouched sections such as `MOD`, `PBK`, and `EXT` are byte-identical outside the requested CPU patch and checksum fields

### Requirement: Record auditable patch provenance
The patch tooling SHALL emit a machine-readable manifest containing the original image SHA-256, output SHA-256, patched file offsets, replacement bytes, and checksum-field changes so every modification can be audited and reversed.

#### Scenario: Manifest matches generated image
- **WHEN** a modified image is generated
- **THEN** applying the manifest's recorded changes to the original image reproduces the output image and its digest, and the manifest identifies every changed offset
