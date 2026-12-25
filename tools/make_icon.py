"""Draw app/ui/icon.ico. Run again only when the design changes."""

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QPolygonF

SIZES = (16, 24, 32, 48, 64, 128, 256)
TARGET = Path(__file__).parents[1] / "app" / "ui" / "icon.ico"
BLUE = [(0.14, 0.70), (0.34, 0.70), (0.48, 0.24), (0.64, 0.52), (0.86, 0.36)]
ORANGE = [(0.14, 0.84), (0.42, 0.76), (0.62, 0.72), (0.86, 0.62)]


def draw(size: int) -> bytes:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#1d2733"))
    painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.2, size * 0.2)
    lines = [(BLUE, "#4ba0f7")]
    if size >= 32:  # one line is all that stays readable in the smallest sizes
        lines.insert(0, (ORANGE, "#e76624"))
    for points, colour in lines:
        pen = QPen(QColor(colour), max(size * 0.075, 1.8))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPolyline(QPolygonF([QPointF(x * size, y * size) for x, y in points]))
    painter.end()
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def main() -> int:
    application = QGuiApplication([])  # noqa: F841  (Qt needs it for painting)
    pictures = [draw(size) for size in SIZES]
    offset = 6 + 16 * len(SIZES)
    header, body = struct.pack("<HHH", 0, 1, len(SIZES)), b""
    for size, picture in zip(SIZES, pictures):
        side = size % 256  # the format writes 256 as 0
        header += struct.pack(
            "<BBBBHHII", side, side, 0, 0, 1, 32, len(picture), offset + len(body)
        )
        body += picture
    TARGET.write_bytes(header + body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
