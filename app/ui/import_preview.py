"""Show how a file was interpreted before its data is accepted."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.import_service import import_file
from app.core.models import (
    ColumnRole,
    DecimalConvention,
    ImportDocument,
    RecordingSegment,
    Severity,
)
from app.parsers.vcds.csv_inspector import DELIMITERS
from app.report import channel_identity, delimiter_name, first_values
from app.ui.tables import TableData, TableView, diagnostics_table

_ENCODINGS = ("utf-8", "cp1252", "cp1250", "cp1251", "utf-16-le", "utf-16-be")


@dataclass(frozen=True)
class ImportOptions:
    """None means automatic detection."""

    encoding: str | None = None
    delimiter: str | None = None
    decimal: DecimalConvention | None = None


class ImportPreview(QDialog):
    """`document` holds the interpretation the user sees and accepts.

    Raises OSError from the constructor when the file cannot be read.
    """

    def __init__(
        self, path: Path, options: ImportOptions = ImportOptions(), parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.path = path
        self.options = options
        self.document: ImportDocument = read_log(path, options)

        self.setWindowTitle(f"Import preview - {path.name}")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1000, 640)

        self.encoding = _setting(options.encoding, [(e, e) for e in _ENCODINGS])
        self.delimiter = _setting(
            options.delimiter, [(name.capitalize(), value) for name, value in DELIMITERS.items()]
        )
        self.decimal = _setting(
            options.decimal,
            [("Point", DecimalConvention.POINT), ("Comma", DecimalConvention.COMMA)],
        )
        self.encoding.activated.connect(
            lambda: self._change(replace(self.options, encoding=self.encoding.currentData()))
        )
        self.delimiter.activated.connect(
            lambda: self._change(replace(self.options, delimiter=self.delimiter.currentData()))
        )
        self.decimal.activated.connect(
            lambda: self._change(replace(self.options, decimal=self.decimal.currentData()))
        )
        settings = QFormLayout()
        settings.addRow("&Encoding:", self.encoding)
        settings.addRow("&Delimiter:", self.delimiter)
        settings.addRow("De&cimal separator:", self.decimal)

        self.classification = QLabel()
        self.contents = QLabel()
        self.contents.setWordWrap(True)
        self.segment = QComboBox()
        self.segment.currentIndexChanged.connect(self._show_columns)
        facts = QFormLayout()
        facts.addRow("File type:", self.classification)
        facts.addRow("Contents:", self.contents)
        facts.addRow("&Segment shown:", self.segment)

        top = QHBoxLayout()
        top.addLayout(settings)
        top.addSpacing(24)
        top.addLayout(facts, stretch=1)

        self.columns = TableView("Interpreted columns", stretch=8)
        self.source = TableView("Source rows")
        self.messages = TableView("Messages", stretch=3, wrap=True)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.columns, "Columns")
        self.tabs.addTab(self.source, "Source rows")
        self.tabs.addTab(self.messages, "Messages")

        self.verdict = QLabel()
        self.verdict.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.accept_button = buttons.addButton("Import", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setAutoDefault(False)
        self.accept_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(self.verdict, stretch=1)
        bottom.addWidget(buttons)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.tabs, stretch=1)
        layout.addLayout(bottom)
        self._show_document()

    def _change(self, options: ImportOptions) -> None:
        if options == self.options:
            return
        try:
            self.document = read_log(self.path, options)
        except OSError as error:
            # The file vanished meanwhile: what is on screen can no longer be confirmed.
            self.verdict.setText(f"The file can no longer be read: {error}")
            self.accept_button.setEnabled(False)
            return
        self.options = options
        self._show_document()

    def _show_document(self) -> None:
        doc = self.document
        for box, chosen, detected in (
            (self.encoding, self.options.encoding, doc.encoding),
            (self.delimiter, self.options.delimiter, delimiter_name(doc.delimiter)),
            (self.decimal, self.options.decimal, doc.decimal.value if doc.segments else None),
        ):
            found = detected if chosen is None else None
            box.setItemText(0, f"Automatic: {found}" if found else "Automatic")

        self.classification.setText(doc.file_class.value)
        streams = [s for segment in doc.segments for s in segment.streams]
        counts = (
            (len(doc.segments), "segment"),
            (len(doc.channels), "channel"),
            (sum(1 for s in streams if s.time_axis), "time axis"),
            (sum(len(s.data_rows) for s in doc.segments), "data row"),
            (sum(len(s.markers) for s in doc.segments), "marker"),
        )
        self.contents.setText(", ".join(_count(n, noun) for n, noun in counts))

        self.segment.blockSignals(True)
        self.segment.clear()
        for segment in doc.segments:
            self.segment.addItem(
                f"{segment.id}: lines {segment.header_start}-{segment.data_end}", segment
            )
        self.segment.setEnabled(len(doc.segments) > 1)
        self.segment.blockSignals(False)
        self._show_columns()

        self.source.show_table(source_table(doc))
        messages = diagnostics_table(doc)
        self.messages.show_table(messages)
        self.tabs.setTabText(2, f"Messages ({len(messages.rows)})")

        self.accept_button.setEnabled(bool(doc.segments) and not doc.needs_decision)
        if doc.needs_decision:
            self.verdict.setText("Choose the setting named in the messages before importing.")
            self.tabs.setCurrentWidget(self.messages)
        elif not doc.segments:
            self.verdict.setText("This file has no measurements that can be imported.")
            self.tabs.setCurrentWidget(self.messages)
        else:
            warnings = sum(1 for d in doc.all_diagnostics if d.severity is not Severity.INFO)
            self.verdict.setText(
                f"Ready to import, with {_count(warnings, 'warning')}."
                if warnings
                else "Ready to import."
            )

    def _show_columns(self) -> None:
        segment = self.segment.currentData()
        self.columns.show_table(columns_table(segment))


def read_log(path: Path, options: ImportOptions) -> ImportDocument:
    QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        return import_file(path, options.encoding, options.delimiter, options.decimal)
    finally:
        QGuiApplication.restoreOverrideCursor()


def _setting(current: object, choices: list[tuple[str, object]]) -> QComboBox:
    box = QComboBox()
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
    box.addItem("Automatic", None)
    for text, value in choices:
        box.addItem(text, value)
    values = [None] + [value for _, value in choices]
    if current not in values:  # e.g. another encoding given on the command line
        box.addItem(str(current), current)
        values.append(current)
    box.setCurrentIndex(values.index(current))
    return box


def _count(number: int, noun: str) -> str:
    plural = "time axes" if noun == "time axis" else noun + "s"
    return f"{number} {noun if number == 1 else plural}"


def columns_table(segment: RecordingSegment | None) -> TableData:
    headers = ("Column", "Role", "Name", "Unit", "Stream", "Identifier", "Type", "Values", "First values")
    if segment is None:
        return TableData(headers, [])
    channels = {c.column: c for c in segment.channels}
    streams = {s.id: s for s in segment.streams}
    axes = {s.time_axis.column: s for s in segment.streams if s.time_axis}
    warned = {
        d.column
        for d in segment.diagnostics
        if d.column is not None and d.severity is not Severity.INFO
    }
    rows = []
    icons = {}
    for position, info in enumerate(segment.columns):
        channel = channels.get(info.index)
        name = unit = stream = identity = kind = ""
        if channel:
            name, unit = channel.display_label, channel.original_unit or ""
            stream = streams[channel.stream_id].label
            identity = channel_identity(channel) or ""
            kind = channel.measurement_type.value
        elif info.index in axes:
            owner = axes[info.index]
            name, stream = owner.time_axis.original_label, owner.label
            kind = owner.time_axis.kind.value
        if info.index in warned or info.role is ColumnRole.UNKNOWN:
            icons[position] = Severity.WARNING
        rows.append(
            (
                str(info.index + 1),
                info.role.value,
                name,
                unit,
                stream,
                identity,
                kind,
                str(info.non_empty_count),
                first_values(segment.raw_column(info.index)),
            )
        )
    return TableData(headers, rows, numeric_columns=frozenset({7}), row_icons=icons)


def source_table(document: ImportDocument) -> TableData:
    """Every row of the file as it was split, with the part it was taken to be."""
    parts: dict[int, str] = {}
    for segment in document.segments:
        parts |= {r.line: f"{segment.id} header" for r in segment.header_rows}
        parts |= {r.line: f"{segment.id} data" for r in segment.data_rows}
        parts |= {r.line: "Not interpreted" for r in segment.unparsed_rows}
    width = max((len(r.cells) for r in document.rows), default=0)
    rows = []
    bold = set()
    for position, row in enumerate(document.rows):
        part = parts.get(row.line, "" if row.is_blank else "Not interpreted")
        if part.endswith("header"):
            bold.add(position)
        rows.append((str(row.line), part, *row.cells))
    return TableData(
        ("Line", "Part", *(str(i + 1) for i in range(width))),
        rows,
        numeric_columns=frozenset({0}),
        bold_rows=frozenset(bold),
    )
