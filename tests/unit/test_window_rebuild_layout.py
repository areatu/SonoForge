"""Unit tests for the main-window content row rebuild (seam 82).

``presentation.window.rebuild_layout`` reassembles the content row from
the slot table: it releases the previous assembly, rebuilds the viewer
column (welcome page, comparison panes, viewer/M-mode split, tool-panel
splitter), attaches the left/center/right slots, mounts the bottom
gallery, applies layout visibility and defers the multiview splitter
rebalance.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.layout.presets import SLOT_PANES, SLOT_RAIL, SLOT_SPLIT
from echo_personal_tool.presentation.window import rebuild_layout

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _plan(left=None, right=None, center="gallery", bottom=None):
    return SimpleNamespace(left=left, right=right, center=center, bottom=bottom)


class FakeColumn:
    def __init__(self, log: list) -> None:
        self.log = log

    def __getattr__(self, name):
        return _recorder(self.log, f"column.{name}")


class FakeSplitter:
    def __init__(self, log: list) -> None:
        self.log = log

    def __getattr__(self, name):
        return _recorder(self.log, f"splitter.{name}")


class FakeWindow:
    def __init__(
        self,
        *,
        multiview=False,
        focus_active=False,
        has_study=True,
        mmode_active=False,
        pane_left=None,
        pane_right=None,
        status_bar_visible=True,
    ) -> None:
        self.log: list = []
        self.isActiveWindow = lambda: False
        self._layout_document = SimpleNamespace(status_bar_visible=status_bar_visible)
        self._multiview_mode = multiview
        self._focus_layout_active = focus_active
        self._tool_panel = SimpleNamespace(set_tools_header=_recorder(self.log, "set_tools_header"))
        self._gallery = SimpleNamespace(set_multiview_enabled=_recorder(self.log, "set_multiview_enabled"))
        self._comparison = SimpleNamespace(set_start_hint=_recorder(self.log, "set_start_hint"))
        self._content_widget = SimpleNamespace(setUpdatesEnabled=_recorder(self.log, "setUpdatesEnabled"))
        self._teardown_multiview = _recorder(self.log, "_teardown_multiview")
        self._release_content_layout = _recorder(self.log, "_release_content_layout")
        self._teardown_bottom_gallery = _recorder(self.log, "_teardown_bottom_gallery")
        self._clear_splitter = _recorder(self.log, "_clear_splitter")
        self._content_splitter = FakeSplitter(self.log)
        self._sync_gallery_mode = _recorder(self.log, "_sync_gallery_mode")
        self._ensure_tool_rail = _recorder(self.log, "_ensure_tool_rail")
        self._ensure_viewer_column = _recorder(self.log, "_ensure_viewer_column", FakeColumn(self.log))
        self._viewer_stack = SimpleNamespace(setCurrentWidget=_recorder(self.log, "setCurrentWidget"))
        self._start_page = "START"
        self._has_loaded_study = has_study
        self._pane_left = pane_left
        self._pane_right = pane_right
        self._ensure_multiview_panes = _recorder(self.log, "_ensure_multiview_panes")
        self._ensure_multiview_transport = _recorder(self.log, "_ensure_multiview_transport")
        self._mmode_active = mmode_active
        self._mmode_vertical_splitter = None
        self._prepare_mmode_splitter = _recorder(self.log, "_prepare_mmode_splitter", "MMODE-SPLIT")
        self._tool_panel_preferred_width = lambda: 300
        self._detach_viewer2 = _recorder(self.log, "_detach_viewer2")
        self._column_top_widget = _recorder(self.log, "_column_top_widget", "TOP")
        self.protocol = SimpleNamespace(
            ensure_step_bar=_recorder(self.log, "ensure_step_bar", "STEP-BAR"),
            sync_step_bar=_recorder(self.log, "sync_step_bar"),
        )
        self._slot_w = SimpleNamespace(show=_recorder(self.log, "slot.show"))
        self._slot_widget = _recorder(self.log, "_slot_widget", self._slot_w)
        self._content_layout = SimpleNamespace(addWidget=_recorder(self.log, "content.addWidget"))
        self._bottom_container = None
        self._root_layout = SimpleNamespace(
            indexOf=_recorder(self.log, "root.indexOf", 0),
            insertWidget=_recorder(self.log, "root.insertWidget"),
            addWidget=_recorder(self.log, "root.addWidget"),
        )
        self._status_bar = SimpleNamespace(setVisible=_recorder(self.log, "status.setVisible"))
        self._apply_layout_visibility = _recorder(self.log, "_apply_layout_visibility")
        self._attach_pinned_tool_panel = _recorder(self.log, "_attach_pinned_tool_panel")
        self._apply_tool_panel_frame = _recorder(self.log, "_apply_tool_panel_frame")
        self._save_layout_state = _recorder(self.log, "_save_layout_state")
        self._sync_mmode_surface_visibility = _recorder(self.log, "_sync_mmode_surface_visibility")
        self._balance_multiview_splitter = _recorder(self.log, "_balance_multiview_splitter")
        self._user_preferences = "PREFS"

    def statusBar(self):
        return self._status_bar


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    captured: dict = {}
    monkeypatch.setattr(rebuild_layout, "mount_welcome_surface", lambda w: False)
    plan = _plan()
    monkeypatch.setattr(rebuild_layout, "focus_plan", lambda: plan)
    monkeypatch.setattr(
        rebuild_layout,
        "slot_plan",
        lambda document, *, multiview: (captured.update(slot_args=(document, multiview)), plan)[1],
    )
    shots: list = []

    class FakeHBox:
        added: list = []

        def __init__(self, parent) -> None:
            self.parent = parent

        def setContentsMargins(self, *args) -> None:
            pass

        def addWidget(self, widget) -> None:
            FakeHBox.added.append(widget)

    FakeHBox.added = []
    monkeypatch.setattr(rebuild_layout, "QHBoxLayout", FakeHBox)
    monkeypatch.setattr(rebuild_layout, "QWidget", lambda *args, **kwargs: SimpleNamespace(name="bottom"))
    monkeypatch.setattr(
        rebuild_layout, "QTimer", SimpleNamespace(singleShot=lambda delay, cb: shots.append((delay, cb)))
    )
    return SimpleNamespace(plan=plan, captured=captured, shots=shots, hbox=FakeHBox)


def test_the_focus_overlay_plan_wins_when_active(_patch) -> None:
    w = FakeWindow(focus_active=True)
    rebuild_layout.rebuild_layout(w)
    assert "slot_args" not in _patch.captured
    assert [e for e in w.log if e[0] == "_sync_gallery_mode"] != []


def test_the_slot_plan_receives_document_and_multiview(_patch) -> None:
    w = FakeWindow(multiview=True)
    rebuild_layout.rebuild_layout(w)
    document, multiview = _patch.captured["slot_args"]
    assert document is w._layout_document
    assert multiview is True


def test_the_chrome_resets_before_the_rebuild(_patch) -> None:
    w = FakeWindow(multiview=True)
    rebuild_layout.rebuild_layout(w)
    assert ("set_tools_header", (None,), {}) in w.log
    assert ("set_multiview_enabled", (True,), {}) in w.log
    assert ("set_start_hint", (None,), {}) in w.log


def test_the_previous_assembly_is_released_first(_patch) -> None:
    w = FakeWindow()
    rebuild_layout.rebuild_layout(w)
    names = [e[0] for e in w.log]
    assert ("_clear_splitter", (w._content_splitter,), {}) in w.log
    assert names.index("_teardown_multiview") < names.index("_sync_gallery_mode")
    assert names.count("setUpdatesEnabled") == 2
    assert names.index("setUpdatesEnabled") < names.index("_teardown_multiview")
    assert names[-1] == "setUpdatesEnabled"


def test_updates_enabled_is_restored_on_a_teardown_crash(_patch) -> None:
    w = FakeWindow()
    calls: list = []
    w._content_widget = SimpleNamespace(setUpdatesEnabled=lambda flag: calls.append(flag))
    w._release_content_layout = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    with pytest.raises(RuntimeError, match="boom"):
        rebuild_layout.rebuild_layout(w)
    assert calls == [False, True]


def test_a_rail_slot_ensures_and_pins_the_tool_rail(_patch) -> None:
    w = FakeWindow()
    _patch.plan.left = SLOT_RAIL
    rebuild_layout.rebuild_layout(w)
    assert ("_ensure_tool_rail", (), {}) in w.log
    assert ("_attach_pinned_tool_panel", (), {}) in w.log


def test_an_empty_multiview_session_keeps_the_welcome_page(_patch) -> None:
    w = FakeWindow(multiview=True, has_study=False)
    rebuild_layout.rebuild_layout(w)
    assert ("setCurrentWidget", ("START",), {}) in w.log
    assert ("_ensure_multiview_panes", (), {}) not in w.log
    assert ("column.set_center", (w._viewer_stack,), {}) in w.log
    assert ("column.set_top", ("TOP",), {}) in w.log
    assert ("column.set_bottom", ("STEP-BAR",), {}) in w.log
    assert ("sync_step_bar", (), {}) in w.log


def test_the_pane_plan_splits_the_comparison_row(_patch) -> None:
    w = FakeWindow(pane_left="L", pane_right="R")
    _patch.plan.center = SLOT_PANES
    rebuild_layout.rebuild_layout(w)
    assert ("_ensure_multiview_panes", (), {}) in w.log
    assert ("_ensure_multiview_transport", (), {}) in w.log
    assert ("column.set_center", (None,), {}) in w.log
    adds = [e for e in w.log if e[0] == "splitter.addWidget"]
    assert adds[0][1] == ("L",)
    assert adds[1][1] == ("R",)
    sizes = [e for e in w.log if e[0] == "splitter.setSizes"]
    assert sizes[0][1] == ([800, 800],)


def test_mmode_wraps_the_core_in_a_vertical_splitter(_patch) -> None:
    w = FakeWindow(mmode_active=True)
    rebuild_layout.rebuild_layout(w)
    assert ("_prepare_mmode_splitter", (), {}) in w.log
    sets = [e for e in w.log if e[0] == "column.set_center"]
    assert sets[0][1] == ("MMODE-SPLIT",)
    assert ("_sync_mmode_surface_visibility", (), {}) in w.log


def test_an_idle_mmode_splitter_is_hidden(_patch) -> None:
    w = FakeWindow()
    w._mmode_vertical_splitter = SimpleNamespace(hide=_recorder(w.log, "mmode.hide"))
    rebuild_layout.rebuild_layout(w)
    assert ("mmode.hide", (), {}) in w.log


def test_the_tool_panel_splitter_carries_the_row(_patch) -> None:
    w = FakeWindow()
    _patch.plan.center = SLOT_SPLIT
    rebuild_layout.rebuild_layout(w)
    adds = [e for e in w.log if e[0] == "splitter.addWidget"]
    assert len(adds) == 2
    assert isinstance(adds[0][1][0], FakeColumn)
    assert ("column.show", (), {}) in w.log
    assert adds[1][1] == (w._tool_panel,)
    sizes = [e for e in w.log if e[0] == "splitter.setSizes"]
    assert sizes[0][1] == ([800, 300],)
    assert ("column.set_center", (w._viewer_stack,), {}) in w.log


def test_the_single_view_detaches_viewer2(_patch) -> None:
    w = FakeWindow()
    rebuild_layout.rebuild_layout(w)
    assert ("_detach_viewer2", (), {}) in w.log


def test_multiview_keeps_viewer2(_patch) -> None:
    w = FakeWindow(multiview=True)
    rebuild_layout.rebuild_layout(w)
    assert ("_detach_viewer2", (), {}) not in w.log


def test_the_slots_attach_in_row_order(_patch) -> None:
    w = FakeWindow()
    _patch.plan.left = "left-slot"
    _patch.plan.right = "right-slot"
    rebuild_layout.rebuild_layout(w)
    adds = [e for e in w.log if e[0] == "content.addWidget"]
    assert adds[0][1] == (w._slot_w,)
    assert ("slot.show", (), {}) in w.log
    assert adds[1][2] == {"stretch": 1}
    assert adds[2][1] == (w._slot_w,)


def test_the_bottom_gallery_mounts_above_the_status_bar(_patch) -> None:
    w = FakeWindow()
    _patch.plan.bottom = "BOTTOM"
    rebuild_layout.rebuild_layout(w)
    assert w._bottom_container is not None
    assert ("root.indexOf", (w._status_bar,), {}) in w.log
    assert ("root.insertWidget", (0, w._bottom_container), {}) in w.log
    assert ("status.setVisible", (True,), {}) in w.log
    assert w._gallery in _patch.hbox.added


def test_the_hidden_status_bar_stays_hidden(_patch) -> None:
    w = FakeWindow(status_bar_visible=False)
    rebuild_layout.rebuild_layout(w)
    assert ("status.setVisible", (False,), {}) in w.log


def test_layout_visibility_receives_the_whole_plan(_patch) -> None:
    w = FakeWindow(multiview=True)
    _patch.plan.center = SLOT_SPLIT
    rebuild_layout.rebuild_layout(w)
    calls = [e for e in w.log if e[0] == "_apply_layout_visibility"]
    _, args, kwargs = calls[0]
    assert args == (w._layout_document,)
    assert kwargs["multiview"] is True
    assert kwargs["plan"] is _patch.plan
    assert kwargs["use_splitter"] is True
    assert "left" in kwargs and "right" in kwargs


def test_the_state_is_saved_after_the_rebuild(_patch) -> None:
    w = FakeWindow()
    rebuild_layout.rebuild_layout(w)
    assert ("_apply_tool_panel_frame", ("PREFS",), {}) in w.log
    assert ("_save_layout_state", (), {}) in w.log


def test_multiview_defers_the_splitter_rebalance(_patch) -> None:
    w = FakeWindow(multiview=True)
    rebuild_layout.rebuild_layout(w)
    assert _patch.shots == [(0, w._balance_multiview_splitter)]


def test_single_view_does_not_rebalance(_patch) -> None:
    w = FakeWindow()
    rebuild_layout.rebuild_layout(w)
    assert _patch.shots == []


def test_welcome_mount_short_circuits_workstation_and_saves_unchanged_document(_patch, monkeypatch):
    w = FakeWindow(has_study=False)
    monkeypatch.setattr(rebuild_layout, "mount_welcome_surface", lambda owner: owner is w)
    rebuild_layout.rebuild_layout(w)
    names = [entry[0] for entry in w.log]
    assert "_release_content_layout" in names
    assert "_sync_gallery_mode" not in names
    assert "_save_layout_state" in names
    assert names[-1] == "setUpdatesEnabled"
