# Universal VCDS

**Project specification and build guide**  
**Version:** 1.0  
**Status:** Initial implementation baseline  
**Target:** Windows desktop application (`.exe`)  
**Language:** Python

---

## 1. Project vision

Universal VCDS is an offline automotive measurement and diagnostic log-analysis application.

It imports VCDS data exported as CSV, identifies the measurements and their structure, and provides tools to visualise, measure, compare and investigate the recorded data.

The application must work with data from different vehicle control modules—not only the engine ECU.

Examples include:

- Engine
- Automatic transmission
- ABS / ESP / brakes
- Steering
- Air conditioning and climate control
- Electrical system and energy management
- Exhaust and emissions systems
- Body control modules
- Other VCDS-supported control modules

The available measurements depend on the vehicle, model year, control module and diagnostic protocol. The application can analyse measurements that VCDS successfully exports; it cannot create data that the vehicle controller does not expose.

### Product statement

> **Universal VCDS is a modular, offline automotive measurement and diagnostic log-analysis application. It imports VCDS data from different vehicle control modules and provides universal measurement tools alongside specialised automotive analysis profiles.**

### Core principle

**One application. Different vehicle systems. One universal measurement engine.**

---

## 2. Fundamental architecture principles

These principles are requirements, not optional future improvements.

1. **Controller-agnostic core:** The data engine must not assume that a log comes from an engine controller.
2. **Measurement-type agnostic analysis:** General analysis tools must work with any compatible measurement series.
3. **Format-aware import:** The importer must understand VCDS-specific CSV structures instead of assuming a normal one-header-row spreadsheet.
4. **Variable channel count:** A file may contain one, three, twelve or another number of channels.
5. **Variable channel order:** A channel's identity must not depend on its column position.
6. **Multiple time axes:** Different measurement streams may have their own time columns.
7. **Multiple recording segments:** Repeated header sections may indicate appended or resumed recordings.
8. **Read-only source files:** Never modify the original VCDS CSV.
9. **Transparent calculations:** Show units, source channels, assumptions and data limitations.
10. **Offline-first and privacy-first:** Process files locally. No account or cloud service is required.
11. **Modular design:** Importers, data models, analysis tools, profiles and UI must be separate.
12. **No automatic diagnosis claims:** A numerical deviation is evidence to investigate, not proof of a defective component.

---

## 3. What the application should analyse

### 3.1 Different vehicle systems

The application must not have engine-specific assumptions in its core.

| Example system | Possible measurements |
|---|---|
| Engine | RPM, boost pressure, coolant temperature, injection quantity, lambda |
| Transmission | Gear, input/output speed, clutch temperature, pressure |
| ABS / ESP | Individual wheel speeds, brake pressure, steering angle, yaw rate |
| Steering | Steering angle, assistance values, motor current |
| Climate control | Cabin temperature, evaporator temperature, flap position, compressor state |
| Electrical | Battery voltage, charging current, alternator load, energy-management states |
| Exhaust / emissions | DPF differential pressure, soot mass, exhaust temperature, regeneration state |
| Body systems | Door states, switch states, actuator positions, counters |

These are examples only. Not every vehicle or controller exposes all these measurements.

### 3.2 Different measurement types

Not every channel is a continuously changing numeric value. The internal model must preserve the type of information represented.

| Measurement type | Examples | Appropriate analysis |
|---|---|---|
| Continuous numeric | Temperature, pressure, voltage, speed | Min/max, average, graph, rate of change |
| Discrete numeric | Gear number, counter, step position | Changes, counts, duration in state |
| Boolean | Switch ON/OFF, request active/inactive | State changes, time active, event count |
| Categorical | Operating mode, status label | State distribution, transitions |
| Event | Marker, event occurrence | Event timing, event list |

Do not treat every value as a continuous number. For example, calculating an average gear number is usually not meaningful.

When the importer cannot confidently determine a measurement type, use `unknown` and preserve the original values. Do not silently guess.

---

## 4. Three-layer application architecture

The project should be separated into three main layers.

### Layer 1 — Import engine

Responsibilities:

- Read source files.
- Detect supported VCDS CSV layouts.
- Identify columns, headers, groups and identifiers.
- Identify measurement streams and time axes.
- Identify units and markers where available.
- Detect repeated headers and recording segments.
- Preserve original labels and source positions.
- Report uncertainty and import warnings.

The import engine should not depend on the GUI.

### Layer 2 — Universal measurement engine

Responsibilities:

- Store and expose normalised measurement data.
- Display and process different measurement types.
- Provide general statistics and mathematical operations.
- Handle time axes and missing data correctly.
- Support selection of a time or sample range.
- Provide graph-ready data.
- Compare compatible measurement series.

This layer must not contain assumptions such as `engine_rpm`, `boost_pressure` or `coolant_temperature` as mandatory fields.

### Layer 3 — Optional analysis profiles

Profiles provide specialised workflows on top of the universal measurement engine.

Possible profiles:

- Engine
- Transmission
- ABS / ESP
- Electrical
- Climate control
- Exhaust / emissions

A profile may provide suggested channel pairings, domain-specific calculations, labels and workflows. It must not be required for importing or graphing data.

For example, an Engine profile may suggest comparing requested and actual boost. The universal core should still allow the user to compare any two compatible numeric channels.

---

## 5. High-level data flow

```text
VCDS CSV FILE
     |
     v
FILE INSPECTION
     |
     v
FORMAT CLASSIFICATION
     |
     v
VCDS CSV PARSER
     |
     +---- Header and group discovery
     +---- Channel and unit discovery
     +---- Time-axis discovery
     +---- Marker discovery
     +---- Recording-segment discovery
     |
     v
VALIDATION + IMPORT WARNINGS
     |
     v
NORMALISED INTERNAL DATA MODEL
     |
     +-------------------------+
     |                         |
     v                         v
UNIVERSAL MEASUREMENT     OPTIONAL ANALYSIS
ENGINE                   PROFILES
     |                         |
     +------------+------------+
                  |
                  v
             DESKTOP UI
                  |
                  v
          EXPORT / REPORTS
```

The GUI must not parse CSV data itself. It should request imports and analysis from the relevant services.

---

## 6. VCDS import requirements

The importer is the most important part of the project. Build and test it before implementing advanced analysis tools.

### 6.1 Known format variations to account for

VCDS logs are not guaranteed to have one simple header row.

The importer should be designed to handle, where supported by real examples:

- Different numbers of measurement channels.
- Different channel orders.
- Multiple measuring groups.
- Older group headers such as `Group A:` and `Group B:`.
- Numeric group names such as `Group 23`.
- Group identifiers such as `G002`.
- Advanced Measuring Values identifiers such as `Loc. IDE00021`.
- Multi-row headers.
- Channel names and units on separate rows.
- Duplicate channel names.
- Empty header cells and placeholder labels.
- Multiple `TIME` or `STAMP` columns.
- Marker columns.
- Repeated header sections inside a file.
- Appended or resumed recording sections.
- Missing and non-numeric values.
- Different decimal and field delimiters.
- Different text encodings.

These are observed format variations, not a guarantee that every VCDS version uses all of them. Maintain a test corpus and document which variations are actually supported.

### 6.2 Import pipeline

Implement the importer as separate, testable stages.

**Stage 1 — File inspection**

- Read the source as bytes without modifying it.
- Inspect the BOM and likely encoding.
- Inspect line structure and likely field delimiters.
- Record file size and source filename.
- Identify possible header rows and repeated headers.

**Stage 2 — Format classification**

Classify the file as one of:

- VCDS time-series measuring log.
- VCDS controller channel map or snapshot.
- VCDS adaptation-related map.
- Generic CSV.
- Unknown or unsupported.

The first release focuses on VCDS time-series measuring logs. A channel map must not be misrepresented as a time-series log.

**Stage 3 — Delimiter and decimal detection**

Candidates include:

- Comma delimiter.
- Semicolon delimiter.
- Tab delimiter.
- Decimal point.
- Decimal comma.

A common European pattern is semicolon-separated fields with decimal commas:

```csv
Time;RPM;Boost
0,00;850;1000,5
0,15;1200;1250,0
```

Detection must consider header patterns, row widths and numeric consistency. If the file is ambiguous, ask the user to choose. Do not silently create incorrect values.

Use a proper CSV parser that respects quoted fields and escaped quotation marks. Do not split lines using a simple comma or semicolon string operation.

**Stage 4 — Encoding detection**

At minimum, test common encodings such as:

- UTF-8.
- UTF-8 with BOM.
- Windows-1252.
- Other encodings only where justified by actual examples.

If decoding is uncertain, show a warning and let the user inspect or select an encoding. Do not silently remove characters from channel labels.

**Stage 5 — Header and metadata discovery**

Identify, where available:

- Group IDs.
- Channel identifiers.
- Channel descriptions.
- Units.
- Time and timestamp columns.
- Marker columns.
- Controller metadata.
- Placeholder and unknown columns.

Preserve original header text even when a cleaner display name is created.

**Stage 6 — Column classification**

Classify each column as:

- Measurement.
- Time or timestamp.
- Marker or event.
- Group metadata.
- Controller metadata.
- Placeholder.
- Unknown.

Unknown columns must remain inspectable.

**Stage 7 — Recording-segment detection**

Detect repeated header structures after measurement rows have started.

When a new header is found:

- Close the previous segment.
- Parse the new segment's schema.
- Preserve source row boundaries.
- Allow a different number or order of channels in the new segment.
- Do not silently merge incompatible channel definitions.

**Stage 8 — Value parsing**

Handle:

- Decimal points and decimal commas.
- Empty values.
- Missing samples.
- Negative values.
- Scientific notation.
- Whitespace.
- Non-numeric status values.

Keep the distinction between missing, invalid and categorical values.

**Stage 9 — Validation**

Check:

- Row-width consistency.
- Missing or duplicate headers.
- Numeric parsing success.
- Invalid, duplicated or reversed timestamps.
- Irregular sample intervals.
- Large time gaps.
- Repeated headers.
- Ambiguous columns or units.

**Stage 10 — Import preview**

Before accepting the data, show:

- Detected format.
- Encoding.
- Delimiter.
- Decimal convention.
- Number of segments.
- Number of channels.
- Number of rows or samples.
- Time axes found.
- Markers found.
- Warnings.
- A preview of interpreted columns and values.

Allow the user to correct ambiguous import settings.

---

## 7. Time axes and measurement streams

This is a critical design requirement.

A log may contain more than one `TIME` or `STAMP` column. A time column may belong to a specific measuring group or acquisition stream.

Do not assume that every channel in a CSV was sampled at exactly the same instant.

### 7.1 Measurement streams

Represent channels as belonging to a measurement stream. Each stream may have its own time axis and marker column.

Example:

```text
Recording segment 1
|
+-- Stream A
|   +-- Time axis A
|   +-- RPM
|   +-- Engine load
|
+-- Stream B
|   +-- Time axis B
|   +-- Rail pressure
|   +-- Pump duty
|
+-- Stream C
    +-- Time axis C
    +-- Boost specified
    +-- Boost actual
```

This is a conceptual example, not a claim that every VCDS file has this exact layout.

### 7.2 Time-axis rules

- Use the timestamp associated with the relevant measurement stream.
- Preserve the original time values and units.
- Identify whether time represents elapsed time, a timestamp or an unknown time format.
- If no valid time axis exists, use sample number.
- Label sample number as `Sample`, not seconds.
- Do not invent a sampling interval.
- Report observed minimum, median and maximum sample intervals where possible.
- Report time gaps and invalid timestamps.
- Do not silently align separate streams by row index.
- Do not interpolate unless the user explicitly selects that operation.

When two streams are compared, show the selected alignment or resampling method.

---

## 8. Proposed internal data model

Use explicit models rather than passing unstructured dictionaries throughout the application.

The following is a conceptual model. Exact Python classes and types should be decided during implementation.

### `ImportDocument`

- Document ID.
- Source path and filename.
- File size.
- Optional source hash.
- Detected format.
- Detected encoding.
- Detected delimiter.
- Detected decimal convention.
- Import timestamp.
- Recording segments.
- Import diagnostics.

### `RecordingSegment`

- Segment ID.
- Source start and end row.
- Segment schema.
- Controller context, if available.
- Measurement streams.
- Segment-specific warnings.

### `ControllerContext`

- Controller address, if available.
- Controller name, if available.
- ECU/session context, if available.
- Original metadata.

Do not assume controller metadata will always be present.

### `MeasurementStream`

- Stream ID.
- Recording segment ID.
- Group ID, if available.
- Time-axis reference.
- Marker-column reference, if available.
- Measurement channels.

### `Channel`

- Channel ID.
- Original label.
- Display label.
- Location identifier, if available.
- Group ID, if available.
- Original unit.
- Optional normalised unit.
- Original column index.
- Stream ID.
- Measurement type.
- Original or parsed values.
- Valid sample count.
- Missing sample count.
- Data-quality flags.

### `TimeAxis`

- Time-axis ID.
- Original label.
- Original unit.
- Values.
- Time kind: elapsed time, timestamp, controller time or unknown.
- Original column index.

### `MarkerEvent`

- Marker ID.
- Recording segment ID.
- Stream ID, if associated.
- Source row.
- Timestamp, if available.
- Original marker value.
- Optional user comment.

### `ImportDiagnostic`

- Severity: information, warning or error.
- Diagnostic code.
- Explanation.
- Affected row or column.
- Suggested action.

### Identity rule

A channel must not be identified by its column position alone.

Use available context such as:

- Recording segment.
- Controller context.
- Group or location identifier.
- Original column.
- Original label.

This prevents measurements with identical labels from different groups or controllers from being merged accidentally.

---

## 9. Universal measurement tools

General-purpose tools should operate on the internal data model, not on engine-specific field names.

### 9.1 Basic statistics

For continuous numeric channels:

- Minimum.
- Maximum.
- Arithmetic mean.
- Median.
- Range.
- Standard deviation.
- First and last valid values.
- Valid sample count.
- Missing sample count.
- Timestamp at minimum and maximum, where available.

For irregularly sampled data, distinguish sample-based mean from time-weighted mean. Do not present them as interchangeable.

For discrete, Boolean and categorical channels, provide meaningful operations such as state counts, transitions and duration—not inappropriate averages.

### 9.2 Graph viewer

- Plot one or more channels.
- Select the X-axis source.
- Zoom and pan.
- Inspect exact cursor values and timestamps.
- Display markers.
- Toggle channels.
- Separate unrelated units into separate axes or panels by default.
- Support a clearly labelled secondary Y-axis where useful.
- Display gaps in the data rather than connecting missing samples as though they existed.

Each channel must use its associated time axis.

### 9.3 Range selection

Allow the user to select a time or sample range.

Provide:

- Start and end cursors.
- Highlighted selected region.
- Statistics for the selected range.
- Export of the selected range.

### 9.4 Mathematical operations

Possible operations:

- Difference between two compatible numeric series.
- Percentage difference.
- Ratio.
- Rate of change.
- Moving average.
- User-defined expression.

Check unit compatibility. Do not present a physically meaningless calculation as valid.

Keep raw channels separate from filtered and calculated channels. Clearly label derived data.

### 9.5 Event and peak analysis

- Local maximum and minimum detection.
- Rapid increase or decrease detection.
- Rate-of-change thresholds.
- Marker event list.
- User event comments.
- Event filtering by channel and time range.

Thresholds should be configurable. A detected peak or deviation is not automatically a fault.

---

## 10. Optional specialised analysis profiles

Profiles provide domain-specific shortcuts without making the core depend on a particular vehicle system.

### Engine profile

Possible tools:

- Requested vs actual boost.
- Requested vs actual fuel pressure.
- Lambda comparison.
- RPM-range analysis.
- Temperature trends.

### Transmission profile

Possible tools:

- Gear-state timeline.
- Input/output speed comparison.
- Clutch slip analysis, if suitable channels are available.
- Temperature trends.

### ABS / ESP profile

Possible tools:

- Wheel-speed comparison.
- Left/right or front/rear speed differences.
- Steering angle and yaw-rate visualisation.
- Brake pressure trends.

### Electrical profile

Possible tools:

- Battery voltage trends.
- Charging current and voltage comparison.
- Electrical state timelines.
- Voltage drop measurements over selected ranges.

### Climate-control profile

Possible tools:

- Cabin and evaporator temperature trends.
- Flap position.
- Compressor state.
- Temperature response over time.

### Exhaust / emissions profile

Possible tools:

- DPF differential pressure trends.
- Soot mass trends.
- Exhaust temperature comparison.
- Regeneration event timeline.

**Important:** Profiles must work only when the necessary channels are present. They should never invent unavailable measurements or assume a channel exists on every vehicle.

The first release does not need specialised profiles. Build the universal data engine first.

---

## 11. Multi-log comparison

Plan this after single-file import and graphing are reliable.

Users may want to compare:

- The same vehicle on different days.
- A log before and after a repair.
- A log before and after a modification.
- Different operating conditions.

Channel matching should use this priority where information exists:

1. Same controller context.
2. Same location identifier.
3. Same group and field identity.
4. Same original channel name.
5. Compatible unit.
6. User confirmation.

Never automatically match channels solely because their display names look similar.

Comparison modes:

- Overlay graphs.
- Side-by-side graphs.
- Statistics comparison.
- Difference graph.
- Selected-range comparison.

Different time axes require an explicit alignment method. Document any interpolation, resampling or offset applied.

---

## 12. User interface

Use a practical Windows desktop interface. Keep the first version simple.

### Main window

**Top menu**

- File
- Import
- View
- Analysis
- Export
- Settings
- Help

**Log information**

- Filename.
- Detected format.
- Controller metadata, if available.
- Recording segment count.
- Sample count.
- Duration, if known.
- Channel count.
- Import warnings.

**Channel explorer**

- Group channels by recording segment.
- Then by controller or stream, where available.
- Display channel name and unit.
- Show measurement type.
- Show valid sample count.
- Allow channel selection.

**Main workspace**

- Graph.
- Measurement panel.
- Range selection.
- Event markers.

### Import preview

The user must be able to inspect the interpreted file before accepting it.

Show the detected header rows, groups, channels, units, time axes and warnings. Highlight ambiguous columns.

---

## 13. Technology proposal

| Responsibility | Proposed technology |
|---|---|
| Programming language | Python |
| Desktop interface | PySide6 |
| Data processing | NumPy, pandas |
| Raw CSV inspection | Python `csv` module |
| Interactive graphs | pyqtgraph |
| Automated testing | pytest |
| Windows executable | PyInstaller |

Use the Python `csv` module for careful raw inspection and parsing. Use pandas after the CSV structure has been identified and normalised.

Keep the parser independent from the GUI. Keep analysis modules independent from both the parser and GUI.

---

## 14. Suggested folder structure

Start with a small structure. Add modules as the project grows.

```text
UniversalVCDS/
|
+-- README.md
+-- requirements.txt
+-- main.py
|
+-- app/
|   +-- __init__.py
|   |
|   +-- core/
|   |   +-- __init__.py
|   |   +-- models.py
|   |   +-- import_service.py
|   |   +-- validation.py
|   |
|   +-- parsers/
|   |   +-- __init__.py
|   |   +-- base_parser.py
|   |   +-- vcds/
|   |       +-- __init__.py
|   |       +-- detector.py
|   |       +-- csv_inspector.py
|   |       +-- header_parser.py
|   |       +-- segment_detector.py
|   |       +-- value_parser.py
|   |
|   +-- analysis/
|   |   +-- __init__.py
|   |   +-- statistics.py
|   |   +-- time_axis.py
|   |   +-- graph_data.py
|   |
|   +-- ui/
|   |   +-- __init__.py
|   |   +-- main_window.py
|   |   +-- import_preview.py
|   |   +-- channel_explorer.py
|   |   +-- graph_view.py
|   |
|   +-- profiles/
|   |   +-- __init__.py
|   |
|   +-- export/
|       +-- __init__.py
|
+-- tests/
|   +-- fixtures/
|   +-- test_format_detection.py
|   +-- test_csv_import.py
|   +-- test_time_axis.py
|   +-- test_measurement_types.py
|   +-- test_statistics.py
|
+-- docs/
    +-- supported_formats.md
    +-- import_warnings.md
    +-- analysis_definitions.md
```

Do not create empty modules for every future feature immediately. Build only what the current phase needs.

---

## 15. Development roadmap

### Phase 0 — Research and test files

Goal: establish representative input files and importer requirements.

Tasks:

- Review Ross-Tech logging documentation.
- Review known VCDS parser implementations for format examples.
- Create synthetic CSV fixtures for known header variations.
- Collect genuine sample files where available and lawfully shareable.
- Record the source and expected interpretation of each test fixture.
- Remove personal or identifying vehicle information from samples used for testing or distribution.

**Exit condition:** A documented test corpus exists for the initial supported layouts.

### Phase 1 — Importer proof of concept

Goal: understand a VCDS CSV without building the GUI.

Tasks:

- Inspect file bytes and lines.
- Detect encoding and delimiter candidates.
- Classify the file.
- Identify header rows.
- Identify channels, groups and units.
- Identify time axes and markers.
- Detect repeated headers and segments.
- Parse values.
- Produce a structured import report.
- Report uncertainty rather than guessing.

**Exit condition:** The importer can explain the structure of each supported test file and preserve all source columns and rows.

### Phase 2 — Normalised data model

Goal: represent different VCDS layouts consistently.

Tasks:

- Implement document, segment, stream, channel and time-axis models.
- Preserve source positions and original labels.
- Add measurement types.
- Keep unknown data inspectable.
- Add validation diagnostics.

**Exit condition:** Different supported CSV layouts can be represented by the same internal model without losing their stream or segment relationships.

### Phase 3 — Basic desktop application

Goal: let the user import and inspect logs.

Tasks:

- Main window.
- Import dialog.
- Import preview.
- Log information panel.
- Channel explorer.
- Warning display.

**Exit condition:** The user can import a supported log and inspect every discovered channel before analysis.

### Phase 4 — Graphs and basic statistics

Goal: provide useful general analysis.

Tasks:

- Single- and multi-channel graphs.
- Correct time-axis association.
- Cursor inspection.
- Marker display.
- Missing-data gaps.
- Min/max/mean/median for suitable numeric channels.
- Selected-range statistics.

**Exit condition:** Graphs and calculations use the correct source values and time axes.

### Phase 5 — General analysis tools

Goal: go beyond basic plotting.

Tasks:

- Difference and ratio operations.
- Rate of change.
- Peak/drop detection.
- Event comments.
- Moving averages.
- Clear raw-versus-derived channel distinction.

**Exit condition:** Calculations identify their inputs, units and method.

### Phase 6 — Specialised profiles and log comparison

Goal: add automotive-specific workflows.

Tasks:

- Requested-versus-actual helper.
- Engine, transmission, ABS, electrical and other optional profiles.
- Multiple-log import.
- User-confirmed channel matching.
- Overlay and difference graphs.

**Exit condition:** Profiles work only when suitable input channels exist and never alter the generic core.

### Phase 7 — Export and Windows release

Goal: package a usable application.

Tasks:

- CSV export.
- Graph image export.
- PDF report.
- Application icon and version.
- PyInstaller build.
- Test on a clean Windows system without Python installed.
- User guide.

**Exit condition:** The packaged application runs independently and passes the supported import regression tests.

---

## 16. Required importer test cases

Build these as synthetic fixtures first, then replace or supplement them with genuine sample files when available.

| ID | Test |
|---|---|
| T01 | One measurement channel |
| T02 | Three measurement channels |
| T03 | More than three channels |
| T04 | Different channel orders |
| T05 | Multiple measuring groups |
| T06 | Legacy `Group A` / `Group B` headers |
| T07 | Multi-row channel names |
| T08 | Modern numeric group header |
| T09 | `G###` group identifiers |
| T10 | `Loc. IDE` identifiers |
| T11 | Separate time columns for different streams |
| T12 | Duplicate channel names |
| T13 | Different units or missing unit values |
| T14 | Empty measurement cells |
| T15 | Non-numeric status values |
| T16 | Marker values |
| T17 | Repeated header in the middle of a file |
| T18 | Appended segment with a different layout |
| T19 | Semicolon delimiter and decimal comma |
| T20 | Comma delimiter and decimal point |
| T21 | Ambiguous delimiter/decimal format |
| T22 | UTF-8 with BOM |
| T23 | Windows encoding |
| T24 | Missing or invalid time values |
| T25 | Irregular sample intervals |
| T26 | Duplicate or reversed timestamps |
| T27 | Sparse RPM-only data |
| T28 | Controller map CSV is not treated as a time-series log |
| T29 | Boolean or categorical channel |
| T30 | Unknown column is preserved |

Every real parsing bug should become a permanent regression test.

---

## 17. First release definition

Keep the first release deliberately small.

### Include

- Import supported VCDS time-series CSV files.
- Detect variable channel counts and order.
- Detect supported header structures.
- Preserve recording segments and time axes.
- Show import warnings.
- Display all discovered channels.
- Select channels.
- Plot channels.
- Calculate basic statistics for suitable numeric channels.
- Export selected data to CSV.

### Exclude

- Live vehicle connection.
- ECU coding or flashing.
- Fault-code clearing.
- Automatic vehicle diagnosis.
- AI interpretation.
- Cloud services.
- User accounts.
- Complex vehicle-specific calculations.
- Multi-log comparison until single-log handling is reliable.

---

## 18. Data integrity and safety rules

1. Never modify the original CSV.
2. Never silently discard a column or row.
3. Never assume a fixed number or order of channels.
4. Never assume that all channels share one time axis.
5. Never invent timestamps or sampling intervals.
6. Never silently interpolate missing measurements.
7. Never silently convert units.
8. Keep original labels and units available.
9. Distinguish missing, invalid, categorical and numeric values.
10. Show warnings when interpretation is uncertain.
11. Make calculations reproducible.
12. Distinguish raw, filtered and calculated channels.
13. Do not claim that a deviation proves a component is faulty.
14. Keep all processing local by default.

---

## 19. First implementation task

**Do not begin with the complete GUI.**

The first coding task is a command-line importer proof of concept.

It should:

1. Accept a CSV file path.
2. Inspect the raw file.
3. Report encoding and delimiter candidates.
4. Identify likely VCDS format and header structure.
5. Identify columns, channels, groups and units.
6. Identify time and marker columns.
7. Identify repeated headers and recording segments.
8. Report parsing warnings.
9. Print a structured summary.
10. Preserve the source file unchanged.

Example of the kind of report the proof of concept should eventually produce:

```text
UNIVERSAL VCDS - IMPORT REPORT

File: example_log.csv
Classification: VCDS time-series log
Encoding: UTF-8
Delimiter: semicolon
Decimal convention: comma

Recording segments: 1
Measurement streams: 2
Channels detected: 5
Time axes detected: 2
Markers detected: 1

Stream 1:
  Time axis: TIME
  Group: 002
  Channels:
    - Engine speed [rpm]
    - Engine load [%]

Stream 2:
  Time axis: TIME
  Group: 115
  Channels:
    - Boost specified [unit from source]
    - Boost actual [unit from source]
    - Intake temperature [unit from source]

Warnings:
  - Sampling interval is irregular.
  - One channel contains missing values.

Source file modified: No
```

The example is illustrative. The application must report the actual structure found in the selected file.

### First implementation acceptance criteria

- The program starts and accepts a file path.
- It does not modify the source file.
- It does not assume a fixed number of columns.
- It does not assume a fixed channel order.
- It preserves unknown columns.
- It identifies uncertainty instead of silently guessing.
- Its results are covered by automated tests.

Do not proceed to graphing until these criteria are met for the initial supported fixtures.

---

## 20. Research references

### Official Ross-Tech documentation

- [VCDS Data Logging](https://www.ross-tech.com/vcds/tour/logging.html) — logging, markers, resume, RPM-only logging and recording behaviour.
- [Advanced Measuring Values](https://register.ross-tech.com/vcds/tour/adv-meas-blocks.php) — individual measuring-value selection and UDS/ODX/ASAM context.
- [Controller Channel Map](https://www.register.ross-tech.com/vcds/tour/controller-channels-map.php) — channel-map exports and their distinction from time-series logs.
- [Ross-Tech FAQ](https://www.ross-tech.com/vag-com/faq_4.php) — measuring-group and sample-rate considerations.

### Existing implementation reference

- [ECUxPlot GitHub repository](https://github.com/nyetlabs/ecuxplot) — existing automotive log analysis application with VCDS support.
- [ECUxPlot VCDS parsing notes](https://github.com/nyetlabs/ecuxplot/blob/master/docs/VCDS-parsing.md) — useful examples of observed VCDS header and log variations.

Use these sources as research and test-design references. Do not copy third-party source code without reviewing its licence and the obligations that would apply to distribution.

---

## 21. Instructions for future development work

When implementing this project:

- Work in small, testable phases.
- Do not implement future features before the current phase passes its acceptance criteria.
- Prefer clear and maintainable code over clever abstractions.
- Keep the user interface separate from data parsing and analysis.
- Add tests whenever a new format variation is supported.
- Do not invent VCDS format rules when an example is unavailable.
- When a sample file is ambiguous, report the ambiguity and ask for a decision.
- Keep the application usable offline.
- Do not introduce cloud, account or telemetry dependencies.

**Immediate next action:** Create the project environment and implement Phase 1's command-line CSV inspection/importer proof of concept. Use synthetic test fixtures first; then validate against representative genuine VCDS logs.

---

*End of project specification.*
"""
