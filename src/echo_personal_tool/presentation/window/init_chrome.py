"""Assembling the window chrome (extracted from MainWindow.__init__).

Builds the static furniture of the main window: the central widget
with its root layout, the system bar and the custom title bar hosting
the tab strip, the main stack (content + empty-tab placeholder), the
thumbnail gallery and the content splitter with its panel-width timer.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.presentation.system_bar import SystemBar
from echo_personal_tool.presentation.tab_bar import EmptyTabPlaceholder, TabStrip
from echo_personal_tool.presentation.thumbnail_gallery import ThumbnailGalleryWidget
from echo_personal_tool.presentation.window.app_menu import build_app_menu
from echo_personal_tool.presentation.window_chrome import WindowTitleBar


def build_window_chrome(w: Any) -> None:
    central = QWidget()
    w.setCentralWidget(central)
    w._root_layout = QVBoxLayout(central)
    w._root_layout.setContentsMargins(0, 0, 0, 0)
    w._root_layout.setSpacing(0)
    w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    w._system_bar = SystemBar(profile_capabilities=w._profile_capabilities)
    w._system_bar.set_references_visible(w._profile_capabilities.reference_ui)
    # Top bar shows only the study/file name; statuses go to the bottom bar.
    w._system_bar.set_status_visible(False)
    w._system_bar.multiview_toggle_requested.connect(w._on_multiview_button)
    w._system_bar.set_multiview_checked(w._multiview_mode)
    w._controller.decode_progress.connect(w._system_bar.show_decode_progress)
    w._controller.decode_finished.connect(w._system_bar.hide_decode_progress)
    w._title_bar = WindowTitleBar()
    w._title_bar.set_app_menu(build_app_menu(w))
    w._title_bar.set_window_controls_visible(not w.is_native_window_frame())
    w._title_bar.minimize_requested.connect(w.showMinimized)
    w._title_bar.maximize_requested.connect(w._toggle_maximize)
    w._title_bar.close_requested.connect(w.close)
    w._title_bar.command_text_changed.connect(w._on_command_text_changed)
    w._title_bar.command_submitted.connect(w._on_command_submitted)
    w._tab_strip = TabStrip()
    w._title_bar.adopt_tab_strip(w._tab_strip)
    w._tab_strip.tab_selected.connect(w._on_tab_selected)
    w._tab_strip.tab_close_requested.connect(w._on_tab_close_requested)
    w._tab_strip.tab_close_others_requested.connect(lambda keep_tab_id: w._tab_coordinator.close_others(keep_tab_id))
    w._tab_strip.tab_moved.connect(lambda from_index, to_index: w._tab_coordinator.move_tab(from_index, to_index))
    w._sync_command_choices()
    w._root_layout.addWidget(w._title_bar)
    w._root_layout.addWidget(w._system_bar)

    w._content_widget = QWidget()
    w._empty_tab_page = EmptyTabPlaceholder()
    w._main_stack = QStackedWidget()
    # A tall report must not steal height from the patient/action row.
    w._main_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
    w._main_stack.setMinimumHeight(0)
    w._main_stack.addWidget(w._content_widget)
    w._main_stack.addWidget(w._empty_tab_page)
    w._root_layout.addWidget(w._main_stack, stretch=1)
    w._content_layout = QHBoxLayout(w._content_widget)
    w._content_layout.setContentsMargins(0, 0, 0, 0)
    w._content_layout.setSpacing(0)

    w._gallery = ThumbnailGalleryWidget()
    w._gallery.set_thumbnail_loader(w._controller.load_thumbnail)
    w._controller.set_thumbnail_preview_size_provider(w._gallery.thumbnail_preview_size)
    w._controller.thumbnail_loaded.connect(w._gallery.set_thumbnail)
    w._wire_gallery_signals()

    w._content_splitter = QSplitter(Qt.Orientation.Horizontal)
    w._content_splitter.setHandleWidth(2)
    w._content_splitter.splitterMoved.connect(w._on_content_splitter_moved)
    w._panel_width_timer = QTimer(w)
    w._panel_width_timer.setSingleShot(True)
    w._panel_width_timer.setInterval(400)
    w._panel_width_timer.timeout.connect(w._save_tool_panel_width)
