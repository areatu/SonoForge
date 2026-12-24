"""Finishing the main-window construction (extracted from MainWindow.__init__).

Builds the tool panel, syncs initial viewer/overlay/display-control
state, wires preferences and UI callbacks, attaches the radial-menu
controller and event filters, populates the status bar (server download
ring, persistence, research-use-only and version badges) and opens the
initial empty tab.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QLabel, QStatusBar

from echo_personal_tool import __version__
from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.coordinators.user_session_coordinator import (
    bind_main_window_user_session,
)
from echo_personal_tool.presentation.download_progress_ring import DownloadProgressRing
from echo_personal_tool.presentation.window.wire_ui import wire_ui

_TOOL_PANEL_WIDTH = 280


def finish_window_init(w: Any) -> None:
    w._build_tool_panel_with_prepared_controls()
    if w._tool_panel.is_v2:
        w._tool_panel.set_splitter_resizable(True)
    else:
        w._tool_panel.setFixedWidth(_TOOL_PANEL_WIDTH)

    w._viewer.set_state(w._controller.state_manager.snapshot)
    w._sync_results_overlay(w._controller.state_manager.snapshot)
    w._viewer.bind_display_controls(
        w._tool_panel.controls.window_slider,
        w._tool_panel.controls.level_slider,
        w._tool_panel.controls.dr_slider,
    )
    w._wire_wl_persistence()
    w._apply_user_preferences(w._user_preferences)
    w._controller.state_manager.state_changed.connect(w._on_state_changed)
    wire_ui(w)
    w._viewer.installEventFilter(w)
    for _ef in (w._viewer._graphics, w._viewer._view):
        _ef.installEventFilter(w)
    from echo_personal_tool.presentation.radial_menu_settings_dialog import build_window_radial_controller

    w._radial = build_window_radial_controller(w)
    w._viewer.radial_controller = w._radial

    status = QStatusBar()
    w.setStatusBar(status)
    w._show_status(tr("status.startup"))

    # A server download keeps running after its dialog is sent away.
    download_ring = DownloadProgressRing()
    status.addPermanentWidget(download_ring)
    w._download_coordinator.set_progress_listener(download_ring.show_batch)

    # Permanent "Research use only" warning in status bar
    w._persistence_label = QLabel(
        tr("persistence.ready") if w._user_preferences.measurement_persistence_enabled else tr("persistence.disabled")
    )
    status.addPermanentWidget(w._persistence_label)
    if hasattr(w._controller, "persistence_status"):
        w._controller.persistence_status.connect(w._on_persistence_status)
    if hasattr(w._controller, "persistence_blocked"):
        w._controller.persistence_blocked.connect(w._on_persistence_blocked)
    if hasattr(w._controller, "persistence_conflict"):
        w._controller.persistence_conflict.connect(w._on_persistence_conflict)
    w._research_warning = QLabel(tr("layout.research_use_only"))
    status.addPermanentWidget(w._research_warning)

    # Permanent release version label, shown left of the research warning
    w._version_label = QLabel(f"SonoForge {__version__}")
    status.addPermanentWidget(w._version_label)
    w.apply_status_bar_tokens()

    w._install_shortcuts()
    w._rebuild_layout()
    bind_main_window_user_session(w, w)
    w._tab_coordinator.open_empty_tab()
    w._tab_coordinator.refresh_strip()
    w._update_main_stack()
