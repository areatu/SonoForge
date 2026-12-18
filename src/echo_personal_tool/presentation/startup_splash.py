"""Early startup feedback: real checkpoints and hand-off after the window paints.

This module must remain independent of main_window, numpy, scipy and service
composition. Widget construction stays on the GUI thread; synchronous imports
can pause the ring, but never advance the displayed stage on a timer.
"""

from __future__ import annotations

import logging
from pathlib import Path
from time import perf_counter

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QPainter, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from echo_personal_tool import __version__
from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.preferences_contract import UserPreferences
from echo_personal_tool.presentation.busy_indicator import BusySpinner
from echo_personal_tool.presentation.theme.palettes import get_palette_tokens, is_dark_theme
from echo_personal_tool.presentation.theme.system_theme import resolve_theme_id
from echo_personal_tool.resources.bundled_fonts import ui_font

_LOG = logging.getLogger(__name__)
STAGES = ("settings", "components", "services", "appearance", "graphics", "workspace", "window")


class StartupSplash(QWidget):
    """420×260 logical pixels at normal fonts; no fake progress or minimum time."""

    ready = Signal()

    def __init__(self, preferences: UserPreferences, *, profile: str = "full", started_at: float | None = None) -> None:
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("startupSplash")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle("SonoForge")
        self._profile = profile
        self._font_scale = max(1.0, preferences.ui_font_size / 13)
        self._theme_id = resolve_theme_id(preferences.theme_mode)
        self._tokens = get_palette_tokens(self._theme_id, accent_palette=preferences.accent_palette)
        self._started = started_at if started_at is not None else perf_counter()
        self._stage_started = self._started
        self._stage = 0
        self._timings: list[tuple[str, float]] = []
        self._finished = False
        self._window: QWidget | None = None
        self._pending_finish = False
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(8)
        header = QHBoxLayout()
        logo = self._logo = QLabel()
        self._refresh_logo()
        header.addWidget(logo)
        captions = QVBoxLayout()
        captions.setSpacing(0)
        title = self._title = QLabel("SonoForge")
        title.setFont(ui_font(pixel_size=round(22 * self._font_scale), bold=True))
        title.setStyleSheet(f"font-size: {round(22 * self._font_scale)}px; font-weight: 700;")
        captions.addWidget(title)
        subtitle = self._subtitle = QLabel(
            tr(
                "splash.version_profile",
                version=__version__,
                profile=tr("splash.presenter" if profile == "presenter" else "splash.full"),
            )
        )
        subtitle.setFont(ui_font(pixel_size=round(11 * self._font_scale)))
        captions.addWidget(subtitle)
        header.addLayout(captions, 1)
        root.addLayout(header)
        divider = self._divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background: {self._tokens['line.1']};")
        root.addWidget(divider)
        self._labels: list[QLabel] = []
        self._markers: list[QLabel] = []
        self._rings: list[BusySpinner] = []
        for stage in STAGES:
            row = QHBoxLayout()
            row.setSpacing(8)
            marker = QLabel("·")
            marker.setObjectName(f"splashMarker_{stage}")
            marker.setFixedWidth(round(16 * self._font_scale))
            marker.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ring = BusySpinner(self, tokens=self._tokens, reduce_motion=preferences.reduce_motion)
            ring.setFixedSize(round(16 * self._font_scale), round(16 * self._font_scale))
            label = QLabel(tr(f"splash.{stage}"))
            label.setObjectName(f"splashStage_{stage}")
            label.setFont(ui_font(pixel_size=round(12 * self._font_scale)))
            label.setWordWrap(True)
            row.addWidget(marker)
            row.addWidget(ring)
            row.addWidget(label, 1)
            root.addLayout(row)
            self._labels.append(label)
            self._markers.append(marker)
            self._rings.append(ring)
        self.setStyleSheet(f"QLabel {{ color: {self._tokens['text.1']}; background: transparent; }}")
        self.resize(420, max(260, self.minimumSizeHint().height()))
        self._subtitle.setStyleSheet(
            f"color: {self._tokens['text.2']}; font-size: {round(11 * self._font_scale)}px; font-weight: 400;"
        )
        self.stage("settings")

    def configure(self, preferences: UserPreferences) -> None:
        """Use the authenticated user's saved theme/language on resuming startup."""
        self._font_scale = max(1.0, preferences.ui_font_size / 13)
        self._title.setFont(ui_font(pixel_size=round(22 * self._font_scale), bold=True))
        self._title.setStyleSheet(f"font-size: {round(22 * self._font_scale)}px; font-weight: 700;")
        self._subtitle.setFont(ui_font(pixel_size=round(11 * self._font_scale)))
        self._theme_id = resolve_theme_id(preferences.theme_mode)
        self._tokens = get_palette_tokens(self._theme_id, accent_palette=preferences.accent_palette)
        self._refresh_logo()
        self._divider.setStyleSheet(f"background: {self._tokens['line.1']};")
        for marker in self._markers:
            marker.setFixedWidth(round(16 * self._font_scale))
        for ring in self._rings:
            ring.setFixedSize(round(16 * self._font_scale), round(16 * self._font_scale))
            ring.set_appearance(self._tokens, reduce_motion=preferences.reduce_motion)
        for stage, label in zip(STAGES, self._labels):
            label.setText(tr(f"splash.{stage}"))
        self._subtitle.setText(
            tr(
                "splash.version_profile",
                version=__version__,
                profile=tr("splash.presenter" if self._profile == "presenter" else "splash.full"),
            )
        )
        self.setStyleSheet(f"QLabel {{ color: {self._tokens['text.1']}; background: transparent; }}")
        self._subtitle.setStyleSheet(
            f"color: {self._tokens['text.2']}; font-size: {round(11 * self._font_scale)}px; font-weight: 400;"
        )
        self.stage(STAGES[self._stage])

    def _refresh_logo(self) -> None:
        resource = "logo_dark.png" if is_dark_theme(self._theme_id) else "logo.png"
        pixmap = QPixmap(str(Path(__file__).resolve().parents[1] / "resources" / resource))
        self._logo.setPixmap(
            pixmap.copy(155, 135, 650, 650).scaled(
                round(32 * self._font_scale),
                round(32 * self._font_scale),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def stage(self, name: str) -> None:
        """Advance only from a reached startup checkpoint; repaint without input dispatch."""
        now = perf_counter()
        _LOG.info("startup_stage=%s duration_ms=%.1f", STAGES[self._stage], (now - self._stage_started) * 1000)
        self._timings.append((STAGES[self._stage], round((now - self._stage_started) * 1000, 1)))
        self._stage_started = now
        self._stage = STAGES.index(name)
        for index, (label, marker, ring) in enumerate(zip(self._labels, self._markers, self._rings)):
            current = index == self._stage
            marker.setText("✓" if index < self._stage else "·")
            marker.setVisible(not current)
            ring.setVisible(current)
            color = self._tokens["text.1" if index <= self._stage else "text.2"]
            # A previous window/login can install application-wide QWidget QSS.
            # Qt gives that priority over setFont(); pin splash metrics locally.
            label.setStyleSheet(
                f"color: {color}; font-size: {round(12 * self._font_scale)}px; font-weight: {700 if current else 400};"
            )
            label.setFont(ui_font(pixel_size=round(12 * self._font_scale), bold=current))
        self.setAccessibleName(tr(f"splash.{name}"))
        layout = self.layout()
        if layout is not None:
            layout.activate()
        self.repaint()

    def present(self) -> None:
        """Centre on the startup screen, respecting its available work area."""
        if self._finished:
            return
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry().adjusted(24, 24, -24, -24)
            self.resize(min(420, area.width()), max(260, self.minimumSizeHint().height()))
            self.move(area.center() - self.rect().center())
        self.show()
        self.repaint()

    def finish_after_paint(self, window: QWidget) -> None:
        self._window = window
        window.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._window and event.type() == QEvent.Type.Paint and not self._pending_finish:
            self._pending_finish = True
            # Filter sees Paint before the handler; close only after it returns.
            QTimer.singleShot(0, self._after_paint)
        return super().eventFilter(watched, event)

    def _after_paint(self) -> None:
        if self._window is not None and self._window.isVisible():
            was_finished = self._finished
            self.finish()
            if not was_finished:
                self.ready.emit()
        else:
            self._pending_finish = False

    def finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        if self._window is not None:
            self._window.removeEventFilter(self)
            self._window = None
        self.hide()
        now = perf_counter()
        self._timings.append((STAGES[self._stage], round((now - self._stage_started) * 1000, 1)))
        # Retain early-import/service timings captured before logging was configured.
        _LOG.info("startup_splash_finished duration_ms=%.1f stages_ms=%s", (now - self._started) * 1000, self._timings)

    def closeEvent(self, event: QCloseEvent) -> None:
        # Alt+F4 must not imply cancellation while initialization still runs.
        event.ignore()

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(self._tokens["line.1"]), 1))
        painter.setBrush(QColor(self._tokens["surface.1"]))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
