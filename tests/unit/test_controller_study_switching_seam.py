"""Worker-free study switching and scan outcomes (seam 136)."""

from types import SimpleNamespace
from unittest.mock import Mock

from echo_personal_tool.application.controller import study_switching as seam


def test_refused_flush_does_not_switch_or_replace_studies():
    c = SimpleNamespace(
        measurement_persistence=SimpleNamespace(flush=Mock(return_value=False)),
        status_message=Mock(),
        persistence_blocked=Mock(),
        _begin_study_switch=Mock(),
        _studies=["old"],
    )
    assert seam.load_pre_scanned_studies(c, []) is False
    assert c._studies == ["old"]
    c._begin_study_switch.assert_not_called()
    c.persistence_blocked.emit.assert_called_once_with()


def test_pre_scanned_load_forwards_clinical_memory_after_switch():
    memory = object()
    c = SimpleNamespace(
        measurement_persistence=SimpleNamespace(flush=lambda: True),
        status_message=Mock(),
        _begin_study_switch=Mock(),
        _reset_thumbnail_queue=Mock(),
        _restore_measurement_studies=Mock(),
    )
    studies = [SimpleNamespace(series=[SimpleNamespace(instances=[1, 2])])]
    assert seam.load_pre_scanned_studies(c, studies, clinical_memory=memory) is True
    assert c._studies is studies
    assert c._current_study_uid is None
    assert c._study_metrics_auto_filled is False
    c._begin_study_switch.assert_called_once_with()
    c._reset_thumbnail_queue.assert_called_once_with()
    c._restore_measurement_studies.assert_called_once_with(memory)


def test_begin_switch_revokes_jobs_and_clears_transient_state(monkeypatch):
    jobs = [Mock(), Mock(), Mock()]
    for name, job in zip(("analysis_jobs_of", "segmentation_jobs_of", "assist_jobs_of"), jobs, strict=True):
        monkeypatch.setattr(seam, name, lambda c, job=job: job)
    studies = [object()]
    c = SimpleNamespace(
        _studies=studies,
        _study_load_generation=3,
        _state_manager=Mock(),
        _clear_fusion_state=Mock(),
        _strain_studies={"s": object()},
        _frame_time_overrides={"clip": 33},
        _calculator_inputs=Mock(),
        measurement_persistence=SimpleNamespace(enabled=True),
        persistence_status=Mock(),
    )
    seam.begin_study_switch(c)
    assert c._cache_retained_studies == tuple(studies)
    assert c._study_load_generation == 4
    assert c._study_switching is True
    assert c._current_instance is None
    assert c._segment_in_progress is False
    assert c._strain_studies == c._frame_time_overrides == {}
    for job in jobs:
        job.invalidate.assert_called_once_with()
    c._clear_fusion_state.assert_called_once_with()
    c._state_manager.set_playing.assert_called_once_with(False)
    c.persistence_status.emit.assert_called_once_with("loading")


def test_superseded_scan_failure_only_reports_background_failure():
    c = SimpleNamespace(
        _study_switching=True,
        _cache_retained_studies=("retained",),
        _current_instance="new",
        status_message=Mock(),
        scan_failed_background=Mock(),
    )
    seam.on_superseded_scan_failed(c, "failure")
    assert c._study_switching is True
    assert c._cache_retained_studies == ("retained",)
    assert c._current_instance == "new"
    c.scan_failed_background.emit.assert_called_once_with("failure")


def test_scan_failure_restores_viewer_context_and_reports_scan_status():
    c = SimpleNamespace(
        _state_manager=SimpleNamespace(snapshot=SimpleNamespace(instance="old")),
        _resolve_study_uid=lambda: "study",
        measurement_persistence=SimpleNamespace(enabled=True),
        persistence_status=Mock(),
        status_message=Mock(),
        scan_failed=Mock(),
        _scan_started_at=None,
    )
    seam.on_scan_failed(c, "failure")
    assert c._cache_retained_studies == ()
    assert c._study_switching is False
    assert c._current_instance == "old"
    assert c._current_study_uid == "study"
    c.persistence_status.emit.assert_called_once_with("scan")
    c.scan_failed.emit.assert_called_once_with("failure")


def test_scanned_iterable_is_materialized_and_restored():
    c = SimpleNamespace(_scan_started_at=None, status_message=Mock(), _restore_measurement_studies=Mock())
    study = SimpleNamespace(series=[])
    seam.on_studies_scanned(c, iter([study]))
    assert c._studies == [study]
    assert c._scan_started_at is None
    c._restore_measurement_studies.assert_called_once_with()


def test_projection_uses_study_snapshot_and_forwards_protocol_context(monkeypatch):
    snapshot = object()
    build = Mock(return_value="projection")
    monkeypatch.setattr(seam, "build_study_projection", build)
    c = SimpleNamespace(compute_study_snapshot=lambda: snapshot)
    context = dict(clip_modes=frozenset({"B"}), clip_view="A4C", protocol_id="p", authored=frozenset({"x"}))
    assert seam.study_projection(c, **context) == "projection"
    build.assert_called_once_with(snapshot, **context)
