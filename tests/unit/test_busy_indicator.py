"""Waiting feedback follows work and visibility, not a fake progress clock."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QDialog, QLabel, QWidget

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.state_manager import StateManager
from echo_personal_tool.presentation import busy_indicator
from echo_personal_tool.presentation.busy_indicator import BusyOverlay, BusySpinner, preparing_dialog
from echo_personal_tool.presentation.decode_busy_feedback import install_decode_busy_feedback
from echo_personal_tool.presentation.study_loading_overlay import StudyLoadingOverlay
from echo_personal_tool.presentation.tab_bar import EmptyTabPlaceholder

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def motion_preferences(monkeypatch):
    monkeypatch.setattr(busy_indicator, "load_user_preferences", lambda: SimpleNamespace(reduce_motion=False))


def _owner(qtbot) -> QWidget:
    owner = QWidget()
    qtbot.addWidget(owner)
    owner.resize(640, 400)
    owner.show()
    return owner


def test_spinner_animates_only_while_visible(qtbot) -> None:
    owner = _owner(qtbot)
    spinner = BusySpinner(owner)
    assert not spinner.is_animating
    spinner.show()
    assert spinner.is_animating
    # Rendering the animated arc works at high-DPI-friendly logical dimensions.
    assert not spinner.grab().isNull()
    owner.hide()
    assert not spinner.is_animating
    owner.show()
    assert spinner.is_animating
    spinner.hide()
    assert not spinner.is_animating


def test_reduce_motion_keeps_static_ring_and_readable_status(qtbot, monkeypatch) -> None:
    monkeypatch.setattr(busy_indicator, "load_user_preferences", lambda: SimpleNamespace(reduce_motion=True))
    owner = _owner(qtbot)
    overlay = BusyOverlay(owner, delay_ms=0)
    overlay.start(tr("busy.decoding"))
    spinner = overlay.findChild(BusySpinner)
    assert spinner is not None and not spinner.is_animating
    assert overlay.isVisible() and overlay.accessibleName() == tr("busy.decoding")
    assert not spinner.grab().isNull()


def test_fast_operation_never_reveals_overlay(qtbot) -> None:
    owner = _owner(qtbot)
    overlay = BusyOverlay(owner, delay_ms=40)
    overlay.start("working")
    overlay.stop()
    qtbot.wait(80)
    assert not overlay.isVisible()
    spinner = overlay.findChild(BusySpinner)
    assert spinner is not None and not spinner.is_animating


def test_slow_operation_reveals_resizes_and_stops(qtbot) -> None:
    owner = _owner(qtbot)
    overlay = BusyOverlay(owner, delay_ms=20)
    overlay.start("working")
    overlay.start("updated")
    qtbot.waitUntil(overlay.isVisible)
    assert overlay.geometry() == owner.rect()
    owner.resize(700, 450)
    assert overlay.geometry() == owner.rect()
    message = overlay.findChild(QLabel, "busyMessage")
    assert message is not None and message.text() == "updated"
    overlay.stop()
    assert not overlay.isVisible()


def test_owner_hide_cancels_delayed_reveal(qtbot) -> None:
    owner = _owner(qtbot)
    overlay = BusyOverlay(owner, delay_ms=30)
    overlay.start("working")
    owner.hide()
    owner.show()
    qtbot.wait(60)
    assert not overlay.isVisible()


def test_dialog_preparation_is_removed_before_modal_loop(qtbot) -> None:
    owner = _owner(qtbot)
    with preparing_dialog(owner):
        overlay = owner.findChild(BusyOverlay)
        assert overlay is not None and overlay.isVisible()
        dialog = QDialog(owner)
        qtbot.addWidget(dialog)
    assert not overlay.isVisible()
    dialog.show()
    assert dialog.isEnabled() and dialog.isVisible()


def test_dialog_preparation_exception_cleans_up_and_propagates(qtbot) -> None:
    owner = _owner(qtbot)
    with pytest.raises(ValueError, match="construction"):
        with preparing_dialog(owner):
            raise ValueError("construction")
    assert all(not it.isVisible() for it in owner.findChildren(BusyOverlay))
    assert owner.isEnabled()


def test_dialog_preparation_without_parent_needs_no_overlay(qtbot) -> None:
    with preparing_dialog(None):
        dialog = QDialog()
        qtbot.addWidget(dialog)
    assert dialog.findChildren(BusyOverlay) == []


class DecodeSignals(QObject):
    decode_started = Signal()
    decode_finished = Signal()
    frame_load_failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.state_manager = StateManager()


@pytest.mark.parametrize("completion", ["first_frame", "error", "reset"])
def test_decode_lifecycle_stops_feedback_on_every_exit(qtbot, completion: str) -> None:
    owner = _owner(qtbot)
    controller = DecodeSignals()
    overlay = install_decode_busy_feedback(controller, owner)
    controller.state_manager.set_decode_in_progress(True)
    controller.decode_started.emit()
    qtbot.waitUntil(overlay.isVisible)
    assert overlay.accessibleName() == tr("busy.decoding")
    if completion == "first_frame":
        controller.decode_finished.emit()
    elif completion == "error":
        controller.frame_load_failed.emit("source")
    else:
        controller.state_manager.clear_instance()
    assert not overlay.isVisible()


def test_fast_decode_and_playback_do_not_flash(qtbot) -> None:
    owner = _owner(qtbot)
    controller = DecodeSignals()
    overlay = install_decode_busy_feedback(controller, owner)
    controller.decode_started.emit()
    controller.decode_finished.emit()
    controller.state_manager.set_playing(True)
    qtbot.wait(220)
    assert not overlay.isVisible()


def test_study_loading_and_empty_loading_page_have_spinner(qtbot) -> None:
    owner = _owner(qtbot)
    overlay = StudyLoadingOverlay(owner)
    overlay.start("loading study")
    spinner = overlay.findChild(BusySpinner)
    assert overlay.text() == "loading study"
    assert spinner is not None and spinner.is_animating
    overlay.stop()
    assert not spinner.is_animating
    page = EmptyTabPlaceholder(owner)
    page.show_message("loading", "")
    page.show()
    assert page.findChild(BusySpinner).is_animating


@pytest.mark.parametrize("media_format", ["dicom", "mp4"])
def test_real_controller_announces_decode_until_first_frame(qtbot, tmp_path, media_format: str) -> None:
    from PySide6.QtCore import QThreadPool

    from echo_personal_tool.application.app_controller import AppController
    from echo_personal_tool.domain.models.metadata import InstanceMetadata
    from tests.fixtures.generate_synthetic_dicom import write_synthetic_multiframe_dicom
    from tests.fixtures.generate_synthetic_media import write_synthetic_mp4

    path = tmp_path / ("clip.dcm" if media_format == "dicom" else "clip.mp4")
    if media_format == "dicom":
        write_synthetic_multiframe_dicom(path, frame_count=4, rows=16, cols=16)
    else:
        write_synthetic_mp4(path, frame_count=4, width=20, height=16)
    pool = QThreadPool()
    controller = AppController(thread_pool=pool)
    events: list[tuple[str, bool]] = []
    controller.decode_started.connect(
        lambda: events.append(("started", controller.state_manager.snapshot.decode_in_progress))
    )
    controller.decode_finished.connect(
        lambda: events.append(("finished", controller.state_manager.snapshot.decode_in_progress))
    )
    failures: list[str] = []
    controller.frame_load_failed.connect(failures.append)
    instance = InstanceMetadata(
        sop_instance_uid="1.2.3.4",
        series_uid="1.2.3",
        modality="US",
        series_description="synthetic",
        number_of_frames=4,
        pixel_spacing=(0.1, 0.1),
        frame_time_ms=33.3,
        path=path,
        media_format=media_format,
    )
    try:
        controller.load_instance(instance)
        assert events[0] == ("started", True)
        qtbot.waitUntil(lambda: len(events) == 2 or bool(failures), timeout=10000)
        assert failures == []
        assert events == [("started", True), ("finished", False)]
    finally:
        pool.waitForDone(10000)
        controller.measurement_persistence.close()
