"""Assembling the main-window content row (extracted from MainWindow).

The rebuild picks the plan (focus overlay plan, or the slot plan for
the current document/multiview mode), tears down the previous assembly
(multiview, content layout, bottom gallery, splitter), rebuilds the
viewer column payload (welcome page, comparison panes, viewer or
M-mode split, tool-panel splitter), attaches left/center/right slots,
mounts the bottom gallery above the status bar, applies layout
visibility and rebalances the multiview splitter after the reveal.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QWidget

from echo_personal_tool.presentation.focus_mode import focus_plan
from echo_personal_tool.presentation.layout.presets import SLOT_PANES, SLOT_RAIL, SLOT_SPLIT, slot_plan
from echo_personal_tool.presentation.window.welcome_surface import mount_welcome_surface, restore_window_activation


def rebuild_layout(w: Any) -> None:
    """Assemble the content row from the slot table (spec §8.1: no flag branches)."""
    was_active = w.isActiveWindow()
    document = w._layout_document
    multiview = w._multiview_mode
    # the focus view is a tab-scoped overlay over the chosen preset,
    # not a preset of its own, so it contributes a plan and nothing else.
    # Leaving it reassembles the same document untouched.
    if w._focus_layout_active and not multiview:
        plan = focus_plan()
    else:
        plan = slot_plan(document, multiview=multiview)
    # The «В правой панели» mount must be released before the plan re-claims
    # the row (row mode) or before it is re-mounted in _apply_layout_visibility.
    w._tool_panel.set_tools_header(None)
    w._gallery.set_multiview_enabled(multiview)
    w._comparison.set_start_hint(None)
    w._content_widget.setUpdatesEnabled(False)
    try:
        w._teardown_multiview()
        w._release_content_layout()
        w._teardown_bottom_gallery()
        w._clear_splitter(w._content_splitter)
        if mount_welcome_surface(w):
            # Persist the chosen document, never geometry from the empty surface.
            # Layout-menu changes must survive a restart even before a study opens.
            w.statusBar().setVisible(document.status_bar_visible)
            w._save_layout_state()
            return
        w._sync_gallery_mode(plan)

        if SLOT_RAIL in (plan.left, plan.right):
            w._ensure_tool_rail()

        use_splitter = plan.center == SLOT_SPLIT
        column = w._ensure_viewer_column()
        core = w._viewer_stack

        if multiview and not w._has_loaded_study:
            # A persisted Multiview preference must not hide the empty-tab
            # welcome page on startup. Panes are created when data arrive.
            w._viewer_stack.setCurrentWidget(w._start_page)
            column.set_center(core)
            column.set_top(w._column_top_widget(plan))
            column.set_bottom(w.protocol.ensure_step_bar())
            w.protocol.sync_step_bar()
            center: QWidget = column
        elif plan.center == SLOT_PANES:
            w._ensure_multiview_panes()
            assert w._pane_left is not None and w._pane_right is not None
            w._content_splitter.addWidget(w._pane_left)
            w._content_splitter.addWidget(w._pane_right)
            w._content_splitter.setHandleWidth(2)
            w._content_splitter.setChildrenCollapsible(False)
            w._content_splitter.setStretchFactor(0, 1)
            w._content_splitter.setStretchFactor(1, 1)
            w._content_splitter.blockSignals(True)
            w._content_splitter.setSizes([800, 800])
            w._content_splitter.blockSignals(False)
            w._ensure_multiview_transport()
            # The two panes are the column's payload already split, and the
            # row is never assembled in Multiview (§10.2 of the comparison
            # spec: the tools are refused there), so the splitter goes into
            # the content row on its own.
            column.set_center(None)
            column.set_top(None)
            center = w._content_splitter
        else:
            if w._mmode_active:
                # M-mode: viewer + trace in a vertical splitter, the tool row
                # above both of them (§4.1 — one strip per snapshot column).
                # This applies to every single-view preset, not only the
                # classic centre splitter, so a rebuild cannot drop the trace.
                core = w._prepare_mmode_splitter()
            column.set_center(core)
            column.set_top(w._column_top_widget(plan))
            # the step bar lives in the column's bottom slot, between
            # the image and (later) the cine loop; it hides itself when no
            # protocol runs.
            column.set_bottom(w.protocol.ensure_step_bar())
            w.protocol.sync_step_bar()
            if use_splitter:
                w._content_splitter.setChildrenCollapsible(True)
                w._content_splitter.blockSignals(True)
                w._content_splitter.addWidget(column)
                column.show()
                w._content_splitter.addWidget(w._tool_panel)
                w._content_splitter.setStretchFactor(0, 1)
                w._content_splitter.setStretchFactor(1, 0)
                w._content_splitter.setSizes([800, w._tool_panel_preferred_width()])
                w._content_splitter.blockSignals(False)
                # QSplitter can retain a minimum computed while the tool
                # row was still wide; let its children reflow on shrink.
                w._content_splitter.setMinimumWidth(0)
                center = w._content_splitter
            else:
                center = column

        if not multiview:
            w._detach_viewer2()

        left = w._slot_widget(plan.left)
        right = w._slot_widget(plan.right)

        if left is not None:
            left.show()
            w._content_layout.addWidget(left)
        if center is not None:
            center.show()
            w._content_layout.addWidget(center, stretch=1)
        if right is not None:
            right.show()
            w._content_layout.addWidget(right)

        if plan.bottom is not None:
            w._bottom_container = QWidget()
            bottom_layout = QHBoxLayout(w._bottom_container)
            bottom_layout.setContentsMargins(0, 0, 0, 0)
            bottom_layout.addWidget(w._gallery)
            if w.statusBar() is not None:
                status_index = w._root_layout.indexOf(w.statusBar())
                w._root_layout.insertWidget(status_index, w._bottom_container)
            else:
                w._root_layout.addWidget(w._bottom_container)

        w.statusBar().setVisible(document.status_bar_visible)
        w._apply_layout_visibility(
            document, multiview=multiview, plan=plan, use_splitter=use_splitter, left=left, right=right
        )
        if SLOT_RAIL in (plan.left, plan.right):
            w._attach_pinned_tool_panel()
        w._apply_tool_panel_frame(w._user_preferences)
        w._save_layout_state()
    finally:
        w._content_widget.setUpdatesEnabled(True)
        if was_active:
            QTimer.singleShot(0, lambda: restore_window_activation(w))
    if w._mmode_active and not multiview:
        w._sync_mmode_surface_visibility()
    elif w._mmode_vertical_splitter is not None:
        w._mmode_vertical_splitter.hide()
    if multiview:
        # Rebalance only after the splitter has a real on-screen width.
        # Calling setSizes while it is still hidden can preserve the old
        # viewer/tool-panel ratio on Windows (especially at high DPI).
        QTimer.singleShot(0, w._balance_multiview_splitter)
