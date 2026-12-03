"""DICOM PS3.15 "dataset transfer" profile for the de-identified export.

The default export (``docs/deidentification_design.md`` §3) is built for handing
a study to a colleague: the name and ID are replaced, everything a reader needs
stays.  A clip that leaves the clinic for a training dataset needs more — this
module applies the **Basic Application Level Confidentiality Profile** of
DICOM PS3.15 Annex E (Table E.1-1) with these options:

* **Retain Patient Characteristics** (113108) — sex, age, size and weight stay:
  echo reference values depend on them and BSA needs size/weight.  An age above
  89 years is capped at ``090Y`` (the HIPAA Safe Harbor rule);
* **Clean Pixel Data** (113101) — declared only when the header band was
  actually masked by the pixel layer of the export;
* dates and times are **removed**, not shifted
  (``LongitudinalTemporalInformationModified = REMOVED``); frame timing
  (``FrameTime``, ``HeartRate``) is not a date and is kept;
* UIDs are **regenerated** with a per-export salt: consistent inside one export
  (a series still points at its study), not linkable between two exports;
* the pseudonymous ``PatientID`` is salted the same way, so the small ID space of
  a clinic cannot be brute-forced from the digest;
* private blocks, overlays and icon images are removed.

``Manufacturer``, ``ManufacturerModelName`` and ``SoftwareVersions`` are kept on
purpose: they are not in the Basic Profile table and a multi-vendor dataset is
useless without them.  ``SequenceOfUltrasoundRegions`` and ``PixelSpacing``
stay for calibration.

A generic safety net runs after the explicit table: every remaining ``PN``
element is emptied and every ``DA``/``DT``/``TM`` element is emptied, at any
nesting depth, so a vendor that puts a person name or a date into an unexpected
standard attribute does not leak it.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field

from pydicom.dataset import Dataset
from pydicom.multival import MultiValue
from pydicom.sequence import Sequence

#: Coding scheme of the de-identification method codes (PS3.16 CID 7050).
_DCM = "DCM"
BASIC_PROFILE_CODE = ("113100", "Basic Application Confidentiality Profile")
CLEAN_PIXEL_DATA_CODE = ("113101", "Clean Pixel Data Option")
RETAIN_PATIENT_CHARACTERISTICS_CODE = ("113108", "Retain Patient Characteristics Option")

#: Free-text method description; every value fits the 64-character LO limit.
METHOD_BASIC = "SonoForge PS3.15 Basic Profile"
METHOD_PATIENT = "Retain Patient Characteristics (age capped at 90)"
METHOD_PIXELS = "Clean Pixel Data (burned-in header band masked)"
METHOD_DATES = "Dates and times removed; UIDs regenerated"

#: PS3.15 action ``X`` — remove.  Free text, people, places, devices and
#: references that can point back to the patient or the clinic.
REMOVE_TAGS: tuple[str, ...] = (
    # patient
    "IssuerOfPatientID",
    "IssuerOfPatientIDQualifiersSequence",
    "TypeOfPatientID",
    "OtherPatientIDs",
    "OtherPatientIDsSequence",
    "OtherPatientNames",
    "PatientBirthName",
    "PatientMotherBirthName",
    "PatientBirthDate",
    "PatientBirthTime",
    "PatientAddress",
    "PatientTelephoneNumbers",
    "PatientTelecomInformation",
    "PatientInsurancePlanCodeSequence",
    "PatientPrimaryLanguageCodeSequence",
    "MilitaryRank",
    "BranchOfService",
    "EthnicGroup",
    "Occupation",
    "PatientReligiousPreference",
    "MedicalAlerts",
    "Allergies",
    "CountryOfResidence",
    "RegionOfResidence",
    "AdditionalPatientHistory",
    "PatientComments",
    "LastMenstrualDate",
    "ResponsiblePerson",
    "ResponsibleOrganization",
    "PatientState",
    "MedicalRecordLocator",
    "ReferencedPatientSequence",
    "ReferencedPatientPhotoSequence",
    # study / procedure
    "IssuerOfAccessionNumberSequence",
    "StudyDescription",
    "SeriesDescription",
    "ProtocolName",
    "StudyComments",
    "ImageComments",
    "FrameComments",
    "RequestAttributesSequence",
    "ReferencedStudySequence",
    "ReferencedPerformedProcedureStepSequence",
    "PerformedProcedureStepDescription",
    "PerformedLocation",
    "PerformedStationName",
    "PerformedStationAETitle",
    "RequestedProcedureID",
    "RequestedProcedureDescription",
    "ScheduledProcedureStepID",
    "ScheduledProcedureStepDescription",
    "AdmissionID",
    "AdmittingDiagnosesDescription",
    "AdmittingDiagnosesCodeSequence",
    "ReasonForStudy",
    "ReasonForTheRequestedProcedure",
    "ServiceEpisodeID",
    "ServiceEpisodeDescription",
    "VisitComments",
    "CurrentPatientLocation",
    "PatientInstitutionResidence",
    # institution / device
    "InstitutionName",
    "InstitutionAddress",
    "InstitutionalDepartmentName",
    "InstitutionCodeSequence",
    "InstitutionalDepartmentTypeCodeSequence",
    "StationName",
    "DeviceSerialNumber",
    "DetectorID",
    "DeviceUID",
    "TimezoneOffsetFromUTC",
    "StorageMediaFileSetID",
    "AcquisitionDeviceProcessingDescription",
    "DerivationDescription",
    # people
    "ReferringPhysicianAddress",
    "ReferringPhysicianTelephoneNumbers",
    "ReferringPhysicianIdentificationSequence",
    "PerformingPhysicianName",
    "PerformingPhysicianIdentificationSequence",
    "OperatorsName",
    "OperatorIdentificationSequence",
    "NameOfPhysiciansReadingStudy",
    "PhysiciansReadingStudyIdentificationSequence",
    "PhysiciansOfRecord",
    "PhysiciansOfRecordIdentificationSequence",
    "RequestingPhysician",
    "RequestingService",
    "ConsultingPhysicianName",
    "ScheduledPerformingPhysicianName",
    "ContentCreatorIdentificationCodeSequence",
    "VerifyingObserverName",
    "VerifyingOrganization",
    "ReviewerName",
    # pixels that are not the image
    "IconImageSequence",
    # dates that are type 3 everywhere they occur
    "AcquisitionDateTime",
    "InstanceCreationDate",
    "InstanceCreationTime",
    "PerformedProcedureStepStartDate",
    "PerformedProcedureStepStartTime",
    "PerformedProcedureStepEndDate",
    "PerformedProcedureStepEndTime",
)

#: PS3.15 action ``Z`` — keep the element, empty its value.  These are type 2
#: in the US IODs: removing them makes some readers and PACS reject the file.
EMPTY_TAGS: tuple[str, ...] = (
    "AccessionNumber",
    "StudyID",
    "PerformedProcedureStepID",
    "ReferringPhysicianName",
    "ContentCreatorName",
    "StudyDate",
    "StudyTime",
    "SeriesDate",
    "SeriesTime",
    "AcquisitionDate",
    "AcquisitionTime",
    "ContentDate",
    "ContentTime",
)

#: Values whose source copy must be gone from the exported bytes.  Checked by
#: the byte verification of the export in addition to the name and the ID.
VERIFIED_TAGS: tuple[str, ...] = (
    "PatientBirthDate",
    "OtherPatientNames",
    "PatientAddress",
    "PatientTelephoneNumbers",
    "InstitutionName",
    "InstitutionAddress",
    "InstitutionalDepartmentName",
    "StationName",
    "DeviceSerialNumber",
    "ReferringPhysicianName",
    "PerformingPhysicianName",
    "OperatorsName",
    "NameOfPhysiciansReadingStudy",
    "PhysiciansOfRecord",
    "RequestingPhysician",
    "StudyDescription",
    "SeriesDescription",
    "StudyInstanceUID",
    "SeriesInstanceUID",
    "SOPInstanceUID",
    "FrameOfReferenceUID",
)

#: UIDs defined by the standard itself (SOP classes, transfer syntaxes, coding
#: schemes) are not instance identifiers and must never be regenerated.
_STANDARD_UID_ROOT = "1.2.840.10008."

#: The age above which the exact value is identifying (HIPAA Safe Harbor).
_MAX_AGE_YEARS = 89


@dataclass(frozen=True)
class DatasetProfileOutcome:
    """What the dataset-transfer profile did to one instance (PHI-free)."""

    removed: tuple[str, ...] = ()
    emptied: tuple[str, ...] = ()
    uids_regenerated: int = 0
    safety_net: int = 0
    age_capped: bool = False

    @property
    def summary(self) -> str:
        parts = [
            "PS3.15 dataset profile",
            f"{len(self.removed)} removed",
            f"{len(self.emptied)} emptied",
            f"{self.uids_regenerated} UID(s) regenerated",
        ]
        if self.safety_net:
            parts.append(f"{self.safety_net} extra PN/date element(s) emptied")
        if self.age_capped:
            parts.append("age capped")
        return ", ".join(parts)


@dataclass
class UidRemapper:
    """Regenerate instance UIDs consistently inside one export.

    The same source UID always maps to the same new UID for one ``salt``; a new
    export gets a new salt, so two exports of the same study cannot be joined
    by their UIDs.  The new UID is a name-based UUID under the ``2.25`` root
    (ISO/IEC 9834-8): a hash of the salt and the old UID, so it does not reveal
    the old one, and its root never coincides with a vendor root — the byte
    check of the export can then look for the old UID without false alarms.
    """

    salt: str = field(default_factory=lambda: secrets.token_hex(16))
    _mapping: dict[str, str] = field(default_factory=dict, repr=False)

    def remap(self, uid: str) -> str:
        text = str(uid).strip()
        if not text or is_standard_uid(text):
            return text
        mapped = self._mapping.get(text)
        if mapped is None:
            digest = hashlib.sha256(f"{self.salt}\x00{text}".encode("ascii", errors="ignore")).digest()
            mapped = f"2.25.{uuid.UUID(bytes=digest[:16], version=5).int}"
            self._mapping[text] = mapped
        return mapped


def is_standard_uid(uid: str) -> bool:
    """True for UIDs registered by DICOM itself (classes, syntaxes, schemes)."""
    return str(uid).startswith(_STANDARD_UID_ROOT)


def capped_age(value: object) -> str | None:
    """``PatientAge`` with ages above 89 years replaced by ``090Y``.

    Returns ``None`` when the value does not need to change.
    """
    text = str(value or "").strip().upper()
    if len(text) != 4 or text[-1] != "Y" or not text[:3].isdigit():
        return None
    return "090Y" if int(text[:3]) > _MAX_AGE_YEARS else None


def apply_dataset_profile(ds: Dataset, uids: UidRemapper) -> DatasetProfileOutcome:
    """Apply the PS3.15 dataset-transfer profile to ``ds`` in place.

    The caller has already pseudonymised ``PatientName``/``PatientID`` and
    removed private blocks; this function does everything else and stamps the
    de-identification attributes (without the pixel option — see
    :func:`stamp_deidentification_method`).
    """
    removed: list[str] = []
    for keyword in REMOVE_TAGS:
        if keyword in ds:
            del ds[keyword]
            removed.append(keyword)

    emptied: list[str] = []
    for keyword in EMPTY_TAGS:
        if keyword in ds:
            setattr(ds, keyword, "")
            emptied.append(keyword)

    removed.extend(_remove_overlays(ds))

    age_capped = False
    replacement = capped_age(ds.get("PatientAge"))
    if replacement is not None:
        ds.PatientAge = replacement
        age_capped = True

    uid_count = _remap_uids(ds, uids)
    extra = _safety_net(ds, top_level=True)

    return DatasetProfileOutcome(
        removed=tuple(removed),
        emptied=tuple(emptied),
        uids_regenerated=uid_count,
        safety_net=extra,
        age_capped=age_capped,
    )


def stamp_deidentification_method(ds: Dataset, *, pixels_cleaned: bool) -> None:
    """Declare what was done (PatientIdentityRemoved and the method codes)."""
    ds.PatientIdentityRemoved = "YES"
    ds.LongitudinalTemporalInformationModified = "REMOVED"
    methods = [METHOD_BASIC, METHOD_PATIENT, METHOD_DATES]
    codes = [BASIC_PROFILE_CODE, RETAIN_PATIENT_CHARACTERISTICS_CODE]
    if pixels_cleaned:
        methods.insert(1, METHOD_PIXELS)
        codes.insert(1, CLEAN_PIXEL_DATA_CODE)
    ds.DeidentificationMethod = methods
    ds.DeidentificationMethodCodeSequence = Sequence([_code_item(value, meaning) for value, meaning in codes])


def source_values(ds: Dataset) -> dict[str, str]:
    """Source values of :data:`VERIFIED_TAGS`, read before the profile runs."""
    values: dict[str, str] = {}
    for keyword in VERIFIED_TAGS:
        value = ds.get(keyword)
        if value is None:
            continue
        text = "\\".join(str(item) for item in value) if isinstance(value, MultiValue) else str(value)
        if text.strip():
            values[keyword] = text
    return values


def _code_item(value: str, meaning: str) -> Dataset:
    item = Dataset()
    item.CodeValue = value
    item.CodingSchemeDesignator = _DCM
    item.CodeMeaning = meaning
    return item


def _remove_overlays(ds: Dataset) -> list[str]:
    """Drop the overlay/curve groups (``60xx``, ``50xx``) — burned graphics."""
    doomed = [elem.tag for elem in ds if elem.tag.group & 0xFF00 in (0x6000, 0x5000) and elem.tag.group % 2 == 0]
    for tag in doomed:
        del ds[tag]
    return [f"({tag.group:04X},{tag.element:04X})" for tag in doomed]


def _remap_uids(ds: Dataset, uids: UidRemapper) -> int:
    """Regenerate every non-standard ``UI`` value, at any nesting depth."""
    count = 0
    for elem in list(ds):
        if elem.VR == "SQ":
            for item in elem.value or ():
                count += _remap_uids(item, uids)
            continue
        if elem.VR != "UI" or elem.value in (None, ""):
            continue
        values: Iterable[str] = elem.value if isinstance(elem.value, MultiValue) else [elem.value]
        new_values = [uids.remap(str(value)) for value in values]
        changed = sum(1 for old, new in zip(values, new_values, strict=False) if str(old) != new)
        if changed:
            elem.value = new_values if isinstance(elem.value, MultiValue) else new_values[0]
            count += changed
    return count


def _safety_net(ds: Dataset, *, top_level: bool) -> int:
    """Empty every remaining person name and date/time (any depth)."""
    count = 0
    for elem in ds:
        if elem.VR == "SQ":
            for item in elem.value or ():
                count += _safety_net(item, top_level=False)
            continue
        if elem.VR not in ("PN", "DA", "DT", "TM") or elem.value in (None, ""):
            continue
        if top_level and elem.keyword == "PatientName":
            continue
        elem.value = ""
        count += 1
    return count


__all__ = [
    "EMPTY_TAGS",
    "REMOVE_TAGS",
    "VERIFIED_TAGS",
    "DatasetProfileOutcome",
    "UidRemapper",
    "apply_dataset_profile",
    "capped_age",
    "is_standard_uid",
    "source_values",
    "stamp_deidentification_method",
]
