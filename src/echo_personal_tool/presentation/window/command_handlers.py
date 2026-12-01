"""The command-catalogue dispatch table (extracted from MainWindow).

Maps every :data:`~echo_personal_tool.presentation.command_catalog.COMMANDS`
action id to the handler this window provides; ``_run_command`` looks a
command up here and the catalogue coverage test keeps the field from
offering a command that does nothing.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.presentation.coordinators.user_session_coordinator import (
    lock_window_session,
    open_window_users,
    switch_window_user,
)
from echo_personal_tool.presentation.doppler_repeats import show_doppler_repeats
from echo_personal_tool.presentation.key_images import show_key_images
from echo_personal_tool.presentation.study_comparison import open_previous_study_comparison


def command_handlers(w: Any) -> dict[str, object]:
    """Action id of the catalogue -> handler of this window (spec §4.1).

    Every :data:`~echo_personal_tool.presentation.command_catalog.COMMANDS`
    action must have an entry here; ``test_command_handlers_cover_the_whole_catalogue``
    keeps the field from offering a command that does nothing.
    """
    handlers: dict[str, object] = {
        "open_folder": w._open_folder,
        "load_server": w._open_orthanc_dialog,
        "new_tab": w._open_empty_tab_shortcut,
        "settings": w._show_user_preferences,
        "layout": w._show_layout_menu,
        "open_calculators": w._open_calculators,
        "references": w._show_references,
        "key_images": lambda: show_key_images(w),
        "compare_previous": lambda: open_previous_study_comparison(w),
        "doppler_repeats": lambda: show_doppler_repeats(w),
        "help": w._show_help,
        "guide": w._open_user_guide,
        "about": w._show_about,
        "caliper": lambda: w._on_caliper_requested(),
        "tool_spline_area": lambda: w._on_tool_button_requested("tool.area"),
        "tool_spline_volume": lambda: w._on_tool_button_requested("tool.volume"),
        "tool_manual_contour": lambda: w._on_tool_button_requested("manual_contour"),
        "tool_model_contour": lambda: w._on_tool_button_requested("model_contour"),
        "tool_vti_trace": lambda: w._on_tool_button_requested("vti_trace"),
        "tool_doppler_interval": lambda: w._on_tool_button_requested("doppler_interval"),
        "tool_auto_segment": lambda: w._on_tool_button_requested("auto_segment"),
        "heart_rate": w._on_heart_rate_requested,
        "calibration_bmode": w._on_calibration_requested,
        "calibration_doppler": w._on_doppler_calibration_requested,
        "reset": w._on_reset_measurements_requested,
        "multiview": w._on_multiview_button,
        "focus": w.toggle_focus_mode,
        "users": lambda: open_window_users(w),
        "switch_user": lambda: switch_window_user(w),
        "lock_session": lambda: lock_window_session(w),
        "presenter": w._presenter.toggle,
        "quit": w.close,
    }
    return handlers
