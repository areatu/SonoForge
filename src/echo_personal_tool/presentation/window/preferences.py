"""The user-preferences application pass (extracted from MainWindow).

Applying preferences threads one object through every subsystem: the
presenter may overlay the projector preset, the profile constraints are
enforced, single-tab mode can force tabs back on (persisting the
fallback), the layout, shortcuts, start page, language, fonts, theme,
chrome, icon tinting, tool-panel rebuild and the viewer setters all
follow.  ``apply_clinical_theme`` and ``save_user_preferences`` are injected by
the delegate from the ``presentation.main_window`` module namespace at
call time, so the historical patch points keep working without a static
back-reference to the shell module.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from echo_personal_tool.application.user_preferences import UserPreferences
from echo_personal_tool.keyboard_shortcuts import configure_shortcuts
from echo_personal_tool.resources.bundled_fonts import ui_font


def apply_user_preferences_inner(
    w: Any,
    preferences: UserPreferences,
    *,
    save_user_preferences: Callable[..., None],
    apply_clinical_theme: Callable[..., None],
) -> None:
    # Presenter mode may overlay the projector preset: the caller's
    # object is kept as the base, the effective copy is applied.
    stored = preferences  # the object the settings dialog already persisted
    preferences = w._presenter.intercept_preferences(preferences)
    w._enforce_profile_preferences(preferences)
    if not preferences.tabs_enabled and not w._close_extra_tabs_for_single_mode():
        # The dialog persists before on_apply. Cancel/failure must restore
        # both the runtime flag and QSettings, without undoing other settings.
        stored.tabs_enabled = preferences.tabs_enabled = True
        save_user_preferences(stored)
    w._user_preferences = preferences
    configure_shortcuts(preferences.shortcut_overrides_json)
    w._apply_layout_preferences(preferences)
    w._title_bar.set_tabs_visible(
        w._profile_capabilities.tabs
        and preferences.tabs_enabled
        and (not w.isFullScreen() or not w._title_bar.isHidden())
    )
    start_page = getattr(w, "_start_page", None)
    if start_page is not None:
        start_page.set_measurement_persistence_enabled(preferences.measurement_persistence_enabled)
        start_page.set_show_patient_data(preferences.start_page_show_patient_data)
        start_page.set_continue_target(
            preferences.last_session_source,
            preferences.last_opened_folder,
            date=preferences.last_session_date,
            clip_count=preferences.last_session_clip_count,
        )
        start_page.set_ui_font_size(preferences.ui_font_size)
    if not preferences.results_overlay_custom_position:
        w._instance_overlay_positions.clear()
        w._study_overlay_positions.clear()
        w._last_overlay_position = None
        w._current_overlay_study_uid = None
    from echo_personal_tool.application.localization import set_language

    set_language(preferences.language)
    # Recompute captions after set_language so both frame anonymisation and
    # live language changes update tab titles and close-button tooltips.
    w._tab_coordinator.refresh_strip()
    w._reload_ui_language()
    app = cast("QGuiApplication", QApplication.instance())
    if app is not None:
        app.setFont(ui_font(pixel_size=preferences.ui_font_size))
    # A full theme pass rebuilds and re-polishes the whole shell (the Win10
    # freeze after «Применить»); skip it when the three inputs did not change.
    theme_key = (preferences.ui_font_size, preferences.theme_mode, preferences.accent_palette)
    if theme_key != getattr(w, "_applied_theme_key", None):
        w._applied_theme_key = theme_key
        apply_clinical_theme(
            font_size=preferences.ui_font_size,
            theme=preferences.theme_mode,
            accent_palette=preferences.accent_palette,
        )
    if start_page is not None:
        start_page.set_theme(preferences.theme_mode)
        start_page.set_language(preferences.language)
        start_page.refresh_theme()
    w._gallery.reload_text()
    # Chrome sizes are font-derived (Э4): re-measure after a font change.
    w._tool_panel.update_font_metrics()
    for widget in (getattr(w, "_tool_row", None), getattr(w, "_tool_rail", None)):
        if widget is not None:  # built on demand, may be off
            widget.update_font_metrics()
    w.report_coordinator.apply_preferences(preferences)
    focus_header = getattr(w, "_focus_header", None)
    if focus_header is not None:  # built on first entry into the focus view
        focus_header.apply_theme()
    focus_layer = getattr(w, "_focus_layer", None)
    if focus_layer is not None:
        focus_layer.apply_theme()
    # Update window icon to match theme
    from PySide6.QtGui import QIcon

    from echo_personal_tool.presentation.dark_theme import get_logo_path

    w.setWindowIcon(QIcon(str(get_logo_path())))
    # Frame flags: only touch the native window when the preference actually
    # changed. Calling setWindowFlags/show on every theme/font pass leaves
    # ghost windows on X11/KDE (the multi-window cascade of 2026-10-25).
    native_frame = bool(getattr(preferences, "native_window_frame", False))
    last_native = getattr(w, "_last_native_frame_applied", None)
    if last_native is None or last_native != native_frame:
        w.apply_window_frame_mode(native_frame)
        w._last_native_frame_applied = native_frame
    if not w.is_native_window_frame():
        # The chrome controller itself skips an install with the same
        # (hwnd, dark, round_corners) — see Win32Chrome.install — so this
        # call no longer runs SetWindowLong + SetWindowPos on every apply.
        w._install_win32_chrome()
    w._system_bar.reload_icons()
    # The caption is font-derived (Э4): its height, the tabs inside it and
    # the window controls are re-measured after every font/scale change.
    w._title_bar.reload_icons()
    w._title_bar.update_control_height()
    # The tool buttons tint their glyphs and rebuild their stylesheet from the
    # active theme (UI-2 PR-3, UA-14: a reload must not need a restart).
    for widget in (w._tool_row, w._tool_rail):
        if widget is not None:
            widget.reload_icons()
    w.apply_status_bar_tokens()
    w._refresh_reference_window_theme()
    w._viewer.refresh_hint_theme()
    with QSignalBlocker(w._tool_panel.controls._magnetic_snap_check):
        w._tool_panel.controls._magnetic_snap_check.setChecked(preferences.magnetic_snap_enabled)
    w._tool_panel.set_auto_play(preferences.auto_play)
    w._viewer.set_magnetic_snap_enabled(preferences.magnetic_snap_enabled)
    w._viewer.set_area_tool_mode(preferences.area_tool_mode)
    w._viewer.set_lv_contour_input(preferences.lv_contour_input)
    w._viewer.set_atrial_contour_input(preferences.atrial_contour_input)
    w._viewer.apply_user_preferences(preferences)
    w._gallery.apply_scale(preferences.thumbnail_scale)
    w._gallery.set_sort_mode(preferences.thumbnail_sort_mode)
    w._controller.set_playback_speed_multiplier(preferences.playback_speed_multiplier)
    w._tool_panel.set_dicom_inspector_visible(preferences.show_dicom_tag_inspector)
    w._refresh_dicom_inspector()
    w._apply_tool_button_gates(preferences)
    w._tool_panel.rebuild_menu_with_preferences(preferences)
    # the rebuild may have swapped the Measures tab in place — the
    # card hooks and the remembered «Нормы» switch go to the new instance.
    w._tool_panel.set_reference_sex_provider(w._row_reference_sex)
    w._tool_panel.set_norms_visible(bool(getattr(preferences, "reference_norm_dots", False)))
    w._apply_tool_panel_frame(preferences)
    # Item 11: the header button always shows the stored study profile,
    # including the first apply pass after a restart.
    w._system_bar.set_study_profile(getattr(preferences, "study_profile", ""))
    w._sync_results_overlay(w._controller.state_manager.snapshot)
    w._sync_measurement_persistence(stored, preferences)
    w._refresh_start_page_recents()
