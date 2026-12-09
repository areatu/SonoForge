"""Session-scoped measurement accumulation for an open study folder."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, replace

from echo_personal_tool.domain.calculators.models import CalculationsSnapshot
from echo_personal_tool.domain.doppler_catalog import (
    canonical_interval_label,
    canonical_peak_label,
    canonical_trace_label,
)
from echo_personal_tool.domain.models import Contour, LinearMeasurement
from echo_personal_tool.domain.models.calibration import CalibrationContext, invalidate_dependents
from echo_personal_tool.domain.models.doppler import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.doppler_roi import DopplerCalibrationState
from echo_personal_tool.domain.models.frame_panels import MmodeCalibrationState
from echo_personal_tool.domain.models.imt import ImtDraft, ImtRefusal
from echo_personal_tool.domain.models.manual_calculator_input import ManualCalculatorInput
from echo_personal_tool.domain.models.measurements import StrainReport
from echo_personal_tool.domain.models.report_repeat import ReportRepeat
from echo_personal_tool.domain.models.result_provenance import BsaBasis, ResultProvenance
from echo_personal_tool.domain.models.stress_echo import StressEchoAssessment
from echo_personal_tool.domain.models.vessel_measurement import VesselMeasurement
from echo_personal_tool.domain.services.contour_geometry import polygon_area_mm2
from echo_personal_tool.domain.services.doppler_freshness import DopplerBasis
from echo_personal_tool.domain.services.doppler_repeats import merge_newest_wins
from echo_personal_tool.domain.services.imt_validation import MAX_IMT_MEASUREMENTS, imt_key, validate_imt
from echo_personal_tool.domain.services.pixel_spacing_resolver import manual_calibration_context
from echo_personal_tool.domain.services.report_selection import (
    candidate_readings,
    contour_candidate_text,
    select_report_sources,
)
from echo_personal_tool.domain.services.simpson_freshness import SimpsonBasis

if False:  # TYPE_CHECKING guard for persisted provenance bases
    pass

#: Upper bound of a stored manual BSA (m²). The calculator editor allows
#: 0.05..4.0 (``InputSpec("bsa")``); the document must not accept a wider range
#: than the UI that produced it.
_MAX_BSA_M2 = 4.0


def merge_doppler_peaks(
    existing: tuple[DopplerPeakMarker, ...],
    incoming: tuple[DopplerPeakMarker, ...],
) -> tuple[DopplerPeakMarker, ...]:
    """Merge peak measurements, keeping repeated measurements of one parameter.

    A marker with an identity (``measurement_id``) is replaced in place when
    the same identity arrives again, and appended otherwise — this is how
    several beats of the same parameter coexist (D-23) while an edited marker
    stays one measurement.  Legacy markers without an identity keep the old
    replace-by-label behavior.
    """
    return merge_newest_wins(
        existing,
        incoming,
        identity_of=lambda marker: (canonical_peak_label(marker.label), marker.measurement_id),
        label_of=lambda marker: canonical_peak_label(marker.label),
    )


def merge_doppler_intervals(
    existing: tuple[DopplerIntervalMarker, ...],
    incoming: tuple[DopplerIntervalMarker, ...],
) -> tuple[DopplerIntervalMarker, ...]:
    return merge_newest_wins(
        existing,
        incoming,
        identity_of=lambda marker: (canonical_interval_label(marker.label), marker.measurement_id),
        label_of=lambda marker: canonical_interval_label(marker.label),
    )


def merge_doppler_traces(
    existing: tuple[DopplerTrace, ...],
    incoming: tuple[DopplerTrace, ...],
) -> tuple[DopplerTrace, ...]:
    return merge_newest_wins(
        existing,
        incoming,
        identity_of=lambda trace: (canonical_trace_label(trace.label), trace.measurement_id),
        label_of=lambda trace: canonical_trace_label(trace.label),
    )


def merge_doppler_dtos(
    existing: DopplerMeasurementDTO | None,
    incoming: DopplerMeasurementDTO,
) -> DopplerMeasurementDTO:
    if existing is None:
        return incoming
    return DopplerMeasurementDTO(
        peaks=merge_doppler_peaks(existing.peaks, incoming.peaks),
        intervals=merge_doppler_intervals(existing.intervals, incoming.intervals),
        traces=merge_doppler_traces(existing.traces, incoming.traces),
    )


def with_doppler_source(
    dto: DopplerMeasurementDTO,
    sop_instance_uid: str,
    frame_index: int | None = None,
) -> DopplerMeasurementDTO:
    """Stamp every marker of a DTO with the clip and frame it belongs to.

    The viewer reports a marker without storage context; this session is the
    boundary that already knows both.  Stamping happens here, once, so every
    caller of the setters records the same lineage and the report can later
    answer «откуда значение» for the aggregate (issue 555).  A marker that
    already carries its own clip keeps it — re-saving a marker must not move
    it to whichever frame happens to be open now.
    """

    if not sop_instance_uid:
        return dto

    return replace(
        dto,
        peaks=tuple(
            replace(
                marker,
                sop_instance_uid=marker.sop_instance_uid or sop_instance_uid,
                frame_index=marker.frame_index if marker.frame_index is not None else frame_index,
            )
            for marker in dto.peaks
        ),
        intervals=tuple(
            replace(
                marker,
                sop_instance_uid=marker.sop_instance_uid or sop_instance_uid,
                frame_index=marker.frame_index if marker.frame_index is not None else frame_index,
            )
            for marker in dto.intervals
        ),
        traces=tuple(
            replace(
                marker,
                sop_instance_uid=marker.sop_instance_uid or sop_instance_uid,
                frame_index=marker.frame_index if marker.frame_index is not None else frame_index,
            )
            for marker in dto.traces
        ),
    )


def aggregate_doppler_by_instance(
    by_instance: dict[str, DopplerMeasurementDTO],
) -> DopplerMeasurementDTO | None:
    aggregated: DopplerMeasurementDTO | None = None
    for dto in by_instance.values():
        aggregated = merge_doppler_dtos(aggregated, dto)
    return aggregated


def contour_key(contour: Contour) -> tuple[str, str, str, str]:
    """Stable identity for LV/LA contours within a study session."""
    phase_key = contour.phase
    if contour.chamber.upper() in {"AREA", "VOL"} and contour.measurement_label:
        phase_key = contour.measurement_label
    return (
        contour.sop_instance_uid or "",
        contour.chamber,
        contour.view,
        phase_key,
    )


def contours_for_instance(
    contours: tuple[Contour, ...],
    instance_uid: str,
) -> tuple[Contour, ...]:
    """Return contours scoped to a single DICOM/clip instance."""
    return tuple(contour for contour in contours if contour.sop_instance_uid == instance_uid)


def is_planimeter_contour(contour: Contour) -> bool:
    """True for the generic area/volume planimeter polygons (Площадь1, Объем1, …)."""
    return contour.chamber.upper() in {"AREA", "VOL"}


def merge_contours(
    existing: tuple[Contour, ...],
    incoming: tuple[Contour, ...],
    *,
    authoritative_instance_uid: str | None = None,
) -> tuple[Contour, ...]:
    """Replace contours by instance/chamber/view/phase; ignore empty incoming.

    ``authoritative_instance_uid`` marks a report that lists *all* planimeter
    contours of one clip (the viewer only ever holds the contours of the clip it
    shows). A planimeter polygon of that clip missing from such a report was
    deleted by the operator, so it is dropped here instead of resurfacing the
    next time the clip is opened. LV/LA/RV contours keep merge-only semantics:
    they are re-drawn and refined constantly, and an empty intermediate report
    must not throw an accepted ED/ES contour away.
    """
    if not incoming:
        if authoritative_instance_uid is not None:
            return tuple(
                c
                for c in existing
                if not (c.sop_instance_uid == authoritative_instance_uid and is_planimeter_contour(c))
            )
        return existing
    by_key = {contour_key(contour): contour for contour in existing}
    for contour in incoming:
        by_key[contour_key(contour)] = contour
    merged = tuple(by_key.values())
    if authoritative_instance_uid is None:
        return merged
    kept_planimeter_keys = {contour_key(contour) for contour in incoming if is_planimeter_contour(contour)}
    return tuple(
        contour
        for contour in merged
        if not (
            contour.sop_instance_uid == authoritative_instance_uid
            and is_planimeter_contour(contour)
            and contour_key(contour) not in kept_planimeter_keys
        )
    )


def merge_linear_measurements(
    existing: tuple[LinearMeasurement, ...],
    incoming: tuple[LinearMeasurement, ...],
) -> tuple[LinearMeasurement, ...]:
    """Replace linear measurements by label, frame, and instance.

    An empty ``incoming`` means "this clip has nothing (yet)" — it must never
    wipe the measurements already taken on the other clips of the study, which
    is what the report is built from. Clearing is explicit
    (:meth:`StudyMeasurementSessionStore.reset_measurements`).
    """
    if not incoming:
        return existing
    by_key = {_linear_key(m): m for m in existing}
    by_key.update((_linear_key(m), m) for m in incoming)
    return tuple(by_key.values())


def _linear_key(item: LinearMeasurement) -> tuple[str, int | None, str]:
    return item.label, item.frame_index, item.sop_instance_uid


def replace_linear_measurements_for_instance(
    existing: tuple[LinearMeasurement, ...],
    instance_uid: str,
    incoming: tuple[LinearMeasurement, ...],
) -> tuple[LinearMeasurement, ...]:
    """Authoritative update of one clip's calipers.

    The viewer holds exactly the calipers of the clip it shows, so its report is
    the truth for that clip: calipers it no longer lists were deleted and must
    disappear from the study too (otherwise they come back after a clip switch
    and stay in the report). Other clips are untouched.
    """
    # Updating or revisiting a clip must not make *all* its old calipers
    # newer than those of other clips. Remove only the deleted slots, then
    # replace survivors in place and append genuinely new acquisitions.
    present = {_linear_key(m) for m in incoming}
    kept = tuple(m for m in existing if m.sop_instance_uid != instance_uid or _linear_key(m) in present)
    return merge_linear_measurements(kept, incoming)


def linear_measurements_for_instance(
    measurements: tuple[LinearMeasurement, ...],
    sop_instance_uid: str,
) -> tuple[LinearMeasurement, ...]:
    """Return only measurements belonging to the given instance."""
    return tuple(m for m in measurements if m.sop_instance_uid == sop_instance_uid)


def merge_vessel_measurements(
    existing: tuple[VesselMeasurement, ...],
    incoming: tuple[VesselMeasurement, ...],
) -> tuple[VesselMeasurement, ...]:
    """Replace vessel measurements by site, instance and frame; keep existing on empty.

    The site (``label``) belongs to the key: two named arteries traced on one
    frame must both survive the merge (item 2/4).
    """
    if not incoming:
        return existing
    by_key: dict[tuple[str, int, str], VesselMeasurement] = {}
    for measurement in existing:
        by_key[(measurement.sop_instance_uid, measurement.frame_index, measurement.label)] = measurement
    for measurement in incoming:
        by_key[(measurement.sop_instance_uid, measurement.frame_index, measurement.label)] = measurement
    return tuple(by_key.values())


def vessel_measurements_for_instance(
    measurements: tuple[VesselMeasurement, ...],
    sop_instance_uid: str,
) -> tuple[VesselMeasurement, ...]:
    """Return only vessel measurements belonging to the given instance."""
    return tuple(m for m in measurements if m.sop_instance_uid == sop_instance_uid)


@dataclass(frozen=True)
class StudyMeasurementData:
    contours: tuple[Contour, ...] = ()
    linear_measurements: tuple[LinearMeasurement, ...] = ()
    doppler_by_instance: tuple[tuple[str, DopplerMeasurementDTO], ...] = ()
    doppler_by_instance_frame: tuple[tuple[str, int, DopplerMeasurementDTO], ...] = ()
    doppler_calibration_by_instance: tuple[tuple[str, DopplerCalibrationState], ...] = ()
    doppler_calibration_by_instance_frame: tuple[tuple[str, int, DopplerCalibrationState], ...] = ()
    mmode_calibration_by_instance: tuple[tuple[str, MmodeCalibrationState], ...] = ()
    cine_segment_roi_by_instance: tuple[tuple[str, tuple[float, float, float, float]], ...] = ()
    manual_pixel_spacing: tuple[float, float] | None = None
    manual_spacing_by_instance: tuple[tuple[str, tuple[float, float]], ...] = ()
    #: Active instance's manual calibration context (not persisted itself;
    #: provenance lives in ``calibration_by_instance``).
    manual_calibration: CalibrationContext | None = None
    #: Spatial calibration provenance/revision per instance (#547).  Stored
    #: next to the measurements so a later recalibration can be detected even
    #: when the numeric spacing happens to stay the same.
    calibration_by_instance: tuple[tuple[str, CalibrationContext], ...] = ()
    mmode_time_by_instance: tuple[tuple[str, float], ...] = ()
    height_source: str = "unset"
    weight_source: str = "unset"
    height_cm: float | None = None
    weight_kg: float | None = None
    mmode_time_per_pixel_ms: float | None = None
    vessel_measurements: tuple[VesselMeasurement, ...] = ()
    simpson_area_by_frame: tuple[tuple[str, str, int, float], ...] = ()
    #: Speckle-tracking result of the study (plan §5.3 п.6). Kept per study,
    #: not per instance: GLS_AV is an average over apical views that normally
    #: live in different clips of the same study.
    imt_measurements: tuple[ImtDraft, ...] = ()
    strain: StrainReport | None = None
    #: Stress-echo wall-motion scoring per stage (plan А.11, issue #649).
    #: Manual physician scoring (+ strain-suggested starts) with honest
    #: provenance; the rest/stress comparison travels inside the record.
    #: ``None`` until the user scored something — the wire shape of a study
    #: without stress data stays what older schemas accept.
    stress_echo: StressEchoAssessment | None = None
    #: Provenance for derived results (QH-1b.1, spec §5.2). Empty for legacy docs
    #: (v1/v2) — those results become UNVERIFIED, not automatically FRESH.
    result_provenance: tuple[ResultProvenance, ...] = ()
    #: Active study-scoped values explicitly typed into the calculator panel
    #: (QH-1d). The input id defines the canonical unit. A typed value has no
    #: imaginary SOP/frame reference; resolver provenance stays ``manual``.
    manual_calculator_inputs: tuple[ManualCalculatorInput, ...] = ()
    #: Manual body surface area (m²) typed in the calculators (QH-1b.2, slice 2).
    #: It is the study's single BSA: the panel label, every indexed value, the
    #: report and the PDF use it instead of the Du Bois estimate from height and
    #: weight. ``None`` keeps the estimate. Persisting this one allowlisted
    #: manual input is the first slice of QH-1d; the other calculator inputs
    #: stay in memory until that package lands.
    manual_bsa_m2: float | None = None
    #: The BSA the stored derived results were normalised by *at the last write*.
    #: Frozen on purpose: comparing it with what the open study provides now is
    #: how the panel/report/PDF detect that a record carries numbers computed
    #: from different body metrics (or from a manual value that is gone).
    bsa_basis: BsaBasis | None = None
    #: Per-family recorded bases for S-03 freshness (QH-1b.2, slices 3a–c).
    #: Each is the basis the derived result was computed from at the last
    #: successful write; ``None`` means legacy (unverified) or no result.
    #: They are frozen by the persistence layer at save time and synced back to
    #: RAM, so the panel/report/PDF can compare recorded vs current without
    #: diverging (S-11).
    simpson_basis: SimpsonBasis | None = None
    doppler_basis: DopplerBasis | None = None
    derived_snapshot: CalculationsSnapshot | None = None

    @property
    def has_measurements(self) -> bool:
        """User measurements, excluding automatic patient metadata/calibrations."""
        return bool(
            self.contours
            or self.linear_measurements
            or self.vessel_measurements
            or self.imt_measurements
            or self.simpson_area_by_frame
            or self.strain is not None
            or self.manual_calculator_inputs
            or any(dto.peaks or dto.intervals or dto.traces for _, dto in self.doppler_by_instance)
            or any(dto.peaks or dto.intervals or dto.traces for _, _, dto in self.doppler_by_instance_frame)
        )

    @property
    def active_calibration(self) -> CalibrationContext | None:
        """Calibration to compare stored results against, without UI state."""
        if self.manual_calibration is not None:
            return self.manual_calibration
        by_instance = dict(self.calibration_by_instance)
        for contour in self.contours:
            if contour.sop_instance_uid and contour.sop_instance_uid in by_instance:
                return by_instance[contour.sop_instance_uid]
        return None

    @property
    def doppler_measurement(self) -> DopplerMeasurementDTO | None:
        return aggregate_doppler_by_instance(dict(self.doppler_by_instance))

    @property
    def all_doppler_dto(self) -> DopplerMeasurementDTO | None:
        """Aggregate doppler data across all instances and frames in the study."""
        aggregated = aggregate_doppler_by_instance(dict(self.doppler_by_instance))
        for _uid, _frame, dto in self.doppler_by_instance_frame:
            aggregated = merge_doppler_dtos(aggregated, dto)
        return aggregated


def report_measurement_sources(
    data: StudyMeasurementData, choices: Mapping[str, str], pixel_spacing: tuple[float, float], calibrated: bool
) -> tuple[StudyMeasurementData, tuple[ReportRepeat, ...]]:
    """Project a transient session on the resolved grid; never change the saved study."""
    linear, linear_choices = select_report_sources(data.linear_measurements, choices, readings_of=candidate_readings)
    contours, contour_choices = select_report_sources(
        data.contours,
        choices,
        describe=lambda c: contour_candidate_text(c, pixel_spacing, calibrated),
        readings_of=lambda c: candidate_readings(c, pixel_spacing=pixel_spacing, spacing_calibrated=calibrated),
    )
    vessels, vessel_choices = select_report_sources(data.vessel_measurements, choices)
    projected = replace(data, linear_measurements=linear, contours=contours, vessel_measurements=vessels)
    return projected, linear_choices + contour_choices + vessel_choices


class StudyMeasurementSessionStore:
    """Accumulates raw measurement inputs per study until the app session ends."""

    def __init__(self, on_change: Callable[[str, StudyMeasurementData], None] | None = None) -> None:
        self.on_change = on_change
        self._studies: dict[str, StudyMeasurementData] = {}

    def snapshot(self, study_uid: str) -> StudyMeasurementData:
        return deepcopy(self.get(study_uid))

    def peek(self, study_uid: str) -> StudyMeasurementData | None:
        return self._studies.get(study_uid)

    def restore(self, study_uid: str, data: StudyMeasurementData) -> None:
        """Hydrate without generating an autosave or mutating the supplied record."""
        self._studies[study_uid] = deepcopy(data)

    def activate_instance(self, study_uid: str, instance_uid: str) -> None:
        """Select per-clip calibration without copying or dirtying the whole study."""
        data = self.get(study_uid)
        self._studies[study_uid] = replace(
            data,
            manual_pixel_spacing=dict(data.manual_spacing_by_instance).get(instance_uid),
            manual_calibration=dict(data.calibration_by_instance).get(instance_uid),
            mmode_time_per_pixel_ms=dict(data.mmode_time_by_instance).get(instance_uid),
        )

    def _set(self, study_uid: str, data: StudyMeasurementData) -> None:
        if self._studies.get(study_uid) == data:
            return
        self._studies[study_uid] = data
        if self.on_change is not None:
            self.on_change(study_uid, data)

    def set_instance_spacing(
        self,
        study_uid: str,
        instance_uid: str,
        spacing: tuple[float, float] | None,
        *,
        fallback_calibration: CalibrationContext | None = None,
    ) -> None:
        data = self.get(study_uid)
        values = dict(data.manual_spacing_by_instance)
        calibrations = dict(data.calibration_by_instance)
        if spacing is None:
            values.pop(instance_uid, None)
            calibrations.pop(instance_uid, None)
            if fallback_calibration is not None and fallback_calibration.source != "manual":
                # Clearing a manual override exposes the DICOM scale again; bump
                # its revision so results derived from the override go stale.
                calibrations[instance_uid] = invalidate_dependents(fallback_calibration)
            calibration = None
        else:
            values[instance_uid] = spacing
            previous = calibrations.get(instance_uid)
            calibration = manual_calibration_context(
                spacing,
                revision=(previous.revision if previous is not None else 0) + 1,
            )
            calibrations[instance_uid] = calibration
        self._set(
            study_uid,
            replace(
                data,
                manual_spacing_by_instance=tuple(values.items()),
                manual_pixel_spacing=spacing,
                calibration_by_instance=tuple(calibrations.items()),
                manual_calibration=calibration,
            ),
        )

    def set_instance_calibration(
        self,
        study_uid: str,
        instance_uid: str,
        calibration: CalibrationContext | None,
    ) -> None:
        """Store calibration provenance; ``None`` removes it."""
        data = self.get(study_uid)
        current = dict(data.calibration_by_instance)
        if calibration is None:
            current.pop(instance_uid, None)
        else:
            current[instance_uid] = calibration
        self._set(
            study_uid,
            replace(
                data,
                calibration_by_instance=tuple(current.items()),
                manual_calibration=calibration if calibration is not None and calibration.source == "manual" else None,
            ),
        )

    def get_instance_calibration(self, study_uid: str, instance_uid: str) -> CalibrationContext | None:
        return dict(self.get(study_uid).calibration_by_instance).get(instance_uid)

    def set_instance_mmode_time(self, study_uid: str, instance_uid: str, value: float) -> None:
        data = self.get(study_uid)
        values = dict(data.mmode_time_by_instance)
        values[instance_uid] = value
        self._set(study_uid, replace(data, mmode_time_by_instance=tuple(values.items()), mmode_time_per_pixel_ms=value))

    def fill_dicom_metrics(self, study_uid: str, height_cm: float | None, weight_kg: float | None) -> None:
        data = self.get(study_uid)
        updates: dict[str, object] = {}
        for name, value in (("height", height_cm), ("weight", weight_kg)):
            field = "height_cm" if name == "height" else "weight_kg"
            if getattr(data, name + "_source") == "unset" and value is not None:
                limit = 300 if name == "height" else 700
                if math.isfinite(value) and 0 < value <= limit:
                    updates[field] = float(value)
                    updates[name + "_source"] = "dicom"
        if updates:
            # Field names are chosen at runtime, so `replace` cannot type the kwargs.
            # The field name is chosen at runtime from the incoming update.
            self._set(study_uid, replace(data, **updates))  # type: ignore[arg-type]  # dynamic dataclass field names

    def clear(self) -> None:
        self._studies.clear()

    def __contains__(self, study_uid: str) -> bool:
        return study_uid in self._studies

    def get(self, study_uid: str) -> StudyMeasurementData:
        return self._studies.setdefault(study_uid, StudyMeasurementData())

    def merge_contours(
        self,
        study_uid: str,
        incoming: tuple[Contour, ...],
        *,
        authoritative_instance_uid: str | None = None,
    ) -> None:
        data = self.get(study_uid)
        self._set(
            study_uid,
            replace(
                data,
                contours=merge_contours(
                    data.contours,
                    incoming,
                    authoritative_instance_uid=authoritative_instance_uid,
                ),
            ),
        )

    def merge_simpson_areas(
        self,
        study_uid: str,
        incoming: tuple[Contour, ...],
        pixel_spacing: tuple[float, float],
        *,
        calibration_for: Callable[[Contour], tuple[tuple[float, float] | None, bool]] | None = None,
    ) -> None:
        """Store LV cavity area by instance/view/frame for phase fallback.

        ``calibration_for`` resolves the scale of each contour's own frame/panel.
        An ambiguous scoped scale (``None, calibrated=True``) skips that contour
        instead of storing an area computed with the active clip's spacing.
        """
        data = self.get(study_uid)
        current = {(uid, view, frame): area for uid, view, frame, area in data.simpson_area_by_frame}
        for contour in incoming:
            if contour.chamber.upper() != "LV" or contour.frame_index is None or len(contour.points) < 3:
                continue
            contour_spacing, contour_calibrated = (
                calibration_for(contour) if calibration_for is not None else (pixel_spacing, True)
            )
            if contour_spacing is None:
                if contour_calibrated:
                    continue
                contour_spacing = pixel_spacing
            area = polygon_area_mm2(contour.closed_polygon_points(), contour_spacing)
            if area > 0.0:
                key = (contour.sop_instance_uid or "", contour.view.upper(), contour.frame_index)
                current[key] = area
        values = tuple((*key, area) for key, area in sorted(current.items()))
        self._set(study_uid, replace(data, simpson_area_by_frame=values))

    def get_simpson_area_curve(
        self,
        study_uid: str,
        instance_uid: str,
        view: str,
    ) -> tuple[tuple[int, float], ...]:
        """Return frame-sorted Simpson cavity areas for one CINE/view."""
        target_view = view.upper()
        return tuple(
            (frame, area)
            for uid, stored_view, frame, area in self.get(study_uid).simpson_area_by_frame
            if uid == instance_uid and stored_view == target_view
        )

    def merge_linear_measurements(
        self,
        study_uid: str,
        incoming: tuple[LinearMeasurement, ...],
    ) -> None:
        data = self.get(study_uid)
        self._set(
            study_uid,
            replace(
                data,
                linear_measurements=merge_linear_measurements(data.linear_measurements, incoming),
            ),
        )

    def set_linear_measurements_for_instance(
        self,
        study_uid: str,
        instance_uid: str,
        incoming: tuple[LinearMeasurement, ...],
    ) -> None:
        """Store the authoritative caliper set of one clip (deletions included)."""
        data = self.get(study_uid)
        self._set(
            study_uid,
            replace(
                data,
                linear_measurements=replace_linear_measurements_for_instance(
                    data.linear_measurements,
                    instance_uid,
                    incoming,
                ),
            ),
        )

    def attach_linear_measurements(
        self,
        study_uid: str,
        instance_uid: str,
        measurements: tuple[LinearMeasurement, ...],
    ) -> None:
        """Store calipers that arrived already tagged with their clip and frame.

        The viewer path (:meth:`set_linear_measurements_for_instance`) tags
        untagged calipers as it stores them; this entry point is for callers
        that have the clip identity at hand — a test, a verification script or
        a document restore — and must not have the solver guess it.
        """
        tagged = tuple(
            measurement
            if measurement.sop_instance_uid == instance_uid
            else replace(measurement, sop_instance_uid=instance_uid)
            for measurement in measurements
        )
        self._set(
            study_uid,
            replace(self.get(study_uid), linear_measurements=self.get(study_uid).linear_measurements + tagged),
        )

    def clear_instance_measurements(self, study_uid: str, instance_uid: str) -> None:
        """Drop every caliper of one clip (used by the on-image 'clear' action)."""
        self.set_linear_measurements_for_instance(study_uid, instance_uid, ())

    def study_linear_measurements(self, study_uid: str) -> tuple[LinearMeasurement, ...]:
        """Every caliper of the study, across clips and frames.

        A measurement tool that spans clips (the three dimensions of the
        «объём по трём измерениям» triplet are usually taken on different
        frames and often on different files) has to read the whole study
        here: the viewer only knows the clip it currently shows.
        """
        return self.get(study_uid).linear_measurements

    def merge_doppler_for_instance(
        self,
        study_uid: str,
        instance_uid: str,
        dto: DopplerMeasurementDTO,
    ) -> None:
        data = self.get(study_uid)
        current = dict(data.doppler_by_instance)
        existing = current.get(instance_uid)
        current[instance_uid] = merge_doppler_dtos(existing, with_doppler_source(dto, instance_uid))
        self._set(
            study_uid,
            replace(
                data,
                doppler_by_instance=tuple(current.items()),
            ),
        )

    def set_doppler_calibration(
        self,
        study_uid: str,
        instance_uid: str,
        calibration: DopplerCalibrationState | None,
    ) -> None:
        data = self.get(study_uid)
        current = dict(data.doppler_calibration_by_instance)
        if calibration is None:
            current.pop(instance_uid, None)
        else:
            current[instance_uid] = calibration
        self._set(
            study_uid,
            replace(
                data,
                doppler_calibration_by_instance=tuple(current.items()),
            ),
        )

    def get_doppler_calibration(
        self,
        study_uid: str,
        instance_uid: str,
    ) -> DopplerCalibrationState | None:
        data = self.get(study_uid)
        for uid, calibration in data.doppler_calibration_by_instance:
            if uid == instance_uid:
                return calibration
        return None

    def set_doppler_calibration_for_frame(
        self,
        study_uid: str,
        instance_uid: str,
        frame_index: int,
        calibration: DopplerCalibrationState | None,
    ) -> None:
        data = self.get(study_uid)
        current = {(uid, frame): stored for uid, frame, stored in data.doppler_calibration_by_instance_frame}
        key = (instance_uid, frame_index)
        if calibration is None:
            current.pop(key, None)
        else:
            current[key] = calibration
        self._set(
            study_uid,
            replace(
                data,
                doppler_calibration_by_instance_frame=tuple(
                    (uid, frame, stored) for (uid, frame), stored in current.items()
                ),
            ),
        )

    def get_doppler_calibration_for_frame(
        self,
        study_uid: str,
        instance_uid: str,
        frame_index: int,
    ) -> DopplerCalibrationState | None:
        data = self.get(study_uid)
        for uid, frame, calibration in data.doppler_calibration_by_instance_frame:
            if uid == instance_uid and frame == frame_index:
                return calibration
        return None

    def get_doppler_for_instance(
        self,
        study_uid: str,
        instance_uid: str,
    ) -> DopplerMeasurementDTO | None:
        data = self.get(study_uid)
        for uid, dto in data.doppler_by_instance:
            if uid == instance_uid:
                return dto
        return None

    def set_doppler_for_instance_frame(
        self, study_uid: str, instance_uid: str, frame_index: int, dto: DopplerMeasurementDTO
    ) -> None:
        """Authoritative editor update, including deletion of the last marker.

        The legacy per-instance entry for this instance is dropped on purpose: the
        frame records below are aggregated together with ``doppler_by_instance`` in
        ``all_doppler_dto``, so keeping it would count the same markers twice (and
        deleting the last marker would not clear this instance from the aggregate).
        Entries of every other instance stay untouched, so their contribution to the
        study-wide aggregate survives this update.
        """
        data = self.get(study_uid)
        dto = with_doppler_source(dto, instance_uid, frame_index)
        entries = tuple(
            item for item in data.doppler_by_instance_frame if (item[0], item[1]) != (instance_uid, frame_index)
        )
        self._set(
            study_uid,
            replace(
                data,
                doppler_by_instance=tuple(item for item in data.doppler_by_instance if item[0] != instance_uid),
                doppler_by_instance_frame=entries + ((instance_uid, frame_index, dto),),
            ),
        )

    def merge_doppler_for_instance_frame(
        self,
        study_uid: str,
        instance_uid: str,
        frame_index: int,
        dto: DopplerMeasurementDTO,
    ) -> None:
        data = self.get(study_uid)
        current = {(uid, frame): stored for uid, frame, stored in data.doppler_by_instance_frame}
        key = (instance_uid, frame_index)
        current[key] = merge_doppler_dtos(current.get(key), with_doppler_source(dto, instance_uid, frame_index))
        self._set(
            study_uid,
            replace(
                data,
                doppler_by_instance_frame=tuple((uid, frame, stored) for (uid, frame), stored in current.items()),
            ),
        )

    def get_doppler_for_instance_frame(
        self,
        study_uid: str,
        instance_uid: str,
        frame_index: int,
    ) -> DopplerMeasurementDTO | None:
        data = self.get(study_uid)
        for uid, frame, dto in data.doppler_by_instance_frame:
            if uid == instance_uid and frame == frame_index:
                return dto
        return None

    def set_mmode_time_per_pixel_ms(
        self,
        study_uid: str,
        value: float | None,
    ) -> None:
        data = self.get(study_uid)
        self._set(study_uid, replace(data, mmode_time_per_pixel_ms=value))

    def set_mmode_calibration(
        self,
        study_uid: str,
        instance_uid: str,
        calibration: MmodeCalibrationState | None,
    ) -> None:
        data = self.get(study_uid)
        current = dict(data.mmode_calibration_by_instance)
        if calibration is None:
            current.pop(instance_uid, None)
        else:
            current[instance_uid] = calibration
        self._set(
            study_uid,
            replace(
                data,
                mmode_calibration_by_instance=tuple(current.items()),
            ),
        )

    def get_mmode_calibration(
        self,
        study_uid: str,
        instance_uid: str,
    ) -> MmodeCalibrationState | None:
        data = self.get(study_uid)
        for uid, calibration in data.mmode_calibration_by_instance:
            if uid == instance_uid:
                return calibration
        return None

    def get_cine_segment_roi(
        self,
        study_uid: str,
        instance_uid: str,
    ) -> tuple[float, float, float, float] | None:
        data = self.get(study_uid)
        for uid, roi in data.cine_segment_roi_by_instance:
            if uid == instance_uid:
                return roi
        return None

    def set_cine_segment_roi(
        self,
        study_uid: str,
        instance_uid: str,
        roi_xyxy: tuple[float, float, float, float] | None,
    ) -> None:
        data = self.get(study_uid)
        current = dict(data.cine_segment_roi_by_instance)
        if roi_xyxy is None:
            current.pop(instance_uid, None)
        else:
            current[instance_uid] = roi_xyxy
        self._set(
            study_uid,
            replace(
                data,
                cine_segment_roi_by_instance=tuple(current.items()),
            ),
        )

    def set_doppler_measurement(
        self,
        study_uid: str,
        dto: DopplerMeasurementDTO | None,
    ) -> None:
        """Replace all Doppler data (legacy); prefer merge_doppler_for_instance."""
        data = self.get(study_uid)
        if dto is None:
            self._set(study_uid, replace(data, doppler_by_instance=()))
            return
        self._set(
            study_uid,
            replace(
                data,
                doppler_by_instance=(("__legacy__", dto),),
            ),
        )

    def set_manual_pixel_spacing(
        self,
        study_uid: str,
        spacing: tuple[float, float] | None,
    ) -> None:
        data = self.get(study_uid)
        self._set(study_uid, replace(data, manual_pixel_spacing=spacing))

    def set_patient_metrics(
        self,
        study_uid: str,
        height_cm: float | None,
        weight_kg: float | None,
    ) -> None:
        for value, limit in ((height_cm, 300), (weight_kg, 700)):
            if value is not None and (not math.isfinite(value) or not 0 < value <= limit):
                raise ValueError("Patient metric out of range")
        data = self.get(study_uid)
        self._set(
            study_uid,
            replace(
                data,
                height_cm=height_cm,
                weight_kg=weight_kg,
                height_source="manual" if height_cm is not None else "cleared",
                weight_source="manual" if weight_kg is not None else "cleared",
            ),
        )

    def set_strain(self, study_uid: str, report: StrainReport | None) -> None:
        """Store the study's speckle-tracking result for the protocol (§5.3 п.6).

        The newest analysis of the study wins as a whole: the report record is
        already the merge of every analysed view, so replacing it keeps the
        protocol identical to what the strain window shows.
        """
        data = self.get(study_uid)
        self._set(study_uid, replace(data, strain=report))

    def set_stress_echo(self, study_uid: str, assessment: StressEchoAssessment | None) -> None:
        """Store the study's stress-echo WMSI scoring (plan А.11, issue #649).

        The newest scoring wins as a whole — the window sends the complete
        rest+stress assessment, so the report's comparison can never mix a
        stale stage with a fresh one. ``None`` clears the scoring.
        """
        data = self.get(study_uid)
        self._set(study_uid, replace(data, stress_echo=assessment))

    def set_manual_bsa(self, study_uid: str, value: float | None) -> None:
        """Persist (or clear) the manual BSA of one study — QH-1b.2, slice 2.

        The value is allowlisted and bounded like the calculator editor, and it
        is written through the normal session path so the autosave sees it. The
        BSA recorded with the derived results is deliberately *not* touched:
        it describes the last saved state until the next write.
        """
        if value is not None and (not math.isfinite(value) or not 0.0 < value <= _MAX_BSA_M2):
            raise ValueError("Manual BSA out of range")
        data = self.get(study_uid)
        self._set(study_uid, replace(data, manual_bsa_m2=value))

    def set_recorded_bsa_basis(self, study_uid: str, basis: BsaBasis | None) -> None:
        """Sync the basis recorded with the stored results after a successful write.

        Called by the persistence layer's owner; hydrating RAM without marking
        the study dirty keeps the ``fresh`` verdict equal to what is on disk.
        """
        data = self.get(study_uid)
        if data.bsa_basis == basis:
            return
        self.restore(study_uid, replace(data, bsa_basis=basis))

    def set_recorded_simpson_basis(self, study_uid: str, basis: SimpsonBasis | None) -> None:
        data = self.get(study_uid)
        if data.simpson_basis == basis:
            return
        self.restore(study_uid, replace(data, simpson_basis=basis))

    def set_recorded_doppler_basis(self, study_uid: str, basis: DopplerBasis | None) -> None:
        data = self.get(study_uid)
        if data.doppler_basis == basis:
            return
        self.restore(study_uid, replace(data, doppler_basis=basis))

    def set_recorded_derived_snapshot(self, study_uid: str, snapshot: CalculationsSnapshot | None) -> None:
        data = self.get(study_uid)
        if data.derived_snapshot == snapshot:
            return
        self.restore(study_uid, replace(data, derived_snapshot=snapshot))

    def upsert_result_provenance(self, study_uid: str, provenance: ResultProvenance) -> None:
        """Insert or replace one ResultProvenance entry by result_id, marking study dirty."""
        data = self.get(study_uid)
        kept = [item for item in data.result_provenance if item.result_id != provenance.result_id]
        kept.append(provenance)
        self._set(study_uid, replace(data, result_provenance=tuple(kept)))

    def get_result_provenance(self, study_uid: str, result_id: str) -> ResultProvenance | None:
        """Return stored ResultProvenance for result_id, or None."""
        data = self.get(study_uid)
        for item in data.result_provenance:
            if item.result_id == result_id:
                return item
        return None

    def set_imt_measurement(self, study_uid: str, draft: ImtDraft) -> None:
        """One structured IMT record per source/frame/side/segment, dirty on save."""
        if draft.source.study_uid != study_uid:
            raise ImtRefusal("stale_draft")
        validate_imt(draft)
        data = self.get(study_uid)
        entries = {imt_key(item): item for item in data.imt_measurements}
        previous = entries.get(imt_key(draft))
        if previous is not None and draft.revision < previous.revision:
            raise ImtRefusal("stale_revision")
        entries[imt_key(draft)] = draft
        if len(entries) > MAX_IMT_MEASUREMENTS:
            raise ImtRefusal("imt_record_limit")
        self._set(study_uid, replace(data, imt_measurements=tuple(entries.values())))

    def merge_vessel_measurements(
        self,
        study_uid: str,
        incoming: tuple[VesselMeasurement, ...],
    ) -> None:
        data = self.get(study_uid)
        self._set(
            study_uid,
            replace(
                data,
                vessel_measurements=merge_vessel_measurements(data.vessel_measurements, incoming),
            ),
        )

    def set_manual_calculator_input(
        self,
        study_uid: str,
        input_id: str,
        value: float | None,
    ) -> bool:
        """Set or clear an active calculator override in the persisted session.

        Validation belongs to the calculator input boundary; this store preserves
        only its canonical value and an increasing revision.  A clear removes the
        entry instead of saving a fake zero/default, so measured and derived
        candidates become visible to the resolver again.
        """
        data = self.get(study_uid)
        current = {entry.input_id: entry for entry in data.manual_calculator_inputs}
        previous = current.get(input_id)
        if value is None:
            if previous is None:
                return False
            current.pop(input_id)
        else:
            value = float(value)
            if previous is not None and previous.value == value:
                return False
            current[input_id] = ManualCalculatorInput(
                input_id=input_id,
                value=value,
                revision=(previous.revision + 1) if previous is not None else 1,
            )
        self._set(
            study_uid,
            replace(data, manual_calculator_inputs=tuple(current[key] for key in sorted(current))),
        )
        return True

    def reset_measurements(self, study_uid: str) -> None:
        """Clear measurements, calibration, and active calculator overrides for a study."""
        data = self.get(study_uid)
        self._set(
            study_uid,
            StudyMeasurementData(
                height_cm=data.height_cm,
                weight_kg=data.weight_kg,
                height_source=data.height_source,
                weight_source=data.weight_source,
            ),
        )
