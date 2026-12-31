# DC04U v3.76 Firmware Image Analysis

## Source and scope

| Item | Value |
|---|---|
| Source file | `DC04U_3.76_firmware/DC04U_V3.76.bin` |
| Size | `621008` bytes (`0x979D0`) |
| SHA-256 | `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |
| Parser | `tools/dc04u_firmware.py` (Python 3 standard library only) |
| Validation command | `python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json` |

This document records the output of the read-only parser/validator. It does not
claim runtime behavior, and it does not describe any modification to the
original firmware or updater. Every value below is reproducible from the source
file and matches the parser's JSON report.

## Header fields

The header is a little-endian array of 32-bit values. Offsets are relative to
the start of the firmware file.

| Offset | Size | Field | Value (hex) | Value (decimal) | Notes |
|---:|---:|---|---:|---:|---|
| `0` (`0x00`) | 4 | `unknown_offset0` | `0x0A40006F` | `171966575` | Unknown; preserved, not interpreted (`known: false`) |
| `4` (`0x04`) | 4 | `magic` | `0x40565053` | `1079398483` | ASCII `SPV@`; required by parser |
| `8` (`0x08`) | 4 | `code_region_address` | `0x48001000` | `1207963648` | Code-region/encryption metadata address |
| `12` (`0x0C`) | 4 | `user_flag` | `0x4F414D41` | `1329679681` | ASCII `AMAO`; required by parser |
| `16` (`0x10`) | 4 | `code_region_size` | `0x19000` | `102400` | Code-region/encryption metadata size |
| `20` (`0x14`) | 4 | `build_date_pointer` | `0x4802CDF4` | `1208143348` | Resolved via `pointer & 0xFFFFFF` |
| `24` (`0x18`) | 4 | `build_time_pointer` | `0x4802CE00` | `1208143360` | Resolved via `pointer & 0xFFFFFF` |
| `28` (`0x1C`) | 4 | `section_count` | `0x4` | `4` | Four 16-byte section records follow at offset `32` |

### Unknown offset-0 field

The first 4-byte field at file offset `0` is `0x0A40006F` (`171966575`). Its
meaning is unknown. The parser preserves it as `unknown_offset0` with
`known: false` and emits this warning while still parsing the rest of the image:

```text
Header field at offset 0 is unknown; preserved as 0x0A40006F without interpretation.
```

The parser rejects an image whose magic at offset `4` is not `0x40565053`
(`SPV@`) or whose user flag at offset `12` is not `0x4F414D41` (`AMAO`), and
does not emit section records for such an image.

## Section table

Section records start at file offset `32`; each is 16 bytes: 4-byte name, u32
load address, u32 size, u32 stored checksum. The file offset is derived as
`load_address & 0xFFFFFF`.

| Index | Record offset | Name | Load address | File offset | Size (dec) | Size (hex) | Stored checksum | Observed checksum | Match | Range valid | SHA-256 of section bytes |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---|---|---|
| 0 | `32` (`0x00020`) | `CPU` | `0x48000000` (`1207959552`) | `0x00000` (`0`) | `354486` | `0x568B6` | `0x021738E6` | `0x021738E6` | yes | yes | `c822422e024e26f32431b7301753c5fa41b13860bb10043f5e8f4d1ce8cb5119` |
| 1 | `48` (`0x00030`) | `MOD` | `0x48080000` (`1208483840`) | `0x80000` (`524288`) | `96720` | `0x179D0` | `0x00ACFC34` | `0x00ACFC34` | yes | yes | `c704d1f01c10088c9b5430eaca075f090dcdee6d13055ccf28d7dad26b2be86c` |
| 2 | `64` (`0x00040`) | `PBK` | `0x48098000` (`1208582144`) | `0x98000` (`622592`) | `0` | `0x0` | `0x00000000` | `0x00000000` | yes | yes | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| 3 | `80` (`0x00050`) | `EXT` | `0x48098000` (`1208582144`) | `0x98000` (`622592`) | `0` | `0x0` | `0x00000000` | `0x00000000` | yes | yes | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |

`CPU` covers file offsets `0x00000..0x568B5`; `MOD` covers
`0x80000..0x979CF`, ending exactly at the file size `0x979D0`. `PBK` and `EXT`
are zero-length records at offset `0x98000` (`622592`), which is past the end
of the file (`621008` bytes). Because they claim zero bytes, the parser marks
their ranges valid and records
`zero_length_offset_beyond_eof: true`. Any non-empty section whose
`file_offset + size` exceeds the file length is reported with
`range_valid: false` and a `range_error`, is not checksum-validated, and is
refused for extraction rather than truncated.

## Checksum convention and results

The observed checksum rule is a byte sum (not CRC32):

- Sum all bytes of the section.
- If the section record's own 4-byte stored-checksum field lies inside the
  section range, exclude those 4 bytes from the sum.
- Compare the resulting sum to the stored u32 checksum.

For `CPU`, the stored checksum field is at image offsets `44..47` (`0x0002C`,
length `4`), inside the `CPU` range `0x00000..0x568B5`:

| Evidence | Value |
|---|---:|
| Raw byte sum of `CPU` bytes including checksum field | `0x02173A1D` |
| Sum of excluded checksum field bytes at `44..47` | `0x0137` |
| Observed `CPU` checksum (`0x02173A1D - 0x0137`) | `0x021738E6` |
| Stored `CPU` checksum | `0x021738E6` |
| Result | match |

For `MOD`, the record checksum field is outside the section range, so the full
byte sum is used:

| Evidence | Value |
|---|---:|
| Observed `MOD` byte sum | `0x00ACFC34` |
| Stored `MOD` checksum | `0x00ACFC34` |
| Result | match |

`PBK` and `EXT` are zero-length, so their byte sum is `0x00000000`, matching
their stored checksum `0x00000000`.

Parser output for the original image: `sections_in_bounds: true`,
`checksums_match: true`, `valid: true`, `errors: []`, and only the unknown
offset-0 field warning.

### Negative validation evidence (tests only, copies in temporary directories)

- Changing a `MOD` byte at file offset `0x80010` leaves `CPU` matching but
  makes `MOD`'s observed checksum differ from `0x00ACFC34`; the parser reports
  `valid: false` and an error identifying `MOD` as the checksum mismatch. The
  original firmware is never modified.
- Setting a section size to `0x100000` produces `range_valid: false` for that
  section, no observed checksum or SHA-256, and extraction is refused before
  creating the output directory.
- Replacing the magic or user flag causes rejection with a clear error and no
  section records; truncating the section table likewise raises an error.

## Build metadata

The build-date and build-time pointers are masked with `& 0xFFFFFF` to obtain
file offsets, then read as NUL-terminated printable ASCII within image bounds.

| Field | Header offset | Pointer | File offset | Length | Status | Value |
|---|---:|---:|---:|---:|---|---|
| Build date | `20` (`0x14`) | `0x4802CDF4` | `0x2CDF4` (`183796`) | `11` | `ok` | `Dec 16 2026` |
| Build time | `24` (`0x18`) | `0x4802CE00` | `0x2CE00` (`183808`) | `8` | `ok` | `14:18:02` |

`all_resolved: true` and `metadata_resolved: true` for the original image.

If a pointer resolves outside the image, lacks a NUL terminator within bounds,
is non-ASCII, or contains non-printable bytes, the parser reports that metadata
entry as `status: unknown`, `value: null`, with an `error` and a warning, and
continues parsing the rest of the image. Test evidence: changing the build-date
pointer to `0x48FFFFFF` yields date `unknown` with an out-of-bounds warning,
while time still resolves to `14:18:02`, all four section records still parse,
and section validation remains successful when the `CPU` checksum is adjusted
in the test copy.

## Safe extraction and digests

`tools/dc04u_firmware.py` extracts only selected in-bounds sections into a new,
absent directory (`--extract-dir DIR`, optionally repeatable `--section NAME`).
By default it selects non-empty sections (`CPU`, `MOD`); zero-length sections
can be selected explicitly.

Safety behavior:

- Refuses any existing output path using a lexical existence check before
  creating anything; existing files are left unchanged.
- Creates the output directory with `mkdir` and writes each file with exclusive
  create mode (`xb`); it never overwrites files.
- Refuses out-of-bounds sections and unsafe section names before creating the
  output directory; refuses duplicate `--section` requests and escapes
  control/non-ASCII section names in terminal output and error messages.
- Cleans up partially written files and removes the new output directory if an
  extraction I/O error occurs, and reports CLI read/extraction I/O failures as
  structured errors rather than tracebacks.
- Reads the input only; recomputes the source image SHA-256 after extraction and
  reports `unchanged: true`.
- Hashes section source bytes and re-reads each written file to hash the
  extracted bytes, reporting `source_sha256`, `extracted_sha256`, and
  `digests_match`.

Example extraction report (run to a fresh temporary directory; the directory is
not part of the repository):

| Section | Output file | Size | Source SHA-256 | Extracted SHA-256 | Digests match | Checksum match |
|---|---|---:|---|---|---|---|
| `CPU` | `00_CPU_48000000_0568b6.bin` | `354486` (`0x568B6`) | `c822422e024e26f32431b7301753c5fa41b13860bb10043f5e8f4d1ce8cb5119` | `c822422e024e26f32431b7301753c5fa41b13860bb10043f5e8f4d1ce8cb5119` | yes | yes |
| `MOD` | `01_MOD_48080000_0179d0.bin` | `96720` (`0x179D0`) | `c704d1f01c10088c9b5430eaca075f090dcdee6d13055ccf28d7dad26b2be86c` | `c704d1f01c10088c9b5430eaca075f090dcdee6d13055ccf28d7dad26b2be86c` | yes | yes |

Source image SHA-256 before extraction:
`fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`.

Source image SHA-256 after extraction:
`fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`
(`unchanged: true`).

`all_digests_match: true`.

## Verification commands

```text
python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin --json
python3 -m unittest discover -s tests -v
```

The CLI command exits `0` and emits valid JSON with the values above. The test
suite runs 16 tests covering valid parsing, malformed magic and user flag,
truncated section table, out-of-bounds sections, checksum mismatch, invalid
metadata pointers, safe extraction digests, selected zero-length extraction,
existing-output refusal, duplicate-section refusal, missing-file JSON errors,
partial-write cleanup, and escaped section-name display; all tests pass.
