# Spec Delta

## ADDED Requirements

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
