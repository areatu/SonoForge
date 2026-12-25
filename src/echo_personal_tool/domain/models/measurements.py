"""Domain result models for computed echocardiography measurements."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from echo_personal_tool.domain.models.diastology import DiastologyAssessment
from echo_personal_tool.domain.models.doppler import DopplerIntervalMarker, DopplerPeakMarker, DopplerTrace
from echo_personal_tool.domain.models.imt import ImtDraft
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.domain.models.report_repeat import ReportRepeat
from echo_personal_tool.domain.models.result_provenance import BsaBasis, BsaRecordStatus
from echo_personal_tool.domain.models.stress_echo import StressEchoAssessment
from echo_personal_tool.domain.models.vessel_measurement import VesselMeasurement
from echo_personal_tool.domain.services.doppler_repeats import RepeatStatistics

if False:  # TYPE_CHECKING for provenance statuses
    pass

if TYPE_CHECKING:  # runtime import would be circular (calculators → calculations → this module)
    from echo_personal_tool.domain.calculators.models import CalculationsSnapshot


@dataclass(frozen=True)
class DopplerFlowResult:
    """Computed spectral-Doppler values for one valve or flow region.

    When a parameter was measured more than once (D-23), the reported value is
    the mean of the most recent measurements (``doppler_repeats.REPORT_WINDOW``)
    and the ``*_repeats`` counters tell how many measurements exist in total.
    """

    site: str
    vmax_cm_s: float | None = None
    pgmax_mmhg: float | None = None
    vti_cm: float | None = None
    vmean_cm_s: float | None = None
    pgmean_mmhg: float | None = None
    #: Number of stored Vmax measurements of this site (``0`` when the value
    #: came from a trace fallback).
    vmax_repeats: int = 0
    #: Number of stored VTI traces of this site that were averaged.
    vti_repeats: int = 0
    #: Acquisition mode of the newest measurement of this site
    #: (``CW`` | ``PW`` | ``TDI``, empty when unknown).  Display-only: it
    #: selects m/s vs cm/s for the velocities, storage stays in cm/s.
    mode: str = ""
    #: Accepted/excluded/selected values behind the reported Vmax and VTI
    #: (issue 559).  The dialog and the report read the same object, so the
    #: shown mean cannot disagree with the mean of the rows around it.
    vmax_stats: RepeatStatistics = field(default_factory=RepeatStatistics)
    vti_stats: RepeatStatistics = field(default_factory=RepeatStatistics)


@dataclass(frozen=True)
class DopplerResults:
    """Computed Doppler indices; fields are set only when computable.

    ``flow_results`` is the authoritative valve/flow-specific representation.
    The historical generic fields remain populated for compatibility with old
    persisted data and integrations, but new UI code must label them Vmax and
    PGmax (never Vpeak/PGpeak).
    """

    ar_reversal_edv_cm_s: float | None = None
    mr_pv_s_reversal_cm_s: float | None = None
    tr_hv_s_reversal_cm_s: float | None = None
    pr_pa_d_reversal_cm_s: float | None = None
    e_cm_s: float | None = None
    a_cm_s: float | None = None
    e_a_ratio: float | None = None
    dt_ms: float | None = None
    ivrt_ms: float | None = None
    at_ms: float | None = None
    et_ms: float | None = None
    e_prime_sept_cm_s: float | None = None
    e_prime_lat_cm_s: float | None = None
    e_prime_avg_cm_s: float | None = None
    e_over_e_prime: float | None = None
    e_over_e_prime_sept: float | None = None
    e_over_e_prime_lat: float | None = None
    e_prime_over_a_prime: float | None = None
    a_prime_sept_cm_s: float | None = None
    a_prime_lat_cm_s: float | None = None
    s_prime_sept_cm_s: float | None = None
    s_prime_lat_cm_s: float | None = None
    s_prime_rv_cm_s: float | None = None
    tr_vmax_cm_s: float | None = None
    vti_cm: float | None = None
    vpeak_cm_s: float | None = None
    vmean_cm_s: float | None = None
    pgpeak_mmhg: float | None = None
    pgmean_mmhg: float | None = None
    # Valve/flow-specific values used by current overlays, worksheets/reports.
    flow_results: tuple[DopplerFlowResult, ...] = ()
    mv_pht_ms: float | None = None
    tv_pht_ms: float | None = None
    ar_pht_ms: float | None = None
    pr_pht_ms: float | None = None
    av_at_ms: float | None = None
    av_et_ms: float | None = None
    rvot_at_ms: float | None = None
    #: Δt of the MR jet rising 1 → 3 m/s and of the TR jet rising 1 → 2 m/s
    #: (``MR dP/dt`` / ``TR dP/dt`` intervals), inputs of the dP/dt calculator.
    mr_dpdt_ms: float | None = None
    tr_dpdt_ms: float | None = None
    #: Mean of the last three valid manual peak-to-peak heart rates (bpm).
    heart_rate_bpm: float | None = None
    #: The markers these values were computed from (issue 555).  A Vmax row is
    #: the mean of several measurements, and a VTI row the mean of several
    #: traces; the report needs the identities, clips and frames of those
    #: primary measurements, not just the aggregate.  Provenance only — outside
    #: equality, like the Simpson contour lineage above; old persisted results
    #: carry no markers and the card honestly says the origin was not recorded.
    peaks: tuple[DopplerPeakMarker, ...] = field(default=(), compare=False, repr=False)
    intervals: tuple[DopplerIntervalMarker, ...] = field(default=(), compare=False, repr=False)
    traces: tuple[DopplerTrace, ...] = field(default=(), compare=False, repr=False)

    def flow(self, site: str) -> DopplerFlowResult | None:
        """Return one site result using case-insensitive lookup."""

        wanted = site.strip().upper()
        return next((item for item in self.flow_results if item.site.upper() == wanted), None)


@dataclass(frozen=True)
class ContourLineage:
    """Where one contour came from (QH-1b.1 identity plus its clip and frame).

    A Simpson volume is derived from endocardial contours; the contours carry
    the identity of the measurement, the DICOM instance and the frame they
    were drawn on, and that is exactly what the report card needs to answer
    «откуда значение».  The result objects below keep the lineage so the
    domain can hand it to the report instead of dropping it at the calculation
    boundary and letting the card say «происхождение не записано».
    """

    measurement_id: str = ""
    revision: int = 0
    sop_instance_uid: str = ""
    frame_index: int | None = None

    @property
    def recorded(self) -> bool:
        return bool(self.measurement_id or self.sop_instance_uid)


def lineage_from_contour(contour: object) -> ContourLineage:
    """Lineage of a :class:`~echo_personal_tool.domain.models.contour.Contour`."""
    return ContourLineage(
        measurement_id=str(getattr(contour, "measurement_id", "") or ""),
        revision=int(getattr(contour, "revision", 0) or 0),
        sop_instance_uid=str(getattr(contour, "sop_instance_uid", "") or ""),
        frame_index=getattr(contour, "frame_index", None),
    )


@dataclass(frozen=True)
class LvViewMetrics:
    length_ed_mm: float | None = None
    length_es_mm: float | None = None
    edv_ml: float | None = None
    esv_ml: float | None = None
    #: Lineage of the end-diastolic / end-systolic contour of the view.
    #: Deliberately outside equality: where a contour came from is provenance,
    #: not part of the measured value, and two results computed from the same
    #: geometry must still compare equal.
    ed_contour: ContourLineage | None = field(default=None, compare=False)
    es_contour: ContourLineage | None = field(default=None, compare=False)


@dataclass(frozen=True)
class LvefResult:
    a4c: LvViewMetrics | None = None
    a2c: LvViewMetrics | None = None
    lvef_percent: float | None = None
    method: str | None = None  # simpson_monoplan / simpson_biplan
    edv_bi_ml: float | None = None
    esv_bi_ml: float | None = None
    #: Stroke volume (УО): EDV − ESV, mL. ``None`` when the two volumes are
    #: not both available or ESV is not below EDV.
    sv_ml: float | None = None


@dataclass(frozen=True)
class TeichholzResult:
    edv_ml: float
    esv_ml: float
    lvef_percent: float
    #: Stroke volume (УО): EDV − ESV, mL. ``None`` when the two volumes are
    #: not both available or ESV is not below EDV.
    sv_ml: float | None = None


@dataclass(frozen=True)
class LaVolumeResult:
    """Left atrial area-length result; fields set only when computable."""

    volume_ml: float | None = None
    area_cm2: float | None = None
    length_cm: float | None = None
    method: str = "area_length"


@dataclass(frozen=True)
class ChamberSimpsonResult:
    """Simpson chamber metrics: monoplane, descriptive mean, or confirmed LA biplane.

    The LA may carry a true coupled-disk biplane result (``simpson_biplan``,
    ``biplane_verified``).  RA/RV keep the arithmetic mean of two monoplane
    volumes (``simpson_mean_monoplan``); that is not a biplane disk method.
    Consumers may use ``biplane_es_ml`` only through
    :func:`confirmed_biplane_es_volume_ml`, which also checks the method id and
    the verified flag, so a legacy averaged value can never become a biplane
    index (F08 / issue 548).
    """

    chamber: str
    a4c: LvViewMetrics | None = None
    a2c: LvViewMetrics | None = None
    area_cm2: float | None = None
    max_volume_ml: float | None = None
    ef_percent: float | None = None
    method: str | None = None
    #: ES volume produced by a true biplane disk method. Never the mean of
    #: two monoplane volumes; ``None`` in documents written before F08.
    biplane_es_ml: float | None = None
    #: True only when ``biplane_es_ml`` came from the real biplane method.
    biplane_verified: bool = False


@dataclass(frozen=True)
class IndexedMeasurements:
    """BSA-normalized volumes (mL/m²) and linear sizes (mm/m²)."""

    bsa_m2: float
    simpson_edvi_ml_m2: float | None = None
    simpson_esvi_ml_m2: float | None = None
    teichholz_edvi_ml_m2: float | None = None
    teichholz_esvi_ml_m2: float | None = None
    lav_4c_index_ml_m2: float | None = None
    lav_bi_index_ml_m2: float | None = None
    lav_area_length_index_ml_m2: float | None = None
    rav_index_ml_m2: float | None = None
    lvmi_g_m2: float | None = None
    simpson_a4c_edvi_ml_m2: float | None = None
    simpson_a4c_esvi_ml_m2: float | None = None
    simpson_a2c_edvi_ml_m2: float | None = None
    simpson_a2c_esvi_ml_m2: float | None = None
    linear_index_mm_m2: tuple[tuple[str, float], ...] = ()
    #: BSA the indexes were divided by (QH-1b.2): a later height/weight change
    #: makes these indexes stale, raw volumes and linear sizes are not affected.
    bsa_basis: BsaBasis | None = None


@dataclass(frozen=True)
class StrainReport:
    """Study-level speckle-tracking result as the protocol needs to state it.

    The strain window keeps the full :class:`StrainStudy` (curves, kernels,
    per-segment records); a protocol line needs far less, but it must never
    show a number without the method and the quality that produced it. This
    record is therefore the *reporting projection* of the study: per-view GLS
    with the QC status of each view, the average over the views that passed QC,
    and the declarations (definition, layer, AVC source) that make the number
    comparable with a vendor report (plan §3.1, §5.3 п.6).

    Every field is a plain tuple/scalar so the snapshot stays comparable with
    ``==`` — the viewer refreshes on snapshot change.
    """

    #: ``(view, GLS %)`` for every analysed view, in ``A4C, A2C, A3C`` order.
    gls_by_view: tuple[tuple[str, float], ...] = ()
    #: ``(view, "valid"|"review"|"invalid")`` — the status travels with the value.
    qc_by_view: tuple[tuple[str, str], ...] = ()
    #: Mean of the per-view GLS values that passed QC (``GLS_AV``); ``None``
    #: when no view is valid — never a silent average over rejected views.
    gls_average: float | None = None
    #: Views that entered ``gls_average``.
    views_valid: tuple[str, ...] = ()
    #: Segment model behind the numbers, e.g. ``"AHA-18"``. The report renders
    #: the method line from this, so switching the interface language
    #: re-translates the protocol instead of freezing the wording that happened
    #: to be active when the clip was analysed.
    segmentation: str = ""
    #: Where end-systole came from per view, e.g. ``(("A4C", "ecg"),)``.
    avc_source_by_view: tuple[tuple[str, str], ...] = ()
    #: Segments the analysed views could not measure (never fabricated).
    segments_missing: int = 0
    #: Myocardial Work (plan А.9): ``(view, GWI, GCW, GWW, GWE)`` per analysed
    #: view with a usable curve, plus the mean over the views that produced a
    #: loop — all ``None``/empty when no cuff pressure was supplied, so the
    #: report simply has no MW section instead of a fabricated one.
    mw_by_view: tuple[tuple[str, float, float, float, float], ...] = ()
    gwi_mmhg_pct: float | None = None
    gcw_mmhg_pct: float | None = None
    gww_mmhg_pct: float | None = None
    gwe_percent: float | None = None
    #: The cuff pressure the work was computed from (``(SBP, DBP)`` mmHg).
    blood_pressure_mmhg: tuple[float, float] | None = None
    #: А.5: the vendor ECG strip located in the pixels — the study metadata
    #: remembers where it is so the mask survives a reload (``None`` when the
    #: clip carries no strip or the user overrode the mask off).
    burned_ecg_strip: tuple[int, int, int, int] | None = None
    #: А.6 LA strain (plan #644): ``(view, LASr, LAScd, LASct)`` per analysed
    #: view with an LA measurement, plus the mean of each phase over the views
    #: that produced a value — ``None``/empty when no view has one, so the
    #: report simply has no LA section instead of a fabricated one.
    la_strain_by_view: tuple[tuple[str, float, float | None, float | None], ...] = ()
    la_reservoir_pct: float | None = None
    la_conduit_pct: float | None = None
    la_booster_pct: float | None = None
    #: А.7 RV free-wall strain (plan #645): ``(view, RV GLS %)`` per analysed
    #: view with a free-wall measurement, plus the mean over those views —
    #: ``None``/empty when no view has one, so the report simply has no RV
    #: strain row instead of a fabricated one.
    rv_strain_by_view: tuple[tuple[str, float], ...] = ()
    rv_gls_pct: float | None = None
    #: А.8 layered strain (plan #646): ``(view, GLS endo, GLS mid, GLS epi)``
    #: per analysed view whose run produced layer curves (``mid``/``epi``
    #: optional — a layer the run could not measure is ``None``), plus the
    #: mean of the mid/epi GLS and the transmural gradient ``GLS_epi −
    #: GLS_endo`` (percentage points, positive when the endocardium deforms
    #: more) over the views that measured them. ``None``/empty when no view
    #: produced layers — no fabricated layer section.
    layer_gls_by_view: tuple[tuple[str, float, float | None, float | None], ...] = ()
    layer_mid_pct: float | None = None
    layer_epi_pct: float | None = None
    layer_gradient_pp: float | None = None
    #: Whether the ED contour was drawn by hand ("gold") or produced as a draft.
    contour_source: str = "manual"
    #: ``(view, contour lineage)`` of the endocardial contour each view was
    #: tracked from (issue 555).  The GLS of a view is derived from that
    #: contour, so the report card can name the clip, frame and measurement
    #: identity it came from.  Provenance only — outside equality.
    lineage_by_view: tuple[tuple[str, ContourLineage], ...] = field(default=(), compare=False, repr=False)

    @property
    def has_values(self) -> bool:
        return bool(self.gls_by_view)


@dataclass(frozen=True)
class PlanimeterResult:
    label: str
    kind: str  # area | volume
    value: float
    unit: str
    #: The contour the result was traced from: its measurement identity, the
    #: DICOM instance and the frame. Without it the report card has to say the
    #: clip was not recorded even though the contour knew it all along.
    #: Provenance only — outside equality, like the Simpson lineage above.
    contour: ContourLineage | None = field(default=None, compare=False)


@dataclass(frozen=True)
class DerivedVolume:
    """A volume computed from three calipers, with the calipers it came from."""

    measurement_id: str
    volume_ml: float
    sources: tuple[LinearMeasurement, ...]


@dataclass(frozen=True)
class MeasurementSnapshot:
    doppler: DopplerResults | None = None
    #: Doppler of the clip/frame the *image* shows.  Filled for the overlay
    #: only; the report and the panel use the study-wide :attr:`doppler`.
    display_doppler: DopplerResults | None = None
    #: True when this snapshot was built for the on-image results overlay.
    #: The image may only ever show the measurements of the clip/frame on
    #: screen: with this flag the Doppler rows come from
    #: :attr:`display_doppler` alone and never fall back to the study-wide
    #: aggregate (2026-12-25 — mitral-regurgitation values of a cardiac clip
    #: were printed over a thyroid frame of the same study).
    doppler_scoped: bool = False
    lvef: LvefResult | None = None
    teichholz: TeichholzResult | None = None
    la_volume: LaVolumeResult | None = None
    la_simpson: ChamberSimpsonResult | None = None
    ra_simpson: ChamberSimpsonResult | None = None
    rv_simpson: ChamberSimpsonResult | None = None
    lvm_g: float | None = None
    rwt: float | None = None
    rv_fac_percent: float | None = None
    diastology_grade: str | None = None
    #: Turnkey diastology assessment (plan А.10): auto-filled fields, the ASE
    #: criteria with verdicts, the grade and the honest missing-inputs list.
    #: ``None`` until the study has Doppler data; not persisted — rebuilt on
    #: every snapshot.
    diastology: DiastologyAssessment | None = None
    #: Stress-echo WMSI scoring + rest/stress comparison (plan А.11, issue
    #: #649). Carried from the study's measurement session; ``None`` until
    #: the user scored something — the report then has no stress section.
    stress_echo: StressEchoAssessment | None = None
    linear_measurements: tuple[LinearMeasurement, ...] = ()
    #: Volumes from three dimensions for the on-image results. Filled for the
    #: overlay only: its ``linear_measurements`` hold one clip, while the
    #: dimensions of one organ may come from several (the report derives its
    #: rows from the study-wide calipers).
    derived_volumes: tuple[DerivedVolume, ...] = ()
    #: Whether a physical 2D scale was available when the snapshot was built.
    #: The default is deliberately ``False``: a snapshot constructed without
    #: evidence must not claim clinical units (#555).  Code that knows the
    #: scale states it explicitly.
    spacing_calibrated: bool = False
    #: Contours still waiting for a human review (#555). Physical calculations
    #: already ignore them; the export must say so instead of printing a draft
    #: value as if it were confirmed.
    unreviewed_contours: int = 0
    height_cm: float | None = None
    weight_kg: float | None = None
    indexed: IndexedMeasurements | None = None
    planimeter: tuple[PlanimeterResult, ...] = ()
    vessel_measurements: tuple[VesselMeasurement, ...] = ()
    #: Speckle-tracking result of the study (plan §5.3 п.6). ``None`` until a
    #: view has been analysed — the report then simply has no strain section.
    strain: StrainReport | None = None
    #: Calculators (Э11) evaluated over study-wide inputs with provenance.
    #: ``None`` when nothing could be resolved; outputs without inputs stay empty.
    calculations: CalculationsSnapshot | None = None
    #: BSA provenance of the *stored* record against the open study (QH-1b.2,
    #: slice 2). ``None`` when the study was not loaded from a record or when
    #: there is nothing to report; otherwise the panel, the text report and the
    #: PDF render the same sentence from it.
    bsa_record_status: BsaRecordStatus | None = None
    #: Per-family freshness of the stored record (QH-1b.2, slices 3a–c).
    #: Each mirrors ``bsa_record_status`` but for Simpson volumes, Doppler
    #: aggregates and derived calculator outputs. The three surfaces (panel,
    #: text, PDF) render the same helper sentence, so the projection is one
    #: (S-11) and the note cannot diverge.
    simpson_record_status: object | None = None
    doppler_record_status: object | None = None
    derived_record_status: object | None = None
    #: Alternatives offered on the report only, never written to the study document.
    report_repeats: tuple[ReportRepeat, ...] = ()
    imt_measurements: tuple[ImtDraft, ...] = ()
