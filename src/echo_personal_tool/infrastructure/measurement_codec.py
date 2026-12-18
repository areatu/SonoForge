"""Bounded, versioned JSON for study measurements. No executable serialization.

The type registry and StudyMeasurementData field allowlist are deliberate: adding
an application field must not implicitly add patient data to the disk format.

Versioning (WP4.1 §6.4): ``schema_version`` describes the document structure,
``measurement_semantics_version`` the meaning of labels/units.

* version 1 — one marker per Doppler label; a repeated measurement replaced the
  previous one, so several beats of one parameter could not be stored;
* version 2 (D-23, 2026-10-05) — repeated measurements of one parameter are
  stored side by side (bounded by
  :data:`~echo_personal_tool.domain.services.doppler_repeats.MAX_REPEATS_PER_PARAMETER`)
  and each marker carries a ``measurement_id``; the report uses the mean of the
  last three (
  :data:`~echo_personal_tool.domain.services.doppler_repeats.REPORT_WINDOW`).
  Version 2 also captures the acquisition mode (``CW`` | ``PW`` | ``TDI``)
  on peaks and traces (Э2); it is display-only metadata, storage stays in
  cm/s, and older version-2 documents without it keep loading.
* version 4 (QH-1d, 2026-10-14) — explicit, allowlisted, study-scoped manual
  calculator inputs in canonical input units.  They are primary user inputs,
  not widget text, result caches, or invented source/frame references.

Issue 559 adds an optional ``accepted`` flag to repeat markers and traces.  It
is omitted when true, so an all-accepted document (and every legacy document)
keeps its old wire shape and its old mean; only an explicitly excluded beat
adds the field.  This is an additive, backward-readable extension of v6, not a
new schema version.

Version 1 documents are migrated on read: duplicate peak/interval labels are
collapsed to the newest one, which is exactly what version 1 itself displayed
and merged.  The migration changes no visible value, so no quarantine backup is
made; the original file is kept by the atomic replace until the next save.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import re
import types
from collections.abc import Callable, Iterable
from datetime import datetime
from enum import Enum
from typing import Any, Union, get_args, get_origin, get_type_hints

from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.models.calibration import CalibrationContext, CalibrationRegion
from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.domain.models.doppler import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.doppler_roi import (
    DopplerCalibrationState,
    DopplerKind,
    DopplerSpectrogramRoi,
)
from echo_personal_tool.domain.models.frame_panels import MmodeCalibrationState
from echo_personal_tool.domain.models.imt import ImtDraft, ImtPolicy, ImtRefusal, ImtSource
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.domain.models.manual_calculator_input import (
    MANUAL_CALCULATOR_ORIGIN,
    ManualCalculatorInput,
)
from echo_personal_tool.domain.models.measurements import ContourLineage, StrainReport
from echo_personal_tool.domain.models.result_provenance import (
    BSA_SOURCE_DERIVED,
    BSA_SOURCE_MANUAL,
    BSA_SOURCE_MISSING,
    BsaBasis,
    CalibrationRef,
    InputReference,
    MethodIdentity,
    ResultProvenance,
    ResultQC,
    SourceIdentity,
)
from echo_personal_tool.domain.models.stress_echo import StressEchoAssessment, StressEchoScoring
from echo_personal_tool.domain.models.vessel_measurement import VesselMeasurement
from echo_personal_tool.domain.services.doppler_repeats import MAX_REPEATS_PER_PARAMETER
from echo_personal_tool.infrastructure.imt_storage import validate_imt_storage

# persisted provenance bases per result family
try:
    from echo_personal_tool.domain.calculators.models import (
        CalculationsSnapshot,
        CalculatorResult,
        CalcWarning,
        InputValue,
        OutputValue,
    )
    from echo_personal_tool.domain.services.doppler_freshness import (
        DopplerBasis,
        DopplerMarkerRef,
        DopplerTraceRef,
    )
    from echo_personal_tool.domain.services.simpson_freshness import (
        SimpsonBasis,
        SimpsonContourRef,
    )
except Exception:  # pragma: no cover - optional import for version skew  # reviewed boundary  # noqa: BLE001
    # Version-skew shims: the names must exist for the module to import.
    CalculationsSnapshot = object  # type: ignore[assignment, misc]  # version-skew shim: the name must exist
    SimpsonBasis = object  # type: ignore[assignment, misc]  # version-skew shim: the name must exist

MAX_DOCUMENT_BYTES = 32 * 1024 * 1024
FORMAT = "sonoforge.study-measurements"
#: Document structure written by this build
#: (QH-1b.1: v3 adds result_provenance; QH-1b.2 slice 2: v4 adds the BSA the
#: derived results were normalised by, plus the manual BSA input;
#: QH-1d: v4 also adds manual calculator inputs;
#: QH-1b.2 slices 3a–c: v5 adds Simpson/Doppler/derived bases per result family;
#: item 2/4: v6 adds the named-artery site label; v7 adds structured research IMT).
VERSION = 7
#: Meaning of Doppler labels/units written by this build (D-23).
SEMANTICS_VERSION = 2
#: Oldest document structure/semantics that can be migrated on read.
MIN_SUPPORTED_VERSION = 1
MIN_SUPPORTED_SEMANTICS = 1
#: Widest manual BSA (m²) a document may carry — the calculator editor's range
#: (``InputSpec("bsa").editor_range``). A document must not be more permissive
#: than the UI that wrote it.
MAX_MANUAL_BSA_M2 = 4.0
FIELDS = frozenset(
    """contours linear_measurements doppler_by_instance doppler_by_instance_frame
 doppler_calibration_by_instance doppler_calibration_by_instance_frame mmode_calibration_by_instance
 cine_segment_roi_by_instance manual_spacing_by_instance mmode_time_by_instance height_cm weight_kg
 height_source weight_source vessel_measurements simpson_area_by_frame strain stress_echo imt_measurements result_provenance
 manual_bsa_m2 bsa_basis manual_calculator_inputs calibration_by_instance
 simpson_basis doppler_basis derived_snapshot""".split()
)
TYPES = frozenset(
    (
        StudyMeasurementData,
        ImtDraft,
        ImtPolicy,
        ImtSource,
        Contour,
        LinearMeasurement,
        DopplerMeasurementDTO,
        DopplerTrace,
        DopplerPeakMarker,
        DopplerIntervalMarker,
        DopplerCalibrationState,
        DopplerSpectrogramRoi,
        MmodeCalibrationState,
        StrainReport,
        ContourLineage,
        StressEchoAssessment,
        StressEchoScoring,
        VesselMeasurement,
        # BSA provenance
        BsaBasis,
        CalibrationContext,
        CalibrationRegion,
        # provenance DTOs
        ResultProvenance,
        MethodIdentity,
        SourceIdentity,
        InputReference,
        CalibrationRef,
        ResultQC,
        ManualCalculatorInput,
        # per-family bases
        SimpsonBasis,
        SimpsonContourRef,
        DopplerBasis,
        DopplerMarkerRef,
        DopplerTraceRef,
        CalculationsSnapshot,
        CalculatorResult,
        OutputValue,
        InputValue,
        CalcWarning,
    )
)


class MeasurementStorageError(Exception):
    """Safe error code; never includes paths, UIDs or a JSON payload."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def study_key(uid: str) -> str:
    if re.fullmatch(r"local:[a-f0-9]{16}", uid):
        kind = "local_media"
    elif len(uid) <= 64 and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*))+", uid):
        kind = "dicom"
    else:
        raise MeasurementStorageError("identity")
    return hashlib.sha256(f"{kind}:{uid}".encode()).hexdigest()


def _encode(value: object) -> object:
    if dataclasses.is_dataclass(value) and type(value) in TYPES:
        fields = FIELDS if isinstance(value, StudyMeasurementData) else {f.name for f in dataclasses.fields(value)}
        if isinstance(value, StudyMeasurementData) and not value.imt_measurements:
            fields = fields - {"imt_measurements"}
        if isinstance(value, ImtSource) and not value.roi_polygon:
            fields = fields - {"roi_polygon"}
        if isinstance(value, LinearMeasurement) and not value.submillimeter:
            fields = fields - {"submillimeter"}  # Keep ordinary/legacy documents unchanged.
        if isinstance(value, StrainReport) and not value.lineage_by_view:
            # Provenance of the tracked contour is written only when it exists:
            # a study without strain lineage keeps the exact shape older
            # schemas already accepted (issue 555).
            fields = fields - {"lineage_by_view"}
        if isinstance(value, StrainReport) and not value.mw_by_view:
            # Myocardial Work (plan А.9) is written only when a cuff pressure
            # produced loops: a study without MW keeps the exact wire shape
            # older schemas already accepted.
            fields = fields - {
                "mw_by_view",
                "gwi_mmhg_pct",
                "gcw_mmhg_pct",
                "gww_mmhg_pct",
                "gwe_percent",
                "blood_pressure_mmhg",
            }
        if isinstance(value, StrainReport) and value.burned_ecg_strip is None:
            # А.5: the located strip is written only when it exists — a study
            # without a strip keeps the exact wire shape older schemas accept.
            fields = fields - {"burned_ecg_strip"}
        if isinstance(value, StrainReport) and not value.la_strain_by_view:
            # А.6: LA strain is written only when a view measured it — a study
            # without LA strain keeps the exact wire shape older schemas accept.
            fields = fields - {
                "la_strain_by_view",
                "la_reservoir_pct",
                "la_conduit_pct",
                "la_booster_pct",
            }
        if isinstance(value, StrainReport) and not value.rv_strain_by_view:
            # А.7: the same rule for the RV free-wall strain — written only
            # when a view measured it; otherwise the wire shape stays exactly
            # what older schemas accept.
            fields = fields - {"rv_strain_by_view", "rv_gls_pct"}
        if isinstance(value, StrainReport) and not value.layer_gls_by_view:
            # А.8: layered strain (issue 646) is written only when a view
            # produced layer curves — a single-layer analysis keeps the exact
            # wire shape older schemas accept.
            fields = fields - {"layer_gls_by_view", "layer_mid_pct", "layer_epi_pct", "layer_gradient_pp"}
        if isinstance(value, StudyMeasurementData) and value.stress_echo is None:
            # А.11: the stress-echo scoring is written only when the user
            # scored something — a study without stress data keeps the exact
            # wire shape older schemas accept.
            fields = fields - {"stress_echo"}
        if isinstance(value, Contour):
            if value.geometry_kind == "trace":
                fields = fields - {"geometry_kind"}
            if not value.auto_edited:
                fields = fields - {"auto_edited"}
            if not value.auto_generated:
                fields = fields - {"auto_generated"}
        if isinstance(value, DopplerIntervalMarker):
            fields = fields - {
                name for name in ("start_velocity_cm_s", "end_velocity_cm_s") if getattr(value, name) is None
            }
        if isinstance(value, (DopplerPeakMarker, DopplerIntervalMarker, DopplerTrace)):
            if not (value.sop_instance_uid or value.frame_index is not None):
                # A marker measured before lineage was recorded keeps its old wire
                # shape; an empty source is not written as ``null`` noise.
                fields = fields - {"sop_instance_uid", "frame_index"}
            if value.accepted:
                # The default decision stays implicit, so the byte shape of an
                # all-accepted record does not change (issue 559).
                fields = fields - {"accepted"}
        return {name: _encode(getattr(value, name)) for name in sorted(fields)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (tuple, list)):
        return [_encode(item) for item in value]
    return value


def _decode_optional(value: Any, args: tuple[Any, ...]) -> Any:
    """Try every union member; the first that decodes wins.

    ``str | None`` must prefer ``str`` for ``"x"`` and only accept ``None`` for
    ``None``, so members are attempted in their declared order.
    """
    for arg in args:
        try:
            return _decode(value, arg)
        except (ValueError, TypeError, MeasurementStorageError):
            pass
    raise MeasurementStorageError("invalid")


def _decode_none(value: Any) -> None:
    if value is not None:
        raise MeasurementStorageError("invalid")
    return None


def _decode_sequence(value: Any, origin: Any, args: tuple[Any, ...]) -> list[Any] | tuple[Any, ...]:
    """JSON only ever carries lists; a fixed tuple arity must match exactly."""
    if not isinstance(value, list):
        raise MeasurementStorageError("invalid")
    if origin is list or (len(args) == 2 and args[1] is Ellipsis):
        items = [_decode(item, args[0]) for item in value]
    else:
        if len(value) != len(args):
            raise MeasurementStorageError("invalid")
        items = [_decode(item, hint) for item, hint in zip(value, args)]
    return tuple(items) if origin is tuple else items


def _decode_key(key: Any, key_hint: Any) -> Any:
    """Rebuild an ``int`` key from a JSON string; any other key type must match exactly."""
    if key_hint is int and type(key) is str:
        try:
            key = int(key)
        except ValueError:
            raise MeasurementStorageError("invalid") from None
    if type(key) is not key_hint:
        raise MeasurementStorageError("invalid")
    return key


def _decode_mapping(value: Any, args: tuple[Any, ...]) -> dict[Any, Any]:
    # А.11 (issue 649): the stress-echo scoring carries ``dict[int, int]``.
    # JSON turns every key into a string, so an int key hint accepts the
    # canonical numeric strings back — anything else stays invalid.
    if not isinstance(value, dict):
        raise MeasurementStorageError("invalid")
    key_hint, value_hint = args
    return {_decode_key(key, key_hint): _decode(item, value_hint) for key, item in value.items()}


def _decode_dataclass(value: Any, hint: Any) -> Any:
    """Strictly allowlisted object shape; absent optional fields keep their default."""
    declared = dataclasses.fields(hint)
    fields = FIELDS if hint is StudyMeasurementData else {field.name for field in declared}
    if not isinstance(value, dict):
        raise MeasurementStorageError("invalid")
    # Fields added after a document was written keep their default value;
    # this is what makes additive model fields (measurement_id in v2)
    # readable from older documents instead of turning them into corruption.
    optional = {
        field.name
        for field in declared
        if field.default is not dataclasses.MISSING or field.default_factory is not dataclasses.MISSING
    }
    if not set(value) >= fields - optional or not set(value) <= fields:
        raise MeasurementStorageError("invalid")
    hints = get_type_hints(hint)
    return hint(**{key: _decode(item, hints[key]) for key, item in value.items()})


def _decode_enum(value: Any, hint: Any) -> Any:
    return hint(value)


def _decode_float(value: Any) -> float:
    """JSON ints are acceptable floats; bools and non-finite numbers are not."""
    if type(value) not in (int, float) or not math.isfinite(value):
        raise MeasurementStorageError("invalid")
    return float(value)


def _decode_scalar(value: Any, hint: Any) -> Any:
    if hint in (str, int, bool) and type(value) is hint:
        return value
    raise MeasurementStorageError("invalid")


def _decode(value: Any, hint: Any) -> Any:
    """Rebuild a typed value from JSON against its declared type hint.

    The dispatch order is deliberate: containers first (their ``origin`` also
    matches nothing else), then allowlisted dataclasses, then enums, then the
    scalar checks that must reject ``bool`` where an ``int`` is expected.
    """
    origin, args = get_origin(hint), get_args(hint)
    if origin in (Union, types.UnionType):
        return _decode_optional(value, args)
    if hint is type(None):
        return _decode_none(value)
    if origin in (tuple, list):
        return _decode_sequence(value, origin, args)
    if origin is dict:
        return _decode_mapping(value, args)
    if hint in TYPES:
        return _decode_dataclass(value, hint)
    if hint is DopplerKind or (isinstance(hint, type) and issubclass(hint, Enum)):
        return _decode_enum(value, hint)
    if hint is float:
        return _decode_float(value)
    return _decode_scalar(value, hint)


def _unique(pairs: Iterable[tuple[Any, Any]]) -> dict[Any, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise MeasurementStorageError("invalid")
        result[key] = value
    return result


def _limits(value: object, depth: int = 0, budget: list[int] | None = None) -> None:
    if budget is None:
        budget = [2_000_000]
    budget[0] -= 1
    if depth > 32 or budget[0] < 0:
        raise MeasurementStorageError("limit")
    if isinstance(value, str) and len(value) > 4096:
        raise MeasurementStorageError("limit")
    if isinstance(value, float) and not math.isfinite(value):
        raise MeasurementStorageError("invalid")
    if isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            _limits(item, depth + 1, budget)


def _validate_bsa_basis(basis: BsaBasis | None) -> None:
    """A recorded BSA must be self-consistent: a source implies a value and vice versa."""
    if basis is None:
        return
    if basis.source not in (BSA_SOURCE_DERIVED, BSA_SOURCE_MANUAL, BSA_SOURCE_MISSING):
        raise MeasurementStorageError("invalid")
    if basis.source == BSA_SOURCE_MISSING:
        if basis.value is not None:
            raise MeasurementStorageError("invalid")
    elif basis.value is None or not 0 < basis.value <= MAX_MANUAL_BSA_M2:
        raise MeasurementStorageError("invalid")
    for metric, limit in ((basis.height_cm, 300.0), (basis.weight_kg, 700.0)):
        if metric is not None and not 0 < metric <= limit:
            raise MeasurementStorageError("invalid")


# ── validation of a decoded study ───────────────────────────────────────────
#
# ``validate_data`` is a thin dispatcher over :data:`_DATA_VALIDATORS`: each
# rule family is one small function, and the families run in a fixed order.
# The first failing rule decides the error code (``invalid``, ``source``,
# ``limit`` or ``unaccepted``), so the order of the table is part of the
# storage contract — a new family goes where it belongs, not at the end.
# Every rule is written as the condition that *rejects* the document.

#: The ``sources`` map of a document: SOP Instance UID → fingerprint/frames/spacing.
_Sources = dict[str, Any]
#: One rule family of a stored study; raises :class:`MeasurementStorageError`.
_DataValidator = Callable[[StudyMeasurementData, _Sources], None]

#: Body metrics: value field, source field and the widest physiological value.
_ANTHROPOMETRY: tuple[tuple[str, str, int], ...] = (
    ("height_cm", "height_source", 300),
    ("weight_kg", "weight_source", 700),
)
_ANTHROPOMETRY_SOURCES = ("unset", "dicom", "manual", "cleared")
#: Sources that mean «no value»: a value is present exactly when the source is not one of them.
_ANTHROPOMETRY_EMPTY_SOURCES = ("cleared", "unset")
_DOPPLER_MODES = ("", "CW", "PW", "TDI")
_FRESHNESS_STATES = ("fresh", "stale", "unverified", "unavailable")
_QC_STATES = ("valid", "review", "invalid", "unverified")
#: Every ``*_by_instance[_frame]`` collection; a ``_frame`` one is keyed by (UID, frame).
#: Sorted, so the first reported error does not depend on string hashing.
_INSTANCE_FIELDS: tuple[str, ...] = tuple(sorted(name for name in FIELDS if "by_instance" in name))
_CALIBRATION_FIELDS = (
    "doppler_calibration_by_instance",
    "doppler_calibration_by_instance_frame",
    "mmode_calibration_by_instance",
)
_DOPPLER_FIELDS = ("doppler_by_instance", "doppler_by_instance_frame")
_PRIMARY_FIELDS = ("contours", "linear_measurements", "vessel_measurements")


def _reject(condition: bool, code: str = "invalid") -> None:
    """Raise the safe storage error ``code`` when ``condition`` holds."""
    if condition:
        raise MeasurementStorageError(code)


def _reject_text(value: str, limit: int, *, required: bool = False) -> None:
    """A string longer than ``limit`` (or empty, when ``required``) is invalid."""
    _reject((required and not value) or len(value) > limit)


def _reject_count(items: tuple[Any, ...], limit: int) -> None:
    """More than ``limit`` items is a ``limit`` error, not corruption."""
    _reject(len(items) > limit, "limit")


def _reject_unknown_source(sources: _Sources, uid: str, frame: int | None = None) -> None:
    """The UID must be a source of the document and the frame (when given) one of its frames."""
    _reject(uid not in sources, "source")
    count = sources[uid]["frames"]
    if frame is not None:
        _reject(type(frame) is not int or not 0 <= frame < count, "source")


def _validate_imt(data: StudyMeasurementData, sources: _Sources) -> None:
    try:
        validate_imt_storage(data.imt_measurements, sources)
    except ImtRefusal as exc:
        raise MeasurementStorageError("invalid") from exc


def _validate_anthropometry(data: StudyMeasurementData, sources: _Sources) -> None:
    """Height and weight: a known source, a physiological value, a value exactly when the source has one."""
    for value_field, source_field, limit in _ANTHROPOMETRY:
        value = getattr(data, value_field)
        source = getattr(data, source_field)
        _reject(source not in _ANTHROPOMETRY_SOURCES)
        _reject(value is not None and not 0 < value <= limit)
        _reject((source in _ANTHROPOMETRY_EMPTY_SOURCES) != (value is None))


def _validate_bsa(data: StudyMeasurementData, sources: _Sources) -> None:
    """The manual BSA input and the basis of the stored results."""
    _reject(data.manual_bsa_m2 is not None and not 0 < data.manual_bsa_m2 <= MAX_MANUAL_BSA_M2)
    _validate_bsa_basis(data.bsa_basis)


def _validate_primary_sources(data: StudyMeasurementData, sources: _Sources) -> None:
    """Contours, calipers and vessels name a known source and frame; a multi-frame clip needs the frame."""
    for field in _PRIMARY_FIELDS:
        for item in getattr(data, field):
            _reject_unknown_source(sources, item.sop_instance_uid, item.frame_index)
            _reject(item.frame_index is None and sources[item.sop_instance_uid]["frames"] > 1, "source")
            _reject(isinstance(item, Contour) and item.review_pending, "unaccepted")


def _validate_instance_entries(data: StudyMeasurementData, sources: _Sources) -> None:
    """Per-instance collections reference known sources/frames, each key at most once."""
    for name in _INSTANCE_FIELDS:
        seen: set[tuple[str, int | None]] = set()
        for entry in getattr(data, name):
            frame = entry[1] if name.endswith("_frame") else None
            _reject_unknown_source(sources, entry[0], frame)
            key = (entry[0], frame)
            _reject(key in seen)
            seen.add(key)


def _validate_calibration_state(calibration: DopplerCalibrationState | MmodeCalibrationState) -> None:
    _reject(calibration.roi.width <= 0 or calibration.roi.height <= 0)
    if isinstance(calibration, DopplerCalibrationState):
        _reject(
            calibration.velocity_sign not in (-1, 1)
            or calibration.time_span_ms < 0
            or calibration.velocity_span_cm_s < 0
            or calibration.velocity_per_pixel_cm_s == 0
        )
        return
    for value in (calibration.vertical_mm_per_pixel, calibration.horizontal_ms_per_pixel):
        _reject(value is not None and value <= 0)


def _validate_calibration_states(data: StudyMeasurementData, sources: _Sources) -> None:
    """Doppler and M-mode calibrations have a non-empty ROI and usable scales."""
    for field in _CALIBRATION_FIELDS:
        for entry in getattr(data, field):
            _validate_calibration_state(entry[-1])


def _validate_contour(item: Contour) -> None:
    if (
        item.geometry_kind not in {"trace", "landmark_prior"}
        or type(item.auto_edited) is not bool
        or type(item.auto_generated) is not bool
        or len(item.points) < 3
        or len(item.measurement_label or "") > 256
    ):
        raise MeasurementStorageError("invalid")


def _validate_contours(data: StudyMeasurementData, sources: _Sources) -> None:
    for item in data.contours:
        _validate_contour(item)


def _validate_linear_measurements(data: StudyMeasurementData, sources: _Sources) -> None:
    for item in data.linear_measurements:
        _reject(len(item.label) > 256 or item.pixel_length < 0 or type(item.submillimeter) is not bool)
        _reject(item.doppler_mode not in _DOPPLER_MODES)


class _RepeatLedger:
    """Repeat rules of one marker list (the peaks, intervals or traces of one DTO).

    An empty id keeps the historical identity: at most one marker per label
    may omit it, so old documents stay unambiguous.  A label holds at most
    :data:`MAX_REPEATS_PER_PARAMETER` repeats.
    """

    def __init__(self) -> None:
        self._seen: set[tuple[str, str]] = set()
        self._per_label: dict[str, int] = {}

    def add(self, label: str, measurement_id: str, mode: str = "", accepted: object = True) -> None:
        _reject(len(label) > 256 or len(measurement_id) > 256)
        _reject(mode not in _DOPPLER_MODES or type(accepted) is not bool)
        key = (label, measurement_id)
        _reject(key in self._seen)
        self._seen.add(key)
        count = self._per_label.get(label, 0) + 1
        _reject(count > MAX_REPEATS_PER_PARAMETER, "limit")
        self._per_label[label] = count


def _validate_doppler_repeats(data: StudyMeasurementData, sources: _Sources) -> None:
    """Every peak/interval/trace list of every Doppler DTO obeys the repeat rules on its own."""
    for field in _DOPPLER_FIELDS:
        for entry in getattr(data, field):
            dto = entry[-1]
            for markers in (dto.peaks, dto.intervals, dto.traces):
                ledger = _RepeatLedger()
                for item in markers:
                    # Intervals carry no acquisition mode (ms need no units).
                    ledger.add(item.label, item.measurement_id, getattr(item, "mode", ""), item.accepted)


def _validate_simpson_areas(data: StudyMeasurementData, sources: _Sources) -> None:
    for uid, _, frame, area in data.simpson_area_by_frame:
        _reject_unknown_source(sources, uid, frame)
        _reject(area < 0)


def _validate_manual_spacing(data: StudyMeasurementData, sources: _Sources) -> None:
    for _, spacing in data.manual_spacing_by_instance:
        _reject(any(v <= 0 for v in spacing))


def _validate_mmode_time(data: StudyMeasurementData, sources: _Sources) -> None:
    for _, value in data.mmode_time_by_instance:
        _reject(value <= 0)


def _validate_primary_identity(data: StudyMeasurementData, sources: _Sources) -> None:
    """The measurement id and revision of every primary measurement."""
    primaries: tuple[Contour | LinearMeasurement | VesselMeasurement, ...] = (
        *data.contours,
        *data.linear_measurements,
        *data.vessel_measurements,
    )
    for primary in primaries:
        _reject(len(primary.measurement_id) > 256)
        _reject(type(primary.revision) is not int or primary.revision < 0)


def _manual_value_out_of_range(manual: ManualCalculatorInput) -> bool:
    """The input id is unknown to the calculator registry, or the value is outside its editor range."""
    from echo_personal_tool.domain.calculators.registry import input_spec

    spec = input_spec(manual.input_id)
    return (
        spec is None
        or type(manual.value) not in (int, float)
        or not math.isfinite(manual.value)
        or not spec.editor_range[0] <= manual.value <= spec.editor_range[1]
    )


def _validate_manual_calculator_inputs(data: StudyMeasurementData, sources: _Sources) -> None:
    """An explicit disk allowlist for primary manual calculator values.

    The registry chooses the canonical unit; this snapshot deliberately stores
    no localized widget string, display cache, SOP UID or frame for them.
    """
    _reject_count(data.manual_calculator_inputs, 64)
    seen: set[str] = set()
    for manual in data.manual_calculator_inputs:
        _reject(not manual.input_id or len(manual.input_id) > 64 or manual.input_id in seen)
        seen.add(manual.input_id)
        _reject(manual.origin != MANUAL_CALCULATOR_ORIGIN)
        _reject(type(manual.revision) is not int or not 1 <= manual.revision <= 1_000_000_000)
        _reject(_manual_value_out_of_range(manual))


def _validate_method_identity(method: MethodIdentity) -> None:
    _reject_text(method.method_id, 256, required=True)
    _reject(method.semantics_version < 0 or method.semantics_version > 100)
    for text in (method.algorithm_version, method.config_digest, method.model_id, method.model_hash):
        _reject_text(text, 256)


def _validate_input_reference(ref: InputReference) -> None:
    _reject_text(ref.measurement_id, 256, required=True)
    _reject(type(ref.revision) is not int or ref.revision < 0)
    _reject_text(ref.kind, 64)
    _reject_text(ref.label, 256)


def _validate_calibration_ref(cal: CalibrationRef) -> None:
    _reject_text(cal.kind, 64)
    _reject_text(cal.version or "", 64)


def _validate_result_qc(qc: ResultQC) -> None:
    _reject(qc.status not in _QC_STATES)
    _reject_count(qc.reasons, 16)
    for reason in qc.reasons:
        _reject_text(reason, 256)
    _reject_text(qc.fallback, 256)


def _validate_source_identity(source: SourceIdentity) -> None:
    _reject_text(source.study_uid, 256, required=True)
    _reject_text(source.sop_instance_uid, 256)
    _reject_text(source.series_uid, 256)
    _reject(source.frame_index is not None and (type(source.frame_index) is not int or source.frame_index < 0))


def _validate_one_provenance(prov: ResultProvenance) -> None:
    """Bounds of one result's provenance record, field by field."""
    _validate_method_identity(prov.method)
    _reject(prov.freshness not in _FRESHNESS_STATES)
    _reject_count(prov.freshness_reasons, 16)
    for reason in prov.freshness_reasons:
        _reject_text(reason, 64)
    _reject_count(prov.inputs, 1000)
    for ref in prov.inputs:
        _validate_input_reference(ref)
    _reject_count(prov.calibration, 32)
    for cal in prov.calibration:
        _validate_calibration_ref(cal)
    _reject_text(prov.units, 64)
    _reject_text(prov.definition, 1024)
    _reject_text(prov.family, 64)
    _validate_result_qc(prov.qc)
    if prov.source is not None:
        _validate_source_identity(prov.source)


def _validate_result_provenances(data: StudyMeasurementData, sources: _Sources) -> None:
    """Each derived result has a unique, bounded id and a bounded provenance record."""
    seen: set[str] = set()
    for prov in data.result_provenance:
        _reject_text(prov.result_id, 256, required=True)
        _reject(prov.result_id in seen)
        seen.add(prov.result_id)
        _validate_one_provenance(prov)


#: Every rule family of a stored study, in the order they run (see above).
_DATA_VALIDATORS: tuple[_DataValidator, ...] = (
    _validate_imt,
    _validate_anthropometry,
    _validate_bsa,
    _validate_primary_sources,
    _validate_instance_entries,
    _validate_calibration_states,
    _validate_contours,
    _validate_linear_measurements,
    _validate_doppler_repeats,
    _validate_simpson_areas,
    _validate_manual_spacing,
    _validate_mmode_time,
    _validate_primary_identity,
    _validate_manual_calculator_inputs,
    _validate_result_provenances,
)


def validate_data(data: StudyMeasurementData, sources: dict) -> None:
    """Check a decoded study against its ``sources``; the first violated rule raises its safe error code."""
    for validator in _DATA_VALIDATORS:
        validator(data, sources)


def dumps(record: dict) -> bytes:
    try:
        wire = {**record, "data": _encode(record["data"])}
        payload = json.dumps(wire, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        # Apply exactly the same validation to locally written and imported documents.
        loads(payload)
    except MeasurementStorageError:
        raise
    except RecursionError as exc:
        raise MeasurementStorageError("limit") from exc
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        # Encoding/allowlist drift must not surface as a generic "io" failure.
        raise MeasurementStorageError("invalid") from exc
    return payload


_V1_KEYS = {"format", "schema_version", "study_uid", "revision", "saved_at", "sources", "data"}
# Schema versions 2–4 share the same top-level envelope; additions live in the
# explicitly allowlisted ``StudyMeasurementData`` projection.
_V2_PLUS_KEYS = _V1_KEYS | {"measurement_semantics_version"}
# Optional opaque 32-hex local user IDs (omitted in single-user mode so legacy
# documents keep their exact wire shape).
_OPTIONAL_AUTHOR_KEYS = frozenset({"created_by", "updated_by"})
# Optional local-signature envelope (#624): written only on studies that carry
# a signed protocol, so unsigned records keep their exact wire shape.
_OPTIONAL_SIGNATURE_KEYS = frozenset({"lifecycle", "signatures", "addenda"})
_AUTHOR_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _collapse_legacy_label(items: tuple[Any, ...], *, identity_of: Callable[[Any], tuple[str, str]]) -> tuple[Any, ...]:
    """Collapse version-1 duplicates, keeping the newest marker of each label.

    Version 1 stored one measurement per label; a second measurement replaced
    the first everywhere the value was shown or merged.  Documents written with
    the old append-only overlay therefore contain stale markers that version 1
    never displayed.  Collapsing them keeps the visible result identical and
    makes the document unambiguous for the version-2 repeat rules.
    """
    newest_index: dict[tuple[str, str], int] = {}
    for index, item in enumerate(items):
        newest_index[identity_of(item)] = index
    kept = set(newest_index.values())
    return tuple(item for index, item in enumerate(items) if index in kept)


def _stamp_trace_ids(traces: tuple[DopplerTrace, ...]) -> tuple[DopplerTrace, ...]:
    """Give id-less traces a deterministic identity.

    Version 1 could only store one trace per label, yet the multi-beat
    auto-trace already produced several.  They stay repeats (D-23) instead of
    turning the document into an ambiguity the validator must reject.  The
    position inside the document makes the identity stable across reads.
    """
    return tuple(
        trace if trace.measurement_id else dataclasses.replace(trace, measurement_id=f"legacy:{index}")
        for index, trace in enumerate(traces)
    )


def _stamp_contour_ids(contours: tuple) -> tuple:
    """Assign stable IDs to legacy contours without measurement_id (QH-1b.1).

    Migration rule: position inside the document makes the identity stable
    across reads, similar to trace stamping. Revision stays 0 for legacy.
    """
    return tuple(
        c if getattr(c, "measurement_id", "") else dataclasses.replace(c, measurement_id=f"legacy:contour:{index}")
        for index, c in enumerate(contours)
    )


def _stamp_linear_ids(measurements: tuple) -> tuple:
    return tuple(
        m if getattr(m, "measurement_id", "") else dataclasses.replace(m, measurement_id=f"legacy:linear:{index}")
        for index, m in enumerate(measurements)
    )


def _stamp_vessel_ids(measurements: tuple) -> tuple:
    return tuple(
        m if getattr(m, "measurement_id", "") else dataclasses.replace(m, measurement_id=f"legacy:vessel:{index}")
        for index, m in enumerate(measurements)
    )


def migrate(record: dict) -> dict:
    """Upgrade a supported older document to the current version (pure).

    v1 -> v2: collapse duplicate Doppler labels, stamp trace IDs (D-23).
    v1/v2 -> v3 (QH-1b.1): stamp stable IDs for primary measurements without ID,
    keep result_provenance empty (old derived results become UNVERIFIED per spec §5.3.3).
    v1/v2/v3 -> v4: ``manual_calculator_inputs`` keeps its empty default and
    ``manual_bsa_m2``/``bsa_basis`` stay absent — the reader never guesses a
    manual value for historical records, and an older document recorded no BSA:
    guessing one would turn an unverified record into a seemingly verified one
    (spec §5.3.3).
    Pure migration, no I/O.
    """
    if record.get("schema_version") == VERSION:
        return record
    data: StudyMeasurementData = record["data"]
    doppler_fields = ("doppler_by_instance", "doppler_by_instance_frame")
    migrated = data
    # Doppler repeat migration (v1 -> v2)
    for field in doppler_fields:
        entries = getattr(migrated, field)
        if not entries:
            continue
        rebuilt = []
        for entry in entries:
            dto = entry[-1]
            peaks = (
                _collapse_legacy_label(dto.peaks, identity_of=lambda marker: (marker.label, marker.measurement_id))
                if any(not marker.measurement_id for marker in dto.peaks)
                else dto.peaks
            )
            intervals = (
                _collapse_legacy_label(dto.intervals, identity_of=lambda marker: (marker.label, marker.measurement_id))
                if any(not marker.measurement_id for marker in dto.intervals)
                else dto.intervals
            )
            rebuilt.append(
                entry[:-1]
                + (DopplerMeasurementDTO(peaks=peaks, intervals=intervals, traces=_stamp_trace_ids(dto.traces)),)
            )
        # `field` is the DTO collection name read from the document, so `replace`
        # cannot be typed for it.
        migrated = dataclasses.replace(migrated, **{field: tuple(rebuilt)})  # type: ignore[arg-type]  # field name read from the document
    # Primary measurement ID stamping (v1/v2 -> v3, QH-1b.1)
    # Only when IDs are missing — keeps old docs unambiguous for provenance refs.
    if any(not getattr(c, "measurement_id", "") for c in migrated.contours):
        migrated = dataclasses.replace(migrated, contours=_stamp_contour_ids(migrated.contours))
    if any(not getattr(m, "measurement_id", "") for m in migrated.linear_measurements):
        migrated = dataclasses.replace(migrated, linear_measurements=_stamp_linear_ids(migrated.linear_measurements))
    if any(not getattr(m, "measurement_id", "") for m in migrated.vessel_measurements):
        migrated = dataclasses.replace(migrated, vessel_measurements=_stamp_vessel_ids(migrated.vessel_measurements))
    # result_provenance is optional with default () — old docs keep empty,
    # so derived results become UNVERIFIED per spec §5.3.3, primary data saved.
    return {
        **record,
        "schema_version": VERSION,
        "measurement_semantics_version": SEMANTICS_VERSION,
        "data": migrated,
    }


def _validate_signature_envelope(record: dict) -> None:
    """Validate the optional #624 signature fields of a v7 record (structural only).

    The lifecycle guard semantics (a signed revision is never overwritten
    silently) live in :class:`MeasurementRepository`; here we only guarantee
    that whatever is on disk is well-formed and internally consistent.
    """
    from echo_personal_tool.domain.exceptions import ReportSignatureError
    from echo_personal_tool.domain.models.report_signature import (
        VALID_LIFECYCLES,
        lifecycle_for_history,
        validate_addendum_history,
        validate_receipt_history,
    )

    try:
        lifecycle = record.get("lifecycle", "draft")
        if not isinstance(lifecycle, str) or lifecycle not in VALID_LIFECYCLES:
            raise MeasurementStorageError("invalid")
        signatures_raw = record.get("signatures", [])
        addenda_raw = record.get("addenda", [])
        if not isinstance(signatures_raw, list) or not isinstance(addenda_raw, list):
            raise MeasurementStorageError("invalid")
        signatures = validate_receipt_history(signatures_raw)
        addenda = validate_addendum_history(addenda_raw)
        derived = lifecycle_for_history(signatures=signatures, addenda=addenda).value
        if lifecycle != derived:
            raise MeasurementStorageError("invalid")
    except ReportSignatureError as exc:
        raise MeasurementStorageError("invalid") from exc


def _envelope_or_limit(payload: bytes) -> dict[Any, Any]:
    """Parse one JSON object with duplicate-key rejection and hard depth/size budgets."""
    if len(payload) > MAX_DOCUMENT_BYTES:
        raise MeasurementStorageError("limit")
    record: dict[Any, Any] = json.loads(payload, object_pairs_hook=_unique)
    _limits(record)
    return record


def _schema_version(record: dict[Any, Any]) -> int:
    version = record.get("schema_version")
    if type(version) is not int or version not in range(MIN_SUPPORTED_VERSION, VERSION + 1):
        raise MeasurementStorageError("version")
    return version


def _check_keys(record: dict[Any, Any], version: int) -> set[str]:
    """Required keys, the version's optional extras, and nothing else."""
    required_keys = _V1_KEYS if version == 1 else _V2_PLUS_KEYS
    record_keys = set(record)
    extra_keys = record_keys - required_keys
    if not required_keys.issubset(record_keys):
        raise MeasurementStorageError("invalid")
    allowed_extra = set(_OPTIONAL_AUTHOR_KEYS)
    if version >= VERSION:
        allowed_extra |= _OPTIONAL_SIGNATURE_KEYS
    if extra_keys and (version < 2 or not extra_keys.issubset(allowed_extra)):
        raise MeasurementStorageError("invalid")
    return extra_keys


def _check_optional_parts(record: dict[Any, Any], extra_keys: set[str]) -> None:
    """Author IDs are opaque 32-hex values; signature extras are self-validating."""
    for author_key in extra_keys & _OPTIONAL_AUTHOR_KEYS:
        author_val = record.get(author_key)
        if not isinstance(author_val, str) or not _AUTHOR_ID_RE.fullmatch(author_val):
            raise MeasurementStorageError("invalid")
    if extra_keys & _OPTIONAL_SIGNATURE_KEYS:
        _validate_signature_envelope(record)


def _check_semantics(record: dict[Any, Any], version: int) -> None:
    if version < 2:
        return
    semantics = record.get("measurement_semantics_version")
    if type(semantics) is not int or semantics not in range(MIN_SUPPORTED_SEMANTICS, SEMANTICS_VERSION + 1):
        raise MeasurementStorageError("version")


def _check_identity(record: dict[Any, Any]) -> None:
    """Study identity, monotonic revision and a timezone-aware save time."""
    study_key(record["study_uid"])
    if type(record["revision"]) is not int or record["revision"] < 1:
        raise MeasurementStorageError("invalid")
    if datetime.fromisoformat(record["saved_at"]).tzinfo is None:
        raise MeasurementStorageError("invalid")


def _check_source_entry(uid: Any, source: Any) -> None:
    if not isinstance(uid, str) or not uid or len(uid) > 256:
        raise MeasurementStorageError("source")
    if set(source) != {"fingerprint", "frames", "spacing"}:
        raise MeasurementStorageError("source")
    if not re.fullmatch(r"[0-9a-f]{64}", source["fingerprint"]):
        raise MeasurementStorageError("source")
    if type(source["frames"]) is not int or source["frames"] <= 0:
        raise MeasurementStorageError("source")
    spacing = source["spacing"]
    if spacing is not None and (
        not isinstance(spacing, list)
        or len(spacing) != 2
        or any(type(value) not in (int, float) or value <= 0 for value in spacing)
    ):
        raise MeasurementStorageError("source")


def _check_sources(record: dict[Any, Any]) -> dict[str, Any]:
    """Every referenced instance is fingerprinted, sized and positively scaled."""
    sources = record["sources"]
    if not isinstance(sources, dict) or len(sources) > 10000:
        raise MeasurementStorageError("invalid")
    for uid, source in sources.items():
        _check_source_entry(uid, source)
    return sources


def _check_data(record: dict[Any, Any], sources: dict[str, Any], version: int) -> dict[Any, Any]:
    """Decode, migrate older documents, then apply the rule table and lineage check.

    Migration returns a new envelope, so the migrated record is handed back and
    returned by ``loads``; the caller must never see the pre-migration shape.
    """
    record["data"] = _decode(record["data"], StudyMeasurementData)
    if version < VERSION:
        migrated: dict[Any, Any] = migrate(record)
        record = migrated
    validate_data(record["data"], sources)
    if any(item.source.study_uid != record["study_uid"] for item in record["data"].imt_measurements):
        raise MeasurementStorageError("source")
    return record


def loads(payload: bytes) -> dict:
    """Read one measurement document, or raise a safe error code.

    The envelope is checked before the payload is decoded, and decoding happens
    before validation: a structurally broken document is reported as ``invalid``
    instead of surfacing a later rule's code.
    """
    try:
        record = _envelope_or_limit(payload)
        if not isinstance(record, dict) or record.get("format") != FORMAT:
            raise MeasurementStorageError("invalid")
        version = _schema_version(record)
        extra_keys = _check_keys(record, version)
        _check_optional_parts(record, extra_keys)
        _check_semantics(record, version)
        _check_identity(record)
        sources = _check_sources(record)
        return _check_data(record, sources, version)
    except MeasurementStorageError:
        raise
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError, AttributeError) as exc:
        raise MeasurementStorageError("invalid") from exc
