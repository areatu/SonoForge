"""Progress of a background server download as a ring in the status bar.

«Продолжить работу» hides the download dialog, and with it the only progress
bar. The ring says how far the batch is without bringing the dialog back, and
takes no more room than one icon next to the permanent status-bar labels.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QProgressBar, QWidget

from echo_personal_tool.application.download_batch import DownloadBatchSnapshot
from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.dark_theme import get_theme_tokens

_SIZE = 16
_STROKE = 3.0


class DownloadProgressRing(QProgressBar):
    """A progress bar (value and accessibility role included) painted as a ring."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("downloadProgressRing")
        self.setRange(0, 100)
        self.setTextVisible(False)
        self.setFixedSize(_SIZE, _SIZE)
        self.hide()

    def show_batch(self, batch: DownloadBatchSnapshot | None) -> None:
        """Mirror a running batch that was sent to the background, else hide."""
        if batch is None or not batch.active or not batch.background_requested:
            self.hide()
            return
        percent = int(batch.progress * 100)
        self.setValue(percent)
        text = tr(
            "orthanc.background_progress",
            percent=percent,
            current=min(batch.completed + 1, batch.total),
            total=batch.total,
        )
        self.setToolTip(text)
        self.setAccessibleName(text)
        self.show()
        # QProgressBar repaints only once its own (linear) chunk would grow by a
        # visible step, which on 16 px skips most of the values.
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        tokens = get_theme_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        inset = _STROKE / 2
        ring = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        pen = QPen(QColor(tokens["line.2"]), _STROKE)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)
        painter.drawEllipse(ring)
        pen.setColor(QColor(tokens["accent"]))
        painter.setPen(pen)
        # Qt counts angles in 1/16° counter-clockwise from three o'clock.
        painter.drawArc(ring, 90 * 16, -round(self.value() * 360 * 16 / 100))
        painter.end()
