"""Record freshness and persisted-basis adoption (seam 129)."""

from types import SimpleNamespace
from unittest.mock import Mock

from echo_personal_tool.application.controller import record_provenance as seam
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.models.result_provenance import BsaBasis


def test_statuses_only_evaluate_for_loaded_records(monkeypatch):
    session = StudyMeasurementData()
    c = SimpleNamespace(_resolve_study_uid=lambda: "study", measurement_persistence=SimpleNamespace(loaded=set()))
    sentinel = object()
    for fn, evaluator in [
        (seam.bsa_record_status, "evaluate_bsa_record_status"),
        (seam.simpson_record_status, "evaluate_simpson_record_status"),
        (seam.doppler_record_status, "evaluate_doppler_record_status"),
        (seam.derived_record_status, "evaluate_derived_record_status"),
    ]:
        evaluate = Mock(return_value=sentinel)
        monkeypatch.setattr(seam, evaluator, evaluate)
        assert fn(c, session, None) is None
        evaluate.assert_not_called()
        c.measurement_persistence.loaded.add("study")
        assert fn(c, session, None) is sentinel
        evaluate.assert_called_once()
        c.measurement_persistence.loaded.clear()


def test_saved_record_adopts_all_bases_and_legacy_basis():
    store = Mock()
    recompute = Mock()
    c = SimpleNamespace(_measurement_session=store, _recompute_measurements=recompute)
    bsa = BsaBasis(1.7, source="manual")
    values = (bsa, object(), object(), object())
    seam.on_record_saved(c, "study", values)
    store.set_recorded_bsa_basis.assert_called_once_with("study", values[0])
    store.set_recorded_simpson_basis.assert_called_once_with("study", values[1])
    store.set_recorded_doppler_basis.assert_called_once_with("study", values[2])
    store.set_recorded_derived_snapshot.assert_called_once_with("study", values[3])
    store.reset_mock()
    seam.on_record_saved(c, "study", bsa)
    store.set_recorded_bsa_basis.assert_called_once_with("study", bsa)
    store.set_recorded_simpson_basis.assert_not_called()
    assert recompute.call_count == 2


def test_empty_doppler_has_no_current_basis():
    assert seam.current_doppler_basis(None, StudyMeasurementData()) is None
