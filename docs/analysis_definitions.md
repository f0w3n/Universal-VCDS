# How graphs and statistics are calculated

Recorded values are never interpolated, converted or repaired. Only a calculated channel can use
interpolation, and only when you choose it. A deviation is something to investigate, not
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

A marker belongs to a source row. It is drawn at the earliest time found on that row; the Events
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

## Calculated channels

A calculated channel has one value per sample of channel A and uses A's clock. It is listed under
"Calculated", its name ends in "(calculated)", and the Samples tab shows its inputs, method and notes.
The recorded channels stay as they are.

| Calculation | Definition | Unit |
|---|---|---|
| Difference | A - B | that of A; the units must be the same |
| Difference in percent | (A - B) / size of B x 100 | %; the units must be the same |
| Ratio | A / B | none, or "A's unit per B's unit" |
| Rate of change | change from the previous sample / time between them | "A's unit per s" |
| Moving average | mean of the samples within a window centred on each sample | that of A |

- Units are never converted. Without units the calculation is allowed, with a note.
- Percentages and ratios of °C or °F are refused, because the zero of those scales is arbitrary.
- Division by zero, and any calculation with a missing value, gives a missing value.
- A rate or an average never reaches across a gap. The first sample has no rate.
- The averaging window is shorter at the ends and beside gaps. It also uses later samples, so an
  average can start to change before the recorded value does.

**Channels with different clocks.** Two groups are not measured at the same moment, so B must be
matched to A's times. You choose how:

- **Nearest sample of B**, at most one typical sampling interval away. The dialog shows the longest
  distance that was used.
- **Interpolate B between its samples**, linearly, never across a gap or a missing value.

While a value changes quickly, the difference of two channels can come from this time offset alone.

## Events

| Event | Definition |
|---|---|
| Peak | highest sample between a rise and a fall that are both at least the threshold |
| Low point | the same for the lowest sample |
| Rapid rise, rapid fall | consecutive samples that each change at least as fast as the threshold |

The first of several equal samples is reported. A peak cannot be confirmed at a gap, a missing value or
the edge of the recording or searched range, so it is not reported there. The suggested threshold is a
quarter of the channel's range, or half of its fastest change.

The list shows markers, notes and the events of ticked channels, inside the selected range if there is
one.

## Comparing logs

Two to eight logs can be compared. Each of the others is compared with log 1, never with one another.

**Which channels belong together.** A match is used without asking only if all of these are the same
in log 1 and the other log: control unit part number, measuring group and field (or location identifier), name and
unit. If several channels fit equally well, or anything differs or is unknown, you choose the channel. Only
channels with the same unit and the same kind of clock are offered, because units are never converted.

**Time.** Log 1 decides the X axis. The others can each be moved along it by a number of seconds that you
give. "Match starts" puts the first samples of the compared channels at the same place in every log. The recordings are not
stretched, and equal times do not mean equal driving situations.

**Readings and statistics.** A selected range is measured on the X axis. The time shown with a value is
always that of its own log, so a moved log shows a different time than the axis.

**Difference.** The other log - log 1, with one value per sample of log 1. The other log is read from its nearest sample,
at most one typical sampling interval away, or interpolated linearly if you choose so. It is never
interpolated across a gap. The method and the longest distance used are shown above the graphs.

**Separate graphs** have the same scale for every log. Text states are always drawn separately.

## CSV export

The export holds the ticked channels of the shown X axis, limited to the selected range.

- One row per source row, with its line number in the log and any marker.
- Every stream keeps its own time column.
- Recorded cells are copied as written in the log, with the log's delimiter and decimal separator.
  Calculated values have up to ten digits. The file is UTF-8.
- If one stream's sample is outside the range but another's on the same row is inside, the first
  stream's time and values are left empty. A missing value keeps its time.
- The original log cannot be chosen as the target.
