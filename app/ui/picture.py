"""Saves the graphs as one PNG picture, to be put in a message or a document."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QImage, QPainter
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from app.export.csv_export import ExportError, refuse_original
from app.ui.pdf_report import draw_legend, legend_height, paper
from app.ui.plot_area import Panel, PlotArea

# Measures are in 1/96 inch, and each is drawn as this many pixels so that the text is sharp.
_SCALE = 2
_WIDTH = 1000
_MARGIN = 16
_GAP = 8
# Many programs cannot show a higher picture.
_MAX_HEIGHT = 10_000
_WRAP = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop


def draw_picture(panels: Sequence[Panel], heading: str, notes: Sequence[str]) -> QImage:
    """`panels` come from `PlotArea.report_panels`, with the width that `_WIDTH` leaves."""
    bold = QFont("Segoe UI", 10, QFont.Weight.Bold)
    plain = QFont("Segoe UI", 9)
    texts = [(heading, bold), ("\n".join(notes), plain)]
    room = _WIDTH - 2 * _MARGIN

    heights = [
        QFontMetricsF(font, paper(1, 1))
        .boundingRect(QRectF(0, 0, room, 1e6), _WRAP, text)
        .height()
        if text
        else 0
        for text, font in texts
    ]
    legends = [legend_height(room, p) for p in panels]
    total = 2 * _MARGIN + sum(h + _GAP for h in heights if h)
    total += sum(legend + p.plot.height() + _GAP for legend, p in zip(legends, panels))
    if total > _MAX_HEIGHT:
        raise ExportError(
            f"{len(panels)} graphs are too many for one picture. Tick fewer channels, or use the "
            "PDF report."
        )

    image = paper(_WIDTH * _SCALE, round(total * _SCALE))
    if image.isNull():
        raise ExportError("There is not enough memory for the picture.")
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(_SCALE, _SCALE)
    y = float(_MARGIN)
    for (text, font), used in zip(texts, heights):
        if used:
            painter.setFont(font)
            painter.setPen(Qt.GlobalColor.black)
            painter.drawText(QRectF(_MARGIN, y, room, used + 1), _WRAP, text)
            y += used + _GAP
    for legend, panel in zip(legends, panels):
        draw_legend(painter, QRectF(_MARGIN, y, room, legend), panel)
        y += legend
        painter.save()
        panel.draw(painter, QRectF(_MARGIN, y, room, panel.plot.height()))
        painter.restore()
        y += panel.plot.height() + _GAP
    painter.end()
    return image


def write_picture(
    target: Path, view: PlotArea, heading: str, originals: Sequence[Path]
) -> QSize:
    """Draw what the graph shows on white and return the size in pixels."""
    refuse_original(target, originals)
    panels = view.report_panels(_WIDTH - 2 * _MARGIN)
    try:
        image = draw_picture(panels, heading, view.notes)
    finally:
        for panel in panels:
            panel.close()
            panel.deleteLater()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ExportError("The picture could not be made.")
    # Written only when complete, so a failure cannot leave half a file.
    target.write_bytes(buffer.data().data())
    return image.size()


def save_picture(
    parent: QWidget, view: PlotArea, heading: str, suggestion: Path, originals: Sequence[Path]
) -> str | None:
    """Ask for the file name. Returns a message once saved."""
    name, _ = QFileDialog.getSaveFileName(
        parent, "Save graph as picture", str(suggestion), "PNG picture (*.png)"
    )
    if not name:
        return None
    try:
        size = write_picture(Path(name), view, heading, originals)
    except (ExportError, OSError) as error:
        QMessageBox.critical(parent, "Universal VCDS", f"The picture was not saved.\n\n{error}")
        return None
    return f"Saved a picture of {size.width()} x {size.height()} pixels to {name}"
