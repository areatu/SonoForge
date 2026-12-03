"""Generation-safe persistence lifecycle and explicit reset (seam 137)."""

from types import SimpleNamespace
from unittest.mock import Mock

from echo_personal_tool.application.controller import persistence_lifecycle as seam


def test_restore_callback_ignores_superseded_generation(monkeypatch):
    adopt = Mock()
    monkeypatch.setattr(seam, "adopt_loaded_bsa", adopt)
    c = SimpleNamespace(
        _measurement_session=Mock(),
        _calculator_inputs=Mock(),
        _study_load_generation=1,
        _studies=["study"],
        _state_manager=Mock(),
        _study_switching=True,
        studies_loaded=Mock(),
        measurement_persistence=Mock(enabled=True),
        _cache_retained_studies=("old",),
    )
    seam.restore_measurement_studies(c)
    c._measurement_session.clear.assert_called_once_with()
    studies, ready = c.measurement_persistence.load.call_args.args
    assert studies == ["study"]
    c._study_load_generation += 1
    ready()
    adopt.assert_not_called()
    c._state_manager.clear_instance.assert_not_called()
    c.studies_loaded.emit.assert_not_called()
    assert c._study_switching is True
    assert c._cache_retained_studies == ("old",)


def test_restore_memory_then_publish_only_after_clearing_previous_instance(monkeypatch):
    events = []
    memory = SimpleNamespace(restore_into=Mock(), frame_time_overrides={"clip": 40}, strain_studies={"s": "strain"})
    monkeypatch.setattr(seam, "adopt_loaded_bsa", lambda *args: events.append("adopt"))
    c = SimpleNamespace(
        _measurement_session=Mock(),
        _calculator_inputs=Mock(),
        _study_load_generation=1,
        _studies=["s"],
        _state_manager=SimpleNamespace(clear_instance=lambda **kwargs: events.append(("clear", kwargs))),
        studies_loaded=SimpleNamespace(emit=lambda studies: events.append(("loaded", studies))),
        measurement_persistence=Mock(enabled=False),
    )
    seam.restore_measurement_studies(c, memory)
    memory.restore_into.assert_called_once_with(c._measurement_session, c._calculator_inputs)
    assert c._frame_time_overrides == memory.frame_time_overrides
    assert c._frame_time_overrides is not memory.frame_time_overrides
    assert c._strain_studies == memory.strain_studies
    c.measurement_persistence.load.call_args.args[1]()
    assert events == ["adopt", ("clear", {"emit": False}), ("loaded", ["s"])]
    assert c._study_switching is False
    assert c._cache_retained_studies == ()


def test_enable_disable_and_noop_do_not_overwrite_live_session():
    persistence = Mock(enabled=False)
    c = SimpleNamespace(measurement_persistence=persistence, _studies=["s"], _adopt_open_studies_for_persistence=Mock())
    seam.set_measurement_persistence_enabled(c, False)
    persistence.disable.assert_not_called()
    seam.set_measurement_persistence_enabled(c, True)
    persistence.enable.assert_called_once_with()
    c._adopt_open_studies_for_persistence.assert_called_once_with()
    persistence.enabled = True
    seam.set_measurement_persistence_enabled(c, False)
    persistence.disable.assert_called_once_with()
    persistence.load.assert_not_called()


def test_adopt_reports_sorted_conflicts_but_not_after_study_switch():
    c = SimpleNamespace(
        _study_load_generation=2,
        _studies=["study"],
        measurement_persistence=Mock(restore_conflicts={"b", "a"}),
        persistence_conflict=Mock(),
    )
    seam.adopt_open_studies_for_persistence(c)
    assert c.measurement_persistence.load.call_args.kwargs == {"restore": set()}
    ready = c.measurement_persistence.load.call_args.args[1]
    ready()
    c.persistence_conflict.emit.assert_called_once_with(["a", "b"])
    c._study_load_generation += 1
    ready()
    assert c.persistence_conflict.emit.call_count == 1


def test_restored_manual_inputs_only_recompute_active_non_switching_study():
    session = SimpleNamespace(manual_calculator_inputs=[SimpleNamespace(input_id="HR", value=70)])
    c = SimpleNamespace(
        _measurement_session=SimpleNamespace(get=lambda uid: session),
        _calculator_inputs=Mock(),
        _study_switching=True,
        _resolve_study_uid=lambda: "active",
        _recompute_measurements=Mock(),
    )
    seam.on_persisted_measurements_restored(c, "active")
    c._calculator_inputs.restore_manual.assert_called_once_with("active", {"HR": 70})
    c._recompute_measurements.assert_not_called()
    c._study_switching = False
    seam.on_persisted_measurements_restored(c, "background")
    c._recompute_measurements.assert_not_called()
    seam.on_persisted_measurements_restored(c, "active")
    c._recompute_measurements.assert_called_once_with()


def test_reset_is_blocked_during_switch():
    resolve = Mock()
    seam.reset_measurements_and_calibration(SimpleNamespace(_study_switching=True, _resolve_study_uid=resolve))
    resolve.assert_not_called()


def test_reset_revokes_pending_jobs_and_barriers_before_mutation(monkeypatch):
    events = []
    for name in ("analysis_jobs_of", "segmentation_jobs_of", "assist_jobs_of"):
        monkeypatch.setattr(seam, name, lambda c, name=name: SimpleNamespace(invalidate=lambda: events.append(name)))
    monkeypatch.setattr(seam.training_archive_runtime, "reset_archive", lambda c, uid: events.append("archive"))
    c = SimpleNamespace(
        _study_switching=False,
        _resolve_study_uid=lambda: "s",
        _clear_fusion_state=lambda: events.append("fusion"),
        _study_load_generation=1,
        measurement_persistence=SimpleNamespace(barrier=lambda uid: events.append("barrier")),
        _measurement_session=SimpleNamespace(reset_measurements=lambda uid: events.append("reset")),
        _strain_studies={"s": "old", "other": "keep"},
        _calculator_inputs=Mock(),
        _state_manager=Mock(),
        _recompute_measurements=Mock(),
        status_message=Mock(),
    )
    seam.reset_measurements_and_calibration(c)
    assert events == [
        "analysis_jobs_of",
        "segmentation_jobs_of",
        "assist_jobs_of",
        "fusion",
        "barrier",
        "reset",
        "archive",
    ]
    assert c._study_load_generation == 2
    assert c._strain_studies == {"other": "keep"}
    c._calculator_inputs.clear_study.assert_called_once_with("s")
    c._state_manager.reset_measurement_inputs.assert_called_once_with()
    c._recompute_measurements.assert_called_once_with()
