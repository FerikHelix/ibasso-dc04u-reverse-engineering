# dc04u-updater-protocol Specification

## Purpose

Defines static analysis deliverables for the Windows updater package, its managed application, native HID bridge, and USB/HID firmware-upload protocol surface.

## Requirements

### Requirement: Inventory updater package without execution
Static inspection SHALL identify the outer PE/SFX wrapper, embedded archive, extracted file identities, and managed/native composition without executing the updater.

#### Scenario: Package inventory
- **WHEN** the updater is inspected statically
- **THEN** the analysis reports the 7-Zip SFX overlay offset, the `.NET` main executable, the native `odt_hid.dll` bridge, and the SHA-256 digests of inspected files

#### Scenario: Original updater remains unchanged
- **WHEN** inspection extracts payload files
- **THEN** extraction occurs only in a temporary directory and the original updater digest remains unchanged

### Requirement: Document managed application behavior from metadata
The analysis SHALL document framework, namespace/type inventory, user strings, and managed-to-native calls with evidence, and SHALL distinguish static declarations from observed runtime behavior.

#### Scenario: Managed surface reported
- **WHEN** the main managed executable is inspected
- **THEN** the analysis reports `.NET Framework 4.6.1`, the `spv40_odt` namespace, relevant types such as `spv_app`, `encrypt_form`, and `odt_api`, and P/Invoke calls into `odt_hid.dll`

#### Scenario: No execution evidence
- **WHEN** no runtime trace exists for a managed method
- **THEN** the analysis labels its behavior as static metadata or inferred control flow and does not claim observed execution

### Requirement: Document HID export surface
The analysis SHALL enumerate native DLL exports and map them to managed P/Invoke declarations, recording module and function names.

#### Scenario: HID exports mapped
- **WHEN** the native HID bridge is inspected
- **THEN** the analysis reports exports including `spv40_usb_init`, `spv40_usb_open_with_pid_vid`, `spv40_hid_read`, `spv40_hid_write`, `spv40_control_transfer`, and `spv40_usb_close` alongside their managed declarations

### Requirement: Document firmware-upload and encryption tooling
The analysis SHALL record the updater's command and message model and encryption-form behavior as static findings, and SHALL NOT claim a live upload, key exchange, or device response without capture evidence.

#### Scenario: Static command model recorded
- **WHEN** the managed command methods and user strings are inspected
- **THEN** the analysis records named operations such as handshake, flash write/read, RAM write/read, reboot, and the encryption form's block transform as static findings

#### Scenario: No live protocol capture
- **WHEN** no USB or HID capture is available
- **THEN** the analysis marks live packet sequencing, device acknowledgements, and key handling as unverified unknowns

### Requirement: Preserve the read-only safety boundary
Updater analysis SHALL use temporary extraction and SHALL never execute the Windows binary, open hardware devices, flash firmware, or alter original artifacts without explicit user approval.

#### Scenario: Safe static inspection
- **WHEN** analysis requires payload files from the updater
- **THEN** files are extracted to a temporary path and inspected read-only

#### Scenario: Hardware action requested without approval
- **WHEN** a workflow step would require executing the updater or accessing a connected device
- **THEN** the analysis stops at that boundary and reports the required approval instead of performing the action

### Requirement: Maintain protocol unknowns
The analysis SHALL maintain an explicit list of unverified protocol details, including firmware key handling and live device responses.

#### Scenario: Open protocol questions remain
- **WHEN** the updater analysis report is produced without a device capture
- **THEN** it lists unresolved questions and proposed static next probes separately from confirmed findings
