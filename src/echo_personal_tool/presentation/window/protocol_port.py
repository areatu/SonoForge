"""Assembling the late-bound window port for protocol sessions."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.protocol_session import ProtocolSession
from echo_personal_tool.presentation.coordinators.protocol_coordinator import ProtocolWindowPort
from echo_personal_tool.presentation.protocol_step_bar import ProtocolStepBar


def build_protocol_port(self: Any) -> ProtocolWindowPort:
    from echo_personal_tool.presentation.viewer_clip_context import clip_modes, clip_view

    def ask_rap() -> tuple[float, bool]:
        from PySide6.QtWidgets import QInputDialog

        return QInputDialog.getDouble(
            self, tr("protocol.rap_other_title"), tr("protocol.rap_other_prompt"), 5.0, 0.0, 40.0, 0
        )

    return ProtocolWindowPort(
        create_bar=lambda: ProtocolStepBar(self._content_widget),
        create_session=lambda parent: ProtocolSession(
            self._controller,
            clip_context=lambda: (
                clip_modes(self._viewer, mmode_active=self._mmode_active),
                clip_view(self._viewer),
            ),
            parent=parent,
        ),
        tool_panel=lambda: self._tool_panel,
        finish_tool=lambda: self._finish_active_tool_shortcut(),
        open_reference=lambda: self._open_reference_dialog(),
        viewer_drawing=lambda: bool(self._viewer.is_contour_mode_active or self._viewer.is_linear_caliper_active),
        cancel_viewer_tool=lambda: self._viewer.cancel_active_tool(),
        show_status=lambda text: self._show_status(text),
        ask_rap=ask_rap,
        set_rap=lambda value: self._controller.set_calculator_input("rap", value),
    )
