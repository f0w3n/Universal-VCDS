"""Writes graphs, tables and notes to a PDF.

The graphs are drawn again on white and as lines, not as pictures of the screen, so they stay
sharp when enlarged.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPalette,
    QPdfWriter,
    QPyTextObject,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.analysis.graph_data import Series
from app.export.csv_export import ExportError, refuse_original
from app.ui.channel_explorer import plain_label
from app.ui.plot_area import Panel
from app.ui.tables import TableData

# Page measures below are in 1/96 inch. Lines of a graph are that many units wide too.
_RESOLUTION = 96
_MARGIN_MM = 12
_FOOTER = 24
_LEGEND_ROW = 22
_LEGEND_FONT = "Segoe UI", 9
_GRAPH = QTextFormat.ObjectTypes.UserObject + 1
_PANEL = QTextFormat.Property.UserProperty + 1
# More rows than this belong in a CSV file.
MAX_ROWS = 300
_STYLE = """
h1 { font-size: 17pt; margin-bottom: 4px; }
h2 { font-size: 11pt; margin-bottom: 4px; }
p { margin-top: 2px; margin-bottom: 2px; }
"""
# More logs than this side by side would be too narrow to read.
_FACTS_BESIDE = 4
_CAUTION = (
    "Recorded values are shown as they are in the log. A deviation is a reason to look closer, "
    "not proof of a fault."
)


@dataclass
class Report:
    title: str
    comment: str = ""
    # A heading and its names and values.
    facts: list[tuple[str, list[tuple[str, str]]]] = field(default_factory=list)
    panels: list[Panel] = field(default_factory=list)
    graph_notes: list[str] = field(default_factory=list)
    tables: list[tuple[str, TableData]] = field(default_factory=list)


def calculations_table(series: Sequence[Series]) -> TableData:
    """How each calculated channel was made."""
    rows = [
        (s.name, made.operation, " and ".join(made.inputs), made.method, "\n".join(made.notes))
        for s in series
        if (made := s.channel.derivation)
    ]
    return TableData(("Channel", "Calculation", "From", "Method", "Notes"), rows)


def write_report(target: Path, report: Report, originals: Sequence[Path]) -> int:
    """Write the PDF and return its number of pages. The original logs are never overwritten."""
    refuse_original(target, originals)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setResolution(_RESOLUTION)
    writer.setTitle(report.title)
    writer.setCreator(f"Universal VCDS {__version__}")
    writer.setPageLayout(
        QPageLayout(
            QPageSize(QPageSize.PageSizeId.A4),
            QPageLayout.Orientation.Landscape,
            QMarginsF(*[_MARGIN_MM] * 4),
            QPageLayout.Unit.Millimeter,
        )
    )
    area = QSizeF(writer.width(), writer.height() - _FOOTER)
    document = build_document(report, area)
    pages = document.pageCount()
    created = f"Universal VCDS {__version__}, {datetime.now():%Y-%m-%d %H:%M}"
    painter = QPainter(writer)
    context = QAbstractTextDocumentLayout.PaintContext()
    # The window may be dark, but paper is white.
    context.palette.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.black)
    for page in range(pages):
        if page:
            writer.newPage()
        shown = QRectF(0, page * area.height(), area.width(), area.height())
        painter.save()
        painter.translate(0, -shown.top())
        painter.setClipRect(shown)
        # One unit less, or the first line of the next page would be written here, unseen.
        context.clip = shown.adjusted(0, 0, 0, -1)
        document.property("graphs").page = shown
        document.documentLayout().draw(painter, context)
        painter.restore()
        painter.setFont(QFont(document.defaultFont().family(), 8))
        painter.setPen(Qt.GlobalColor.darkGray)
        footer = QRectF(0, area.height(), area.width(), _FOOTER)
        painter.drawText(footer, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, created)
        painter.drawText(
            footer,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
            f"Page {page + 1} of {pages}",
        )
    painter.end()
    # Written only when complete, so a failure cannot leave half a file.
    target.write_bytes(buffer.data().data())
    return pages


def paper(width: int, height: int) -> QImage:
    """A white picture. Its layout does not depend on the screen of this computer."""
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.setDotsPerMeterX(round(_RESOLUTION / 0.0254))
    image.setDotsPerMeterY(round(_RESOLUTION / 0.0254))
    image.fill(Qt.GlobalColor.white)
    return image


def build_document(report: Report, area: QSizeF) -> QTextDocument:
    document = QTextDocument()
    document.documentLayout().setPaintDevice(paper(1, 1))
    document.setUseDesignMetrics(True)
    document.setDocumentMargin(0)
    document.setDefaultFont(QFont("Segoe UI", 9))
    document.setDefaultStyleSheet(_STYLE)
    document.setPageSize(area)
    drawer = _GraphDrawer(document)
    document.documentLayout().registerHandler(_GRAPH, drawer)
    document.setProperty("graphs", drawer)

    parts = [f"<h1>{_text(report.title)}</h1>"]
    if report.comment.strip():
        parts.append(f"<p>{_text(report.comment.strip())}</p>")
    if report.facts:
        columns = [
            f'<td style="padding-right: 40px;"><h2>{_text(name)}</h2><table>'
            + "".join(
                f'<tr><td style="padding-right: 12px;">{_text(n)}</td><td>{_text(v)}</td></tr>'
                for n, v in facts
            )
            + "</table></td>"
            for name, facts in report.facts
        ]
        rows = (columns[i : i + _FACTS_BESIDE] for i in range(0, len(columns), _FACTS_BESIDE))
        parts.append(f"<table>{''.join(f'<tr>{''.join(row)}</tr>' for row in rows)}</table>")
    parts.append(f"<p><i>{_text(_CAUTION)}</i></p>")
    cursor = QTextCursor(document)
    cursor.insertHtml("".join(parts))
    if report.panels:
        _insert_heading(cursor, "Graphs")
        cursor.insertText("\n".join(report.graph_notes))
    for index, panel in enumerate(report.panels):
        drawer.panels.append(panel)
        graph = QTextCharFormat()
        graph.setObjectType(_GRAPH)
        graph.setProperty(_PANEL, index)
        cursor.insertBlock()
        cursor.insertText("\ufffc", graph)
    for heading, table in report.tables:
        if table.rows:
            cursor.movePosition(QTextCursor.MoveOperation.End)
            _insert_heading(cursor, heading)
            cursor.insertHtml(_table(table))
    _keep_headings_with_content(document)
    return document


def _insert_heading(cursor: QTextCursor, text: str) -> None:
    """Add a heading and an empty block after it."""
    block, letters = QTextBlockFormat(), QTextCharFormat()
    block.setHeadingLevel(2)
    block.setTopMargin(14)
    block.setBottomMargin(4)
    letters.setFontPointSize(12)
    letters.setFontWeight(QFont.Weight.Bold)
    cursor.insertBlock(block, letters)
    cursor.insertText(text)
    cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())


def _keep_headings_with_content(document: QTextDocument) -> None:
    """Start a new page before a heading that would be left alone at the bottom of one."""
    height = document.pageSize().height()
    layout = document.documentLayout()

    def page(block) -> int:
        # A line that does not fit is moved to the next page, but its block starts on this one.
        return int((layout.blockBoundingRect(block).bottom() - 1) // height)

    block = document.begin()
    while block.isValid():
        if block.blockFormat().headingLevel() == 2:
            # Of a table, the first row after the header row must fit too.
            following = block.next()
            if not following.text() and following.next().isValid():
                following = following.next()
            table = QTextCursor(following).currentTable()
            if table and table.rows() > 1:
                following = table.cellAt(1, 0).firstCursorPosition().block()
            if following.isValid() and page(following) != page(block):
                cursor = QTextCursor(block)
                fmt = QTextBlockFormat()
                fmt.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
                cursor.mergeBlockFormat(fmt)
        block = block.next()


class _GraphDrawer(QPyTextObject):
    """Places the panels among the text. A panel is never split between pages."""

    def __init__(self, document: QTextDocument) -> None:
        super().__init__(document)
        self.panels: list[Panel] = []
        self.page = QRectF()

    def intrinsicSize(self, document: QTextDocument, _position: int, fmt: QTextFormat) -> QSizeF:
        panel = self.panels[fmt.property(_PANEL)]
        width = document.pageSize().width()
        legend = legend_height(width, panel)
        return QSizeF(width, legend + panel.plot.height() + 6)

    def drawObject(
        self,
        painter: QPainter,
        rect: QRectF,
        _document: QTextDocument,
        _position: int,
        fmt: QTextFormat,
    ) -> None:
        # Qt also asks for the graphs of the next page, and they would not obey the clipping.
        if not self.page.contains(rect.center()):
            return
        panel = self.panels[fmt.property(_PANEL)]
        painter.save()
        height = draw_legend(painter, rect, panel)
        size = QSizeF(panel.plot.size())
        panel.draw(painter, QRectF(rect.topLeft(), size).translated(0, height))
        painter.restore()


def _legend(width: float, panel: Panel) -> list[tuple[str, str, float, float, int]]:
    """Name, colour, left edge, width and row of each channel. Names are cut only if they must be."""
    metrics = QFontMetricsF(QFont(*_LEGEND_FONT), paper(1, 1))
    places, x, row = [], 4.0, 0
    for series, colour in panel.members:
        name = metrics.elidedText(series.name, Qt.TextElideMode.ElideRight, width - 40)
        used = metrics.horizontalAdvance(name) + 4
        if x > 4 and x + 20 + used > width:
            x, row = 4.0, row + 1
        places.append((name, colour, x, used, row))
        x += used + 40
    return places


def legend_height(width: float, panel: Panel) -> float:
    return _LEGEND_ROW * (_legend(width, panel)[-1][-1] + 1)


def draw_legend(painter: QPainter, rect: QRectF, panel: Panel) -> float:
    """Draw the names of the channels at the top of `rect` and return the height that they took."""
    painter.setFont(QFont(*_LEGEND_FONT))
    for name, colour, x, width, row in _legend(rect.width(), panel):
        line = QRectF(rect.left() + x, rect.top() + row * _LEGEND_ROW, 14, _LEGEND_ROW)
        painter.fillRect(QRectF(line.left(), line.center().y() - 2, 14, 4), QColor(colour))
        painter.setPen(Qt.GlobalColor.black)
        text = QRectF(line.left() + 20, line.top(), width, _LEGEND_ROW)
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter, name)
    return legend_height(rect.width(), panel)


def _table(data: TableData) -> str:
    rows = data.rows[:MAX_ROWS]

    def cells(row: Sequence[str], tag: str, style: str) -> str:
        sides = ("right" if i in data.numeric_columns else "left" for i in range(len(row)))
        return "".join(
            f'<{tag} align="{side}" style="{style}">{_text(cell)}</{tag}>'
            for side, cell in zip(sides, row)
        )

    head = cells(data.headers, "th", "background-color: #e8ebef;")
    line = "border-bottom: 1px solid #c4c9cf;"
    body = "".join(f"<tr>{cells(row, 'td', line)}</tr>" for row in rows)
    left_out = ""
    if len(rows) < len(data.rows):
        left_out = f"<p>Only the first {len(rows)} of {len(data.rows)} rows are shown.</p>"
    return (
        f"{left_out}"
        '<table border="0" cellspacing="0" cellpadding="3" width="100%" '
        'style="font-size: 8pt;">'
        f"<thead><tr>{head}</tr></thead>{body}</table>"
    )


def _text(value: str) -> str:
    return html.escape(value).replace("\n", "<br>")


class ReportDialog(QDialog):
    """Asks for the heading and the user's own words."""

    def __init__(self, title: str, contents: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Report as PDF")
        self.resize(520, 300)
        self.heading = QLineEdit(title)
        self.heading.setAccessibleName("Heading")
        self.comment = QPlainTextEdit()
        self.comment.setAccessibleName("Comments")
        self.comment.setTabChangesFocus(True)
        self.comment.setPlaceholderText("Optional: what was measured, and what you noticed")
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Save as...")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form = QFormLayout()
        form.addRow("Heading:", self.heading)
        form.addRow("Comments:", self.comment)
        form.addRow("Contains:", plain_label(contents))
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)


def save_report(
    parent: QWidget, report: Report, contents: str, suggestion: Path, originals: Sequence[Path]
) -> str | None:
    """Ask for the heading, comments and file name. Returns a message once saved."""
    try:
        return _ask_and_write(parent, report, contents, suggestion, originals)
    finally:
        for panel in report.panels:
            panel.close()
            panel.deleteLater()


def _ask_and_write(
    parent: QWidget, report: Report, contents: str, suggestion: Path, originals: Sequence[Path]
) -> str | None:
    dialog = ReportDialog(report.title, contents, parent)
    accepted = dialog.exec()
    report.title = dialog.heading.text().strip() or report.title
    report.comment = dialog.comment.toPlainText()
    dialog.deleteLater()
    if not accepted:
        return None
    name, _ = QFileDialog.getSaveFileName(parent, "Save report", str(suggestion), "PDF (*.pdf)")
    if not name:
        return None
    try:
        pages = write_report(Path(name), report, originals)
    except (ExportError, OSError) as error:
        QMessageBox.critical(
            parent,
            "Universal VCDS",
            "The report was not saved. If it is open in another program, close it there first."
            f"\n\n{error}",
        )
        return None
    return f"Saved {pages} page(s) to {name}"
