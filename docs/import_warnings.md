# Import diagnostics

Diagnostics marked **decision** stop you from relying on the values until a setting is chosen.

| Code | Meaning |
|---|---|
| `AMBIGUOUS_DELIMITER` **decision** | Two delimiters fit equally well. Nothing is imported. |
| `AMBIGUOUS_DECIMAL` **decision** | Point or comma could be the decimal separator. Affected values are not converted. |
| `DATA_WIDER_THAN_HEADER` **decision** | Most rows have more values than the header has columns, typically split decimal commas. |
| `HEADER_MISALIGNED` **decision** | The group row and the time columns are in different places, and the data does not settle which name belongs to which value. |
| `ENCODING_FAILED` **decision** | The chosen encoding cannot decode the file. |
| `BINARY_DATA`, `EMPTY_FILE`, `NO_DELIMITER`, `CSV_UNREADABLE` | The file cannot be read as CSV. |
| `UNSUPPORTED_LAYOUT` | No supported header was found. |
| `NOT_A_TIME_SERIES` | A recognised VCDS file, but not a measuring log. |
| `GENERIC_TABLE` | Read as a plain table, not as a VCDS log. |
| `ENCODING_UNCERTAIN` | Some letters would differ in another code page. |
| `REPLACEMENT_CHARACTERS` | Text was already damaged in the source. |
| `MIXED_DECIMAL_SEPARATORS` | A few values use the other separator and were marked invalid. |
| `DECIMAL_BY_SEGMENT` | The recording segments use different decimal separators. Each was read with its own. |
| `HEADER_SHIFTED` | The names were not above their values. They were placed by the group row, which the times in the data confirm. |
| `MULTILINE_FIELD` | A quoted field spans several lines. |
| `ROWS_BEFORE_HEADER` | Rows before the first header were not interpreted. |
| `INCOMPLETE_HEADER` | Header-like rows inside the data were kept apart. |
| `HEADER_LAYOUT_UNCERTAIN`, `NO_UNIT_ROW` | Part of the header is missing. |
| `UNKNOWN_COLUMN` | A column has values but no name or unit. It is preserved. |
| `ROW_TOO_LONG`, `ROW_TOO_SHORT` | A row's width differs from the header. |
| `NO_DATA_ROWS`, `NO_VALUES`, `UNNAMED` | A segment or channel is empty, or a channel has no name. |
| `NO_TIME_AXIS`, `TIME_NOT_NUMERIC` | Samples can only be numbered. |
| `INVALID_TIME`, `DUPLICATE_TIME`, `REVERSED_TIME` | Problem timestamps. Nothing is repaired or sorted. |
| `TIME_GAP`, `IRREGULAR_INTERVAL` | Uneven sampling. |
| `SEPARATE_TIME_AXES` | Values on the same row were not measured at the same moment. |
| `DUPLICATE_NAME` | Channels share a name and were kept separate. |
| `MISSING_VALUES`, `INVALID_VALUES`, `MIXED_VALUES` | Empty, damaged or non-numeric cells. |
| `LEADING_ZERO_CODES`, `CLOCK_TEXT`, `NUMERIC_TYPE_UNDETERMINED` | How the channel's type was decided. |
