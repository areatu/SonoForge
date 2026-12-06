"""Chamber-specific contour startup and biplane LA sequencing."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.keyboard_shortcuts import shortcut_label


def start_chamber_contour(
    self: Any,
    chamber: str,
    phase: str,
    view: str,
    *,
    model: bool = False,
    force_landmarks: bool = False,
    overlay: str,
    status: str,
) -> bool:
    if model:
        started = self._viewer.start_model_contour(chamber=chamber, phase=phase, view=view)
    else:
        started = self._viewer.start_contour(
            chamber=chamber,
            phase=phase,
            view=view,
            force_landmarks=force_landmarks,
        )
    if not started:
        return False
    self._viewer.clear_frame_overlay()
    self._viewer.append_frame_overlay(overlay)
    self._show_status(status)
    return True


def on_lav_bi(self: Any) -> None:
    has_a4c = self._has_chamber_contour("LA", "A4C", "ES")
    has_a2c = self._has_chamber_contour("LA", "A2C", "ES")
    if has_a4c and not has_a2c:
        self._lav_bi_active = True
        if start_chamber_contour(
            self,
            "LA",
            "ES",
            "A2C",
            model=False,
            force_landmarks=False,
            overlay=tr("status.lav2c_overlay"),
            status=tr("status.lav2c_status"),
        ):
            pass
        else:
            self._show_status(f"Load a frame first or cancel the active tool ({shortcut_label('cancel_tool')})")
        return
    self._lav_bi_active = True
    if start_chamber_contour(
        self,
        "LA",
        "ES",
        "A4C",
        model=False,
        force_landmarks=False,
        overlay=tr("status.lavbi_overlay"),
        status=tr("status.lavbi_status"),
    ):
        pass
    else:
        self._show_status(f"Load a frame first or cancel the active tool ({shortcut_label('cancel_tool')})")
