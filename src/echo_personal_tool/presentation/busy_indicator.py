"""Small, theme-aware waiting feedback; no application-wide event filters.

Qt widgets must be built on the GUI thread. ``preparing_dialog`` paints the
feedback before synchronous construction; its timer can animate only when that
thread yields. Decoders remain workers, so their feedback animates throughout.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QHideEvent, QPainter, QPaintEvent, QPen, QShowEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.user_preferences import load_user_preferences


def get_theme_tokens() -> dict[str, str]:
    # The early startup ring must not import the full theme facade (cine/scipy).
    from echo_personal_tool.presentation.dark_theme import get_theme_tokens as active_tokens

    return active_tokens()


class BusySpinner(QWidget):
    """A 28-DIP indeterminate ring; hidden spinners never run a timer."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        tokens: Mapping[str, str] | None = None,
        reduce_motion: bool | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._reduce_motion = reduce_motion
        self.setObjectName("busySpinner")
        self.setFixedSize(28, 28)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName(tr("busy.working"))
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(50)  # 20 fps is sufficient for a small status ring.
        self._timer.timeout.connect(self._advance)

    def set_appearance(self, tokens: Mapping[str, str], *, reduce_motion: bool) -> None:
        self._tokens = tokens
        self._reduce_motion = reduce_motion
        if reduce_motion:
            self._timer.stop()
        elif self.isVisible():
            self._timer.start()
        self.update()

    @property
    def is_animating(self) -> bool:
        return self._timer.isActive()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        reduced = load_user_preferences().reduce_motion if self._reduce_motion is None else self._reduce_motion
        if not reduced:
            self._timer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def _advance(self) -> None:
        self._angle = (self._angle + 18) % 360
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        tokens = self._tokens if self._tokens is not None else get_theme_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ring = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        pen = QPen(QColor(tokens["line.1"]), 2.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawEllipse(ring)
        pen.setColor(QColor(tokens["accent"]))
        painter.setPen(pen)
        painter.drawArc(ring, -self._angle * 16, 100 * 16)
        painter.end()


class BusyOverlay(QWidget):
    """Parent-local waiting veil with cancellable anti-flicker delay.

    It covers only its owner, never other windows/modal error messages. Repeated
    starts do not postpone the pending reveal. A stop before reveal cancels it.
    """

    def __init__(self, parent: QWidget, *, delay_ms: int = 180) -> None:
        super().__init__(parent)
        self.setObjectName("busyOverlay")
        self.setCursor(Qt.CursorShape.BusyCursor)
        self._delay_ms = delay_ms
        self._pending = False
        self._reveal = QTimer(self)
        self._reveal.setSingleShot(True)
        self._reveal.timeout.connect(self._show_feedback)
        self._spinner = BusySpinner(self)
        self._message = QLabel(self)
        self._message.setObjectName("busyMessage")
        self._message.setWordWrap(True)
        self._message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch()
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self._spinner)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(self._message)
        layout.addStretch()
        parent.installEventFilter(self)
        self.hide()

    def start(self, message: str) -> None:
        self._message.setText(message)
        self.setAccessibleName(message)
        if self._pending:
            return
        self._pending = True
        if self._delay_ms <= 0:
            self._show_feedback()
        else:
            self._reveal.start(self._delay_ms)

    def stop(self, *_args: object) -> None:
        self._pending = False
        self._reveal.stop()
        self.hide()

    def _show_feedback(self) -> None:
        if not self._pending:
            return
        parent = self.parentWidget()
        if parent is None or not parent.isVisible():
            self.stop()
            return
        tokens = get_theme_tokens()
        self._message.setStyleSheet(f"background: transparent; color: {tokens['text.1']};")
        self.setGeometry(parent.rect())
        self.raise_()
        self.show()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        parent = self.parentWidget()
        if watched is parent and parent is not None:
            if event.type() == QEvent.Type.Resize:
                self.setGeometry(parent.rect())
            elif event.type() in (QEvent.Type.Hide, QEvent.Type.Close):
                self.stop()
        return super().eventFilter(watched, event)

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        background = QColor(get_theme_tokens()["surface.0"])
        background.setAlpha(230)
        painter.fillRect(self.rect(), background)
        painter.end()


@contextmanager
def preparing_dialog(parent: QWidget | None, message: str | None = None) -> Iterator[None]:
    """Paint before construction, always remove before ``exec``/``show``.

    No processEvents: queued clicks/shortcuts must not re-enter an opener while
    it is halfway through construction. Exceptions propagate after cleanup.
    """
    if parent is None or not parent.isVisible():
        yield
        return
    overlay = BusyOverlay(parent.window(), delay_ms=0)
    overlay.start(message or tr("busy.opening_dialog"))
    overlay.repaint()
    try:
        yield
    finally:
        overlay.stop()
        overlay.deleteLater()
