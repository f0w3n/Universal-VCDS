# Test fixtures

Files are byte-exact (CRLF, original encoding). Do not re-save them in an editor or spreadsheet.

## genuine

Excerpts of real instrument cluster and engine logs (VCDS 24.7.0) made with `tools/anonymize_log.py`.
The VCID, date, session clock, odometer and controller clock are replaced; the other values are original.

| File | Tests |
|---|---|
| `cluster_engine_start.CSV` | T03, T05-T07, T20, T23, T29: the oil pressure switch changes state |
| `cluster_driving.CSV` | T11: separate time axes, controller clock channel |
| `cluster_time_gap.CSV` | T25: an 11 s gap; group B is sampled first |
| `cluster_group_a_not_running.CSV` | the names are not above their values |
| `engine_boost.CSV` | normal ranges in the names, boost profile |
| `engine_single_fields.CSV` | T09: one time column per channel |

## synthetic

All values are invented. The header layouts follow `docs/supported_formats.md`.

| File | Tests |
|---|---|
| `one_channel.csv`, `three_channels.csv`, `three_channels_reordered.csv` | T01, T02, T04, T09, T20 |
| `shared_time.csv` | T08 |
| `location_ids_german.csv` | T10, T23 |
| `grouped_duplicate_names.csv` | T06, T12, a group that is not running |
| `missing_units.csv` | T13 |
| `empty_cells.csv`, `status_values.csv` | T14, T15 |
| `markers.csv` | T16 |
| `resumed_same_layout.csv`, `resumed_without_session_row.csv` | T17 |
| `appended_different_layout.csv` | T18 |
| `incomplete_header.csv`, `quoted_fields.csv` | damaged header, CSV quoting |
| `semicolon_decimal_comma.csv`, `generic_semicolon.csv` | T19 |
| `mixed_decimal_segments.csv` | T18: saved again by a spreadsheet program, then continued by VCDS |
| `ambiguous_delimiter.csv`, `ambiguous_decimal.csv` | T21 |
| `utf8_bom.csv` | T22 |
| `cp1251_labels.csv` | uncertain encoding |
| `invalid_times.csv`, `no_time_values.csv` | T24 |
| `irregular_times.csv` | T25 |
| `duplicate_reversed_times.csv` | T26 |
| `sparse_rpm_only.csv` | T27 |
| `blockmap-000-000-000-A.CSV` | T28; the contents are a guess, only the file name is documented |
| `adaptation_record.csv`, `basic_settings_record.csv` | T28, structure from genuine files |
| `states.csv` | T29, bit patterns |
| `unknown_column.csv` | T30 |
