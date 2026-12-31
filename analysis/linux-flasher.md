# DC04U Linux Flasher

`tools/dc04u_linux_flash.py` is a native Linux CLI for flashing DC04U `SPV@`
firmware over USB using the upload protocol recovered statically from the
official Windows updater (`analysis/linux-flasher-protocol.md`,
`analysis/updater-protocol.md`). It uses only the Python 3 standard library plus
the system `libusb-1.0` shared library loaded with `ctypes`; there are no pip
dependencies and no network access.

> **Hardware validation status:** this tool and its tests use deterministic
> fake transports only. The protocol was recovered statically from the updater
> binaries; no live USB device was opened, no traffic was captured, and no
> hardware flashing has been validated. Live behavior (ack payloads/status
> codes, timing, endpoint packet sizes, and normal-mode reset effect) remains
> **unknown**. Flashing is destructive and can brick the device. Keep the
> original `DC04U_3.76_firmware/DC04U_V3.76.bin` available for recovery, and
> obtain explicit approval before any live hardware run.

## Requirements and permissions

- **Python 3** (standard library only; the tool was tested with Python 3.13).
- **System `libusb-1.0` shared library** (`libusb-1.0.so.0` on Linux). The tool
  searches via `ctypes.util.find_library("usb-1.0")` and common library paths and
  prints an install-guidance error (`libusb-1.0-0`, `libusb1`, or `libusb`)
  when it is missing. `--help` and fake-transport tests do not load libusb.
- **USB permissions:** libusb must be able to open the device and claim
  interface `0`. Without permission the tool reports a clear permission/claim
  error with udev/group/sudo guidance and performs no write.

### udev rule install (recommended)

Install the supplied rule for both matching VID/PID pairs (bootrom and
documented normal mode):

```bash
sudo install -m 0644 udev/99-dc04u.rules /etc/udev/rules.d/99-dc04u.rules
sudo udevadm control --reload-rules
sudo udevadm trigger
sudo usermod -aG plugdev "$USER"   # then log out and back in
```

The rule sets `MODE="0660", GROUP="plugdev"` for:

- `0666:0888` - recovered updater bootrom target.
- `0661:0883` - normal-mode VID/PID documented for the DC04U (README evidence);
  the normal-mode reset branch's effect is inferred/unknown.

Alternatively, run the flash command with sufficient privileges (for example
`sudo`) if group membership is not convenient. The tool detaches an active
kernel driver (such as `usbhid`) from interface `0` before claiming it, then
releases/re-attaches/cleans up on close and on error paths. Release/re-attach
is best-effort: a failure is reported as a warning (the device may need a
replug to rebind its kernel driver) rather than silently ignored.

## Usage

```text
python3 tools/dc04u_linux_flash.py --list [--json]
python3 tools/dc04u_linux_flash.py --firmware PATH --dry-run [--device BUS:ADDRESS] [--json]
python3 tools/dc04u_linux_flash.py --firmware PATH [--device BUS:ADDRESS] [--yes]
        [--expected-sha256 HEX] [--timeout SECONDS] [--retries N]
        [--no-reset] [--json]
```

Options:

- `--list` - enumerate matching devices with bus, address, VID/PID, and mode
  (`bootrom` `0666:0888` or `normal` `0661:0883`). No device is opened/written.
- `--device BUS:ADDRESS` - explicit device selection (decimal bus/address from
  `--list`); required when multiple matching devices are present.
- `--firmware PATH` - required for dry-run/flash; validated before any transport
  is created. Missing, malformed, truncated, too-small, bad-checksum, or
  no-section images are refused; the input file is only read and never modified.
- `--dry-run` - validate the image, select the target, and print the image
  digest/size, sections, and protocol plan. No device is opened and no writes
  are sent.
- `--yes` - explicit non-interactive confirmation. Without `--yes`, interactive
  confirmation requires a TTY and the exact answer `yes` after showing the
  target, firmware SHA-256/size, sections, and warning; missing TTY or declined
  confirmation exits non-zero with no writes.
- `--expected-sha256 HEX` - optional 64-hex SHA-256 pin for the firmware image.
- `--timeout SECONDS` - bounded normal-mode reset/bootrom re-enumeration poll
  timeout (default `5`, max `60`).
- `--retries N` - bounded extra read attempts on USB timeout per command
  (`0..5`, default `0`). Rejections, malformed frames, and disconnects always
  fail immediately; requests are never retransmitted blindly.
- `--no-reset` - refuse a selected normal-mode device instead of attempting the
  recovered reset branch; select the `0666:0888` bootrom device directly.
- `--json` - machine-readable output (list, dry-run, flash result, and errors).

Exit codes: `0` success, `1` validation/hardware/protocol/confirmation error,
`2` CLI usage error (argparse). Errors are printed without tracebacks.

### List devices

```bash
python3 tools/dc04u_linux_flash.py --list
```

If no matching device is present, the tool exits non-zero without writing and
lists the available devices. When multiple devices match, `--list` still exits
`0` and prints every matching device (with bus/address) so you can choose one
for `--device BUS:ADDRESS`; `--list` cannot be combined with `--device`. JSON
form: `python3 tools/dc04u_linux_flash.py --list --json`.

### Dry-run (no writes)

Validate and plan against the original V3.76 image (after `--list` gives the
bus/address):

```bash
python3 tools/dc04u_linux_flash.py \
  --device 1:3 \
  --firmware DC04U_3.76_firmware/DC04U_V3.76.bin \
  --expected-sha256 fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed \
  --dry-run
```

This validates the `SPV@` container/checksums via `tools/dc04u_firmware.py`,
shows the target and planned handshake, set-write-area, 256-byte write-data
chunks, and end/reboot steps, and sends no USB write commands.

### Flash

Interactive confirmation (shows target + firmware SHA-256/size, then prompts for
`yes`):

```bash
python3 tools/dc04u_linux_flash.py \
  --device 1:3 \
  --firmware DC04U_3.76_firmware/DC04U_V3.76.bin \
  --expected-sha256 fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed
```

Explicit non-interactive confirmation:

```bash
python3 tools/dc04u_linux_flash.py \
  --device 1:3 \
  --firmware DC04U_3.76_firmware/DC04U_V3.76.bin \
  --expected-sha256 fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed \
  --yes
```

To flash a validated candidate image, replace `--firmware`/`--expected-sha256`
with the candidate path and digest (for example the image emitted by
`tools/playback_info_patch.py`). Progress reports section chunks, percentage,
and final acknowledgement; on failure the error reports the failing stage and
the last acknowledged chunk/byte progress, and `end-and-reboot` is never sent.

### Recovery with the original V3.76 image

If a candidate flash is interrupted/rejected or the device is still in bootrom
mode (`0666:0888`), re-flash the original image using the same commands:

```bash
python3 tools/dc04u_linux_flash.py --list
python3 tools/dc04u_linux_flash.py \
  --device 1:3 \
  --firmware DC04U_3.76_firmware/DC04U_V3.76.bin \
  --expected-sha256 fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed \
  --dry-run
python3 tools/dc04u_linux_flash.py \
  --device 1:3 \
  --firmware DC04U_3.76_firmware/DC04U_V3.76.bin \
  --expected-sha256 fc8914cbace2eddaaa5ba2fa445d32e6651f8ed7e83325ee4256929c0af851ed \
  --yes
```

If the device enumerates in normal mode (`0661:0883`) instead of bootrom,
`--device` selecting it triggers the recovered reset attempt automatically:
the tool opens the device, sends control OUT `bmRequestType=0x40`,
`bRequest=0x0F`, `wValue=0`, `wIndex=0`, `wLength=0`, closes it, then polls
(bounded by `--timeout`) for bootrom `0666:0888`. Bootrom devices already
present before the reset request are excluded from selection, so a failed
reset cannot flash an unrelated pre-existing bootrom device; only a newly
enumerated bootrom is accepted. If bootrom does not appear, the tool exits
non-zero with guidance and sends no firmware writes. Normal-mode
reset behavior is inferred/unknown; the recovered legacy HID output report
`4B 01 FF` is documented but **not sent** by this tool. If Linux flashing cannot
enter bootrom mode, use the original Windows updater/documented recovery path
under separate approval. Do not modify files under `DC04U_3.76_firmware/`.

## Supported scope and protocol behavior

- **Devices:** DC04U bootrom `0666:0888` (direct flashing) and documented
  normal mode `0661:0883` (optional/automatic reset attempt). No other
  VID/PID, bootloader recovery procedure, or firmware format is supported.
- **Firmware:** validated `SPV@` new-format image with `AMAO` user flag,
  non-empty sections and matching per-section byte-sum checksums, at least 4096
  bytes. Original `DC04U_V3.76.bin` has `CPU` (354486 bytes, 1385 chunks, last
  182) and `MOD` (96720 bytes, 378 chunks, last 208) = 1763 chunks / 451206
  bytes total. Zero-length sections are skipped; payloads are sent raw with no
  encryption, transformation, or source-file rewrite.
- **USB transport:** interface `0`, interrupt OUT endpoint `0x02`, interrupt IN
  endpoint `0x81`, 512-byte report buffers/packets (zero-padded serialized
  messages), USB write timeout 1000 ms, USB read timeout 10000 ms (bounded by
  the command deadline).
- **Frames/CRC:** 14-byte little-endian header: magic `0x58585542` (`BUXX`),
  command, `seq=0`, flag (`1` for handshake, `0` otherwise), 16-bit body
  length, header CRC-32/ISO-HDLC over header bytes `0..9` (`zlib.crc32`); body
  only when length > 0 followed by 4-byte CRC-32/ISO-HDLC over body content.
- **Sequence:** handshake request `0x0110` flag 1 expect `0x0210` within
  500 ms; per non-empty section (CPU then MOD, file order) set flash write area
  `0x0120` with 16-byte body `addr:u32 LE, size:i32 LE, unit=256 i32 LE, 4 zero
  bytes`, timeout `min(30000, (size//4096)*100 + 500)` ms, expect `0x0220`;
  256-byte chunks `0x0121` expect `0x0221` within 1000 ms and require response
  body length >= 1 with content byte 0 == 0; after all sections fail-free,
  end/reboot `0x0124` expect `0x0224` within 1000 ms. No optional flash
  read/ID/status preflight is issued. On any rejection/timeout/disconnect/
  malformed acknowledgement the tool stops immediately, reports last
  acknowledged progress, and does not send end/reboot.
- **Parser:** incremental receive parser validates magic, fields, header/body
  CRC, handles partial/512-byte padded reports, and resynchronizes past corrupt
  frames; only a complete CRC-valid frame is accepted.

## Known limitations and unknowns

The protocol report separates recovered facts from unverified runtime behavior
(`analysis/linux-flasher-protocol.md`). These remain unknown and must not be
assumed from static analysis or tests:

- Device acknowledgement payload contents/status semantics beyond write-data
  `content[0] == 0`, whether `seq`/`flag` are echoed or checked, and whether
  notifications (`0x0300`) or timing delays occur.
- Endpoint `wMaxPacketSize` and whether real reports are shorter than 512
  bytes; the parser tolerates partial reports but live behavior is untested.
- Normal-mode `0661:0883` behavior, reset request effect/delays, whether bootrom
  is entered automatically, and the legacy `4B 01 FF` HID output report's
  effect (not implemented/sent).
- Flash erase/program timing, area-descriptor unit meaning, status register/
  flash ID semantics, readback verification, and recovery behavior after an
  interrupted write.
- Linux kernel-driver detach/claim/udev behavior was implemented for this tool
  but not tested against physical hardware.

## Tests and verification

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
python3 tools/dc04u_linux_flash.py --help
sha256sum DC04U_3.76_firmware/DC04U_V3.76.bin DC04U_3.76_firmware/odt_usb_downloader_v1.2.6.exe
```

`tests/test_dc04u_linux_flash.py` uses `FakeTransport`/`BootromResponder` only
(no hardware): frame/CRC vectors, exact handshake/set-area/write/end ordering,
256-byte chunk boundaries and CPU/MOD counts, zero padding, status rejection,
timeout/malformed/disconnect handling, device listing/selection/no-device/
multiple/permission errors, invalid firmware refusal, dry-run/no-confirmation
no-write behavior, input preservation, normal-mode reset success/failure, CLI
help/JSON/exit codes, and a guard that fake tests never load libusb or construct
`LibusbTransport`.

## Protocol and evidence references

- `analysis/linux-flasher-protocol.md` - consolidated wire format, command
  table, packet examples, USB transport/endpoints, ordered flash sequence, and
  unknowns. Key evidence IDs include
  `ev_9cbb5c2d1e1218513bb1b90c60bcac334966ee28553be95605cd9140fd6426fd`
  (`message`/`odt_api`/`crc32`), `ev_fcdfd0ab3ac74b0201f833b9a161143db3f455f017594e2d735fd2c26de39ecd`
  (message head/body types),
  `ev_7bb38e8a44da96383f4127e21c6fd213eff93abc1a5a15e538d56a5b33f9a55d`
  (`main_form` download flow),
  `ev_5f0b873a0b9ca6536d142625a58f0e38f7920b852f2fd314781ea9a8cd2f799f`
  (`spv_app`/`DeviceManagement`/`Hid`), and the native `odt_hid.dll` export
  evidence `ev_9c324c5df7ddfbe689845ab113e59aa4be51c9090fc7fd88d4073b970dac0c86`
  / `ev_c75dd24fce980b3a0b627ba72fcb74ff33967f2f3632e6713fd27f8ee9db2519`.
  Extracted payloads lived only under `/tmp/opencode/odt-updater` and the
  original updater SHA-256 remains
  `13fdb9cfd04080cf24663cec17f78cf81c2e1af0041280e2c9d14c01cdb4778c`.
- `analysis/updater-protocol.md` - recovered CIL/native analysis and source
  offsets (`message.msg_create` offset `35464`, `msg_head_to_array` `35676`,
  `msg_to_array` `36124`, `odt_transmit` `37392`, `odt_write_flash` `34092`,
  `main_form.my_bgw_download_DoWork` `18792`, `odt_hid.dll` interrupt helper
  `0x50C0`/`0x4EB0`).
- `tools/dc04u_firmware.py` - read-only `SPV@` parser/checksum validator reused
  for pre-flash validation.
- `udev/99-dc04u.rules` - permission rule for both VID/PID pairs.
