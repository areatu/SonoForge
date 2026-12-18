"""Synthetic-only disk/process tests for WP4; no real profile or medical data."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from echo_personal_tool.application.calculator_inputs import CalculatorInputStore, resolve_study_inputs
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData, StudyMeasurementSessionStore
from echo_personal_tool.domain.calculations.doppler_metrics import compute
from echo_personal_tool.domain.calculators.engine import evaluate
from echo_personal_tool.domain.calculators.models import SOURCE_MANUAL
from echo_personal_tool.domain.models import Contour, LinearMeasurement
from echo_personal_tool.domain.models.doppler import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.doppler_roi import DopplerCalibrationState, DopplerKind, DopplerSpectrogramRoi
from echo_personal_tool.domain.models.frame_panels import MmodeCalibrationState
from echo_personal_tool.domain.models.manual_calculator_input import ManualCalculatorInput
from echo_personal_tool.domain.models.measurements import StrainReport
from echo_personal_tool.domain.models.stress_echo import StressEchoAssessment, StressEchoScoring
from echo_personal_tool.domain.models.vessel_measurement import VesselMeasurement
from echo_personal_tool.infrastructure import measurement_codec
from echo_personal_tool.infrastructure.measurement_codec import (
    FORMAT,
    MAX_DOCUMENT_BYTES,
    SEMANTICS_VERSION,
    VERSION,
    MeasurementStorageError,
    dumps,
    loads,
    migrate,
    study_key,
)
from echo_personal_tool.infrastructure.measurement_repository import MeasurementRepository

_UTC = timezone.utc  # noqa: UP017 - datetime.UTC migration deferred (ruff target py310)

UID = "1.2.3"
SOP = "1.2.3.4"
SOURCES = {SOP: {"fingerprint": "a" * 64, "frames": 5, "spacing": [0.5, 0.6]}}


def record(data=None):
    return dict(
        format=FORMAT,
        schema_version=VERSION,
        measurement_semantics_version=SEMANTICS_VERSION,
        study_uid=UID,
        revision=1,
        saved_at=datetime.now(_UTC).isoformat(),
        sources=SOURCES,
        data=data or StudyMeasurementData(),
    )


def complete_data():
    roi = DopplerSpectrogramRoi(1, 2, 100, 80)
    cal = DopplerCalibrationState(roi, baseline_y_px=40, time_span_ms=500)
    dto = DopplerMeasurementDTO(
        (DopplerPeakMarker("E", 0, -70.25),), (), (DopplerTrace("VTI", ((0.0, -20.0), (30.0, -50.0))),)
    )
    return StudyMeasurementData(
        contours=(
            Contour(
                "ED",
                points=[(1.0, 2.0), (4.0, 9.0), (6.0, 2.0)],
                frame_index=0,
                sop_instance_uid=SOP,
                mitral_annulus=((1.0, 2.0), (6.0, 2.0)),
                apex_landmark=(4.0, 9.0),
            ),
        ),
        linear_measurements=(LinearMeasurement("LVEDD", 10.123456789, 5.123456789, 0, (1.0, 2.0), (3.0, 4.0), SOP),),
        doppler_by_instance=((SOP, dto),),
        doppler_by_instance_frame=((SOP, 2, dto),),
        doppler_calibration_by_instance=((SOP, cal),),
        doppler_calibration_by_instance_frame=((SOP, 2, cal),),
        mmode_calibration_by_instance=((SOP, MmodeCalibrationState(roi, 0.2, 0.3)),),
        cine_segment_roi_by_instance=((SOP, (1.0, 2.0, 50.0, 60.0)),),
        manual_spacing_by_instance=((SOP, (0.5, 0.6)),),
        mmode_time_by_instance=((SOP, 2.0),),
        height_cm=170.0,
        weight_kg=70.0,
        height_source="manual",
        weight_source="dicom",
        vessel_measurements=(VesselMeasurement(100.0, 20.0, 0.8, 5.0, 46.0, SOP, 0),),
        simpson_area_by_frame=((SOP, "A4C", 0, 122.2),),
        strain=StrainReport(gls_by_view=(("A4C", -19.5),), qc_by_view=(("A4C", "valid"),), gls_average=-19.5),
    )


def test_myocardial_work_round_trips_and_stays_off_the_wire_when_absent():
    """А.9 (#647): MW rows persist with the strain record; no pressure → no keys."""
    strain = complete_data().strain
    assert strain is not None
    with_mw = replace(
        strain,
        mw_by_view=(("A4C", 2100.0, 2400.0, 300.0, 88.9),),
        gwi_mmhg_pct=2100.0,
        gcw_mmhg_pct=2400.0,
        gww_mmhg_pct=300.0,
        gwe_percent=88.9,
        blood_pressure_mmhg=(120.0, 80.0),
    )
    data = replace(complete_data(), strain=with_mw)
    payload = dumps(record(data))
    loaded = loads(payload)["data"]
    assert loaded.strain.mw_by_view == with_mw.mw_by_view
    assert loaded.strain.blood_pressure_mmhg == (120.0, 80.0)
    assert loaded.strain.gwe_percent == pytest.approx(88.9)

    plain = dumps(record(complete_data()))
    assert b"mw_by_view" not in plain
    assert b"gwi_mmhg_pct" not in plain
    assert b"blood_pressure_mmhg" not in plain


def test_round_trip_all_fields_precision_and_no_patient_paths():
    original = record(complete_data())
    payload = dumps(original)
    assert loads(payload) == original
    assert b"PatientName" not in payload and b"path" not in payload
    assert b"__class__" not in payload and b"manual_pixel_spacing" not in payload


def test_manual_calculator_inputs_are_allowlisted_primary_values():
    """QH-1d: canonical values/origin/revision round-trip, no widget/source state."""
    data = replace(
        complete_data(),
        manual_calculator_inputs=(
            ManualCalculatorInput("rap", 8.0, revision=2),
            ManualCalculatorInput("lvot_d", 2.2),
        ),
    )
    payload = dumps(record(data))
    loaded = loads(payload)["data"]
    assert loaded.manual_calculator_inputs == data.manual_calculator_inputs
    assert b"sop_instance_uid" not in json.dumps(json.loads(payload)["data"]["manual_calculator_inputs"]).encode()

    wire = json.loads(payload)
    wire["data"]["manual_calculator_inputs"][0]["input_id"] = "not-an-input"
    with pytest.raises(MeasurementStorageError, match="invalid"):
        loads(json.dumps(wire).encode())
    wire = json.loads(payload)
    wire["data"]["manual_calculator_inputs"][0]["value"] = float("nan")
    with pytest.raises(MeasurementStorageError, match="invalid"):
        loads(json.dumps(wire, allow_nan=True).encode())


@pytest.mark.parametrize("uid", ["", "__default__", "__legacy__", "../../patient", "1.02.3", "a.b", "1." * 40])
def test_invalid_identity(uid):
    with pytest.raises(MeasurementStorageError, match="identity"):
        study_key(uid)


def test_local_namespace_distinct():
    assert len(study_key("local:" + "a" * 16)) == 64


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(schema_version=999),
        lambda r: r.update(revision=True),
        lambda r: r.update(extra="not allowed"),
        lambda r: r["data"].update(height_cm=float("nan")),
        lambda r: r["data"].update(height_source="unknown"),
        lambda r: r["data"].update(weight_kg=701),
        lambda r: r["data"].update(height_cm=170),  # unset must not carry a value
        lambda r: r["sources"][SOP].update(frames=-1),
        lambda r: r["sources"][SOP].update(spacing=[0, 0]),
        lambda r: r["sources"][SOP].update(path="patient.dcm"),
    ],
)
def test_untrusted_input_rejected(mutate):
    wire = json.loads(dumps(record()))
    mutate(wire)
    with pytest.raises(MeasurementStorageError):
        loads(json.dumps(wire).encode())


def test_duplicate_json_keys_and_depth_rejected():
    with pytest.raises(MeasurementStorageError):
        loads(b'{"format":"sonoforge.study-measurements","format":"x"}')
    with pytest.raises(MeasurementStorageError):
        loads(b"[" * 10000 + b"0" + b"]" * 10000)


@pytest.mark.parametrize("frame", [-1, 5, None])
def test_frame_bounds(frame):
    data = replace(complete_data(), contours=(replace(complete_data().contours[0], frame_index=frame),))
    with pytest.raises(MeasurementStorageError, match="source"):
        dumps(record(data))


def test_unknown_sop_and_ai_preview_rejected():
    data = complete_data()
    for contour in (
        replace(data.contours[0], sop_instance_uid="other"),
        replace(data.contours[0], review_pending=True),
    ):
        with pytest.raises(MeasurementStorageError):
            dumps(record(replace(data, contours=(contour,))))


def test_write_revision_conflict_and_delete(tmp_path):
    repo = MeasurementRepository(tmp_path / "measurements")
    try:
        assert repo.load(UID) is None
        first = repo.save(UID, complete_data(), SOURCES, 0)
        assert repo.load(UID) == first
        with pytest.raises(MeasurementStorageError, match="conflict"):
            repo.save(UID, complete_data(), SOURCES, 0)
        assert repo.save(UID, StudyMeasurementData(), SOURCES, 1)["revision"] == 2
        repo.delete(UID)
        assert repo.load(UID) is None
    finally:
        repo.close()


def test_failed_replace_leaves_last_committed_record(tmp_path, monkeypatch):
    repo = MeasurementRepository(tmp_path)
    first = repo.save(UID, complete_data(), SOURCES, 0)
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(OSError("synthetic failure")))
    try:
        with pytest.raises(OSError):
            repo.save(UID, StudyMeasurementData(), SOURCES, 1)
        assert repo.load(UID) == first
        assert not list(tmp_path.glob(".pending-*"))
    finally:
        repo.close()


def test_failed_file_fsync_leaves_last_committed_record(tmp_path, monkeypatch):
    """Fault matrix: write acknowledgement is withheld before replace/fsync completes."""
    repo = MeasurementRepository(tmp_path)
    first = repo.save(UID, complete_data(), SOURCES, 0)
    real_fsync = os.fsync
    calls = 0

    def fail_first_fsync(fd):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("synthetic fsync failure")
        return real_fsync(fd)

    monkeypatch.setattr(os, "fsync", fail_first_fsync)
    try:
        with pytest.raises(OSError):
            repo.save(UID, StudyMeasurementData(), SOURCES, 1)
        assert repo.load(UID) == first
        assert not list(tmp_path.glob(".pending-*"))
    finally:
        monkeypatch.setattr(os, "fsync", real_fsync)
        repo.close()


def test_denied_directory_fails_fast_without_retry_storm(tmp_path, monkeypatch):
    """An ACL-denied directory must fail the write at once.

    tempfile.mkstemp() retries TMP_MAX times on Windows because its
    PermissionError fallback trusts os.access(W_OK), which cannot see deny
    ACEs — stalling the writer for minutes. atomic_write makes one attempt.
    """
    import time

    repo = MeasurementRepository(tmp_path)
    first = repo.save(UID, complete_data(), SOURCES, 0)
    calls = 0
    real_open = os.open

    def _denied(path, *args, **kwargs):
        nonlocal calls
        calls += 1
        raise PermissionError(13, "denied")

    monkeypatch.setattr(os, "open", _denied)
    started = time.monotonic()
    try:
        with pytest.raises(PermissionError):
            repo.save(UID, StudyMeasurementData(), SOURCES, 1)
        assert time.monotonic() - started < 5
        assert calls == 1
        assert repo.load(UID) == first
        assert not list(tmp_path.glob(".pending-*"))
    finally:
        monkeypatch.setattr(os, "open", real_open)
        repo.close()


def test_quota_does_not_evict(tmp_path):
    repo = MeasurementRepository(tmp_path)
    first = repo.save(UID, StudyMeasurementData(), SOURCES, 0)
    repo.max_bytes = repo.size_bytes()
    try:
        with pytest.raises(MeasurementStorageError, match="quota"):
            repo.save(UID, complete_data(), SOURCES, 1)
        assert repo.load(UID) == first
    finally:
        repo.close()


@pytest.mark.parametrize("payload", [b"broken", b'{"format":"sonoforge.study-measurements","schema_version":999}'])
def test_corrupt_or_future_record_never_overwritten(tmp_path, payload):
    path = tmp_path / (study_key(UID) + ".json")
    path.write_bytes(payload)
    repo = MeasurementRepository(tmp_path)
    try:
        with pytest.raises(MeasurementStorageError):
            repo.save(UID, StudyMeasurementData(), SOURCES, 0)
        assert path.read_bytes() == payload
    finally:
        repo.close()


def test_process_lock_and_recovery_after_process_death(tmp_path):
    code = """import sys,time
from pathlib import Path
from echo_personal_tool.infrastructure.measurement_repository import MeasurementRepository
r=MeasurementRepository(Path(sys.argv[1])); r.acquire(); print("locked",flush=True); time.sleep(30)
"""
    child = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], stdout=subprocess.PIPE)
    repo = MeasurementRepository(tmp_path)
    try:
        assert child.stdout.readline().strip() == b"locked"
        with pytest.raises(MeasurementStorageError, match="busy"):
            repo.acquire()
        child.kill()
        child.wait(timeout=5)
        # The lock file is still present, but the OS lock is gone with the
        # process. Windows tears the dead process's handles (and its byte-range
        # lock) down asynchronously after wait() returns, so poll briefly
        # instead of asserting the very first attempt.
        deadline = time.monotonic() + 5.0
        while True:
            try:
                repo.acquire()
                break
            except MeasurementStorageError as exc:
                if "busy" not in str(exc) or time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)
        child.stdout.close()
        repo.close()


def test_temp_not_recovered_and_symlink_not_followed(tmp_path):
    repo = MeasurementRepository(tmp_path)
    (tmp_path / ".pending-crash.tmp").write_text("partial data")
    repo.acquire()
    assert not (tmp_path / ".pending-crash.tmp").exists()
    repo.close()
    target = tmp_path / "outside"
    target.write_text("untouched")
    try:
        (tmp_path / (study_key(UID) + ".json")).symlink_to(target)
    except OSError:
        pytest.skip("symlinks not permitted")
    with pytest.raises(MeasurementStorageError, match="unsafe_path"):
        repo.load(UID)
    assert target.read_text() == "untouched"


def test_posix_permissions(tmp_path):
    if os.name == "nt":
        pytest.skip("Windows uses profile ACL")
    repo = MeasurementRepository(tmp_path / "records")
    try:
        repo.save(UID, StudyMeasurementData(), SOURCES, 0)
        assert (repo.root.stat().st_mode & 0o777) == 0o700
        assert (repo.root / (study_key(UID) + ".json")).stat().st_mode & 0o777 == 0o600
    finally:
        repo.close()


def test_metrics_manual_clear_and_reset_precedence():
    store = StudyMeasurementSessionStore()
    store.fill_dicom_metrics(UID, 170, None)
    assert store.get(UID).height_source == "dicom"
    store.set_patient_metrics(UID, 180, None)
    store.fill_dicom_metrics(UID, 160, 80)
    assert store.get(UID).height_cm == 180
    assert store.get(UID).weight_kg is None
    assert store.get(UID).weight_source == "cleared"
    store.reset_measurements(UID)
    assert store.get(UID).height_cm == 180
    assert store.get(UID).weight_source == "cleared"
    assert store.get("1.2.99").height_cm is None


def test_manual_calculator_override_revision_and_reset_are_authoritative():
    store = StudyMeasurementSessionStore()
    assert store.set_manual_calculator_input(UID, "rap", 8.0)
    assert store.get(UID).manual_calculator_inputs == (ManualCalculatorInput("rap", 8.0),)
    assert store.set_manual_calculator_input(UID, "rap", 15.0)
    assert store.get(UID).manual_calculator_inputs == (ManualCalculatorInput("rap", 15.0, revision=2),)
    assert store.set_manual_calculator_input(UID, "rap", None)
    assert store.get(UID).manual_calculator_inputs == ()
    store.set_manual_calculator_input(UID, "lvot_d", 2.2)
    assert store.get(UID).has_measurements
    store.reset_measurements(UID)
    assert store.get(UID).manual_calculator_inputs == ()


def test_manual_rap_survives_restart_from_disk(tmp_path):
    """QH-1d: ручной RAP переживает рестарт — диск → fresh stores → пересчёт."""
    session = StudyMeasurementSessionStore()
    assert session.set_manual_calculator_input(UID, "rap", 8.0)
    repo = MeasurementRepository(tmp_path / "records")
    try:
        repo.save(UID, session.get(UID), SOURCES, 0)
    finally:
        repo.close()
    # Рестарт: новые инстансы видят только байты на диске.
    restarted = MeasurementRepository(tmp_path / "records")
    try:
        record = restarted.load(UID)
    finally:
        restarted.close()
    assert record is not None
    fresh_session = StudyMeasurementSessionStore()
    fresh_session.restore(UID, record["data"])
    assert fresh_session.get(UID).manual_calculator_inputs == (ManualCalculatorInput("rap", 8.0),)
    calc = CalculatorInputStore()
    calc.restore_manual(
        UID,
        {entry.input_id: entry.value for entry in fresh_session.get(UID).manual_calculator_inputs},
    )
    assert calc.manual(UID) == {"rap": 8.0}
    resolved = resolve_study_inputs(doppler=None, manual=calc.manual(UID))
    assert resolved["rap"].value == 8.0
    assert resolved["rap"].source == SOURCE_MANUAL
    # Три пересчёта TR Vmax меняют PASP, но RAP-override сохраняется.
    pasps = set()
    for vmax_cm_s in (280.0, 300.0, 320.0):
        dto = DopplerMeasurementDTO(
            peaks=(DopplerPeakMarker("TR Vmax", 100.0, -vmax_cm_s, "tr", "CW"),),
            intervals=(),
            traces=(),
        )
        recalc = resolve_study_inputs(doppler=compute(dto), manual=calc.manual(UID))
        assert recalc["rap"].value == 8.0
        assert recalc["rap"].source == SOURCE_MANUAL
        pasps.add(round(evaluate(recalc).result("pulmonary_pressure").output("pasp").value, 2))
    assert len(pasps) == 3


def test_snapshot_is_deep_and_restore_does_not_notify():
    events = []
    store = StudyMeasurementSessionStore(lambda *args: events.append(args))
    store.restore(UID, complete_data())
    assert events == []
    detached = store.snapshot(UID)
    detached.contours[0].points.append((99, 99))
    assert len(store.get(UID).contours[0].points) == 3
    store.set_patient_metrics(UID, 181, 78)
    assert len(events) == 1
    store.set_patient_metrics(UID, 181, 78)
    assert len(events) == 1


def test_frame_update_keeps_other_instance_legacy_doppler_contribution():
    """Instance A becomes frame-authoritative; instance B must stay in the aggregate."""
    peak_a = DopplerMeasurementDTO((DopplerPeakMarker("peak-a", 0, -70.0),), (), ())
    peak_b = DopplerMeasurementDTO((DopplerPeakMarker("peak-b", 1, -60.0),), (), ())
    store = StudyMeasurementSessionStore()
    store.restore(
        UID,
        replace(StudyMeasurementData(), doppler_by_instance=(("inst-a", peak_a), ("inst-b", peak_b))),
    )
    assert [m.label for m in store.get(UID).all_doppler_dto.peaks] == ["peak-a", "peak-b"]
    store.set_doppler_for_instance_frame(UID, "inst-a", 0, DopplerMeasurementDTO((), (), ()))
    aggregate = store.get(UID).all_doppler_dto
    assert [m.label for m in aggregate.peaks] == ["peak-b"]
    assert store.get(UID).doppler_by_instance == (("inst-b", peak_b),)


def _schema(name):
    from importlib.resources import files

    return json.loads(files("echo_personal_tool.resources").joinpath(name).read_text())


def test_current_schema_matches_codec():
    """The schema of the version this build writes must accept what it writes.

    QH-1b.1 introduced v3, QH-1b.2 slice 2 introduced v4; older schemas stay in
    the repository for the historical fixtures, but the round-trip is checked
    against the current one.
    """
    import jsonschema

    schema = _schema(f"measurement-storage-v{VERSION}.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(json.loads(dumps(record(complete_data()))), schema)


def test_v4_schema_contains_provenance_and_manual_calculator_inputs():
    """QH-1d: v4 explicitly admits manual inputs, never whole widget state."""
    import jsonschema

    schema = _schema("measurement-storage-v4.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    properties = schema["$defs"]["StudyMeasurementData"]["properties"]
    assert "result_provenance" in properties
    assert "manual_calculator_inputs" in properties
    assert "measurement_id" in schema["$defs"]["Contour"]["properties"]
    assert "ResultProvenance" in schema["$defs"]
    assert schema["$defs"]["ManualCalculatorInput"]["additionalProperties"] is False


def test_v3_schema_still_validates_a_v3_document():
    """A v3 payload from an older build keeps its own contract (no BSA fields yet)."""
    import jsonschema

    wire = json.loads(dumps(record(complete_data())))
    wire["schema_version"] = 3
    wire["data"].pop("manual_bsa_m2", None)
    wire["data"].pop("bsa_basis", None)
    wire["data"].pop("manual_calculator_inputs", None)
    wire["data"].pop("simpson_basis", None)
    wire["data"].pop("doppler_basis", None)
    wire["data"].pop("derived_snapshot", None)
    wire["data"].pop("calibration_by_instance", None)
    for item in wire["data"]["vessel_measurements"]:
        # v6: the named-artery site label did not exist in a v3 document.
        item.pop("label", None)
    schema = _schema("measurement-storage-v3.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(wire, schema)


def test_v4_schema_contains_bsa_provenance():
    """QH-1b.2 slice 2: the document can say which BSA normalised its results."""
    import jsonschema

    schema = _schema("measurement-storage-v4.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    data = schema["$defs"]["StudyMeasurementData"]
    assert "manual_bsa_m2" in data["properties"]
    assert "bsa_basis" in data["properties"]
    assert "BsaBasis" in schema["$defs"]
    # The document must not accept a wider manual BSA than the calculator editor.
    assert data["properties"]["manual_bsa_m2"]["anyOf"][1]["maximum"] == 4.0


def test_v3_schema_contains_provenance():
    """QH-1b.1: v3 schema must contain result_provenance and measurement_id fields."""
    import jsonschema

    schema = _schema("measurement-storage-v3.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    # Check that new fields are described
    assert "result_provenance" in schema["$defs"]["StudyMeasurementData"]["properties"]
    assert "measurement_id" in schema["$defs"]["Contour"]["properties"]
    assert "ResultProvenance" in schema["$defs"]


def _v1_document(data_wire: dict, *, schema_version: int = 1) -> bytes:
    """Build a version-1 document by hand: no semantics key, no identities."""
    return json.dumps(
        {
            "format": FORMAT,
            "schema_version": schema_version,
            "study_uid": UID,
            "revision": 1,
            "saved_at": datetime.now(_UTC).isoformat(),
            "sources": SOURCES,
            "data": data_wire,
        }
    ).encode()


V1_DOPPLER = {
    "peaks": [
        {"label": "TR Vmax", "time_ms": 10.0, "velocity_cm_s": 280.0},
        {"label": "TR Vmax", "time_ms": 20.0, "velocity_cm_s": 330.0},  # stale v1 append
    ],
    "intervals": [],
    "traces": [
        {"label": "AV VTI", "points": [[0.0, 0.0], [100.0, 100.0], [200.0, 0.0]]},
        {"label": "AV VTI", "points": [[300.0, 0.0], [400.0, 100.0], [500.0, 0.0]]},
    ],
}


def test_v1_dump_matches_v1_schema():
    """The v1 schema still describes exactly what a version-1 build wrote."""
    import jsonschema

    wire = json.loads(dumps(record(complete_data())))
    wire.pop("measurement_semantics_version")
    wire["schema_version"] = 1

    def strip(node, *, _is_root=True) -> None:
        if isinstance(node, dict):
            # Top-level revision must stay; only strip revision from nested measurement objects
            if not _is_root:
                node.pop("revision", None)
            node.pop("measurement_id", None)
            node.pop("mode", None)
            node.pop("doppler_mode", None)
            # Added after v1: freehand traces are stored unassisted.
            node.pop("unassisted", None)
            # QH-1b.1/QH-1d: fields added after v1.
            node.pop("result_provenance", None)
            node.pop("manual_calculator_inputs", None)
            # QH-1b.2 slice 2: new fields added in v4
            node.pop("manual_bsa_m2", None)
            node.pop("bsa_basis", None)
            # QH-1b.2 slices 3a–c: per-result bases added in v5
            node.pop("simpson_basis", None)
            node.pop("doppler_basis", None)
            node.pop("derived_snapshot", None)
            node.pop("calibration_by_instance", None)
            if "psv_cm_s" in node:
                # item 2/4: the named-artery site label arrived in v6.
                node.pop("label", None)
            for value in node.values():
                strip(value, _is_root=False)
        elif isinstance(node, list):
            for value in node:
                strip(value, _is_root=False)

    strip(wire)
    jsonschema.validate(wire, _schema("measurement-storage-v1.schema.json"))
    # ... and such a document loads and migrates to the current version.
    loaded = loads(json.dumps(wire).encode())
    assert loaded["schema_version"] == VERSION
    assert loaded["measurement_semantics_version"] == SEMANTICS_VERSION


def test_v1_document_with_stale_duplicates_migrates():
    """Defensive path: collapse the duplicates a version-1 reader kept hiding."""
    payload = _v1_document({"doppler_by_instance": [[SOP, V1_DOPPLER]]})

    loaded = loads(payload)

    assert loaded["schema_version"] == VERSION
    assert loaded["measurement_semantics_version"] == SEMANTICS_VERSION
    migrated_dto = loaded["data"].doppler_by_instance[0][1]
    # Version 1 displayed and merged only the newest marker of a label.
    assert [(marker.label, marker.velocity_cm_s) for marker in migrated_dto.peaks] == [("TR Vmax", 330.0)]
    # Multi-beat traces stay repeats and become explicit version-2 measurements.
    assert [trace.label for trace in migrated_dto.traces] == ["AV VTI", "AV VTI"]
    assert len({trace.measurement_id for trace in migrated_dto.traces}) == 2
    assert all(trace.measurement_id for trace in migrated_dto.traces)


def test_repeated_measurements_round_trip_and_ambiguous_duplicates_rejected():
    peak = DopplerPeakMarker("TR Vmax", 10.0, 280.0, measurement_id="a")
    second = DopplerPeakMarker("TR Vmax", 20.0, 330.0, measurement_id="b")
    data = replace(
        complete_data(),
        doppler_by_instance=((SOP, DopplerMeasurementDTO(peaks=(peak, second), intervals=(), traces=())),),
        doppler_by_instance_frame=(),
    )

    loaded = loads(dumps(record(data)))

    assert loaded["data"].doppler_by_instance[0][1].peaks == (peak, second)
    # A legacy marker without an identity may coexist with one new measurement
    # of the same parameter: they are two measurements, not an ambiguity.
    with_legacy = replace(
        data,
        doppler_by_instance=(
            (SOP, DopplerMeasurementDTO(peaks=(replace(peak, measurement_id=""), second), intervals=(), traces=())),
        ),
    )
    assert loads(dumps(record(with_legacy)))["data"].doppler_by_instance[0][1].peaks == (
        replace(peak, measurement_id=""),
        second,
    )
    # Two identity-less markers of one label are an ambiguity the merge cannot
    # resolve, so the codec refuses them instead of guessing.
    without_ids = replace(
        data,
        doppler_by_instance=(
            (
                SOP,
                DopplerMeasurementDTO(
                    peaks=(replace(peak, measurement_id=""), replace(second, measurement_id="")),
                    intervals=(),
                    traces=(),
                ),
            ),
        ),
    )
    with pytest.raises(MeasurementStorageError, match="invalid"):
        dumps(record(without_ids))
    # A duplicated identity is the same measurement arriving twice: also refused.
    with pytest.raises(MeasurementStorageError, match="invalid"):
        dumps(
            record(
                replace(
                    data,
                    doppler_by_instance=((SOP, DopplerMeasurementDTO(peaks=(peak, peak), intervals=(), traces=())),),
                )
            )
        )


def test_future_semantics_version_is_read_blocked():
    wire = json.loads(dumps(record()))
    wire["measurement_semantics_version"] = SEMANTICS_VERSION + 1
    with pytest.raises(MeasurementStorageError, match="version"):
        loads(json.dumps(wire).encode())


def test_v3_migrates_without_inventing_manual_calculator_inputs():
    wire = json.loads(dumps(record(complete_data())))
    wire["schema_version"] = 3
    wire["data"].pop("manual_calculator_inputs")

    migrated = loads(json.dumps(wire).encode())

    assert migrated["schema_version"] == VERSION
    assert migrated["data"].manual_calculator_inputs == ()


def test_migrate_is_idempotent_for_current_documents():
    current = loads(dumps(record(complete_data())))
    assert migrate(current) is current


def test_manual_doppler_heart_rate_survives_disk_round_trip(tmp_path):
    from echo_personal_tool.domain.calculations.doppler_metrics import compute
    from echo_personal_tool.domain.models.doppler import DopplerIntervalMarker

    dto = DopplerMeasurementDTO((), (DopplerIntervalMarker("RR", 100.0, 900.0, "cycle-1"),), ())
    data = StudyMeasurementData(
        doppler_by_instance=((SOP, dto),),
        doppler_by_instance_frame=((SOP, 2, dto),),
    )
    repo = MeasurementRepository(tmp_path / "measurements")
    try:
        repo.save(UID, data, SOURCES, 0)
        restored = repo.load(UID)["data"]
    finally:
        repo.close()

    assert restored == data
    assert compute(restored.doppler_by_instance_frame[0][-1]).heart_rate_bpm == pytest.approx(75.0)


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory fsync; Windows uses a different durability boundary")
def test_directory_fsync_failure_after_replace_is_not_an_ack(tmp_path, monkeypatch):
    import errno
    import stat

    repo = MeasurementRepository(tmp_path)
    first = repo.save(UID, complete_data(), SOURCES, 0)
    real_fsync = os.fsync

    def fail_directory(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError(errno.EIO, "synthetic directory fsync failure")
        return real_fsync(fd)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(os, "fsync", fail_directory)
            with pytest.raises(OSError) as error:
                repo.save(UID, StudyMeasurementData(), SOURCES, first["revision"])
            assert error.value.errno == errno.EIO
        # Replace already happened. Never claim that the old bytes survived or
        # that visibility is proof of durability after a directory-fsync failure.
        observed = repo.load(UID)
        assert observed["revision"] == 2 and observed["data"] == StudyMeasurementData()
        assert not list(tmp_path.glob(".pending-*"))
        with pytest.raises(MeasurementStorageError, match="conflict"):
            repo.save(UID, complete_data(), SOURCES, 1)
        assert repo.save(UID, complete_data(), SOURCES, observed["revision"])["revision"] == 3
    finally:
        repo.close()


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory fsync")
def test_write_sync_order_and_directory_fd_closed(tmp_path, monkeypatch):
    import stat

    events = []
    directories = []
    real_fsync, real_replace, real_close = os.fsync, os.replace, os.close

    def sync(fd):
        directory = stat.S_ISDIR(os.fstat(fd).st_mode)
        events.append("directory" if directory else "file")
        if directory:
            directories.append(fd)
        return real_fsync(fd)

    def replace_file(*args):
        events.append("replace")
        return real_replace(*args)

    def close_fd(fd):
        if fd in directories:
            events.append("close-directory")
        return real_close(fd)

    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(os, "replace", replace_file)
    monkeypatch.setattr(os, "close", close_fd)
    MeasurementRepository.atomic_write(tmp_path / "export.json", b"synthetic")
    assert events == ["file", "replace", "directory", "close-directory"]
    with pytest.raises(OSError):
        os.fstat(directories[0])


def test_submillimeter_caliper_precision_roundtrip_and_legacy_default():
    data = complete_data()
    measurement = replace(data.linear_measurements[0], label="Dist1", submillimeter=True)
    payload = dumps(record(replace(data, linear_measurements=(measurement,))))
    restored = loads(payload)["data"].linear_measurements[0]
    assert restored.submillimeter is True
    assert restored.millimeter_length == measurement.millimeter_length
    assert restored.display_text().endswith("5.1 mm")
    ordinary = dumps(record(data))
    assert b"submillimeter" not in ordinary
    assert loads(ordinary)["data"].linear_measurements[0].submillimeter is False


@pytest.mark.parametrize("invalid", [1, "true", None, []])
def test_submillimeter_precision_rejects_non_boolean_json(invalid):
    payload = json.loads(dumps(record(complete_data())))
    payload["data"]["linear_measurements"][0]["submillimeter"] = invalid
    with pytest.raises(MeasurementStorageError):
        loads(json.dumps(payload).encode())


def test_mmode_partial_and_manual_provenance_survive_save_and_instance_switch():
    roi = DopplerSpectrogramRoi(1, 2, 100, 80)
    partial = MmodeCalibrationState(roi, vertical_mm_per_pixel=0.2, depth_from_dicom_tags=True)
    manual = MmodeCalibrationState(roi, 0.4, 2.0, time_from_dicom_tags=True)
    store = StudyMeasurementSessionStore()
    store.set_mmode_calibration(UID, SOP, partial)
    store.set_mmode_calibration(UID, "1.2.3.5", manual)
    store.set_instance_mmode_time(UID, SOP, 3.0)
    store.set_instance_mmode_time(UID, "1.2.3.5", 2.0)
    sources = {**SOURCES, "1.2.3.5": {"fingerprint": "b" * 64, "frames": 5, "spacing": [0.5, 0.6]}}
    saved = {**record(store.snapshot(UID)), "sources": sources}
    loaded = loads(dumps(saved))["data"]
    restored = StudyMeasurementSessionStore()
    restored.restore(UID, loaded)
    assert restored.get_mmode_calibration(UID, SOP) == partial
    assert restored.get_mmode_calibration(UID, "1.2.3.5") == manual
    restored.activate_instance(UID, SOP)
    assert restored.get(UID).mmode_time_per_pixel_ms == 3.0
    restored.activate_instance(UID, "1.2.3.5")
    assert restored.get(UID).mmode_time_per_pixel_ms == 2.0
    assert not restored.get_mmode_calibration(UID, "1.2.3.5").is_dicom_trusted()


def test_burned_ecg_strip_round_trips_and_stays_off_the_wire_when_absent():
    """А.5 (#643): the located strip persists inside the strain record."""
    strain = complete_data().strain
    assert strain is not None
    with_strip = replace(strain, burned_ecg_strip=(172, 189, 40, 280))
    payload = dumps(record(replace(complete_data(), strain=with_strip)))
    loaded = loads(payload)["data"]
    assert loaded.strain.burned_ecg_strip == (172, 189, 40, 280)

    plain = dumps(record(complete_data()))
    assert b"burned_ecg_strip" not in plain


def test_la_strain_round_trips_and_stays_off_the_wire_when_absent():
    """А.6 (#644): the LA strain phases persist inside the strain record."""
    strain = complete_data().strain
    assert strain is not None
    with_la = replace(
        strain,
        la_strain_by_view=(("A4C", 25.0, 15.0, 12.0), ("A2C", 27.0, None, 10.0)),
        la_reservoir_pct=26.0,
        la_conduit_pct=15.0,
        la_booster_pct=11.0,
    )
    payload = dumps(record(replace(complete_data(), strain=with_la)))
    loaded = loads(payload)["data"]
    assert loaded.strain.la_strain_by_view == (("A4C", 25.0, 15.0, 12.0), ("A2C", 27.0, None, 10.0))
    assert loaded.strain.la_reservoir_pct == 26.0
    assert loaded.strain.la_conduit_pct == 15.0
    assert loaded.strain.la_booster_pct == 11.0

    plain = dumps(record(complete_data()))
    assert b"la_strain_by_view" not in plain


def test_rv_strain_round_trips_and_stays_off_the_wire_when_absent():
    """А.7 (#645): the RV free-wall GLS persists inside the strain record."""
    strain = complete_data().strain
    assert strain is not None
    with_rv = replace(
        strain,
        rv_strain_by_view=(("A4C", -20.0), ("A2C", -24.0)),
        rv_gls_pct=-22.0,
    )
    payload = dumps(record(replace(complete_data(), strain=with_rv)))
    loaded = loads(payload)["data"]
    assert loaded.strain.rv_strain_by_view == (("A4C", -20.0), ("A2C", -24.0))
    assert loaded.strain.rv_gls_pct == -22.0

    plain = dumps(record(complete_data()))
    assert b"rv_strain_by_view" not in plain


def test_layered_strain_round_trips_and_stays_off_the_wire_when_absent():
    """А.8 (#646): per-layer GLS and the transmural gradient persist."""
    strain = complete_data().strain
    assert strain is not None
    with_layers = replace(
        strain,
        layer_gls_by_view=(("A4C", -18.0, -14.0, None), ("A2C", -20.0, None, -10.0)),
        layer_mid_pct=-14.0,
        layer_epi_pct=-10.0,
        layer_gradient_pp=8.0,
    )
    payload = dumps(record(replace(complete_data(), strain=with_layers)))
    loaded = loads(payload)["data"]
    assert loaded.strain.layer_gls_by_view == (("A4C", -18.0, -14.0, None), ("A2C", -20.0, None, -10.0))
    assert loaded.strain.layer_mid_pct == -14.0
    assert loaded.strain.layer_epi_pct == -10.0
    assert loaded.strain.layer_gradient_pp == 8.0

    plain = dumps(record(complete_data()))
    assert b"layer_gls_by_view" not in plain
    assert b"layer_gradient_pp" not in plain


def test_stress_echo_scoring_round_trips_and_stays_off_the_wire_when_absent():
    """А.11 (#649): the WMSI scoring persists inside the measurement record."""
    strain = complete_data().strain
    assert strain is not None
    with_stress = replace(
        complete_data(),
        stress_echo=StressEchoAssessment(
            rest=StressEchoScoring(scores={3: 1, 9: 1, 15: 2}),
            stress=StressEchoScoring(scores={3: 3, 9: 1, 15: 2}),
        ),
    )
    payload = dumps(record(with_stress))
    loaded = loads(payload)["data"]
    assert loaded.stress_echo is not None
    assert loaded.stress_echo.rest.scores == {3: 1, 9: 1, 15: 2}
    assert loaded.stress_echo.stress.scores == {3: 3, 9: 1, 15: 2}
    assert loaded.stress_echo.worsened_segments() == (3,)
    assert loaded.stress_echo.verdict_code() == "ischaemia"

    plain = dumps(record(complete_data()))
    assert b"stress_echo" not in plain


def test_stress_echo_session_store_replaces_whole_and_clears():
    """А.11 (#649): the newest scoring wins whole; None clears (honest reset)."""
    store = StudyMeasurementSessionStore()
    assessment = StressEchoAssessment(rest=StressEchoScoring(scores={3: 1}))
    store.set_stress_echo("study-1", assessment)
    assert store.get("study-1").stress_echo is assessment
    replacement = StressEchoAssessment(stress=StressEchoScoring(scores={3: 2}))
    store.set_stress_echo("study-1", replacement)
    stored = store.get("study-1").stress_echo
    assert stored.rest.scores == {} and stored.stress.scores == {3: 2}
    store.set_stress_echo("study-1", None)
    assert store.get("study-1").stress_echo is None


# ── envelope and decode stages (audit 2026-12: loads 43, _decode 40) ────────
# Every case pins one stage of ``loads`` or one branch of ``_decode`` so an
# extraction that widens a key set, reorders a check or drops a guard fails
# here instead of admitting a malformed document into a patient study.


def _payload(changes=None, *, drop=()):
    """A real encoded document with individual envelope fields replaced.

    The encoder validates too, so the envelope is re-serialised from its JSON
    form: this is the only way to hand ``loads`` a shape a broken writer - not a
    broken reader - would produce.
    """
    document = json.loads(dumps(record()))
    for key in drop:
        document.pop(key, None)
    document.update(changes or {})
    return json.dumps(document).encode("utf-8")


def _code(payload):
    with pytest.raises(MeasurementStorageError) as caught:
        loads(payload)
    return caught.value.code


def test_oversized_payload_is_a_limit_before_parsing():
    assert _code(b"x" * (MAX_DOCUMENT_BYTES + 1)) == "limit"


def test_payload_must_be_json_utf8_and_without_duplicate_keys():
    assert _code(b"\xff\xfe not json") == "invalid"
    assert _code(b"[]") == "invalid"
    duplicated = b'{"format": "' + FORMAT.encode() + b'", "format": "' + FORMAT.encode() + b'"}'
    assert _code(duplicated) == "invalid"


def test_json_depth_and_string_budget_are_bounded():
    deep = b'{"format": ' + b"[" * 40 + b"]" * 40 + b"}"
    assert _code(deep) in {"limit", "invalid"}
    assert _code(json.dumps({"n": 1e400}).encode() if False else b'{"n": 1e400}') == "invalid"


def test_format_identity_is_required():
    assert _code(_payload({"format": "other"})) == "invalid"
    assert _code(_payload(drop=("format",))) == "invalid"


@pytest.mark.parametrize("version", [0, VERSION + 1, "7", 7.0, None, True])
def test_schema_version_must_be_an_integer_in_the_supported_range(version):
    assert _code(_payload({"schema_version": version})) == "version"


def test_missing_required_keys_are_invalid_but_optional_author_keys_are_not():
    assert _code(_payload(drop=("sources",))) == "invalid"
    assert _code(_payload(drop=("revision",))) == "invalid"
    assert _code(_payload(drop=("measurement_semantics_version",))) == "invalid"


def test_unknown_extra_keys_are_rejected_and_version_one_has_no_extras():
    assert _code(_payload({"unexpected": 1})) == "invalid"
    version_one = json.loads(_payload({"schema_version": 1}))
    version_one.pop("measurement_semantics_version")
    version_one["created_by"] = "a" * 32
    assert _code(json.dumps(version_one).encode()) == "invalid"


@pytest.mark.parametrize("author", ["", "A" * 32, "a" * 31, "a" * 33, "g" * 32, 5])
def test_author_ids_are_optional_but_strictly_shaped(author):
    assert _code(_payload({"created_by": author})) == "invalid"


def test_a_valid_author_id_round_trips():
    loaded = loads(_payload({"created_by": "a" * 32, "updated_by": "b" * 32}))
    assert loaded["created_by"] == "a" * 32


def test_semantics_version_is_validated_only_from_version_two():
    assert _code(_payload({"measurement_semantics_version": SEMANTICS_VERSION + 1})) == "version"
    assert _code(_payload({"measurement_semantics_version": 0})) == "version"


def test_study_uid_must_be_dicom_or_local_media_identity():
    assert _code(_payload({"study_uid": "not a uid"})) == "identity"
    assert _code(_payload({"study_uid": "local:" + "A" * 16})) == "identity"
    assert _code(_payload({"study_uid": 5})) == "invalid"  # a non-string UID fails earlier
    local = loads(_payload({"study_uid": "local:" + "a" * 16}))
    assert local["study_uid"] == "local:" + "a" * 16


@pytest.mark.parametrize("revision", [0, -1, "1", 1.0, True])
def test_revision_is_a_positive_integer(revision):
    assert _code(_payload({"revision": revision})) == "invalid"


def test_saved_at_needs_a_timezone_aware_iso_timestamp():
    assert _code(_payload({"saved_at": "2026-12-13T10:00:00"})) == "invalid"
    assert _code(_payload({"saved_at": "not-a-date"})) == "invalid"
    assert loads(_payload({"saved_at": "2026-12-13T10:00:00+00:00"}))["saved_at"].endswith("+00:00")


def test_sources_must_be_a_bounded_mapping():
    assert _code(_payload({"sources": []})) == "invalid"
    assert _code(_payload({"sources": {f"1.2.{i}": SOURCES[SOP] for i in range(10001)}})) == "invalid"


@pytest.mark.parametrize("uid", ["", "x" * 257])
def test_source_keys_are_non_empty_bounded_strings(uid):
    assert _code(_payload({"sources": {uid: SOURCES[SOP]}})) == "source"


def test_source_entries_have_an_exact_key_set():
    broken = dict(SOURCES[SOP])
    broken.pop("spacing")
    assert _code(_payload({"sources": {SOP: broken}})) == "source"
    extra = dict(SOURCES[SOP], extra=1)
    assert _code(_payload({"sources": {SOP: extra}})) == "source"


@pytest.mark.parametrize(
    "field,value",
    [
        ("fingerprint", "a" * 63),
        ("fingerprint", "A" * 64),
        ("frames", 0),
        ("frames", -1),
        ("frames", "5"),
        ("frames", 5.0),
        ("spacing", [0.5]),
        ("spacing", [0.5, 0.5, 0.5]),
        ("spacing", [0.0, 0.5]),
        ("spacing", [-0.5, 0.5]),
        ("spacing", ["0.5", 0.5]),
    ],
)
def test_source_fields_are_typed_and_positive(field, value):
    broken = dict(SOURCES[SOP], **{field: value})
    assert _code(_payload({"sources": {SOP: broken}})) == "source"


def test_a_non_string_fingerprint_fails_as_invalid_not_as_source():
    broken = dict(SOURCES[SOP], fingerprint=5.5)
    assert _code(_payload({"sources": {SOP: broken}})) == "invalid"


def test_null_spacing_is_accepted():
    assert loads(_payload({"sources": {SOP: dict(SOURCES[SOP], spacing=None)}}))["sources"][SOP]["spacing"] is None


def test_imt_lineage_must_point_at_the_document_study():
    payload = loads(_payload())
    assert payload["data"].imt_measurements == ()


def _raw_payload(**changes):
    """Bypass the encoder to inject shapes a well-formed writer would never emit."""
    document = json.loads(dumps(record()))
    document.update(changes)
    return json.dumps(document).encode("utf-8")


def test_malformed_data_shapes_never_reach_validation():
    for data in ({"contours": "not a list"}, [], {"contours": [{}]}, {"contours": None}):
        assert _code(_raw_payload(data=data)) == "invalid"


def test_an_empty_data_object_decodes_to_defaults():
    """Every field of the model has a default, so ``{}`` is a valid empty study."""
    assert loads(_raw_payload(data={}))["data"] == StudyMeasurementData()


def test_unexpected_type_errors_become_invalid():
    assert _code(_raw_payload(data={"height_cm": "170"})) == "invalid"
    assert _code(_raw_payload(data={"height_cm": True})) == "invalid"


# ── _decode branches ────────────────────────────────────────────────────────


def test_union_tries_each_member_and_reports_invalid_when_all_fail():
    assert measurement_codec._decode(None, int | None) is None
    assert measurement_codec._decode(5, int | None) == 5
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode("5", int | None)


def test_none_hint_accepts_only_null():
    assert measurement_codec._decode(None, type(None)) is None
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode(0, type(None))


def test_variable_and_fixed_length_sequences_are_distinguished():
    assert measurement_codec._decode([1, 2], tuple[int, ...]) == (1, 2)
    assert measurement_codec._decode([1, 2], list[int]) == [1, 2]
    assert measurement_codec._decode([1, "a"], tuple[int, str]) == (1, "a")
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode([1], tuple[int, str])
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode((1, 2), tuple[int, ...])  # JSON never yields tuples


def test_dictionary_hints_rebuild_integer_keys_from_numeric_strings():
    assert measurement_codec._decode({"3": 4}, dict[int, int]) == {3: 4}
    # ``int()`` accepts leading zeros, so they are normalised rather than rejected.
    assert measurement_codec._decode({"03": 4}, dict[int, int]) == {3: 4}
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode({"a": 4}, dict[int, int])
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode({"3.5": 4}, dict[int, int])
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode([], dict[int, int])
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode({"3": "4"}, dict[int, int])


def test_unknown_hints_and_wrong_scalars_are_invalid():
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode(1, object)
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode(True, int)  # bool is not an int on the wire
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode(1, bool)
    assert measurement_codec._decode(True, bool) is True
    assert measurement_codec._decode("x", str) == "x"


def test_floats_accept_integers_but_reject_non_finite_values():
    assert measurement_codec._decode(2, float) == 2.0
    assert isinstance(measurement_codec._decode(2, float), float)
    for value in (float("nan"), float("inf"), "2", True):
        with pytest.raises(MeasurementStorageError):
            measurement_codec._decode(value, float)


def test_enum_hints_convert_and_reject_unknown_values():
    assert measurement_codec._decode("spectral", DopplerKind) is DopplerKind.SPECTRAL
    with pytest.raises(ValueError):
        measurement_codec._decode("parsec", DopplerKind)


# ── decode-stage boundaries that the envelope tests cannot reach ─────────────


def _imt_document():
    """A real, encoder-accepted IMT document built from a synthetic phantom."""
    import numpy as np

    from echo_personal_tool.application.imt import propose_imt
    from echo_personal_tool.domain.models.calibration import CalibrationContext
    from echo_personal_tool.domain.models.imt import ImtPolicy, ImtSource
    from echo_personal_tool.infrastructure.measurement_codec import SEMANTICS_VERSION

    image = np.full((64, 96), 10.0)
    image[20:23] = 140
    image[23:28] = 40
    image[28:] = 220
    source = ImtSource(
        "1.2.3",
        "sop",
        1,
        2,
        10,
        "R",
        "operator_selected",
        CalibrationContext((0.1, 0.2), source="PixelSpacing"),
        (0, 0, 96, 64),
    )
    draft = propose_imt(image, source, ImtPolicy(0.3, 1.5, 0.75, 0.05), lumen_y=20, adventitia_y=28)
    return dict(
        format=FORMAT,
        schema_version=VERSION,
        measurement_semantics_version=SEMANTICS_VERSION,
        study_uid="1.2.3",
        revision=1,
        saved_at="2026-11-13T00:00:00+00:00",
        sources={"sop": dict(fingerprint="a" * 64, frames=10, spacing=[0.1, 0.2])},
        data=StudyMeasurementData(imt_measurements=(draft,)),
    )


def test_a_valid_imt_document_round_trips():
    assert loads(dumps(_imt_document()))["data"].imt_measurements


def test_a_foreign_imt_lineage_is_a_source_error():
    """An IMT entry carries its own study UID; a foreign one must not ride along."""
    foreign = dict(_imt_document(), study_uid="1.2.9")
    with pytest.raises(MeasurementStorageError) as caught:
        dumps(foreign)  # the writer re-reads its own output
    assert caught.value.code == "source"


def test_decode_rejects_keys_outside_the_declared_dataclass():
    """An unknown field is a decode error, not a constructor TypeError.

    ``loads`` would convert the latter to ``invalid`` anyway, so this asserts the
    codec's own guard rather than the outer safety net.
    """
    from echo_personal_tool.domain.models.calibration import CalibrationRegion

    clean = {"x0": 0, "x1": 10, "y0": 0, "y1": 10}
    assert measurement_codec._decode(clean, CalibrationRegion) == CalibrationRegion(0, 10, 0, 10)
    with pytest.raises(MeasurementStorageError) as caught:
        measurement_codec._decode(dict(clean, bogus=1), CalibrationRegion)
    assert caught.value.code == "invalid"
    # A missing field without a default is equally invalid.
    with pytest.raises(MeasurementStorageError):
        measurement_codec._decode({"x0": 0}, CalibrationRegion)


def test_decode_union_order_decides_the_reported_type():
    """``int | float`` keeps 3 as an int, while ``float | int`` widens it to 3.0."""
    assert measurement_codec._decode(3, int | float) == 3
    assert isinstance(measurement_codec._decode(3, int | float), int)
    widened = measurement_codec._decode(3, float | int)
    assert widened == 3.0 and isinstance(widened, float)


def test_ar_pht_slope_endpoints_round_trip() -> None:
    legacy = DopplerIntervalMarker("AR PHT", 100, 500, measurement_id="legacy")
    slope = replace(legacy, measurement_id="slope", start_velocity_cm_s=-400.0, end_velocity_cm_s=-300.0)
    dto = DopplerMeasurementDTO((), (legacy, slope), ())
    data = StudyMeasurementData(doppler_by_instance=((SOP, dto),))
    payload = dumps(record(data))
    assert payload.count(b'"start_velocity_cm_s"') == 1
    assert payload.count(b'"end_velocity_cm_s"') == 1
    assert loads(payload)["data"].doppler_by_instance[0][1] == dto
