"""Bind viewer-local feedback to real decode lifecycle, not status strings."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Slot
from PySide6.QtWidgets import QWidget

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation.busy_indicator import BusyOverlay

if TYPE_CHECKING:
    from echo_personal_tool.application.app_controller import AppController


class DecodeBusyOverlay(BusyOverlay):
    """Qt-owned slots disconnect safely when the owning viewer is destroyed."""

    @Slot()
    def decoding_started(self) -> None:
        self.start(tr("busy.decoding"))

    @Slot(object)
    def state_changed(self, state: object) -> None:
        if isinstance(state, ViewerState) and not state.decode_in_progress:
            self.stop()


def install_decode_busy_feedback(controller: AppController, viewer: QWidget) -> BusyOverlay:
    """Stop on first usable frame, failure, or session reset; no playback spinner."""
    overlay = DecodeBusyOverlay(viewer)
    overlay.setObjectName("decodeBusyOverlay")
    controller.decode_started.connect(overlay.decoding_started)
    controller.decode_finished.connect(overlay.stop)
    controller.frame_load_failed.connect(overlay.stop)
    controller.state_manager.state_changed.connect(overlay.state_changed)
    return overlay
