"""Unit tests for the transport-only state projection (seam 45).

``presentation.viewer.transport_state.set_transport_state`` updates the
timeline, phase annotation and loop controls without touching measurement or
contour state — multiview panes drive frames through their own loaders.
Pure fakes; the RuntimeError path simulates a widget destroyed mid-teardown.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.viewer.transport_state import set_transport_state

pytestmark = pytest.mark.gui


def _viewer(**kw) -> SimpleNamespace:
    v = SimpleNamespace()
    applied: list[dict] = []
    v.applied = applied
    v.transport = SimpleNamespace(apply_frame_time=lambda **kwargs: applied.append(kwargs))
    annotation: dict = {"totals": [], "currents": [], "captions": []}
    v.annotation = annotation
    v._phase_annotation = SimpleNamespace(
        set_total_frames=lambda total: annotation["totals"].append(total),
        set_current_frame=lambda target: annotation["currents"].append(target),
        update_caption=lambda *, frame: annotation["captions"].append(frame),
    )
    loops: list = []
    v.loops = loops
    if kw.get("with_loop"):
        loop = SimpleNamespace(
            set_total_frames=lambda total: loops.append(("total", total)),
            set_current_frame=lambda target: loops.append(("current", target)),
        )
        v.findChild = lambda _cls: loop
    else:
        v.findChild = lambda _cls: None
    return v


def test_the_transport_receives_the_clamped_frame_window() -> None:
    v = _viewer()
    set_transport_state(v, frame_index=5, total_frames=10, frame_time_ms=40.0, is_playing=True)
    assert v.applied == [{"frame_index": 5, "total_frames": 10, "frame_time_ms": 40.0, "is_playing": True}]
    assert v.annotation["totals"] == [10]
    assert v.annotation["currents"] == [5]
    assert v.annotation["captions"] == [5]


def test_the_caption_targets_the_last_valid_frame() -> None:
    v = _viewer()
    set_transport_state(v, frame_index=99, total_frames=4, frame_time_ms=None, is_playing=False)
    assert v.applied[0]["total_frames"] == 4
    assert v.annotation["currents"] == [3]  # clamped to total - 1
    assert v.annotation["captions"] == [3]


def test_a_negative_total_is_clamped_to_zero() -> None:
    v = _viewer()
    set_transport_state(v, frame_index=-3, total_frames=-5, frame_time_ms=None, is_playing=False)
    assert v.applied[0]["total_frames"] == 0
    assert v.annotation["totals"] == [0]
    assert v.annotation["currents"] == [0]


def test_an_attached_loop_control_is_updated() -> None:
    v = _viewer(with_loop=True)
    set_transport_state(v, frame_index=2, total_frames=8, frame_time_ms=25.0, is_playing=True)
    assert v.loops == [("total", 8), ("current", 2)]


def test_a_missing_loop_control_is_skipped() -> None:
    v = _viewer()
    set_transport_state(v, frame_index=1, total_frames=8, frame_time_ms=25.0, is_playing=False)
    assert v.loops == []
    assert v.annotation["captions"] == [1]


def test_a_runtime_error_from_the_dying_widgets_is_swallowed() -> None:
    v = _viewer()

    def dying(**_kwargs: object) -> None:
        raise RuntimeError("Internal C++ object already deleted")

    v.transport.apply_frame_time = dying
    set_transport_state(v, frame_index=1, total_frames=8, frame_time_ms=None, is_playing=False)
    assert v.annotation["totals"] == []  # nothing after the failure either
