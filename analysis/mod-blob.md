# DC04U v3.76 MOD Blob Analysis

## Scope and classification

| Item | Value |
|---|---|
| Source firmware | `DC04U_3.76_firmware/DC04U_V3.76.bin` (621008 bytes, SHA-256 `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed`) |
| Section | `MOD` (section record 1 at image offset `0x30`) |
| Image file offset | `0x80000` (`524288`) |
| Section size | `96720` bytes (`0x179D0`) |
| Load address | `0x48080000` (`1208483840`) |
| Extracted slice used for inspection | `/tmp/opencode/dc04u-sections/MOD_0x080000_0x0179d0.bin` (derived, outside repository) |
| MOD slice SHA-256 | `c704d1f01c10088c9b5430eaca075f090dcdee6d13055ccf28d7dad26b2be86c` |
| Stored section checksum | `0x00ACFC34` |
| Observed byte-sum checksum | `0x00ACFC34` (matches) |
| Current classification | **Unclassified data — not established as code or archive** |

This report is static-only. No original firmware or updater file was modified,
the updater was not executed, and no hardware was accessed. The MOD slice was
inspected read-only.

## Evidence tools and reproducibility

Prior REA evidence cited by this report:

- `ev_b890cbd4ebb9697278a1f065f22dedc56bfab019a765fa839557d433229b4d17` — architecture candidates on MOD.
- `ev_3eec35546827193f26a06cf261a9b03066349ba4590cb474acbb3884998c7daa` — byte entropy (4096-byte blocks).
- `ev_e70cd0ed1d66e3d207a02853638e1fc44352db5d67827a34621f85bc397cbd9c` — strings on MOD.
- `ev_f32637c4bc8064bd0172a138a8c6381fce3181a4ab05f80a63f90f820b593180` — Binwalk firmware-region inspection.

Local checks were run against the extracted MOD slice (which matches the
firmware's `0x80000..0x979CF` bytes). Tool versions observed: Binwalk `3.1.0`,
Python `3.13.18`, GNU `strings` and `sha256sum` from the host environment.

To reproduce the MOD slice in a fresh temporary directory:

```sh
python3 tools/dc04u_firmware.py DC04U_3.76_firmware/DC04U_V3.76.bin \
  --extract-dir /tmp/dc04u-mod-fresh --section MOD
```

Derived filename in that directory is `01_MOD_48080000_0179d0.bin`. The
already-derived copy at `/tmp/opencode/dc04u-sections/MOD_0x080000_0x0179d0.bin`
has the same SHA-256 and byte sum.

## Observed facts

### 1. Section identity and integrity

```text
$ sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin /tmp/opencode/dc04u-sections/MOD_0x080000_0x0179d0.bin
fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed  DC04U_3.76_firmware/DC04U_V3.76.bin
c704d1f01c10088c9b5430eaca075f090dcdee6d13055ccf28d7dad26b2be86c  /tmp/opencode/dc04u-sections/MOD_0x080000_0x0179d0.bin
```

The MOD bytes extracted directly from the original firmware at offset `0x80000`
length `0x179D0` have SHA-256
`c704d1f01c10088c9b5430eaca075f090dcdee6d13055ccf28d7dad26b2be86c`, byte sum
`0xacfc34`, matching the `MOD` section record's stored checksum `0x00ACFC34`.
This confirms the inspected slice is the integrity-checked `MOD` payload.

### 2. Leading bytes and observed structure

The first 16 bytes of the MOD slice are:

```text
00000000e00000005600000038020000
```

As little-endian 32-bit values, the first 16 `u32` values (the first 64 bytes) are:

```text
0x00000000 0x000000e0 0x00000056 0x00000238 0x00000120 0x000006b8 0x00000e07 0x00000001
0x00003ed4 0x00000017 0x00003f30 0x00000060 0x000040b0 0x00000900 0x00000002 0x000064b0
```

A regular 28-byte structure is directly observable from relative offset `0x00`
through `0xC3`: seven records of seven little-endian `u32` values starting at
offsets `0x00`, `0x1C`, `0x38`, `0x54`, `0x70`, `0x8C`, `0xA8`, followed by
`0xFFFFFFFF` at `0xC4`, then `20251212` at `0xC8` (`200`), then 16 bytes
`f4d6b7298fd645a49c8bd85d9a13b9da` at `0xD0..0xDF`.

| Record | Relative offset | Observed seven `u32` values (hex) |
|---:|---:|---|
| 0 | `0x00` | `0`, `0xe0`, `0x56`, `0x238`, `0x120`, `0x6b8`, `0xe07` |
| 1 | `0x1c` | `1`, `0x3ed4`, `0x17`, `0x3f30`, `0x60`, `0x40b0`, `0x900` |
| 2 | `0x38` | `2`, `0x64b0`, `0x17`, `0x650c`, `0x48`, `0x662c`, `0x510` |
| 3 | `0x54` | `3`, `0x7a6c`, `0xe`, `0x7aa4`, `0xc0`, `0x7da4`, `0x2520` |
| 4 | `0x70` | `4`, `0x11224`, `0xe`, `0x1125c`, `0x30`, `0x1131c`, `0x510` |
| 5 | `0x8c` | `5`, `0x1275c`, `0xe`, `0x12794`, `0x40`, `0x12894`, `0x900` |
| 6 | `0xa8` | `6`, `0x14c94`, `0x17`, `0x14cf0`, `0x40`, `0x14df0`, `0xaf8` |

These values are recorded as observed bytes only; their field meanings are not
established. The first `u32` after the record's index-like value is
monotonically increasing (`0xe0`, `0x3ed4`, `0x64b0`, `0x7a6c`, `0x11224`,
`0x1275c`, `0x14c94`) and lies inside the MOD slice; this is an observation, not
a format claim.

### 3. Entropy

Prior REA `inspect_byte_entropy` with 4096-byte blocks
(`ev_3eec35546827193f26a06cf261a9b03066349ba4590cb474acbb3884998c7daa`)
reported:

- Whole-file entropy: `7.1692` bits/byte.
- High-entropy runs (relative offset, length): `(32768, 20480)`, `(57344, 12288)`, `(86016, 8192)`.

Local reproduction computes Shannon entropy over byte frequencies, 4096-byte
blocks across the 96720-byte slice (24 blocks, last block 2544 bytes):

```python
import math
from collections import Counter

def H(b):
    if not b:
        return 0.0
    n = len(b)
    return -sum((c / n) * math.log2(c / n) for c in Counter(b).values())

d = open('/tmp/opencode/dc04u-sections/MOD_0x080000_0x0179d0.bin', 'rb').read()
print(f'{H(d):.4f}')
```

Observed result:

```text
7.1692
```

Retaining 4096-byte blocks with entropy `>= 7.2` bits/byte (adjacent blocks
merged) reproduces the same runs:

| Run | Relative offset range | Length | Image offset range |
|---:|---|---:|---|
| 1 | `32768..53247` (`0x8000..0xCFFF`) | `20480` (`0x5000`) | `0x88000..0x8CFFF` |
| 2 | `57344..69631` (`0xE000..0x10FFF`) | `12288` (`0x3000`) | `0x8E000..0x90FFF` |
| 3 | `86016..94207` (`0x15000..0x16FFF`) | `8192` (`0x2000`) | `0x95000..0x96FFF` |

Block summary: minimum `6.1013`, maximum `7.4030`, mean `7.0693` bits/byte.
Boundary block values show the threshold behavior: blocks at `28672` =
`6.8692`, `32768` = `7.3769`, `49152` = `7.2424`, `53248` = `7.1957`,
`57344` = `7.2621`, `65536` = `7.4030`, `69632` = `6.9860`, `81920` =
`6.6748`, `86016` = `7.3468`, `90112` = `7.3116`, `94208` = `6.6877`.

High entropy is consistent with compressed, encrypted, packed, or otherwise
non-code data; it does **not** by itself identify a format.

### 4. Binwalk region scan

Prior REA Binwalk 3.1.0 region inspection
(`ev_f32637c4bc8064bd0172a138a8c6381fce3181a4ab05f80a63f90f820b593180`)
recognized zero regions. Local Binwalk 3.1.0 reproduces zero recognized regions
and an empty `file_map`:

```text
$ binwalk /tmp/opencode/dc04u-sections/MOD_0x080000_0x0179d0.bin
Analyzed 1 file for 85 file signatures (187 magic patterns) in 3.0 milliseconds
```

```text
$ binwalk -l /tmp/opencode/mod-binwalk.json /tmp/opencode/dc04u-sections/MOD_0x080000_0x0179d0.bin
Analyzed 1 file for 85 file signatures (187 magic patterns) in 3.0 milliseconds
```

The JSON log contained `"file_map": []` and `"extractions": {}` — no
recognized archive, filesystem, compressed stream, or executable region. No
extraction was performed.

### 5. Strings

REA strings (`ev_e70cd0ed1d66e3d207a02853638e1fc44352db5d67827a34621f85bc397cbd9c`)
reported exactly one printed string:

- `20251212` at relative offset `200` (`0xC8`), which is image offset
  `0x800C8` (`524488`).

Local `strings` confirms `20251212` at decimal offset `200`. Its minimum-length
sensitivity is noted for reproducibility:

```text
$ strings -a -n 6 -t d /tmp/opencode/dc04u-sections/MOD_0x080000_0x0179d0.bin
    200 20251212
```

At GNU `strings`' default minimum length of 4, additional short accidental
printable runs appear (for example `SS\`&` at 3630 and `@-P#D` at 7978); none
are words, paths, or identifiers. At minimum length 6 or greater, `20251212`
is the only string in the slice.

Byte context around the string (relative offsets `0xC0..0xE0`):

```text
000000c0: f80a 0000 ffff ffff 3230 3235 3132 3132  ........20251212
000000d0: f4d6 b729 8fd6 45a4 9c8b d85d 9a13 b9da  ...)E....]......
```

`20251212` is an observed eight-byte ASCII string. It looks date-like, but its
meaning (for example build date, batch marker, or configuration token) is
**unknown** and is not proven by its presence.

### 6. Architecture-candidate and executable-header checks

Prior REA architecture-candidate analysis
(`ev_b890cbd4ebb9697278a1f065f22dedc56bfab019a765fa839557d433229b4d17`)
reported:

- Architecture status: `unknown`.
- No architecture candidates.
- No ELF, uImage, Cortex-M, or ESP headers found.
- Instruction-signature census failed its threshold (top candidate `riscv-le`
  with 11 hits).

Local magic scan over the full MOD slice confirms absence of common executable,
archive, filesystem, and compression headers:

| Signature checked | First relative offset |
|---|---|
| ELF (`7f 45 4c 46`) | not found |
| uImage (`27 05 19 56`) | not found |
| gzip (`1f 8b 08`) | not found |
| ZIP (`50 4b 03 04`) | not found |
| XZ (`fd 37 7a 58 5a 00`) | not found |
| bzip2 (`42 5a 68`) | not found |
| LZMA (`5d 00 00 00`) | not found |
| Zstandard (`28 b5 2f fd`) | not found |
| 7z (`37 7a bc af 27 1c`) | not found |
| RAR (`52 61 72 21 1a 07`) | not found |
| DTB (`d0 0d fe ed`) | not found |
| tar (`ustar`) | not found |

The failed 11-hit `riscv-le` result is below threshold and is not coherent
disassembly evidence; it does not qualify MOD as code.

## Inferred hypotheses (not established)

- The regular seven-record, 28-byte structure at `0x00..0xC3` and the
  monotonically increasing in-range values may indicate an index or table
  referencing regions inside MOD. This is a hypothesis awaiting static parsing.
- The 16 bytes at `0xD0..0xDF` immediately after `20251212` may be a digest,
  identifier, or opaque metadata field. No hash type or purpose is established.
- The three high-entropy runs may hold compressed, encrypted, or packed data,
  but no format or key is known, and no decryption is attempted.
- The string `20251212` may be a date-like token, but no format or runtime
  meaning is established.

None of these hypotheses changes the classification: MOD remains unclassified
data without executable or archive format evidence.

## Unknowns and open questions

- What container format, if any, does MOD use?
- What are the semantics of the seven 28-byte records and their fields?
- What do the values `0x00..0xC3` index or describe, and do the referenced
  in-range offsets (`0xe0`, `0x3ed4`, `0x64b0`, `0x7a6c`, `0x11224`, `0x1275c`,
  `0x14c94`) begin structured records?
- What is the meaning of `20251212`, and what are the 16 bytes at `0xD0..0xDF`?
- Are the high-entropy runs compressed, encrypted, or ordinary binary tables?
- Does the CPU section or updater reference the MOD load range
  `0x48080000..0x480979CF` or its `0x80000` image offset, and if so what
  consumption path is implied statically?
- Is there any valid executable encoding hidden inside MOD that the signature
  census missed?

## Concrete next static probes

1. **Parse the leading table.** Decode the seven 7-word records at `0x00..0xC3`
   as candidate offsets/sizes and test whether boundaries align with observed
   changes in byte statistics. Examine bytes at `0xE0`, `0x3ED4`, `0x64B0`,
   `0x7A6C`, `0x11224`, `0x1275C`, and `0x14C94`. Do not assume field order
   without confirming offsets and bounds.
2. **Inspect the `0xD0..0xDF` block and surrounding bytes.** Compare the 16 bytes
   against first 16 bytes of standard hashes only if a candidate referenced
   region is identified; record negative results as unknowns, not proof.
3. **Deeper entropy and byte views.** Compute sliding-window entropy (for
   example 256-byte and 1024-byte windows), byte-value histograms, chi-square,
   autocorrelation, and repetition metrics inside and outside the three
   high-entropy runs. Test for other common compression headers (raw DEFLATE,
   LZ4, LZO, Snappy, Brotli) and check alignment/record periodicity.
4. **Stricter instruction-census probes.** Run instruction-signature and
   disassembly checks at every byte alignment for RISC-V 32-bit and compressed
   16-bit, plus other plausible embedded ISAs, and require coherent instruction
   sequences/branch targets before any code classification. Re-run architecture
   candidate checks when tooling or thresholds change.
5. **Cross-reference firmware and updater statically.** Search the CPU section
   and updater static artifacts for the MOD load range `0x48080000..0x480979CF`,
   image offset `0x80000`, and the `MOD` label. This requires static string/byte
   searches only; do not execute the updater, flash hardware, or access a
   device.
6. **Compare across versions or vendor documentation.** If another authorized
   firmware sample or vendor/SDK/container documentation becomes available,
   diff the leading 7-record table, `20251212` position, and the `0xD0..0xDF`
   bytes across versions, and search documentation for the observed record
   layout.
7. **Re-evaluate classification rule.** If valid executable headers or
   coherent qualifying code signatures appear in MOD, update the classification
   and record the new evidence rather than retaining the data classification.

## Evidence ledger

| Claim | Classification | Supporting evidence |
|---|---|---|
| MOD is at image offset `0x80000`, size `0x179D0`, load `0x48080000`, SHA-256 `c704d1...be86c`, checksum `0x00ACFC34` matches | Observed | `tools/dc04u_firmware.py` output; `analysis/firmware-image.md`; local `sha256sum` and `sum(d) & 0xffffffff` |
| Leading bytes are `00000000e00000005600000038020000` | Observed | Local `xxd -l 32` of MOD slice |
| Seven 7-word `u32` records at `0x00..0xC3`, sentinel `0xffffffff` at `0xC4`, `20251212` at `0xC8`, 16 bytes at `0xD0..0xDF` | Observed | Local `struct.unpack_from('<7I', ...)` and `xxd` of slice |
| Whole-file entropy `7.1692` bits/byte; high-entropy runs `(32768,20480)`, `(57344,12288)`, `(86016,8192)` | Observed | `ev_3eec35...c7daa`; local 4096-byte Shannon entropy script |
| Binwalk 3.1.0 recognizes zero regions | Observed | `ev_f32637...3180`; local `binwalk` output with empty `file_map` |
| Sole REA printed string is `20251212` at relative offset 200 (`0xC8`) | Observed | `ev_e70cd0...cbd9c`; local `strings -a -n 6 -t d` |
| Architecture status unknown; no candidates; no ELF/uImage/Cortex-M/ESP headers; top instruction census `riscv-le` 11 hits below threshold | Observed | `ev_b890cb...4d17`; local magic scan |
| Table semantics, `20251212` meaning, entropy cause, API/consumption path | Unknown | No static evidence yet; probes listed above |
| MOD is code or an archive | Rejected / unestablished | No executable/archive headers, zero Binwalk regions, below-threshold instruction census |

## Verification summary

| Check | Result |
|---|---|
| Slice size equals `0x179D0` (`96720`) | pass |
| Slice SHA-256 equals section record extraction | pass (`c704d1f01c10088c9b5430eaca075f090dcdee6d13055ccf28d7dad26b2be86c`) |
| Byte-sum checksum equals `0x00ACFC34` | pass |
| File entropy matches `7.1692` and high-entropy runs match prior REA evidence | pass |
| Binwalk recognized regions = 0 | pass |
| REA sole printed string at offset 200 = `20251212` (local `strings -n 6`) | pass |
| Common executable/archive magic headers absent | pass |
| Original firmware SHA-256 unchanged | `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |

**Final classification:** MOD is unclassified data. It is not established as
code, an archive, or a known container format until qualifying executable or
format evidence appears.
