"""Frameless title bar of the PACS loader («Загрузка с сервера»).

The loader is frameless on purpose — it is a sheet over the viewer — so it
carries its own 35-px bar with the title, the server/transport pills, the
maximize/restore button, and the close button.  Building it here rather than
inside the dialog's ``_build_ui`` keeps that method reading as a list of blocks
(title, search, period, filters, master–detail, footer) instead of one ~220-line
body.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.icon_loader import load_svg_icon
from echo_personal_tool.presentation.ui_metrics import icon_button_size, line_height, title_bar_height

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Mapping


def _load_centered_icon(name: str, color: str | None) -> QIcon:
    """Render a window-control glyph without toolbar text-gap padding."""
    return load_svg_icon(name, color=color, gap_ratio=0.0)


class _PacsTitleBarController(QObject):
    """Sync maximize/restore glyph and support double-click caption zoom."""

    def __init__(
        self,
        bar: QWidget,
        dialog: QWidget,
        maximize_button: QPushButton,
        icon_color: str | None,
        on_toggle_maximize: Callable[[], None],
    ) -> None:
        super().__init__(bar)
        self._dialog = dialog
        self._maximize_button = maximize_button
        self._icon_color = icon_color
        self._on_toggle = on_toggle_maximize
        self.sync()
        dialog.installEventFilter(self)
        bar.installEventFilter(self)

    def sync(self) -> None:
        maximized = bool(self._dialog.isMaximized())
        glyph = "restore" if maximized else "maximize"
        caption = tr("system_bar.restore") if maximized else tr("system_bar.maximize")
        self._maximize_button.setIcon(_load_centered_icon(glyph, self._icon_color))
        self._maximize_button.setToolTip(caption)
        self._maximize_button.setAccessibleName(caption)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._dialog and event.type() == QEvent.Type.WindowStateChange:
            self.sync()
        elif event.type() == QEvent.Type.MouseButtonDblClick:
            mouse_button = getattr(event, "button", None)
            if callable(mouse_button) and mouse_button() == Qt.MouseButton.LeftButton:
                self._on_toggle()
                return True
        return super().eventFilter(watched, event)


def _default_toggle_maximize(dialog: QWidget) -> None:
    if dialog.isMaximized():
        dialog.showNormal()
    else:
        dialog.showMaximized()


def build_pacs_title_bar(
    dialog: QWidget,
    tokens: Mapping[str, str],
    *,
    on_close: Callable[[], None],
    on_toggle_maximize: Callable[[], None] | None = None,
) -> tuple[QWidget, QLabel, QLabel, QLabel, QPushButton]:
    """Build the bar and hand back its live widgets.

    Returns ``(bar, server_pill, transport_pill, title_label, close_button)``:
    the dialog keeps the pills (it updates their text) and the close button
    (``closeEvent`` checks whether focus sits on it), while ``maximizeButton``
    lives on *bar* right next to ``closeButton``.
    """
    bar = QWidget()
    bar.setObjectName("pacsTitleBar")
    bar.setFixedHeight(title_bar_height(dialog))
    bar.setStyleSheet(f"background: {tokens['surface.0']};")
    layout = QHBoxLayout(bar)
    layout.setContentsMargins(10, 0, 4, 0)
    layout.setSpacing(8)

    title_label = QLabel(tr("dialog.orthanc.title"))
    title_label.setStyleSheet(f"color: {tokens['text.1']}; font-weight: bold; border: none;")
    layout.addWidget(title_label)

    # The server pill says which host answered; the transport pill only appears
    # when the transport is not the plain DICOMweb path (see _update_transport_pill).
    server_pill = QLabel(tr("orthanc.checking_server"))
    server_pill.setStyleSheet(f"color: {tokens['text.2']}; border: none; padding-left: 6px;")
    layout.addWidget(server_pill)
    transport_pill = QLabel()
    transport_pill.setStyleSheet(f"color: {tokens['state.warn']}; font-weight: bold; border: none; padding-left: 6px;")
    transport_pill.hide()
    layout.addWidget(transport_pill)
    layout.addStretch(1)

    icon_color = tokens.get("text.1")
    icon_side = max(12, min(16, line_height(dialog) - 4))
    icon_size = QSize(icon_side, icon_side)
    button_qss = "padding: 0px; margin: 0px; min-width: 0px;"
    toggle_cb = on_toggle_maximize or (lambda: _default_toggle_maximize(dialog))

    controls = QHBoxLayout()
    controls.setContentsMargins(0, 0, 0, 0)
    controls.setSpacing(4)

    maximize_button = QPushButton()
    maximize_button.setObjectName("maximizeButton")
    btn_w, btn_h = icon_button_size(maximize_button, "×")
    maximize_button.setFixedSize(btn_w, btn_h)
    maximize_button.setIconSize(icon_size)
    maximize_button.setStyleSheet(button_qss)
    controller = _PacsTitleBarController(bar, dialog, maximize_button, icon_color, toggle_cb)

    def _on_maximize_clicked() -> None:
        toggle_cb()
        controller.sync()

    maximize_button.clicked.connect(_on_maximize_clicked)
    for label in (title_label, server_pill, transport_pill):
        label.installEventFilter(controller)
    controls.addWidget(maximize_button)

    close_button = QPushButton()
    close_button.setIcon(_load_centered_icon("close", icon_color))
    close_button.setObjectName("closeButton")
    close_button.setToolTip(tr("system_bar.close"))
    close_button.setAccessibleName(tr("system_bar.close"))
    close_button.setFixedSize(btn_w, btn_h)
    close_button.setIconSize(icon_size)
    close_button.setStyleSheet(button_qss)
    close_button.clicked.connect(on_close)
    controls.addWidget(close_button)

    layout.addLayout(controls)
    return bar, server_pill, transport_pill, title_label, close_button


__all__ = ["build_pacs_title_bar"]
