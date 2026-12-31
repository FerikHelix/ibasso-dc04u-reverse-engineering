# dc04u-linux-firmware-flasher Specification

## Purpose

Defines a native Linux command-line flasher for DC04U firmware, including the statically recovered USB upload protocol, safe device and image selection, progress/error handling, and hardware-free testability.

## Requirements

### Requirement: Recover the firmware-upload protocol statically
The analysis SHALL document the wire framing, CRC, command codes/order, sequence and flag rules, USB transport/endpoints, report/chunk sizes, acknowledgement/status handling, and reboot sequence used by the official updater, separating observed facts, inferences, and unknowns with evidence IDs or offsets.

#### Scenario: Message format recovered
- **WHEN** the updater's managed command/API methods and message types are inspected
- **THEN** the report records the head/body layout, magic/command values, sequence/flag rules, CRC algorithm and covered bytes, and transfer chunk size

#### Scenario: Transport and flash sequence recovered
- **WHEN** the updater's native bridge and download flow are inspected
- **THEN** the report records device VID/PID, interface/endpoints and transfer types/report lengths, plus the ordered handshake, flash write, verification/status, and reboot commands

#### Scenario: Unknown live behavior remains explicit
- **WHEN** no live USB capture or device trace exists
- **THEN** the report labels unverified timing, device acknowledgements, status codes, and error recovery as unknowns rather than observed behavior

### Requirement: Enumerate and select Linux devices
The Linux flasher SHALL enumerate DC04U USB devices using the recovered VID/PID, list matching devices, and require explicit selection when multiple devices match; it SHALL report no-device and permission errors clearly without writing.

#### Scenario: No matching device
- **WHEN** the flasher runs and no matching DC04U device is present
- **THEN** it exits with a clear error and performs no USB write

#### Scenario: Ambiguous device selection
- **WHEN** multiple matching devices are present and no explicit target is selected
- **THEN** the flasher lists them and refuses to flash until a target is specified

#### Scenario: Insufficient permissions
- **WHEN** the device cannot be opened because of Linux USB permissions
- **THEN** the flasher reports the permission problem and udev/root guidance without a traceback and performs no write

### Requirement: Validate firmware before writing
The flasher SHALL validate the selected firmware image's `SPV@` container and checksums before writing, refuse malformed inputs, leave the input file unmodified, and never perform network access.

#### Scenario: Valid candidate accepted
- **WHEN** a valid DC04U V3.76 firmware image is supplied
- **THEN** validation succeeds and the flasher proceeds to the confirmation/transfer stage

#### Scenario: Invalid firmware refused
- **WHEN** the image is missing, malformed, truncated, or has a failing section checksum
- **THEN** the flasher reports the validation error and performs no device write

#### Scenario: Dry run performs no write
- **WHEN** the flasher is run in dry-run mode with a valid image and target
- **THEN** it reports the validated image, selected device, and planned protocol steps without sending write commands

### Requirement: Flash using recovered updater behavior
The flasher SHALL follow the recovered updater command sequence, transfer the image in the recovered chunking with correct framing/CRC, validate device responses and status, report progress, use bounded timeouts/retries, and stop with a clear error on failure.

#### Scenario: Successful flash
- **WHEN** a valid image and writable matching DC04U device are supplied with confirmation
- **THEN** progress reaches 100%, the complete image is transferred through the recovered sequence, and the flasher requests the recovered reboot/completion step

#### Scenario: Device rejection or timeout
- **WHEN** the device returns an error status, malformed acknowledgement, or times out
- **THEN** the flasher stops after bounded retries/attempts, reports the failing stage and response, and does not loop indefinitely

#### Scenario: Disconnect during write
- **WHEN** the device disconnects or stalls during transfer
- **THEN** the flasher reports an incomplete update, identifies the last acknowledged progress, and exits non-zero without claiming success

### Requirement: Require confirmation for destructive writes
The flasher SHALL not start a flash until the user explicitly confirms the selected device and image, or supplies the explicit non-interactive confirmation flag; dry-run and listing modes SHALL never write.

#### Scenario: Missing confirmation
- **WHEN** a flash is requested without interactive confirmation or the explicit non-interactive flag
- **THEN** the flasher prints the target/image summary and exits without writing

### Requirement: Test without hardware
Protocol encoding, command sequencing, chunking, response validation, selection, and error handling SHALL be testable through an abstract transport and deterministic fake-device tests that never open a physical USB device.

#### Scenario: Fake-device suite
- **WHEN** the test suite runs in the repository
- **THEN** it exercises framing/CRC, command order, image chunking, acknowledgement/status errors, timeouts, disconnects, invalid inputs, and device selection without accessing USB hardware

#### Scenario: Live hardware approval boundary
- **WHEN** a step would open or flash a physical DC04U device
- **THEN** implementation tests stop at the fake transport unless separate explicit user approval is given for live hardware validation

### Requirement: Document Linux flashing usage
The repository SHALL document the Linux flasher's dependency requirements, device permissions/udev guidance, commands for listing/dry-run/flash/recovery, supported firmware scope, and known limitations.

#### Scenario: Linux user workflow documented
- **WHEN** a user follows the repository documentation on Linux
- **THEN** they can identify requirements and permissions, list the device, dry-run a candidate, confirm and flash it, and understand how to recover with the original V3.76 image
