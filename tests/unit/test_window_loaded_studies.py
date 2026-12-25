"""Unit tests for applying loaded studies (seam 80).

``presentation.window.loaded_studies`` clears prepared anatomy, resets
the comparison workspace, finishes the tab load, populates the clip
gallery (or the CT/MR stack viewer), resets the overlay caches, rebuilds
a broken multiview layout, autoloads the first instance on a direct
load and enters the ultrasound focus layout.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.window import loaded_studies

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _studies(*, instances=2, studies=1) -> list:
    out = []
    for _ in range(studies):
        out.append(SimpleNamespace(series=[SimpleNamespace(instances=list(range(instances)))]))
    return out


class FakeWindow:
    def __init__(
        self,
        *,
        annotation=None,
        tab_loading_id=None,
        ctmr_active=False,
        multiview_mode=False,
        pane_left=None,
        splitter_index=-1,
        restored=False,
        finish_tab_id="lt-1",
    ) -> None:
        self.log: list = []
        self._prepared_anatomy = SimpleNamespace(annotation=annotation)
        self._clear_prepared_anatomy = _recorder(self.log, "_clear_prepared_anatomy")
        self._tab_coordinator = SimpleNamespace(comparison_origin_tab_id="tab-1")
        self._multiview = SimpleNamespace(reset_session=_recorder(self.log, "reset_session"))
        self._tab_loading_id = tab_loading_id
        self._finish_tab_load = _recorder(self.log, "_finish_tab_load", finish_tab_id)
        self._ctmr = SimpleNamespace(apply=_recorder(self.log, "ctmr_apply"), is_active=ctmr_active)
        self._set_start_page_visible = _recorder(self.log, "_set_start_page_visible")
        self._refresh_tool_buttons = _recorder(self.log, "_refresh_tool_buttons")
        self._instance_overlay_cache = {"sop-1": "TEXT"}
        self._instance_overlay_positions = {"sop-1": (0.1, 0.2)}
        self._study_overlay_positions = {"study-1": (0.1, 0.2)}
        self._current_overlay_study_uid = "study-1"
        self._overlay_sync_instance_uid = "sop-1"
        self._last_overlay_state = "state"
        self._viewer = SimpleNamespace(
            set_results_overlay=_recorder(self.log, "set_results_overlay"),
            results_overlay_controller=SimpleNamespace(reset_hidden=_recorder(self.log, "reset_hidden")),
        )
        self._gallery = SimpleNamespace(
            populate=_recorder(self.log, "gallery_populate"),
            request_visible_previews=_recorder(self.log, "request_visible_previews"),
        )
        self._multiview_mode = multiview_mode
        self._pane_left = pane_left
        self._content_splitter = SimpleNamespace(indexOf=lambda _pane: splitter_index)
        self._rebuild_layout = _recorder(self.log, "_rebuild_layout")
        self._after_tab_loaded = _recorder(self.log, "_after_tab_loaded", restored)
        self._autoload_first_instance = _recorder(self.log, "_autoload_first_instance")
        self._maybe_enter_focus = _recorder(self.log, "_maybe_enter_focus")


def test_prepared_anatomy_is_cleared_when_annotated() -> None:
    w = FakeWindow(annotation="ann")
    loaded_studies.on_loaded_studies(w, _studies())
    assert ("_clear_prepared_anatomy", (), {}) in w.log


def test_a_clean_prepared_anatomy_is_left_alone() -> None:
    w = FakeWindow(annotation=None)
    loaded_studies.on_loaded_studies(w, _studies())
    assert ("_clear_prepared_anatomy", (), {}) not in w.log


def test_the_comparison_workspace_is_replaced() -> None:
    w = FakeWindow()
    loaded_studies.on_loaded_studies(w, _studies())
    assert w._tab_coordinator.comparison_origin_tab_id is None
    assert ("reset_session", (), {}) in w.log


def test_the_gallery_is_populated_with_the_study_list() -> None:
    studies = _studies(instances=3)
    w = FakeWindow()
    loaded_studies.on_loaded_studies(w, studies)
    assert ("gallery_populate", (studies,), {}) in w.log
    assert ("request_visible_previews", (), {}) in w.log
    assert w._has_loaded_study is True
    assert ("_set_start_page_visible", (False,), {}) in w.log


def test_an_empty_load_reveals_the_welcome_page() -> None:
    w = FakeWindow()
    loaded_studies.on_loaded_studies(w, [])
    assert w._has_loaded_study is False
    assert ("_set_start_page_visible", (True,), {}) in w.log
    assert ("_autoload_first_instance", (), {}) not in w.log
    assert ("_maybe_enter_focus", (), {}) not in w.log


def test_the_ctmr_stack_viewer_supersedes_the_gallery() -> None:
    studies = _studies()
    w = FakeWindow(ctmr_active=True)
    loaded_studies.on_loaded_studies(w, studies)
    assert ("ctmr_apply", (studies,), {}) in w.log
    assert ("gallery_populate", (), {}) not in w.log
    assert ("_autoload_first_instance", (), {}) not in w.log
    assert ("_maybe_enter_focus", (), {}) not in w.log
    assert ("_refresh_tool_buttons", (), {}) in w.log


def test_the_overlay_caches_reset_on_every_load() -> None:
    w = FakeWindow(ctmr_active=True)
    loaded_studies.on_loaded_studies(w, _studies())
    assert w._instance_overlay_cache == {}
    assert w._instance_overlay_positions == {}
    assert w._study_overlay_positions == {}
    assert w._current_overlay_study_uid is None
    assert w._overlay_sync_instance_uid is None
    assert w._last_overlay_state is None
    assert ("reset_hidden", (), {}) in w.log, "a new study shows the box again"
    assert ("set_results_overlay", ("",), {}) in w.log


def test_a_tab_managed_load_skips_the_autoload() -> None:
    w = FakeWindow(tab_loading_id="tab-9")
    loaded_studies.on_loaded_studies(w, _studies())
    assert [e for e in w.log if e[0] == "_finish_tab_load"] != []
    assert ("_autoload_first_instance", (), {}) not in w.log
    assert [e for e in w.log if e[0] == "_maybe_enter_focus"] != []


def test_a_direct_load_autoloads_the_first_instance() -> None:
    studies = _studies()
    w = FakeWindow(restored=False)
    loaded_studies.on_loaded_studies(w, studies)
    assert ("_autoload_first_instance", (studies,), {}) in w.log
    assert ("_maybe_enter_focus", (studies,), {}) in w.log


def test_a_restored_tab_skips_the_autoload() -> None:
    w = FakeWindow(restored=True)
    loaded_studies.on_loaded_studies(w, _studies())
    assert ("_autoload_first_instance", (), {}) not in w.log
    assert [e for e in w.log if e[0] == "_maybe_enter_focus"] != []


def test_a_broken_multiview_layout_is_rebuilt() -> None:
    w = FakeWindow(multiview_mode=True, pane_left=None)
    loaded_studies.on_loaded_studies(w, _studies())
    assert ("_rebuild_layout", (), {}) in w.log


def test_attached_panes_keep_the_layout() -> None:
    w = FakeWindow(multiview_mode=True, pane_left=object(), splitter_index=0)
    loaded_studies.on_loaded_studies(w, _studies())
    assert ("_rebuild_layout", (), {}) not in w.log
