# Spec Delta

## ADDED Requirements

### Requirement: Keep playback screen visible during volume changes
When the user changes volume with the volume up/down keys, the firmware SHALL keep the playback-info screen displayed and update its volume value and volume bar instead of showing the original volume overlay screen.

#### Scenario: Volume up keeps playback screen visible
- **WHEN** the user presses volume up while the playback-info screen is active
- **THEN** the volume change is applied and the playback-info screen remains displayed with the updated volume value and bar

#### Scenario: Volume down keeps playback screen visible
- **WHEN** the user presses volume down while the playback-info screen is active
- **THEN** the volume change is applied and the playback-info screen remains displayed with the updated volume value and bar

#### Scenario: No volume overlay replaces the screen
- **WHEN** volume up or volume down is handled
- **THEN** the original volume overlay/OSD is not drawn over or instead of the playback-info screen

## MODIFIED Requirements

### Requirement: Preserve existing playback screen behavior
The change SHALL extend the existing playback/status screen and MUST retain its existing volume, PCM/DSD/DOP format, sample-rate, and filter values and existing navigation to that screen while using the updated playback-info presentation.

#### Scenario: Existing screen remains accessible
- **WHEN** the user opens the playback/status screen after the extension
- **THEN** the screen remains reachable through its existing path and still shows its previously supported format, sample-rate, volume, and filter information

#### Scenario: Audio behavior stays unchanged
- **WHEN** the modified firmware is built
- **THEN** audio format negotiation, DSP filters, volume/gain calculations, and MOD bytes remain unchanged except for the minimal playback-state or display integration required by the UI

### Requirement: Render playback info legibly on the 160x80 display
The playback info screen SHALL use the firmware's existing compact font (selector 2) at a single size within the 160x80 display, with non-overlapping text groups separated by clear spacing or rules, format on the left, filter on the right, and verified readable glyphs.

#### Scenario: Rows do not collide or clip
- **WHEN** the playback info screen is rendered at 160x80
- **THEN** every label and value stays inside the display bounds and adjacent text groups have visible spacing without overlapping ink

#### Scenario: All displayed glyphs are readable
- **WHEN** the screen displays its header, labels, values, filter, and placeholders
- **THEN** every glyph used by the layout is verified from the firmware compact font data and malformed font1 glyphs are not displayed

#### Scenario: Playback fields and placeholders remain intact
- **WHEN** the corrected layout is generated and validated offline
- **THEN** it still shows sample rate, bit depth, active gain/amp mode, volume, format, and filter with the existing `--` placeholder rules, existing navigation, and unchanged audio/MOD content
