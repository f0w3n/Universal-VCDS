"""Read-only tables used throughout the window."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QTableView

from app.core.models import ImportDocument, Severity
from app.report import sort_diagnostics

SEVERITY_ICONS = {
    Severity.ERROR: QStyle.StandardPixmap.SP_MessageBoxCritical,
    Severity.WARNING: QStyle.StandardPixmap.SP_MessageBoxWarning,
    Severity.INFO: QStyle.StandardPixmap.SP_MessageBoxInformation,
}

_COLUMN_PADDING = 14
_ROW_HEIGHT = 24
_MEASURED_ROWS = 100
_MAX_COLUMN_WIDTH = 320


@dataclass
class TableData:
    headers: Sequence[str]
    rows: Sequence[Sequence[str]]
    numeric_columns: frozenset[int] = frozenset()
    bold_rows: frozenset[int] = frozenset()
    row_icons: dict[int, Severity] = field(default_factory=dict)


class TableModel(QAbstractTableModel):
    def __init__(self, view: QTableView) -> None:
        super().__init__(view)
        self._data = TableData((), ())
        style = view.style()
        self._icons = {s: style.standardIcon(p) for s, p in SEVERITY_ICONS.items()}

    def replace(self, data: TableData) -> None:
        self.beginResetModel()
        self._data = data
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._data.rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._data.headers)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        row, column = index.row(), index.column()
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            cells = self._data.rows[row]
            return cells[column] if column < len(cells) else ""
        if role == Qt.ItemDataRole.TextAlignmentRole and column in self._data.numeric_columns:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.FontRole and row in self._data.bold_rows:
            font = QFont()
            font.setBold(True)
            return font
        if role == Qt.ItemDataRole.DecorationRole and column == 0 and row in self._data.row_icons:
            return self._icons[self._data.row_icons[row]]
        return None

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self._data.headers[section]
        return None


class TableView(QTableView):
    """`stretch` is the column that takes the spare width.

    `wrap` shows long text in full. It measures every row, so use it for short tables only.
    """

    def __init__(self, name: str, stretch: int | None = None, wrap: bool = False) -> None:
        super().__init__()
        self.setAccessibleName(name)
        self._stretch = stretch
        # One model for the life of the view: swapping models crashed Qt.
        self._model = TableModel(self)
        self.setModel(self._model)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setAlternatingRowColors(True)
        self.setWordWrap(wrap)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setResizeContentsPrecision(_MEASURED_ROWS)
        self.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        if wrap:
            self.horizontalHeader().sectionResized.connect(self.resizeRowsToContents)

    def show_table(self, data: TableData) -> None:
        self._model.replace(data)
        header = self.horizontalHeader()
        for column in range(len(data.headers)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        self.resizeColumnsToContents()
        for column in range(len(data.headers)):
            width = min(self.columnWidth(column) + _COLUMN_PADDING, _MAX_COLUMN_WIDTH)
            self.setColumnWidth(column, width)
        if self._stretch is not None:
            header.setSectionResizeMode(self._stretch, QHeaderView.ResizeMode.Stretch)


def diagnostics_table(document: ImportDocument) -> TableData:
    found = [(d, "File") for d in document.diagnostics]
    found += [(d, s.id) for s in document.segments for d in s.diagnostics]
    where = {id(d): place for d, place in found}
    ordered = sort_diagnostics([d for d, _ in found])
    rows = [
        (
            d.severity.value.capitalize(),
            where[id(d)],
            str(d.row) if d.row else "",
            f"{d.message} {d.suggestion}" if d.suggestion else d.message,
            d.code,
        )
        for d in ordered
    ]
    return TableData(
        ("Severity", "Where", "Line", "Message", "Code"),
        rows,
        numeric_columns=frozenset({2}),
        row_icons={i: d.severity for i, d in enumerate(ordered)},
    )
