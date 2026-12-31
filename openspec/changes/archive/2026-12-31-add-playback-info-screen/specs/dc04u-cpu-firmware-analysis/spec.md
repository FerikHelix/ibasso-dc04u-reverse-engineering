# Spec Delta

## ADDED Requirements

### Requirement: Map playback UI renderer and state
The analysis SHALL identify and document the existing playback/status renderer, its drawing helpers, screen layout, update path, and the firmware state fields or sources for format, sample rate, bit depth, volume, and active gain/amp mode, citing file or virtual offsets.

#### Scenario: Renderer is mapped
- **WHEN** the playback/status screen code is analyzed
- **THEN** the analysis identifies its entry points, callers, text-drawing helper, layout coordinates, string/table references, and refresh or event path with cited offsets

#### Scenario: Playback state is mapped
- **WHEN** the state structure and audio/UAC paths are analyzed
- **THEN** the analysis records where sample rate, bit depth, format, volume, and active gain/amp mode are stored or marks any missing value as unknown with a concrete next static probe

### Requirement: Document playback screen patch strategy
The analysis SHALL record the exact functions, bytes, layout adjustments, and any minimal state hook required to extend the existing playback screen, and SHALL separate observed facts, inferences, and unresolved assumptions.

#### Scenario: Patch strategy is actionable
- **WHEN** the playback screen mapping is complete
- **THEN** the analysis records the target functions and byte ranges to change, the source of each displayed field, the fallback behavior for unavailable values, and any assumptions that still require evidence

#### Scenario: Evidence ledger is maintained
- **WHEN** new playback screen findings are added
- **THEN** each claim carries a file or virtual offset or an REA evidence ID and is classified as observed, inferred, or unknown
