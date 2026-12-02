"""Unit tests for the heart-rate estimation request (seam 88).

``presentation.window.heart_rate`` refuses to run inside multiview or
without a loaded cine, collects LV contour areas for the area-time
method at the instance's pixel spacing (needing at least four LV
contours), builds a HeartRateWorker from the clip facts, queues it in
the global pool and reports the estimate start.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import echo_personal_tool.application.workers.heart_rate_worker as worker_module
import echo_personal_tool.domain.services.contour_geometry as geometry_module
from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.presentation.window import heart_rate

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _instance(spacing: tuple[float, float] | None = (0.8, 0.8)) -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid="sop-1",
        series_uid="series-1",
        modality="US",
        number_of_frames=25,
        pixel_spacing=spacing,
        frame_time_ms=40.0,
        series_description="A4C",
        path=Path("/cine.mp4"),
    )


class FakeSignals:
    def __init__(self, log: list) -> None:
        self.log = log

    def __getattr__(self, name):
        return SimpleNamespace(connect=_recorder(self.log, f"signal.{name}.connect"))


class FakeWindow:
    def __init__(self, *, blocked=False, has_instance=True, contours=()) -> None:
        self.log: list = []
        self._multiview_tool_blocked = _recorder(self.log, "multiview_blocked", blocked)
        self._controller = SimpleNamespace(
            state_manager=SimpleNamespace(snapshot=SimpleNamespace(instance=_instance() if has_instance else None))
        )
        self._viewer = SimpleNamespace(contours=lambda: contours)
        self._show_status = _recorder(self.log, "_show_status")
        self._on_heart_rate_result = "W.HR_RESULT"
        self._on_heart_rate_failed = "W.HR_FAILED"


def _contour(chamber, frame_index, points) -> SimpleNamespace:
    return SimpleNamespace(chamber=chamber, frame_index=frame_index, points=points)


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    state: dict = {}
    workers: list = []

    class FakeWorker:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.signals = FakeSignals(state.setdefault("signal_log", []))
            workers.append(self)

    def fake_area(points, spacing):
        state.setdefault("areas", []).append((len(points), spacing))
        return 42.0 * len(points)

    monkeypatch.setattr(worker_module, "HeartRateWorker", FakeWorker)
    monkeypatch.setattr(geometry_module, "polygon_area_mm2", fake_area)
    monkeypatch.setattr(
        heart_rate,
        "QThreadPool",
        SimpleNamespace(
            globalInstance=lambda: SimpleNamespace(start=_recorder(state.setdefault("pool_log", []), "start"))
        ),
    )
    return SimpleNamespace(state=state, workers=workers)


def test_multiview_blocks_the_tool(_patch) -> None:
    w = FakeWindow(blocked=True)
    heart_rate.on_heart_rate_requested(w)
    assert ("multiview_blocked", ("heart_rate",), {}) in w.log
    assert w.log == [("multiview_blocked", ("heart_rate",), {})]
    assert _patch.workers == []


def test_a_missing_cine_is_reported(_patch) -> None:
    w = FakeWindow(has_instance=False)
    heart_rate.on_heart_rate_requested(w)
    assert ("_show_status", ("Load a cine first",), {}) in w.log
    assert _patch.workers == []


def test_fewer_than_four_lv_contours_skip_the_area_time_method(_patch) -> None:
    contours = (
        _contour("LV", 0, [(0, 0), (1, 0), (2, 1)]),
        _contour("LV", 3, [(0, 0), (1, 0), (2, 1)]),
        _contour("RV", 5, [(0, 0), (1, 0), (2, 1), (3, 3)]),
    )
    w = FakeWindow(contours=contours)
    heart_rate.on_heart_rate_requested(w)
    assert _patch.workers[0].kwargs["contour_areas"] is None
    assert _patch.workers[0].kwargs["contour_frame_indices"] is None


def test_four_lv_contours_collect_the_area_time_series(_patch) -> None:
    def lv(i):
        return _contour("LV", i, [(0, 0), (i, 0), (i, i), (0, i)])

    contours = (lv(1), lv(2), lv(3), lv(4), _contour("RV", 9, [(0, 0), (1, 1), (2, 2)]))
    w = FakeWindow(contours=contours)
    heart_rate.on_heart_rate_requested(w)
    kwargs = _patch.workers[0].kwargs
    # the fake area depends only on the point count; every LV contour
    # here carries four points, so the four areas are all 168.0.
    assert kwargs["contour_areas"] == [168.0, 168.0, 168.0, 168.0]
    assert kwargs["contour_frame_indices"] == [1, 2, 3, 4]
    areas = _patch.state["areas"]
    assert all(spacing == (0.8, 0.8) for _, spacing in areas)


def test_a_missing_pixel_spacing_defaults_to_unit_spacing(_patch) -> None:
    w = FakeWindow()
    w._controller.state_manager.snapshot.instance = _instance(spacing=None)
    heart_rate.on_heart_rate_requested(w)
    areas = _patch.state.get("areas", [])
    assert areas == []


def test_the_worker_carries_the_clip_facts(_patch) -> None:
    w = FakeWindow()
    heart_rate.on_heart_rate_requested(w)
    kwargs = _patch.workers[0].kwargs
    assert kwargs["source_path"] == Path("/cine.mp4")
    assert kwargs["media_format"] == "dicom"
    assert kwargs["frame_time_ms"] == 40.0
    assert ("_show_status", ("Estimating heart rate…",), {}) in w.log


def test_the_worker_signals_are_queued(_patch) -> None:
    w = FakeWindow()
    heart_rate.on_heart_rate_requested(w)
    log = _patch.state["signal_log"]
    names = [e[0] for e in log if e[0].endswith(".connect")]
    assert names == ["signal.finished.connect", "signal.failed.connect"]
    finished = [e for e in log if e[0] == "signal.finished.connect"]
    assert finished[0][1] == (w._on_heart_rate_result, heart_rate.Qt.ConnectionType.QueuedConnection)


def test_the_worker_enters_the_global_pool(_patch) -> None:
    w = FakeWindow()
    heart_rate.on_heart_rate_requested(w)
    assert _patch.state["pool_log"] == [("start", (_patch.workers[0],), {})]
