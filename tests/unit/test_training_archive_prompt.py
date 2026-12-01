"""Training-only opt-out: actual saved samples, no modal clinical confirmation."""

from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from echo_personal_tool.presentation.training_archive_prompt import (
    TrainingArchivePrompt,
    install_training_archive_prompt,
)
from tests.unit.test_training_archive import setup_archive as setup_archive

pytestmark = pytest.mark.gui


@pytest.fixture
def prompt(qtbot, setup_archive):
    archive, capture, context, image, contour, _ = setup_archive
    viewer = QWidget()
    viewer.resize(800, 600)
    qtbot.addWidget(viewer)
    result = TrainingArchivePrompt(viewer, capture)
    viewer.show()
    capture.observe([contour], image, 2, context)
    capture.confirm(context.instance_key, 2)
    return result, archive, capture, viewer


def test_prompt_shows_and_no_excludes_training_only(prompt, qtbot):
    overlay, archive, _, viewer = prompt
    assert overlay.isVisibleTo(viewer)
    assert overlay.caption.text() == "Сохранить контур для обучения"
    assert len(archive.records()) == 1  # saved before the answer
    qtbot.mouseClick(overlay.no, Qt.MouseButton.LeftButton)
    assert not overlay.isVisible() and archive.records() == []


@pytest.mark.parametrize("answer", ["yes", "timeout"])
def test_yes_and_timeout_keep_saved_contour(prompt, qtbot, answer):
    overlay, archive, _, _ = prompt
    if answer == "yes":
        qtbot.mouseClick(overlay.yes, Qt.MouseButton.LeftButton)
    else:
        overlay.timer.start(1)
        qtbot.waitUntil(lambda: not overlay.isVisible())
    assert len(archive.records()) == 1
    assert not overlay.isVisible()


def test_disabled_collection_has_no_overlay(qtbot, monkeypatch):
    window = QWidget()
    qtbot.addWidget(window)
    window._controller = object()
    window._viewer = QWidget(window)
    monkeypatch.setattr(
        "echo_personal_tool.application.composition.services_of", lambda _: SimpleNamespace(training_archive=None)
    )
    install_training_archive_prompt(window)
    assert window.findChild(TrainingArchivePrompt) is None


def test_paused_capture_does_not_offer_contours(prompt):
    overlay, _, capture, _ = prompt
    decision = overlay.current
    overlay.accept()
    capture.set_paused(True)
    overlay.offer(decision)
    assert not overlay.isVisible()


# ── opt-in fan-out: Auto-view + Gold (default off, explicit click only) ──


class _FanoutController:
    def __init__(self) -> None:
        self.gold_calls: list[tuple[str, int, str]] = []
        self.messages: list[str] = []
        self.status_message = SimpleNamespace(emit=self.messages.append)

    def _resolve_study_uid(self, instance=None) -> str:
        return "study-1"

    def save_gold_annotation(self, *, phase: str, frame_index: int, chamber: str = "LV") -> None:
        self.gold_calls.append((phase, frame_index, chamber))


@pytest.fixture
def fanout(qtbot, setup_archive, tmp_path, monkeypatch):
    from echo_personal_tool.application import training_archive_runtime as runtime
    from echo_personal_tool.domain.models.metadata import InstanceMetadata
    from echo_personal_tool.domain.models.viewer_state import ViewerState

    monkeypatch.setattr(
        "echo_personal_tool.presentation.training_archive_prompt.gold_export_status", lambda: (True, "")
    )
    monkeypatch.setenv("SONOFORGE_AUTO_VIEW_DIR", str(tmp_path / "local" / "view-recognition"))
    archive, capture, context, image, contour, _ = setup_archive
    controller = _FanoutController()
    instance = InstanceMetadata(
        sop_instance_uid=context.instance_key,
        series_uid=context.series_key,
        modality="US",
        number_of_frames=4,
        pixel_spacing=(0.4, 0.3),
        frame_time_ms=20.0,
        series_description="",
        path=tmp_path / "studies" / "clip.dcm",
    )
    state = ViewerState(instance, 2, 4, 20.0, False, contours=(contour,))
    runtime.bind_archive(controller, capture, lambda: state)
    viewer = QWidget()
    viewer.resize(800, 600)
    qtbot.addWidget(viewer)
    overlay = TrainingArchivePrompt(viewer, capture, controller)
    viewer.show()
    capture.observe([contour], image, 2, context)
    runtime.confirm_archive(controller)
    yield overlay, archive, controller, tmp_path / "local" / "view-recognition" / "manifest.json"
    runtime.bind_archive(controller, None, lambda: state)


def test_extras_are_unchecked_by_default_and_reflect_gates(fanout):
    overlay, *_ = fanout
    assert overlay.material is not None
    assert not overlay.auto_view.isChecked() and not overlay.gold.isChecked()
    assert overlay.auto_view.isEnabled() and "A4C" in overlay.auto_view.text()
    assert overlay.gold.isEnabled()


def test_gold_box_explains_why_it_is_disabled(fanout, monkeypatch):
    overlay, *_ = fanout
    monkeypatch.setattr(
        "echo_personal_tool.presentation.training_archive_prompt.gold_export_status",
        lambda: (False, "ml.save_gold_disabled_path"),
    )
    overlay.refresh_extras()
    assert not overlay.gold.isEnabled()
    assert overlay.gold.toolTip() == "Папка Gold-датасета не задана или не существует"


def test_touching_an_extra_stops_auto_yes(fanout):
    overlay, *_ = fanout
    assert overlay.timer.isActive()
    overlay.auto_view.setChecked(True)
    assert not overlay.timer.isActive()


def test_yes_with_both_extras_writes_auto_view_and_gold(fanout, qtbot):
    overlay, archive, controller, manifest = fanout
    overlay.auto_view.setChecked(True)
    overlay.gold.setChecked(True)
    qtbot.mouseClick(overlay.yes, Qt.MouseButton.LeftButton)
    assert len(archive.records()) == 1
    assert manifest.is_file()
    from echo_personal_tool.infrastructure.view_recognition_dataset import load_manifest

    sample = load_manifest(manifest).samples[0]
    assert sample.view == "A4C" and sample.metadata is not None and sample.metadata.view_source == "manual"
    assert controller.gold_calls == [("ED", 2, "LV")]
    assert not overlay.isVisible()


def test_timeout_never_writes_extras(fanout, qtbot):
    overlay, archive, controller, manifest = fanout
    overlay.timer.start(1)
    qtbot.waitUntil(lambda: not overlay.isVisible())
    assert len(archive.records()) == 1
    assert not manifest.exists() and controller.gold_calls == []


def test_no_excludes_archive_but_still_honours_checked_gold(fanout, qtbot):
    overlay, archive, controller, manifest = fanout
    overlay.gold.setChecked(True)
    qtbot.mouseClick(overlay.no, Qt.MouseButton.LeftButton)
    assert archive.records() == []
    assert controller.gold_calls == [("ED", 2, "LV")]
    assert not manifest.exists()


def test_prompt_without_controller_hides_extras(prompt):
    overlay, *_ = prompt
    assert overlay.material is None
    assert not overlay.auto_view.isVisibleTo(overlay) and not overlay.gold.isVisibleTo(overlay)
