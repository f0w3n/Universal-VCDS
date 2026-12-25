# Universal VCDS user guide

Universal VCDS shows and measures logs that VCDS has saved as CSV. It works offline and only reads
your logs: the original file is never changed.

It is an independent program, not made or endorsed by Ross-Tech.

## Open a log

1. Choose **File > Open log**, or drag a log onto the program's icon.
2. The preview shows how each column was read. Look at the **Messages** tab if there are warnings.
3. If the program could not decide a setting, such as the decimal separator, choose it at the top.
   **Import** stays disabled until then.
4. Choose **Import**.

**File > Import settings** opens the preview again later.

## Draw channels

Tick channels in the list on the left. Channels with the same unit share a graph; others get their
own.

- **Zoom:** turn the mouse wheel over a graph.
- **Move:** drag a graph sideways.
- **Everything:** choose **Show all**.
- **Read values:** move the mouse over a graph, or click it and use the left and right arrow keys.
  Each value is shown with the time it was measured.
- **X axis:** choose time or sample number. A log with several recording segments shows one segment
  at a time.

A line is broken where samples are missing or the recording has a gap.

## Measure

The **Statistics** tab shows minimum, maximum, averages and more for the ticked channels. The
**States** tab shows how long each state lasted, for example for a switch.

To measure only a part of the log, choose **Select range** and drag its edges, or type the start and
end. Choose **Select range** again to return to the whole log.

There are two averages. *Mean (samples)* counts every sample equally. *Mean (time)* takes into
account how long each value lasted, which matters when samples were taken at uneven intervals.

## Calculate a new channel

Choose **Analysis > Calculate channel** (Ctrl+K) for the difference or ratio of two channels, a rate of
change or a moving average. The result appears in the list under **Calculated** and works like any
other channel. **Analysis > Remove calculated channel** removes the one that is selected in the list.

Channels from different groups are not measured at the same moment. The dialog tells how far apart the
samples are. While a value changes quickly, that alone can cause a difference.

Calculated channels are not stored. Export them if you want to keep them.

## Events and notes

The **Events** tab lists the markers of the log, your notes and the events you have searched for.

- **Find events** (Ctrl+F) searches a ticked channel for peaks, low points and rapid changes. You choose
  how large a change counts.
- **Add a note:** double-click a graph, or press Ctrl+M to use the place of the cursor.
- **Comment:** double-click an event in the list.
- **Go to an event:** click it in the list.

Notes and comments are not stored in the log. Save them with **Export > Shown events as CSV**. The
program reminds you if you close a log with unsaved comments. A saved file cannot be opened again in the
program.

## Compare two logs

Open the first log and choose **Analysis > Compare with another log**. The comparison opens in its own
window. The open log is log 1.

- Channels that are certainly the same are paired for you. For the others, choose the log 2 channel
  yourself. The **Match** column tells why.
- Tick the channels to compare. Each gets its own graph, with log 1 and log 2 in different colours.
- **Move log 2 by** shifts log 2 in time, for example to put the same event at the same place.
  **Match starts** puts the beginnings together.
- **Difference** draws log 2 minus log 1.
- **Select range** limits the statistics of both logs to the same part of the graph.

A difference is only meaningful where both logs were recorded in a similar situation. Two drives are
rarely alike second by second, so compare similar parts with a range instead.

The window compares recorded channels only, not calculated ones. Save the result with **Export > Report
as PDF**.

## Save a report as PDF

Choose **Export > Report as PDF** (Ctrl+P) in the main window or in the comparison window. You can give
the report a heading and write your own comments in it.

- The report shows what the window shows: the ticked channels, the visible part of the graphs, the
  selected range, statistics, states and events with their comments.
- It also tells which log was used, how calculated channels were made and what the import noticed.
- The graphs are drawn on white and stay sharp when enlarged.
- A table shows at most 300 rows. If there are more, the report says so. Use CSV for all of them.

The report has the file name of the log but not its folder. Notes in a report cannot be opened again, so
the program still reminds you to save them as CSV.

## Save to CSV

Choose **Export > Ticked channels as CSV**. If a range is selected, only that part is saved. Values
are written exactly as in the log, with the same separators.

If Excel shows the numbers wrongly, open the file through Excel's **Data > From Text/CSV** and choose
the delimiter and decimal separator there.

## Good to know

- An unusual value is something to investigate, not proof of a fault.
- VCDS files that are not measuring logs, such as controller channel maps, can be looked at in the
  preview but not imported.
- The program can only show what the vehicle and VCDS recorded.
