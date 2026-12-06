"""Opening the strain-curves window for the current analysis."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr


def on_strain_curves_requested(self: Any) -> None:
    """Reopen the strain window on the curves page (issue #6)."""
    result = self._strain_result_for_window
    if result is None:
        self._show_status(tr("status.strain_curves_need_data"))
        return
    window = self._ensure_strain_window()
    window.set_position(self._ste_position)
    window.set_study(self._controller.strain_study())
    window.set_stress_echo(self._controller.stress_echo)
    # Reuse metadata captured at the last run — show_result stores it on
    # the window, and the curves page reopens the same result.
    snapshot = self._controller.state_manager.snapshot
    spacing = snapshot.effective_pixel_spacing or (1.0, 1.0)
    instance = getattr(snapshot, "instance", None)
    window.show_result(
        result,
        frames=self._strain_frames_for_window,
        study_uid="" if instance is None else str(getattr(instance, "study_instance_uid", "") or ""),
        sop_instance_uid="" if instance is None else str(getattr(instance, "sop_instance_uid", "") or ""),
        pixel_spacing_mm=(float(spacing[0]), float(spacing[1])),
    )
    window.show_curves()
