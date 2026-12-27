# Universal VCDS user guide

Universal VCDS shows and measures logs that VCDS has saved as CSV. It works offline and only reads
your logs: the original file is never changed.

It is an independent program, not made or endorsed by Ross-Tech.

## Open one log

1. Choose **File > Open logs**, or drag a log to the window or onto the program's icon.
2. The preview shows how each column was read. Look at the **Messages** tab if there are warnings.
3. If the program could not decide a setting, such as the decimal separator, choose it at the top.
   **Import** stays disabled until then.
4. Choose **Import**.

**File > Import settings** opens the preview again later.

**File > Open recent** and the first page list the logs and saved work that you opened last. Logs that were
opened together open together again. The list is kept only on this computer, and **Clear list** empties it.

## Open several logs into one graph

1. Choose **File > Open logs** and pick up to eight files: hold Ctrl and click each, or hold Shift to pick
   a whole row. You can also drag several files to the window or onto the
   program's icon.
2. A list shows whether each file can be opened. Double-click a file to see its preview or to choose a
   missing setting. Untick the files you do not want.
3. The other logs are compared with log 1. To change which one it is, select a file and choose **Move up**.
4. Choose **Open**. The logs open in a comparison window, in the same graph and each in its own colour.
   See **Compare logs** below.

The main window shows one log at a time. Choose which one from the list above **Log information**.
Each log keeps its own notes, calculated channels and ticks when you change to another. **Analysis >
Compare open logs** compares them again, with the shown log as log 1. If you have closed a comparison of
the same logs in the same order, it continues where you left it.

## Draw channels

Tick channels in the list on the left. Channels with the same unit share a graph; others get their
own.

- **Zoom:** turn the mouse wheel over a graph.
- **Move:** drag a graph sideways.
- **Everything:** choose **Show all**.
- **Read values:** move the mouse over a graph, or use the arrow keys. Each value is shown with the time
  it was measured.
- **Arrow keys:** Left and Right go from one sample to the next. With Ctrl they go a tenth of the visible
  part at a time, and a zoomed graph moves along. Home and End go to the first and last sample. The keys
  work when a log opens and whenever the mouse has been moved over a graph.
- **Colours:** choose **Colours** and a channel, or click the colour in front of its name above the graph.
  **Use original colours** in the same menu takes all your choices back. A colour that could not be seen on
  the background is drawn a little darker or lighter.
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

## Use a profile

**Analysis > Profiles** (Ctrl+R) has ready-made views for the engine, transmission, ABS / ESP, electrical
system, climate control, exhaust and instrument cluster. For example, one draws the actual and specified
boost with their difference.

1. Choose a tool from the list. *Ready* means that its channels were found in the log. *Choose yourself*
   means that the program did not recognise them all, and *Not in this log* that nothing fits.
2. Check the channels on the right. The text below each tells why it was suggested. Change it if it is
   wrong.
3. Choose **Show**. The graph then shows only the channels of the tool.

VCDS uses many names for the same measurement, so a channel may exist even if it is not recognised. Only
the instrument cluster and the boost and temperatures of an engine have been tried with real logs. Check
the suggestions carefully with others.

## Calculate a new channel

Choose **Analysis > Calculate channel** (Ctrl+K) for the difference or ratio of two channels, a rate of
change or a moving average. The result appears in the list under **Calculated** and works like any
other channel. **Analysis > Remove calculated channel** removes the one that is selected in the list.

Channels from different groups are not measured at the same moment. The dialog tells how far apart the
samples are. While a value changes quickly, that alone can cause a difference.

Calculated channels are not added to the log. Save them with **File > Save work**, or export them.

## Events and notes

The **Events** tab lists the markers of the log, your notes and the events you have searched for.

- **Find events** (Ctrl+F) searches a ticked channel for peaks, low points and rapid changes. You choose
  how large a change counts.
- **Add a note:** double-click a graph, or press Ctrl+M to use the place of the cursor.
- **Comment:** double-click an event in the list.
- **Go to an event:** click it in the list.

Notes and comments are not stored in the log. Save them with **File > Save work**, so that you can continue
later. **Export > Shown events as CSV** makes a list for other programs, which cannot be opened here again.

## Save your work and continue later

**File > Save work** (Ctrl+S) saves everything you have done with the open logs into one file, whose name
ends in `.uvcds`:

- notes, comments and the events you have found
- calculated channels
- ticked channels, your colours, the X axis, the selected range and the zoom
- comparisons, with the channels you chose and how far each log was moved

Open it with **File > Open work** (Ctrl+Shift+O) or **Continue saved work** on the first page. You can also
drag the file to the window or onto the program's icon.

- **Keep the logs.** The file has no measurements, only the places of the logs. If a log has been moved,
  the program asks where it is now. If you keep the logs and the work file together, you can move or copy
  the whole folder.
- A log must be exactly the same as when the work was saved. If it has changed, it is not used, because
  the notes could be in the wrong places.
- If something had to be left out, the program tells what, and suggests another name for the next save so
  that the original file stays complete.
- The program reminds you if you close with unsaved notes or comments. Once you have saved a work file,
  it also reminds you about new events, calculated channels and changed comparisons. It does not ask about
  ticks, ranges or zoom.
- The file shows the folders of the logs and your notes to anyone you give it to.

## Compare logs

Open several logs at once, or open one and choose **Analysis > Compare with other logs**. Up to eight logs
can be compared. The comparison opens in its own window.

- Each channel you tick gets its own graph, where every log has its own colour. The colour of a log is the
  same in all graphs, and you can change it with **Colours**.
- Channels that are certainly the same are matched for you. For the others, choose the channel of each log
  yourself. The **Match** column tells why. A log can also be left out of a channel with **Choose...**.
- **Match starts** puts the beginnings of all logs at the same place. To move one log, choose it after
  **Move** and give the time, for example to put the same event at the same place.
- **Difference from log 1** draws each of the other logs minus log 1.
- **Separate graphs** draws each log in its own graph with the same scale.
- **Select range** limits the statistics of all logs to the same part of the graph.

A difference is only meaningful where the logs were recorded in a similar situation. Two drives are
rarely alike second by second, so compare similar parts with a range instead.

The window compares recorded channels only, not calculated ones. Save the result with **Export > Report
as PDF** or **Export > Graph as picture**.

## Save a report as PDF

Choose **Export > Report as PDF** (Ctrl+P) in the main window or in the comparison window. You can give
the report a heading and write your own comments in it.

- The report shows what the window shows: the ticked channels, the visible part of the graphs, the
  selected range, statistics, states and events with their comments.
- It also tells which log was used, how calculated channels were made and what the import noticed.
- The graphs are drawn on white and stay sharp when enlarged.
- A table shows at most 300 rows. If there are more, the report says so. Use CSV for all of them.

The report has the file name of the log but not its folder. A report cannot be opened again in the program,
so save your work too if you want to continue.

## Save the graph as a picture

Choose **Export > Graph as picture** (Ctrl+Shift+P) in the main window or in the comparison window to save a
PNG picture, for example for a message or a forum.

- The picture shows the graphs as they are in the window, with the same zoom and range, but always on white.
- The name of the log and the time it was recorded are at the top.
- If there are too many graphs for one picture, tick fewer channels or use the PDF report.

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
