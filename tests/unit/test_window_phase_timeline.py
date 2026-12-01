"""Unit tests for the phase-timeline sync (seam 75).

``presentation.window.phase_timeline`` restarts phase detection only when
the sync key changes (instance UID, decoded frame count, cardiac
eligibility, forced-D/S flag, the file's own timebase): cached timelines
are replayed with the forced-toggle hint, otherwise a worker generation is
queued and kept alive.  ``is_cardiac_cine`` and ``CinePhaseWorker`` are
patched at their source modules, the thread pool is a recorder.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.window import phase_timeline

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeWindow:
    def __init__(self, *, cached=None, forced: set[str] | None = None) -> None:
        self.log: list = []
        self._phase_timeline_uid = None
        self._phase_timeline_key = None
        self._phase_timeline_generation = 0
        self._phase_timelines: dict = {}
        self._phase_workers: dict = {}
        self._phase_markers_forced_uids = forced if forced is not None else set()
        if cached is not None:
            self._phase_timelines[("uid-1", 40, 40.0)] = cached
        self._viewer = SimpleNamespace(set_phase_timeline=_recorder(self.log, "set_phase_timeline"))
        self._show_phase_markers_hint = _recorder(self.log, "show_phase_markers_hint")
        self._on_phase_timeline_ready = _recorder(self.log, "phase_ready")
        self._on_phase_timeline_failed = _recorder(self.log, "phase_failed")


def _instance(path="/x.dcm"):
    return SimpleNamespace(
        clip_mode="cine",
        body_part="HEART",
        series_description="A4C",
        study_description="Echo",
        frame_time_ms=40.0,
        path=path,
        media_format="dicom",
    )


def _state(total_frames=40, instance=None):
    return SimpleNamespace(instance=instance if instance is not None else _instance(), total_frames=total_frames)


class FakeWorker:
    last_init: dict = {}
    instances: list = []

    def __init__(self, **kwargs) -> None:
        FakeWorker.last_init = kwargs
        FakeWorker.instances.append(self)
        self.signals = SimpleNamespace(
            finished=SimpleNamespace(connect=_recorder([], "finished.connect")),
            failed=SimpleNamespace(connect=_recorder([], "failed.connect")),
        )


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr("echo_personal_tool.domain.services.cardiac_study.is_cardiac_cine", lambda **_kw: True)
    monkeypatch.setattr("echo_personal_tool.application.workers.cine_phase_worker.CinePhaseWorker", FakeWorker)
    monkeypatch.setattr(
        phase_timeline,
        "QThreadPool",
        SimpleNamespace(globalInstance=lambda: SimpleNamespace(start=_recorder([], "pool.start"))),
    )
    FakeWorker.last_init = {}
    FakeWorker.instances = []


def test_the_first_call_initialises_the_lazy_slots_and_starts_a_worker() -> None:
    w = FakeWindow()
    phase_timeline.sync_phase_timeline(w, _state(), "uid-1")
    assert w._phase_timeline_generation == 1
    assert w._phase_timeline_uid == "uid-1"
    assert 1 in w._phase_workers
    assert FakeWorker.last_init["instance_uid"] == "uid-1"
    assert FakeWorker.last_init["n_frames"] == 40
    assert FakeWorker.last_init["frame_time_ms"] == 40.0
    assert ("set_phase_timeline", (None,), {}) in w.log


def test_the_same_key_is_a_no_op() -> None:
    w = FakeWindow()
    phase_timeline.sync_phase_timeline(w, _state(), "uid-1")
    phase_timeline.sync_phase_timeline(w, _state(), "uid-1")
    assert w._phase_timeline_generation == 1
    starts = [entry for entry in w.log if entry[0] == "set_phase_timeline"]
    assert len(starts) == 1  # only the first restart cleared the viewer


def test_a_changed_frame_count_restarts_the_detection() -> None:
    w = FakeWindow()
    phase_timeline.sync_phase_timeline(w, _state(total_frames=0), "uid-1")
    # the generation bumps on every key change, even before the length gate
    assert w._phase_timeline_generation == 1
    assert FakeWorker.instances == []  # 0 < 4: cleared, no worker
    phase_timeline.sync_phase_timeline(w, _state(total_frames=40), "uid-1")
    assert w._phase_timeline_generation == 2
    assert FakeWorker.instances != []


def test_an_ineligible_instance_only_clears_the_viewer(monkeypatch) -> None:
    monkeypatch.setattr("echo_personal_tool.domain.services.cardiac_study.is_cardiac_cine", lambda **_kw: False)
    w = FakeWindow()
    phase_timeline.sync_phase_timeline(w, _state(), "uid-1")
    assert ("set_phase_timeline", (None,), {}) in w.log
    assert FakeWorker.instances == []
    assert w._phase_workers == {}


def test_a_cached_timeline_is_replayed_with_the_hint() -> None:
    cached = object()
    w = FakeWindow(cached=cached)
    phase_timeline.sync_phase_timeline(w, _state(), "uid-1")
    assert ("set_phase_timeline", (cached,), {}) in w.log
    assert ("show_phase_markers_hint", ("uid-1", cached), {}) in w.log
    assert FakeWorker.instances == []


def test_a_forced_uid_flips_the_eligibility_flag(monkeypatch) -> None:
    # a function-level ``from X import Y`` re-reads X.Y at call time, so the
    # source-module patch reaches the local import
    monkeypatch.setattr(
        "echo_personal_tool.domain.services.cardiac_study.is_cardiac_cine",
        lambda **kwargs: kwargs["allow_unlabeled"],
    )
    w = FakeWindow(forced={"uid-1"})
    phase_timeline.sync_phase_timeline(w, _state(), "uid-1")
    assert FakeWorker.instances != []  # forced → eligible → worker queued

    w2 = FakeWindow()
    phase_timeline.sync_phase_timeline(w2, _state(), "uid-2")
    assert FakeWorker.last_init["generation"] == 1  # counted per window; uid-2 stays ineligible
    assert len(FakeWorker.instances) == 1


def test_a_short_clip_is_not_analysed() -> None:
    w = FakeWindow()
    phase_timeline.sync_phase_timeline(w, _state(total_frames=3), "uid-1")
    assert FakeWorker.instances == []


def test_the_worker_is_queued_on_the_global_pool() -> None:
    starts: list = []
    phase_timeline.QThreadPool.globalInstance = lambda: SimpleNamespace(start=lambda worker: starts.append(worker))
    w = FakeWindow()
    phase_timeline.sync_phase_timeline(w, _state(), "uid-1")
    assert starts == [FakeWorker.instances[-1]]
