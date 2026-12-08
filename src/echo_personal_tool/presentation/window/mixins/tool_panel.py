"""Feature methods for WindowToolPanel (extracted)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.localization import get_language, tr
from echo_personal_tool.domain.protocol_definitions import PROTOCOLS
from echo_personal_tool.presentation.coordinators.report_coordinator import study_profile_id
from echo_personal_tool.presentation.tool_context import sync_tool_panel_context
from echo_personal_tool.presentation.tool_panel import ToolPanel
from echo_personal_tool.presentation.window.study_profile import on_study_profile_changed
from echo_personal_tool.presentation.window.tool_panel_frame import _TOOL_PANEL_WIDTH, apply_tool_panel_frame


class WindowToolPanelMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _rail_panels_pinned: Any
    _tool_doppler_mode: Any
    _tool_panel: Any
    _viewing_mode_doppler: Any

    def _build_tool_panel(self: Any) -> None:
        """Create the tools and mount their patient editors in the top bar."""
        self._tool_panel = ToolPanel(self._user_preferences)
        self._tool_panel.edit_requested.connect(lambda _tool_id="": self._show_user_preferences(initial_tab="tools"))
        self._tool_panel.layout_changed.connect(self._on_tool_layout_changed)
        self._tool_panel.set_patient_metrics_host(self._system_bar.patient_metrics_host())

    def _study_profile_id(self: Any) -> str:
        """Active study profile of the workspace (item 11 of the 2026-11-06 list)."""
        return study_profile_id(self._user_preferences)

    def _available_protocols(self: Any) -> tuple[object, ...]:
        """Measurement protocols the panel card offers for the active study.

        The six protocols describe echocardiography steps (LV linear, Simpson,
        LA volume, diastolic function, aortic stenosis, TR/PASP).  An abdominal,
        renal or thyroid study has no use for them, so its card lists none —
        «лишние протоколы, мешающие работе» of the owner's brief.
        """
        from echo_personal_tool.domain.study_profiles import study_profile

        return PROTOCOLS if study_profile(self._study_profile_id()).cardiac else ()

    def _on_study_profile_changed(self: Any, profile_id: str) -> None:
        return on_study_profile_changed(self, profile_id)

    def _protocol_is_running(self: Any) -> bool:
        """Whether a protocol session currently drives the tool panel."""
        return bool(self._tool_panel.is_protocol_running())

    def _set_viewing_mode(self: Any, doppler: bool) -> None:
        """Switch the viewing context between «2D» and «Doppler» (SystemBar toggle)."""
        self._viewing_mode_doppler = bool(doppler)
        # When entering Doppler viewing mode, arm a Doppler tool so the panel
        # shows Doppler context; when returning to 2D, release it unless a
        # Doppler tool was explicitly armed by the user.
        if doppler and not self._tool_doppler_mode:
            self._tool_doppler_mode = "viewing"
        elif not doppler and self._tool_doppler_mode == "viewing":
            self._tool_doppler_mode = None
        self._refresh_tool_buttons()
        # Notify the viewer of the viewing-mode change so it can show/hide
        # Doppler overlays (spectrogram, velocity scale, …).
        if hasattr(self._viewer, "set_viewing_mode"):
            self._viewer.set_viewing_mode("doppler" if doppler else "2d")

    def _sync_doppler_tool_availability(self: Any) -> None:
        self._tool_panel.set_doppler_tool_availability(
            time_ok=self._viewer.doppler.is_time_calibrated(),
            vessel_ok=self._viewer.is_vessel_available(),
        )

    def _tool_panel_preferred_width(self: Any) -> int:
        """Width of the panel in the content splitter (280 legacy, 320 v2)."""
        if getattr(self._tool_panel, "is_v2", False):
            return int(self._tool_panel.preferred_width)
        return _TOOL_PANEL_WIDTH

    def _apply_tool_panel_frame(self: Any, preferences: Any) -> None:
        return apply_tool_panel_frame(self, preferences)

    def _on_content_splitter_moved(self: Any, _position: int, _index: int) -> None:
        panel = getattr(self, "_tool_panel", None)
        if panel is None or not getattr(panel, "is_v2", False):
            return
        if self._content_splitter.indexOf(panel) < 0:
            return
        self._panel_width_timer.start()

    def _on_tool_measurement_context_changed(self: Any, context: str) -> None:
        self._viewer.set_vessel_measurement_mode(context == "vessels")

    def _sync_tool_panel_context(self: Any) -> None:
        """Tell the 2.0 panel which viewer context it is in (§4.2)."""
        panel = getattr(self, "_tool_panel", None)
        if panel is not None:
            sync_tool_panel_context(panel, mmode_active=self._mmode_active, doppler=self._viewer.doppler)

    def _radial_context(self: Any) -> str:
        """Resolve the radial-menu mode (``2d``, ``m``, ``doppler``, ``us``, or ``vessels``)."""
        from echo_personal_tool.presentation.radial_menu_settings_dialog import resolve_window_radial_context

        return resolve_window_radial_context(self)

    def _radial_sector_labels(self: Any) -> tuple[tuple[str, str], ...]:
        """``(tool_id, caption)`` for the wheel, in profile/fallback order."""
        from echo_personal_tool.domain.measurement_catalog import CATALOG

        language = get_language()
        labels: list[tuple[str, str]] = []
        for tool_id in self._tool_panel.radial_sectors(self._radial_context())[:7]:
            tool = CATALOG.get(tool_id)
            labels.append((tool_id, tool.label(language).short if tool else tool_id))
        return tuple(labels)

    def _on_radial_tool(self: Any, tool_id: str) -> None:
        """A wheel sector starts the tool — the same path as a protocol step."""
        if not getattr(self._tool_panel, "is_v2", False):
            return
        self._tool_panel.activate_tool(tool_id)
        measure = getattr(self._tool_panel, "measure", None)
        if measure is not None and hasattr(measure, "highlight_tool"):
            measure.highlight_tool(tool_id)

    @_prof
    def _focus_panel_search(self: Any) -> None:
        """``/``: the search field of the 2.0 panel (free in ``main-window``)."""
        if not getattr(self._tool_panel, "is_v2", False):
            return
        if self._tool_rail is not None and self._layout_document.rail:
            self._rail_panels_pinned = True
            self._attach_pinned_tool_panel()
            self._tool_panel.show()
        else:
            self._tool_panel.show_measures_tab()
            self._tool_panel.show()
        self._tool_panel.focus_search()

    def _ensure_doppler_ready(self: Any, *, require_time: bool = False) -> bool:
        if self._viewer._current_frame is None:
            self._show_status(tr("status.load_first_frame_doppler"))
            return False
        if require_time:
            if self._viewer.doppler.is_time_calibrated():
                return True
            self._show_status(tr("status.doppler_no_time"))
            return False
        return True

    def _apply_magnetic_snap_from_preferences(self: Any) -> None:
        enabled = self._user_preferences.magnetic_snap_enabled
        with QSignalBlocker(self._tool_panel.controls._magnetic_snap_check):
            self._tool_panel.controls._magnetic_snap_check.setChecked(enabled)
        self._viewer.set_magnetic_snap_enabled(enabled)

    def _apply_despeckle_from_preferences(self: Any) -> None:
        enabled = self._user_preferences.despeckle_enabled
        with QSignalBlocker(self._tool_panel.controls._despeckle_check):
            self._tool_panel.controls._despeckle_check.setChecked(enabled)
        self._viewer.set_despeckle_enabled(enabled)
