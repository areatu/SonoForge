"""Main application window."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np
from PySide6.QtCore import QByteArray, QEvent, QRect, Qt, QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid as qobject_is_alive

from echo_personal_tool import __version__
from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.application.composition import AppServices, resolve_window_dependencies
from echo_personal_tool.application.diagnostics import (
    log_boundary_failure,
)
from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.tab_session import (
    TAB_ORIGIN_FOLDER,
)
from echo_personal_tool.application.user_preferences import (
    UserPreferences,
    save_user_preferences,
)
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation.comparison_coordinator import ComparisonCoordinator
from echo_personal_tool.presentation.coordinators.protocol_coordinator import ProtocolCoordinator
from echo_personal_tool.presentation.coordinators.report_coordinator import (
    build_window_report_coordinator,
)
from echo_personal_tool.presentation.coordinators.report_coordinator import (
    instance_label as _loaded_file_label,  # noqa: F401 - historical test import
)
from echo_personal_tool.presentation.ctmr_surface_controller import CtMrSurfaceController
from echo_personal_tool.presentation.dark_theme import apply_clinical_theme
from echo_personal_tool.presentation.download_coordinator import DownloadCoordinator
from echo_personal_tool.presentation.focus_widgets import FocusHeader, FocusLayer
from echo_personal_tool.presentation.mmode_widget import MModeWidget
from echo_personal_tool.presentation.presenter_view import PresenterMode
from echo_personal_tool.presentation.start_page import StartPage
from echo_personal_tool.presentation.strain_window import StrainWindow
from echo_personal_tool.presentation.study_loading_overlay import StudyLoadingOverlay
from echo_personal_tool.presentation.system_bar import SystemBar
from echo_personal_tool.presentation.tab_bar import EmptyTabPlaceholder, TabStrip
from echo_personal_tool.presentation.tab_coordinator import TabCoordinator
from echo_personal_tool.presentation.thumbnail_gallery import ThumbnailGalleryWidget
from echo_personal_tool.presentation.tool_buttons.rail import ToolButtonRail
from echo_personal_tool.presentation.tool_buttons.row import ToolButtonRow
from echo_personal_tool.presentation.view_recognition_ui import ViewRecognitionUi
from echo_personal_tool.presentation.viewer_column import ViewerColumn
from echo_personal_tool.presentation.viewer_widget import ViewerWidget
from echo_personal_tool.presentation.window.diagnostics import save_diagnostics
from echo_personal_tool.presentation.window.events import handle_event, handle_event_filter
from echo_personal_tool.presentation.window.folder_loading import open_folder_path, remember_session_source
from echo_personal_tool.presentation.window.init_chrome import build_window_chrome
from echo_personal_tool.presentation.window.init_finish import finish_window_init
from echo_personal_tool.presentation.window.init_viewer_stack import build_viewer_stack
from echo_personal_tool.presentation.window.install_shortcuts import install_shortcuts
from echo_personal_tool.presentation.window.layout_menu import build_layout_menu
from echo_personal_tool.presentation.window.measurement_storage import (
    settle_unsaved_measurements,
)
from echo_personal_tool.presentation.window.mixins.app_events import WindowAppEventsMixin
from echo_personal_tool.presentation.window.mixins.chrome import WindowChromeMixin
from echo_personal_tool.presentation.window.mixins.focus import WindowFocusMixin
from echo_personal_tool.presentation.window.mixins.layout import WindowLayoutMixin
from echo_personal_tool.presentation.window.mixins.measurement_actions import WindowMeasurementActionsMixin
from echo_personal_tool.presentation.window.mixins.mmode import WindowMmodeMixin
from echo_personal_tool.presentation.window.mixins.prepared_anatomy import WindowPreparedAnatomyMixin
from echo_personal_tool.presentation.window.mixins.session import WindowSessionMixin
from echo_personal_tool.presentation.window.mixins.shortcuts import WindowShortcutsMixin
from echo_personal_tool.presentation.window.mixins.tabs import WindowTabsMixin
from echo_personal_tool.presentation.window.mixins.tool_panel import WindowToolPanelMixin
from echo_personal_tool.presentation.window.mixins.tools import WindowToolsMixin
from echo_personal_tool.presentation.window.mixins.viewer_events import WindowViewerEventsMixin
from echo_personal_tool.presentation.window.preferences import apply_user_preferences_inner
from echo_personal_tool.presentation.window.prepared_anatomy_edit import (
    create_prepared_anatomy,
)
from echo_personal_tool.presentation.window.protocol_port import build_protocol_port
from echo_personal_tool.presentation.window.window_frame import apply_window_frame_flags
from echo_personal_tool.presentation.window_chrome import (
    RESIZE_ZONES,
    Win32Chrome,
    WindowTitleBar,
    Zone,
    start_system_move,
    start_system_resize,
    zone_to_qt_edges,
)

logger = logging.getLogger(__name__)

_FREEZE_DIAG = os.environ.get("ECHO_FREEZE_DIAG", "0") == "1"
_diag_log = logging.getLogger("echo_freeze_diag")


def apply_maximized_to_work_area(window: QMainWindow) -> None:
    """Maximize within the screen work area (taskbar-safe on Windows)."""
    screen = window.screen() or QApplication.primaryScreen()
    if screen is None:
        window.showMaximized()
        window._user_maximized = True
        return
    geo = screen.availableGeometry()
    if sys.platform == "win32" and not getattr(window, "is_native_window_frame", lambda: False)():
        # Install the native frame before the first show to avoid changing it
        # while the window is already on screen.
        if not window.isVisible():
            install = getattr(window, "_install_win32_chrome", None)
            if install is not None:
                install()
        # Geometry first, show second: showing a small window and resizing it
        # afterwards flashes on Windows (frameless + GL viewport repaint).
        window.setGeometry(geo)
        window.show()
        window._user_maximized = True  # type: ignore[attr-defined]  # mypy does not check this file (outside tool.mypy.files)
        return
    window.showMaximized()
    window._user_maximized = True  # type: ignore[attr-defined]  # mypy does not check this file (outside tool.mypy.files)


def _run_dialog_action(window: Any, opener: Callable[[Any], None]) -> None:
    window._tool_panel.measure.clear_action_highlight()
    opener(window)


class MainWindow(
    WindowShortcutsMixin,
    WindowPreparedAnatomyMixin,
    WindowMmodeMixin,
    WindowChromeMixin,
    WindowLayoutMixin,
    WindowFocusMixin,
    WindowToolsMixin,
    WindowSessionMixin,
    WindowTabsMixin,
    WindowViewerEventsMixin,
    WindowToolPanelMixin,
    WindowMeasurementActionsMixin,
    WindowAppEventsMixin,
    QMainWindow,
):
    """Clinical-style layout: thumbnails | viewer | tool panel."""

    #: Phase-timeline slots initialised lazily in
    #: ``window.phase_timeline.sync_phase_timeline``.
    _phase_timeline_uid: str | None
    _phase_timeline_key: tuple[object, ...] | None
    _phase_timeline_generation: int
    _phase_timelines: dict[tuple[object, ...], object]
    _phase_workers: dict[int, object]
    _phase_markers_forced_uids: set[str]

    #: Chrome slots assembled in ``window.init_chrome.build_window_chrome``.
    _root_layout: QVBoxLayout
    _system_bar: SystemBar
    _title_bar: WindowTitleBar
    _tab_strip: TabStrip
    _content_widget: QWidget
    _empty_tab_page: EmptyTabPlaceholder
    _main_stack: QStackedWidget
    _content_layout: QHBoxLayout
    _gallery: ThumbnailGalleryWidget
    _content_splitter: QSplitter
    _panel_width_timer: QTimer

    #: Viewer-stack slots assembled in ``window.init_viewer_stack.build_viewer_stack``.
    _viewer: ViewerWidget
    _view_recognition_ui: ViewRecognitionUi | None
    _start_page: StartPage
    _viewer_stack: QStackedWidget
    _study_loading_overlay: StudyLoadingOverlay
    _saved_records_listing: object | None
    _saved_records_pending: bool
    _doppler_frame_context: tuple[str | None, int | None]
    _strain_window: StrainWindow | None

    #: Post-assembly slots wired in ``window.init_finish.finish_window_init``.
    _radial: Any
    _persistence_label: QLabel
    _research_warning: QLabel
    _version_label: QLabel

    #: Shortcut dispatch table populated in ``window.install_shortcuts.install_shortcuts``.
    _shortcut_handlers: dict[str, Any]
    _tab_coordinator: TabCoordinator

    def __init__(
        self,
        controller: AppController | None = None,
        *,
        user_preferences: UserPreferences | None = None,
        services: AppServices | None = None,
        view_coordinator: Any = None,
    ) -> None:
        super().__init__()
        ctrl, deps = resolve_window_dependencies(controller, services=services, user_preferences=user_preferences)
        self._profile_capabilities = deps.capabilities
        self._profile_name = deps.profile
        self.setWindowTitle(deps.display_name)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._user_preferences = self._enforce_profile_preferences(deps.preferences)
        self._resize_cursor_active = False
        self._normal_geometry: QRect | None = None
        self._win32_chrome = Win32Chrome(
            self, geometry_provider=self._chrome_geometry_provider, button_Lookup=self._chrome_button_lookup
        )
        self._apply_window_frame_flags(native=self.is_native_window_frame(), preserve_visibility=False)
        self._recent_store = deps.recent_folders
        # Presenter may remember a folder for the next picker during this run,
        # but does not persist the path to its portable preferences.
        self._last_folder_for_picker = ""
        self._has_loaded_study = False
        #: CT/MR stack surface controller (#557): owns the stack viewer widget
        #: and the routing that decides when it shows instead of the ultrasound
        #: ViewerWidget.
        self._ctmr = CtMrSurfaceController(self)
        self._click_to_frame_started_at: float | None = None
        # Armed on gallery click, consumed when the new file's first frame is
        # painted: visual reset of the previous clip (strain window, manual
        # ED/ES) runs atomically with the swap, not on click.
        self._pending_swap_uid: str | None = None
        self._lav_bi_active = False
        self._rv_fac_awaiting_es = False
        #: Results overlay text per (clip UID, frame index) — the text belongs
        #: to one image, so the key names one.
        self._instance_overlay_cache: dict[tuple[str, int], str] = {}
        self._instance_overlay_positions: dict[str, tuple[float, float]] = {}
        self._study_overlay_positions: dict[str, tuple[float, float]] = {}
        self._last_overlay_position: tuple[float, float] | None = None
        self._current_overlay_study_uid: str | None = None
        #: DICOM header snapshots cached per instance path so that rapid
        #: state changes (frame scrubbing, mode switches 2D/doppler/M) do not
        #: re-read the file from disk on every tick — that froze the UI.
        self._properties_cache: dict[str, object] = {}
        self._overlay_sync_instance_uid: str | None = None
        self._last_overlay_state: ViewerState | None = None
        self._manual_ed_frame: int | None = None
        self._manual_es_frame: int | None = None
        self._ste_position: str = "A4C"
        # Last wall thickness confirmed in the STE dialog: the auto-created
        # epicardium of a new view uses it instead of the 8 mm default, so a
        # hypertrophied wall does not have to be re-drawn by hand every time.
        self._ste_wall_thickness_mm: float = 8.0
        self._strain_result_for_window: object | None = None
        self._strain_frames_for_window: np.ndarray | None = None
        # The version-2 layout document is the in-memory state; Multiview is a
        # session mode and is never stored (spec §8.1).
        self._layout_document = self._load_layout_document()
        self._multiview_mode = False
        self._bottom_container: QWidget | None = None
        self._viewer2: ViewerWidget | None = None
        # The tool row, rail and column are built on demand (spec §4.1).
        self._viewer_column: ViewerColumn | None = None
        self._tool_row: ToolButtonRow | None = None
        self._tool_rail: ToolButtonRail | None = None
        #: The mode button currently armed (row id), mirrored into both views.
        self._tool_button_active: str | None = None
        #: The area / volume button that started the closed contour being drawn.
        self._last_contour_button: str | None = None
        self._alt_focus_widget: QWidget | None = None
        # the cached handbook window (None until the first opening).
        self._reference_window: QWidget | None = None
        self._tool_doppler_mode: str | None = None
        self._rail_panels_pinned = False
        self._user_maximized = False
        self._screen_change_connected = False
        self._slider_navigating = False
        self._mmode_widget: MModeWidget | None = None
        self._mmode_active = False
        self._mmode_vertical_splitter: QSplitter | None = None
        # the focus view of §4.8. The strip, the card and the cine plate
        # are built on the first entry, so a window that never opens a single
        # file pays nothing for the mode.  ``_focus_layout_active`` is what the
        # assembly reads; the tab owns the persisted flag (S-02).
        self._focus_header: FocusHeader | None = None
        self._focus_layer: FocusLayer | None = None
        self._focus_layout_active = False
        #: Header facts are read from the DICOM header once per file: a
        #: demographic read on every state change would re-open the container
        #: on each played frame.
        self._focus_demographics_cache: dict[str, object] = {}

        self._controller = ctrl
        self.protocol = ProtocolCoordinator(build_protocol_port(self), parent=self)
        # Multiview session (two clips of one study). Created before the first
        # _rebuild_layout() so the panes exist when the layout asks for them.
        self._comparison = ComparisonCoordinator(self)
        # Presenter mode (PowerPoint-style presenter view on a second display)
        self._presenter = PresenterMode(self)
        self._fullscreen_chrome_timer: QTimer | None = None
        orthanc_cache = deps.orthanc_cache
        try:
            orthanc_cache.root.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            # Read-only media (e.g. write-protected stick): the app still runs,
            # only server downloads that need the cache will fail later.
            pass
        # N-08: the Z3 cache, the run's download history and the purge queue of
        # closed tabs live in DownloadCoordinator; the window keeps the widgets.
        self._download_coordinator = DownloadCoordinator(self, cache=orthanc_cache)
        self._download_coordinator.prepare()
        self._controller.studies_loaded.connect(self._on_studies_loaded)
        self._controller.scan_failed.connect(self._on_scan_failed)
        # parallel tabs: a download superseded by a tab switch still
        # completes — for the tab that started it, not for the visible one.
        self._controller.frame_loaded.connect(self._on_frame_loaded)
        self._controller.frame_load_failed.connect(self._on_frame_load_failed)
        self._controller.scroll_settled.connect(self._on_scroll_settled)
        self._controller.status_message.connect(self._show_status)
        self._apply_current_theme()

        # Tabs (Э9, PR-B): one study set per tab; the controller shows the active one.
        # N-08: the load sequence lives in TabCoordinator; the window owns the widgets
        # and the policies the coordinator asks for (flush, cache purge, layouts).
        self._tab_coordinator = TabCoordinator(self)
        self._controller.studies_loaded_background.connect(self._tab_coordinator.finish_background_load)
        self._controller.scan_failed_background.connect(self._tab_coordinator.fail_background_load)
        # «Изображения | Отчёт» (issue 478): the report page, its state and reactions
        # live in the coordinator; the window lends it a narrow port.
        self.report_coordinator = build_window_report_coordinator(self)

        build_window_chrome(self)
        build_viewer_stack(self, view_coordinator)

        finish_window_init(self)

    def _install_shortcuts(self) -> None:
        """Install the registry's window-level shortcuts for the active build."""
        install_shortcuts(self)

    # ── Protocol (TP-3 PR-3) ────────────────────────────────────────
    #
    # One session per tab owns the runner and the study projection; the window
    # only translates its signals into the card, the step bar and the tools.

    # ── Fullscreen (F11) kiosk mode ─────────────────────────────────
    #
    # Hides ALL chrome — gallery, tool/activity panel, system bar and the
    # status bar — leaving only the viewer.  Moving the mouse to the top
    # edge slides the system bar in (auto-hides again after a short delay),
    # like a video player in fullscreen.  F11 or Esc-chrome returns.

    # ── Prepared teaching anatomy (display-only; Full + Presenter) ──

    def _confirm_prepared_discard(self) -> bool:
        if not self._prepared_dirty:
            return True
        return (
            QMessageBox.question(
                self,
                tr("teaching_anatomy.title"),
                tr("teaching_anatomy.confirm_discard"),
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            == QMessageBox.StandardButton.Discard
        )

    def _create_prepared_anatomy(self) -> None:
        return create_prepared_anatomy(self, QMessageBox=QMessageBox)

    # ── Presenter mode (second-display mirror) ──────────────────────

    # ── Window chrome, hit-testing, Win32 & fallback OS frame (UI-1 PR-1) ──

    def _apply_window_frame_flags(self, *, native: bool, preserve_visibility: bool = True) -> None:
        return apply_window_frame_flags(
            self,
            native=native,
            preserve_visibility=preserve_visibility,
            apply_maximized_to_work_area=apply_maximized_to_work_area,
        )

    # Qt's C++ virtuals are camelCase; renaming them drops the override.
    def nativeEvent(self, eventType: QByteArray | bytes, message: int):  # type: ignore[override]
        if not self.is_native_window_frame() and not self.isFullScreen():
            handled = self._win32_chrome.handle_native_event(eventType, int(message))
            if handled is not None:
                return handled
        return super().nativeEvent(eventType, message)

    def _toggle_maximize(self) -> None:
        if self._is_effectively_maximized():
            self._user_maximized = False
            if self.isMaximized():
                self.showNormal()
            elif self._normal_geometry is not None and self._normal_geometry.isValid():
                self.setGeometry(self._normal_geometry)
        else:
            self._normal_geometry = self.geometry()
            apply_maximized_to_work_area(self)
        self._sync_maximize_button_state()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_gallery_mode()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_gallery_mode()
        if not self.is_native_window_frame():
            self._install_win32_chrome()
        # Recompute the work area when the window lands on another monitor
        # (mixed-DPI setup) instead of caching the screen captured at startup.
        handle = self.windowHandle()
        if handle is not None and not self._screen_change_connected:
            handle.screenChanged.connect(self._on_screen_changed)
            self._screen_change_connected = True

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_maximize_button_state()
            if self.isMaximized() and self._user_maximized:
                self._reapply_maximized_geometry()
        # Qt 6 informs widgets about a DPR change; a maximized frameless window
        # must re-fit the (now different) work area.
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            self._reapply_maximized_geometry()
            self._sync_gallery_mode()
        super().changeEvent(event)

    def _save_layout_state(self) -> None:
        """Persist the layout as a version-2 document (spec §8.1).

        The version-1 key is not written: it stays as the older build left it, so a
        rollback reads its own settings. Multiview is never part of the document.
        """
        self._user_preferences.layout_state_v2_json = self._layout_document.to_json()
        save_user_preferences(self._user_preferences)

    def _build_layout_menu(self, parent: QWidget | None = None) -> QMenu:
        """The «Компоновка» submenu (spec §4.1): preset radios, tool buttons, «Настроить…»."""
        return build_layout_menu(self, parent)

    def _show_about(self) -> None:
        """«О программе»: name, version and the research-use disclaimer."""
        QMessageBox.about(self, tr("app_menu.about"), tr("system_bar.about_text", version=__version__))

    # ── Multiview session (N-08: the comparison lives in
    # `presentation/comparison_coordinator.py`; these names stay on the window
    # because the rest of the window, the shortcuts and the tests use them) ──

    # ── tool buttons of the snapshot column (UI-2 PR-3, D-08) ────────

    # ── focus view of a single file (UI-6, spec §4.8) ───────────────

    def _focus_tab_state(self):
        """The active tab that carries the mode (S-02), like the report switch.

        Not gated on «Закладки»: with tabs switched off the single tab still
        holds the state, so an explicit exit with F survives a reload there too
        (``ReportCoordinator.mode_active`` reads the same tab the same way).
        """
        try:
            return self._tabs.active
        except Exception as exc:  # a missing tab means "no state to keep"  # noqa: BLE001
            log_boundary_failure(logger, "tabs.active_probe", exc, code="invalid", level=logging.DEBUG)
            return None

    # ── tool modes shared by the hotkeys, the row and the rail ──────────

    def _apply_welcome_preference(self, field: str, value: str) -> None:
        """Theme/language picked on the welcome screen: persist and re-apply."""

        if getattr(self._user_preferences, field) == value:
            return
        preferences = replace(self._user_preferences, **{field: value})
        self._user_preferences = preferences
        save_user_preferences(preferences)
        self._apply_user_preferences(preferences)

    def _on_norms_toggled(self, visible: bool) -> None:
        """UI-5 UQ-03: the position of the «Нормы» switch is remembered."""
        self._user_preferences.reference_norm_dots = bool(visible)
        save_user_preferences(self._user_preferences)

    def _on_tool_layout_changed(self, encoded: str) -> None:
        self._user_preferences.tool_layout_v3_json = encoded
        save_user_preferences(self._user_preferences)

    def _on_persistence_blocked(self) -> None:
        # A second flush inside the controller can refuse a tab load after
        # the UI has entered its busy state. Do not leave the input veil up.
        if self._tab_loading_id is not None:
            self._abort_tab_load()
        QMessageBox.warning(self, tr("persistence.title"), tr("persistence.blocked_navigation"))

    def _on_persistence_conflict(self, study_uids: list) -> None:
        """Runtime enable: an open study has a saved record this session never loaded."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("persistence.conflict_title"))
        box.setText(tr("persistence.conflict_text"))
        load_button = box.addButton(tr("persistence.conflict_load"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("persistence.conflict_keep"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        self._controller.resolve_persistence_conflict(box.clickedButton() is load_button)

    def _revert_measurement_persistence_preference(self, stored: UserPreferences, effective: UserPreferences) -> None:
        from echo_personal_tool.application.user_preferences import save_user_preferences

        stored.measurement_persistence_enabled = True
        effective.measurement_persistence_enabled = True
        save_user_preferences(stored)

    def _apply_user_preferences_inner(self, preferences: UserPreferences) -> None:
        apply_user_preferences_inner(
            self,
            preferences,
            save_user_preferences=save_user_preferences,
            apply_clinical_theme=apply_clinical_theme,
        )

    def _on_magnetic_snap_changed(self, enabled: bool) -> None:
        self._viewer.set_magnetic_snap_enabled(enabled)
        self._user_preferences.magnetic_snap_enabled = enabled
        save_user_preferences(self._user_preferences)

    def _on_despeckle_changed(self, enabled: bool) -> None:
        self._viewer.set_despeckle_enabled(enabled)
        self._user_preferences.despeckle_enabled = enabled
        save_user_preferences(self._user_preferences)

    def _persist_window_level_preferences(self) -> None:
        self._user_preferences.wl_window = self._tool_panel.controls.window_slider.slider().value()
        self._user_preferences.wl_level = self._tool_panel.controls.level_slider.slider().value()
        self._user_preferences.wl_dr = self._tool_panel.controls.dr_slider.slider().value()
        save_user_preferences(self._user_preferences)

    def _save_diagnostics(self) -> None:
        return save_diagnostics(self, QMessageBox=QMessageBox)

    def open_folder_path(
        self,
        directory: Path,
        *,
        origin: str = TAB_ORIGIN_FOLDER,
        cache_session_id: str = "",
    ) -> None:
        return open_folder_path(self, directory, origin=origin, cache_session_id=cache_session_id)

    def _remember_session_source(
        self,
        source: str,
        folder: str | None = None,
        *,
        clip_count: int | None = None,
    ) -> None:
        return remember_session_source(
            self, source, folder, clip_count=clip_count, save_user_preferences=save_user_preferences
        )

    def _update_last_session_clip_count(self, clip_count: int) -> None:
        """Fill in «число клипов» once the load finished (Э5 §7.1)."""
        self._user_preferences.last_session_clip_count = int(clip_count)
        save_user_preferences(self._user_preferences)
        if hasattr(self, "_start_page"):
            self._start_page.set_continue_target(
                self._user_preferences.last_session_source,
                self._user_preferences.last_opened_folder,
                date=self._user_preferences.last_session_date,
                clip_count=self._user_preferences.last_session_clip_count,
            )

    def _on_mp4_export_failed(self, error_code: str) -> None:
        # The worker sends only a stable code; exception text can contain paths
        # and codec details that are not safe to surface in a dialog.
        del error_code
        message = tr("dialog.export_error.body", message=tr("status.mp4_export_failed"))
        QMessageBox.warning(self, tr("dialog.export_error.title"), message)
        self._show_status(tr("status.mp4_export_failed"))

    def _on_dcm_export_failed(self, error_code: str) -> None:
        del error_code
        message = tr("dialog.export_error.body", message=tr("status.dcm_export_failed"))
        QMessageBox.warning(self, tr("dialog.export_error.title"), message)
        self._show_status(tr("status.dcm_export_failed"))

    # ── tabs (Э9, PR-B) ─────────────────────────────────────────────
    # N-08: the sequence lives in `presentation/tab_coordinator.py`; the methods
    # below are the window's own names kept as thin delegations (the rest of the
    # window, the shortcuts and the tests drive the tabs through them).

    def _settle_unsaved_measurements(self) -> bool:
        return settle_unsaved_measurements(self, QMessageBox=QMessageBox)

    # ── downloads (Э9, PR-C): the cache, the history and the queue live in
    # `presentation/download_coordinator.py`; these are the window's own names ──

    def _on_scan_failed(self, message: str) -> None:
        from echo_personal_tool.application.localization import tr

        self._abort_tab_load()
        QMessageBox.warning(self, tr("error.scan_failed"), message)

    def _on_phase_timeline_failed(self, code: str, instance_uid: str, generation: int) -> None:
        self._phase_workers.pop(generation, None)
        if generation != self._phase_timeline_generation or instance_uid != self._phase_timeline_uid:
            return
        # Honest placeholder: the strip stays muted instead of painting a guess.
        logger.debug("cine phase detection unavailable: %s", code)
        # An explicit «D/S маркеры» request must not end in silence.
        self._show_phase_markers_hint(instance_uid, None)

    @_prof
    def _on_scroll_settled(self) -> None:
        _t0 = perf_counter() if _FREEZE_DIAG else 0
        if self._controller.state_manager.snapshot.is_playing:
            return
        self._viewer.refresh_after_scroll()
        self._viewer.reposition_overlays()
        self._viewer.tags_overlay.refresh()
        self._restore_doppler_for_current_instance()
        self._restore_mmode_for_current_instance()
        self._sync_doppler_tool_availability()
        # The overlay follows the frame (it was skipped while the strip was
        # dragged): rebuild it once, on the frame the scroll landed on.
        self._sync_results_overlay(self._controller.state_manager.snapshot)
        if _FREEZE_DIAG:
            _diag_log.warning(
                "[scroll_settled] total_ms=%.2f",
                (perf_counter() - _t0) * 1000,
            )

    @_prof
    def _on_frame_load_failed(self, message: str) -> None:
        from echo_personal_tool.application.localization import tr

        self._click_to_frame_started_at = None
        QMessageBox.warning(self, tr("error.load_failed"), message)

    def _apply_current_theme(self) -> None:
        apply_clinical_theme(
            font_size=self._user_preferences.ui_font_size,
            theme=self._user_preferences.theme_mode,
            accent_palette=self._user_preferences.accent_palette,
        )

    # ── Measurement panel 2.0 (TP-2 PR-1, experimental) ────────────

    def _save_tool_panel_width(self) -> None:
        """Persist the splitter width of the 2.0 panel (280–420 px)."""
        panel = getattr(self, "_tool_panel", None)
        if panel is None or not getattr(panel, "is_v2", False):
            return
        if self._content_splitter.indexOf(panel) < 0:
            return
        width = int(panel.width())
        if width <= 0 or self._user_preferences.panel_width == width:
            return
        self._user_preferences.panel_width = width
        save_user_preferences(self._user_preferences)

    # ── Radial menu (TP-6, spec §4.4) ──────────────────────────────

    def _on_auto_play_changed(self, enabled: bool) -> None:
        self._user_preferences.auto_play = enabled
        save_user_preferences(self._user_preferences)

    def _on_strain_window_closed(self) -> None:
        self._strain_window = None
        # The smoothing slider is a child of the viewer; without this it stays
        # visible after the strain window closes (issue #1).
        try:
            self._viewer._ste_sensitivity.hide()
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        return handle_event_filter(self, watched, event, base_event=super().eventFilter)

    @_prof
    def event(self, event) -> bool:
        return handle_event(self, event, base_event=super().event, qobject_is_alive=qobject_is_alive)

    def mousePressEvent(self, event) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and not self.is_native_window_frame()
            and not self.isFullScreen()
        ):
            local_pos = event.position().toPoint()
            zone = self.chrome_hit_test(local_pos)
            if zone in RESIZE_ZONES:
                start_system_resize(self, zone_to_qt_edges(zone))
                event.accept()
                return
            if zone == Zone.CAPTION:
                global_pos = event.globalPosition().toPoint()
                start_system_move(self, global_pos=global_pos, drag_offset=global_pos - self.pos())
                event.accept()
                return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:
        if self._handle_key_press(event):
            return
        super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        from echo_personal_tool.presentation.window.close_event import on_close_event

        on_close_event(self, event)

    #: Registry IDs which Multiview stage 1 refuses instead of silently
    #: drawing on the hidden main viewer (spec 10.2).
    _MULTIVIEW_BLOCKED_SHORTCUTS = (
        "caliper",
        "manual_contour",
        "model_contour",
        "calibration_toggle",
        "calibration_clear",
        "doppler_interval",
        "vti_trace",
        "refine_contour",
        "auto_segment",
        "ghost_toggle",
        "ghost_neighbor",
        "ghost_previous",
        "ghost_next",
        "delete_selection",
    )
