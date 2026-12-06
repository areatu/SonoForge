"""Toggling cine phase markers while respecting manual overrides."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr


def toggle_phase_markers(self: Any) -> None:
    """«D/S маркеры»: force ED/ES detection for the current echo clip.

    Automatic detection is deliberately conservative: it waits for a
    positive cardiac label in the DICOM header, which many exported cine
    clips (and every MP4) do not carry.  This is the physician's explicit
    per-clip override — it never changes the metadata gate globally and it
    still refuses a spectral Doppler / M-mode time axis.
    """
    state = self._controller.state_manager.snapshot
    instance = getattr(state, "instance", None)
    uid = getattr(instance, "sop_instance_uid", "") or ""
    if instance is None or getattr(instance, "clip_mode", "2d") != "2d":
        self._show_hint(tr("status.ds_markers_unavailable"))
        return
    forced = self._phase_markers_forced()
    if uid in forced:
        forced.discard(uid)
        enabled = False
    else:
        forced.add(uid)
        enabled = True
    self._show_hint(tr("status.ds_markers_on") if enabled else tr("status.ds_markers_off"))
    # Invalidate the cache key so the same clip is re-detected (or cleared)
    # with the override; the worker's generation guard discards late runs.
    self._phase_timeline_key = None
    self._sync_phase_timeline(state, uid or None)
    self._sync_tool_button_active()
