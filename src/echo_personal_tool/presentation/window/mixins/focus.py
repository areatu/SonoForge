"""Feature methods for WindowFocus (extracted)."""

from __future__ import annotations

from typing import Any, cast

from PySide6.QtWidgets import QApplication

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.services.measurement_results_formatter import format_results_overlay
from echo_personal_tool.presentation.coordinators.report_coordinator import instance_label as _loaded_file_label
from echo_personal_tool.presentation.focus_mode import FocusHeaderInfo, measurement_lines, should_enter_focus
from echo_personal_tool.presentation.window.focus_surfaces import apply_focus_surfaces, focus_demographics


class WindowFocusMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _focus_layout_active: Any
    _slider_navigating: Any

    def _focus_allowed(self: Any) -> bool:
        """Whether the view may be shown at all.

        Focus is a view of one image: Multiview shows two clips by definition,
        so the mode is refused there instead of tearing the comparison apart.
        """
        return not self._multiview_mode

    def focus_mode_active(self: Any) -> bool:
        """True while the tab shows the focus view (S-02: the state is the tab's)."""
        tab = self._focus_tab_state()
        if tab is not None:
            return bool(tab.focus_mode)
        return cast(bool, self._focus_layout_active)

    def toggle_focus_mode(self: Any) -> None:
        """F — the way in and out of the single-file focus view (§4.8).

        Entering needs a loaded clip and a single-file workspace; the refusal
        explains itself in the status bar instead of silently doing nothing.
        """
        if self.focus_mode_active() or self._focus_layout_active:
            self._set_focus_mode(False, decided=True)
            return
        if not self._focus_allowed() or not self._has_loaded_study:
            self._show_status(tr("focus.load_first") if not self._has_loaded_study else tr("focus.unavailable"))
            return
        studies = self._active_studies()
        if not should_enter_focus(enabled=True, studies=studies):
            self._show_status(tr("focus.unavailable"))
            return
        self._set_focus_mode(True, decided=True)

    def _active_studies(self: Any) -> list:
        """Clips of the active tab, or of the controller when tabs are off."""
        tab = self._focus_tab_state()
        if tab is not None and tab.studies:
            return list(tab.studies)
        return list(getattr(self._controller, "studies", ()) or ())

    def _set_focus_mode(self: Any, enabled: bool, *, decided: bool, announce: bool = True) -> None:
        """Apply the mode to the window and remember it on the tab.

        The layout document is never touched: focus is an overlay over the
        chosen preset, and a restart must not resume in it (the tab owns the
        flag, the preference file does not).
        """
        enabled = bool(enabled)
        changed = enabled != self._focus_layout_active
        self._focus_layout_active = enabled
        tab = self._focus_tab_state()
        if tab is not None:
            self._tabs.set_focus_mode(tab.tab_id, enabled, decided=decided)
        if changed:
            self._rebuild_layout()
        apply_focus_surfaces(self)
        if changed and announce:
            self._show_status(tr("focus.entered") if enabled else tr("focus.left"))

    def _sync_focus_from_tab(self: Any) -> None:
        """Show the focus view the active tab remembers (S-02, called on tab switches).

        The coordinator asks this hook next to ``ReportCoordinator.mode_page``: that is
        the moment the surface changes, and the moment a tab's own mode could
        go stale.  A Multiview session always wins — two clips are not «one
        file», so the mode is dropped rather than shown around a comparison.
        """
        tab = self._focus_tab_state()
        if tab is None:
            return
        desired = bool(tab.focus_mode) and not self._multiview_mode
        if desired == self._focus_layout_active:
            return
        self._set_focus_mode(desired, decided=False, announce=False)

    def _maybe_enter_focus(self: Any, studies: list) -> None:
        """§4.8: a fresh single-file load opens focus by itself (UQ-02).

        Runs once per source (``focus_decided``): an explicit exit with F is
        not undone by reloading the same tab, while a new source — a different
        file or a replaced folder — gets its own decision.
        """
        tab = self._focus_tab_state()
        if tab is not None and tab.focus_decided:
            self._sync_focus_from_tab()
            return
        enter = (
            should_enter_focus(
                enabled=bool(self._layout_document.single_file_focus),
                studies=studies,
            )
            and not self._multiview_mode
        )
        self._set_focus_mode(enter, decided=True, announce=False)

    def _focus_cine_state(self: Any) -> dict[str, object]:
        """Current transport facts of the main viewer, in the plate's own names."""
        state = self._controller.state_manager.snapshot
        return {
            "playing": bool(state.is_playing),
            "current_frame": int(state.current_frame_index),
            "total_frames": int(state.total_frames),
            "fps": float(state.fps or 0.0),
        }

    def _focus_header_info(self: Any) -> FocusHeaderInfo:
        """File facts for the strip: name, projection, patient, study date."""
        state = self._controller.state_manager.snapshot
        instance = state.instance
        if instance is None:
            return FocusHeaderInfo()
        demographics = focus_demographics(self, instance)
        return FocusHeaderInfo(
            file_label=_loaded_file_label(instance),
            projection=(instance.series_description or "").strip(),
            patient=getattr(demographics, "name", "") or "",
            date=getattr(demographics, "study_date", "") or "",
        )

    def _focus_measurement_text(self: Any) -> str:
        """Plain-text summary of this file's values (same formatter as the overlay)."""
        state = self._controller.state_manager.snapshot
        snapshot = self._controller.compute_overlay_snapshot(state)
        return format_results_overlay(
            snapshot,
            time_calibrated=self._viewer.doppler.is_time_calibrated(),
            length_display_unit=self._user_preferences.length_display_unit,
        )

    def _sync_focus_measurements(self: Any) -> None:
        """Refresh the card from the current clip (cheap: no rebuild, no re-read)."""
        if self._focus_layer is None or not self._focus_layout_active:
            return
        self._focus_layer.set_measurements(measurement_lines(self._focus_measurement_text()))

    def _copy_focus_measurements(self: Any) -> None:
        """«Копировать»: the file facts and its values, as one plain-text block."""
        lines = measurement_lines(self._focus_measurement_text())
        if not lines:
            return
        from echo_personal_tool.presentation.focus_mode import copy_text

        info = self._focus_header_info()
        text = copy_text(info, lines, title=tr("focus.card.title"))
        QApplication.clipboard().setText(text)
        self._show_status(tr("focus.copied", count=len(lines)))

    def _on_focus_frame_selected(self: Any, index: int) -> None:
        """The floating plate seeks the same controller the built-in slider drives."""
        state = self._controller.state_manager.snapshot
        if state.total_frames <= 1:
            return
        self._slider_navigating = True
        self._controller.state_manager.set_frame(max(0, min(int(index), state.total_frames - 1)))

    def _sync_focus_view(self: Any) -> None:
        """Push the current state into the strip and the plate (called on each frame)."""
        if not self._focus_layout_active:
            return
        if self._focus_header is not None:
            self._focus_header.set_info(self._focus_header_info())
        if self._focus_layer is not None:
            self._focus_layer.set_cine_state(**self._focus_cine_state())
        self._sync_focus_measurements()
