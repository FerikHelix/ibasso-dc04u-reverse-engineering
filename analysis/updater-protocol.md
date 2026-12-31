# DC04U Updater and HID Protocol Static Analysis

## Source and scope

| Item | Value |
|---|---|
| Updater package | `DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe` |
| Size | `5,878,379` bytes |
| SHA-256 | `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c` |
| Format | PE32 x86 with 7-Zip SFX overlay |
| Temporary extraction directory | `/tmp/opencode/odt-updater` (outside the repository) |
| Updater source changed? | No; original SHA-256 verified before and after inspection |

This document records static analysis only. The Windows updater and its extracted
payloads were never executed, no USB/HID device was opened, nothing was flashed,
and no original artifact was modified. "Observed" below means bytes or metadata
read directly from the files. "Inferred" means control flow read from CIL or
relationships between static metadata entries. Runtime behavior and live protocol
traffic are explicitly unknown.

## 1. Package inventory: SFX wrapper and archive

The original file is a PE32 x86 executable whose PE sections end at file offset
`393,728` (`0x60200`). A 7-Zip SFX overlay begins immediately there.

| Property | Value | Source |
|---|---:|---|
| PE overlay start | `393728` (`0x60200`) | Direct file/PE inspection; `ev_a31948d590f1e531114da794f239472dfab0c725d656807848da7e54d6d8ee9c` |
| Overlay size | `5,484,651` bytes | Direct inspection; `ev_a31948d590f1e531114da794f239472dfab0c725d656807848da7e54d6d8ee9c` |
| Overlay SHA-256 | `0561be43162e70e6953669a5ae396a581210034dbb1498a5ac3407e5eed16975` | Direct inspection |
| Overlay prefix | UTF-8 BOM + `;!@Install@!UTF-8!` | Direct inspection; `ev_a31948d590f1e531114da794f239472dfab0c725d656807848da7e54d6d8ee9c` |
| 7z archive offset | `394094` (`0x6036E`) | `7z l -slt`; `ev_a31948d590f1e531114da794f239472dfab0c725d656807848da7e54d6d8ee9c` |
| Archive physical size | `5,484,285` bytes | `7z l -slt` |
| Archive header size | `2,342` bytes | `7z l -slt` |
| Compression | `LZMA2:25 LZMA:20 BCJ2`, solid, 2 blocks | `7z l -slt` |
| Archive file count | `124` files | `7z l -slt` |
| Total unpacked size | `31,648,354` bytes | `7z l -slt` |

The SFX configuration is embedded before the 7z stream and ends at
`;!@InstallEnd@!`. Its relevant directives are:

```text
;!@Install@!UTF-8!
SetEnvironment="sfxcmd=\"%%S\\%%M\""
SetEnvironment="sfxname=%%S\\%%M"
Progress="no"
GUIMode="2"
InstallPath="%TEMP%\\odt_usb_downloader_v1.2.6"
OverwriteMode="0"
RunProgram="hidcon:%SfxVarSystemPlatform%:\"cmd.exe\" /c attrib +h \"%%T\""
RunProgram="%SfxVarSystemPlatform%:\"odt_usb_earphone.exe\"  %SfxVarCmdLine0%"
;!@InstallEnd@!
```

The `RunProgram` lines are static configuration evidence: the wrapper is
configured to extract under `%TEMP%\\odt_usb_downloader_v1.2.6`, hide the
extracted directory, and launch `odt_usb_earphone.exe`. The wrapper was not run.

### Payload files inspected

Only the following files were extracted to the temporary directory and inspected
read-only:

| File | Size | SHA-256 | Static role |
|---|---:|---|---|
| `odt_usb_earphone.exe` | `822,272` bytes | `f690cae151e6bdf074367c92fe47cb5da1b93a205b1bc1b605eecda0d88dd6df` | Managed main application, PE32 x86, .NET Framework 4.6.1 |
| `odt_usb_earphone.exe.config` | `18,072` bytes | `e8182a1cc078bab8de73d1cb03cf355a6cb89c084273f7571b2cf5a4c3292658` | XML config; `supportedRuntime` `.NETFramework,Version=v4.6.1` plus binding redirects |
| `odt_hid.dll` | `136,192` bytes | `7b3a711b4203a0c1c21133ccc2f765e6781cf8bf9db3a692787c3fd6d664e6b5` | Native PE32 x86 HID bridge; export name `spv40_hid.dll` |
| `HidLibrary.dll` | `40,960` bytes | `10e345d7778cd872062f02ce56e28b0f4e20b799350436c8fdd5823f0e8e897a` | Managed companion assembly, v3.2.49.0 per main assembly reference |
| `LibUsbDotNet.LibUsbDotNet.dll` | `156,672` bytes | `b6de87ff6fdde6d0a245ef37fe81fac49523c35115c61bc002e4935d99875508` | Managed companion assembly, v2.2.0.0 per main assembly reference |

The original updater SHA-256 remained
`13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c`.

## 2. Managed application surface

### Identity and metadata

| Property | Value | Evidence |
|---|---|---|
| PE / CLI | PE32 x86; IL-only, 32-bit-required/preferred; metadata runtime `v4.0.30319` | `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db`, `ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9` |
| Target framework | `.NETFramework,Version=v4.6.1` | TargetFrameworkAttribute (`ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db`) and extracted `.config` |
| Assembly | `odt_usb_earphone`, version `1.0.0.0` | `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db` |
| Module MVID | `b309eba2-5aee-4234-85f1-361c37c18555` | `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db`, `ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9` |
| Namespace | `spv40_odt` | `ev_d377fc65d055bf25e8652656a126867009b6579092b01425733783616f2944e9` |
| Metadata counts | 46 TypeDef, 221 MethodDef, 348 Field, 34 ImplMap, 6 ManifestResource, 5 ModuleRef, 337 MemberRef, 395 `#US` user strings | `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db`, `ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9` |
| Embedded resources | `spv40_odt.app_info_edit.resources`, `spv40_odt.encrypt_form.resources`, `spv40_odt.HelpFrm.resources`, `spv40_odt.main_form.resources`, `spv40_odt.Properties.Resources.resources`, `spv40_odt.upload_config.resources` | `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db` |

The user-visible application text is present as 395 managed user strings
(`ev_b8347e6df47ec14dd869587b106a4aa3001bcd7f4a69729c1571937bc4b0eacf`,
`ev_d41d383517f9b24d556d4a4d326e0fa9f599ee013af5517d5d974bd31ffc7462`).
These strings are treated as static evidence only; their presence does not prove
that any associated code path ran.

Relevant `spv40_odt` types observed in metadata include:

- UI/form types: `main_form`, `app_info_edit`, `encrypt_form`, `HelpFrm`,
  `message`, `logs`
- Core/API types: `Program`, `odt_api`, `odt_config`, `spv_app`, `spv40_hid`,
  `DeviceManagement`, `Hid`, `FileIO`, `crc32`, `bin_file`, `upload_config`
- Protocol/support types: `msg_head_type`, `msg_body_type`, `device_descriptor`,
  `libusb_error`, plus native interop structs and compiler-generated helpers

### Managed-to-native boundary

The main executable has five native module references: `user32.dll`,
`setupapi.dll`, `kernel32.dll`, `hid.dll`, and `odt_hid.dll`. It contains 34
`ImplMap` P/Invoke declarations in total; 13 target `odt_hid.dll`
(`ev_c75dd24fce980b3a0b627ba72fcb74ff33967f2f3632e6713fd27f8ee9db2519`):

`spv40_usb_init`, `spv40_usb_deinit`, `spv40_get_device_list`,
`spv40_release_device_list`, `spv40_get_device_descriptor`,
`spv40_usb_open`, `spv40_usb_open_with_pid_vid`,
`spv40_usb_claim_interface`, `spv40_usb_release_interface`,
`spv40_hid_read`, `spv40_hid_write`, `spv40_control_transfer`,
`spv40_usb_close`.

The native bridge `odt_hid.dll` is a PE32 x86 DLL whose export directory name is
`spv40_hid.dll` (`ev_9c324c5df7ddfbe689845ab113e59aa4be51c9090fc7fd88d4073b970dac0c86`).
It imports `VCRUNTIME140D.dll`, `ucrtbased.dll`, and `KERNEL32.dll`, and embeds
libusb-related strings including `http://libusb.info` and `libusb_*` function
names (`ev_64e276a15a4d163403c24eebcea49eca7fa79de162e2d32648ed2275e695716a`).
Its 15 exports are mapped below against the main executable's P/Invoke table
(`ev_9c324c5df7ddfbe689845ab113e59aa4be51c9090fc7fd88d4073b970dac0c86`,
`ev_c75dd24fce980b3a0b627ba72fcb74ff33967f2f3632e6713fd27f8ee9db2519`):

| Ordinal | Native export (`spv40_hid.dll`) | Declared by `odt_usb_earphone.exe` |
|---:|---|---|
| 1 | `spv40_control_transfer` | yes |
| 2 | `spv40_get_device_descriptor` | yes |
| 3 | `spv40_get_device_from_list` | no (not in this executable's ImplMap rows) |
| 4 | `spv40_get_device_info` | no (not in this executable's ImplMap rows) |
| 5 | `spv40_get_device_list` | yes |
| 6 | `spv40_hid_read` | yes |
| 7 | `spv40_hid_write` | yes |
| 8 | `spv40_release_device_list` | yes |
| 9 | `spv40_usb_claim_interface` | yes |
| 10 | `spv40_usb_close` | yes |
| 11 | `spv40_usb_deinit` | yes |
| 12 | `spv40_usb_init` | yes |
| 13 | `spv40_usb_open` | yes |
| 14 | `spv40_usb_open_with_pid_vid` | yes |
| 15 | `spv40_usb_release_interface` | yes |

Whether the two undeclared exports are called by another module or are dead
exports was not established.

## 3. Firmware-upload command and message model

`spv40_odt.odt_api` declares `odt_init`, `odt_transmit`, and 15 command methods.
These are static metadata declarations (`ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9`);
their presence does not claim execution or device response.

| Command method | Static UI/ack text associated with command |
|---|---|
| `odt_cmd_handshake` | `handshake...`, `handshake ok!`, `handshake fail!`, `handshake ack cmd error!` |
| `odt_cmd_set_flash_write_area` | `odt_cmd_set_flash_write_area ack cmd error!` |
| `odt_cmd_write_flash_data` | `odt_cmd_write_flash_data ack cmd error!`, `odt_cmd_write_flash_data ack status error:{0}!` |
| `odt_cmd_set_flash_read_area` | `odt_cmd_set_flash_read_area ack cmd error!` |
| `odt_cmd_read_flash_data` | `odt_cmd_read_flash_data ack cmd error!` |
| `odt_cmd_read_flash_id` | `odt_cmd_read_flash_id ack cmd error!` |
| `odt_cmd_read_flash_sr` | `odt_cmd_read_flash_sr ack cmd error!` |
| `odt_cmd_write_flash_sr` | `odt_cmd_write_flash_sr ack cmd error!` |
| `odt_cmd_set_ram_write_area` | `odt_cmd_set_ram_write_area ack cmd error!` |
| `odt_cmd_write_ram_data` | `odt_cmd_write_ram_data ack cmd error!` |
| `odt_cmd_set_ram_read_area` | `odt_cmd_set_ram_read_area ack cmd error!` |
| `odt_cmd_read_ram_data` | `odt_cmd_read_ram_data ack cmd error!` |
| `odt_cmd_ram_jump` | `odt_cmd_ram_jump ack cmd error!` |
| `odt_cmd_switch_flash` | `odt_cmd_switch_flash ack cmd error!` |
| `odt_cmd_end_and_reboot` | `Reboot And Run Unsuccessful...`, `Download Complete!` in download flow strings |

Static download/UI strings also include `Downloading Flash Data...`,
`Downloading {0} Data...`, `Download {0} Data Incomplete！`, and
`Program size less than 4096 bytes!`. Static message-constant text includes
`MSG_CMD_RAM_JUMP`, `MSG_CMD_READ_RAM_DATA`, `MSG_CMD_SET_RAM_READ_AREA`,
`MSG_CMD_SET_RAM_WRITE_AREA`, and `MSG_CMD_WRITE_RAM_DATA`.

The managed structures are:

| Type | Fields observed in metadata |
|---|---|
| `msg_head_type` | `magic`, `cmd`, `seq`, `flag`, `length`, `crc` |
| `msg_body_type` | `content`, `crc` |

The field names establish the intended message layout; section 6 below records
the subsequent static recovery of the numeric values, field encodings, byte
order, CRC polynomial/coverage, and wire framing. The static `ack cmd error`
and `ack status error` strings indicate that the updater expects
command/status acknowledgements; the live acknowledgement payloads, status
codes, and timing remain unknown.

## 4. Encryption form and block transform

`spv40_odt.encrypt_form` is a separate form with fields including
`txb_input_file`, `txb_seed`, `btn_load_bin`, `btn_encrypt`, and `btn_cancel`.
Static strings in its UI include `SDK Encryption`, `CipherKey(HEX)`,
`Need A Valid CipherKey(Hex)！`, and `Invalid Encrypted Bin Size！`
(`ev_d41d383517f9b24d556d4a4d326e0fa9f599ee013af5517d5d974bd31ffc7462`).

CIL inspection of `btn_encrypt_Click` and `do_encrypt` establishes the following
static behavior (`ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9`,
`ev_4a6eff461087a0982d144e0217aaa2028da2bcde662830046aaeeace4641b4f9`);
runtime execution was not observed:

1. The key text from `txb_seed` is lowercased, an optional leading `0x` is
   removed, and the remainder is parsed as a hexadecimal 32-bit integer.
   Empty or unparseable keys are rejected by the form.
2. The selected input file is read into a byte array. The form rejects files
   shorter than 4,096 bytes and validates the container fields: it checks the
   `SPV@` magic at file offset 4, checks that the header user-flag at offset 12
   matches `0x4F414D00` when masked with `0xFFFFFF00`, reads the encryption
   offset from the 32-bit value at file offset 8 masked with `0xFFFFFF`, and
   reads the encryption size from the 32-bit value at file offset 16.
3. The encryption size must be a multiple of 32 bytes. A slice of the input at
   the masked offset with that length is passed to `do_encrypt`, and the
   transformed slice is copied back into the file buffer before the whole file
   is written to a user-selected output path.
4. `do_encrypt` has metadata signature `int do_encrypt(ref byte[] data, int key)`.
   It returns `-1` if `data.Length % 32 != 0`. Otherwise it processes each
   consecutive 32-byte block independently:
   - Transpose the 32 input bytes into eight 32-bit bit-planes: for byte index
     `j` (`0..31`) and plane `k` (`0..7`), set bit `j` of plane `k` when bit `k`
     of byte `j` is set.
   - Apply chained XOR to the eight planes: `out[0] = plane[0] ^ key`, and
     `out[k] = plane[k] ^ out[k - 1]` for `k = 1..7`.
   - Serialize the eight 32-bit results in order with
     `BitConverter.GetBytes` and concatenate them as the 32-byte output block.
   - Replace the input array with the concatenated output and return `0`.

The key is supplied by the user through `txb_seed`; no hardcoded key was found in
the managed user strings or the `do_encrypt` IL, which takes the key as its
second argument. The package is PE32 x86; the `BitConverter.GetBytes` result is
therefore expected to be little-endian, though no runtime trace was taken.

This encryption form is a standalone APP-bin tool/feature. Its presence is not
evidence that the released `DC04U_V3.76.bin` image is encrypted. The released
image's CPU code region was separately verified as plaintext from direct
disassembly; that released-image status is documented in the firmware/CPU
analysis and is not inferred from `encrypt_form`.

## 5. Static findings ledger (updated)

| Area | Static finding | Classification |
|---|---|---|
| SFX package | 7-Zip SFX overlay at `393728`, 7z stream at `394094`, 124 files, main managed executable + native DLL | Observed |
| Managed app | .NET Framework 4.6.1, PE32 x86 IL-only, `spv40_odt`, 46 types / 221 methods / 395 user strings / 34 P/Invoke declarations / 6 resources | Observed metadata |
| Native bridge | `odt_hid.dll`, 15 `spv40_*` exports, statically linked libusb 1.0 (WinUSB/libusbK/UsbDk/libusb0 backend strings), 13 managed P/Invoke imports, no explicit kernel-driver detach call in the export wrappers | Observed metadata/exports/disassembly |
| Command surface | 15 `odt_cmd_*` methods, `odt_init`/`odt_transmit`, `msg_head_type`/`msg_body_type` field names | Observed declarations; control flow inferred |
| Message framing | 14-byte little-endian header + optional content + 4-byte body CRC; magic `0x58585542` (`BUXX`), CRC-32/ISO-HDLC over header bytes 0..9 and over body content | Observed CIL and verified CRC table bytes |
| Command codes | Handshake `0x0110`/`0x0210`; flash write area `0x0120`/`0x0220`; write flash `0x0121`/`0x0221`; end/reboot `0x0124`/`0x0224`; other `odt_cmd_*` mappings in section 6.3 | Observed CIL constants and comparisons |
| USB transport | Bootrom defaults VID `0x0666`, PID `0x0888`; interface 0; endpoint IN `0x81`, OUT `0x02`; 512-byte interrupt transfers (`type=3`); control transfer standard 8-byte setup | Observed CIL/native disassembly; endpoint descriptors runtime unknown |
| Upload flow | Open/claim/init, handshake, optional old-firmware read, per-section set-write-area + 256-byte write-flash-data chunks, end-and-reboot; no encryption/transform of section payloads | Observed CIL control flow; live device behavior unknown |
| Encryption form | 32-byte block bit-plane transpose plus chained XOR with caller-supplied 32-bit key | Observed CIL semantics; not executed; not called by download flow |
| Live protocol | Actual device ACK bodies/status codes, timing, seq/flag acceptance, endpoint packet sizes, and recovery behavior | Unknown (static-only; no capture or hardware access) |

## 6. Recovered upload protocol

All facts in this section come from static CIL/metadata inspection, the raw extracted
DLL, and read-only verification against extracted files. No updater code was executed
and no USB device was opened. Evidence IDs and per-method file offsets are listed below
and in section 10.

### 6.1 Managed message model and wire framing

`spv40_odt.message` defines these constants (metadata Constant rows at file offsets
`56778`..`56886`; evidence `ev_9cbb5c2d1e1218513bb1b90c60bcac334966ee28553be95605cd9140fd6426fd`):

- `msg_magic = 0x58585542` (serialized little-endian as bytes `42 55 58 58`, ASCII `BUXX`)
- `msg_cmd_type_req = 0x0100` (metadata raw bytes `00 01` = little-endian `0x0100`)
- `msg_cmd_type_rsp = 0x0200`
- `msg_cmd_type_ntf = 0x0300`
- command low bytes: handshake `0x10`, set-flash-write-area `0x20`,
  write-flash-data `0x21`, set-flash-read-area `0x22`, read-flash-data `0x23`,
  end-and-reboot `0x24`, read-flash-id `0x25`, read-flash-sr `0x26`,
  write-flash-sr `0x27`, set-ram-write-area `0x28`, write-ram-data `0x29`,
  set-ram-read-area `0x2a`, read-ram-data `0x2b`, ram-jump `0x2c`,
  switch-flash `0x2f`
- `msg_step_magic=0..msg_step_body_crc=7` are parser state indices, not wire fields.

Nested types `msg_head_type` (`msg_head_type`, fields `magic:u4`, `cmd:u2`, `seq:u1`,
`flag:u1`, `length:u2`, `crc:u4`) and `msg_body_type` (`content:u1[]`, `crc:u4`)
were recovered from `ev_fcdfd0ab3ac74b0201f833b9a161143db3f455f017594e2d735fd2c26de39ecd`.

`message.msg_head_to_array` (method body file offset `35676` / `0x8B5C`) serializes
the header as exactly 14 bytes, all multi-byte fields little-endian:

| Byte offset | Size | Field | Encoding |
|---:|---:|---|---|
| 0 | 4 | `magic` | `0x58585542` LE -> `42 55 58 58` |
| 4 | 2 | `cmd` | low byte, then `shr 8` low byte |
| 6 | 1 | `seq` | unsigned byte |
| 7 | 1 | `flag` | unsigned byte |
| 8 | 2 | `length` | low byte, then `shr 8` low byte |
| 10 | 4 | `crc` | low-to-high bytes (`conv.u1` + `shr 8/16/24`) |

`message.msg_body_to_array` (file offset `35992` / `0x8C98`) serializes `content`
verbatim followed by its 4-byte little-endian `crc`. `message.msg_to_array` (file offset
`36124` / `0x8D1C`) emits the 14-byte header and appends the body serialization only when
header `length > 0`. Therefore a bodyless message is 14 bytes; a message with `N > 0` body
bytes is `14 + N + 4` bytes. There is no additional padding inside the message itself.

`message.msg_create` (file offset `35464` / `0x8A88`, IL offsets `0x0001..0x0062`) sets
`magic`, `cmd`, `seq`, `flag`, `length = (u16)body.Length`, then computes
`head.crc = crc_calcu(head_to_array().Take(10).ToArray())` (CRC over bytes 0..9 only).
If `length > 0`, it copies the body bytes and sets `body.crc = crc_calcu(body.content)`.
The `Take(10)` call was verified through call-edge resolution to
`System.Linq.Enumerable.Take` (`0x2b000009`) and `ToArray` (`0x2b00000a`).

### 6.2 CRC algorithm, coverage, and vectors

`spv40_odt.crc32` (evidence `ev_9cbb5c2d1e1218513bb1b90c60bcac334966ee28553be95605cd9140fd6426fd`) has two algorithms:

- `crc_calcu(byte[])` (file offset `6348` / `0x18CC`) is standard reflected CRC-32
  (CRC-32/ISO-HDLC, same result as Python `zlib.crc32`): initial value `0xFFFFFFFF`,
  per-byte `crc = (crc >> 8) ^ crc_table[(crc ^ byte) & 0xFF]`, final `~crc`
  (XOR-out `0xFFFFFFFF`). The 256-entry table field `crc_table` is initialized in
  `crc32..cctor` (file offset `6116` / `0x17E4`) from a 1024-byte FieldRVA static array;
  the table bytes are at PE file offset `0x85C80` and match the standard reflected
  IEEE polynomial table (`0xEDB88320`) byte-for-byte.
- `crc_calcu_mpeg2(byte[])` (file offset `6280` / `0x1888`) uses polynomial
  `0x04C11DB7` generated into `crc_table_mpeg` at runtime, initial `0xFFFFFFFF`,
  MSB-first shift (`crc << 8 ^ table[crc >> 24 ^ byte]`), and no final complement
  (CRC-32/MPEG-2). This is used for the app file CRC label (`Bin文件CRC32/MPEG-2`)
  and is **not** used for protocol header/body CRC.

The frame CRC fields use `crc_calcu`, not `crc_calcu_mpeg2`:
header CRC covers exactly bytes `0..9` of the serialized header (magic, cmd, seq,
flag, length; excludes the 4 CRC bytes), and body CRC covers exactly the body content
bytes (excludes header and excludes the body CRC field). All CRC values are serialized
little-endian.

Derived CRC test vectors (verified by implementing `crc_calcu` with the recovered
table bytes at `0x85C80` and comparing with `zlib.crc32`):

| Input | CRC-32 value | Serialized LE |
|---|---:|---|
| ASCII `123456789` | `0xCBF43926` | `26 39 f4 cb` |
| handshake header 10 bytes `42555858100100010000` | `0xE88DB56D` | `6d b5 8d e8` |
| set-flash-write-area header 10 bytes `42555858200100001000` | `0xA7F7CAA6` | `a6 ca f7 a7` |

### 6.3 Commands, flags/sequence, timeouts, and response checks

All `odt_cmd_*` methods were inspected in `ev_9cbb5c2d1e1218513bb1b90c60bcac334966ee28553be95605cd9140fd6426fd`; each constructs a `message`
and calls `odt_api.odt_transmit` (file offset `37392` / `0x9210`). Request command values
are `0x0100 | low_cmd`; expected response values are `0x0200 | low_cmd` (equivalently
request + `0x0100`). Every command checks only response `msg_head.cmd` unless noted.
All methods pass `odt_api.msg_seq`; that field is initialized to `0` in `odt_api..ctor`
(file offset `40747` / `0x9F2B`) and no assignment/increment to it exists anywhere in
the inspected managed assembly, so the observed static behavior is **seq = 0 on every
request**. Request `flag` is `1` only for handshake and `0` for all other commands.
Response `seq`/`flag` are parsed by the receive handler but never compared with the
request.

| Method | Request cmd | Expected response cmd | Flag | Body (wire bytes) | Request timeout | Response body check |
|---|---:|---:|---:|---|---:|---|
| `odt_cmd_handshake` | `0x0110` | `0x0210` | 1 | empty | 500 ms | none; returns response content `Take(length)` |
| `odt_cmd_set_flash_write_area(addr,len,unit)` | `0x0120` | `0x0220` | 0 | 16 bytes: `addr:u32 LE`, `len:i32 LE`, `unit:i32 LE` (observed `256`), `00 00 00 00` | `min(30000, (len/4096)*100 + 500)` ms (int arithmetic) | none |
| `odt_cmd_write_flash_data(data)` | `0x0121` | `0x0221` | 0 | raw `data` bytes | 1000 ms | `body.content[0] == 0` succeeds; `> 0` logs `ack status error:{0}` and returns `-1` |
| `odt_cmd_set_flash_read_area(addr,len,unit)` | `0x0122` | `0x0222` | 0 | same 16-byte layout as write-area | 1000 ms | none |
| `odt_cmd_read_flash_data` | `0x0123` | `0x0223` | 0 | empty | 1000 ms | returns first `head.length` content bytes |
| `odt_cmd_end_and_reboot` | `0x0124` | `0x0224` | 0 | empty | 1000 ms | none |
| `odt_cmd_read_flash_id` | `0x0125` | `0x0225` | 0 | empty | 1000 ms | returns `BitConverter.ToUInt32(content,0)` |
| `odt_cmd_read_flash_sr` | `0x0126` | `0x0226` | 0 | empty | 1000 ms | returns `BitConverter.ToUInt32(content,0)` |
| `odt_cmd_write_flash_sr` | `0x0127` | `0x0227` | 0 | `u32 LE` (4 bytes) | 1000 ms | none |
| `odt_cmd_set_ram_write_area` | `0x0128` | `0x0228` | 0 | same 16-byte layout | 1000 ms | none |
| `odt_cmd_write_ram_data` | `0x0129` | `0x0229` | 0 | raw data bytes | 1000 ms | none |
| `odt_cmd_set_ram_read_area` | `0x012a` | `0x022a` | 0 | same 16-byte layout | 1000 ms | none |
| `odt_cmd_read_ram_data` | `0x012b` | `0x022b` | 0 | empty | 1000 ms | returns first `head.length` content bytes |
| `odt_cmd_ram_jump` | `0x012c` | `0x022c` | 0 | `addr:u32 LE` (4 bytes) | 1000 ms | none |
| `odt_cmd_switch_flash` | `0x012f` | `0x022f` | 0 | concatenation of two `u1[]` arguments | 1000 ms | none |

`odt_cmd_handshake` returns `-1` on transmit failure or unexpected response command;
`odt_cmd_handshake` returns response body bytes through its out parameter.
`odt_cmd_write_flash_data` performs the only explicit status-byte validation in the
command layer. The `ack cmd error` / `ack status error:{0}` strings are used only in
logging paths; the actual device error semantics beyond `content[0]` are not recovered.

### 6.4 Transmit, receive parser, and USB packetization

`odt_api.usb_pack_size` is initialized to `512` in `odt_api..ctor` (file offset
`40747` / `0x9F2B`, IL `0x0001..0x0006`). `odt_api.odt_transmit` (file offset `37392` /
`0x9210`) behaves as follows:

1. Serializes the outgoing message (`msg_to_array`), then writes it in chunks of
   `512` bytes. Each chunk buffer is 512 bytes; trailing bytes of the final chunk are
   zero-filled. It calls `spv40_hid_write(handle, endpoint_out, buffer, 512, &actual,
   1000)`. The returned `actual` is not checked; a negative libusb error (nonzero result)
   logs and returns `-1`.
2. After all chunks are sent, it reads responses in a loop bounded by the caller's
   timeout argument: allocates a 512-byte buffer and calls
   `spv40_hid_read(handle, endpoint_in, buffer, 512, &actual, 10000)`. On success (`0`)
   it feeds **all 512 buffer bytes** one at a time into `message.msg_recv_handler`,
   accumulating them in a list, and stops when a complete valid frame is seen. It does
   not use `actual` to bound the scan. On `-7` (`LIBUSB_ERROR_TIMEOUT`) it continues to
   the deadline check; other negative errors return `-2`. If no complete frame arrived
   before the overall deadline it logs timeout and returns `-3`; exceptions return `-4`.
   Success returns `0`. (Thus for any 256-byte `write_flash_data` chunk, the complete
   serialized message is at most 274 bytes and fits in one 512-byte USB write.)

`message.msg_recv_handler` (file offset `36220` / `0x8D7C`) is a byte-at-a-time state
machine (states 0..7: magic, cmd, seq, flag, length, header CRC, content, body CRC).
It checks the four magic bytes `42 55 58 58`, parses multi-byte fields little-endian,
validates the 10-byte header CRC with `crc_calcu`, then validates the body CRC over the
content bytes with `crc_calcu`. A valid header with `length == 0` completes immediately;
a valid `length > 0` frame completes after the content and body CRC. CRC/format errors
reset parser state and cause the byte to be reprocessed/resynchronized rather than
being accepted as a frame. `odt_transmit` returns the parsed response object through its
`out message` argument.

### 6.5 Firmware container parsing and ordered download flow

`spv40_odt.spv_app.try_decode(byte[])` (method body file offset `40976` / `0xA010`,
evidence `ev_5f0b873a0b9ca6536d142625a58f0e38f7920b852f2fd314781ea9a8cd2f799f`)
implements the updater's `SPV@` parser:

- Rejects files shorter than 4096 bytes.
- Reads `tag_magic = BitConverter.ToUInt32(data,4)` and requires `0x40565053` (`SPV@`).
- Reads `user_flag` at offset 12. If `(user_flag & 0xFFFFFF00) == 0x4F414D00`,
  the new descriptor layout is used: `num_of_bin_files` at offset 28, descriptors
  starting at offset 32 with stride 16 (`name` 4 ASCII bytes, `addr:u32`,
  `size:u32`, `check_sum:u32`), and each `bin_file.data` is
  `app_datas.Skip(addr & 0xFFFFFF).Take(size).ToArray()`. Otherwise the old layout
  uses `num_of_bin_files` at offset 44, descriptors at offset 64 with stride 32;
  both layouts were read from CIL, with the new layout matching `DC04U_V3.76.bin`
  (`user_flag = 0x4F414D41`).
- No encryption, decryption, or per-section payload transformation occurs in
  `try_decode`. The section `data` slice is passed directly to the flash writer.

`main_form.btn_download_Click` (file offset `17828` / `0x45A4`) loads the chosen file
through `spv_app.try_decode(path)`. If `chb_integrity_check` is enabled and the file
has the new-format flag, it runs `create_new_bin_file`/`calcu_resource_checksum`
(which recomputes CRC-32/MPEG-2 section checksums and rewrites header fields in memory
and, observed in `btn_download_Click`, writes the modified bytes back to the source
path). That optional path changes header/checksum metadata only; it does not alter
section payload bytes and is not required for the normal download path. The Linux
flasher must not reproduce the source-file rewrite side effect.

`main_form.my_bgw_download_DoWork` (file offset `18792` / `0x4968`) performs the
ordered download flow:

1. Parse selected device string `VID_xxxx&PID_yyyy`. If the selection is not the
   bootrom VID/PID, the updater runs a reset/re-enumeration branch (details in 6.6)
   before opening the bootrom device.
2. Open with retries: `spv40_usb_open_with_pid_vid(&handle, dev_brom_vid,
   dev_brom_pid)` where `dev_brom_vid = 0x0666` (`1638`) and `dev_brom_pid = 0x0888`
   (`2184`) from `main_form..ctor` (file offset `13284` / `0x33E4`), retrying up to
   50 times with 100 ms sleeps (CIL loop `IL_03c7..IL_044e`). On success call
   `spv40_usb_claim_interface(handle, 0)` (`IL_049e..IL_04a5`).
3. Call `odt_api.odt_init(my_log, handle, endpoint_in = 129 = 0x81,
   endpoint_out = 2 = 0x02)` (`IL_0595..IL_05ad`).
4. Call `odt_connect` (file offset `33960` / `0x84A8`) -> `odt_cmd_handshake`:
   request `0x0110`, flag 1, seq 0, empty body; timeout 500 ms; expect response
   `0x0210`; response body is ignored by `odt_connect`.
5. Optional pre-read `get_old_firmware_time` (file offset `16840` / `0x41C8`): calls
   `odt_read_flash(0x48000000, 96, 256, out)` which issues
   `set_flash_read_area(0x48000000, 96, 256)` then `read_flash_data`, parses the
   returned `SPV@` header, then reads 64 bytes at the header's build-date and build-time
   addresses with further `set_flash_read_area`/`read_flash_data` pairs. Failures log
   warnings but do not abort the download.
6. For each `bin_file` in descriptor order with non-zero `size`:
   `odt_write_flash(bin_file.addr, 256, bin_file.data)` (file offset `34092` /
   `0x852C`):
   - `odt_cmd_set_flash_write_area(addr, data.Length, 256)` (16-byte body);
     timeout `min(30000, (len/4096)*100 + 500)` ms; expect response `0x0220`.
   - Split `data` into consecutive chunks of `data_slice = 256` bytes (`Skip`/`Take`;
     last chunk is whatever remains, possibly shorter). For each chunk call
     `odt_cmd_write_flash_data(chunk)` (request `0x0121`, flag 0, seq 0, timeout
     1000 ms; expect response `0x0221` and body byte 0 == 0).
   - If any call fails, `odt_write_flash` returns `-1` and the DoWork flow aborts
     without sending end-and-reboot. No per-chunk retry or readback verification exists
     in this path.
7. After all non-empty sections: log download speed, then call
   `odt_end_and_reboot()` -> `odt_cmd_end_and_reboot` (request `0x0124`, flag 0,
   seq 0, empty body, timeout 1000 ms, expect response `0x0224`). Log
   `Reboot And Run Unsuccessful...` on failure.
8. `my_bgw_download_RunWorkerCompleted` (file offset `21572` / `0x5444`) closes the
   native handle with `spv40_usb_close(handle)` if non-zero; `main_form_Load`
   (file offset `14580` / `0x38F4`) called `spv40_usb_init`, and
   `main_form_FormClosing` (file offset `15304` / `0x3BC8`) calls
   `spv40_usb_deinit`. No `spv40_usb_release_interface` call is present in this path.

For the actual `DC04U_V3.76.bin` (SHA-256 `fc8914cb...af851ed`), the new-format
descriptors at file offset 32 are `CPU` at `0x48000000` size `354486` (data slice
file offset 0), `MOD` at `0x48080000` size `96720` (data slice file offset `0x80000`),
and `PBK`/`EXT` with size 0. Thus the updater would issue 1,385 `write_flash_data`
messages for CPU (last chunk 182 bytes) and 378 for MOD (last chunk 208 bytes), in
that order, all payloads raw/unencrypted. This is derived from the container bytes and
updater CIL; no device write was performed.

### 6.6 Native USB transport and P/Invoke boundary

The managed `spv40_hid` declarations (file offsets `51930`..`52098`, evidence
`ev_c75dd24fce980b3a0b627ba72fcb74ff33967f2f3632e6713fd27f8ee9db2519` and `ev_5f0b873a0b9ca6536d142625a58f0e38f7920b852f2fd314781ea9a8cd2f799f`) and native `odt_hid.dll` export table
(evidence `ev_4a8f3c90535921796ee1d1035daa28b99b103e81d152d5341baeb5d65883b650`,
`ev_7b264074c5efda02e800a3081e51ad745610ce24e305734056da5ff33d70379d`; raw file SHA-256 `7b3a711b...e6b5`) establish:

| P/Invoke (native export ordinal) | Native RVA / file offset | Observed behavior |
|---|---:|---|
| `spv40_usb_init` (12) | `0x14750` / `0x13B50` -> `0x2830` | Calls bundled libusb init with default context; returns 0 or negative |
| `spv40_usb_deinit` (11) | `0x14710` / `0x13B10` -> `0x2BF0` | Calls bundled libusb exit |
| `spv40_get_device_list` (5) | `0x14500` / `0x13900` -> `0x1590` | Enumerates libusb device list |
| `spv40_get_device_from_list` (3) | `0x14410` / `0x13810` | Returns indexed raw device entry (not called by main executable) |
| `spv40_get_device_descriptor` (2) | `0x143B0` / `0x137B0` -> `0x3E80` | Reads descriptor for indexed entry |
| `spv40_get_device_info` (4) | `0x14450` / `0x13850` | Extracts descriptor vendor/product words (not called by main executable) |
| `spv40_usb_open` (13) | `0x147A0` / `0x13BA0` -> `0x1B90` | Opens a listed device |
| `spv40_usb_open_with_pid_vid` (14) | `0x14800` / `0x13C00` -> `0x1CA0` | Enumerates libusb list and opens first device whose descriptor `idVendor == arg2` and `idProduct == arg3` (managed arg order is out-handle, VID, PID); returns 0 or negative |
| `spv40_usb_claim_interface` (9) | `0x14670` / `0x13A70` -> `0x2330` | Validates interface `0..31` and calls bundled libusb claim; no explicit kernel-driver detach call in wrapper |
| `spv40_usb_release_interface` (15) | `0x14870` / `0x13C70` -> `0x23D0` | Calls backend release interface |
| `spv40_hid_read` (6) | `0x14540` / `0x13940` -> `0x50C0` -> `0x4EB0` | Passes `(handle, endpoint, buffer, length, out actual, timeout)` to a transfer builder with constant type `3` (LIBUSB_TRANSFER_TYPE_INTERRUPT); returns 0 on success or negative libusb error |
| `spv40_hid_write` (7) | `0x145B0` / `0x13B90` -> same `0x50C0`/`0x4EB0` | Same interrupt-transfer builder as read; no report-ID prefix, buffer/length passed unchanged |
| `spv40_control_transfer` (1) | `0x14330` / `0x13730` -> `0x4BD0` | Standard control transfer: builds 8-byte little-endian setup `(bmRequestType, bRequest, wValue, wIndex, wLength)` + data for OUT, skips input copy when direction bit `0x80` is set; returns 0 or negative libusb error |
| `spv40_usb_close` (10) | `0x146D0` / `0x13AD0` -> `0x2050` | Closes libusb handle |

Native `odt_hid.dll` imports only `VCRUNTIME140D.dll`, `ucrtbased.dll`, and
`KERNEL32.dll` (evidence `ev_7b264074c5efda02e800a3081e51ad745610ce24e305734056da5ff33d70379d`); libusb is statically linked (strings include
`http://libusb.info`, `libusb_init`, `libusb_open`, `libusb_claim_interface`,
`libusb_kernel_driver_active`, `libusb_detach_kernel_driver`, and WinUSB/libusbK/UsbDk/
libusb0 backend strings). The exported wrappers themselves do not call the
kernel-detach APIs; the Windows backend selection and detach/policy behavior are
runtime-dependent and were not observed.

`odt_hid.dll` export names/RVAs are also listed in existing evidence
`ev_9c324c5df7ddfbe689845ab113e59aa4be51c9090fc7fd88d4073b970dac0c86`; its export
directory name is `spv40_hid.dll`.

Transport facts used by the download flow:

- **VID/PID:** bootrom/default `0x0666` (`1638`) / `0x0888` (`2184`) from
  `main_form..ctor` IL `0x0001..0x0011` (file offset `13284`). The design document's
  example `0661:0883` is not supported by this static evidence.
- **Interface:** `0` (`spv40_usb_claim_interface(handle, 0)` in DoWork IL
  `0x049e..0x04a5`).
- **Endpoints:** managed `odt_init(..., 129, 2)` passes `endpoint_in = 0x81` and
  `endpoint_out = 0x02` (DoWork IL `0x0595..0x05ad`).
- **Transfer type and length:** both read/write wrappers use native transfer type `3`
  (interrupt) with managed buffer length `512`; writes use timeout `1000` ms and reads
  `10000` ms per call. No HID report-ID byte is added by the bridge; the 512-byte
  buffer is passed directly.
- **Initialization/open order:** `spv40_usb_init` (main form load) -> open matching
  VID/PID with retries -> claim interface 0 -> `odt_init` -> handshake -> transfer ->
  `spv40_usb_close` -> `spv40_usb_deinit` (app close). The optional normal-mode reset
  path (`ReadAndWriteToDevice`/`FindTheHid` or LibUsbDotNet control request
  `bmRequestType=0x40`, `bRequest=0x0F`, `wValue=0`, `wIndex=0`, `wLength=0`) exists for
  a selected HID whose VID/PID is not `0x0666:0x0888`; its device-side effect and
  exact runtime conditions are not verified.

## 7. Resolved questions and remaining runtime unknowns

Recovered statically and no longer open:

- Wire framing and serialization of `message`/`msg_head_type`/`msg_body_type`
  (14-byte LE header + optional content + 4-byte body CRC; little-endian fields).
- Magic `0x58585542` (`BUXX`), message type bits (`0x0100` request, `0x0200`
  response, `0x0300` notification), and numeric command codes for all 15
  `odt_cmd_*` methods, including exact handshake `0x0110`/`0x0210`,
  set-write-area `0x0120`/`0x0220`, write-data `0x0121`/`0x0221`, and
  end-and-reboot `0x0124`/`0x0224`.
- CRC algorithm: `crc_calcu` standard CRC-32/ISO-HDLC (poly `0x04C11DB7` reflected,
  init `0xFFFFFFFF`, xorout `0xFFFFFFFF`), table verified at file offset `0x85C80`;
  coverage is header bytes 0..9 and body content only; `crc_calcu_mpeg2` is only for
  displayed file checksums.
- Sequence/flag rules in the managed app: `seq` stays 0 for all commands; request
  `flag` is 1 for handshake and 0 for all other commands; only response command code is
  checked (plus write-data status byte 0).
- Chunking/padding: application chunks section payloads in 256-byte slices; serialized
  messages are written in 512-byte zero-padded USB packets; header/body lengths are
  independent of USB packet padding.
- Download flow order and absence of payload encryption/transformation; firmware
  section parsing and exact V3.76 sections addresses/sizes.
- USB VID/PID (`0x0666:0x0888`), interface `0`, endpoint IN `0x81`, endpoint OUT `0x02`,
  interrupt transfer type (`3`), 512-byte buffers, control-transfer setup layout, and
  native open/claim/init/close sequence.

Remaining runtime unknowns (static-only; no capture or device access):

- **Device acknowledgements and status codes:** exact response body contents for
  handshake, write-area, write-data (beyond byte 0 == 0), end/reboot, and read/status
  commands; whether responses echo request `seq`/`flag`; whether notifications
  (`0x0300`) are ever sent; timing/delays and whether the device requires retries.
- **Response packetization:** actual `wMaxPacketSize` of endpoints `0x81`/`0x02`, whether
  the device always returns 512 bytes or shorter reports, and whether `spv40_hid_read`
  actual-length handling (ignored by updater) matters on the real device.
- **USB permissions/kernel drivers:** Linux kernel driver binding (for example
  `usbhid`), detach/attach requirements, and udev/permission behavior were not tested.
  The Windows bridge uses statically linked libusb with WinUSB/libusbK/UsbDk/libusb0
  detection; the Linux libusb path is an implementation choice, not observed runtime.
- **Normal-mode reset / alternate firmware mode:** effect of the `0x4B 0x01 0xFF` legacy
  HID output report and `0x40/0x0F` control request, and whether a DC04U starts in
  `0x0666:0x0888` or must be reset first. Normal-mode VID/PID is not statically
  recovered from this updater package.
- **Device flash semantics:** meaning of the third `set_flash_*_area` 32-bit field
  (observed value 256 in updater calls), flash erase/write timing, status register
  semantics, address geometry, and error recovery/status codes from the device.
- **Encryption/key handling:** no key exchange or encryption was found in the download
  path; whether any hardware/firmware mode expects encrypted payloads or the standalone
  `encrypt_form` transform remains unverified on hardware.
- **Live validation:** no USB/HID capture, device response, key exchange, or runtime
  trace exists for this report.

## 8. Safety boundary and approval gate

This analysis stayed within a read-only, static-only boundary:

- `DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe` and the other originals
  were read only; the updater SHA-256 remained
  `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c`.
- Payload extraction occurred only under the temporary directory
  `/tmp/opencode/odt-updater`; extracted files were inspected read-only.
- The Windows updater, SFX wrapper, managed executable, and companion DLLs were
  never executed. The SFX `RunProgram` entries were inspected as static text
  only.
- No device was opened, no hardware was accessed, no firmware was flashed, and
  no live device behavior is claimed.
- Any future step that would execute the updater, open a DC04U device, capture
  USB/HID traffic, or flash hardware stops here and requires explicit user
  approval.

## 9. Suggested next static probes (updated)

1. Completed statically: CIL of `odt_api.odt_transmit`, all `odt_cmd_*` methods,
   `message.*`, and `crc32.*` recovered framing, constants, CRC coverage, sequence/
   flag handling, and chunking/padding.
2. Completed statically: `msg_head_type`, `msg_body_type`, `spv_app`, `odt_config`,
   `upload_config`, `bin_file`, `DeviceManagement`, `Hid`, and `main_form` inspection
   recovered the firmware container layout, download sequence, and default constants.
3. Completed statically: raw `odt_hid.dll` export table/imports/disassembly/strings
   mapped all 15 exports and identified interrupt-transfer (`type=3`) read/write,
   512-byte buffers, control setup framing, and libusb backend presence.
4. Remaining only with separate explicit approval: live capture/hardware run to
   validate packet timing, acknowledgement bytes, sequence/flag acceptance, endpoint
   max-packet behavior, reset behavior, and device flash/status semantics. Do not infer
   those from static metadata alone.

## 10. Evidence index (includes updates)

| Evidence ID | Supports |
|---|---|
| `ev_a31948d590f1e531114da794f239472dfab0c725d656807848da7e54d6d8ee9c` | SFX overlay layout and prefix |
| `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db` | Managed PE/CLI identity, framework, metadata tables, resources |
| `ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9` (historical; full scan recreated as `ev_ba358012bba8697de2a0f5b09ab878cdd09a8cd24ddaea2c7015406a157ab404`) | Managed types, methods, messages, CIL, user strings |
| `ev_9cbb5c2d1e1218513bb1b90c60bcac334966ee28553be95605cd9140fd6426fd` | `message`, `odt_api`, `crc32` fields/CIL/constants (complete) |
| `ev_fcdfd0ab3ac74b0201f833b9a161143db3f455f017594e2d735fd2c26de39ecd` | `msg_head_type` and `msg_body_type` field declarations/constructors |
| `ev_5f0b873a0b9ca6536d142625a58f0e38f7920b852f2fd314781ea9a8cd2f799f` | `DeviceManagement`, `Hid`, `spv40_hid`, `spv_app`, `odt_config`, `upload_config`, `bin_file` CIL/fields/constants |
| `ev_7bb38e8a44da96383f4127e21c6fd213eff93abc1a5a15e538d56a5b33f9a55d` | `main_form` fields, methods, download/connect/upload flows, constants |
| `ev_9eb09dc42ecfc17ecb9d2c92c72d2e583f888c05610c8125a45807133907d9e2` | `<PrivateImplementationDetails>` FieldRVA CRC table field |
| `ev_4a6eff461087a0982d144e0217aaa2028da2bcde662830046aaeeace4641b4f9` | `encrypt_form.do_encrypt` body transform |
| `ev_9c324c5df7ddfbe689845ab113e59aa4be51c9090fc7fd88d4073b970dac0c86` | `odt_hid.dll` export table/RVAs |
| `ev_4a8f3c90535921796ee1d1035daa28b99b103e81d152d5341baeb5d65883b650` | `odt_hid.dll` native export inspection summary |
| `ev_7b264074c5efda02e800a3081e51ad745610ce24e305734056da5ff33d70379d` | `odt_hid.dll` PE imports (no libusb DLL import) |
| `ev_c75dd24fce980b3a0b627ba72fcb74ff33967f2f3632e6713fd27f8ee9db2519` | Managed P/Invoke/native-boundary declarations |
| `ev_ae79a78f7ddec4f13807c7e929fed5803479f75e1111aeee98376f3ff9da2557` | `odt_hid.dll` artifact identity/inventory |
| `ev_ff29458ff47d4ee58c1fd3ba5019d9fbf30fa21519782795c8c3bf76f36f15f7` | `LibUsbDotNet.Main.UsbSetupPacket` ctor fields/signature |
| `ev_d377fc65d055bf25e8652656a126867009b6579092b01425733783616f2944e9` | Type/namespace view |
| `ev_b8347e6df47ec14dd869587b106a4aa3001bcd7f4a69729c1571937bc4b0eacf` | User strings view |
| `ev_d41d383517f9b24d556d4a4d326e0fa9f599ee013af5517d5d974bd31ffc7462` | User strings view |
| `ev_64e276a15a4d163403c24eebcea49eca7fa79de162e2d32648ed2275e695716a` | `odt_hid.dll` strings/import context |
