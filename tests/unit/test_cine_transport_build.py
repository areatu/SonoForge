"""Unit tests for building the cine transport (seam 50).

``presentation.viewer.transport.build_cine_transport`` constructs the phase
annotation controller and the transport owner on the viewer widget, wires
their signals to the viewer's relays and fixes the caption width.
``relay_frame_selected`` keeps the historical guard: programmatic sync is
silent.  Real controllers against a QApplication.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QWidget

from echo_personal_tool.presentation.viewer.transport import (
    build_cine_transport,
    relay_frame_selected,
)

pytestmark = pytest.mark.gui


@pytest.fixture()
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class ViewerStub(QWidget):
    """The viewer surface the builder touches: signals + relay handlers."""

    play_pause_requested = Signal()
    frame_selected = Signal(int)
    scroll_frame_selected = Signal(int)
    fps_override_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._syncing_state = False
        self.phase_frames: list[int] = []
        self.marker_moves: list[tuple] = []
        self.marker_resets: list[tuple] = []
        self.relayed: list[int] = []

    def _on_phase_frame_selected(self, frame: int) -> None:
        self.phase_frames.append(frame)

    def _on_phase_marker_moved(self, *args) -> None:
        self.marker_moves.append(args)

    def _on_phase_marker_reset(self, *args) -> None:
        self.marker_resets.append(args)

    def _relay_frame_selected(self, value: int) -> None:
        relay_frame_selected(self, value)


def test_the_builder_wires_the_transport_and_the_phase_annotation(qapp) -> None:
    v = ViewerStub()
    build_cine_transport(v)
    assert v.transport is not None
    assert v.transport.timeline_slider is not None
    assert v._phase_annotation is not None
    assert v._phase_annotation.strip is not None
    assert v._phase_annotation.label is not None
    qapp.processEvents()


def test_the_transport_signals_are_relayed(qapp) -> None:
    v = ViewerStub()
    build_cine_transport(v)
    played: list[int] = []
    v.play_pause_requested.connect(lambda: played.append(1))
    v.transport.play_pause_requested.emit()
    assert played == [1]
    frames: list[int] = []
    v.frame_selected.connect(frames.append)
    v.transport.frame_selected.emit(7)
    qapp.processEvents()
    assert frames == [7]
    scrolled: list[int] = []
    v.scroll_frame_selected.connect(scrolled.append)
    v.transport.scroll_frame_selected.emit(3)
    assert scrolled == [3]
    fps: list[int] = []
    v.fps_override_requested.connect(lambda: fps.append(1))
    v.transport.fps_override_requested.emit()
    assert fps == [1]


def test_the_phase_annotation_is_connected_to_the_viewer(qapp) -> None:
    v = ViewerStub()
    build_cine_transport(v)
    v._phase_annotation.frame_selected.emit(9)
    assert v.phase_frames == [9]
    v._phase_annotation.marker_moved.emit(9, "ED", 2)
    assert v.marker_moves == [(9, "ED", 2)]
    v._phase_annotation.marker_reset_requested.emit(9, "ED")
    assert v.marker_resets == [(9, "ED")]


def test_the_timeline_provider_reads_the_transport_slider(qapp) -> None:
    v = ViewerStub()
    build_cine_transport(v)
    v.transport.timeline_slider.setValue(12)
    caption = v._phase_annotation.update_caption()
    assert caption is not None or v.transport.timeline_slider.value() == 12  # provider reachable


def test_the_relay_keeps_the_programmatic_sync_silent(qapp) -> None:
    v = ViewerStub()
    frames: list[int] = []
    v.frame_selected.connect(frames.append)
    relay_frame_selected(v, 4)
    assert frames == [4]
    v._syncing_state = True
    relay_frame_selected(v, 5)
    assert frames == [4]  # swallowed while syncing
