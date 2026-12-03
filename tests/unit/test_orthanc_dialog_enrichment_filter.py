"""Unit tests for instance-tag enrichment and client filtering (seam 119).

``presentation.orthanc_dialog.enrichment_filter`` handles progressive
enrichment batches, dynamic scanner-device combo options, strict
mode/stress/STE/device/modality matching, enrichment tooltips and DIMSE
control disabling.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QComboBox, QPushButton

from echo_personal_tool.domain.models.orthanc import StudyEnrichment, StudyInfo
from echo_personal_tool.domain.ports import QuerySource
from echo_personal_tool.presentation.orthanc_dialog.enrichment_filter import (
    on_enrichment_batch,
    on_enrichment_finished,
    start_enrichment,
    study_matches,
    study_tooltip,
    update_device_combo_options,
    update_enrichment_controls,
)

pytestmark = pytest.mark.gui


def _make_study(uid: str, modalities: str = "US, SR") -> StudyInfo:
    return StudyInfo(
        study_uid=uid,
        patient_name="Ivanov",
        patient_id="P1",
        study_date="20261001",
        study_description="Echo",
        modalities_in_study=modalities,
    )


def test_start_enrichment_and_batch_merge_schedule_single_refresh() -> None:
    timer = MagicMock()
    pool_cls = MagicMock()
    host = SimpleNamespace(
        _enrichment_started=False,
        _is_alive=lambda: True,
        _query_service=None,
        _client=MagicMock(),
        _enrichment_generation=0,
        _active_workers=[],
        _enrichments={},
        _enrichment_refresh_timer=timer,
        _on_enrichment_batch=lambda *_a: None,
        _on_enrichment_finished=lambda *_a: None,
    )

    start_enrichment(host, thread_pool_cls=pool_cls)
    assert host._enrichment_started is True
    assert host._enrichment_generation == 1
    pool_cls.globalInstance.return_value.start.assert_called_once()

    enrich = StudyEnrichment(study_uid="s1", modes=frozenset({"2D", "PW"}), device_kind="Vivid E95")
    on_enrichment_batch(host, 1, {"s1": enrich})
    assert "s1" in host._enrichments
    timer.start.assert_called_once()

    on_enrichment_finished(host, 999, {"s2": enrich}, None)
    assert "s2" not in host._enrichments


def test_study_matches_and_tooltip_enforce_strict_enrichment_rules() -> None:
    enrich = StudyEnrichment(
        study_uid="s1",
        modes=frozenset({"2D", "Color"}),
        is_stress=True,
        stress_stages=("Rest", "Peak"),
        stress_views=("A4C",),
        ste_candidate=True,
        device_kind="Vivid E95",
        device_model="Vivid E95",
        software_version="204",
    )
    host = SimpleNamespace(_enrichments={"s1": enrich})
    study = _make_study("s1", "US, SR")

    assert study_matches(host, "s1", study, {"2D"}, True, True, "Vivid E95", "US")
    assert not study_matches(host, "s1", study, {"CW"}, False, False, "", "")
    assert not study_matches(host, "missing", study, {"2D"}, False, False, "", "")
    assert not study_matches(host, "s1", study, set(), False, False, "", "CT")

    tip = study_tooltip(host, study)
    assert "Rest / Peak" in tip
    assert "Vivid E95 · 204" in tip
    assert study_tooltip(host, _make_study("missing")) == ""


def test_device_combo_options_and_dimse_disabling(qtbot) -> None:
    combo = QComboBox()
    qtbot.addWidget(combo)
    btn_2d = QPushButton("2D")
    stress = QPushButton("Stress")
    ste = QPushButton("STE")
    for w in (btn_2d, stress, ste):
        qtbot.addWidget(w)

    host = SimpleNamespace(
        _enrichments={
            "s1": StudyEnrichment(study_uid="s1", device_kind="EPIQ 7"),
            "s2": StudyEnrichment(study_uid="s2", device_kind="Vivid E95"),
        },
        _device_combo=combo,
        _mode_buttons={"2D": btn_2d},
        _stress_chip=stress,
        _ste_chip=ste,
        _query_service=SimpleNamespace(source=QuerySource.DIMSE),
        _server_settings=None,
    )

    update_device_combo_options(host)
    assert [combo.itemData(i) for i in range(combo.count())] == [
        "",
        "EPIQ 7",
        "Vivid E95",
    ]

    update_enrichment_controls(host)
    assert not btn_2d.isEnabled()
    assert not stress.isEnabled()
    assert not combo.isEnabled()
