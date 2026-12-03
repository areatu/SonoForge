"""Tests for infrastructure/dicom_dataset_profile.py (DICOM PS3.15 Annex E).

The end-to-end export is covered in ``test_dicom_deidentifier.py``; these pin
the pure rules on an in-memory dataset: what is removed, what is emptied, what
is kept and how UIDs are regenerated.
"""

from __future__ import annotations

from pydicom.dataset import Dataset

from echo_personal_tool.infrastructure.dicom_dataset_profile import (
    EMPTY_TAGS,
    REMOVE_TAGS,
    UidRemapper,
    apply_dataset_profile,
    capped_age,
    is_standard_uid,
    source_values,
    stamp_deidentification_method,
)


def _dataset() -> Dataset:
    ds = Dataset()
    ds.PatientName = "ANON"
    ds.PatientBirthDate = "19580314"
    ds.PatientAge = "067Y"
    ds.PatientSex = "M"
    ds.InstitutionName = "CLINIC"
    ds.OperatorsName = "OPERATOR^ONE"
    ds.StudyDate = "20251127"
    ds.AccessionNumber = "ACC-1"
    ds.Manufacturer = "Philips"
    ds.SOPClassUID = "1.2.840.10008.5.1.4.1.1.3.1"
    ds.SOPInstanceUID = "1.3.46.670589.14.1"
    ds.StudyInstanceUID = "1.3.46.670589.14.2"
    ds.add_new(0x60000010, "US", 1)
    return ds


def test_the_tables_do_not_overlap_and_use_real_keywords():
    from pydicom.datadict import keyword_dict

    assert not set(REMOVE_TAGS) & set(EMPTY_TAGS)
    assert all(keyword in keyword_dict for keyword in (*REMOVE_TAGS, *EMPTY_TAGS))
    # Calibration and vendor identity are never on the tables.
    for keyword in ("SequenceOfUltrasoundRegions", "PixelSpacing", "Manufacturer", "ManufacturerModelName"):
        assert keyword not in REMOVE_TAGS and keyword not in EMPTY_TAGS


def test_profile_removes_empties_and_keeps():
    ds = _dataset()
    outcome = apply_dataset_profile(ds, UidRemapper(salt="s"))

    assert "PatientBirthDate" not in ds and "InstitutionName" not in ds and "OperatorsName" not in ds
    assert ds.StudyDate == "" and ds.AccessionNumber == ""
    assert ds.PatientAge == "067Y" and ds.PatientSex == "M" and ds.Manufacturer == "Philips"
    assert ds.PatientName == "ANON"
    assert 0x60000010 not in ds
    assert ds.SOPClassUID == "1.2.840.10008.5.1.4.1.1.3.1"
    assert ds.SOPInstanceUID.startswith("2.25.")
    assert outcome.uids_regenerated == 2
    assert "(6000,0010)" in outcome.removed
    assert "PS3.15" in outcome.summary


def test_uid_remapper_is_stable_per_salt_and_skips_standard_uids():
    first, again, other = UidRemapper(salt="a"), UidRemapper(salt="a"), UidRemapper(salt="b")
    uid = "1.3.46.670589.14.1"
    assert first.remap(uid) == again.remap(uid) != other.remap(uid)
    assert len(first.remap(uid)) <= 64
    assert first.remap("1.2.840.10008.1.2.1") == "1.2.840.10008.1.2.1"
    assert is_standard_uid("1.2.840.10008.5.1.4.1.1.6.1")
    assert not is_standard_uid(uid)
    assert UidRemapper().salt != UidRemapper().salt


def test_age_cap():
    assert capped_age("092Y") == "090Y"
    assert capped_age("089Y") is None
    assert capped_age("006M") is None
    assert capped_age("") is None


def test_source_values_are_read_before_cleaning():
    values = source_values(_dataset())
    assert values["PatientBirthDate"] == "19580314"
    assert values["InstitutionName"] == "CLINIC"
    assert "PatientAge" not in values


def test_stamp_declares_the_pixel_option_only_when_it_was_applied():
    ds = Dataset()
    stamp_deidentification_method(ds, pixels_cleaned=False)
    assert ds.PatientIdentityRemoved == "YES"
    assert [item.CodeValue for item in ds.DeidentificationMethodCodeSequence] == ["113100", "113108"]

    stamp_deidentification_method(ds, pixels_cleaned=True)
    assert [item.CodeValue for item in ds.DeidentificationMethodCodeSequence] == ["113100", "113101", "113108"]
