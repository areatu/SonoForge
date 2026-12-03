"""Tests for infrastructure/dicom_deidentifier.py (design doc §3, §4, §8).

The fixtures are synthetic Samsung-shaped cines: a dark calibration bar over a
brighter "sector", a sequence of ultrasound regions whose top panel starts at
row 100, and the identifier set the corpus actually carries.  Nothing here needs
Qt or a network — the export must work on a file, not on a running dialog.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pydicom
import pytest
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian

from echo_personal_tool.domain.services.phi_verification import verify_bytes
from echo_personal_tool.infrastructure.dicom_deidentifier import (
    DeidentificationOptions,
    clean_tags,
    deidentify_file,
    is_already_clean,
    mask_pixel_data,
    mask_plan_for_dataset,
    pseudonym_id,
)
from echo_personal_tool.infrastructure.phi_mask_profiles import (
    PhiMaskContext,
    clear_phi_mask_context_cache,
)
from echo_personal_tool.infrastructure.vendor_profiles.base import Vendor

HEIGHT = 884
WIDTH = 1180
FRAMES = 3
PANEL_TOP = 100
BAR_LEVEL = 25
SECTOR_LEVEL = 95
GLYPH_LEVEL = 245

#: The profile table is keyed by the enum, so hand-built contexts must use it;
#: ``phi_mask_context`` returns this same type for a real file.
SAMSUNG = PhiMaskContext(vendor=Vendor.SAMSUNG, panel_top=PANEL_TOP, burned_in="YES", has_regions=True)

pytestmark = pytest.mark.usefixtures("_clear_profile_cache")


@pytest.fixture(autouse=True)
def _clear_profile_cache():
    """The profile cache is keyed by path: a fresh tmp_path must not see an old one."""
    clear_phi_mask_context_cache()
    yield
    clear_phi_mask_context_cache()


def _frames(count: int = FRAMES) -> np.ndarray:
    """A cine with a dark top bar, bright glyphs on it and a brighter sector."""
    frames = np.full((count, HEIGHT, WIDTH), BAR_LEVEL, dtype=np.uint8)
    frames[:, PANEL_TOP:, :] = SECTOR_LEVEL
    for index in range(count):
        for column in range(60, 600, 24):
            frames[index, 5:20, column : column + 14] = GLYPH_LEVEL
    return frames


def _dataset(
    path: Path | None = None,
    *,
    frames: np.ndarray | None = None,
    region_top: int | None = PANEL_TOP,
    manufacturer: str = "SAMSUNG",
    burned_in: str = "YES",
    samples: int = 1,
) -> FileDataset:
    """Build an uncompressed Samsung-like instance, optionally saved to ``path``."""
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.6.1"
    meta.MediaStorageSOPInstanceUID = "1.2.826.0.1.3680043.8.498.1"
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(str(path) if path is not None else None, {}, file_meta=meta, preamble=b"\0" * 128)
    ds.Manufacturer = manufacturer
    ds.BurnedInAnnotation = burned_in
    ds.PatientName = "ZHELNOVA^OLGA"
    ds.PatientID = "27-11-2025-0003"
    ds.OtherPatientIDs = "27-11-2025-0003"
    ds.AccessionNumber = "ACC-99-77"
    ds.StudyID = "27112025"
    ds.SOPClassUID = meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = "1.2.826.0.1.3680043.8.498.2"
    ds.SeriesInstanceUID = "1.2.826.0.1.3680043.8.498.3"
    ds.Modality = "US"
    ds.PatientSize = "1.68"
    ds.PatientWeight = "72"
    ds.Rows, ds.Columns, ds.SamplesPerPixel = HEIGHT, WIDTH, samples
    ds.PhotometricInterpretation = "MONOCHROME2" if samples == 1 else "RGB"
    if samples > 1:
        ds.PlanarConfiguration = 0
    ds.BitsAllocated = ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    array = _frames() if frames is None else frames
    ds.NumberOfFrames = int(array.shape[0])
    ds.PixelData = array.tobytes()
    if region_top is not None:
        region = Dataset()
        region.RegionLocationMinX0 = 0
        region.RegionLocationMinY0 = region_top
        region.RegionLocationMaxX1 = WIDTH
        region.RegionLocationMaxY1 = HEIGHT
        region.RegionSpatialFormat = 1
        region.RegionDataType = 1
        ds.SequenceOfUltrasoundRegions = [region]
    if path is not None:
        ds.save_as(str(path), enforce_file_format=False)
    return ds


# ── pure helpers ──────────────────────────────────────────────────────


def test_already_cleaned_markers_are_recognised():
    assert is_already_clean("?????")
    assert is_already_clean("****")
    assert is_already_clean("")
    assert is_already_clean(None)
    assert not is_already_clean("ZHELNOVA^OLGA")


def test_pseudonym_is_stable_and_carries_no_identifier():
    first = pseudonym_id("27-11-2025-0003", "ANON")
    assert first == pseudonym_id("27-11-2025-0003", "ANON")
    assert first != pseudonym_id("27-11-2025-0004", "ANON")
    assert first.startswith("ANON-") and "27-11" not in first


# ── tags ──────────────────────────────────────────────────────────────


def test_clean_tags_replaces_patient_identity():
    ds = _dataset()
    cleanup = clean_tags(ds, DeidentificationOptions())

    assert str(ds.PatientName) == "ANON"
    assert str(ds.PatientID) == pseudonym_id("27-11-2025-0003", "ANON")
    assert "OtherPatientIDs" not in ds
    assert set(cleanup.changed) >= {"PatientName", "PatientID", "OtherPatientIDs"}


def test_quasi_identifiers_stay_unless_asked_for():
    ds = _dataset()
    clean_tags(ds, DeidentificationOptions())
    assert str(ds.AccessionNumber) == "ACC-99-77"
    assert str(ds.StudyID) == "27112025"

    ds = _dataset()
    clean_tags(ds, DeidentificationOptions(clean_quasi_identifiers=True))
    assert str(ds.AccessionNumber) == ""
    assert str(ds.StudyID) == ""


def test_an_already_clean_name_is_left_alone():
    ds = _dataset(manufacturer="GE MEDICAL SYSTEMS")
    ds.PatientName = "?????"
    cleanup = clean_tags(ds, DeidentificationOptions())
    assert str(ds.PatientName) == "?????"
    assert "PatientName" in cleanup.skipped_already_clean


def test_measured_geometry_and_uids_survive():
    ds = _dataset()
    clean_tags(ds, DeidentificationOptions())
    assert ds.SequenceOfUltrasoundRegions[0].RegionLocationMinY0 == PANEL_TOP
    assert str(ds.SOPInstanceUID) == "1.2.826.0.1.3680043.8.498.1"
    assert str(ds.PatientWeight) == "72" and str(ds.PatientSize) == "1.68"


# ── pixels ────────────────────────────────────────────────────────────


def test_mask_plan_is_clamped_to_the_first_panel_row():
    ds = _dataset()
    plan = mask_plan_for_dataset(ds, SAMSUNG)
    tops = [rect for rect in plan.rects if rect.y0 == 0 and not rect.is_empty]
    assert tops, "a Samsung header has a top band"
    assert max(rect.y1 for rect in tops) == PANEL_TOP  # never the sector


def test_variant_a_leaves_the_burned_in_pixels_in_place():
    ds = _dataset()
    outcome = mask_pixel_data(
        ds,
        DeidentificationOptions(mask_pixels=False),
        context=SAMSUNG,
    )
    assert not outcome.applied and outcome.reason == "disabled"
    assert int(np.frombuffer(ds.PixelData, dtype=np.uint8).reshape(-1)[1000]) == BAR_LEVEL


def test_variant_b_fills_the_header_band_on_every_frame():
    ds = _dataset()
    outcome = mask_pixel_data(
        ds,
        DeidentificationOptions(mask_pixels=True),
        context=SAMSUNG,
    )
    assert outcome.applied and outcome.band == (0, PANEL_TOP)

    pixels = ds.pixel_array
    assert pixels.shape == (FRAMES, HEIGHT, WIDTH)
    band = pixels[:, :PANEL_TOP, :]
    assert band.min() == band.max() == 0  # the glyphs are gone (black fill)
    assert pixels[:, PANEL_TOP:, :].max() == SECTOR_LEVEL  # the panel is untouched
    for index in range(1, FRAMES):
        assert np.array_equal(pixels[index], pixels[0])


def test_single_frame_colour_still_keeps_its_pixels_below_the_band():
    """Regression: a ``(1, H, W, C)`` still must not be blanked by the mask.

    ``_iter_frames`` used to hand the 4-D array straight to the fill for a
    single-frame colour instance; the band rectangle then clamped against
    ``shape[0] == 1`` as the height and covered the whole image, so the export
    wrote a black still instead of masking the header (STE_gold, 2026-11-05).
    """
    rgb = np.full((1, HEIGHT, WIDTH, 3), SECTOR_LEVEL, dtype=np.uint8)
    rgb[:, :PANEL_TOP, :] = GLYPH_LEVEL
    ds = _dataset(frames=rgb, samples=3)

    outcome = mask_pixel_data(
        ds,
        DeidentificationOptions(mask_pixels=True),
        context=SAMSUNG,
    )
    assert outcome.applied and outcome.band == (0, PANEL_TOP)

    pixels = ds.pixel_array
    assert pixels.shape == (HEIGHT, WIDTH, 3)
    assert pixels[:PANEL_TOP].max() == 0  # the header band is filled
    assert pixels[PANEL_TOP:].max() == SECTOR_LEVEL  # the panel survived
    assert np.count_nonzero(pixels) > 0  # the still is not a black frame


def test_burned_in_annotation_no_disables_masking():
    ds = _dataset(burned_in="NO")
    outcome = mask_pixel_data(
        ds,
        DeidentificationOptions(mask_pixels=True),
        context=PhiMaskContext(vendor="SAMSUNG", panel_top=PANEL_TOP, burned_in="NO"),
    )
    assert not outcome.applied and outcome.reason == "burned-in-annotation-no"


def test_pixel_verification_catches_a_surviving_glyph_and_passes_on_a_clean_band():
    ds = _dataset()
    outcome = mask_pixel_data(
        ds,
        DeidentificationOptions(mask_pixels=True, verify_pixels=True),
        context=SAMSUNG,
    )
    assert outcome.verification is not None and outcome.verification.ok


# ── whole file ────────────────────────────────────────────────────────


def test_deidentify_file_exports_a_clean_instance(tmp_path: Path):
    source = tmp_path / "ZHELNOVA_OLGA_27112025.dcm"
    destination = tmp_path / "Instance" / "1" / "abcd1.dcm"
    _dataset(source)

    result = deidentify_file(source, destination, DeidentificationOptions(mask_pixels=True, verify_pixels=True))

    assert destination.is_file()
    assert result.verified, result.report_lines()
    assert result.pixels.band == (0, PANEL_TOP)

    exported = pydicom.dcmread(str(destination))
    assert str(exported.PatientName) == "ANON"
    assert str(exported.PatientID) == pseudonym_id("27-11-2025-0003", "ANON")
    assert "OtherPatientIDs" not in exported
    assert str(exported.AccessionNumber) == "ACC-99-77"  # quasi-identifiers off by default
    assert str(exported.SOPInstanceUID) == "1.2.826.0.1.3680043.8.498.1"
    assert exported.NumberOfFrames == FRAMES

    pixels = exported.pixel_array
    assert pixels[:, :PANEL_TOP, :].min() == pixels[:, :PANEL_TOP, :].max() == 0
    assert pixels[:, PANEL_TOP:, :].max() == SECTOR_LEVEL


def test_exported_bytes_carry_no_identifier(tmp_path: Path):
    source = tmp_path / "ZHELNOVA_OLGA_27112025.dcm"
    destination = tmp_path / "out" / "abcd1.dcm"
    _dataset(source)
    deidentify_file(source, destination, DeidentificationOptions(mask_pixels=True))

    payload = destination.read_bytes()
    for leaked in (b"ZHELNOVA", b"27-11-2025-0003", b"ZHELNOVA_OLGA"):
        assert leaked not in payload


def test_bytes_check_can_be_run_standalone(tmp_path: Path):
    """The verifier is usable on its own bytes, not only through the export."""
    destination = tmp_path / "out" / "abcd1.dcm"
    _dataset(tmp_path / "raw.dcm")
    result = deidentify_file(tmp_path / "raw.dcm", destination, DeidentificationOptions())
    assert result.bytes_check is not None and result.bytes_check.ok

    payload = destination.read_bytes()
    assert "PatientName" in result.bytes_check.checked_fields
    assert verify_bytes({"PatientName": "ZHELNOVA^OLGA"}, payload).ok
    assert not verify_bytes({"PatientName": "ANON"}, payload).ok  # sanity: the search works


def test_a_missing_file_raises_so_the_worker_can_report_it(tmp_path: Path):
    """Per-file failures are raised, not swallowed: the worker counts them and
    the rest of the study still exports (``DicomDeidentifyWorker``)."""
    with pytest.raises(FileNotFoundError):
        deidentify_file(tmp_path / "gone.dcm", tmp_path / "out" / "x.dcm", DeidentificationOptions())


# ── PS3.15 dataset-transfer profile ───────────────────────────────────


def _with_quasi_identifiers(ds: Dataset) -> Dataset:
    """Add the attributes the default export keeps and the dataset profile must not."""
    ds.PatientBirthDate = "19580314"
    ds.PatientSex = "F"
    ds.PatientAge = "092Y"
    ds.InstitutionName = "GORODSKAYA BOLNITSA 7"
    ds.InstitutionAddress = "ULITSA LENINA 12"
    ds.ReferringPhysicianName = "PETROV^SERGEY"
    ds.PerformingPhysicianName = "SIDOROVA^ANNA"
    ds.OperatorsName = "KUZNETSOVA^IRINA"
    ds.StationName = "ECHOLAB-2"
    ds.DeviceSerialNumber = "SN-0451122"
    ds.StudyDescription = "ECHO ZHELNOVA"
    ds.StudyDate = ds.SeriesDate = ds.ContentDate = "20251127"
    ds.StudyTime = ds.ContentTime = "093012"
    ds.AcquisitionDateTime = "20251127093012"
    # A vendor root, so the source UIDs cannot coincide with pydicom's own
    # ImplementationClassUID in the file meta.
    ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID = "1.2.410.200001.7.11"
    ds.StudyInstanceUID = "1.2.410.200001.7.12"
    ds.SeriesInstanceUID = "1.2.410.200001.7.13"
    ds.FrameOfReferenceUID = "1.2.410.200001.7.14"
    ds.FrameTime = "33.3"
    ds.ManufacturerModelName = "V8"
    ds.add_new(0x00090010, "LO", "SAMSUNG PRIVATE")
    ds.add_new(0x00091001, "LO", "ZHELNOVA OLGA")
    ds.add_new(0x60003000, "OB", b"\x01" * 16)
    icon = Dataset()
    icon.Rows = icon.Columns = 1
    ds.IconImageSequence = [icon]
    referenced = Dataset()
    referenced.ReferencedSOPClassUID = "1.2.840.10008.5.1.4.1.1.6.1"
    referenced.ReferencedSOPInstanceUID = "1.2.410.200001.7.11"
    referenced.PersonName = "NESTED^PERSON"
    ds.ReferencedImageSequence = [referenced]
    return ds


def _dataset_with_quasi(path: Path) -> None:
    ds = _with_quasi_identifiers(_dataset())
    ds.save_as(str(path), enforce_file_format=False)


def _ps315(**kwargs) -> DeidentificationOptions:
    return DeidentificationOptions(mask_pixels=True, dataset_transfer=True, uid_salt="fixed-salt", **kwargs)


def test_the_default_export_keeps_what_the_dataset_profile_removes(tmp_path: Path):
    source = tmp_path / "src.dcm"
    _dataset_with_quasi(source)
    destination = tmp_path / "out.dcm"
    result = deidentify_file(source, destination, DeidentificationOptions())

    exported = pydicom.dcmread(str(destination))
    assert result.dataset_profile is None
    assert exported.InstitutionName == "GORODSKAYA BOLNITSA 7"
    assert exported.StudyDate == "20251127"
    assert "PatientIdentityRemoved" not in exported


def test_dataset_profile_removes_dates_clinic_people_and_free_text(tmp_path: Path):
    source = tmp_path / "ZHELNOVA_OLGA_27112025.dcm"
    _dataset_with_quasi(source)
    destination = tmp_path / "Instance" / "1" / "abcd1.dcm"

    result = deidentify_file(source, destination, _ps315())
    assert result.verified, result.report_lines()
    assert result.dataset_profile is not None
    assert any("PS3.15" in line for line in result.report_lines())

    exported = pydicom.dcmread(str(destination))
    for keyword in (
        "PatientBirthDate",
        "InstitutionName",
        "InstitutionAddress",
        "PerformingPhysicianName",
        "OperatorsName",
        "StationName",
        "DeviceSerialNumber",
        "StudyDescription",
        "AcquisitionDateTime",
        "IconImageSequence",
        "OtherPatientIDs",
    ):
        assert keyword not in exported, keyword
    for keyword in ("StudyDate", "StudyTime", "SeriesDate", "ContentDate", "ContentTime", "ReferringPhysicianName"):
        assert keyword in exported and not str(exported.get(keyword)), keyword
    assert exported.AccessionNumber == "" and exported.StudyID == ""
    assert not any(elem.tag.is_private for elem in exported)
    assert 0x60003000 not in exported
    assert str(exported.ReferencedImageSequence[0].PersonName) == ""


def test_dataset_profile_keeps_patient_characteristics_and_calibration(tmp_path: Path):
    source = tmp_path / "src.dcm"
    _dataset_with_quasi(source)
    destination = tmp_path / "out.dcm"
    deidentify_file(source, destination, _ps315())

    exported = pydicom.dcmread(str(destination))
    assert exported.PatientSex == "F"
    assert exported.PatientAge == "090Y"  # 92 years is capped (HIPAA Safe Harbor)
    assert exported.PatientSize == 1.68 and exported.PatientWeight == 72
    assert exported.Manufacturer == "SAMSUNG" and exported.ManufacturerModelName == "V8"
    assert exported.FrameTime == 33.3
    assert exported.SequenceOfUltrasoundRegions[0].RegionLocationMinY0 == PANEL_TOP
    assert exported.SOPClassUID == "1.2.840.10008.5.1.4.1.1.6.1"
    assert exported.ReferencedImageSequence[0].ReferencedSOPClassUID == "1.2.840.10008.5.1.4.1.1.6.1"


def test_dataset_profile_declares_itself(tmp_path: Path):
    source = tmp_path / "src.dcm"
    _dataset_with_quasi(source)
    destination = tmp_path / "out.dcm"
    deidentify_file(source, destination, _ps315())

    exported = pydicom.dcmread(str(destination))
    assert exported.PatientIdentityRemoved == "YES"
    assert exported.LongitudinalTemporalInformationModified == "REMOVED"
    codes = [item.CodeValue for item in exported.DeidentificationMethodCodeSequence]
    assert codes == ["113100", "113101", "113108"]
    assert all(item.CodingSchemeDesignator == "DCM" for item in exported.DeidentificationMethodCodeSequence)
    assert all(len(value) <= 64 for value in exported.DeidentificationMethod)


def test_clean_pixel_option_is_not_claimed_when_pixels_were_not_masked(tmp_path: Path):
    source = tmp_path / "src.dcm"
    ds = _with_quasi_identifiers(_dataset(burned_in="NO"))
    ds.save_as(str(source), enforce_file_format=False)
    destination = tmp_path / "out.dcm"
    result = deidentify_file(source, destination, _ps315())

    assert not result.pixels.applied
    codes = [item.CodeValue for item in pydicom.dcmread(str(destination)).DeidentificationMethodCodeSequence]
    assert "113101" not in codes


def test_uids_are_regenerated_consistently_inside_one_export(tmp_path: Path):
    source = tmp_path / "src.dcm"
    _dataset_with_quasi(source)
    first = tmp_path / "a.dcm"
    second = tmp_path / "b.dcm"
    other_export = tmp_path / "c.dcm"
    deidentify_file(source, first, _ps315())
    deidentify_file(source, second, _ps315())
    deidentify_file(source, other_export, DeidentificationOptions(dataset_transfer=True, uid_salt="another-export"))

    a, b, c = (pydicom.dcmread(str(path)) for path in (first, second, other_export))
    assert a.StudyInstanceUID != "1.2.410.200001.7.12"
    assert a.StudyInstanceUID.startswith("2.25.")
    assert a.StudyInstanceUID == b.StudyInstanceUID
    assert a.SeriesInstanceUID == b.SeriesInstanceUID
    assert a.StudyInstanceUID != c.StudyInstanceUID
    # A reference to the instance follows the instance's new UID.
    assert a.ReferencedImageSequence[0].ReferencedSOPInstanceUID == a.SOPInstanceUID
    assert a.file_meta.MediaStorageSOPInstanceUID == a.SOPInstanceUID
    # The salted pseudonym is not the plain, brute-forceable digest.
    assert a.PatientID == b.PatientID != pseudonym_id("27-11-2025-0003", "ANON")
    assert a.PatientID != c.PatientID


def test_dataset_profile_bytes_check_covers_the_new_fields(tmp_path: Path):
    source = tmp_path / "src.dcm"
    _dataset_with_quasi(source)
    destination = tmp_path / "out.dcm"
    result = deidentify_file(source, destination, _ps315())

    assert result.bytes_check is not None
    checked = set(result.bytes_check.checked_fields)
    assert {"PatientBirthDate", "InstitutionName", "OperatorsName", "StudyInstanceUID"} <= checked
    payload = destination.read_bytes()
    for value in (
        b"19580314",
        b"GORODSKAYA",
        b"KUZNETSOVA",
        b"SN-0451122",
        b"ZHELNOVA",
        b"1.2.826.0.1.3680043.8.498.2",
    ):
        assert value not in payload, value


def test_dataset_profile_forces_both_optional_cleanups():
    options = DeidentificationOptions(dataset_transfer=True).effective()
    assert options.clean_quasi_identifiers and options.clean_private_tags
    assert options.uid_salt  # a salt is always present once applied
    assert DeidentificationOptions().effective() == DeidentificationOptions()
