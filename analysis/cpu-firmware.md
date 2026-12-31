# DC04U v3.76 CPU Firmware Analysis

## Scope and source

This report covers only the CPU section of the released DC04U v3.76 image. All
work was static/offline: originals were read only, the Windows updater was not
executed, and no hardware was accessed.

| Item | Value |
|---|---|
| Firmware image | `DC04U_3.76_firmware/DC04U_V3.76.bin` |
| Image size / SHA-256 | `621008` bytes (`0x979D0`) / `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |
| CPU section | `CPU`, file offset `0x000000`, size `354486` (`0x568B6`), load address `0x48000000` |
| CPU section SHA-256 | `c822422e024e26f32431b7301753c5fa41b13860bb10043f5e8f4d1ce8cb5119` |
| Derived CPU copy inspected | `/tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin` (SHA-256 matches the section above) |
| Address mapping | virtual address = `0x48000000 +` file offset (section starts at file offset 0, so CPU-section offsets equal firmware-file offsets for this range) |

Because the CPU section begins at image offset 0, every offset below is both a
CPU-section offset and an image-file offset unless stated otherwise.

## 1. Architecture, entry, and code/data layout

### 1.1 Architecture

The CPU section is **RISC-V 32-bit little-endian with compressed (16-bit)
instructions** in the header-designated code window. This is supported by direct
disassembly of the released bytes and by the REA architecture-candidate scan:

- Direct `objdump -D -b binary -m riscv:rv32` decoding of file offset `0x1000`
  (virtual `0x48001000`) yields coherent RV32 little-endian instructions,
  including compressed instructions (`auipc`/`addi`/`mv`, 16-bit loads/stores)
  and explicit CSR and floating-point CSR operations (`mcause`, `mstatus`,
  `mtvec`, `fscsr`). Exact representative lines:

  ```text
  48001000: 200052b7  lui    t0,0x20005
  48001004: 0102a303  lw     t1,16(t0) # 0x20005010
  48001008: 0142a383  lw     t2,20(t0)
  4800100c: 007362b3  or     t0,t1,t2
  48001010: 00028863  beqz   t0,0x48001020
  48001014: 342022f3  csrr   t0,mcause
  48001018: 00028463  beqz   t0,0x48001020
  4800101c: 0500006f  j      0x4800106c
  48001020: b8100197  auipc  gp,0xb8100
  48001024: c0818193  addi   gp,gp,-1016 # 0x100c28
  48001028: b813f297  auipc  t0,0xb813f
  4800102c: fd828293  addi   t0,t0,-40 # 0x140000
  48001030: 8116      mv     sp,t0
  ...
  4800104c: 3002a2f3  csrrs  t0,mstatus,t0
  48001050: 00301073  fscsr  zero
  48001066: 30529073  csrw   mtvec,t0
  ```

  (Source: file offsets `0x1000..0x106b`; GNU objdump 2.47.0, command in
  Verification below.)

- REA firmware architecture candidate evidence:
  - `ev_0d927bbafdc6741a26d2788dc752e1d2fbf3f0ac8187cbef7c61a67953749f19`
    (CPU section, SHA-256 `c822422e...`): top profile `riscv-le (2097 hits)`
    across 3 signature families, `6.058 hits/KiB`; candidate confidence
    `inferred`; no ELF/uImage/ESP/cortex-M header detected.
  - `ev_4459d6211032d36f912b396fc203a4c4fa3f9e51ecf9a18bf10bbc9bdf8090bb`
    (code-region slice `0x1000..0x1a000`, SHA-256
    `222254263ea9d1838ed8de8844e7e16a5c317cbabc13403ee8ac696687a22ce6`):
    `riscv-le (1235 hits)`, `12.35 hits/KiB`.
  - `ev_70ff8675b9439097211daef5a1b9e8e8acec459746b8ce6df70a0c3987664b52`
    (after-code slice `0x1a000..0x568b6`, SHA-256
    `63159006bdfb5bccaa65252bcf08c5c1a7803e22987630ca686860424dc1e031`):
    `riscv-le (861 hits)`, `3.555 hits/KiB`.

The direct disassembly is observed evidence; the architecture label is the
supported conclusion from decoding plus the candidate scan.

### 1.2 Entry chain and `0x48001000`

Disassembly at the section load address shows a short boot/preamble path before
the header-designated code address:

```text
48000000: 0a40006f  j     0x480000a4
...
480000a4: 480002b7  lui   t0,0x48000
480000a8: 0b028293  addi  t0,t0,176 # 0x480000b0
480000ac: 00028067  jr    t0
480000b0: b8140297  auipc t0,0xb8140
480000b4: f5028293  addi  t0,t0,-176 # 0x140000
480000b8: 8116      mv    sp,t0
480000ba: 375d      addiw a4,a4,-9
480000bc: 745000ef  jal   0x48001000
480000c0: 0001      nop
```

Observed: file offset `0x0` decodes as `j 0x480000a4`; the path at
`0x480000a4..0x480000bc` moves `0x480000b0` into `t0`, sets `sp=0x140000`, and
executes `jal 0x48001000`. The container header at offset 8 names
`0x48001000` as the code-region address. Thus `0x48001000` is the observed call
target of the load-address preamble and the start of the header-named code
window. Calling it the hardware reset vector is an inference from this static
control flow, not a runtime observation. (Offsets `0x0..0xc0`.)

### 1.3 Region map

| Region | File offset range | Virtual range | Size | Observed content |
|---|---|---|---:|---|
| Container header and section table | `0x0000..0x005F` | `0x48000000..0x4800005F` | `96` (`0x60`) | `SPV@` header, build pointers, four 16-byte section records; offset 0 also decodes as the `j` above |
| Startup/preamble code + zero fill | `0x0060..0x0FFF` | `0x48000060..0x48000FFF` | `4000` (`0xFA0`) | Code stub at `0x0060..0x00C0`; remaining bytes through `0x0FFF` are zero fill (highest nonzero byte in `0x0000..0x0FFF` is at `0x00C0`) |
| Header-designated code/encryption window | `0x1000..0x19FFF` | `0x48001000..0x48019FFF` | `102400` (`0x19000`) | Plaintext, coherent RV32LE+C code; starts at `0x48001000` |
| Post-window data/code/string area | `0x1A000..0x568B5` | `0x4801A000..0x480568B5` | `247990` (`0x3C8B6`) | Starts with dense binary/fixed-width tables (`0x1A000` begins `ff ff ff ff 00 fb ad f1 ...`); UTF-16LE config strings at `0x20F5A..` and identity strings at `0x5409E..`; also contains additional RISC-V-looking code near the end (e.g. `0x480568A8..0x480568B4` is an MMIO read-modify-write sequence ending in `ret`) |
| End of CPU section | `0x568B6` | `0x480568B6` | — | Exclusive end; section size `0x568B6` |

The header code-window boundary is `0x1000..0x1A000` (end exclusive). Note that
executable evidence is **not** confined to that window: the preamble at
`0x0060..0x00C0` and the code near `0x0568A8` both decode coherently. The
after-window slice also produced a REA MMIO summary,
`ev_914c93ea54c915cd9f1cb8eab6c6d164df71bbb977a1ea4207289b54eed2607e`
(parent `ev_c7c2f4f044223b0fc3aae8fa377175880d72046ac73ddaaf5d5030c3d1db6f46`),
recording `architecture: riscv32`, base `0x4801a000`, `91923` decoded
instructions, `1863` candidate accesses, and `34` MMIO accesses. Its stated
limitations are linear (non-control-flow) disassembly and no vendor SVD profile.

## 2. Observed configuration strings

Strings were located by exact UTF-16LE byte search over the CPU section. All
listed offsets are observed literal start offsets. Some literals recur or are
substrings of longer sentences (for example `Settings` also occurs at `0x21842`
and `0x21958`). Group names below are presentation groupings only; **the runtime
meaning, callers, and actual UI rendering of every string are unknown** because
no execution trace or caller mapping was made.

| Apparent group | Observed string | Encoding | Observed offset(s) |
|---|---|---|---|
| Settings/navigation | `Settings` | UTF-16LE | `0x21008` (standalone); also substrings at `0x21842`, `0x21958` |
| Settings/navigation | `Filter` | UTF-16LE | `0x21026` |
| Settings/navigation | `Gain` | UTF-16LE | `0x21048`, `0x21058` |
| Settings/navigation | `Balance` | UTF-16LE | `0x21062` |
| Settings/navigation | `Coax` / `COAX` | UTF-16LE | `0x21082` / `0x20FEA`, `0x20FF4`, `0x20FFE` |
| Settings/navigation | `Rotation` | UTF-16LE | `0x210A0` |
| Settings/navigation | `Volume` | UTF-16LE | `0x210BE` (also substring of `Master Volume` at `0x219FC`) |
| Settings/navigation | `Backlight` | UTF-16LE | `0x210D8` |
| Settings/navigation | `Color` | UTF-16LE | `0x21100` |
| Settings/navigation | `Language` | UTF-16LE | `0x2111A` |
| Settings/navigation | `Version` | UTF-16LE | `0x21138` (also substring of `UAC Version` at `0x21620`) |
| Filter options | `Fast` | UTF-16LE | `0x20F5A`, `0x20F64`, `0x20F6E` |
| Filter options | `Slow` | UTF-16LE | `0x20F78`, `0x20F82`, `0x20F8C` |
| Filter options | `LL/F` | UTF-16LE | `0x20F96`, `0x20FA0`, `0x20FAA` |
| Filter options | `LL/S` | UTF-16LE | `0x20FB4`, `0x20FBE`, `0x20FC8` |
| Filter options | `Fast Roll-off` | UTF-16LE | `0x2115A`, `0x21180`, `0x211E4`, `0x21216` |
| Filter options | `Slow Roll-off` | UTF-16LE | `0x2119C`, `0x211C2`, `0x21238`, `0x2126A` |
| Filter options | `LL Fast Roll-off` | UTF-16LE | `0x211DE`, `0x21210` |
| Filter options | `LL Slow Roll-off` | UTF-16LE | `0x21232`, `0x21264` |
| Filter options | `Always`, `SC On` | UTF-16LE | `0x212C6`, `0x212E4` |
| Audio/USB/amp | `AMP Voltage` | UTF-16LE | `0x215EA` |
| Audio/USB/amp | `UAC Version` / `UAC1` | UTF-16LE | `0x21618` / `0x21650`, `0x2165A`, `0x21664` |
| Audio/USB/amp | `UAC2 HiFi` | UTF-16LE | `0x2166E`, `0x21682`, `0x21696` |
| Audio/USB/amp | `DAC Analog PS` | UTF-16LE | `0x216AA` |
| Audio/USB/amp | `Class AB` | UTF-16LE | `0x216F0`, `0x21702`, `0x21714` |
| Audio/USB/amp | `Class H` | UTF-16LE | `0x21726`, `0x21736`, `0x21746` |
| UI/features | `Theme`, `Motion`, `Static`, `Optimized` | UTF-16LE | `0x2176E`, `0x21788`, `0x217A8`, `0x217DE` |
| UI/features | `ADD Functions` / `None` | UTF-16LE | `0x21800` / `0x21830` |
| Messages | `Settings have been updated, please reconnect.` | UTF-16LE | `0x21842` |
| Messages | `Brightness` | UTF-16LE | `0x218FC` |
| Messages | `Saving` | UTF-16LE | `0x219C8` |
| Messages | `Master Volume` | UTF-16LE | `0x219EE` |
| USB modes | `UAC2 7.1` | UTF-16LE | `0x21920`, `0x21934`, `0x21946` |
| Messages | `Settings updated. Save changes?` | UTF-16LE | `0x21958` |
| Other UI options | `English`; `Medium`; `High` | UTF-16LE | `0x21364`; `0x21396`, `0x213A8`; `0x213B6`, `0x213C4` |
| Device identity | `DC04U 7.1`, `DC04U HiFi`, `DC04U`, `iBasso` | UTF-16LE | `0x5409E`, `0x540E2`, `0x54126`, `0x5416A` |
| Build metadata | `Dec 16 2026`, `14:18:02` (ASCII) | ASCII | `0x2CDF4`, `0x2CE00` (resolved by parser) |

Other observed ASCII labels in the post-window region include `DOP64`,
`DOP128`, `DOP256`, `DSD64`, `DSD128`, `DSD256`, `DSD512`, and sample-rate
labels `44100` through `768000` around `0x1A6BC..0x1A748`. Their runtime use is
also unknown.

## 3. Plaintext status, encryption metadata, and updater encryption tool

### 3.1 Released code region is plaintext

Observed container-header metadata:

| Image offset | Field (as reported by parser) | Value | Implied file range |
|---:|---|---:|---|
| `8` (`0x08`) | `code_region_address` (encryption address metadata) | `0x48001000` | file offset `0x1000` |
| `16` (`0x10`) | `code_region_size` (encryption size metadata) | `0x19000` (`102400`) | file range `0x1000..0x1A000` (end exclusive) |

The bytes in that exact range are plaintext, coherent RISC-V code:
`objdump` disassembles them directly without any key or decryption step, and
REA found the matching slice as `riscv-le (1235 hits)`
(`ev_4459d621...`; slice SHA-256
`222254263ea9d1838ed8de8844e7e16a5c317cbabc13403ee8ac696687a22ce6`).
The derived file named `CPU_encrypted_0x001000_0x019000.bin` is byte-for-byte
identical to CPU bytes `0x1000..0x19FFF` (same SHA-256); the prior filename is a
label from the extraction workflow, not evidence of ciphertext.

Therefore, for this released image, the code region is **plaintext RISC-V** and
no key is needed to analyze it. No key was needed, recovered, or inferred during
this analysis. The metadata's meaning is recorded as unknown beyond its observed
values: the first supported interpretation is that it identifies the
address/size slice used by the updater's separate encryption tool (below), not
that the released slice is encrypted. Other meanings remain open.

### 3.2 Updater encryption tool (separate, static-only)

Static inspection of the extracted managed updater assembly
`/tmp/opencode/odt-updater/odt_usb_earphone.exe`
(SHA-256 `f690cae151e6bdf074367c92fe47cb5da1b93a205b1bc1b605eecda0d88dd6df`) shows
a separate SDK encryption UI/method. It was inspected from metadata/IL only; the
updater was never executed. REA managed-member evidence:
`ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9`
(`inspect_managed_members`), with the assembly also referenced by
`ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db`.

Observed static elements:

- UI type `spv40_odt.encrypt_form`, fields `language_flag`, `components`,
  `label1`, `label2`, `txb_input_file`, `txb_seed`, `btn_load_bin`,
  `btn_encrypt`, `btn_cancel`; methods `.ctor`, `do_encrypt`, `encrypt_form_Load`,
  `btn_load_bin_Click`, `btn_encrypt_Click` (plus designer-generated members).
- UI literal strings in the extracted executable (UTF-16LE): `SDK Encryption`
  at `0x11FE8`, `CipherKey(HEX)` at `0x12018`, `Load File` at `0x12046`,
  `Select APP File` at `0x1208A`/`0x120E2`, `Need A Valid CipherKey(Hex)！` at
  `0x1218E`, `Invalid Encrypted Bin Size！` at `0x12336`.
- Key supply: the user enters a hex key in the `CipherKey(HEX)` text box
  (`txb_seed`). `btn_encrypt_Click` checks that the input path is nonempty and
  exists, rejects an empty `txb_seed`, and calls `int.TryParse` on the seed text
  with `NumberStyles` value `515` (`0x203`, which includes `AllowHexSpecifier`)
  before passing the parsed 32-bit value to `do_encrypt`. No fixed/embedded key
  was observed in this method; the key is user-supplied. The UI and method
  therefore describe an updater-side encryption path, separate from the
  released plaintext image.
- `btn_encrypt_Click` reads the input `.bin` header, checks `SPV@`
  (`0x40565053` at header offset 4) and the `AMAO` prefix (`0x4F414D00` after
  masking header offset 12's high 24 bits), reads the slice offset from header
  offset 8 masked with `0xFFFFFF` and slice size from header offset 16, rejects a
  size not divisible by 32 (`Invalid Encrypted Bin Size！`), copies that slice,
  calls `do_encrypt` on it with the parsed key, copies the result back, and
  writes a chosen output `.bin`. This directly matches the CPU header's
  `0x48001000`/`0x19000` metadata fields as an address/size pair.
- `do_encrypt(byte[]& data, int key)` (IL size 340 bytes, return `int`) rejects
  buffers whose length is not a multiple of 32 and processes each 32-byte block
  independently. It transposes the 32 input bytes into eight 32-bit bit-planes,
  applies chained XOR with the key (`out[0] = plane[0] ^ key`,
  `out[k] = plane[k] ^ out[k - 1]`), and serializes the eight resulting words
  with `BitConverter.GetBytes` back into the output array. A specific cipher
  name is not asserted here; the exact algorithm identity and any cryptographic
  strength claim remain unknown.

## 4. Evidence ledger

### Observed facts

| Finding | Evidence |
|---|---|
| CPU section is `354486` bytes (`0x568B6`), file offset 0, load address `0x48000000`, SHA-256 `c822422e...cb5119`; checksum valid | `python3 tools/dc04u_firmware.py ... --json` / `analysis/firmware-image.md`; `sha256sum` |
| Header offset 8 = `0x48001000`, offset 16 = `0x19000`, offset 0 = `0x0A40006F`, flags `SPV@`/`AMAO` | firmware bytes `0x00..0x1F`; parser output |
| Code-window bytes `0x1000..0x19FFF` decode as coherent RV32LE+C instructions with CSR operations and stack/gp setup | `objdump` command below; lines `0x48001000..0x4800106b` |
| Startup path at `0x48000000` jumps to `0x480000a4`, sets `sp=0x140000`, and executes `jal 0x48001000` | `objdump` at `0x48000000..0x480000c0` |
| REA candidate scans: CPU `riscv-le` 2097 hits; code slice 1235 hits; after slice 861 hits | `ev_0d927bbafdc6741a26d2788dc752e1d2fbf3f0ac8187cbef7c61a67953749f19`, `ev_4459d6211032d36f912b396fc203a4c4fa3f9e51ecf9a18bf10bbc9bdf8090bb`, `ev_70ff8675b9439097211daef5a1b9e8e8acec459746b8ce6df70a0c3987664b52` |
| After-window slice has `riscv32` MMIO summary: base `0x4801a000`, 91923 decoded instructions, 34 MMIO accesses | `ev_914c93ea54c915cd9f1cb8eab6c6d164df71bbb977a1ea4207289b54eed2607e` |
| Required config labels occur at exact UTF-16LE offsets (`Settings` `0x21008`, `Filter` `0x21026`, `Backlight` `0x210D8`, `UAC2 HiFi` `0x2166E`, message `0x21842`, etc.) | UTF-16LE search of CPU bytes; table in Section 2 |
| Released code slice is identical plaintext to `CPU_encrypted_...` (`222254...`); direct disassembly succeeds without key | `sha256sum`; `objdump`; `ev_4459d621...` |
| Updater managed assembly statically contains `encrypt_form`, `do_encrypt`, `txb_seed`, `CipherKey(HEX)`, and logs a 32-byte block transform with a parsed hex key | `ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9`; `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db`; exe SHA-256 `f690cae1...` |
| Original image and updater files were not modified during this analysis | original hashes `fc8914cb...`, `13fdb9cf...` |

### Inferences

| Inference | Basis / confidence |
|---|---|
| CPU architecture is RISC-V 32-bit little-endian with compressed instructions (high confidence) | Direct RV32 decoding plus three independent REA `riscv-le` profile matches (README-style metadata alone was not used) |
| The load-base preamble is the boot/reset path that invokes the code entry at `0x48001000` | Control-flow reading of the observed `j`/`lui`/`auipc`/`jal` sequence; hardware reset behavior itself is not observed |
| Executable code exists outside the header metadata window (`0x0060..0x00C0`, near `0x568A8`) | Coherent direct disassembly and REA `riscv32` evidence; metadata boundary is therefore not a strict code-vs-data boundary |
| Header offset 8/16 metadata is the address/size pair used by the updater `encrypt_form` slice operation | Static correspondence between updater header parsing (`0xFFFFFF` mask, size check) and header values; actual vendor intent remains unknown |
| Updater `do_encrypt` is a custom 32-byte-block XOR/chained transform keyed by the user hex field | IL instruction sequence (shifts, XOR, chained words, `BitConverter`); exact cipher name not established |

### Unknowns / open questions

| Unknown | Next probe |
|---|---|
| Actual meaning/authority of header offset 0 `0x0A40006F` (also decodes as `j 0x480000a4`) | Preserve parser field as unknown; if source/tooling appears, compare with a RISC-V image whose entry vector is documented |
| Runtime meaning, display context, and callers of every observed string | Cross-reference string addresses in a full disassembly/decompiler and map references to functions; requires static call-graph work, not runtime execution |
| Full function boundaries and hardware register semantics in the code window and after-window code | Produce a full annotated RISC-V disassembly, map MMIO addresses (`0x2000xxxx`, `0x10624000`, `0x10200000`, `0x10002000`) to a SoC datasheet, and verify with a future static analysis pass |
| Whether header metadata is a requirement for encrypted vendor firmware in other images or only an updater tool field | Compare other DC04U firmware versions/updater releases statically; only classify a region as encrypted if it fails coherent decoding |
| Exact identity/strength of `do_encrypt` and whether the updater's key is only a UI-supplied seed | Continue static IL/algorithm review and compare the transform against known block ciphers; do not execute the updater or access hardware |
| Hardware reset vector and runtime behavior of `0x48001000` | Requires hardware documentation or a separately approved runtime/hardware investigation; not claimed from static evidence |

## Verification commands and results

All commands were run read-only against the originals and derived copies.

```text
$ sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin \
    DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe \
    /tmp/opencode/odt-updater/odt_usb_earphone.exe \
    /tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin
fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed  DC04U_3.76_firmware/DC04U_V3.76.bin
13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c  DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe
f690cae151e6bdf074367c92fe47cb5da1b93a205b1bc1b605eecda0d88dd6df  /tmp/opencode/odt-updater/odt_usb_earphone.exe
c822422e024e26f32431b7301753c5fa41b13860bb10043f5e8f4d1ce8cb5119  /tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin
```

```text
$ python3 - <<'PY'
import hashlib, struct
b=open('/tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin','rb').read()
print(len(b), hex(len(b)), hashlib.sha256(b).hexdigest())
print([hex(x) for x in struct.unpack_from('<8I', b, 0)])
print(hex(len(b[0x1000:0x1a000])), hashlib.sha256(b[0x1000:0x1a000]).hexdigest())
print(hex(len(b[0x1a000:])), hashlib.sha256(b[0x1a000:]).hexdigest())
PY
354486 0x568b6 c822422e024e26f32431b7301753c5fa41b13860bb10043f5e8f4d1ce8cb5119
['0xa40006f', '0x40565053', '0x48001000', '0x4f414d41', '0x19000', '0x4802cdf4', '0x4802ce00', '0x4']
0x19000 222254263ea9d1838ed8de8844e7e16a5c317cbabc13403ee8ac696687a22ce6
0x3c8b6 63159006bdfb5bccaa65252bcf08c5c1a7803e22987630ca686860424dc1e031
```

Disassembly command and observed sample (output excerpt; GNU objdump 2.47.0):

```text
$ objdump -D -b binary -m riscv:rv32 --adjust-vma=0x48000000 \
    --start-address=0x48001000 --stop-address=0x48001100 \
    /tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin
48001000: 200052b7  lui    t0,0x20005
48001004: 0102a303  lw     t1,16(t0) # 0x20005010
48001008: 0142a383  lw     t2,20(t0)
4800100c: 007362b3  or     t0,t1,t2
48001010: 00028863  beqz   t0,0x48001020
48001014: 342022f3  csrr   t0,mcause
48001018: 00028463  beqz   t0,0x48001020
4800101c: 0500006f  j      0x4800106c
48001020: b8100197  auipc  gp,0xb8100
48001024: c0818193  addi   gp,gp,-1016 # 0x100c28
48001028: b813f297  auipc  t0,0xb813f
4800102c: fd828293  addi   t0,t0,-40 # 0x140000
48001030: 8116      mv     sp,t0
...
4800104c: 3002a2f3  csrrs  t0,mstatus,t0
48001050: 00301073  fscsr  zero
48001066: 30529073  csrw   mtvec,t0
```

UTF-16LE string verification (exact literal search, returns every occurrence):

```text
$ python3 - <<'PY'
b=open('/tmp/opencode/dc04u-sections/CPU_0x000000_0x0568b6.bin','rb').read()
for s in ['Settings','Filter','Backlight','UAC2 HiFi','Settings have been updated, please reconnect.']:
    n=s.encode('utf-16le'); offs=[]; st=0
    while (i:=b.find(n,st))>=0: offs.append(hex(i)); st=i+1
    print(s, offs)
PY
Settings ['0x21008', '0x21842', '0x21958']
Filter ['0x21026']
Backlight ['0x210d8']
UAC2 HiFi ['0x2166e', '0x21682', '0x21696']
Settings have been updated, please reconnect. ['0x21842']
```

REA evidence IDs were retrieved/verified through `get_evidence_bundle` with
`filters.evidence_id` for the four CPU/firmware evidence records and for the
managed-updater member inventory (`ev_d090a255...`, `ev_c1ef7e92...`). The
candidate summaries report the hit counts stated above; the managed record
reports the fields, strings, and IL instructions summarized in Section 3.2. No
REA or local action executed the updater, modified an original artifact, or
accessed hardware.
