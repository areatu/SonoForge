"""Unit tests for the teaching-anatomy load handler (seam 93).

``presentation.window.prepared_anatomy_io.load_prepared_anatomy``
confirms the discard of dirty prepared state, guards on a displayed
frame that still matches the clip, loads the annotation from the chosen
JSON file, binds it to the clip source at the viewer's frame shape and
installs it (draw cancelled, dirty flag cleared, panel set).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import echo_personal_tool.application.prepared_anatomy as anatomy_module
from echo_personal_tool.presentation.window import prepared_anatomy_io

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeButton:
    def __init__(self, log: list) -> None:
        self.setText = _recorder(log, "save_button.setText")


class FakeWindow:
    def __init__(
        self,
        *,
        confirm=True,
        instance_path="/clip.dcm",
        frame_shape=(200, 300),
        displayed_source="/clip.dcm",
        displayed_index=4,
        current_index=4,
    ) -> None:
        self.log: list = []
        self._confirm_prepared_discard = _recorder(self.log, "_confirm_prepared_discard", confirm)
        self._controller = SimpleNamespace(
            state_manager=SimpleNamespace(
                snapshot=SimpleNamespace(
                    instance=None if instance_path is None else SimpleNamespace(path=instance_path),
                    current_frame_index=current_index,
                )
            )
        )
        self._viewer = SimpleNamespace(frame_shape=frame_shape)
        self._displayed_frame_source = Path(displayed_source).resolve()
        self._displayed_frame_index = displayed_index
        self._prepared_draw = SimpleNamespace(cancel=_recorder(self.log, "prepared_cancel"))
        self._prepared_source = None
        self._prepared_stat = None
        self._prepared_anatomy = SimpleNamespace(annotation=None)
        self._prepared_display_index = None
        self._prepared_dirty = True
        self._tool_panel = SimpleNamespace(
            controls=SimpleNamespace(
                prepared_anatomy=SimpleNamespace(
                    save_button=FakeButton(self.log),
                    set_annotation=_recorder(self.log, "set_annotation"),
                ),
            ),
        )
        self._update_prepared_anatomy_style = _recorder(self.log, "_update_prepared_anatomy_style")
        self._show_status = _recorder(self.log, "_show_status")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    state: dict = {}

    def fake_get_open(*args, **kwargs):
        state["open_args"] = args
        return state.get("path", "/tmp/ann.json"), None

    warnings: list = []
    logged: list = []

    class FakeQMessageBox:
        @staticmethod
        def warning(parent, title, text):
            warnings.append((title, text))

    monkeypatch.setattr(prepared_anatomy_io, "QFileDialog", SimpleNamespace(getOpenFileName=fake_get_open))
    monkeypatch.setattr(prepared_anatomy_io, "QMessageBox", FakeQMessageBox)
    monkeypatch.setattr(prepared_anatomy_io, "tr", lambda key: f"TR[{key}]")
    monkeypatch.setattr(prepared_anatomy_io.logger, "warning", lambda *a, **kw: logged.append(a))
    monkeypatch.setattr(
        prepared_anatomy_io,
        "load_annotation",
        lambda path: state.get("annotation", "ANN"),
    )
    monkeypatch.setattr(
        prepared_anatomy_io,
        "bind_to_source",
        lambda annotation, source, shape: {"annotation": annotation, "source": source, "shape": shape},
    )
    return SimpleNamespace(state=state, warnings=warnings, logged=logged)


def test_a_declined_discard_is_a_no_op(_patch) -> None:
    w = FakeWindow(confirm=False)
    prepared_anatomy_io.load_prepared_anatomy(w)
    assert [e for e in w.log if e[0] != "_confirm_prepared_discard"] == []


def test_a_missing_instance_or_frame_shape_is_reported(_patch) -> None:
    w = FakeWindow(instance_path=None)
    prepared_anatomy_io.load_prepared_anatomy(w)
    assert _patch.warnings == [("TR[teaching_anatomy.title]", "TR[teaching_anatomy.error]")]

    w2 = FakeWindow(frame_shape=None)
    prepared_anatomy_io.load_prepared_anatomy(w2)
    assert len(_patch.warnings) == 2


def test_a_stale_displayed_frame_is_reported(_patch) -> None:
    w = FakeWindow(displayed_index=3, current_index=4)
    prepared_anatomy_io.load_prepared_anatomy(w)
    assert _patch.warnings == [("TR[teaching_anatomy.title]", "TR[teaching_anatomy.error]")]
    assert "open_args" not in _patch.state


def test_a_declined_file_dialog_aborts_the_load(_patch) -> None:
    w = FakeWindow()
    _patch.state["path"] = ""
    prepared_anatomy_io.load_prepared_anatomy(w)
    assert w._prepared_source is None
    assert w._prepared_dirty is True


def test_the_dialog_is_asked_with_the_json_filter(_patch) -> None:
    w = FakeWindow()
    prepared_anatomy_io.load_prepared_anatomy(w)
    _parent, title, _dir, flt = _patch.state["open_args"]
    assert title == "TR[teaching_anatomy.load]"
    assert flt == "JSON (*.json)"


def test_a_rejected_annotation_is_reported(_patch, monkeypatch) -> None:
    def bad_load(path):
        raise anatomy_module.AnnotationError("bad file")

    monkeypatch.setattr(prepared_anatomy_io, "load_annotation", bad_load)
    w = FakeWindow()
    prepared_anatomy_io.load_prepared_anatomy(w)
    assert _patch.warnings == [("TR[teaching_anatomy.title]", "TR[teaching_anatomy.error]")]
    assert _patch.logged
    assert w._prepared_anatomy.annotation is None


def test_the_annotation_binds_to_the_clip_source(_patch) -> None:
    w = FakeWindow()
    prepared_anatomy_io.load_prepared_anatomy(w)
    identity = w._prepared_stat
    assert identity["source"] == Path("/clip.dcm").resolve()
    assert identity["shape"] == (200, 300)
    assert identity["annotation"] == "ANN"
    assert w._prepared_source == Path("/clip.dcm").resolve()
    assert w._prepared_anatomy.annotation == "ANN"
    assert w._prepared_display_index == 4
    assert w._prepared_dirty is False


def test_the_loaded_annotation_installs_into_the_ui(_patch) -> None:
    w = FakeWindow()
    prepared_anatomy_io.load_prepared_anatomy(w)
    assert ("prepared_cancel", (), {}) in w.log
    assert ("set_annotation", ("ANN",), {}) in w.log
    assert ("_update_prepared_anatomy_style", (), {}) in w.log
    assert ("save_button.setText", ("TR[teaching_anatomy.save]",), {}) in w.log
    assert ("_show_status", ("TR[teaching_anatomy.loaded]",), {}) in w.log
