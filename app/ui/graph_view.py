"""Graphs of the ticked channels, with a cursor and a range that can be selected.

Channels with the same unit share a panel. Different units never share a Y axis.
"""

from __future__ import annotations

import html
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QLocale, Qt, Signal
from PySide6.QtGui import QFontMetrics, QKeyEvent, QPalette
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QGraphicsItem,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.analysis.graph_data import (
    Drawing,
    Series,
    Timeline,
    build_series,
    drawn_points,
    timelines,
)
from app.analysis.statistics import Selection
from app.core.models import ImportDocument
from app.ui.channel_explorer import ChannelChoice, plain_label

# Fixed order, checked for colour-blind separation on light and dark backgrounds.
_LIGHT = "#257de0 #f47230 #00b894 #f2a600 #ee7fac #008a17 #6a4ce2 #ec4647".split()
_DARK = "#338ced #e76624 #00a888 #d28e05 #e24d8b #0aac23 #9887ef #eb6263".split()

_AXIS_WIDTH = 64
_MAX_AXIS_WIDTH = 170
_NUMERIC_HEIGHT = 130
_STATE_HEIGHT = 65
_HINT = "Tick channels in the list on the left to draw them."


@dataclass(frozen=True)
class _Theme:
    background: str
    text: str
    colours: list[str]

    @classmethod
    def of(cls, widget: QWidget) -> _Theme:
        palette = widget.palette()
        base = palette.color(QPalette.ColorRole.Base)
        text = palette.color(QPalette.ColorRole.Text)
        return cls(base.name(), text.name(), _DARK if base.lightness() < 128 else _LIGHT)


class _Panel(QWidget):
    """One plot. `members` pairs each series with its colour."""

    def __init__(
        self, timeline: Timeline, members: list[tuple[Series, str]], theme: _Theme
    ) -> None:
        super().__init__()
        self.members = members
        self._theme = theme
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.RichText)
        self.title.setWordWrap(True)
        self.plot = pg.PlotWidget(background=theme.background)
        # Key presses belong to the graph view, which moves the cursor.
        self.plot.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # pyqtgraph asks for a fixed large height. The panels should share the space instead.
        self.plot.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.box = self.plot.getViewBox()
        self.box.setMouseEnabled(x=True, y=False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.title)
        layout.addWidget(self.plot, stretch=1)

        for side in ("left", "bottom"):
            axis = self.plot.getAxis(side)
            axis.enableAutoSIPrefix(False)
            axis.setTextPen(theme.text)
        first = members[0][0]
        self.states = first.states if first.drawing is Drawing.STATES else None
        if self.states is not None:
            self.plot.setYRange(-0.4, len(self.states) - 0.6, padding=0)
            self.setMinimumHeight(_STATE_HEIGHT + 18 * len(self.states))
        else:
            self.setMinimumHeight(_NUMERIC_HEIGHT)
            self.box.enableAutoRange(y=True)
            self.box.setAutoVisible(y=True)
            unit = first.channel.original_unit
            self.plot.setLabel("left", html.escape(unit) if unit else "no unit")

        for series, colour in members:
            self._draw(series, colour)
        for position, value in timeline.marker_positions():
            line = pg.InfiniteLine(
                position,
                pen=pg.mkPen(theme.text, style=Qt.PenStyle.DashLine),
                # The label is a format string, so braces in the log must be doubled.
                label=value.replace("{", "{{").replace("}", "}}"),
                labelOpts={"position": 0.92, "color": theme.text, "fill": theme.background},
            )
            self.plot.addItem(line, ignoreBounds=True)

        self.region = pg.LinearRegionItem(brush=pg.mkBrush(_faded(theme.text, 28)))
        self.region.setZValue(-10)
        for line in self.region.lines:
            line.setPen(pg.mkPen(theme.text, width=2))
        self.region.hide()
        self.plot.addItem(self.region, ignoreBounds=True)
        self.cursor = pg.InfiniteLine(pen=pg.mkPen(_faded(theme.text, 150)))
        self.cursor.hide()
        self.plot.addItem(self.cursor, ignoreBounds=True)
        self.dots = pg.ScatterPlotItem(size=9, pen=pg.mkPen(theme.background, width=2))
        self.plot.addItem(self.dots, ignoreBounds=True)
        self.show_cursor(None)

    def _draw(self, series: Series, colour: str) -> None:
        points = drawn_points(series)
        curve = pg.PlotCurveItem(
            points.x,
            points.y,
            connect=points.connect.astype(np.int32),
            pen=pg.mkPen(colour, width=2),
        )
        # Moving the cursor then reuses the drawn curve instead of drawing it again.
        curve.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
        self.plot.addItem(curve)
        if len(points.alone_x):
            self.plot.addItem(
                pg.ScatterPlotItem(
                    points.alone_x, points.alone_y, size=5, pen=None, brush=pg.mkBrush(colour)
                )
            )

    def set_axis_width(self, width: int) -> None:
        axis = self.plot.getAxis("left")
        axis.setWidth(width)
        if self.states is not None:
            metrics = QFontMetrics(self.font())
            axis.setTicks(
                [
                    [
                        (i, metrics.elidedText(s, Qt.TextElideMode.ElideRight, width - 16))
                        for i, s in enumerate(self.states)
                    ]
                ]
            )

    def wanted_axis_width(self) -> int:
        metrics = QFontMetrics(self.font())
        widest = max((metrics.horizontalAdvance(s) for s in self.states or ()), default=0)
        return min(max(widest + 20, _AXIS_WIDTH), _MAX_AXIS_WIDTH)

    def show_cursor(self, x: float | None) -> None:
        self.cursor.setVisible(x is not None)
        if x is not None:
            self.cursor.setValue(x)
        parts, dots = [], []
        for series, colour in self.members:
            text = (
                f'<span style="color:{colour}">&#9644;</span> {html.escape(series.name)}'
            )
            if x is not None:
                index = series.nearest(x)
                text += f"&nbsp; {_reading(series, index)}"
                if index is not None and np.isfinite(y := series.y[index]):
                    dots.append({"pos": (series.x[index], y), "brush": pg.mkBrush(colour)})
            parts.append(text)
        self.title.setText(" &nbsp;&nbsp;&nbsp; ".join(parts))
        self.dots.setData(dots)


def _reading(series: Series, index: int | None) -> str:
    """The value exactly as in the source, with the time of that sample."""
    if index is None:
        return "no sample here"
    value = series.channel.values[index]
    text = html.escape(value.raw.strip()) or "missing"
    unit = series.channel.original_unit
    if value.number is not None and unit:
        text += f" {html.escape(unit)}"
    return f"<b>{text}</b> at {html.escape(series.moment(index))}"


def _faded(colour: str, alpha: int):
    faded = pg.mkColor(colour)
    faded.setAlpha(alpha)
    return faded


class GraphView(QWidget):
    # The drawn channels, the X axis or the selected range changed.
    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName("Graph")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.series: list[Series] = []
        self.selection: Selection | None = None
        self.cursor_x: float | None = None
        self.panels: list[_Panel] = []
        self._timelines: list[Timeline] = []
        self._choices: list[ChannelChoice] = []
        # Colour slots stay with a channel for as long as it is ticked.
        self._slots: dict[str, int] = {}
        self._syncing = False

        self.axis_box = QComboBox()
        self.axis_box.setAccessibleName("X axis")
        self.axis_box.activated.connect(self._axis_chosen)
        self.range_button = QPushButton("Select range")
        self.range_button.setCheckable(True)
        self.range_button.clicked.connect(self._range_toggled)
        self.start_box = self._spin_box("Range start")
        self.end_box = self._spin_box("Range end")
        self.zoom_button = QPushButton("Zoom to range")
        self.zoom_button.clicked.connect(self.zoom_to_selection)
        self.all_button = QPushButton("Show all")
        self.all_button.clicked.connect(self.show_all)
        bar = QHBoxLayout()
        between = QLabel("to")
        self._range_controls = (self.start_box, between, self.end_box, self.zoom_button)
        for item in (
            QLabel("X axis:"), self.axis_box, self.all_button, self.range_button,
            *self._range_controls,
        ):
            bar.addWidget(item)
        bar.addStretch()

        self.notice = plain_label("")
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.notice)
        layout.addWidget(self.scroll, stretch=1)
        self.clear()

    def _spin_box(self, name: str) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setAccessibleName(name)
        # The same decimal point as in every table of the window.
        box.setLocale(QLocale.c())
        box.setDecimals(2)
        box.setKeyboardTracking(False)
        box.valueChanged.connect(self._range_typed)
        return box

    # Content

    def clear(self) -> None:
        self._timelines, self._choices, self._slots = [], [], {}
        self.selection = self.cursor_x = None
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

    @staticmethod
    def _fits(timeline: Timeline | None, choice: ChannelChoice) -> bool:
        return timeline is not None and timeline.includes(choice.segment, choice.stream)

    def _axis_chosen(self) -> None:
        # A range in seconds means nothing on another axis.
        self.selection = self.cursor_x = None
        self._rebuild()

    def _rebuild(self, keep_view: bool = False) -> None:
        view = self.panels[0].box.viewRange()[0] if keep_view else None
        # When everything was visible, everything must stay visible.
        if view and np.allclose(view, self._full_view(), rtol=0, atol=1e-6):
            view = None
        timeline = self.timeline
        self.series = [
            build_series(timeline, c.stream, c.channel)
            for c in self._choices
            if self._fits(timeline, c)
        ]
        theme = _Theme.of(self)
        self.panels = [
            _Panel(timeline, members, theme) for members in self._grouped(theme.colours)
        ]
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        for panel in self.panels:
            stretch = 1 if panel.states is None else 0
            layout.addWidget(panel, stretch=stretch)
            panel.box.sigXRangeChanged.connect(self._x_range_changed)
            panel.region.sigRegionChanged.connect(self._region_dragged)
            panel.plot.scene().sigMouseMoved.connect(self._mouse_handler(panel))
        if not self.panels:
            hint = plain_label("" if self.series else _HINT)
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(hint)
        elif all(p.states is not None for p in self.panels):
            layout.addStretch()
        old = self.scroll.takeWidget()
        self.scroll.setWidget(content)
        if old:
            old.deleteLater()

        if self.panels:
            width = max(p.wanted_axis_width() for p in self.panels)
            for panel in self.panels:
                panel.set_axis_width(width)
            self.panels[-1].plot.setLabel("bottom", html.escape(timeline.label))
            low, high = self._full_view()
            for panel in self.panels:
                panel.box.setLimits(xMin=low, xMax=high)
            self._set_view(*(view or (low, high)))
        self._show_notice()
        self._show_selection()
        self.set_cursor(self.cursor_x)
        self.changed.emit()

    def _grouped(self, colours: list[str]) -> list[list[tuple[Series, str]]]:
        """Split the series into panels by unit, at most one per colour in each."""
        drawn = [s for s in self.series if s.drawing]
        keys = {}
        for series in drawn:
            unit = series.channel.original_unit
            # Without a unit there is no reason to believe that two scales match.
            keys[series.channel.id] = unit if series.is_numeric and unit else series.channel.id
        ticked = {c.channel.id for c in self._choices}
        self._slots = {i: slot for i, slot in self._slots.items() if i in ticked}
        panels: dict[tuple[str, int], list[tuple[Series, str]]] = {}
        for series in drawn:
            own = series.channel.id
            if own not in self._slots:
                used = {self._slots.get(i) for i, key in keys.items() if key == keys[own]}
                self._slots[own] = next(n for n in range(len(used) + 1) if n not in used)
            page, colour = divmod(self._slots[own], len(colours))
            panels.setdefault((keys[own], page), []).append((series, colours[colour]))
        return list(panels.values())

    def _show_notice(self) -> None:
        notes = [
            f"{s.name} is not drawn: {s.not_drawn_reason}." for s in self.series if not s.drawing
        ]
        if elsewhere := len(self._choices) - len(self.series):
            notes.append(f"{elsewhere} ticked channel(s) belong to another X axis.")
        if timeline := self.timeline:
            if timeline.clock is None and len({s.stream.id for s in self.series}) > 1:
                notes.append("Samples with the same number were not measured at the same moment.")
            untimed = sum(int(np.isnan(s.x).sum()) for s in self.series)
            if untimed:
                notes.append(f"{untimed} sample(s) without a readable time are not drawn.")
        self.notice.setText("\n".join(notes))
        self.notice.setVisible(bool(notes))

    # View

    def _extent(self) -> tuple[float, float]:
        """Limits of the X axis over the ticked channels."""
        xs = [s.x[np.isfinite(s.x)] for s in self.series]
        xs = np.concatenate(xs) if xs else np.array([])
        return (float(xs.min()), float(xs.max())) if len(xs) else (0.0, 0.0)

    def _full_view(self) -> tuple[float, float]:
        low, high = self._extent()
        margin = (high - low) * 0.02 or 1.0
        return low - margin, high + margin

    def _set_view(self, low: float, high: float) -> None:
        self._syncing = True
        for panel in self.panels:
            panel.box.setXRange(low, high, padding=0)
        self._syncing = False

    def _x_range_changed(self, _box: pg.ViewBox, limits: tuple[float, float]) -> None:
        if not self._syncing:
            self._set_view(*limits)

    def show_all(self) -> None:
        if self.panels:
            self._set_view(*self._full_view())

    def zoom_to_selection(self) -> None:
        if self.selection and self.selection[0] < self.selection[1]:
            self._set_view(*self.selection)

    # Range

    def select(self, selection: Selection | None) -> None:
        self.selection = (min(selection), max(selection)) if selection else None
        self._show_selection()
        self.changed.emit()

    def _range_toggled(self, on: bool) -> None:
        if not on or not self.panels:
            self.select(None)
            return
        low, high = self.panels[0].box.viewRange()[0]
        third = (high - low) / 3
        self.select((round(low + third, 2), round(high - third, 2)))

    def _range_typed(self) -> None:
        if not self._syncing and self.selection:
            self.select((self.start_box.value(), self.end_box.value()))

    def _region_dragged(self, region: pg.LinearRegionItem) -> None:
        if not self._syncing:
            low, high = region.getRegion()
            self.select((round(low, 2), round(high, 2)))

    def _show_selection(self) -> None:
        self._syncing = True
        on = self.selection is not None
        self.range_button.setChecked(on)
        self.range_button.setEnabled(bool(self.panels))
        self.all_button.setEnabled(bool(self.panels))
        for item in self._range_controls:
            item.setVisible(on)
        if self.selection:
            low, high = self._extent()
            for box, value in zip((self.start_box, self.end_box), self.selection):
                box.setRange(min(low, self.selection[0]) - 1, max(high, self.selection[1]) + 1)
                box.setSingleStep(max((high - low) / 100, 0.01))
                box.setValue(value)
        for panel in self.panels:
            panel.region.setVisible(on)
            if self.selection:
                panel.region.setRegion(self.selection)
        self._syncing = False

    # Cursor

    def _mouse_handler(self, panel: _Panel) -> Callable:
        def moved(position) -> None:
            if panel.box.sceneBoundingRect().contains(position):
                self.set_cursor(panel.box.mapSceneToView(position).x())

        return moved

    def set_cursor(self, x: float | None) -> None:
        self.cursor_x = x
        for panel in self.panels:
            panel.show_cursor(x)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Arrow keys step the cursor from one sample to the next."""
        if event.key() not in (Qt.Key.Key_Left, Qt.Key.Key_Right) or not self.panels:
            super().keyPressEvent(event)
            return
        xs = np.unique(np.concatenate([s.x[np.isfinite(s.x)] for s in self.series]))
        low, high = self.panels[0].box.viewRange()[0]
        x = self.cursor_x if self.cursor_x is not None else low
        if event.key() == Qt.Key.Key_Right:
            index = min(int(np.searchsorted(xs, x, side="right")), len(xs) - 1)
        else:
            index = max(int(np.searchsorted(xs, x, side="left")) - 1, 0)
        x = float(xs[index])
        self.set_cursor(x)
        if not low <= x <= high:
            half = (high - low) / 2
            self._set_view(x - half, x + half)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self.panels:
            self._rebuild(keep_view=True)
