# Spec Delta

## ADDED Requirements

### Requirement: Render playback info legibly on the 160x80 display
The playback info screen SHALL fit its labels and values within the 160x80 (0.96-inch) display with non-overlapping rows, verified readable glyphs, and clear spacing, and SHALL NOT use font1 glyphs whose observed bitmaps render malformed characters.

#### Scenario: Rows do not collide or clip
- **WHEN** the playback info screen is rendered at 160x80
- **THEN** every label and value stays inside the display bounds and adjacent text rows have visible spacing without overlapping ink

#### Scenario: All displayed glyphs are readable
- **WHEN** the screen displays its header, labels, values, filter, and placeholders
- **THEN** every glyph used by the layout is verified from the firmware font data and the malformed font1 `Y`/`K` glyphs are not displayed as readable words

#### Scenario: Playback fields and placeholders remain intact
- **WHEN** the corrected layout is generated and validated offline
- **THEN** it still shows sample rate, bit depth, active gain/amp mode, volume, format, and filter with the existing `--` placeholder rules, existing navigation, and unchanged audio/MOD content
