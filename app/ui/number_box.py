"""Number field that understands both decimal separators."""

from __future__ import annotations

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QDoubleSpinBox


class NumberBox(QDoubleSpinBox):
    """Shows a decimal point, as every table does, and also accepts a typed comma.

    Without this, "0,25" would be read as 25: the point locale takes a comma for a
    thousands separator.
    """

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setAccessibleName(name)
        self.setLocale(QLocale(QLocale.Language.C))
        self.setKeyboardTracking(False)
        # A log dragged here must reach the window instead of becoming text.
        self.lineEdit().setAcceptDrops(False)

    def _with_point(self, text: str) -> str:
        suffix = self.suffix()
        number = text.removesuffix(suffix) if suffix else text
        return number.replace(",", ".") + text[len(number) :]

    def validate(self, text: str, position: int):
        return super().validate(self._with_point(text), position)

    def valueFromText(self, text: str) -> float:
        return super().valueFromText(self._with_point(text))

    def textFromValue(self, value: float) -> str:
        text = f"{value:.{self.decimals()}f}"
        return text.rstrip("0").rstrip(".") if "." in text else text
