"""Regression tests (pure & data layer) for the 10 user-reported issues."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pydicom
import pytest
from pydicom.dataset import Dataset
from pydicom.sequence import Sequence as DicomSequence

from echo_personal_tool.application.measurement_persistence import MeasurementPersistence
from echo_personal_tool.application.prepared_anatomy import (
    AnnotationError,
    load_annotation,
    parse_annotation,
    save_annotation,
    smooth_closed_contour,
    update_shape_label,
    zone_label_anchor,
)
from echo_personal_tool.application.saved_records import count_study_measurements, read_saved_records
from echo_personal_tool.application.study_measurement_session import (
    StudyMeasurementData,
    StudyMeasurementSessionStore,
)
from echo_personal_tool.domain.models import Contour, LinearMeasurement
from echo_personal_tool.domain.models.calibration import CalibrationConfidence
from echo_personal_tool.domain.models.doppler_roi import DopplerSpectrogramRoi
from echo_personal_tool.domain.models.frame_panels import PanelKind, UltrasoundPanel
from echo_personal_tool.domain.models.orthanc import (
    SeriesInfo,
    StudyEnrichment,
    StudyInfo,
    StudyStatistics,
)
from echo_personal_tool.domain.services.patient_display import format_study_details
from echo_personal_tool.domain.services.pixel_spacing_resolver import resolve_pixel_spacing
from echo_personal_tool.domain.services.ultrasound_region_physics import is_spatial_calibration_region
from echo_personal_tool.infrastructure.dicom_tag_inspector import (
    read_all_dicom_tag_rows,
    read_interesting_dicom_tag_rows,
)
from echo_personal_tool.infrastructure.properties_extractor import extract_properties_snapshot


def _make_rs85_dataset(units_x: int, units_y: int, delta_x: float = 0.015, delta_y: float = 0.015) -> Dataset:
    region = Dataset()
    region.RegionSpatialFormat = 1
    region.RegionDataType = 1
    region.RegionLocationMinX0 = 80
    region.RegionLocationMinY0 = 60
    region.RegionLocationMaxX1 = 920
    region.RegionLocationMaxY1 = 720
    region.PhysicalUnitsXDirection = units_x
    region.PhysicalUnitsYDirection = units_y
    region.PhysicalDeltaX = delta_x
    region.PhysicalDeltaY = delta_y

    ds = Dataset()
    ds.Manufacturer = "SAMSUNG MEDISON CO., LTD."
    ds.ManufacturerModelName = "RS85"
    ds.Modality = "US"
    ds.Rows = 768
    ds.Columns = 1024
    ds.SequenceOfUltrasoundRegions = DicomSequence([region])
    return ds


def test_issue_9_samsung_rs85_standard_cm_units_0003h_resolve_as_verified_derived() -> None:
    """DICOM PS3.3 C.8.5.5.1.2 uses 0003H=cm: symmetric (3,3) B-mode must be DERIVED (green)."""
    ds = _make_rs85_dataset(units_x=3, units_y=3, delta_x=0.018, delta_y=0.018)
    assert is_spatial_calibration_region(ds.SequenceOfUltrasoundRegions[0]) is True

    resolved = resolve_pixel_spacing(ds)
    assert resolved is not None
    assert resolved.spacing == pytest.approx((0.18, 0.18))
    assert resolved.calibration is not None
    assert resolved.calibration.confidence == CalibrationConfidence.DERIVED
    assert resolved.calibration.assumption is None

    panel = UltrasoundPanel(
        kind=PanelKind.B_MODE,
        bounds=DopplerSpectrogramRoi(x0=80, y0=60, width=840, height=660),
        physical_delta_x=0.018,
        physical_delta_y=0.018,
        physical_units_x=3,
        physical_units_y=3,
    )
    assert panel.horizontal_mm_per_pixel == pytest.approx(0.18)
    assert panel.vertical_mm_per_pixel == pytest.approx(0.18)


def test_issue_9_mixed_units_3_and_1_remain_assumed_doppler_guard() -> None:
    """Mixed (3, 1) units represent sec/cm in synthetic Doppler tests and stay ASSUMED."""
    ds = _make_rs85_dataset(units_x=3, units_y=1, delta_x=0.004, delta_y=0.02)
    resolved = resolve_pixel_spacing(ds)
    assert resolved is not None
    assert resolved.calibration is not None
    assert resolved.calibration.confidence == CalibrationConfidence.ASSUMED


def test_issue_3_count_study_measurements_and_peek() -> None:
    store = StudyMeasurementSessionStore()
    assert store.peek("1.2.840.999") is None
    store.set_linear_measurements_for_instance(
        "1.2.840.999",
        "1.2.840.999.1",
        (
            LinearMeasurement("IVSd", 10.2, 20.0, 0, sop_instance_uid="1.2.840.999.1"),
            LinearMeasurement("LVEDD", 48.5, 97.0, 0, sop_instance_uid="1.2.840.999.1"),
        ),
    )
    peeked = store.peek("1.2.840.999")
    assert isinstance(peeked, StudyMeasurementData)
    assert count_study_measurements(peeked) == 2

    with_contour = StudyMeasurementData(
        linear_measurements=peeked.linear_measurements,
        contours=(Contour(phase="ED", points=[(0.0, 0.0), (10.0, 0.0), (5.0, 10.0)], frame_index=0),),
    )
    assert count_study_measurements(with_contour) == 3


@pytest.mark.gui
def test_issue_3_read_saved_records_decrypts_repository_and_counts_measurements(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qapp: object
) -> None:
    uid = "1.2.840.10008.55.1"
    sop = "1.2.840.10008.55.1.1"
    sources = {sop: {"fingerprint": "b" * 64, "frames": 3, "spacing": [0.2, 0.2]}}
    monkeypatch.setattr("echo_personal_tool.application.measurement_persistence.describe_study", lambda _s: sources)
    store = StudyMeasurementSessionStore()
    persistence = MeasurementPersistence(tmp_path, store, enabled=True)
    persistence.load([SimpleNamespace(study_uid=uid)], lambda: None)
    assert persistence.flush()

    store.set_linear_measurements_for_instance(
        uid,
        sop,
        (
            LinearMeasurement("IVSd", 9.5, 47.5, 0, sop_instance_uid=sop),
            LinearMeasurement("LVEDD", 46.0, 230.0, 0, sop_instance_uid=sop),
            LinearMeasurement("LVPWd", 9.8, 49.0, 0, sop_instance_uid=sop),
        ),
    )
    assert persistence.flush()
    summary = read_saved_records(persistence.repository)
    assert persistence.close()

    assert summary.failed is False
    assert summary.error == ""
    assert len(summary.records) == 1
    assert summary.records[0].status == "readable"
    assert summary.records[0].measurement_count == 3


def test_issue_6_format_study_details_includes_all_study_metadata() -> None:
    study = StudyInfo(
        study_uid="1.2.840.113619.2.999",
        patient_name="ИВАНОВ^ПЕТР^СЕРГЕЕВИЧ",
        patient_id="P-7788",
        study_date="20261015",
        study_time="143512",
        study_description="Трансторакальная ЭхоКГ",
        patient_birth_date="19650420",
        patient_sex="M",
        accession_number="ACC-2026-42",
        institution_name="ГКБ №1",
        modalities_in_study="US, SR",
        series_count=12,
        instances_count=84,
    )
    stats = StudyStatistics(instances=90, series=12, size_mb=128.4, is_stable=True)
    enrichment = StudyEnrichment(
        study_uid=study.study_uid,
        modes=frozenset({"2D", "CFM", "PW"}),
        is_stress=True,
        stress_stages=("Rest", "Peak"),
        ste_candidate=True,
        device_model="Vivid E95",
        software_version="v204",
    )
    series = [
        SeriesInfo(series_uid="s1", study_uid=study.study_uid, modality="US", description="PLAX", instance_count=45)
    ]

    text = format_study_details(
        study,
        stats=stats,
        enrichment=enrichment,
        series=series,
        extra_demographics=("178 cm", "84 kg"),
        mode_order=("2D", "M", "CFM", "PW", "CW"),
        stress_text="Стресс (Rest / Peak)",
        ste_text="STE?",
    )
    assert "Иванов Петр Сергеевич" in text
    assert "ID P-7788" in text
    assert "ДР 20.04.1965" in text
    assert "178 cm" in text and "84 kg" in text
    assert "15.10.2026 14:35" in text
    assert "Трансторакальная ЭхоКГ" in text
    assert "№ ACC-2026-42" in text
    assert "ГКБ №1" in text
    assert "US, SR" in text
    assert "128 МБ" in text
    assert "2D/CFM/PW" in text
    assert "Vivid E95 v204" in text
    assert "UID: 1.2.840.113619.2.999" in text


def test_issue_7_mp4_skips_blocking_pydicom_header_and_tag_reads(tmp_path: Path) -> None:
    clip = tmp_path / "cine.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42")

    with patch.object(pydicom, "dcmread", side_effect=AssertionError("dcmread must not run on .mp4")):
        snap = extract_properties_snapshot(clip, depth_ok=True)
        assert snap.depth_calibrated is True
        assert read_all_dicom_tag_rows(clip) == []
        assert read_interesting_dicom_tag_rows(clip, ("Modality",)) == []


def test_issue_10_custom_and_deleted_labels_roundtrip_and_smoothing_and_anchor(tmp_path: Path) -> None:
    raw = {
        "version": 1,
        "source_sha256": hashlib.sha256(b"clip").hexdigest(),
        "width": 320,
        "height": 240,
        "view": "A4C",
        "frames": {
            "0": [
                {"id": "lv", "points": [[0.3, 0.3], [0.7, 0.3], [0.7, 0.7], [0.3, 0.7]]},
                {"id": "la", "points": [[0.3, 0.75], [0.7, 0.75], [0.5, 0.95]], "label": ""},
            ]
        },
    }
    annotation = parse_annotation(raw)
    assert annotation.frames[0][0].label is None
    assert annotation.frames[0][1].label == ""

    renamed = update_shape_label(annotation, 0, "lv", "Полость ЛЖ")
    assert renamed.frames[0][0].label == "Полость ЛЖ"

    sidecar = tmp_path / "teaching.json"
    save_annotation(renamed, sidecar)
    reloaded = load_annotation(sidecar)
    assert reloaded.frames[0][0].label == "Полость ЛЖ"
    assert reloaded.frames[0][1].label == ""

    with pytest.raises(AnnotationError):
        update_shape_label(renamed, 0, "lv", "bad\nmultiline")

    # 5-division smoothing: level 0 keeps exact vertices; levels 1..4 uniformly resample & smooth monotonically.
    square = ((0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8))
    assert smooth_closed_contour(square, 0) == square
    counts = [len(smooth_closed_contour(square, lvl)) for lvl in range(5)]
    assert counts == [4, 192, 192, 192, 192]

    # Crescent polygon (myocardial wall wrapping an inner cavity): anchor must lie INSIDE the crescent,
    # not inside the hollow cavity where vertex mean falls!
    crescent = (
        (0.2, 0.8),
        (0.2, 0.2),
        (0.8, 0.2),
        (0.8, 0.8),
        (0.7, 0.8),
        (0.7, 0.32),
        (0.3, 0.32),
        (0.3, 0.8),
    )
    ax, ay = zone_label_anchor(crescent)
    # Hollow cavity is x in (0.3, 0.7), y in (0.32, 0.8) — anchor must NOT land in that cavity!
    in_cavity = (0.31 < ax < 0.69) and (0.33 < ay < 0.8)
    assert not in_cavity
