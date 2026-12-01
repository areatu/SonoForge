"""Slot visibility pass of the layout rebuild (extracted from MainWindow).

Given the resolved slot plan the pass decides which widget is on screen:
the viewer stays stacked, the multiview panes follow the workspace, the
gallery yields its row to the image when no slot carries it, the tool rail
shows only where the plan has a rail slot (hiding its panels toggle in the
focus view), the tool row becomes the panel's own tools block or the head
of the snapshot column, and the wide tool panel is shown when placed,
pinned to the rail, or hidden otherwise.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QWidget

from echo_personal_tool.presentation.layout.presets import (
    SLOT_RAIL,
    SLOT_TOOL_PANEL,
    SLOT_TOOL_ROW,
    LayoutConfigV2,
    SlotPlan,
)


def apply_layout_visibility(
    w: Any,
    document: LayoutConfigV2,
    *,
    multiview: bool,
    plan: SlotPlan,
    use_splitter: bool,
    left: QWidget | None,
    right: QWidget | None,
) -> None:
    if w._viewer_stack.indexOf(w._viewer) < 0:
        w._viewer.show()
    if w._ctmr.apply_layout_visibility():
        return
    if multiview and w._has_loaded_study:
        if w._pane_left is not None:
            w._pane_left.show()
        if w._pane_right is not None:
            w._pane_right.show()
    elif multiview:
        # Persisted pane wrappers can remain parented to the content widget
        # while an empty workspace displays the welcome stack.
        for pane in (w._pane_left, w._pane_right):
            if pane is not None and w._content_splitter.indexOf(pane) < 0:
                pane.hide()

    if plan.bottom is not None:
        if w._bottom_container is not None:
            w._bottom_container.show()
        w._gallery.show()
    elif left is w._gallery or right is w._gallery:
        if w._gallery is not None:
            w._gallery.show()
    else:
        # the focus view gives the whole row to the image.  A gallery
        # left out of every slot is detached, not deleted — hiding it here
        # keeps it from floating over the snapshot at its old geometry.
        if w._gallery is not None:
            w._gallery.hide()

    rail = SLOT_RAIL in (plan.left, plan.right)
    if w._tool_rail is not None:
        w._tool_rail.setVisible(rail)
        # §4.8: focus has no study panels, so the rail hides the toggle that
        # would bring them back; the normal view returns it.
        w._tool_rail.set_panels_button_visible(not w._focus_layout_active)
    panel_buttons = w._panel_tool_buttons(document, multiview)
    if panel_buttons:
        # Layout «В правой панели»: the row is the panel's own tools
        # block — mounted at the top of the right panel, where it folds
        # into «Ещё» at panel width instead of disappearing.
        w._tool_panel.set_tools_header(w._ensure_tool_row())
    elif w._tool_row is not None:
        # The row is the head of the snapshot column, so the column decides
        # whether it is on screen; the plan only says whether it exists.
        w._tool_row.setVisible(plan.top == SLOT_TOOL_ROW)
    placed = use_splitter or SLOT_TOOL_PANEL in (plan.left, plan.right)
    if placed:
        w._tool_panel.show()
    elif rail and w._rail_panels_pinned and not w._focus_layout_active:
        # The rail's bottom button can bring the wide panel back even where the
        # preset gives it no slot of its own (§4.2); the pin survives a rebuild.
        w._tool_panel.show()
        w._attach_pinned_tool_panel()
    else:
        # §4.2: the rail takes the place of the wide panel only where the
        # preset gives that panel no slot of its own.  Under a filmstrip both
        # sides are free, so the rail sits left of the image and the panel
        # keeps the right slot.
        w._tool_panel.hide()
    w._refresh_tool_buttons()
