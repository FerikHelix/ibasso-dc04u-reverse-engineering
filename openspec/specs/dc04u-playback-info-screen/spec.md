# dc04u-playback-info-screen Specification

## Purpose

Defines the playback information shown together on the DC04U firmware's existing playback/status screen, including sample rate, bit depth, active gain/amp mode, and volume.

## Requirements

### Requirement: Show playback fields together
When playback is active, the firmware SHALL show the current sample rate, bit depth, active gain/amp mode, and volume together on the existing playback/status screen, alongside the screen's existing format and filter information.

#### Scenario: PCM playback fields are visible
- **WHEN** a PCM stream is active and playback values are available
- **THEN** the playback screen shows the sample rate, bit depth, active gain/amp mode, and volume on the same screen

#### Scenario: Playback values update
- **WHEN** the active sample rate, bit depth, gain/amp mode, or volume changes during playback
- **THEN** the displayed values update to match the new state without retaining stale values

### Requirement: Preserve existing playback screen behavior
The change SHALL extend the existing playback/status screen and MUST retain its existing volume, PCM/DSD/DOP format, sample-rate, and filter presentation and existing navigation to that screen.

#### Scenario: Existing screen remains accessible
- **WHEN** the user opens the playback/status screen after the extension
- **THEN** the screen remains reachable through its existing path and still shows its previously supported format, sample-rate, volume, and filter information

#### Scenario: Audio behavior stays unchanged
- **WHEN** the modified firmware is built
- **THEN** audio format negotiation, DSP filters, volume/gain calculations, and MOD bytes remain unchanged except for the minimal playback-state or display integration required by the UI

### Requirement: Handle unavailable playback values explicitly
The firmware SHALL show an explicit placeholder for a bit-depth or gain/amp-mode value that is unavailable or not applicable to the active stream, and MUST NOT display a stale or guessed value.

#### Scenario: Bit depth is unavailable
- **WHEN** the active stream does not expose a usable bit-depth value
- **THEN** the bit-depth area shows an explicit placeholder such as `--` instead of a numeric value

#### Scenario: Gain mode is unavailable
- **WHEN** the active configuration does not expose a known gain/amp mode
- **THEN** the gain area shows an explicit placeholder instead of a stale or inferred mode
