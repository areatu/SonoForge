"""Unit tests for the teaching-anatomy save handler (seam 92).

``presentation.window.prepared_anatomy_io.save_prepared_anatomy``
guards on an annotation with a matching prepared source, asks for a
JSON destination (forcing the ``.json`` suffix, refusing to overwrite
the loaded source), confirms overwrites, writes via ``save_annotation``
and clears the dirty flag on success.  Every rejected path leaves the
dirty flag set.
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
    def __init__(self, *, annotation="ANN", source_matches=True, prepared_source="/loaded.json") -> None:
        self.log: list = []
        self._prepared_anatomy = SimpleNamespace(annotation=annotation)
        self._prepared_source_matches = _recorder(self.log, "_prepared_source_matches", source_matches)
        self._controller = SimpleNamespace(
            state_manager=SimpleNamespace(snapshot="SNAPSHOT"),
        )
        self._prepared_source = Path(prepared_source)
        self._prepared_dirty = True
        self._tool_panel = SimpleNamespace(
            controls=SimpleNamespace(prepared_anatomy=SimpleNamespace(save_button=FakeButton(self.log))),
        )
        self._show_status = _recorder(self.log, "_show_status")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    state: dict = {}

    def fake_get_save(*args, **kwargs):
        state["save_args"] = args
        return state.get("dest", "/tmp/out.json"), None

    warnings: list = []
    questions: list = []
    saved: list = []

    class FakeQMessageBox:
        StandardButton = SimpleNamespace(Yes=0x4000, No=0x10000)
        answer = 0x10000

        @staticmethod
        def warning(parent, title, text):
            warnings.append((title, text))

        @staticmethod
        def question(parent, title, text, *rest):
            questions.append((title, text))
            return FakeQMessageBox.answer

    monkeypatch.setattr(prepared_anatomy_io, "QFileDialog", SimpleNamespace(getSaveFileName=fake_get_save))
    monkeypatch.setattr(prepared_anatomy_io, "QMessageBox", FakeQMessageBox)
    monkeypatch.setattr(prepared_anatomy_io, "tr", lambda key: f"TR[{key}]")
    monkeypatch.setattr(
        prepared_anatomy_io,
        "save_annotation",
        lambda annotation, target: saved.append((annotation, target)),
    )
    return SimpleNamespace(state=state, warnings=warnings, questions=questions, saved=saved, box=FakeQMessageBox)


def test_a_missing_annotation_is_a_no_op(_patch) -> None:
    w = FakeWindow(annotation=None)
    prepared_anatomy_io.save_prepared_anatomy(w)
    assert w.log == []
    assert _patch.saved == []


def test_a_mismatched_prepared_source_is_a_no_op(_patch) -> None:
    w = FakeWindow(source_matches=False)
    prepared_anatomy_io.save_prepared_anatomy(w)
    assert ("_prepared_source_matches", ("SNAPSHOT",), {}) in w.log
    assert _patch.saved == []


def test_a_declined_destination_aborts_the_save(_patch) -> None:
    w = FakeWindow()
    _patch.state["dest"] = ""
    prepared_anatomy_io.save_prepared_anatomy(w)
    assert _patch.saved == []
    assert w._prepared_dirty is True


def test_the_json_suffix_is_appended(_patch) -> None:
    w = FakeWindow()
    _patch.state["dest"] = "/tmp/out"
    prepared_anatomy_io.save_prepared_anatomy(w)
    (_annotation, target) = _patch.saved[0]
    assert target == Path("/tmp/out.json")


def test_a_proper_json_suffix_is_kept(_patch) -> None:
    w = FakeWindow()
    _patch.state["dest"] = "/tmp/out.JSON"
    prepared_anatomy_io.save_prepared_anatomy(w)
    (_annotation, target) = _patch.saved[0]
    assert target == Path("/tmp/out.JSON")


def test_overwriting_the_loaded_source_is_refused(_patch) -> None:
    w = FakeWindow()
    _patch.state["dest"] = "/loaded.json"
    prepared_anatomy_io.save_prepared_anatomy(w)
    assert _patch.warnings == [("TR[teaching_anatomy.title]", "TR[teaching_anatomy.error]")]
    assert _patch.saved == []


def test_an_existing_target_asks_before_overwriting(_patch, monkeypatch) -> None:
    w = FakeWindow()
    _patch.state["dest"] = "/tmp/out.json"
    monkeypatch.setattr(Path, "exists", lambda self: True)
    _patch.box.answer = 0x10000  # No
    prepared_anatomy_io.save_prepared_anatomy(w)
    assert _patch.questions == [("TR[teaching_anatomy.save]", "TR[teaching_anatomy.overwrite]")]
    assert _patch.saved == []


def test_an_accepted_overwrite_saves(_patch, monkeypatch) -> None:
    w = FakeWindow()
    _patch.state["dest"] = "/tmp/out.json"
    monkeypatch.setattr(Path, "exists", lambda self: True)
    _patch.box.answer = 0x4000  # Yes
    prepared_anatomy_io.save_prepared_anatomy(w)
    assert _patch.saved == [("ANN", Path("/tmp/out.json"))]


def test_a_failed_write_reports_and_keeps_the_dirty_flag(_patch, monkeypatch) -> None:
    def boom(annotation, target):
        raise anatomy_module.AnnotationError("disk full")

    monkeypatch.setattr(prepared_anatomy_io, "save_annotation", boom)
    w = FakeWindow()
    prepared_anatomy_io.save_prepared_anatomy(w)
    assert _patch.warnings == [("TR[teaching_anatomy.title]", "TR[teaching_anatomy.save_error]")]
    assert w._prepared_dirty is True


def test_a_successful_save_clears_the_dirty_flag(_patch) -> None:
    w = FakeWindow()
    prepared_anatomy_io.save_prepared_anatomy(w)
    assert w._prepared_dirty is False
    assert ("save_button.setText", ("TR[teaching_anatomy.save]",), {}) in w.log
    assert ("_show_status", ("TR[teaching_anatomy.saved]",), {}) in w.log


def test_the_dialog_is_asked_with_the_json_filter(_patch) -> None:
    w = FakeWindow()
    prepared_anatomy_io.save_prepared_anatomy(w)
    _parent, title, _dir, flt = _patch.state["save_args"]
    assert title == "TR[teaching_anatomy.save]"
    assert flt == "JSON (*.json)"
