"""Unit tests for the M-mode caliper line completion (seam 95).

``presentation.window.mmode_line`` recalculates the M-mode trace from
cached frames (masked), derives the depth axis from the completed
M-mode calibration or from the frame's effective pixel spacing
(Euclidean scan-line distance), applies the time calibration from the
clip's frame time and reports the placed line.  Non-tuple endpoints or
a missing widget leave the window untouched.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.window import mmode_line

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _instance(frame_time_ms=40.0):
    return SimpleNamespace(frame_time_ms=frame_time_ms)


class FakeWindow:
    def __init__(
        self,
        *,
        has_widget=True,
        cached_frames=("F1",),
        mmode_cal=None,
        effective_spacing=(0.4, 0.6),
        instance=None,
    ) -> None:
        self.log: list = []
        self._controller = SimpleNamespace(
            frame_access=SimpleNamespace(frames=_recorder(self.log, "frames", cached_frames)),
            state_manager=SimpleNamespace(
                snapshot=SimpleNamespace(instance=instance, effective_pixel_spacing=effective_spacing)
            ),
        )
        self._mmode_widget = (
            None
            if not has_widget
            else SimpleNamespace(
                recalculate_from_frames=_recorder(self.log, "recalculate"),
                _num_samples=100,
                set_depth_range_mm=_recorder(self.log, "set_depth_range_mm"),
                set_time_calibration_ms_per_pixel=_recorder(self.log, "set_time_calibration"),
            )
        )
        self._viewer = SimpleNamespace(
            mask_phi="PHI",
            mmode=SimpleNamespace(calibration_state=mmode_cal),
        )
        self._show_status = _recorder(self.log, "_show_status")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(mmode_line, "tr", lambda key: f"TR[{key}]")
    return None


def test_non_tuple_endpoints_are_ignored() -> None:
    w = FakeWindow()
    mmode_line.on_mmode_line_completed(w, 1, 2)
    assert w.log == []
    mmode_line.on_mmode_line_completed(w, (0, 0), "x")
    assert w.log == []


def test_a_missing_widget_is_ignored() -> None:
    w = FakeWindow(has_widget=False)
    mmode_line.on_mmode_line_completed(w, (0, 0), (10, 10))
    assert w.log == []


def test_cached_frames_recalculate_the_trace_masked() -> None:
    w = FakeWindow()
    mmode_line.on_mmode_line_completed(w, (1, 2), (3, 4))
    assert ("frames", (), {}) in w.log
    assert ("recalculate", (("F1",), (1, 2), (3, 4)), {"mask": "PHI"}) in w.log


def test_an_empty_frame_cache_skips_the_recalculation() -> None:
    w = FakeWindow(cached_frames=())
    mmode_line.on_mmode_line_completed(w, (1, 2), (3, 4))
    assert ("recalculate", (), {}) not in w.log


def test_a_complete_mmode_calibration_owns_the_depth_axis() -> None:
    cal = SimpleNamespace(is_complete=lambda: True, vertical_mm_per_pixel=0.25)
    w = FakeWindow(mmode_cal=cal)
    mmode_line.on_mmode_line_completed(w, (0, 0), (0, 40))
    assert ("set_depth_range_mm", (25.0,), {}) in w.log


def test_the_fallback_uses_the_effective_pixel_spacing() -> None:
    w = FakeWindow(mmode_cal=None)
    mmode_line.on_mmode_line_completed(w, (0, 0), (3, 4))
    # dx = 3 * 0.6 (col spacing), dy = 4 * 0.4 (row spacing)
    expected = ((3 * 0.6) ** 2 + (4 * 0.4) ** 2) ** 0.5
    assert ("set_depth_range_mm", (expected,), {}) in w.log


def test_a_zero_depth_does_not_touch_the_range() -> None:
    w = FakeWindow(mmode_cal=SimpleNamespace(is_complete=lambda: True, vertical_mm_per_pixel=0.0))
    mmode_line.on_mmode_line_completed(w, (5, 5), (5, 5))
    assert ("set_depth_range_mm", (), {}) not in w.log


def test_the_time_calibration_comes_from_the_clip_frame_time() -> None:
    w = FakeWindow(instance=_instance(frame_time_ms=25.0))
    mmode_line.on_mmode_line_completed(w, (0, 0), (1, 1))
    assert ("set_time_calibration", (25.0,), {}) in w.log


def test_a_frameless_or_untimed_clip_skips_the_time_calibration() -> None:
    w = FakeWindow(instance=None)
    mmode_line.on_mmode_line_completed(w, (0, 0), (1, 1))
    assert ("set_time_calibration", (), {}) not in w.log

    w2 = FakeWindow(instance=_instance(frame_time_ms=None))
    mmode_line.on_mmode_line_completed(w2, (0, 0), (1, 1))
    assert ("set_time_calibration", (), {}) not in w2.log


def test_the_placed_line_is_reported() -> None:
    w = FakeWindow()
    mmode_line.on_mmode_line_completed(w, (0, 0), (1, 1))
    assert ("_show_status", ("TR[status.mmode_line_placed]",), {}) in w.log
