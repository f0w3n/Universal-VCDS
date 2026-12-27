# Supported formats

"Verified" means tested with genuine logs. "Described" means built from published descriptions of
real files and tested only with synthetic fixtures; confirm these with a genuine log when one is available.

| Layout | Evidence |
|---|---|
| Grouped header: `Group A:` / `'001`, one time column per group | Verified: VCDS 24.7.0; engine, climate control, airbag and instrument cluster |
| The same with Group A not running: names five columns to the right of their values | Verified: VCDS 24.7.0, instrument cluster |
| Field header with `Group 2 - Field 0` and `G002`, one time column per channel | Verified: VCDS 24.7.0; engine, airbag and central electronics |
| Field header with `Loc. IDE00021`, German words | Described: ECUxPlot notes |
| Field header with one time column shared by all channels | Described: Ross-Tech forum post |
| Repeated or appended headers in one file | Verified: VCDS 24.7.0; a reused file name appends to the file |
| Marker values | Described: Ross-Tech says a sequential number is written |
| Comma with quoted decimal commas, group numbers without the apostrophe | Verified: a log saved again by a spreadsheet program |
| The same, continued by VCDS with decimal points | Verified: each segment is read with its own separator |
| Semicolon with decimal comma | Assumed: a log saved again by a spreadsheet program |
| Plain table with one header row | Read as "Generic CSV", not as a VCDS log |

## How a header is recognised

`STAMP` directly below `TIME` in the same column (`MARKE` below `Zeit` in German) marks a header.

- **Grouped:** `Marker` is on the `STAMP` row, which is also the unit row. Names are split over the two rows above.
- **Field:** `Marker` is on the `TIME` row. Names are on the `STAMP` row and units on the next one.

If `Group A:` and the other group cells are not above the time columns, the names are moved to the group
cells. This is done only if no name is lost and the columns there increase like time. Otherwise the import stops.

A channel belongs to the nearest time column on its left. A channel that is merely called "Time",
such as the clock in an instrument cluster, is not a time axis.

## Not imported

- Channel maps are recognised by their documented file name (`blockmap-...`). Their columns are not
  documented and no sample has been available.
- Adaptation, basic settings and output test records are recognised by their first row (verified).
- "Export RPM only" has been tested with a grouped header only; its real layout is unconfirmed.

## Interpretation rules

- Whole numbers without a unit get the type `unknown`: they may be a gear, a counter or a measurement.
- Values with leading zeros, such as `00010010`, are kept as text.
- A mixed channel counts as numeric when at least 80 % of its values are numbers.
- An interval over five times the median is a gap.
- The `TIME` column is in seconds from the start of the log, according to Ross-Tech. The file itself gives no unit.

## Sources

- <https://www.ross-tech.com/vcds/tour/logging.php>
- <https://www.ross-tech.com/vcds/tour/controller-channels-map.php>
- <https://forums.ross-tech.com/index.php?threads/1867/>
- <https://github.com/nyetlabs/ecuxplot/blob/master/docs/VCDS-parsing.md> (facts only, no code copied)
