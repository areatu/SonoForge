"""Sentinel-based regression checks of demographic/DICOM logging boundaries.

phi_text_detector detects pixel geometry, not text content: using it on logs
would give false assurance. These checks inspect formatted text AND LogRecords
(including exception/stack data) with known synthetic PHI instead. This is not
a guarantee about arbitrary raw third-party logs or all clinical free text.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
from pydicom.dataset import Dataset

from echo_personal_tool.infrastructure.dicom_metadata_mapper import map_patient_demographics
from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure
from echo_personal_tool.presentation.window.focus_surfaces import focus_demographics

pytestmark = pytest.mark.security

PHI = ("AuditPatient^Sentinel", "AUDIT-PATIENT-ID-739", "19730519", "1.2.826.0.1.3680043.10.739")


def assert_no_phi(caplog):
    text = caplog.text + repr([(r.msg, r.args, r.exc_info, r.stack_info) for r in caplog.records])
    for sentinel in PHI:
        assert sentinel not in text


def test_demographic_mapping_does_not_log_patient_fields(caplog):
    dataset = Dataset()
    dataset.PatientName, dataset.PatientID, dataset.PatientBirthDate, dataset.StudyInstanceUID = PHI
    dataset.StudyDate = "20261212"
    with caplog.at_level(logging.DEBUG):
        patient = map_patient_demographics(dataset)
    assert patient.patient_id == PHI[1]
    assert "AuditPatient" in patient.name
    assert_no_phi(caplog)


@pytest.mark.parametrize("error_type", [OSError, ValueError, RuntimeError])
def test_demographic_read_failure_logs_only_static_context(caplog, monkeypatch, tmp_path, error_type):
    def fail_read(path):
        raise error_type(" ".join(PHI) + str(path))

    monkeypatch.setattr("echo_personal_tool.application.dicom_io.read_patient_demographics", fail_read)
    instance = SimpleNamespace(sop_instance_uid=PHI[3], path=tmp_path / PHI[1], media_format="dicom")
    window = SimpleNamespace(_focus_demographics_cache={})
    with caplog.at_level(logging.DEBUG):
        assert focus_demographics(window, instance) is None
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert record.getMessage() == f"operation=patient.demographics code=io error_type={error_type.__name__}"
    assert record.exc_info is None
    assert record.stack_info is None
    assert_no_phi(caplog)


@pytest.mark.parametrize("operation", ["dicom.decode", "dicom.session", "patient.demographics"])
def test_boundary_never_formats_exception_or_custom_class(caplog, operation):
    def forbidden_str(self):
        pytest.fail("PHI-bearing exceptions must never be formatted")

    error_type = type(PHI[1], (ValueError,), {"__str__": forbidden_str})
    with caplog.at_level(logging.DEBUG):
        log_boundary_failure(logging.getLogger(__name__), operation, error_type(*PHI))
    assert len(caplog.records) == 1
    assert caplog.records[0].getMessage() == f"operation={operation} code=unexpected error_type=ValueError"
    assert caplog.records[0].exc_info is None
    assert_no_phi(caplog)
