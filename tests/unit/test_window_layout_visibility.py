"""Unit tests for the slot visibility pass of the layout rebuild (seam 76).

``presentation.window.layout_visibility`` decides which widget is on
screen after a rebuild: the viewer stays stacked, the multiview panes
follow the workspace, the gallery yields its row when no slot carries it,
the rail/row/panel follow the plan and the rail pin.  The ctmr controller
claiming the pass short-circuits everything.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.layout.presets import SLOT_RAIL, SLOT_TOOL_PANEL, SLOT_TOOL_ROW
from echo_personal_tool.presentation.window import layout_visibility

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeWindow:
    def __init__(
        self,
        *,
        viewer_in_stack: bool = True,
        ctmr_applies: bool = False,
        loaded: bool = True,
        pane_left=None,
        pane_right=None,
        bottom_container=None,
        rail=None,
        tool_row=None,
        rail_pinned: bool = False,
        focus_active: bool = False,
        panel_buttons: bool = False,
    ) -> None:
        self.log: list = []
        self._viewer = SimpleNamespace(show=_recorder(self.log, "viewer.show"))
        self._viewer_stack = SimpleNamespace(indexOf=lambda _w: 0 if viewer_in_stack else -1)
        self._ctmr = SimpleNamespace(apply_layout_visibility=_recorder(self.log, "ctmr_apply", ctmr_applies))
        self._has_loaded_study = loaded
        self._pane_left = pane_left
        self._pane_right = pane_right
        self._content_splitter = SimpleNamespace(indexOf=lambda _w: -1)
        self._bottom_container = bottom_container
        self._gallery = SimpleNamespace(
            show=_recorder(self.log, "gallery.show"),
            hide=_recorder(self.log, "gallery.hide"),
        )
        self._tool_rail = rail
        self._tool_row = tool_row
        self._rail_panels_pinned = rail_pinned
        self._focus_layout_active = focus_active
        self._tool_panel = SimpleNamespace(
            show=_recorder(self.log, "panel.show"),
            hide=_recorder(self.log, "panel.hide"),
            set_tools_header=_recorder(self.log, "panel.set_tools_header"),
        )
        self._panel_tool_buttons = _recorder(self.log, "panel_tool_buttons", panel_buttons)
        self._ensure_tool_row = _recorder(self.log, "ensure_tool_row", "ROW")
        self._attach_pinned_tool_panel = _recorder(self.log, "attach_pinned_panel")
        self._refresh_tool_buttons = _recorder(self.log, "refresh_tool_buttons")


def _plan(**over):
    base = dict(bottom=None, left=SLOT_RAIL, right=None, top=SLOT_TOOL_ROW)
    base.update(over)
    return SimpleNamespace(**base)


def _doc():
    return SimpleNamespace(name="doc")


def _pane(name: str):
    log: list = []
    return SimpleNamespace(
        log=log,
        show=_recorder(log, f"{name}.show"),
        hide=_recorder(log, f"{name}.hide"),
    )


def _rail():
    log: list = []
    return SimpleNamespace(
        log=log,
        setVisible=_recorder(log, "rail.setVisible"),
        set_panels_button_visible=_recorder(log, "rail.set_panels_button_visible"),
    )


def _row():
    log: list = []
    return SimpleNamespace(log=log, setVisible=_recorder(log, "row.setVisible"))


def test_an_unstacked_viewer_is_shown() -> None:
    w = FakeWindow(viewer_in_stack=False)
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=False, plan=_plan(), use_splitter=False, left=None, right=None
    )
    assert ("viewer.show", (), {}) in w.log


def test_the_ctmr_claim_short_circuits_the_pass() -> None:
    w = FakeWindow(ctmr_applies=True)
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=False, plan=_plan(), use_splitter=False, left=None, right=None
    )
    assert ("ctmr_apply", (), {}) in w.log
    assert ("gallery.show", (), {}) not in w.log
    assert ("refresh_tool_buttons", (), {}) not in w.log


def test_multiview_panes_follow_the_loaded_workspace() -> None:
    left, right = _pane("left"), _pane("right")
    w = FakeWindow(pane_left=left, pane_right=right, loaded=True)
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=True, plan=_plan(), use_splitter=False, left=None, right=None
    )
    assert ("left.show", (), {}) in left.log and ("right.show", (), {}) in right.log


def test_persisted_panes_hide_on_an_empty_workspace() -> None:
    left, right = _pane("left"), _pane("right")
    w = FakeWindow(pane_left=left, pane_right=right, loaded=False)
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=True, plan=_plan(), use_splitter=False, left=None, right=None
    )
    assert ("left.hide", (), {}) in left.log and ("right.hide", (), {}) in right.log


def test_a_bottom_slot_brings_the_gallery_row_back() -> None:
    bottom_log: list = []
    bottom = SimpleNamespace(show=_recorder(bottom_log, "bottom.show"))
    w = FakeWindow(bottom_container=bottom)
    layout_visibility.apply_layout_visibility(
        w,
        _doc(),
        multiview=False,
        plan=_plan(bottom="gallery"),
        use_splitter=False,
        left=None,
        right=None,
    )
    assert ("bottom.show", (), {}) in bottom_log
    assert ("gallery.show", (), {}) in w.log


def test_a_gallery_in_a_side_slot_stays_visible_without_a_bottom_row() -> None:
    w = FakeWindow()
    gallery = w._gallery
    layout_visibility.apply_layout_visibility(
        w,
        _doc(),
        multiview=False,
        plan=_plan(),
        use_splitter=False,
        left=gallery,
        right=None,
    )
    assert ("gallery.show", (), {}) in w.log


def test_an_unplaced_gallery_hides_under_the_focus_view() -> None:
    w = FakeWindow()
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=False, plan=_plan(left=None, right=None), use_splitter=False, left=None, right=None
    )
    assert ("gallery.hide", (), {}) in w.log


def test_the_rail_follows_the_plan_and_the_focus_mode() -> None:
    rail = _rail()
    w = FakeWindow(rail=rail)
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=False, plan=_plan(), use_splitter=False, left=None, right=None
    )
    assert ("rail.setVisible", (True,), {}) in rail.log
    assert ("rail.set_panels_button_visible", (True,), {}) in rail.log  # normal view

    rail2 = _rail()
    w2 = FakeWindow(rail=rail2, focus_active=True)
    layout_visibility.apply_layout_visibility(
        w2, _doc(), multiview=False, plan=_plan(), use_splitter=False, left=None, right=None
    )
    assert ("rail.set_panels_button_visible", (False,), {}) in rail2.log  # focus hides the toggle

    rail3 = _rail()
    w3 = FakeWindow(rail=rail3)
    layout_visibility.apply_layout_visibility(
        w3,
        _doc(),
        multiview=False,
        plan=_plan(left=None, right=None),
        use_splitter=False,
        left=None,
        right=None,
    )
    assert ("rail.setVisible", (False,), {}) in rail3.log


def test_panel_buttons_mount_the_tool_row_in_the_panel() -> None:
    w = FakeWindow(panel_buttons=True, tool_row=_row())
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=False, plan=_plan(), use_splitter=False, left=None, right=None
    )
    assert ("panel.set_tools_header", ("ROW",), {}) in w.log


def test_the_snapshot_column_decides_the_row_visibility() -> None:
    row = _row()
    w = FakeWindow(tool_row=row)
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=False, plan=_plan(top=SLOT_TOOL_ROW), use_splitter=False, left=None, right=None
    )
    assert ("row.setVisible", (True,), {}) in row.log

    row2 = _row()
    w2 = FakeWindow(tool_row=row2)
    layout_visibility.apply_layout_visibility(
        w2, _doc(), multiview=False, plan=_plan(top=None), use_splitter=False, left=None, right=None
    )
    assert ("row.setVisible", (False,), {}) in row2.log


def test_the_placed_panel_is_shown() -> None:
    w = FakeWindow()
    layout_visibility.apply_layout_visibility(
        w,
        _doc(),
        multiview=False,
        plan=_plan(left=SLOT_TOOL_PANEL),
        use_splitter=False,
        left=None,
        right=None,
    )
    assert ("panel.show", (), {}) in w.log
    assert ("attach_pinned_panel", (), {}) not in w.log


def test_the_splitter_counts_as_placed() -> None:
    w = FakeWindow()
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=False, plan=_plan(), use_splitter=True, left=None, right=None
    )
    assert ("panel.show", (), {}) in w.log


def test_the_rail_pin_brings_the_wide_panel_back() -> None:
    w = FakeWindow(rail=_rail(), rail_pinned=True)
    layout_visibility.apply_layout_visibility(
        w,
        _doc(),
        multiview=False,
        plan=_plan(left=SLOT_RAIL, right=None),
        use_splitter=False,
        left=None,
        right=None,
    )
    assert ("panel.show", (), {}) in w.log
    assert ("attach_pinned_panel", (), {}) in w.log


def test_an_unplaced_unpinned_panel_hides() -> None:
    w = FakeWindow()
    layout_visibility.apply_layout_visibility(
        w,
        _doc(),
        multiview=False,
        plan=_plan(left=None, right=None),
        use_splitter=False,
        left=None,
        right=None,
    )
    assert ("panel.hide", (), {}) in w.log


def test_the_pass_always_refreshes_the_tool_buttons() -> None:
    w = FakeWindow()
    layout_visibility.apply_layout_visibility(
        w, _doc(), multiview=False, plan=_plan(), use_splitter=False, left=None, right=None
    )
    assert ("refresh_tool_buttons", (), {}) in w.log
