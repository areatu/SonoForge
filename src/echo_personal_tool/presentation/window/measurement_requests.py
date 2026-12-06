"""Caliper startup, heart-rate results and FPS override requests."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.measurement_catalog import format_measurement as _fmt
from echo_personal_tool.presentation.display_formats import format_confidence_pct, format_fps


def on_caliper_requested(self: Any, label: str | None = None) -> None:
    if self._multiview_tool_blocked("caliper"):
        return
    if label:
        if self._viewer.start_linear_caliper_for(label):
            self._show_status(tr("status.linear_caliper_tool", label=label))
        else:
            self._show_status("Load a frame first")
        return
    if self._viewer.is_caliper_repeat_mode:
        # Scanner-like toggle: while the generic caliper is armed, the
        # button (like the L hotkey) switches it off. Every click pair
        # commits one measurement and immediately arms the next DistN.
        self._viewer.toggle_linear_caliper()
        self._show_status(tr("status.linear_caliper_off"))
        return
    if activated := self._viewer.activate_generic_dist_caliper():
        self._show_status(tr("status.linear_caliper_tool", label=activated))
    else:
        self._show_status("Load a frame first")


def on_heart_rate_result(self: Any, bpm: float, confidence: float, method: str) -> None:
    method_label = {
        "optical_flow": "Optical Flow",
        "area_time": "Area-Time",
        "combined": "Combined",
        "ecg": "ECG",
        "burned_ecg": "Burned ECG",
    }.get(method, method)
    hr_str = _fmt("hr", bpm, "bpm")
    msg = f"HR: {hr_str} BPM ({method_label}, conf {format_confidence_pct(confidence)})"
    self._show_status(msg)
    # Calculator source for cardiac output when the clip has no DICOM HR (Э11).
    self._controller.record_heart_rate_estimate(bpm, method)
    overlay = self._viewer.results_overlay_text()
    hr_line = f"HR: {hr_str} BPM"
    # One HR line ever: a repeated press updates it instead of stacking
    # another «HR: …» under the previous ones (eight rows in one box).
    lines = [line for line in overlay.split("\n") if line and not line.startswith("HR: ")]
    lines.append(hr_line)
    self._viewer.set_results_overlay("\n".join(lines))


def on_fps_override_requested(self: Any) -> None:
    """Double-click on the transport's «FPS: …»: retime the current clip.

    Session-scoped: the value is stored per SOP Instance UID, so the clip
    keeps it while the study is open, and every consumer of
    ``frame_time_ms`` (playback pacing, phase timeline, Auto-HR) picks it
    up from the re-emitted state.
    """
    snapshot = self._controller.state_manager.snapshot
    if snapshot.instance is None:
        self._show_status(tr("status.load_first"))
        return
    from PySide6.QtWidgets import QInputDialog

    current_ms = snapshot.frame_time_ms or snapshot.instance.frame_time_ms or 33.3
    current_fps = 1000.0 / current_ms if current_ms > 0 else 30.0
    value, accepted = QInputDialog.getDouble(
        self,
        tr("viewer.fps_override_title"),
        tr("viewer.fps_override_label"),
        round(current_fps, 1),
        1.0,
        240.0,
        1,
    )
    if not accepted:
        return
    fps = float(value)
    self._controller.set_frame_time_override(1000.0 / fps if fps > 0 else None)
    self._show_status(tr("viewer.fps_override_applied", fps=format_fps(fps)))
