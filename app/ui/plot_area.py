"""Graphs that share an X axis, a cursor and a range that can be selected.

What is drawn, and how it is divided into panels, is decided by the subclasses.
"""

from __future__ import annotations

import html
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QFontMetrics,
    QIcon,
    QKeyEvent,
    QPainter,
    QPalette,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QColorDialog,
    QGraphicsItem,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.analysis.events import Event, EventKind
from app.analysis.graph_data import Drawing, Series, Timeline, drawn_points
from app.analysis.statistics import Selection
from app.ui.channel_explorer import plain_label
from app.ui.measurements import number
from app.ui.number_box import NumberBox

# Fixed order, checked for colour-blind separation on light and dark backgrounds.
_LIGHT = "#257de0 #f47230 #00b894 #f2a600 #ee7fac #008a17 #6a4ce2 #ec4647".split()
_DARK = "#338ced #e76624 #00a888 #d28e05 #e24d8b #0aac23 #9887ef #eb6263".split()

_AXIS_WIDTH = 64
_MAX_AXIS_WIDTH = 170
_NUMERIC_HEIGHT = 130
_STATE_HEIGHT = 65
_PAPER_HEIGHT = 210
_LABEL_LENGTH = 30
# A line that contrasts less with the background can hardly be seen.
_MIN_CONTRAST = 1.5
_SYMBOLS = {EventKind.PEAK: "t1", EventKind.LOW: "t", EventKind.RISE: "d", EventKind.FALL: "d"}


@dataclass(frozen=True)
class Theme:
    background: str
    text: str
    colours: list[str]

    @classmethod
    def of(cls, widget: QWidget) -> Theme:
        palette = widget.palette()
        base = palette.color(QPalette.ColorRole.Base)
        text = palette.color(QPalette.ColorRole.Text)
        return cls(base.name(), text.name(), _DARK if base.lightness() < 128 else _LIGHT)

    @classmethod
    def paper(cls) -> Theme:
        return cls("#ffffff", "#000000", _LIGHT)

    def visible(self, colour: str) -> str:
        """The colour, or the nearest shade of it that can be seen on the background."""
        shade, text = QColor(colour), QColor(self.text)
        for part in range(21):
            mixed = QColor.fromRgbF(
                *(
                    a + (b - a) * part / 20
                    for a, b in zip(shade.getRgbF()[:3], text.getRgbF()[:3])
                )
            )
            if _contrast(mixed, QColor(self.background)) >= _MIN_CONTRAST:
                return mixed.name()
        return self.text


def _contrast(one: QColor, two: QColor) -> float:
    """Contrast ratio as WCAG defines it, from 1 to 21."""
    lights = []
    for colour in (one, two):
        parts = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                 for c in colour.getRgbF()[:3])
        lights.append(sum(w * c for w, c in zip((0.2126, 0.7152, 0.0722), parts)) + 0.05)
    return max(lights) / min(lights)


class Panel(QWidget):
    """One plot. `members` pairs each series with its colour."""

    # The user clicked the colour of this series.
    colour_clicked = Signal(object)

    def __init__(
        self,
        members: list[tuple[Series, str]],
        theme: Theme,
        timeline: Timeline | None = None,
        events: Sequence[Event] = (),
    ) -> None:
        super().__init__()
        self.members = members
        self._theme = theme
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.RichText)
        self.title.setWordWrap(True)
        self.title.setToolTip("Click a colour to change it")
        self.title.linkActivated.connect(self._link_clicked)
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
            self._draw_found([e for e in events if e.channel is series.channel], series)
        for event in events:
            if event.channel is None and (position := event.position(timeline)) is not None:
                self._draw_line(position, event)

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

    def _draw_line(self, position: float, event: Event) -> None:
        """A marker or a note."""
        text = event.value or " ".join(event.comment.split())
        if len(text) > _LABEL_LENGTH:
            text = text[: _LABEL_LENGTH - 3] + "..."
        style = Qt.PenStyle.DashLine if event.kind is EventKind.MARKER else Qt.PenStyle.DotLine
        line = pg.InfiniteLine(
            position,
            pen=pg.mkPen(self._theme.text, style=style),
            # The label is a format string, so braces in it must be doubled.
            label=text.replace("{", "{{").replace("}", "}}"),
            labelOpts={
                "position": 0.92,
                "color": self._theme.text,
                "fill": self._theme.background,
            },
        )
        self.plot.addItem(line, ignoreBounds=True)

    def _draw_found(self, events: list[Event], series: Series) -> None:
        spots = [
            {"pos": (series.x[e.index], series.y[e.index]), "symbol": _SYMBOLS[e.kind]}
            for e in events
            if np.isfinite(series.x[e.index])
        ]
        if spots:
            pen, brush = pg.mkPen(self._theme.text, width=1.5), pg.mkBrush(self._theme.background)
            self.plot.addItem(
                pg.ScatterPlotItem(spots, size=11, pen=pen, brush=brush), ignoreBounds=True
            )

    def fix_y(self, low: float, high: float) -> None:
        """Keep the same scale as another panel instead of fitting the visible part."""
        self.plot.setYRange(low, high)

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

    def prepare_for_paper(self, width: int) -> None:
        """Give the plot its size on paper. The panel never appears on the screen."""
        height = _PAPER_HEIGHT if self.states is None else self.minimumHeight() + 20
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.title.hide()
        self.plot.setFixedSize(width, height)
        self.show()
        # Without this the axes would keep the places they had before the size was set.
        self.layout().activate()
        self.plot.plotItem.layout.activate()

    def draw(self, painter: QPainter, target: QRectF) -> None:
        """Draw the plot as lines and text, not as a picture."""
        scene = self.plot.scene()
        scene.prepareForPaint()
        for item in scene.items():
            item.setCacheMode(QGraphicsItem.CacheMode.NoCache)
            if hasattr(item, "setExportMode"):
                item.setExportMode(True, {"antialias": True, "painter": painter})
        self.plot.render(painter, target, self.plot.viewport().rect())

    def _link_clicked(self, index: str) -> None:
        self.colour_clicked.emit(self.members[int(index)][0])

    def show_cursor(self, x: float | None) -> None:
        self.cursor.setVisible(x is not None)
        if x is not None:
            self.cursor.setValue(x)
        parts, dots = [], []
        for place, (series, colour) in enumerate(self.members):
            text = (
                f'<a href="{place}" style="color:{colour}; text-decoration:none">&#9644;</a> '
                f"{html.escape(series.name)}"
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
    if series.channel.derivation and value.number is not None:
        text = number(value.number)
    unit = series.channel.original_unit
    if value.number is not None and unit:
        text += f" {html.escape(unit)}"
    return f"<b>{text}</b> at {html.escape(series.moment(index))}"


def _faded(colour: str, alpha: int):
    faded = pg.mkColor(colour)
    faded.setAlpha(alpha)
    return faded


class PlotArea(QWidget):
    # The drawn channels, the X axis or the selected range changed.
    changed = Signal()

    # Shown when there is nothing to draw.
    hint = ""

    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName(name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.series: list[Series] = []
        self.selection: Selection | None = None
        self.cursor_x: float | None = None
        self.panels: list[Panel] = []
        self.notes: list[str] = []
        # Colours chosen by the user. What a key means is decided by the subclass.
        self.own_colours: dict[str | int, str] = {}
        self._syncing = False

        self.range_button = QPushButton("Select range")
        self.range_button.setCheckable(True)
        self.range_button.clicked.connect(self._range_toggled)
        self.start_box = self._number_box("Range start")
        self.end_box = self._number_box("Range end")
        self.zoom_button = QPushButton("Zoom to range")
        self.zoom_button.clicked.connect(self.zoom_to_selection)
        self.all_button = QPushButton("Show all")
        self.all_button.clicked.connect(self.show_all)
        self.bar = QHBoxLayout()
        between = QLabel("to")
        self._range_controls = (self.start_box, between, self.end_box, self.zoom_button)
        for item in (self.all_button, self.range_button, *self._range_controls):
            self.bar.addWidget(item)
        self.bar.addStretch()
        self.colour_button = QPushButton("Colours")
        self.colour_menu = QMenu(self.colour_button)
        self.colour_menu.aboutToShow.connect(self._fill_colour_menu)
        self.colour_menu.triggered.connect(self._colour_chosen)
        self.colour_button.setMenu(self.colour_menu)
        self.bar.addWidget(self.colour_button)

        self.notice = plain_label("")
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout = QVBoxLayout(self)
        layout.addLayout(self.bar)
        layout.addWidget(self.notice)
        layout.addWidget(self.scroll, stretch=1)

    def _number_box(self, name: str) -> NumberBox:
        box = NumberBox(name)
        box.valueChanged.connect(self._range_typed)
        return box

    # For subclasses

    def _make_series(self) -> list[Series]:
        raise NotImplementedError

    def _make_panels(self, theme: Theme) -> list[Panel]:
        raise NotImplementedError

    def _x_label(self) -> str:
        raise NotImplementedError

    def _colour_key(self, series: Series) -> str | int | None:
        """Series with the same key have the same colour. None if it is not drawn any more."""
        raise NotImplementedError

    def _colour_name(self, series: Series) -> str:
        raise NotImplementedError

    def _notes(self) -> list[str]:
        """What the user must know about the graphs."""
        notes = [
            f"{s.name} is not drawn: {s.not_drawn_reason}." for s in self.series if not s.drawing
        ]
        untimed = sum(int(np.isnan(s.x).sum()) for s in self.series)
        if untimed:
            notes.append(f"{untimed} sample(s) without a readable time are not drawn.")
        return notes

    # Content

    def _rebuild(self, keep_view: bool = False) -> None:
        # When everything was visible, everything must stay visible.
        view = self.view if keep_view else None
        self.series = self._make_series()
        self.panels = self._make_panels(Theme.of(self))
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        for panel in self.panels:
            stretch = 1 if panel.states is None else 0
            layout.addWidget(panel, stretch=stretch)
            panel.box.sigXRangeChanged.connect(self._x_range_changed)
            panel.region.sigRegionChanged.connect(self._region_dragged)
            panel.plot.scene().sigMouseMoved.connect(self._mouse_handler(panel))
            panel.colour_clicked.connect(
                self.choose_colour, Qt.ConnectionType.QueuedConnection
            )
        if not self.panels:
            hint = plain_label("" if self.series else self.hint)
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
            self.panels[-1].plot.setLabel("bottom", html.escape(self._x_label()))
            low, high = self._full_view()
            for panel in self.panels:
                panel.box.setLimits(xMin=low, xMax=high)
            self._set_view(*(view or (low, high)))
        self.notes = self._notes()
        self.notice.setText("\n".join(self.notes))
        self.notice.setVisible(bool(self.notes))
        self._show_selection()
        self.set_cursor(self.cursor_x)
        self.changed.emit()

    def report_panels(self, width: int = 1000) -> list[Panel]:
        """The graphs as they are now, drawn again for white paper."""
        if not self.panels:
            return []
        low, high = self.panels[0].box.viewRange()[0]
        panels = self._make_panels(Theme.paper())
        axis_width = max(p.wanted_axis_width() for p in panels)
        for panel in panels:
            panel.set_axis_width(axis_width)
            # Every graph needs its own label, because they may be on different pages.
            panel.plot.setLabel("bottom", html.escape(self._x_label()))
            panel.prepare_for_paper(width)
            panel.box.setXRange(low, high, padding=0)
            if self.selection:
                panel.region.setRegion(self.selection)
                panel.region.show()
        return panels

    def report_notes(self) -> list[str]:
        """What a reader who cannot see the window must know about the graphs."""
        notes = list(self.notes)
        if self.panels:
            if self.view:
                notes.append("The graphs show only {} to {}.".format(*map(number, self.view)))
        if self.selection:
            notes.append("The tables cover the shaded range.")
        return notes

    # View

    def _extent(self) -> tuple[float, float]:
        """Limits of the X axis over all channels."""
        xs = [s.x[np.isfinite(s.x)] for s in self.series]
        xs = np.concatenate(xs) if xs else np.array([])
        return (float(xs.min()), float(xs.max())) if len(xs) else (0.0, 0.0)

    def _full_view(self) -> tuple[float, float]:
        low, high = self._extent()
        margin = (high - low) * 0.02 or 1.0
        return low - margin, high + margin

    @property
    def view(self) -> tuple[float, float] | None:
        """The visible part of the X axis, or None when everything is visible."""
        if not self.panels:
            return None
        low, high = self.panels[0].box.viewRange()[0]
        everything = np.allclose((low, high), self._full_view(), rtol=0, atol=1e-6)
        return None if everything else (float(low), float(high))

    def show_view(self, view: tuple[float, float] | None) -> None:
        if view and self.panels:
            self._set_view(*view)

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
        self.colour_button.setEnabled(bool(self.panels))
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

    # Colours

    def _colour_of(self, series: Series, usual: str, theme: Theme) -> str:
        own = self.own_colours.get(self._colour_key(series))
        return theme.visible(own) if own else usual

    def _coloured(self) -> dict[str | int, tuple[Series, str]]:
        """One drawn series and its colour for each key."""
        found = {}
        for panel in self.panels:
            for series, colour in panel.members:
                found.setdefault(self._colour_key(series), (series, colour))
        return found

    def _fill_colour_menu(self) -> None:
        self.colour_menu.clear()
        for key, (series, colour) in self._coloured().items():
            picture = QPixmap(16, 16)
            picture.fill(colour)
            # In a menu, & would mark a shortcut letter.
            text = self._colour_name(series).replace("&", "&&")
            self.colour_menu.addAction(QIcon(picture), f"{text}...").setData(key)
        self.colour_menu.addSeparator()
        self.colour_menu.addAction("Use original colours").setEnabled(bool(self.own_colours))

    def _colour_chosen(self, action: QAction) -> None:
        if (key := action.data()) is None:
            self.own_colours = {}
            self._rebuild(keep_view=True)
        elif key in (drawn := self._coloured()):
            self.choose_colour(drawn[key][0])

    def choose_colour(self, series: Series) -> None:
        key = self._colour_key(series)
        if key not in (drawn := self._coloured()):
            return
        name = self._colour_name(series)
        colour = QColorDialog.getColor(QColor(drawn[key][1]), self, f"Colour of {name}")
        if colour.isValid():
            self.own_colours[key] = colour.name()
            self._rebuild(keep_view=True)

    # Cursor

    def _mouse_handler(self, panel: Panel) -> Callable:
        def moved(position) -> None:
            if panel.box.sceneBoundingRect().contains(position):
                self.set_cursor(panel.box.mapSceneToView(position).x())
                self._take_keys()

        return moved

    def set_cursor(self, x: float | None) -> None:
        self.cursor_x = x
        for panel in self.panels:
            panel.show_cursor(x)

    def _take_keys(self) -> None:
        """Let the arrow keys work without a click, unless the user is typing somewhere."""
        if not isinstance(self.window().focusWidget(), (QAbstractSpinBox, QLineEdit)):
            self.setFocus(Qt.FocusReason.MouseFocusReason)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Left and Right step from one sample to the next, and with Ctrl a longer way."""
        key = event.key()
        if not self.panels or key not in (
            Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End
        ):
            super().keyPressEvent(event)
            return
        xs = np.unique(np.concatenate([s.x[np.isfinite(s.x)] for s in self.series]))
        if key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            self.go_to(float(xs[0 if key == Qt.Key.Key_Home else -1]))
            return
        low, high = self.panels[0].box.viewRange()[0]
        x = self.cursor_x if self.cursor_x is not None else low
        forward = key == Qt.Key.Key_Right
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._slide((high - low) / 10 * (1 if forward else -1), x)
            return
        if forward:
            index = min(int(np.searchsorted(xs, x, side="right")), len(xs) - 1)
        else:
            index = max(int(np.searchsorted(xs, x, side="left")) - 1, 0)
        self.go_to(float(xs[index]))

    def _slide(self, distance: float, x: float) -> None:
        """Move the visible part and the cursor along the X axis, up to its ends."""
        low, high = self.panels[0].box.viewRange()[0]
        first, last = self._full_view()
        shift = min(max(distance, first - low), last - high)
        if shift * distance > 0:
            self._set_view(low + shift, high + shift)
        start, end = self._extent()
        self.go_to(min(max(x + distance, start), end))

    def go_to(self, x: float) -> None:
        """Move the cursor to x and scroll there if it is out of sight."""
        self.set_cursor(x)
        low, high = self.panels[0].box.viewRange()[0] if self.panels else (x, x)
        if not low <= x <= high:
            half = (high - low) / 2
            self._set_view(x - half, x + half)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self.panels:
            self._rebuild(keep_view=True)
