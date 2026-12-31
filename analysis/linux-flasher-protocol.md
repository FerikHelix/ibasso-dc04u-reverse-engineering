# Linux Flasher Protocol Recovery Report

## Scope and method

This report consolidates the static recovery of the DC04U updater upload protocol
from `DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe` and its extracted native
bridge. It is sufficient to describe the wire format, command sequence, and USB
transport observed in the Windows updater without executing any Windows code.

**Static-only boundary:** the original artifacts were read only; the updater, SFX
wrapper, managed executable, and DLLs were never executed; no USB/HID device was
opened, no traffic was captured, and no hardware was flashed. Packet examples below
are derived from recovered code and verified locally with the recovered CRC table,
not captured from a device. Statements are labeled **Observed** (directly read from
bytes/metadata/disassembly), **Inferred** (read from control flow or field use), or
**Unknown** (requires execution or hardware).

## Source hashes and artifacts

| Artifact | Size | SHA-256 |
|---|---:|---|
| `DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe` (original) | 5,878,379 | `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c` |
| `DC04U_3.76_firmware/DC04U_V3.76.bin` (firmware image) | 621,008 | `fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed` |
| `DC04U_3.76_firmware/README.pdf` | — | `2ebaf17f8adafad3c9c215505d32fd2b0ee9c118b40c52f62e96ccf4e0cf89ac` |
| Extracted `/tmp/opencode/odt-updater/odt_usb_earphone.exe` | 822,272 | `f690cae151e6bdf074367c92fe47cb5da1b93a205b1bc1b605eecda0d88dd6df` |
| Extracted `odt_usb_earphone.exe.config` | 18,072 | `e8182a1cc078bab8de73d1cb03cf355a6cb89c084273f7571b2cf5a4c3292658` |
| Extracted `odt_hid.dll` | 136,192 | `7b3a711b4203a0c1c21133ccc2f765e6781cf8bf9db3a692787c3fd6d664e6b5` |
| Extracted `HidLibrary.dll` | 40,960 | `10e345d7778cd872062f02ce56e28b0f4e20b799350436c8fdd5823f0e8e897a` |
| Extracted `LibUsbDotNet.LibUsbDotNet.dll` | 156,672 | `b6de87ff6fdde6d0a245ef37fe81fac49523c35115c61bc002e4935d99875508` |

The extracted files live only under `/tmp/opencode/odt-updater/`. The original updater
hash was rechecked after inspection and is unchanged.

## Evidence IDs and key offsets

| Evidence ID | Subject / projected use |
|---|---|
| `ev_a31948d590f1e531114da794f239472dfab0c725d656807848da7e54d6d8ee9c` | SFX overlay and archive layout |
| `ev_c1ef7e92abb2e4fb72b70d41a98e05e2069f3d0dfb8099cd72fecca96abb08db` | Managed PE/CLI identity, metadata tables, resources |
| `ev_d090a255973d1c5715afbddc92ad0447ee0cf9c200257f0a9ac017d861738be9` | Historical managed full scan (recreated as `ev_ba358012bba8697de2a0f5b09ab878cdd09a8cd24ddaea2c7015406a157ab404`) |
| `ev_ba358012bba8697de2a0f5b09ab878cdd09a8cd24ddaea2c7015406a157ab404` | Full managed artifact scan |
| `ev_9cbb5c2d1e1218513bb1b90c60bcac334966ee28553be95605cd9140fd6426fd` | `message`, `odt_api`, `crc32` complete members/CIL/constants |
| `ev_fcdfd0ab3ac74b0201f833b9a161143db3f455f017594e2d735fd2c26de39ecd` | `msg_head_type`, `msg_body_type` field declarations |
| `ev_5f0b873a0b9ca6536d142625a58f0e38f7920b852f2fd314781ea9a8cd2f799f` | `DeviceManagement`, `Hid`, `spv40_hid`, `spv_app`, `odt_config`, `upload_config`, `bin_file` |
| `ev_7bb38e8a44da96383f4127e21c6fd213eff93abc1a5a15e538d56a5b33f9a55d` | `main_form` fields, methods, download/connect/upload flows |
| `ev_9eb09dc42ecfc17ecb9d2c92c72d2e583f888c05610c8125a45807133907d9e2` | `<PrivateImplementationDetails>` FieldRVA CRC table |
| `ev_c75dd24fce980b3a0b627ba72fcb74ff33967f2f3632e6713fd27f8ee9db2519` | Managed P/Invoke/native-boundary declarations |
| `ev_4a6eff461087a0982d144e0217aaa2028da2bcde662830046aaeeace4641b4f9` | `encrypt_form.do_encrypt` transform (not used by download) |
| `ev_9c324c5df7ddfbe689845ab113e59aa4be51c9090fc7fd88d4073b970dac0c86` | `odt_hid.dll` export table/RVAs |
| `ev_4a8f3c90535921796ee1d1035daa28b99b103e81d152d5341baeb5d65883b650` | Native export inspection summary |
| `ev_7b264074c5efda02e800a3081e51ad745610ce24e305734056da5ff33d70379d` | Native PE imports (three CRT/Win32 DLLs; no libusb DLL) |
| `ev_ae79a78f7ddec4f13807c7e929fed5803479f75e1111aeee98376f3ff9da2557` | Native artifact identity/inventory |
| `ev_ff29458ff47d4ee58c1fd3ba5019d9fbf30fa21519782795c8c3bf76f36f15f7` | `LibUsbDotNet.Main.UsbSetupPacket` layout |
| `ev_64e276a15a4d163403c24eebcea49eca7fa79de162e2d32648ed2275e695716a` | Native strings/import context |
| `ev_d377fc65d055bf25e8652656a126867009b6579092b01425733783616f2944e9` | Managed type/namespace view |
| `ev_b8347e6df47ec14dd869587b106a4aa3001bcd7f4a69729c1571937bc4b0eacf`, `ev_d41d383517f9b24d556d4a4d326e0fa9f599ee013af5517d5d974bd31ffc7462` | Managed user-string views |

Key file offsets used below (managed offsets are PE file offsets; native offsets are
file offsets corresponding to export RVAs):

| Location | File offset |
|---|---:|
| `message.msg_create` | `35464` (`0x8A88`) |
| `message.msg_head_to_array` | `35676` (`0x8B5C`) |
| `message.msg_body_to_array` | `35992` (`0x8C98`) |
| `message.msg_to_array` | `36124` (`0x8D1C`) |
| `message.msg_recv_handler` | `36220` (`0x8D7C`) |
| `odt_api.odt_transmit` | `37392` (`0x9210`) |
| `odt_api..ctor` | `40747` (`0x9F2B`) |
| `crc32.crc_calcu` | `6348` (`0x18CC`) |
| `crc32.crc_calcu_mpeg2` | `6280` (`0x1888`) |
| `crc32..cctor` / static CRC table | `6116` (`0x17E4`) / `0x85C80` |
| `spv_app.try_decode` | `40976` (`0xA010`) |
| `main_form.btn_download_Click` | `17828` (`0x45A4`) |
| `main_form.my_bgw_download_DoWork` | `18792` (`0x4968`) |
| `main_form.my_bgw_download_RunWorkerCompleted` | `21572` (`0x5444`) |
| `main_form.main_form_Load` | `14580` (`0x38F4`) |
| `main_form.main_form_FormClosing` | `15304` (`0x3BC8`) |
| `main_form..ctor` (VID/PID/data-slice defaults) | `13284` (`0x33E4`) |
| `odt_connect` | `33960` (`0x84A8`) |
| `odt_write_flash` | `34092` (`0x852C`) |
| `get_old_firmware_time` | `16840` (`0x41C8`) |
| `odt_hid.dll` export RVA range | `0x14330..0x14870` (`file 0x13730..0x13C70`) |
| `odt_hid.dll` interrupt-transfer helper `0x50C0`/`0x4EB0` | RVA, statically disassembled |
| `odt_hid.dll` libusb open helper `0x1CA0` | RVA, statically disassembled |

## Observed / inferred / unknown ledger

| Item | Classification | Evidence |
|---|---|---|
| Frame magic `0x58585542` (`BUXX`), 14-byte LE header, optional body + 4-byte LE body CRC | Observed | CIL in `ev_9cbb5c2d1e1218513bb1b90c60bcac334966ee28553be95605cd9140fd6426fd`, `ev_fcdfd0ab3ac74b0201f833b9a161143db3f455f017594e2d735fd2c26de39ecd` |
| Command type bits `0x0100` request / `0x0200` response / `0x0300` notification | Observed | `message` constants, `ev_9cbb5c2d1e1218513bb1b90c60bcac334966ee28553be95605cd9140fd6426fd` |
| Numeric request/response command codes for all 15 `odt_cmd_*` methods | Observed | `odt_api` CIL and constants, `ev_9cbb5c2d1e1218513bb1b90c60bcac334966ee28553be95605cd9140fd6426fd` |
| Header CRC = CRC-32/ISO-HDLC over header bytes `0..9`; body CRC over content only | Observed | `msg_create`/`msg_recv_handler`, `crc32`, verified table bytes |
| `crc_calcu_mpeg2` is a separate displayed-file checksum, not the wire CRC | Observed | `crc32` CIL and caller context |
| Acquisition sequence: open, claim 0, init, handshake, optional reads, per-section write, end/reboot | Observed | `main_form` CIL (`ev_7bb38e8a44da96383f4127e21c6fd213eff93abc1a5a15e538d56a5b33f9a55d`) and `odt_api` CIL |
| Request `seq=0` always; request `flag=1` only for handshake, else `0` | Observed static behavior; device acceptance unknown | `odt_api`, `odt_api..ctor` CIL |
| Bootrom VID/PID `0x0666:0x0888`, interface `0`, IN `0x81`, OUT `0x02`, 512-byte packets | Observed | `main_form..ctor`/`DoWork`, P/Invoke calls |
| Native read/write use interrupt transfer type `3`, no HID report-ID prefix | Observed | `odt_hid.dll` disassembly at `0x50C0`/`0x4EB0` |
| Firmware `SPV@` container parsing, raw section payloads, 256-byte chunks | Observed | `spv_app.try_decode`, `odt_write_flash`, `DoWork` |
| Device response payload bytes, status-code semantics, sequence/flag echo, timing | Unknown | No capture/device |
| Endpoint `wMaxPacketSize` and whether device returns full 512-byte reports | Unknown | Static code only |
| Linux kernel-driver detach/claim behavior, udev permissions | Unknown | Windows-only native bridge; no Linux test |
| Normal-mode reset effect, normal-mode VID/PID, need for reset before bootrom entry | Unknown | Static reset calls only |
| Flash erase/program timing, status-register semantics, area-descriptor third field meaning | Unknown | Not implemented/observed in updater |
| Live write/readback integrity and error recovery | Unknown | No device access |

## Wire protocol

### Frame layout

All multi-byte values are little-endian.

| Offset | Size | Field | Notes |
|---:|---:|---|---|
| 0 | 4 | Magic | `0x58585542` -> bytes `42 55 58 58` |
| 4 | 2 | Command | `0x0100 \| low_cmd` for requests, `0x0200 \| low_cmd` for expected responses |
| 6 | 1 | Sequence | Managed side always sends `0` |
| 7 | 1 | Flag | `1` for handshake, `0` for all other commands |
| 8 | 2 | Body length | Payload length in bytes, `0` for bodyless messages |
| 10 | 4 | Header CRC | CRC-32/ISO-HDLC over header bytes 0..9 only |
| 14 | N | Body content | Present only when `length > 0`, raw bytes |
| 14+N | 4 | Body CRC | Present only when `length > 0`; CRC-32/ISO-HDLC over content bytes only |

Total serialized length is `14` bytes when `length == 0`, otherwise `14 + N + 4`.
The 14-byte header and body CRC are part of the application message; USB packet
padding is separate and has no length field.

### CRC algorithm

`crc32.crc_calcu` implements reflected CRC-32/ISO-HDLC (Poly `0x04C11DB7`, reflected
poly `0xEDB88320`, init `0xFFFFFFFF`, xorout `0xFFFFFFFF`), matching Python
`zlib.crc32(data) & 0xffffffff`.

```text
crc = 0xffffffff
for byte in data:
    crc = (crc >> 8) ^ table[(crc ^ byte) & 0xff]
return (~crc) & 0xffffffff
```

The 256-entry table is stored at executable file offset `0x85C80` (1024 bytes) and
was checked byte-for-byte against the standard reflected IEEE table
(`0x00000000, 0x77073096, 0xEE0E612C, 0x990951BA, ...`).

Test vectors:

| Input | CRC-32 (hex) | Serialized LE |
|---|---:|---|
| ASCII `123456789` | `0xCBF43926` | `26 39 f4 cb` |
| Handshake header 10 bytes `42555858100100010000` | `0xE88DB56D` | `6d b5 8d e8` |
| Set-flash-write-area request header 10 bytes `42555858200100001000` | `0xA7F7CAA6` | `a6 ca f7 a7` |
| `set_flash_write_area(0x48000000, 354486, 256)` body (16 bytes) | `0x3AAF421A` | `1a 42 af 3a` |
| Bytes `0x00..0xFF` (256-byte sample write body) | `0x29058C73` | `73 8c 05 29` |

`crc_calcu_mpeg2` (CRC-32/MPEG-2, initial `0xFFFFFFFF`, no final complement) is used
only for displayed binary-file checksums and is not used for message header/body CRC.

### Command table

Managed methods call `msg_create(cmd, seq=0, flag, body)`, then `odt_transmit` and
check the response command. Response `seq` and `flag` are parsed but never validated.

| Operation | Request | Expected response | Flag | Request body | Timeout |
|---|---:|---:|---:|---|---:|
| Handshake | `0x0110` | `0x0210` | 1 | empty | 500 ms |
| Set flash write area | `0x0120` | `0x0220` | 0 | 16 bytes (below) | `min(30000, (len/4096)*100 + 500)` ms |
| Write flash data | `0x0121` | `0x0221` | 0 | raw chunk bytes | 1000 ms |
| Set flash read area | `0x0122` | `0x0222` | 0 | 16 bytes (below) | 1000 ms |
| Read flash data | `0x0123` | `0x0223` | 0 | empty | 1000 ms |
| End and reboot | `0x0124` | `0x0224` | 0 | empty | 1000 ms |
| Read flash ID | `0x0125` | `0x0225` | 0 | empty | 1000 ms |
| Read flash status | `0x0126` | `0x0226` | 0 | empty | 1000 ms |
| Write flash status | `0x0127` | `0x0227` | 0 | `u32 LE` (4 bytes) | 1000 ms |
| Set RAM write area | `0x0128` | `0x0228` | 0 | 16 bytes (below) | 1000 ms |
| Write RAM data | `0x0129` | `0x0229` | 0 | raw bytes | 1000 ms |
| Set RAM read area | `0x012A` | `0x022A` | 0 | 16 bytes (below) | 1000 ms |
| Read RAM data | `0x012B` | `0x022B` | 0 | empty | 1000 ms |
| RAM jump | `0x012C` | `0x022C` | 0 | `u32 LE` address (4 bytes) | 1000 ms |
| Switch flash | `0x012F` | `0x022F` | 0 | concatenation of two byte arrays | 1000 ms |

Area-descriptor body (16 bytes): `addr:u32 LE`, `size:i32 LE`, `unit:i32 LE`
(observed passed value `256`), followed by four zero bytes.

Response checks:

- Every method requires the expected response command; a mismatch returns failure.
- `odt_cmd_handshake` returns the response body through an out parameter, but
  `odt_connect` only checks the zero/nonzero return code.
- `odt_cmd_write_flash_data` additionally requires response body `content[0] == 0`;
  otherwise it logs `ack status error` and returns `-1`. The exact body length and
  other status bytes on real hardware are not known.
- Read commands return the first `head.length` content bytes; read flash ID/status
  use the first four bytes as `u32 LE`. No other command checks response body bytes.

### Concrete packet examples

All examples are serialized messages before USB 512-byte zero padding.

1. **Handshake request** (`cmd=0x0110`, `seq=0`, `flag=1`, `length=0`):

```text
header 42 55 58 58 10 01 00 01 00 00 6d b5 8d e8
total 42 55 58 58 10 01 00 01 00 00 6d b5 8d e8   (14 bytes)
```

`odt_transmit` writes this as one 512-byte packet: the 14 bytes above followed by
498 zero bytes.

2. **Set flash write area for the V3.76 CPU section**
   (`addr=0x48000000`, `size=354486`, `unit=256`, `cmd=0x0120`, `seq=0`, `flag=0`):

```text
header 42 55 58 58 20 01 00 00 10 00 a6 ca f7 a7
body   00 00 00 48 b6 68 05 00 00 01 00 00 00 00 00 00
bodyC  1a 42 af 3a
total 42 55 58 58 20 01 00 00 10 00 a6 ca f7 a7
      00 00 00 48 b6 68 05 00 00 01 00 00 00 00 00 00 1a 42 af 3a   (34 bytes)
```

Zero-padded to 512 bytes on USB.

3. **Write flash data sample** (`cmd=0x0121`, `seq=0`, `flag=0`, body bytes
   `0x00..0xFF`, length `0x0100`):

```text
header 42 55 58 58 21 01 00 00 00 01 c4 3b 6e 51
body   00 01 02 03 ... fe ff                 (256 bytes)
bodyC  73 8c 05 29
total  42 55 58 58 21 01 00 00 00 01 c4 3b 6e 51
       00 01 02 03 ... fe ff 73 8c 05 29      (274 bytes)
```

Zero-padded to 512 bytes on USB.

## USB transport

Recovered from `main_form` CIL, `spv40_hid` P/Invoke declarations, and native
`odt_hid.dll` disassembly (`ev_7bb38e8a44da96383f4127e21c6fd213eff93abc1a5a15e538d56a5b33f9a55d`, `ev_c75dd24fce980b3a0b627ba72fcb74ff33967f2f3632e6713fd27f8ee9db2519`, `ev_4a8f3c90535921796ee1d1035daa28b99b103e81d152d5341baeb5d65883b650`, `ev_7b264074c5efda02e800a3081e51ad745610ce24e305734056da5ff33d70379d`):

- **Device identity:** bootrom/default `VID=0x0666` (`1638`), `PID=0x0888` (`2184`)
  from `main_form..ctor`. The design document's example `0661:0883` does not match
  the recovered updater constants; this report records `0x0666:0x0888` as observed.
- **Interface:** `spv40_usb_claim_interface(handle, 0)` -> interface `0`.
- **Endpoints:** `odt_init(..., endpoint_in=129, endpoint_out=2)` -> IN `0x81`,
  OUT `0x02`.
- **Transfer type:** both `spv40_hid_read` and `spv40_hid_write` call the same native
  helper `0x50C0` -> `0x4EB0` with type constant `3`, i.e. libusb interrupt transfer,
  not bulk. The bridge does not prepend a HID report ID; the buffer and length are
  passed through unchanged.
- **Buffer and packetization:** `odt_api.usb_pack_size = 512`. Writes split the
  serialized message into 512-byte chunks, zero-padding the final chunk to 512 bytes.
  The managed write call passes 512-byte buffer and length with a 1000 ms timeout;
  actual transferred length is ignored. Reads allocate 512 bytes and call with a
  10000 ms timeout; the managed caller feeds all 512 buffer bytes into the parser
  regardless of returned actual length, looping until a complete CRC-valid
  frame is received or the overall command timeout expires.
- **Settings:** write timeout per USB call 1000 ms; read timeout per USB call
  10000 ms; command deadlines are the table values above.
- **Native open/claim sequence:** `spv40_usb_init` -> enumerate -> open first device
  matching VID/PID (`spv40_usb_open_with_pid_vid(out_handle, vid, pid)`; note
  VID argument precedes PID) -> claim interface 0 -> `odt_init` -> transfers ->
  `spv40_usb_close` -> `spv40_usb_deinit` at application close. Open is retried up
  to roughly 50 times with 100 ms sleeps in the download worker.
- **Native libusb:** the DLL statically embeds libusb 1.0 (WinUSB/libusbK/UsbDk/
  libusb0 backend strings) and imports only CRT/Win32 DLLs. The exported wrappers do
  not call `libusb_detach_kernel_driver` or `libusb_set_auto_detach_kernel_driver`;
  a Linux implementation must handle kernel driver binding/detach itself (`usbhid`
  may claim the interface). This is an implementation requirement, not observed
  Windows runtime behavior.
- **Control-transfer helper:** `spv40_control_transfer` builds an 8-byte standard
  setup header `(bmRequestType, bRequest, LE wValue, LE wIndex, LE wLength)` plus
  OUT payload and returns 0 or a negative libusb error. No managed call site was
  found in the inspected normal download flow.

### Normal-mode reset branch (static)

In `my_bgw_download_DoWork`, if the selected `VID_xxxx&PID_yyyy` is not the bootrom
`0x0666:0x0888`, the updater attempts a pre-open reset path before retrying bootrom
enumeration:

- Optional LibUsbDotNet path: `UsbDeviceFinder(vid, pid)` -> `OpenUsbDevice` ->
  control transfer `bmRequestType=0x40`, `bRequest=0x0F`, `wValue=0`, `wIndex=0`,
  `wLength=0` -> close.
- Legacy HID path `ReadAndWriteToDevice(vid, pid, 0)`: opens the HID path matching
  VID/PID and writes an output report with bytes `4B 01 FF`, then closes.

The exact device effect of these requests, the normal-mode VID/PID, and whether the
DC04U must be reset to enter `0x0666:0x0888` are **Unknown**; no hardware was used.

## Ordered flash sequence

For `DC04U_V3.76.bin` (`SPV@` tag `0x40565053` at offset 4, user flag
`0x4F414D41` matching new format `(flag & 0xFFFFFF00) == 0x4F414D00`, descriptor
count 4 at offset 28, descriptors from offset 32 stride 16):

| Descriptor | Address | Size | Data slice (`addr & 0xFFFFFF`) |
|---|---|---:|---:|
| `CPU` | `0x48000000` | 354,486 | file offset `0` |
| `MOD` | `0x48080000` | 96,720 | file offset `0x80000` |
| `PBK` | `0x48098000` | 0 | skipped |
| `EXT` | `0x48098000` | 0 | skipped |

Derived message counts (static arithmetic only; no device write):

- `CPU`: 354,486 / 256 = 1,384 full chunks plus 1 last chunk of 182 bytes =
  **1,385** `write_flash_data` requests.
- `MOD`: 96,720 / 256 = 377 full chunks plus 1 last chunk of 208 bytes =
  **378** `write_flash_data` requests.
- Total: **1,763** write-data requests across 2 non-empty sections.

Order of operations in the updater's normal download flow:

1. Load/parse selected firmware through `spv_app.try_decode` (reject files under 4096
   bytes; require `SPV@` tag at offset 4; no decryption or payload transformation).
2. Initialize native libusb context; open bootrom `0x0666:0x0888` with retries;
   claim interface 0; initialize `odt_api` with IN `0x81`/OUT `0x02`.
3. Send handshake request `0x0110` (flag 1, seq 0, empty body, 500 ms timeout);
   require response command `0x0210`.
4. Optional diagnostic pre-read (`get_old_firmware_time`, failures only log warnings):
   set flash read area `(0x48000000, 96, 256)`, read flash data, validate `SPV@` at
   offset 4 and new-format user flag, then issue two more set/read pairs at the build
   date/time addresses from the header (`offset 20` and `offset 24` in new format) to
   read 64 bytes each. This does not affect the write path.
5. For each non-empty descriptor in file order (`CPU`, then `MOD`):
   - Send `set_flash_write_area` request `0x0120` with 16-byte body
     `(addr, size, 256, 0)` and timeout
     `min(30000, (size/4096)*100 + 500)` ms; require response `0x0220`.
   - Slice `data` into 256-byte chunks in order (final chunk may be shorter) and send
     each as `write_flash_data` request `0x0121` with raw chunk bytes as body and
     1000 ms timeout; require response `0x0221` and response content byte 0 equal to
     `0`.
   - On any command or status failure, stop immediately, return failure, and do not
     send end-and-reboot. No automatic retry or readback verification exists in this
     path.
   - Note: the normal download path does not issue flash-ID, status-register,
     read-flash verification, RAM, or switch-flash commands even though `odt_api`
     defines them; the only acknowledgement validation is the response command plus
     write-data status byte 0.
6. After all sections succeed, send `end_and_reboot` request `0x0124` (flag 0,
   seq 0, empty body, 1000 ms timeout) and require response `0x0224`.
7. Close the native device handle; application exit calls `spv40_usb_deinit`.

The updater's optional UI integrity-check path can recompute CRC-32/MPEG-2 source
checksums and rewrite metadata/header fields in the input file on disk. It does not
alter section payload bytes during normal download. A Linux flasher must not reproduce
that source-file rewrite side effect.

## Failure and acknowledgement assumptions

- **Transport errors:** a nonzero/negative `spv40_hid_write` result aborts the command;
  a read returning `LIBUSB_ERROR_TIMEOUT` (`-7`) continues until the overall command
  deadline, while other negative read errors abort. Managed `odt_transmit` returns
  `0` success, `-1` write failure, `-2` read error, `-3` timeout, `-4` exception.
- **Parser behavior:** receive state machine validates magic bytes, little-endian
  fields, header CRC over bytes 0..9, and body CRC over content. Invalid partial data
  resets/resynchronizes; only a complete CRC-valid frame is accepted. For responses
  with `length == 0`, the 14-byte header completes immediately.
- **Acknowledgement assumptions (not live-verified):** each request is expected to be
  answered by a single valid message with the corresponding `0x02xx` command; only
  write-data response content byte 0 is checked for zero status. It is **Unknown**
  whether the device always returns the same sequence/flag values, always provides a
  one-byte status body, or emits notifications (`0x0300`). No retry policy is encoded
  in the managed download path beyond initial device-open retries.
- **Safety implication:** because opcode/status behavior and hardware timing are not
  live-verified, a Linux implementation should treat any mismatch, unexpected length,
  timeout, or malformed CRC as failure and stop without issuing `end_and_reboot` or
  retrying writes blindly.

## Exact limitations and remaining unknowns

1. **No runtime or hardware evidence:** no device enumeration, USB/HID traffic capture,
   firmware write, reset attempt, or post-flash boot was performed. All ACK payloads,
   status codes, timing, and recovery behavior remain unknown.
2. **Endpoint descriptors unknown:** `wMaxPacketSize` for `0x81`/`0x02`, device
   descriptor bcdUSB/class behavior, and whether interrupt reads return shorter than
   512 bytes are not recovered. The managed code assumes 512-byte buffers and ignores
   actual read length.
3. **Linux USB permissions/driver binding unknown:** `odt_hid.dll` uses Windows libusb
   backends; no Linux udev rule or kernel-detach behavior was tested. The design's
   `0661:0883` example is not supported by recovered updater constants; recorded
   values are `0x0666:0x0888`.
4. **Normal-mode reset unknown:** the legacy `4B 01 FF` HID output report and
   `0x40/0x0F` control request are statically present, but their device-side effect,
   normal-mode VID/PID, required delays, and bootrom entry conditions are unknown.
5. **Flash geometry and status semantics unknown:** the meaning of the third field
   (`256`) in area descriptors, erase/program timing, status register semantics, flash
   ID values, address wrap behavior, and readback verification are not established by
   the updater's normal write path.
6. **Encryption:** no encryption, decryption, key exchange, or payload transform occurs
   in the recovered download path; section bytes are sent raw. Whether any separate
   firmware/hardware mode expects the standalone `encrypt_form` transform was not
   verified.
7. **Hardware safety:** any attempt to open a DC04U, capture traffic, test reset
   requests, or flash firmware requires explicit user approval and should be done
   separately from this static analysis.
