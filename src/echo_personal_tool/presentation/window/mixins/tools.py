"""Feature methods for WindowTools (extracted)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from PySide6.QtWidgets import QWidget

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.user_preferences import UserPreferences
from echo_personal_tool.keyboard_shortcuts import shortcut_label
from echo_personal_tool.presentation.tool_buttons import buttons as tool_buttons
from echo_personal_tool.presentation.user_preferences_dialog import show_user_preferences_dialog
from echo_personal_tool.presentation.window.active_tool import armed_tool_button
from echo_personal_tool.presentation.window.measurement_storage import on_persistence_status
from echo_personal_tool.presentation.window.persistence_sync import sync_measurement_persistence
from echo_personal_tool.presentation.window.phase_markers import toggle_phase_markers
from echo_personal_tool.presentation.window.reference_window import open_reference_dialog
from echo_personal_tool.presentation.window.tool_button import on_tool_button_requested
from echo_personal_tool.presentation.window.tool_panel_frame import refresh_tool_buttons


class WindowToolsMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _phase_markers_forced_uids: Any
    _rail_panels_pinned: Any
    _reference_window: Any
    _tool_button_active: Any
    _tool_doppler_mode: Any

    def _tool_button_state(self: Any) -> tool_buttons.ToolButtonState:
        """What the row and the rail dim themselves against (D-08)."""
        from echo_personal_tool.domain.tool_panel_view import PANEL_CONTEXT_2D, PANEL_CONTEXT_DOPPLER

        context = (
            PANEL_CONTEXT_DOPPLER
            if (self._tool_doppler_mode or getattr(self, "_viewing_mode_doppler", False))
            else PANEL_CONTEXT_2D
        )
        return tool_buttons.ToolButtonState(
            has_clip=self._has_loaded_study,
            multiview=self._multiview_mode,
            context=context,
            doppler_mode=self._tool_doppler_mode,
        )

    def _refresh_tool_buttons(self: Any) -> None:
        return refresh_tool_buttons(self)

    def _on_tool_doppler_mode_changed(self: Any, mode: str | None) -> None:
        """The panel's context chip (D-03 TP): a Doppler tool needs a Doppler mode."""
        self._tool_doppler_mode = (mode or "").strip().lower() or None
        self._refresh_tool_buttons()

    def _on_tool_button_requested(self: Any, button_id: str) -> None:
        on_tool_button_requested(self, button_id)

    def _tool_button_handlers(self: Any) -> dict[str, Callable[[], None]]:
        """Handlers of the mode buttons of the row and the rail.

        The registry handlers first, then the viewer-level ones.  A mode button
        whose key lives in the *viewer* context («K», «T», «V», the loupe) is
        routed to the very method the key calls — the previous table answered
        «tool button … has no handler» and the button did nothing (item 3 of the
        2026-10-23 acceptance list).
        """
        handlers = dict(getattr(self, "_shortcut_handlers", {}))
        handlers.setdefault("calibration_toggle", self._toggle_calibration_tool)
        handlers.setdefault("calibration_clear", self._controller.clear_manual_calibration)
        handlers.setdefault("doppler_interval", self._start_doppler_interval_tool)
        handlers.setdefault("vti_trace", lambda: self._on_doppler_trace_tool("VTI"))
        handlers.setdefault("refine_contour", self._refine_active_contour)
        handlers.setdefault("zoom_fit", lambda: self._active_tool_viewer().set_zoom_mode("fit"))
        handlers.setdefault("zoom_loupe", self._toggle_zoom_loupe)
        handlers.setdefault("cine_phase_markers", self._toggle_phase_markers)
        return handlers

    def _active_tool_viewer(self: Any) -> Any:  # noqa: ANN201 - ViewerWidget, imported lazily
        """The viewer the tools act on (the active Multiview pane, else the main one)."""
        return self._active_viewer or self._viewer

    def _toggle_calibration_tool(self: Any) -> None:
        """«K» / the calibration button: arm the two-click distance calibration."""
        viewer = self._active_tool_viewer()
        viewer.toggle_calibration_caliper()
        if viewer.is_calibration_active:  # a Qt property of the viewer
            self._show_hint(tr("status.calibration_click", cancel_key=shortcut_label("cancel_tool")))
        self._sync_tool_button_active()

    def _toggle_phase_markers(self: Any) -> None:
        return toggle_phase_markers(self)

    def _phase_markers_forced(self: Any) -> set[str]:
        """Lazy per-instance latch (MainWindow.__init__ must not grow)."""
        if not hasattr(self, "_phase_markers_forced_uids"):
            self._phase_markers_forced_uids: set[str] = set()
        return cast(set[str], self._phase_markers_forced_uids)

    def _latched_tool_buttons(self: Any) -> tuple[str, ...]:
        try:
            instance = self._controller.state_manager.snapshot.instance
        except AttributeError:  # pragma: no cover - during a partial construction
            return ()
        uid = getattr(instance, "sop_instance_uid", "") or ""
        return ("ds_markers",) if uid and uid in self._phase_markers_forced() else ()

    def _start_doppler_interval_tool(self: Any) -> None:
        """«T» / the interval button: measure a time between two Doppler levels."""
        viewer = self._active_tool_viewer()
        if not self._ensure_doppler_ready(require_time=True):
            return
        viewer.doppler.set_tool_mode("interval")
        self._show_hint(tr("toolbtn.doppler_interval_tooltip"))
        self._sync_tool_button_active()

    def _refine_active_contour(self: Any) -> None:
        """«R» / the refine action: snap and smooth the contour being edited."""
        viewer = self._active_tool_viewer()
        refined, mode = viewer.refine_active_open_contour()
        if refined:
            self._controller.on_contours_changed(viewer.contours())
            self._show_hint(f"Refine {mode}")
        else:
            self._show_hint(tr("status.no_lv_open_arc"))

    def _toggle_zoom_loupe(self: Any) -> None:
        """The «Лупа» button of the row: click-to-zoom on the frame (item 4)."""
        viewer = self._active_tool_viewer()
        if not viewer.zoom_loupe_active() and viewer._current_frame is None:
            self._show_status(tr("status.load_frame_or_finish_contour"))
            return
        active = not viewer.zoom_loupe_active()
        viewer.set_zoom_loupe_active(active)
        self._show_hint(tr("toolbtn.zoom_active") if active else "")
        self._sync_tool_button_active()

    def _sync_tool_button_active(self: Any) -> None:
        """Light the button of the armed tool in whichever view is assembled.

        Always pushed, never skipped on an unchanged value: the widgets also
        clear a button that toggled itself on click and ended up arming nothing
        (item 3 of the 2026-10-23 list).
        """
        armed = armed_tool_button(self)
        self._tool_button_active = armed
        latched = self._latched_tool_buttons()
        for widget in (self._tool_row, self._tool_rail):
            if widget is not None:
                widget.set_latched(latched)
                widget.set_active(armed)

    def _on_rail_panels_toggled(self: Any) -> None:
        """The bottom button of the rail: show / hide the side panels (§4.2)."""
        show = not self._tool_panel.isVisible()
        self._rail_panels_pinned = show
        if show:
            self._attach_pinned_tool_panel()
            self._tool_panel.show()
            self._gallery.show()
        else:
            self._tool_panel.hide()
            self._gallery.hide()

    def _attach_pinned_tool_panel(self: Any) -> None:
        """Place the wide panel after the rail, the way the old bar did it."""
        if self._tool_rail is None or not self._rail_panels_pinned:
            return
        if self._content_layout.indexOf(self._tool_rail) >= 0:
            self._attach_tool_panel_after(self._tool_rail)
        elif self._content_layout.indexOf(self._tool_panel) < 0:
            self._content_layout.addWidget(self._tool_panel)

    def _attach_tool_panel_after(self: Any, anchor: QWidget) -> None:
        bar_idx = self._content_layout.indexOf(anchor)
        if bar_idx < 0:
            return
        self._remove_tool_panel_from_content_layout()
        self._content_layout.insertWidget(bar_idx + 1, self._tool_panel)

    def _remove_tool_panel_from_content_layout(self: Any) -> None:
        idx = self._content_layout.indexOf(self._tool_panel)
        if idx >= 0:
            self._content_layout.takeAt(idx)

    @_prof
    def _show_references(self: Any) -> None:
        self._open_reference_dialog()

    def _open_user_guide(self: Any) -> None:
        """Show the bundled guide in the in-app reader; never prompt for a file."""
        self._show_help()

    def _show_support_feedback(self: Any) -> None:
        from echo_personal_tool.presentation.feedback_dialog import show_support_feedback_dialog

        show_support_feedback_dialog(self)

    def _show_help(self: Any) -> None:
        from echo_personal_tool.presentation.help_dialog import show_help_dialog

        show_help_dialog(self) if self._profile_name == "full" else show_help_dialog(self, profile=self._profile_name)

    def _open_reference_dialog(
        self: Any,
        param_id: str | None = None,
        *,
        open_document: bool = False,
    ) -> None:
        return open_reference_dialog(self, param_id, open_document=open_document)

    def _reset_reference_window(self: Any) -> None:
        if getattr(self, "_reference_window", None) is None:
            return
        from echo_personal_tool.presentation.reference_window import reset_reference_window

        reset_reference_window()
        self._reference_window = None

    def _refresh_reference_window_theme(self: Any) -> None:
        """Repaint the open handbook window when the theme or the font changes."""
        if getattr(self, "_reference_window", None) is None:
            return
        self._reference_window.apply_theme()

    def _row_reference_sex(self: Any) -> str:
        """Current study's sex selector; evaluated when a norm card opens."""
        from echo_personal_tool.presentation.study_header_controls import reference_sex

        return reference_sex(self)

    def _open_reference_constructor(self: Any) -> None:
        """«Конструктор…» of the S1 footer: edit the handbook, then reload the window."""
        from echo_personal_tool.constructor.constructor_dialog import show_constructor_dialog

        show_constructor_dialog(self._reference_window or self)
        if self._reference_window is not None:
            self._reference_window.reload_data()

    @_prof
    def _show_user_preferences(self: Any, *_args: object, initial_tab: str | None = None) -> None:
        show_user_preferences_dialog(
            self,
            on_apply=self._apply_user_preferences,
            orthanc_cache=self._orthanc_cache,
            protected_cache_sessions=self._active_orthanc_cache_sessions,
            measurement_storage_action=self._show_measurement_storage,
            initial_tab=initial_tab,
        )

    def _show_measurement_storage(self: Any) -> bool:
        """Open the saved-measurements manager; returns True when it rewrote the
        stored autosave preference (delete-all disables it «now and next launch»)."""
        from echo_personal_tool.presentation.measurement_storage_dialog import MeasurementStorageDialog

        # The legacy dialog constructor is not annotated yet; keep the call
        # boundary explicit rather than adding a new type-ignore suppression.
        dialog_factory = cast(Callable[[Any, Any], Any], MeasurementStorageDialog)
        dialog = dialog_factory(self._controller, self)
        dialog.exec()
        # The manager may have deleted or imported records: re-read the disk
        # instead of reusing the summaries cached before it opened.
        self._invalidate_saved_records()
        self._refresh_start_page_recents()
        return cast(bool, dialog.preferences_changed)

    def _on_persistence_status(self: Any, code: str) -> None:
        return on_persistence_status(self, code)

    def _sync_measurement_persistence(self: Any, stored: UserPreferences, effective: UserPreferences) -> None:
        sync_measurement_persistence(self, stored, effective)

    def _active_orthanc_cache_sessions(self: Any) -> set[str]:
        """Cache sessions backing what is on screen (kept as the window's name)."""
        return cast(set[str], self._download_coordinator.active_cache_sessions())

    def _enforce_profile_preferences(self: Any, preferences: UserPreferences) -> UserPreferences:
        """Clamp runtime toggles for capabilities absent from the active product.

        Last-session values are separately gated at every read, display, resume,
        and persistence boundary. Keeping an in-memory value intact matters for
        Presenter-mode preference overlays, without making it persistent or
        allowing it to resume a path.
        """
        if not self._profile_capabilities.tabs:
            preferences.tabs_enabled = False
        if not self._profile_capabilities.measurement_storage:
            preferences.measurement_persistence_enabled = False
        return preferences
