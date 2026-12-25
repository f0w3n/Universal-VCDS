"""Dialog for checking several files at once before they are opened."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.models import ImportDocument, Severity
from app.ui.channel_explorer import plain_label
from app.ui.import_preview import ImportOptions, ImportPreview, read_log

Accepted = tuple[ImportDocument, ImportOptions]


@dataclass(eq=False)
class _File:
    path: Path
    options: ImportOptions
    document: ImportDocument | None = None
    error: str = ""

    def read(self) -> None:
        try:
            self.document, self.error = read_log(self.path, self.options), ""
        except OSError as error:
            self.document, self.error = None, f"Cannot be read: {error}"

    @property
    def status(self) -> str:
        if self.document is None:
            return self.error
        if self.document.needs_decision:
            return "Needs a setting. Choose Preview"
        if not self.is_ready:
            return "No measurements"
        warnings = sum(d.severity is not Severity.INFO for d in self.document.all_diagnostics)
        return f"Ready, {warnings} warning{'s' * (warnings != 1)}" if warnings else "Ready"

    @property
    def is_ready(self) -> bool:
        return (
            self.document is not None
            and not self.document.needs_decision
            and any(s.data_rows and s.channels for s in self.document.segments)
        )


class ImportSeveral(QDialog):
    """`accepted_logs` lists the ticked logs in the order shown."""

    def __init__(
        self,
        paths: Sequence[Path],
        limit: int,
        options: ImportOptions = ImportOptions(),
        first_number: int = 1,
        parent: QWidget | None = None,
    ) -> None:
        """The first file will be log `first_number`, and at most `limit` can be accepted."""
        super().__init__(parent)
        self.setWindowTitle(f"Open {len(paths)} logs")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(940, 420)
        self._limit = limit
        self._first_number = first_number
        self._files = [_File(p, options) for p in paths]
        for file in self._files:
            file.read()

        self.list = QTreeWidget()
        self.list.setAccessibleName("Files")
        self.list.setRootIsDecorated(False)
        self.list.setHeaderLabels(
            ["File", "Number", "Recorded", "Control unit", "Channels", "Rows", "Status"]
        )
        self.verdict = plain_label("")
        self.preview_button = QPushButton("Preview and settings...")
        self.up_button = QPushButton("Move up")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.open_button = buttons.addButton("Open", QDialogButtonBox.ButtonRole.AcceptRole)
        self.open_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.preview_button.clicked.connect(self.preview)
        self.up_button.clicked.connect(self.move_up)
        self.list.itemDoubleClicked.connect(self.preview)
        self.list.itemChanged.connect(self._update)
        self.list.currentItemChanged.connect(self._update)

        tools = QHBoxLayout()
        tools.addWidget(self.preview_button)
        tools.addWidget(self.up_button)
        tools.addStretch()
        bottom = QHBoxLayout()
        bottom.addWidget(self.verdict, stretch=1)
        bottom.addWidget(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(self.list, stretch=1)
        layout.addLayout(tools)
        layout.addLayout(bottom)
        self._fill({f for f in self._files if f.is_ready}, self._files[0])

    @property
    def accepted_logs(self) -> list[Accepted]:
        ticked = self._ticked()
        return [(f.document, f.options) for f in self._files if f in ticked]

    def _ticked(self) -> set[_File]:
        items = (self.list.topLevelItem(i) for i in range(self.list.topLevelItemCount()))
        return {
            file
            for file, item in zip(self._files, items)
            if item.checkState(0) is Qt.CheckState.Checked
        }

    def _current(self) -> int:
        return self.list.indexOfTopLevelItem(self.list.currentItem())

    def _fill(self, ticked: set[_File], current: _File) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for file in self._files:
            document = file.document
            cells = [file.path.name, "", "", "", "", "", file.status]
            if document and document.segments:
                context = document.segments[0].context
                cells[2:6] = [
                    str(context.recorded_at or ""),
                    context.part_number or "",
                    str(len(document.channels)),
                    str(sum(len(s.data_rows) for s in document.segments)),
                ]
            item = QTreeWidgetItem(self.list, cells)
            item.setToolTip(0, str(file.path))
            item.setToolTip(6, file.status)
            on = file in ticked and file.is_ready
            item.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            if not file.is_ready:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
        self.list.setCurrentItem(self.list.topLevelItem(self._files.index(current)))
        for column in range(self.list.columnCount()):
            self.list.resizeColumnToContents(column)
        self.list.blockSignals(False)
        self._update()

    def _update(self) -> None:
        ticked = self._ticked()
        self.list.blockSignals(True)
        number = self._first_number
        for index, file in enumerate(self._files):
            used = file in ticked
            self.list.topLevelItem(index).setText(1, f"Log {number}" if used else "")
            number += used
        self.list.blockSignals(False)
        row = self._current()
        self.preview_button.setEnabled(row >= 0 and self._files[row].document is not None)
        self.up_button.setEnabled(row > 0)
        self.open_button.setEnabled(0 < len(ticked) <= self._limit)
        if len(ticked) > self._limit:
            extra = len(ticked) - self._limit
            text = f"At most {self._limit} logs can be opened here. Untick {extra}."
        elif not ticked:
            possible = any(f.is_ready for f in self._files)
            text = "Tick the logs to open." if possible else "None of the files can be opened yet."
        else:
            text = f"{len(ticked)} of {len(self._files)} files will be opened."
            if self._first_number == 1 and len(ticked) > 1:
                text += " The others are compared with log 1."
        self.verdict.setText(text)

    def move_up(self) -> None:
        row, ticked = self._current(), self._ticked()
        if row > 0:
            file = self._files.pop(row)
            self._files.insert(row - 1, file)
            self._fill(ticked, file)

    def preview(self) -> None:
        """Look at one file and change how it is read."""
        file = self._files[self._current()]
        if file.document is None:
            return
        ticked = self._ticked()
        try:
            preview = ImportPreview(file.path, file.options, self)
        except OSError:
            file.read()
        else:
            if preview.exec():
                file.document, file.options = preview.document, preview.options
                ticked.add(file)
            preview.deleteLater()
        self._fill(ticked, file)
