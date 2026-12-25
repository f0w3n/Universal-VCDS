# How graphs and statistics are calculated

Values are never interpolated, converted or repaired. A deviation is something to investigate, not
proof of a fault.

## X axis

- **Time** uses the clock of each channel's own stream. Channels on the same source row can
  therefore sit at slightly different times.
- **Sample** numbers the rows of a segment from 1. It says nothing about time.
- Recording segments are never combined, because a resumed recording may restart its clock.
- Samples without a readable time cannot be placed on a time axis. The window tells how many.

## Drawing

| Channel type | Drawn as |
|---|---|
| continuous | line between consecutive samples |
| discrete, boolean, categorical | steps: a value holds until the next sample |
| unknown, numeric | points only, because the change between samples is not known |
| more than 12 different texts | not drawn; the window says so |

A line is broken at a missing or non-numeric value, where time runs backwards, and at a **gap**: a
step longer than 5 times the stream's median interval.

Channels with exactly the same unit share a panel. A channel without a unit always gets its own.

A marker belongs to a source row. It is drawn at the earliest time found on that row; the Markers
tab lists the time in each stream.

The cursor reads the nearest sample of each channel and shows that sample's own time and the value as
written in the log. Inside a gap or outside the recording it shows "no sample here".

## Selected range

A sample belongs to the range if its own time (or sample number) lies between the ends, ends
included. Each stream is compared by its own clock.

## Numeric statistics

| Column | Definition |
|---|---|
| Min, Max, Range | over numeric samples; "at" gives the first occurrence |
| Mean (samples) | sum of values / number of values; every sample counts equally |
| Mean (time) | area under the drawn line / time covered; gaps and missing values are left out |
| Median | middle value of the samples |
| Std dev | sample standard deviation (n - 1) |
| First, Last | in the order of the log |
| Numbers, Missing, Not numeric | samples used, empty cells, and text or damaged numbers |

The two means differ when sampling is uneven. Means, median and deviation are shown for continuous
channels only.

## States

| Column | Definition |
|---|---|
| Samples | how many times the state was read |
| Time in state | time from each such sample to the next, without gaps |
| Changes to it | times the state differed from the previous readable sample |

A change that happened and reverted between two samples cannot be seen.

## CSV export

The export holds the ticked channels of the shown X axis, limited to the selected range.

- One row per source row, with its line number in the log and any marker.
- Every stream keeps its own time column.
- Cells are copied as written in the log, with the log's delimiter and decimal separator. The file is
  UTF-8.
- If one stream's sample is outside the range but another's on the same row is inside, the first
  stream's time and values are left empty. A missing value keeps its time.
- The original log cannot be chosen as the target.
