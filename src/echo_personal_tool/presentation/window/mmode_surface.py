"""M-mode splitter lifecycle, visibility and frame-caliper startup."""

from __future__ import annotations

import logging
from typing import Any, cast

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSplitter

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.application.localization import tr

# Qt's QWIDGETSIZE_MAX (not exported by PySide6). A previous M-mode
# animation may have left the widget clamped to a collapsed maximum height.
_QT_MAX_WIDGET_HEIGHT = 0xFFFFFF

logger = logging.getLogger(__name__)


def toggle_mmode(self: Any) -> None:
    self._mmode_active = not self._mmode_active
    self._refresh_tool_buttons()
    if self._mmode_active:
        self._activate_mmode()
        try:
            self._viewer.mmode.start_line()
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="unexpected", level=logging.DEBUG)
        self._sync_tool_panel_context()
        self._show_status(tr("status.mmode_activated"))
    else:
        try:
            self._viewer.mmode.cancel_line()
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
        self._deactivate_mmode()
        self._sync_tool_panel_context()
        self.setFocus()
        self.activateWindow()
        self._show_status(tr("status.mmode_deactivated"))


def prepare_mmode_splitter(self: Any) -> QSplitter:
    """Keep the viewer above the trace in one vertical, non-collapsible splitter."""
    widget = self._ensure_mmode_widget()
    splitter = self._mmode_vertical_splitter
    created = splitter is None
    if created:
        splitter = QSplitter(Qt.Orientation.Vertical, parent=self._content_widget)
        splitter.setHandleWidth(4)
        self._mmode_vertical_splitter = splitter
    assert splitter is not None
    # insertWidget moves an existing child, so a preset rebuild cannot swap
    # the image and the trace or add a duplicate pane.
    splitter.insertWidget(0, self._viewer_stack)
    splitter.insertWidget(1, widget)
    splitter.setChildrenCollapsible(False)
    splitter.setStretchFactor(0, 1)
    splitter.setStretchFactor(1, 1)
    if created:
        splitter.setSizes([400, 600])
    return cast("QSplitter", splitter)


def sync_mmode_surface_visibility(self: Any) -> None:
    """Re-show both panes after ``ViewerColumn.set_center()`` hides the old one.

    A reparented child that was explicitly hidden stays hidden even when its
    new parent is shown: without this the 2D image *and* its built-in cine
    transport disappear while the M-mode trace takes the whole column.
    """
    if not self._mmode_active or self._mmode_vertical_splitter is None or self._mmode_widget is None:
        return
    widget = self._mmode_widget
    widget.setMaximumHeight(_QT_MAX_WIDGET_HEIGHT)
    self._mmode_vertical_splitter.show()
    self._viewer_stack.show()
    widget.show()
    self._content_layout.activate()
    # QSplitter can keep a zero-height pane from the hidden state on Win32;
    # reapply the initial proportions before the first paint.
    sizes = self._mmode_vertical_splitter.sizes()
    if len(sizes) != 2 or 0 in sizes:
        self._mmode_vertical_splitter.setSizes([400, 600])


def finish_mmode_deactivation(self: Any) -> None:
    self._mmode_active = False
    splitter = self._mmode_vertical_splitter
    if splitter is None:
        return
    widget = self._mmode_widget
    if widget is not None:
        # Hide before deleteLater(): otherwise a collapsed-but-visible trace
        # stays on screen for an extra event-loop turn (Win10 repaint lag).
        widget.hide()
        widget.setMaximumHeight(_QT_MAX_WIDGET_HEIGHT)
    splitter.hide()
    # Remove the viewer surface from the vertical splitter before rebuilding.
    self._viewer_stack.setParent(self._content_widget)
    splitter.deleteLater()
    self._mmode_vertical_splitter = None
    self._mmode_widget = None
    # Rebuild layout to restore proper structure, then repaint synchronously
    # so no strip of the old trace survives the close click.
    self._rebuild_layout()
    # Reparenting out of a hidden splitter can leave the stack explicitly
    # hidden until the next event-loop turn in the non-splitter presets.
    self._viewer_stack.show()
    current_surface = self._viewer_stack.currentWidget()
    if current_surface is not None:
        current_surface.show()
    # The horizontal splitter can keep the M-mode column's cached width
    # until the next event-loop turn; restore the 2D proportions now too.
    self._content_layout.activate()
    if self._content_splitter.indexOf(self._tool_panel) >= 0:
        self._content_splitter.setSizes([800, self._tool_panel_preferred_width()])
    self._sync_tool_panel_context()
    self._content_widget.repaint()


def start_mmode_frame_sequence_or_calibrate(self: Any, labels: tuple[str, ...], *, ed: bool) -> None:
    """Apply Teichholz labels to the current M-mode frame instead of launching anatomic M-mode."""
    if not self._viewer.mmode.is_calibrated():
        self._viewer.mmode.try_apply_from_dicom_or_heuristic()
    if not self._viewer.mmode.is_calibrated():
        if self._viewer.mmode.start_panel_calibration():
            self._show_status(tr("status.mmode_calibration_start"))
        else:
            self._show_status(tr("status.load_frame"))
        return
    if not self._viewer.mmode.start_frame_caliper_sequence(labels):
        self._show_status(tr("status.load_frame"))
        return
    if ed:
        self._tool_panel.measure.clear_action_highlight()
        self._viewer.clear_frame_overlay()
        self._viewer.append_frame_overlay(tr("status.lv_diastole_overlay"))
        self._show_status(tr("status.lv_diastole_sequence"))
    else:
        self._viewer.clear_frame_overlay()
        self._viewer.append_frame_overlay(tr("status.lv_systole_place"))
        self._show_status(tr("status.lv_systole_place"))
