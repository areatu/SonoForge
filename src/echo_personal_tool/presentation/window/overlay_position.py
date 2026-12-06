"""Restoring per-study and per-instance results-overlay positions."""

from __future__ import annotations

from typing import Any


def restore_results_overlay_position(self: Any, instance_uid: str | None) -> None:
    instance = self._controller.state_manager.snapshot.instance
    study_uid = self._controller.resolve_study_uid(instance)
    if study_uid != self._current_overlay_study_uid:
        self._current_overlay_study_uid = study_uid
        if study_uid in self._study_overlay_positions:
            x_ratio, y_ratio = self._study_overlay_positions[study_uid]
            self._viewer.set_results_overlay_position(x_ratio, y_ratio, custom=True)
            return
        if self._last_overlay_position is not None:
            x_ratio, y_ratio = self._last_overlay_position
            self._viewer.set_results_overlay_position(x_ratio, y_ratio, custom=True)
            return
        self._viewer.reset_results_overlay_to_default()
        return
    if instance_uid and instance_uid in self._instance_overlay_positions:
        x_ratio, y_ratio = self._instance_overlay_positions[instance_uid]
        self._viewer.set_results_overlay_position(x_ratio, y_ratio, custom=True)
        return
    if self._last_overlay_position is not None:
        x_ratio, y_ratio = self._last_overlay_position
        self._viewer.set_results_overlay_position(x_ratio, y_ratio, custom=True)
        return
    self._viewer.reset_results_overlay_to_default()
