"""Graphs of the ticked channels of one log.

Channels with the same unit share a panel. Different units never share a Y axis.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QLabel, QWidget

from app.analysis.events import Event
from app.analysis.graph_data import Series, Timeline, build_series, timelines
from app.core.models import ImportDocument
from app.ui.channel_explorer import ChannelChoice
from app.ui.plot_area import Panel, PlotArea, Theme
from app.workfile import LogWork, saved_axis


class GraphView(PlotArea):
    # The user double-clicked a graph. The cursor is at that place.
    note_requested = Signal()

    hint = "Tick channels in the list on the left to draw them."

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Graph", parent)
        self._events: list[Event] = []
        self._timelines: list[Timeline] = []
        self._choices: list[ChannelChoice] = []
        # Colour slots stay with a channel for as long as it is ticked.
        self._slots: dict[str, int] = {}
        self.axis_box = QComboBox()
        self.axis_box.setAccessibleName("X axis")
        self.axis_box.activated.connect(self._axis_chosen)
        self.bar.insertWidget(0, QLabel("X axis:"))
        self.bar.insertWidget(1, self.axis_box)
        self.clear()

    # Content

    def clear(self) -> None:
        self._timelines, self._choices, self._slots, self._events = [], [], {}, []
        self.selection = self.cursor_x = None
        self.own_colours = {}
        self.axis_box.clear()
        self._rebuild()

    def show_document(self, document: ImportDocument) -> None:
        """Offer the document's X axes. Channels are given separately."""
        self.clear()
        self._timelines = timelines(document)
        several = len(document.segments) > 1
        for timeline in self._timelines:
            prefix = f"Segment {timeline.segment.id}: " if several else ""
            self.axis_box.addItem(prefix + timeline.label)

    @property
    def timeline(self) -> Timeline | None:
        index = self.axis_box.currentIndex()
        return self._timelines[index] if 0 <= index < len(self._timelines) else None

    def show_choices(self, choices: list[ChannelChoice]) -> None:
        known = {c.channel.id for c in self._choices}
        self._choices = choices
        added = [c for c in choices if c.channel.id not in known]
        # A newly ticked channel must become visible, if necessary on another axis.
        if added and not self._fits(self.timeline, added[-1]):
            for index, timeline in enumerate(self._timelines):
                if self._fits(timeline, added[-1]):
                    self.axis_box.setCurrentIndex(index)
                    self.selection = self.cursor_x = None
                    self._rebuild(keep_view=False)
                    return
        self._rebuild(keep_view=bool(self.panels))

    def show_events(self, events: list[Event]) -> None:
        self._events = events
        if self.panels:
            self._rebuild(keep_view=True)

    def restore(self, work: LogWork) -> None:
        """Show the ticked channels as they were shown when the work was saved."""
        for index, timeline in enumerate(self._timelines):
            if saved_axis(timeline) == work.axis:
                self.axis_box.setCurrentIndex(index)
        self._slots = dict(work.colours)
        self.own_colours = dict(work.own_colours)
        self.selection = (min(work.selection), max(work.selection)) if work.selection else None
        self.cursor_x = None
        self._rebuild()
        self.show_view(work.view)

    @property
    def colours(self) -> dict[str, int]:
        """The colour slot of each ticked channel that is drawn."""
        return dict(self._slots)

    @property
    def ticked_ids(self) -> set[str]:
        return {c.channel.id for c in self._choices}

    @staticmethod
    def _fits(timeline: Timeline | None, choice: ChannelChoice) -> bool:
        return timeline is not None and timeline.includes(choice.segment, choice.stream)

    def _axis_chosen(self) -> None:
        # A range in seconds means nothing on another axis.
        self.selection = self.cursor_x = None
        self._rebuild()

    def _make_series(self) -> list[Series]:
        timeline = self.timeline
        return [
            build_series(timeline, c.stream, c.channel)
            for c in self._choices
            if self._fits(timeline, c)
        ]

    def _make_panels(self, theme: Theme) -> list[Panel]:
        panels = [
            Panel(members, theme, self.timeline, self._events)
            for members in self._grouped(theme)
        ]
        for panel in panels:
            panel.plot.scene().sigMouseClicked.connect(self._mouse_clicked)
        return panels

    def _x_label(self) -> str:
        return self.timeline.label

    def _colour_key(self, series: Series) -> str:
        return series.channel.id

    def _colour_name(self, series: Series) -> str:
        return series.name

    def _grouped(self, theme: Theme) -> list[list[tuple[Series, str]]]:
        """Split the series into panels by unit, at most one per colour in each."""
        colours = theme.colours
        drawn = [s for s in self.series if s.drawing]
        keys = {}
        for series in drawn:
            unit = series.channel.original_unit
            # Without a unit there is no reason to believe that two scales match.
            keys[series.channel.id] = unit if series.is_numeric and unit else series.channel.id
        self._slots = {i: slot for i, slot in self._slots.items() if i in self.ticked_ids}
        panels: dict[tuple[str, int], list[tuple[Series, str]]] = {}
        for series in drawn:
            own = series.channel.id
            if own not in self._slots:
                used = {self._slots.get(i) for i, key in keys.items() if key == keys[own]}
                self._slots[own] = next(n for n in range(len(used) + 1) if n not in used)
            page, colour = divmod(self._slots[own], len(colours))
            shown = self._colour_of(series, colours[colour], theme)
            panels.setdefault((keys[own], page), []).append((series, shown))
        return list(panels.values())

    def _notes(self) -> list[str]:
        notes = super()._notes()
        if elsewhere := len(self._choices) - len(self.series):
            notes.append(f"{elsewhere} ticked channel(s) belong to another X axis.")
        if timeline := self.timeline:
            if timeline.clock is None and len({s.stream.id for s in self.series}) > 1:
                notes.append("Samples with the same number were not measured at the same moment.")
        return notes

    def _mouse_clicked(self, event) -> None:
        if event.double() and event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            self.note_requested.emit()
