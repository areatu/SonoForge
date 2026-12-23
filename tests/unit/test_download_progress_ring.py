"""The status-bar ring that stands in for a hidden server download window."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor

from echo_personal_tool.application.download_batch import DownloadBatch
from echo_personal_tool.application.localization import tr
from echo_personal_tool.infrastructure.server_settings import ServerSettings
from echo_personal_tool.presentation.dark_theme import get_theme_tokens
from echo_personal_tool.presentation.download_progress_ring import DownloadProgressRing
from echo_personal_tool.presentation.orthanc_study_dialog import OrthancStudyDialog
from echo_personal_tool.presentation.start_page import StartPage

pytestmark = pytest.mark.gui


def _batch(studies: int = 2) -> DownloadBatch:
    batch = DownloadBatch()
    batch.start([(f"study-{index}", ["s"]) for index in range(studies)])
    return batch


def test_the_ring_shows_only_a_running_background_batch(qtbot) -> None:
    ring = DownloadProgressRing()
    qtbot.addWidget(ring)
    batch = _batch()

    ring.show_batch(batch.snapshot())
    assert not ring.isVisible()  # the dialog itself is on screen

    batch.request_background()
    ring.show_batch(batch.snapshot())
    assert ring.isVisible()

    batch.finish()
    ring.show_batch(batch.snapshot())
    assert not ring.isVisible()

    batch.start([("next", ["s"])])
    ring.show_batch(batch.snapshot())
    assert ring.isVisible()
    ring.show_batch(None)
    assert not ring.isVisible()


def test_the_ring_names_the_percent_and_the_study(qtbot) -> None:
    ring = DownloadProgressRing()
    qtbot.addWidget(ring)
    batch = _batch()
    batch.request_background()
    batch.record_completed()
    batch.record_progress(1, 2)

    ring.show_batch(batch.snapshot())

    expected = tr("orthanc.background_progress", percent=75, current=2, total=2)
    assert ring.value() == 75
    assert ring.toolTip() == ring.accessibleName() == expected

    batch.record_completed()  # the last study is saved, the dialog is not closed yet
    ring.show_batch(batch.snapshot())
    assert ring.toolTip() == tr("orthanc.background_progress", percent=100, current=2, total=2)


@pytest.mark.parametrize(("percent", "right", "left"), [(0, False, False), (50, True, False), (100, True, True)])
def test_the_arc_grows_clockwise_from_the_top(qtbot, percent: int, right: bool, left: bool) -> None:
    ring = DownloadProgressRing()
    qtbot.addWidget(ring)
    ring.setValue(percent)
    image = ring.grab().toImage()
    middle, accent = image.height() // 2, QColor(get_theme_tokens()["accent"])

    assert (image.pixelColor(image.width() - 2, middle) == accent) is right
    assert (image.pixelColor(1, middle) == accent) is left


def test_a_hidden_download_reports_to_the_main_window_status_bar(make_main_window, monkeypatch) -> None:
    monkeypatch.setattr(
        "echo_personal_tool.presentation.download_coordinator.load_server_settings",
        lambda: ServerSettings(use_mock=True),
    )
    window = make_main_window()
    window.show()
    ring = window.statusBar().findChild(DownloadProgressRing)
    assert ring is not None and not ring.isVisible()

    window.findChild(StartPage).load_from_server_requested.emit()
    dialog = window.findChild(OrthancStudyDialog)
    batch = dialog.download_batch
    batch.start([("study-1", ["s"]), ("study-2", ["s"])])
    batch.request_background()
    batch.record_progress(1, 2)
    assert ring.isVisible() and ring.value() == 25

    batch.finish()
    assert not ring.isVisible()

    batch.start([("study-3", ["s"])])
    assert ring.isVisible()
    dialog.done(0)  # the window is gone for good, whatever its batch says
    assert not ring.isVisible()
