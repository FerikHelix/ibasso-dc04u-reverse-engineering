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

The field names establish the intended message layout, but numeric values,
field encodings, byte order, padding, CRC polynomial/coverage, and the wire
framing were not recovered. The static `ack cmd error` and `ack status error`
strings indicate that the updater expects command/status acknowledgements; they
do not reveal the acknowledgement frames or prove any live exchange.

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

## 5. Static findings ledger

| Area | Static finding | Classification |
|---|---|---|
| SFX package | 7-Zip SFX overlay at `393728`, 7z stream at `394094`, 124 files, main managed executable + native DLL | Observed |
| Managed app | .NET Framework 4.6.1, PE32 x86 IL-only, `spv40_odt`, 46 types / 221 methods / 395 user strings / 34 P/Invoke declarations / 6 resources | Observed metadata |
| Native bridge | `odt_hid.dll`, 15 `spv40_*` exports, libusb strings, 13 managed P/Invoke imports | Observed metadata/exports |
| Command surface | 15 `odt_cmd_*` methods, `odt_init`/`odt_transmit`, `msg_head_type`/`msg_body_type` field names | Observed declarations; control flow inferred |
| Upload flow | UI/ack strings imply download handshake, write/read, jump, and reboot expectations | Inferred from strings/CIL; not observed live |
| Encryption form | 32-byte block bit-plane transpose plus chained XOR with caller-supplied 32-bit key | Observed CIL semantics; not executed |
| Live protocol | Frame values, command codes, ACK contents, key exchange, VID/PID, device behavior | Unknown |

## 6. Open protocol unknowns

- **Wire framing and message encoding:** exact sizes, signedness, endianness,
  packing/padding, and serialization of `msg_head_type` and `msg_body_type` are
  unresolved. Field order and names are known, but no capture or complete
  transmit-method trace pins down the byte layout.
- **Command constants and sequence/flag rules:** exact numeric values for
  `magic`, each command code, `flag`, and `seq` initialization/increment rules
  are not established. `MSG_CMD_*` string names are visible, but numeric mapping
  is unverified.
- **CRC details:** the `crc32` type and a static `CRC32/MPEG-2` UI label exist,
  but whether that algorithm is used for `msg_head_type.crc`/`msg_body_type.crc`,
  what byte ranges are covered, and initialization/finalization rules remain
  unknown.
- **Device acknowledgements and status codes:** static text mentions
  `ack cmd error` and `ack status error:{0}`, but the acknowledgement packet
  format, status codes, retry/timeout behavior, and handshake response are
  unknown absent a capture.
- **Key handling:** the managed app uses a user-entered hex key for the
  standalone encryption form. Whether any key is shared with the device, whether
  the updater transmits encrypted or plaintext firmware, and whether the form
  transform is used during a firmware download are unverified.
- **USB/HID details:** exact VID/PID values, HID report ID and length, endpoint
  and interface selection, and the requests issued through
  `spv40_control_transfer` are not established by the inspected declarations
  alone. Strings containing `VID_`/`PID_` and export names are static clues only.
- **Device-side behavior:** the updater-side command model does not establish how
  the DC04U firmware handles the commands, flash addressing, RAM execution, or
  errors.
- **Live status:** no USB/HID capture, device acknowledgement, key exchange, or
  runtime trace exists for this report.

## 7. Safety boundary and approval gate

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

## 8. Suggested next static probes

1. Inspect the CIL of `odt_api.odt_transmit`, each `odt_cmd_*` method, and
   `crc32` to recover message packing, numeric command constants, sequence/flag
   handling, and CRC coverage — still without executing the binary.
2. Inspect `msg_head_type`, `msg_body_type`, `spv_app`, `odt_config`, and
   `upload_config` field definitions and managed config load/save methods to
   determine default serialization and configuration schema.
3. Disassemble the 15 `odt_hid.dll` exports in REA to map each export to libusb
   calls, report lengths, timeouts, and error handling.
4. Inspect `DeviceManagement`, `Hid`, `spv40_hid`, and `app_info_edit` for
   VID/PID matching, interface claim logic, and flash type/width handling.
5. Only after separate explicit approval, consider a live capture or hardware
   run to validate packet sequencing, acknowledgement bytes, timing, and key
   handling; do not infer those from static metadata alone.

## 9. Evidence index

| Evidence ID | Supports |
|---|---|
| `ev_a31948d590f1e531114da794f239472dfab0c725d656807848da7e54d6d8ee9c` | SFX overlay layout and prefix |
| `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db` | Managed PE/CLI identity, framework, metadata tables, resources |
| `ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9` | Managed types, methods, messages, CIL, user strings (parent) |
| `ev_4a6eff461087a0982d144e0217aaa2028da2bcde662830046aaeeace4641b4f9` | `encrypt_form.do_encrypt` body transform |
| `ev_d377fc65d055bf25e8652656a126867009b6579092b01425733783616f2944e9` | Type/namespace view |
| `ev_b8347e6df47ec14dd869587b106a4aa3001bcd7f4a69729c1571937bc4b0eacf` | User strings view |
| `ev_d41d383517f9b24d556d4a4d326e0fa9f599ee013af5517d5d974bd31ffc7462` | User strings view |
| `ev_c75dd24fce980b3a0b627ba72fcb74ff33967f2f3632e6713fd27f8ee9db2519` | Managed P/Invoke and native-boundary declarations |
| `ev_9c324c5df7ddfbe689845ab113e59aa4be51c9090fc7fd88d4073b970dac0c86` | `odt_hid.dll` exports and export name |
| `ev_64e276a15a4d163403c24eebcea49eca7fa79de162e2d32648ed2275e695716a` | `odt_hid.dll` strings and imports |
