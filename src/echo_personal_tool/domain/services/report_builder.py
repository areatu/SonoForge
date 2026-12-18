"""Structured study report: measurements grouped by anatomical structure.

The report window and the PDF export both render :class:`ReportDocument`, so
grouping, units and the pathology flag are decided once, here, and not in two
places that could drift apart.  Norms come from the structured ASE reference
data (:class:`ReferenceDataStore`) — the same numbers the reference window
shows — with :mod:`ase_reference_norms` as a fallback for plain calipers.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from echo_personal_tool.domain.calculators.models import CalculationsSnapshot
from echo_personal_tool.domain.calculations.bernoulli import pressure_gradient_mmhg
from echo_personal_tool.domain.calculations.contractility import lv_dpdt_mmhg_s, rv_dpdt_mmhg_s
from echo_personal_tool.domain.calculations.right_atrial_pressure import rap_from_ivc_pair
from echo_personal_tool.domain.doppler_catalog import scale_velocity_for_display
from echo_personal_tool.domain.measurement_catalog import (
    format_measurement,
    measurement_for_caliper,
)
from echo_personal_tool.domain.measurement_units import area_for_display, volume_for_display
from echo_personal_tool.domain.models.linear_measurement import (
    PERCENT_LABELS,
    LinearMeasurement,
    is_unnamed_caliper_label,
)
from echo_personal_tool.domain.models.measurements import (
    ChamberSimpsonResult,
    DopplerFlowResult,
    DopplerResults,
    LvefResult,
    LvViewMetrics,
    MeasurementSnapshot,
    StrainReport,
)
from echo_personal_tool.domain.models.report_repeat import ReportRepeat
from echo_personal_tool.domain.models.value_origin import (
    METHOD_DOPPLER_CALIPER,
    METHOD_LINEAR_CALIPER,
    METHOD_LINEAR_DERIVED,
    METHOD_PLANIMETER,
    METHOD_SIMPSON_BIPLANE,
    METHOD_SIMPSON_MONOPLANE,
    METHOD_TEICHHOLZ,
    METHOD_VESSEL,
    ClipSource,
    OriginInput,
    ValueOrigin,
    calculator_origin,
    derived_origin,
    measurement_origin,
)
from echo_personal_tool.domain.services.ase_reference_norms import (
    NormRange,
    is_outside_norm,
    linear_norm_for_label,
)
from echo_personal_tool.domain.services.doppler_provenance import (
    doppler_flow_origin,
    doppler_value_origin,
    strain_value_origin,
)
from echo_personal_tool.domain.services.doppler_repeats import RepeatStatistics, report_sample_count
from echo_personal_tool.domain.services.measurement_results_formatter import _flow_results_for_display
from echo_personal_tool.domain.services.nomenclature import caliper_label as _cal
from echo_personal_tool.domain.services.nomenclature import catalog_label as _label_catalog
from echo_personal_tool.domain.services.nomenclature import flow_label as _flow
from echo_personal_tool.domain.services.nomenclature import (
    flow_measurement_id,
    strain_measurement_id,
    view_measurement_id,
)
from echo_personal_tool.domain.services.nomenclature import indexed_label as _label_index
from echo_personal_tool.domain.services.nomenclature import overlay_label as _label
from echo_personal_tool.domain.services.nomenclature import strain_label as _strain
from echo_personal_tool.domain.services.organ_volumes import (
    bladder_volume_ml,
    organ_volume_ml,
    thyroid_lobe_volume_ml,
)
from echo_personal_tool.domain.services.reference_data_store import ReferenceDataStore, register_cache_invalidator
from echo_personal_tool.domain.services.report_document import PatientInfo as PatientInfo
from echo_personal_tool.domain.services.report_document import ReportDocument as ReportDocument
from echo_personal_tool.domain.services.report_document import ReportGroup as ReportGroup
from echo_personal_tool.domain.services.report_document import ReportValue as ReportValue
from echo_personal_tool.domain.services.report_document import without_values as without_values
from echo_personal_tool.domain.services.report_imt import imt_report_values
from echo_personal_tool.domain.services.report_label_groups import group_for_label as group_for_label
from echo_personal_tool.domain.services.report_norm_lookup import (
    LABEL_TO_PARAM_ID,
    UNIT_SCALE,
    norm_grade_for,
)
from echo_personal_tool.domain.services.report_norm_lookup import (
    unit_scale_for_label as _scale_for,
)
from echo_personal_tool.domain.services.report_provenance import (
    LVEDD_ALIASES,
    LVESD_ALIASES,
    caliper_pair_origin,
    ivc_pair_origin,
    linear_caliper_origin,
    planimeter_origin,
    simpson_origin,
)
from echo_personal_tool.domain.services.report_selection import linear_parameter, named_parameter
from echo_personal_tool.domain.translation import get_language, tr, tr_plural

logger = logging.getLogger(__name__)

# The group ids and their printed order live in the leaf module
# ``report_groups``: the report formats need them too, and a format that
# imported them from here while the builder resolved ``profile_id`` from the
# formats would be a circle (the import-graph guard of issue 328).  The
# ``as`` re-export keeps them readable from this module, which is where every
# consumer has always taken them.
from echo_personal_tool.domain.services.report_groups import GROUP_ABDOMEN as GROUP_ABDOMEN
from echo_personal_tool.domain.services.report_groups import GROUP_AORTIC_VALVE as GROUP_AORTIC_VALVE
from echo_personal_tool.domain.services.report_groups import GROUP_CALCULATIONS as GROUP_CALCULATIONS
from echo_personal_tool.domain.services.report_groups import GROUP_KIDNEY as GROUP_KIDNEY
from echo_personal_tool.domain.services.report_groups import GROUP_LEFT_ATRIUM as GROUP_LEFT_ATRIUM
from echo_personal_tool.domain.services.report_groups import GROUP_LEFT_VENTRICLE as GROUP_LEFT_VENTRICLE
from echo_personal_tool.domain.services.report_groups import GROUP_MITRAL_VALVE as GROUP_MITRAL_VALVE
from echo_personal_tool.domain.services.report_groups import GROUP_ORDER as GROUP_ORDER
from echo_personal_tool.domain.services.report_groups import GROUP_OTHER as GROUP_OTHER
from echo_personal_tool.domain.services.report_groups import GROUP_PLANIMETRY as GROUP_PLANIMETRY
from echo_personal_tool.domain.services.report_groups import GROUP_PRECEREBRAL as GROUP_PRECEREBRAL
from echo_personal_tool.domain.services.report_groups import GROUP_RIGHT_ATRIUM as GROUP_RIGHT_ATRIUM
from echo_personal_tool.domain.services.report_groups import GROUP_RIGHT_VENTRICLE as GROUP_RIGHT_VENTRICLE
from echo_personal_tool.domain.services.report_groups import GROUP_THYROID as GROUP_THYROID
from echo_personal_tool.domain.services.report_groups import GROUP_TRICUSPID_VALVE as GROUP_TRICUSPID_VALVE
from echo_personal_tool.domain.services.report_groups import GROUP_VESSELS as GROUP_VESSELS
from echo_personal_tool.domain.services.report_stress_echo import stress_echo_report_values


def reference_unit_scale(param_id: str) -> float:
    """App → reference conversion of one handbook parameter (UI-5 PR-1).

    The card of a norm reads the same table as the report instead of keeping
    its own copy: a value in cm/s must meet the m/s ranges of ``tr_vmax``.
    """
    return UNIT_SCALE.get(param_id or "", 1.0)


@lru_cache(maxsize=1)
def _reference_store() -> ReferenceDataStore | None:
    """Lazily loaded reference data (the YAML is parsed once per process)."""
    from echo_personal_tool.domain.services.reference_data_store import ReferenceDataStore

    try:
        return ReferenceDataStore().load()
    except Exception as exc:  # a broken reference file must not kill the report  # noqa: BLE001
        logger.warning("reference data unavailable; report norms will be partial (%s)", type(exc).__name__)
        return None


# A saved edit of the handbook must reach the report norms (the store calls this on save).
register_cache_invalidator(_reference_store.cache_clear)


def _sex_norm(label: str, sex: str) -> NormRange | None:
    """Norm range for an app label, or None when the reference has none."""
    param_id = LABEL_TO_PARAM_ID.get(label.casefold().strip())
    if param_id is None:
        return None
    store = _reference_store()
    if store is None:
        return None
    # lookup() only returns the location of a parameter; search() yields the
    # ParameterRef itself, which carries the sex-specific ranges.
    for _topic, _pathology, _gradation, param in store.search(param_id):
        if param.id != param_id:
            continue
        norm = param.norm_female if is_female(sex) else param.norm_male
        return norm if norm is not None else (param.norm_male or param.norm_female)
    return None


def norm_range_for(label: str, sex: str = "") -> NormRange | None:
    """Norm range for a measurement label (reference data, then ASE fallback)."""
    norm = _sex_norm(label, sex)
    if norm is not None:
        return norm
    return linear_norm_for_label(label)


def _norm_decimals(*values: float) -> int:
    """Decimals that keep a norm readable: 0.32–0.42, 42–59, ≤280."""
    magnitude = max((abs(value) for value in values), default=0.0)
    if magnitude < 10.0:
        return 2
    if magnitude < 100.0:
        return 1
    return 0


def format_norm(norm: NormRange | None, *, scale: float = 1.0) -> str:
    """Human-readable norm in *app* units, e.g. ``42–59`` or ``≤34``.

    ``scale`` converts an app value into reference units (TR Vmax is measured in
    cm/s but the reference range is given in m/s), so the displayed bound is
    divided by it to come back to the unit the value is shown in.
    """
    if norm is None:
        return ""
    factor = 1.0 / scale if scale else 1.0
    low = norm.low * factor if norm.low is not None else None
    high = norm.high * factor if norm.high is not None else None
    decimals = _norm_decimals(*(v for v in (low, high) if v is not None))

    def _fmt(value: float) -> str:
        text = f"{value:.{decimals}f}"
        # Keep at least one decimal for small numbers (0.42 must not read "0.4").
        if decimals > 0 and abs(value) >= 10.0:
            text = text.rstrip("0").rstrip(".")
        return text or "0"

    if low is not None and high is not None:
        return f"{_fmt(low)}–{_fmt(high)}"
    if high is not None:
        return f"{'<' if norm.high_exclusive else '≤'}{_fmt(high)}"
    if low is not None:
        return f"{'>' if norm.low_exclusive else '≥'}{_fmt(low)}"
    return ""


def is_pathological(
    label: str,
    value: float | None,
    sex: str = "",
    *,
    norm_label: str | None = None,
    scale: float | None = None,
) -> tuple[bool, str]:
    """Return ``(outside_norm, norm_text)`` for a measured value.

    ``scale`` converts the passed value into reference units; it defaults
    to the label lookup (TR Vmax reads in cm/s against an m/s norm) and is
    overridden when the caller already displays reference units (TR Vmax
    in m/s under a CW mode passes ``scale=1.0``).
    """
    if value is None:
        return False, ""
    key = norm_label or label
    norm = norm_range_for(key, sex)
    if norm is None:
        return False, ""
    resolved_scale = _scale_for(key) if scale is None else scale
    return is_outside_norm(value * resolved_scale, norm), format_norm(norm, scale=resolved_scale)


def is_female(sex: str) -> bool:
    """Whether a DICOM-style sex code asks for the female reference range."""
    return sex.casefold().startswith(("f", "ж", "w"))


def is_male(sex: str) -> bool:
    """Whether a DICOM-style sex code asks for the male reference range."""
    return sex.casefold().startswith(("m", "м"))


def format_sex(sex: str) -> str:
    """Translated sex label for the report header (``M``/``F``/``Ж``…).

    DICOM also allows ``O`` (Other); it is neither sex, so it must not be
    reported as male.
    """
    text = (sex or "").strip()
    if is_female(text):
        return tr("report.sex_female")
    if is_male(text):
        return tr("report.sex_male")
    return tr("report.sex_unknown")


def _value(
    label: str,
    measurement_id: str,
    value: float | None,
    unit: str,
    *,
    sex: str = "",
    group: str | None = None,
    default_group: str | None = None,
    norm_label: str | None = None,
    scale: float | None = None,
    sample_count: int | None = None,
    repeat_sd: float | None = None,
    repeat_cv: float | None = None,
    origin: ValueOrigin | None = None,
    parameter_id: str = "",
) -> ReportValue | None:
    """One report row formatted via :func:`format_measurement` (issue 482).

    Row labels are translated (``ФВ ЛЖ`` / ``LVEF``), so the norm lookup cannot
    use them — the caller names the reference parameter instead.

    ``default_group`` is where the row goes when the label names no anatomy:
    a planimeter contour of a thrombus is still a planimetry measurement.

    ``scale`` overrides the app→reference unit conversion when the displayed
    value is already in reference units (CW velocities read in m/s).
    """
    if value is None:
        return None
    pathological, norm_text = is_pathological(label, value, sex, norm_label=norm_label, scale=scale)
    grade = norm_grade_for(label, value, sex, norm_label=norm_label, scale=scale) if norm_text else ""
    resolved = group or group_for_label(label)
    if resolved == GROUP_OTHER and default_group is not None:
        resolved = default_group
    return ReportValue(
        label=label,
        value=format_measurement(measurement_id, value, unit),
        parameter_id=parameter_id or measurement_id,
        unit=unit,
        norm=norm_text,
        pathological=pathological,
        norm_grade=grade,
        group=resolved,
        sample_count=sample_count,
        repeat_sd=f"{repeat_sd:.2f}" if repeat_sd is not None else "",
        repeat_cv=f"{repeat_cv:.1f}" if repeat_cv is not None else "",
        origin=origin,
    )


def _text_value(label: str, text: str, *, group: str | None = None) -> ReportValue:
    return ReportValue(label=label, value=text, parameter_id="lv.diastology", group=group or group_for_label(label))


#: Aorta labels whose above-range diameter gets a BSA-indexed twin row
#: (item 8 of the 2026-11-18 list): the annulus, the sinuses of Valsalva,
#: the sinotubular junction and the proximal ascending aorta.
_AORTA_INDEX_LABELS = frozenset({"annulus", "av", "ao sinus", "ao junction", "prox ao"})


def _aorta_index_entry(
    absolute: ReportValue,
    *,
    raw_label: str,
    millimeters: float | None,
    bsa_m2: float | None,
    sex: str,
    origin: ValueOrigin | None,
    parameter: str,
) -> ReportValue | None:
    """Indexed twin (mm/m²) of an aorta diameter above its range (2026-11-18).

    Пункт 8: «Для патологически повышенных показателей аорты добавлять
    индексированные значения с нормами».  Only a dilated diameter is re-read
    as diameter/BSA against the indexed limits (см. ase_reference_norms) —
    a normal one keeps the sheet clean.  Without a BSA there is no index and
    no row.
    """
    if not absolute.pathological:
        return None
    key = raw_label.casefold().strip()
    if key not in _AORTA_INDEX_LABELS or bsa_m2 is None or millimeters is None:
        return None
    return _value(
        tr("domain.report.indexed_linear", label=absolute.label),
        "indexed.linear",
        millimeters / bsa_m2,
        "mm/m²",
        sex=sex,
        group=absolute.group,
        norm_label=f"{key} index",
        origin=origin,
        parameter_id=f"{parameter}.i",
    )


_STRAIN_QC_MARKS = {"valid": "●", "review": "⚠", "invalid": "■"}


def _strain_report_notes(strain: StrainReport) -> tuple[str, ...]:
    """Report the QC and method context that makes each GLS value interpretable."""
    notes: list[str] = []
    qc_by_view = dict(strain.qc_by_view)
    for view, _value in strain.gls_by_view:
        status = qc_by_view.get(view, "")
        if not status:
            continue
        mark = _STRAIN_QC_MARKS.get(status, "")
        status_text = tr(f"strain.qc_status_{status}")
        notes.append(f"{_strain(view)}: {mark} {status_text}".strip())

    if strain.gls_average is None:
        notes.append(tr("domain.report.strain_no_average").strip())
    if strain.segmentation:
        method = tr("domain.report.strain_method", segmentation=strain.segmentation)
        notes.append(tr("domain.report.method", method=method).strip())
    avc_by_view = dict(strain.avc_source_by_view)
    avc_text = ", ".join(f"{view}: {tr(f'strain.avc_{source}')}" for view, source in avc_by_view.items() if source)
    if avc_text:
        notes.append(tr("domain.report.strain_avc_source", source=avc_text).strip())
    if strain.contour_source != "manual":
        notes.append(tr("domain.report.strain_contour_draft").strip())
    if strain.blood_pressure_mmhg is not None and strain.mw_by_view:
        sbp, dbp = strain.blood_pressure_mmhg
        notes.append(
            tr("domain.report.mw_method", sbp=f"{sbp:g}", dbp=f"{dbp:g}", n=str(len(strain.mw_by_view))).strip()
        )
    if strain.segments_missing:
        notes.append(tr_plural("domain.report.strain_segments_missing", strain.segments_missing).strip())
    return tuple(notes)


def _add(values: list[ReportValue], item: ReportValue | None) -> None:
    """Append a row unless the builder produced none (a missing value has no row)."""
    if item is not None:
        values.append(item)


class _Row(NamedTuple):
    """Declarative spec of one numeric report row; the section names the group and sex."""

    label: str
    measurement_id: str
    value: float | None
    unit: str
    norm_label: str | None = None
    origin: ValueOrigin | None = None
    parameter_id: str = ""


def _add_rows(values: list[ReportValue], rows: Iterable[_Row], *, sex: str, group: str) -> None:
    """Append every row of a spec table that has a value, in table order."""
    for row in rows:
        _add(
            values,
            _value(
                row.label,
                row.measurement_id,
                row.value,
                row.unit,
                sex=sex,
                group=group,
                norm_label=row.norm_label,
                origin=row.origin,
                parameter_id=row.parameter_id,
            ),
        )


@dataclass(frozen=True)
class _ReportContext:
    """Per-report settings every section reads: the patient's sex and the display units."""

    sex: str
    calibrated: bool
    volume_unit: str
    area_unit: str
    length_unit: str
    length_scale: float

    @classmethod
    def for_snapshot(cls, snapshot: MeasurementSnapshot, *, sex: str, length_display_unit: str) -> _ReportContext:
        """Units of one study: pixels when uncalibrated, else mL/cm² and the chosen length unit."""
        calibrated = snapshot.spacing_calibrated
        in_cm = calibrated and length_display_unit == "cm"
        return cls(
            sex=sex,
            calibrated=calibrated,
            volume_unit="mL" if calibrated else "px³",
            area_unit="cm²" if calibrated else "px²",
            length_unit=("cm" if in_cm else "mm") if calibrated else "px",
            length_scale=0.1 if in_cm else 1.0,
        )

    def volume(self, value: float | None) -> float | None:
        """A stored volume in the display unit of the study."""
        return volume_for_display(value, calibrated=self.calibrated)

    def area(self, value: float | None) -> float | None:
        """A stored area in the display unit of the study."""
        return area_for_display(value, calibrated=self.calibrated)

    def length(self, value: float | None) -> float | None:
        """A length in millimetres converted to the chosen display unit."""
        return None if value is None else value * self.length_scale


def _simpson_method(lvef: LvefResult | None) -> str:
    return METHOD_SIMPSON_BIPLANE if getattr(lvef, "method", "") == "simpson_biplan" else METHOD_SIMPSON_MONOPLANE


# ── left ventricle ──────────────────────────────────────────────────────────


def _append_simpson_view_values(
    values: list[ReportValue],
    lvef: LvefResult,
    metrics: LvViewMetrics,
    *,
    view_key: str,
    view_label: str,
    method: str,
    ctx: _ReportContext,
) -> None:
    """Length and the two volumes of one apical view; they cite the contours of that view only."""
    length_phase = "ed" if metrics.length_ed_mm is not None else "es"
    length = metrics.length_ed_mm if metrics.length_ed_mm is not None else metrics.length_es_mm
    rows = (
        _Row(
            tr("domain.report.lv_length", view=view_label),
            f"lv.length_{view_key}",
            ctx.length(length),
            ctx.length_unit,
            origin=simpson_origin(lvef, method_id=method, views=(view_key,), phase=length_phase),
        ),
        _Row(
            tr("domain.report.kdo_lv", view=view_label),
            view_measurement_id("kdo", view_label),
            ctx.volume(metrics.edv_ml),
            ctx.volume_unit,
            "LVEDV",
            simpson_origin(lvef, method_id=method, views=(view_key,), phase="ed"),
        ),
        _Row(
            tr("domain.report.kso_lv", view=view_label),
            view_measurement_id("kso", view_label),
            ctx.volume(metrics.esv_ml),
            ctx.volume_unit,
            "LVESV",
            simpson_origin(lvef, method_id=method, views=(view_key,), phase="es"),
        ),
    )
    _add_rows(values, rows, sex=ctx.sex, group=GROUP_LEFT_VENTRICLE)


def _append_simpson_lv_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """Simpson volumes per view and biplane, LVEF and stroke volume."""
    lvef = snapshot.lvef
    if lvef is None:
        return
    # Every value below comes from the endocardial contours of the study,
    # and those contours recorded their clip and frame. The origins are
    # read from that record — a contour whose lineage was not stored
    # leaves its value unrecorded rather than guessed from the snapshot.
    method = _simpson_method(lvef)
    for view_key, view_label, metrics in (("a4c", "4C", lvef.a4c), ("a2c", "2C", lvef.a2c)):
        if metrics is not None:
            _append_simpson_view_values(
                values, lvef, metrics, view_key=view_key, view_label=view_label, method=method, ctx=ctx
            )
    both_origin = simpson_origin(lvef, method_id=method, phase="both")
    rows = (
        _Row(
            tr("domain.report.kdo_lv", view="BP"),
            "lv.edv_bp",
            ctx.volume(lvef.edv_bi_ml),
            ctx.volume_unit,
            "LVEDV",
            simpson_origin(lvef, method_id=method, phase="ed"),
        ),
        _Row(
            tr("domain.report.kso_lv", view="BP"),
            "lv.esv_bp",
            ctx.volume(lvef.esv_bi_ml),
            ctx.volume_unit,
            "LVESV",
            simpson_origin(lvef, method_id=method, phase="es"),
        ),
        _Row(tr("domain.report.lvef"), "lv.ef_bp", lvef.lvef_percent, "%", "LVEF", both_origin),
        # Stroke volume is EDV − ESV of the contours, not of the M-mode
        # calipers: the origin must name the Simpson contours.
        _Row(tr("domain.report.sv"), "lv.sv", ctx.volume(lvef.sv_ml), ctx.volume_unit, "LVSV", both_origin),
    )
    _add_rows(values, rows, sex=ctx.sex, group=GROUP_LEFT_VENTRICLE)


def _append_teichholz_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """Teichholz volumes, EF and SV from the M-mode diameters."""
    teichholz = snapshot.teichholz
    if teichholz is None:
        return
    ed_origin = linear_caliper_origin(snapshot, LVEDD_ALIASES, METHOD_TEICHHOLZ)
    es_origin = linear_caliper_origin(snapshot, LVESD_ALIASES, METHOD_TEICHHOLZ)
    both_origin = caliper_pair_origin(snapshot, METHOD_TEICHHOLZ)
    rows = (
        _Row(_label_catalog("lv.edv_teich"), "lv.edv_teich", teichholz.edv_ml, "mL", "LVEDV", ed_origin),
        _Row(_label_catalog("lv.esv_teich"), "lv.esv_teich", teichholz.esv_ml, "mL", "LVESV", es_origin),
        _Row(_label_catalog("lv.ef_teich"), "lv.ef_teich", teichholz.lvef_percent, "%", "LVEF", both_origin),
        _Row(tr("result.lv_sv_teich"), "lv.sv", teichholz.sv_ml, "mL", None, both_origin, "lv.sv_teich"),
    )
    _add_rows(values, rows, sex=ctx.sex, group=GROUP_LEFT_VENTRICLE)


def _append_lv_mass_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """LV mass and relative wall thickness."""
    # LV mass and relative wall thickness are computed from the same M-mode
    # calipers as Teichholz (EDD/ESD, PWT, IVST), so they carry the caliper
    # origin instead of «происхождение не записано».
    origin = linear_caliper_origin(snapshot, LVEDD_ALIASES | LVESD_ALIASES, METHOD_LINEAR_DERIVED)
    rows = (
        _Row(_label("panel.lv_mass"), "lv.mass", snapshot.lvm_g, "g", "LVM", origin),
        _Row(_label("result.rwt"), "lv.rwt", snapshot.rwt, "", "RWT", origin),
    )
    _add_rows(values, rows, sex=ctx.sex, group=GROUP_LEFT_VENTRICLE)


def _append_lv_function_text_values(
    values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext
) -> None:
    """Diastolic grade, the diastology assessment and the stress-echo scoring of the LV group."""
    if snapshot.diastology_grade:
        values.append(_text_value(tr("domain.report.diastolic"), snapshot.diastology_grade, group=GROUP_LEFT_VENTRICLE))
    _append_diastology_report_values(values, snapshot, group=GROUP_LEFT_VENTRICLE)
    if snapshot.diastology is not None or snapshot.diastology_grade:
        values.append(
            _text_value(
                tr("calc.experimental_research"), tr("calc.experimental_research_warning"), group=GROUP_LEFT_VENTRICLE
            )
        )
    # Stress-echo WMSI (plan А.11) lives at the snapshot level, not inside the
    # strain section: scoring works without strain and without a GLS row.
    _append_stress_echo_report_values(values, snapshot, group=GROUP_LEFT_VENTRICLE)


def _append_diastology_report_values(
    values: list[ReportValue],
    snapshot: MeasurementSnapshot,
    *,
    group: str,
) -> None:
    """Append the turnkey diastology section (plan А.10): criteria + verdict.

    The raw fields (E, A, e′, TR, …) already have their own rows from the
    Doppler appendix; this section adds the assessment itself — each ASE
    criterion with its value, threshold and verdict, then the one-line
    conclusion with the criteria arithmetic (or the missing-inputs list —
    the honest indeterminate). Nothing here when the study has no Doppler
    data at all.
    """
    assessment = snapshot.diastology
    if assessment is None:
        return
    language = get_language()
    for row in assessment.criteria:
        verdict = assessment.criterion_verdict(row, language=language)
        values.append(
            _text_value(
                f"{assessment.criterion_label(row.id, language=language)} {row.limit}",
                f"{row.value:.1f} — {verdict}",
                group=group,
            )
        )
    note = assessment.verdict_note(language=language)
    if note:
        values.append(_text_value(tr("domain.report.diastology_note"), note, group=group))


# ── atria, IVC and right ventricle ──────────────────────────────────────────


def _ivc_pair_mm(measurements: Iterable[LinearMeasurement]) -> tuple[float | None, float | None]:
    """Newest M-mode IVC diameters (expiration, inspiration) in mm.

    The tuple order is insertion order, so the last matching entry wins; the
    Doppler-zone calipers and uncalibrated lengths are not IVC diameters.
    """
    exp = insp = None
    for item in measurements:
        if item.doppler or item.millimeter_length is None:
            continue
        key = item.label.strip().casefold()
        if key == "ivc-exp":
            exp = item.millimeter_length
        elif key == "ivc-insp":
            insp = item.millimeter_length
    return exp, insp


def _la_simpson_rows(la: ChamberSimpsonResult, ctx: _ReportContext) -> list[_Row]:
    """Atrial volumes and area traced on the apical views."""
    from echo_personal_tool.domain.calculations.chamber_simpson import (
        confirmed_biplane_es_volume_ml,
        es_volume_from_view,
    )

    # Item 5 (2026-11-18): every measured row cites its contours — the
    # atrial volumes used to print without any provenance at all.
    rows = [
        _Row(
            _label_catalog("la.lav_a4c"),
            "la.lav_a4c",
            ctx.volume(es_volume_from_view(la.a4c)),
            ctx.volume_unit,
            "LAV",
            simpson_origin(la, method_id=METHOD_SIMPSON_MONOPLANE, views=("a4c",), phase="es"),
        )
    ]
    # The averaged monoplane value is not promoted to the «LAV (biplane)»
    # row; only a confirmed coupled-disk result can fill it (F08).
    biplane_volume = confirmed_biplane_es_volume_ml(la)
    if biplane_volume is not None:
        rows.append(
            _Row(
                _label_catalog("la.lav_bp"),
                "la.lav_bp",
                ctx.volume(biplane_volume),
                ctx.volume_unit,
                "LAV",
                simpson_origin(la, method_id=METHOD_SIMPSON_BIPLANE, phase="es"),
            )
        )
    rows.append(
        _Row(
            _label_catalog("la.area"),
            "la.area",
            ctx.area(la.area_cm2),
            ctx.area_unit,
            "LA Area",
            # The area is a traced contour of the apical view (same lineage).
            simpson_origin(la, method_id=METHOD_PLANIMETER, views=("a4c",), phase="es"),
        )
    )
    return rows


def _append_left_atrium_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """Simpson atrial rows, or the area-length volume of older records."""
    if snapshot.la_simpson is not None:
        rows = _la_simpson_rows(snapshot.la_simpson, ctx)
    elif snapshot.la_volume is not None:
        # The area-length record stores no contour lineage (honest gap).
        rows = [
            _Row(
                _label_catalog("la.lav_al"),
                "la.lav_al",
                snapshot.la_volume.volume_ml,
                "mL",
                origin=derived_origin(METHOD_PLANIMETER),
            )
        ]
    else:
        return
    _add_rows(values, rows, sex=ctx.sex, group=GROUP_LEFT_ATRIUM)


def _append_right_atrium_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """Right-atrial area and volume traced on the apical four-chamber view."""
    ra = snapshot.ra_simpson
    if ra is None:
        return
    from echo_personal_tool.domain.calculations.chamber_simpson import es_volume_from_view

    rows = (
        _Row(
            _label_catalog("ra.area"),
            "ra.area",
            ctx.area(ra.area_cm2),
            ctx.area_unit,
            "RA Area",
            simpson_origin(ra, method_id=METHOD_PLANIMETER, views=("a4c",), phase="es"),
        ),
        _Row(
            _label("result.rav_4c"),
            "ra.vol",
            ctx.volume(es_volume_from_view(ra.a4c) or ra.max_volume_ml),
            ctx.volume_unit,
            "RAV",
            simpson_origin(ra, method_id=METHOD_SIMPSON_MONOPLANE, views=("a4c",), phase="es"),
        ),
    )
    _add_rows(values, rows, sex=ctx.sex, group=GROUP_RIGHT_ATRIUM)


def _append_ivc_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """Derived RAP (ДПП) and IVC collapse from the M-mode IVC pair (IVC-EXP / IVC-INSP).

    Both calipers must be present; the guideline estimate is 3 | 8 | 15 mmHg.
    Both rows are derived from the two IVC calipers, so both clips are cited.
    """
    exp_mm, insp_mm = _ivc_pair_mm(snapshot.linear_measurements)
    if exp_mm is None or insp_mm is None:
        return
    collapse, rap = rap_from_ivc_pair(exp_mm, insp_mm)
    origin = ivc_pair_origin(snapshot, METHOD_LINEAR_DERIVED)
    rows = (
        _Row(_label("result.rap_by_ivc"), "ra.rap", None if rap is None else float(rap), "mmHg", "RAP", origin),
        # No ``ivc.collapse`` catalog entry exists and format_measurement
        # raises on unknown ids; the row borrows a 0-decimal percent
        # spec for formatting only (ReportValue keeps no measurement id).
        _Row(
            _label("result.ivc_collapse"),
            "vessel.stenosis_d",
            None if collapse is None else float(collapse),
            "%",
            origin=origin,
        ),
    )
    _add_rows(values, rows, sex=ctx.sex, group=GROUP_RIGHT_ATRIUM)


def _append_right_ventricle_values(
    values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext
) -> None:
    """RV fractional area change and the traced RV volume."""
    rv = snapshot.rv_simpson
    rows = (
        _Row(_label("result.fac"), "rv.fac", snapshot.rv_fac_percent, "%", "FAC"),
        _Row(tr("domain.report.rv_volume"), "rv.edv_a4c", rv.max_volume_ml if rv is not None else None, "mL"),
    )
    _add_rows(values, rows, sex=ctx.sex, group=GROUP_RIGHT_VENTRICLE)


# ── Doppler ─────────────────────────────────────────────────────────────────

#: One Doppler row before emission: label, measurement id, value, unit, group.
_DopplerRow = tuple[str, str, float | None, str, str]

#: Flow site → anatomical group of its Vmax/PG/VTI rows.
_FLOW_GROUPS: Mapping[str, str] = {
    "MV": GROUP_MITRAL_VALVE,
    "MR": GROUP_MITRAL_VALVE,
    "AV": GROUP_AORTIC_VALVE,
    "LVOT": GROUP_AORTIC_VALVE,
    "AR": GROUP_AORTIC_VALVE,
    "TV": GROUP_TRICUSPID_VALVE,
    "TR": GROUP_TRICUSPID_VALVE,
    "PV": GROUP_RIGHT_VENTRICLE,
    "RVOT": GROUP_RIGHT_VENTRICLE,
    "PR": GROUP_RIGHT_VENTRICLE,
}


def _doppler_scalar_rows(doppler: DopplerResults) -> list[_DopplerRow]:
    """Mitral inflow, tissue Doppler, timing and dP/dt rows (everything except the flow sites)."""
    return [
        (_label("menu.ar_reversal_edv"), "ar.reversal_edv", doppler.ar_reversal_edv_cm_s, "cm/s", GROUP_AORTIC_VALVE),
        (
            _label("menu.mr_pv_s_reversal"),
            "mr.pv_s_reversal",
            doppler.mr_pv_s_reversal_cm_s,
            "cm/s",
            GROUP_MITRAL_VALVE,
        ),
        (
            _label("menu.tr_hv_s_reversal"),
            "tr.hv_s_reversal",
            doppler.tr_hv_s_reversal_cm_s,
            "cm/s",
            GROUP_TRICUSPID_VALVE,
        ),
        (
            _label("menu.pr_pa_d_reversal"),
            "pr.pa_d_reversal",
            doppler.pr_pa_d_reversal_cm_s,
            "cm/s",
            GROUP_RIGHT_VENTRICLE,
        ),
        (_label("result.mv_e"), "mv.e", doppler.e_cm_s, "cm/s", GROUP_MITRAL_VALVE),
        (_label("result.mv_a"), "mv.a", doppler.a_cm_s, "cm/s", GROUP_MITRAL_VALVE),
        (_label("result.mv_ea_ratio"), "mv.ea", doppler.e_a_ratio, "", GROUP_MITRAL_VALVE),
        (_label("result.mv_dt"), "mv.dt", doppler.dt_ms, "ms", GROUP_MITRAL_VALVE),
        (_label("result.ivrt"), "lv.ivrt", doppler.ivrt_ms, "ms", GROUP_MITRAL_VALVE),
        ("AT", "mv.at", doppler.at_ms, "ms", GROUP_AORTIC_VALVE),
        ("ET", "doppler.et", doppler.et_ms, "ms", GROUP_AORTIC_VALVE),
        (_label("result.e_prime_sept"), "tdi.e_sept", doppler.e_prime_sept_cm_s, "cm/s", GROUP_MITRAL_VALVE),
        (_label("result.e_prime_lat"), "tdi.e_lat", doppler.e_prime_lat_cm_s, "cm/s", GROUP_MITRAL_VALVE),
        (_label("result.e_prime_avg"), "tdi.e_avg", doppler.e_prime_avg_cm_s, "cm/s", GROUP_MITRAL_VALVE),
        (_label("result.e_over_e_prime"), "mv.e_e_avg", doppler.e_over_e_prime, "", GROUP_MITRAL_VALVE),
        ("E/e' sept", "tdi.e_e_sept", doppler.e_over_e_prime_sept, "", GROUP_MITRAL_VALVE),
        ("E/e' lat", "tdi.e_e_lat", doppler.e_over_e_prime_lat, "", GROUP_MITRAL_VALVE),
        ("e'/a'", "tdi.e_a_prime", doppler.e_prime_over_a_prime, "", GROUP_MITRAL_VALVE),
        # s' of the tricuspid annulus, the septal/lateral s' of the mitral
        # annulus and both dP/dt rates are measurements of their own: they
        # reached the viewer overlay (and, for dP/dt, the calculator) but
        # never the report (2026-11-17 list, items 1, 3 and 5).
        (_label_catalog("rv.s_prime"), "rv.s_prime", doppler.s_prime_rv_cm_s, "cm/s", GROUP_RIGHT_VENTRICLE),
        (
            _label_catalog("tdi.s_prime_sept"),
            "tdi.s_prime_sept",
            doppler.s_prime_sept_cm_s,
            "cm/s",
            GROUP_MITRAL_VALVE,
        ),
        (_label_catalog("tdi.s_prime_lat"), "tdi.s_prime_lat", doppler.s_prime_lat_cm_s, "cm/s", GROUP_MITRAL_VALVE),
        (_label_catalog("mr.dpdt"), "mr.dpdt", lv_dpdt_mmhg_s(doppler.mr_dpdt_ms), "mmHg/s", GROUP_LEFT_VENTRICLE),
        (_label_catalog("tr.dpdt"), "tr.dpdt", rv_dpdt_mmhg_s(doppler.tr_dpdt_ms), "mmHg/s", GROUP_RIGHT_VENTRICLE),
    ]


def _doppler_timing_rows(doppler: DopplerResults) -> tuple[_DopplerRow, ...]:
    """Pressure half-times and the acceleration/ejection times printed after the flow sites."""
    return (
        (_label_catalog("mv.pht"), "mv.pht", doppler.mv_pht_ms, "ms", GROUP_MITRAL_VALVE),
        (_label_catalog("tv.pht"), "tv.pht", doppler.tv_pht_ms, "ms", GROUP_TRICUSPID_VALVE),
        (_label_catalog("ar.pht"), "ar.pht", doppler.ar_pht_ms, "ms", GROUP_AORTIC_VALVE),
        (_label_catalog("pr.pht"), "pr.pht", doppler.pr_pht_ms, "ms", GROUP_RIGHT_VENTRICLE),
        (_label_catalog("av.at"), "av.at", doppler.av_at_ms, "ms", GROUP_AORTIC_VALVE),
        (_label_catalog("av.et"), "av.et", doppler.av_et_ms, "ms", GROUP_AORTIC_VALVE),
        (_label_catalog("rvot.at"), "rvot.at", doppler.rvot_at_ms, "ms", GROUP_RIGHT_VENTRICLE),
    )


@dataclass
class _FlowAnnotations:
    """Per-label extras of the flow-site rows: display mode, repeat statistics, origin and parameter id.

    A later flow with the same label overwrites an earlier one, exactly like
    the rows themselves are emitted after every site has been read.
    """

    modes: dict[str, str] = field(default_factory=dict)
    sample_counts: dict[str, int] = field(default_factory=dict)
    stats: dict[str, RepeatStatistics] = field(default_factory=dict)
    origins: dict[str, ValueOrigin] = field(default_factory=dict)
    parameters: dict[str, str] = field(default_factory=dict)

    def record(self, doppler: DopplerResults, flow: DopplerFlowResult) -> tuple[_DopplerRow, ...]:
        """Remember the extras of one flow site and return its five rows."""
        group = _FLOW_GROUPS.get(flow.site, GROUP_OTHER)
        readings = (
            ("Vmax", flow.vmax_cm_s, "cm/s"),
            ("PGmax", flow.pgmax_mmhg, "mmHg"),
            ("Vmean", flow.vmean_cm_s, "cm/s"),
            ("PGmean", flow.pgmean_mmhg, "mmHg"),
            ("VTI", flow.vti_cm, "cm"),
        )
        for kind, _reading, _unit in readings:
            label = _flow(flow.site, kind)
            self.origins[label] = doppler_flow_origin(doppler, flow, kind)
            # A generic precision id (e.g. doppler.vmean) is not a site.
            self.parameters[label] = f"{flow.site.lower()}.{kind.lower()}"
        vmax_label = _flow(flow.site, "Vmax")
        vti_label = _flow(flow.site, "VTI")
        self.modes[vmax_label] = flow.mode
        self.modes[_flow(flow.site, "Vmean")] = flow.mode
        vmax_repeat_count = flow.vmax_repeats or flow.vti_repeats
        self.sample_counts[vmax_label] = flow.vmax_stats.n or report_sample_count(vmax_repeat_count)
        self.sample_counts[vti_label] = flow.vti_stats.n or report_sample_count(flow.vti_repeats)
        self.stats[vmax_label] = flow.vmax_stats
        self.stats[vti_label] = flow.vti_stats
        return tuple(
            (_flow(flow.site, kind), flow_measurement_id(flow.site, kind), reading, unit, group)
            for kind, reading, unit in readings
        )

    def display_velocity(
        self, label: str, measurement_id: str, value: float | None, unit: str
    ) -> tuple[float | None, str, float | None, float]:
        """Value, unit, norm scale and SD factor of a row; CW velocities read in m/s."""
        if label not in self.modes or value is None:
            return value, unit, None, 1.0
        value, unit, _ = scale_velocity_for_display(value, self.modes[label], measurement_id=measurement_id)
        if unit == "m/s":
            return value, unit, 1.0, 0.01
        return value, unit, None, 1.0

    def repeat_statistics(self, label: str, stats_factor: float) -> tuple[int | None, float | None, float | None]:
        """Sample count, SD and CV of a repeated reading; a single reading prints none."""
        sample_count = self.sample_counts.get(label)
        if sample_count is None or sample_count <= 1:
            return None, None, None
        stats = self.stats.get(label)
        if stats is None or stats.sd is None:
            return sample_count, None, None
        return sample_count, stats.sd * stats_factor, stats.cv_percent


def _doppler_row_value(
    row: _DopplerRow, annotations: _FlowAnnotations, doppler: DopplerResults, sex: str
) -> ReportValue | None:
    label, measurement_id, raw_value, raw_unit, group = row
    value, unit, scale, stats_factor = annotations.display_velocity(label, measurement_id, raw_value, raw_unit)
    sample_count, repeat_sd, repeat_cv = annotations.repeat_statistics(label, stats_factor)
    return _value(
        label,
        measurement_id,
        value,
        unit,
        sex=sex,
        group=group,
        scale=scale,
        sample_count=sample_count,
        repeat_sd=repeat_sd,
        repeat_cv=repeat_cv,
        origin=annotations.origins.get(label) or doppler_value_origin(doppler, measurement_id),
        parameter_id=annotations.parameters.get(label, measurement_id),
    )


def _append_doppler_report_values(
    values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext
) -> None:
    """Append Doppler measurements with mode-specific units and sample counts."""
    doppler = snapshot.doppler
    if doppler is None:
        return
    heart_rate = _value(
        _label("result.doppler_heart_rate"),
        "hr",
        doppler.heart_rate_bpm,
        tr("unit.bpm"),
        group=GROUP_OTHER,
        origin=doppler_value_origin(doppler, "hr"),
    )
    _add(values, heart_rate)
    annotations = _FlowAnnotations()
    rows = _doppler_scalar_rows(doppler)
    for flow in _flow_results_for_display(doppler):
        rows.extend(annotations.record(doppler, flow))
    rows.extend(_doppler_timing_rows(doppler))
    for row in rows:
        _add(values, _doppler_row_value(row, annotations, doppler, ctx.sex))


# ── indexed values ──────────────────────────────────────────────────────────


def _bsa_origin(snapshot: MeasurementSnapshot) -> ValueOrigin:
    """Origin of the BSA: the height, weight and source it was computed from."""
    basis = snapshot.indexed.bsa_basis if snapshot.indexed is not None else None
    inputs: list[OriginInput] = []
    if basis is not None:
        if basis.height_cm is not None:
            inputs.append(OriginInput("height_cm", f"{basis.height_cm:g}"))
        if basis.weight_kg is not None:
            inputs.append(OriginInput("weight_kg", f"{basis.weight_kg:g}"))
        if basis.source:
            inputs.append(OriginInput("bsa_source", basis.source))
    return calculator_origin("bsa", inputs=tuple(inputs))


def _indexed_row_origins(snapshot: MeasurementSnapshot, bsa_origin: ValueOrigin) -> dict[str, ValueOrigin | None]:
    """Origin of each indexed row: the lineage of the measurement it divides by the BSA."""
    lvef = snapshot.lvef
    method = _simpson_method(lvef)
    la = snapshot.la_simpson
    ra = snapshot.ra_simpson
    return {
        "patient.bsa": bsa_origin,
        "lv.mass_i": linear_caliper_origin(snapshot, LVEDD_ALIASES | LVESD_ALIASES, METHOD_LINEAR_DERIVED),
        "lv.edvi": simpson_origin(lvef, method_id=method, phase="ed"),
        "lv.esvi": simpson_origin(lvef, method_id=method, phase="es"),
        "lv.edvi_a4c": simpson_origin(lvef, method_id=method, views=("a4c",), phase="ed"),
        "lv.esvi_a4c": simpson_origin(lvef, method_id=method, views=("a4c",), phase="es"),
        "lv.edvi_a2c": simpson_origin(lvef, method_id=method, views=("a2c",), phase="ed"),
        "lv.esvi_a2c": simpson_origin(lvef, method_id=method, views=("a2c",), phase="es"),
        "la.lavi_a4c": simpson_origin(la, method_id=METHOD_SIMPSON_MONOPLANE, views=("a4c",), phase="es"),
        "la.lavi_bp": simpson_origin(la, method_id=METHOD_SIMPSON_BIPLANE, phase="es"),
        "ra.ravi": simpson_origin(ra, method_id=METHOD_SIMPSON_MONOPLANE, views=("a4c",), phase="es"),
    }


def _append_indexed_report_values(
    values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext
) -> None:
    """Append the BSA, the BSA-indexed values and the BSA source row."""
    indexed = snapshot.indexed
    if indexed is None:
        return
    from echo_personal_tool.domain.calculations.chamber_simpson import confirmed_biplane_es_volume_ml
    from echo_personal_tool.domain.services.bsa_provenance import bsa_source_label

    lav_bi_index = (
        indexed.lav_bi_index_ml_m2 if confirmed_biplane_es_volume_ml(snapshot.la_simpson) is not None else None
    )
    # Item 5 (2026-11-18): an index is its source measurement divided by
    # the BSA — the row cites exactly that measurement's lineage.
    bsa_origin = _bsa_origin(snapshot)
    origins = _indexed_row_origins(snapshot, bsa_origin)
    lv_grp = GROUP_LEFT_VENTRICLE
    indexed_values = (
        ("BSA", "patient.bsa", indexed.bsa_m2, "m²", GROUP_OTHER, None),
        (_label_catalog("lv.mass_i"), "lv.mass_i", indexed.lvmi_g_m2, "g/m²", lv_grp, "LVMI"),
        (_label_catalog("lv.edvi"), "lv.edvi", indexed.simpson_edvi_ml_m2, "mL/m²", lv_grp, "LVEDVi"),
        (_label_catalog("lv.esvi"), "lv.esvi", indexed.simpson_esvi_ml_m2, "mL/m²", lv_grp, "LVESVi"),
        (_label_index("edvi", "4C"), "lv.edvi_a4c", indexed.simpson_a4c_edvi_ml_m2, "mL/m²", lv_grp, "LVEDVi"),
        (_label_index("esvi", "4C"), "lv.esvi_a4c", indexed.simpson_a4c_esvi_ml_m2, "mL/m²", lv_grp, "LVESVi"),
        (_label_index("edvi", "2C"), "lv.edvi_a2c", indexed.simpson_a2c_edvi_ml_m2, "mL/m²", lv_grp, "LVEDVi"),
        (_label_index("esvi", "2C"), "lv.esvi_a2c", indexed.simpson_a2c_esvi_ml_m2, "mL/m²", lv_grp, "LVESVi"),
        (_label_index("lavi", "4C"), "la.lavi_a4c", indexed.lav_4c_index_ml_m2, "mL/m²", GROUP_LEFT_ATRIUM, "LAVi"),
        (_label_index("lavi", "BP"), "la.lavi_bp", lav_bi_index, "mL/m²", GROUP_LEFT_ATRIUM, "LAVi"),
        # Item 6 of the 2026-11-18 list: иОПП has its own reference
        # (RAVi ≤34 муж. / ≤27 жен. мл/м²); it must not borrow the
        # absolute RAV norm («≤39 как для ОПП»).
        (_label_index("ravi"), "ra.ravi", indexed.rav_index_ml_m2, "mL/m²", GROUP_RIGHT_ATRIUM, "RAVi"),
    )
    for label, measurement_id, indexed_val, unit, group, norm_label in indexed_values:
        row = _Row(label, measurement_id, indexed_val, unit, norm_label, origins.get(measurement_id))
        _add_rows(values, (row,), sex=ctx.sex, group=group)
    values.append(
        ReportValue(
            label=tr("domain.report.bsa_source"),
            value=bsa_source_label(indexed.bsa_basis),
            parameter_id="patient.bsa_source",
            group=GROUP_OTHER,
            origin=bsa_origin,
        )
    )


# ── strain ──────────────────────────────────────────────────────────────────


def _append_strain_report_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """Append GLS report values."""
    strain = snapshot.strain
    if strain is None or not strain.has_values:
        return
    rows = [
        _Row(
            _strain(view),
            strain_measurement_id(view),
            value,
            "%",
            "GLS",
            strain_value_origin(strain, strain_measurement_id(view), view=view),
        )
        for view, value in strain.gls_by_view
    ]
    rows.append(
        _Row(
            tr("domain.report.strain_gls_av", n=str(len(strain.views_valid))),
            "lv.gls",
            strain.gls_average,
            "%",
            "GLS",
            strain_value_origin(strain, "lv.gls"),
        )
    )
    _add_rows(values, rows, sex=ctx.sex, group=GROUP_LEFT_VENTRICLE)
    _append_myocardial_work_values(values, strain, sex=ctx.sex)
    _append_la_strain_report_values(values, strain, sex=ctx.sex)
    _append_rv_strain_report_values(values, strain, sex=ctx.sex)
    _append_layered_strain_report_values(values, strain, sex=ctx.sex)


def _append_stress_echo_report_values(values: list[ReportValue], snapshot: MeasurementSnapshot, *, group: str) -> None:
    """Append the stress-echo WMSI section (plan А.11); rows live in report_stress_echo."""
    if snapshot.stress_echo is not None:
        values.extend(stress_echo_report_values(snapshot.stress_echo, group=group))


def _append_layered_strain_report_values(values: list[ReportValue], strain: StrainReport, *, sex: str) -> None:
    """Append the layered LV strain rows (plan А.8, issue #646) when measured.

    Three rows, all in the LV group and honest like the MW/LA/RV ones: the
    mid-wall and epicardial GLS (the endocardial GLS *is* the main GLS row —
    it is not repeated) and the transmural gradient ``GLS_epi − GLS_endo`` in
    percentage points, positive when the endocardium deforms more. Each mean
    covers the views that produced that value; a value no view measured has
    no row, and a view without layers adds nothing.
    """
    if not strain.layer_gls_by_view:
        return
    rows = (
        _Row(tr("domain.report.strain_layer_mid"), "lv.gls_mid", strain.layer_mid_pct, "%"),
        _Row(tr("domain.report.strain_layer_epi"), "lv.gls_epi", strain.layer_epi_pct, "%"),
        _Row(tr("domain.report.strain_gradient"), "lv.gls_gradient", strain.layer_gradient_pp, "%"),
    )
    _add_rows(values, rows, sex=sex, group=GROUP_LEFT_VENTRICLE)


def _append_rv_strain_report_values(values: list[ReportValue], strain: StrainReport, *, sex: str) -> None:
    """Append the RV free-wall strain row (plan А.7, issue #645) when measured.

    One row: the peak-systolic free-wall GLS with the LV sign convention.
    No reference-norm label — the row is honest like the MW/LA rows; the mean
    covers the views that produced the measurement.
    """
    if not strain.rv_strain_by_view:
        return
    row = _Row(tr("domain.report.rv_strain_free_wall"), "rv.gls", strain.rv_gls_pct, "%")
    _add_rows(values, (row,), sex=sex, group=GROUP_RIGHT_VENTRICLE)


def _append_la_strain_report_values(values: list[ReportValue], strain: StrainReport, *, sex: str) -> None:
    """Append the LA strain rows (plan А.6, issue #644) when a view measured it.

    Reservoir/conduit/booster magnitudes in percent; no reference-norm label
    here — the row is honest like the MW rows, the method note travels in the
    strain section's declarations. The means cover the views that produced
    each phase; a phase no view measured has no row.
    """
    if not strain.la_strain_by_view:
        return
    rows = (
        _Row(tr("domain.report.la_strain_reservoir"), "la.lasr", strain.la_reservoir_pct, "%"),
        _Row(tr("domain.report.la_strain_conduit"), "la.lascd", strain.la_conduit_pct, "%"),
        _Row(tr("domain.report.la_strain_booster"), "la.lasct", strain.la_booster_pct, "%"),
    )
    _add_rows(values, rows, sex=sex, group=GROUP_LEFT_ATRIUM)


def _append_myocardial_work_values(values: list[ReportValue], strain: StrainReport, *, sex: str) -> None:
    """Append the Myocardial Work rows (plan А.9) when a cuff pressure exists.

    No reference-norm label: the MW numbers carry no ASE reference table here,
    and a norm-less row is honest — the method note states the inputs.
    """
    if not strain.mw_by_view:
        return
    rows = (
        _Row(tr("domain.report.mw_gwi"), "lv.gwi", strain.gwi_mmhg_pct, "mmHg%"),
        _Row(tr("domain.report.mw_gcw"), "lv.gcw", strain.gcw_mmhg_pct, "mmHg%"),
        _Row(tr("domain.report.mw_gww"), "lv.gww", strain.gww_mmhg_pct, "mmHg%"),
        _Row(tr("domain.report.mw_gwe"), "lv.gwe", strain.gwe_percent, "%"),
    )
    _add_rows(values, rows, sex=sex, group=GROUP_LEFT_VENTRICLE)


# ── planimetry and calipers ─────────────────────────────────────────────────


def _append_planimeter_report_values(
    values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext
) -> None:
    """Append traced planimetry values with their measurement lineage."""
    for planimeter_item in snapshot.planimeter:
        measurement_id = {
            "area": "planimeter.area",
            "volume": "planimeter.volume",
        }.get(planimeter_item.kind, "planimeter.length")
        vca_id = {"3D MR VCA": "mr.vca_3d", "3D AR VCA": "ar.vca_3d"}.get(planimeter_item.label)
        if planimeter_item.kind == "area" and vca_id is not None:
            measurement_id = vca_id
        else:
            vca_id = None
        entry = _value(
            planimeter_item.label,
            measurement_id,
            planimeter_item.value,
            planimeter_item.unit,
            sex=ctx.sex,
            default_group=GROUP_PLANIMETRY,
            origin=planimeter_origin(planimeter_item),
            parameter_id=vca_id or named_parameter(measurement_id, planimeter_item.label),
        )
        _add(values, entry)


@dataclass(frozen=True)
class _Caliper:
    """One named linear caliper with its translated label, parameter id and origin."""

    measurement: LinearMeasurement
    label: str
    parameter: str
    origin: ValueOrigin

    @classmethod
    def of(cls, measurement: LinearMeasurement) -> _Caliper:
        return cls(
            measurement=measurement,
            label=_cal(measurement.label),
            parameter=linear_parameter(measurement),
            origin=measurement_origin(
                METHOD_DOPPLER_CALIPER if measurement.doppler else METHOD_LINEAR_CALIPER,
                measurement_id=measurement.measurement_id,
                revision=measurement.revision,
                sop_instance_uid=measurement.sop_instance_uid,
                frame_index=measurement.frame_index,
            ),
        )

    def row(
        self,
        measurement_id: str,
        value: float | None,
        unit: str,
        *,
        sex: str,
        suffix: str = "",
        group: str | None = None,
    ) -> ReportValue | None:
        """A row of this caliper; ``suffix`` (``Δt``, ``ΔV``…) extends both the label and the parameter id."""
        return _value(
            f"{self.label} {suffix}" if suffix else self.label,
            measurement_id,
            value,
            unit,
            sex=sex,
            group=group,
            parameter_id=f"{self.parameter}.{_CALIPER_SUFFIX_IDS[suffix]}" if suffix else self.parameter,
            origin=self.origin,
        )


#: Parameter-id suffix of each derived row of a Doppler caliper.
_CALIPER_SUFFIX_IDS: Mapping[str, str] = {"Δt": "dt", "ΔV": "dv", "PGmax": "pg"}


def _percent_caliper_rows(caliper: _Caliper, ctx: _ReportContext, bsa_m2: float | None) -> list[ReportValue | None]:
    return [caliper.row("caliper.stenosis_pct", caliper.measurement.millimeter_length, "%", sex=ctx.sex)]


def _area_caliper_rows(caliper: _Caliper, ctx: _ReportContext, bsa_m2: float | None) -> list[ReportValue | None]:
    return [caliper.row("caliper.area", caliper.measurement.millimeter_length, "cm²", sex=ctx.sex)]


def _doppler_caliper_rows(caliper: _Caliper, ctx: _ReportContext, bsa_m2: float | None) -> list[ReportValue | None]:
    """Δt, ΔV and the Bernoulli peak gradient of a Doppler-zone caliper."""
    measurement = caliper.measurement
    rows: list[ReportValue | None] = []
    if measurement.time_ms is not None:
        rows.append(caliper.row("doppler.time", measurement.time_ms, "ms", sex=ctx.sex, suffix="Δt", group=GROUP_OTHER))
    if measurement.velocity_cm_s is not None:
        magnitude = abs(measurement.velocity_cm_s)
        scaled, unit, _ = scale_velocity_for_display(magnitude, measurement.doppler_mode, measurement_id="doppler.vmax")
        rows.append(caliper.row("doppler.vmax", scaled, unit, sex=ctx.sex, suffix="ΔV", group=GROUP_OTHER))
        pg = pressure_gradient_mmhg(magnitude)
        rows.append(caliper.row("doppler.pg_peak", pg, "mmHg", sex=ctx.sex, suffix="PGmax", group=GROUP_OTHER))
    return rows


def _caliper_length(measurement: LinearMeasurement, ctx: _ReportContext) -> tuple[float | None, str, str]:
    """Value, unit and catalog id of a plain length: calibrated mm/cm, else pixels."""
    named_id = measurement_for_caliper(measurement.label) or "caliper.length"
    if not ctx.calibrated:
        return measurement.pixel_length, "px", named_id
    value = measurement.millimeter_length
    if ctx.length_unit == "cm" and value is not None:
        value = value / 10.0
    return value, ctx.length_unit, "caliper.length_submm" if measurement.submillimeter else named_id


def _length_caliper_rows(caliper: _Caliper, ctx: _ReportContext, bsa_m2: float | None) -> list[ReportValue | None]:
    """A plain length, plus the BSA-indexed twin of a dilated aorta diameter."""
    value, unit, caliper_id = _caliper_length(caliper.measurement, ctx)
    entry = caliper.row(caliper_id, value, unit, sex=ctx.sex)
    if entry is None:
        return []
    index_entry = _aorta_index_entry(
        entry,
        raw_label=caliper.measurement.label,
        millimeters=caliper.measurement.millimeter_length,
        bsa_m2=bsa_m2,
        sex=ctx.sex,
        origin=caliper.origin,
        parameter=caliper.parameter,
    )
    return [entry, index_entry]


_CaliperRows = Callable[[_Caliper, _ReportContext, float | None], list[ReportValue | None]]

#: Caliper kinds in priority order; a caliper matching none is a plain length.
_CALIPER_KINDS: tuple[tuple[Callable[[LinearMeasurement], bool], _CaliperRows], ...] = (
    (lambda measurement: measurement.label in PERCENT_LABELS, _percent_caliper_rows),
    (
        lambda measurement: measurement.label in ("S1", "S2") and measurement.millimeter_length is not None,
        _area_caliper_rows,
    ),
    (lambda measurement: bool(measurement.doppler), _doppler_caliper_rows),
)


def _append_linear_report_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """Append linear calipers in calibrated or pixel units.

    The generic distance caliper (``Dist1``, ``Dist2``…) is a drawing tool, not
    a parameter: it exists to measure an artery the catalog has no name for yet,
    and its printed row would be «Dist1 — 4.2 см» with no clinical meaning
    (2026-11-17 list, item 7).  Such a caliper reaches the report only after the
    physician names it with the label picker; until then it stays on the frame.
    Named rows are unaffected — including the ones whose stored label happens to
    start with «Dist», because a named tool always maps to a catalog id.
    """
    bsa_m2 = snapshot.indexed.bsa_m2 if snapshot.indexed is not None else None
    for measurement in snapshot.linear_measurements:
        if is_unnamed_caliper_label(measurement.label):
            continue
        rows_for = next((rows for matches, rows in _CALIPER_KINDS if matches(measurement)), _length_caliper_rows)
        for entry in rows_for(_Caliper.of(measurement), ctx, bsa_m2):
            _add(values, entry)


# ── organ volumes from three dimensions ─────────────────────────────────────


def _volume_origin(measurements: Iterable[object]) -> ValueOrigin:
    """Origin of a volume derived from the three calipers it was computed from."""
    sources: list[ClipSource] = []
    ids: list[str] = []
    for measurement in measurements:
        uid = str(getattr(measurement, "sop_instance_uid", "") or "")
        if uid:
            source = ClipSource(uid, getattr(measurement, "frame_index", None))
            if source not in sources:
                sources.append(source)
        identifier = str(getattr(measurement, "measurement_id", "") or "")
        if identifier and identifier not in ids:
            ids.append(identifier)
    return derived_origin(METHOD_LINEAR_DERIVED, sources=tuple(sources), measurement_ids=tuple(ids))


def _volume_row(
    values: list[ReportValue],
    measurement_id: str,
    volume_ml: float | None,
    *,
    group: str,
    measurements: Iterable[object],
) -> None:
    """Append one derived volume row in millilitres (item 11)."""
    if volume_ml is None:
        return
    entry = _value(
        _label_catalog(measurement_id),
        measurement_id,
        volume_ml,
        "mL",
        group=group,
        origin=_volume_origin(measurements),
    )
    _add(values, entry)


#: The three calipers of each thyroid lobe (height, width, thickness).
_THYROID_LOBES: tuple[tuple[str, tuple[str, str, str]], ...] = (
    ("r", ("TH-R-H", "TH-R-W", "TH-R-TH")),
    ("l", ("TH-L-H", "TH-L-W", "TH-L-TH")),
)

#: Position of each generic «объём по трём измерениям» caliper in its triplet.
_ORGAN_TRIPLET_STEP: Mapping[str, int] = {"ORGAN-VOL-1": 0, "ORGAN-VOL-2": 1, "ORGAN-VOL-3": 2}


def _calibrated_by_label(snapshot: MeasurementSnapshot) -> dict[str, LinearMeasurement]:
    """First calibrated caliper of each label (pixel lengths cannot make a millilitre)."""
    by_label: dict[str, LinearMeasurement] = {}
    for measurement in snapshot.linear_measurements:
        if measurement.millimeter_length is not None:
            by_label.setdefault(measurement.label, measurement)
    return by_label


def _three_sizes(by_label: Mapping[str, LinearMeasurement], labels: tuple[str, str, str]) -> tuple[float, ...] | None:
    """The three millimetre sizes of ``labels``, or ``None`` when one is missing."""
    sizes = tuple(by_label[label].millimeter_length for label in labels if label in by_label)
    if len(sizes) != 3 or any(size is None for size in sizes):
        return None
    return tuple(float(size) for size in sizes if size is not None)


def _append_bladder_volume(values: list[ReportValue], by_label: Mapping[str, LinearMeasurement]) -> None:
    """Bladder volume (length × width × depth, ellipsoid)."""
    # «Высота» is the old name of the third bladder dimension; documents that
    # measured it still get their volume instead of a silent gap.
    labels = ("BL-L", "BL-W", "BL-D" if "BL-D" in by_label else "BL-H")
    sizes = _three_sizes(by_label, labels)
    if sizes is None:
        return
    measurements = tuple(by_label[label] for label in labels)
    _volume_row(values, "bladder.volume", bladder_volume_ml(*sizes), group=GROUP_KIDNEY, measurements=measurements)


def _append_thyroid_volumes(values: list[ReportValue], by_label: Mapping[str, LinearMeasurement]) -> None:
    """Each thyroid lobe (Brunn), plus the total volume when both lobes are complete."""
    lobe_volumes: list[float] = []
    for side, labels in _THYROID_LOBES:
        sizes = _three_sizes(by_label, labels)
        if sizes is None:
            continue
        volume = thyroid_lobe_volume_ml(*sizes)
        measurements = tuple(by_label[label] for label in labels)
        _volume_row(values, f"thyroid.{side}_volume", volume, group=GROUP_THYROID, measurements=measurements)
        if volume is not None:
            lobe_volumes.append(volume)
    if len(lobe_volumes) == 2:
        every_caliper = tuple(by_label[label] for _side, labels in _THYROID_LOBES for label in labels)
        _volume_row(values, "thyroid.volume", sum(lobe_volumes), group=GROUP_THYROID, measurements=every_caliper)


def _append_organ_triplet_volume(values: list[ReportValue], triplet: list[LinearMeasurement]) -> None:
    sides = [float(item.millimeter_length or 0.0) for item in triplet]
    if all(side > 0.0 for side in sides):
        volume = organ_volume_ml(sides[0], sides[1], sides[2])
        _volume_row(values, "organ.volume", volume, group=GROUP_PLANIMETRY, measurements=tuple(triplet))


def _append_organ_triplet_volumes(values: list[ReportValue], snapshot: MeasurementSnapshot) -> None:
    """Generic triplets: three consecutive ``ORGAN-VOL-1/2/3`` calipers, ellipsoid coefficient.

    A caliper out of sequence (or another ``ORGAN-VOL-`` label) breaks the
    triplet; a new ``ORGAN-VOL-1`` always starts one.
    """
    triplet: list[LinearMeasurement] = []
    for measurement in snapshot.linear_measurements:
        step = _ORGAN_TRIPLET_STEP.get(measurement.label)
        if step == 0:
            triplet = [measurement]
        elif step is not None and len(triplet) == step:
            triplet.append(measurement)
        elif measurement.label.startswith("ORGAN-VOL-"):
            triplet = []
        if len(triplet) == 3:
            _append_organ_triplet_volume(values, triplet)
            triplet = []


def _append_derived_volume_report_values(
    values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext
) -> None:
    """Organ volumes from three dimensions (item 11 of the 2026-11-06 list).

    Two kinds of rows:

    * automatic ones — the bladder (length × width × depth, ellipsoid) and each
      thyroid lobe (Brunn), plus the total thyroid volume when both lobes are
      complete.  A physician who measured the three sizes should not have to
      ask for the arithmetic;
    * the generic «объём по трём измерениям» triplets of the general tool, each
      three consecutive ``ORGAN-VOL-1/2/3`` calipers, with the ellipsoid
      coefficient.

    Only calibrated calipers can produce a volume: pixel lengths are not
    millimetres and a guessed scale must not become a printed millilitre.
    """
    by_label = _calibrated_by_label(snapshot)
    _append_bladder_volume(values, by_label)
    _append_thyroid_volumes(values, by_label)
    _append_organ_triplet_volumes(values, snapshot)


# ── vessels and IMT ─────────────────────────────────────────────────────────


def _append_vessel_report_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """Append vessel Doppler measurements with recorded source lineage.

    A named site («ОСА правая», «R renal artery»…) prefixes every row so the
    arteries measured on one frame stay distinguishable (item 2/4); the rows of
    the unnamed legacy tool keep the generic PSV/EDV labels and the vessels
    group.  The site travels in the raw internal label and is localized here.
    """
    for vessel in snapshot.vessel_measurements:
        site = _cal(vessel.label) if vessel.label else ""
        vessel_values = (
            ("PSV", "vessel.psv", vessel.psv_cm_s, "cm/s"),
            ("EDV", "vessel.edv", vessel.edv_cm_s, "cm/s"),
            ("RI", "vessel.ri", vessel.ri, ""),
            ("S/D", "vessel.sd", vessel.sd, ""),
        )
        for label, measurement_id, vessel_val, unit in vessel_values:
            if vessel_val is None:
                continue
            row_label = f"{site} {label}" if site else label
            values.append(
                ReportValue(
                    label=row_label,
                    parameter_id=f"{named_parameter('vessel', vessel.label)}.{measurement_id.removeprefix('vessel.')}",
                    value=format_measurement(measurement_id, vessel_val, unit),
                    unit=unit,
                    group=group_for_label(row_label) if site else GROUP_VESSELS,
                    origin=measurement_origin(
                        METHOD_VESSEL,
                        measurement_id=vessel.measurement_id,
                        revision=vessel.revision,
                        sop_instance_uid=vessel.sop_instance_uid,
                        frame_index=vessel.frame_index,
                    ),
                )
            )


def _append_imt_values(values: list[ReportValue], snapshot: MeasurementSnapshot, ctx: _ReportContext) -> None:
    """Intima-media thickness rows (built in report_imt)."""
    values.extend(imt_report_values(snapshot.imt_measurements))


# ── assembly ────────────────────────────────────────────────────────────────

#: A value section appends the rows of one measurement family for one snapshot;
#: sections never read each other's rows.  (Not to be confused with the
#: report-mode checklist of :mod:`report_sections`.)
_ValueSection = Callable[[list[ReportValue], MeasurementSnapshot, _ReportContext], None]

#: The sections in emission order.  Within a group the rows keep this order
#: (unless the physician reordered them), so a new section goes where its rows
#: should print, not at the end.
_VALUE_SECTIONS: tuple[_ValueSection, ...] = (
    _append_simpson_lv_values,
    _append_teichholz_values,
    _append_lv_mass_values,
    _append_lv_function_text_values,
    _append_left_atrium_values,
    _append_right_atrium_values,
    _append_ivc_values,
    _append_right_ventricle_values,
    _append_doppler_report_values,
    _append_indexed_report_values,
    _append_strain_report_values,
    _append_planimeter_report_values,
    _append_linear_report_values,
    _append_derived_volume_report_values,
    _append_vessel_report_values,
    _append_imt_values,
)


def _append_calculation_values(
    values: list[ReportValue], snapshot: MeasurementSnapshot, *, include_inputs: bool
) -> tuple[str, ...]:
    """Append the calculator outputs of the study and return their notes."""
    calculations = snapshot.calculations
    if calculations is None or calculations.standalone or not calculations.has_values:
        return ()
    values.extend(_calculation_values(calculations))
    from echo_personal_tool.domain.calculators.text import report_notes

    return report_notes(calculations, include_inputs=include_inputs)


def _group_notes(
    snapshot: MeasurementSnapshot, calculation_notes: tuple[str, ...], *, include_inputs: bool
) -> dict[str, tuple[str, ...]]:
    """Footnotes per group: calculations, strain method under the LV, provenance under «Прочие».

    ``include_inputs`` gates the machine-generated strain and provenance notes;
    the calculator decides itself what its notes say without inputs.
    """
    notes = {GROUP_CALCULATIONS: calculation_notes}
    if not include_inputs:
        return notes
    from echo_personal_tool.domain.services.provenance_notes import all_provenance_notes

    notes[GROUP_OTHER] = tuple(all_provenance_notes(snapshot))
    if snapshot.strain is not None and snapshot.strain.has_values:
        notes[GROUP_LEFT_VENTRICLE] = _strain_report_notes(snapshot.strain)
    return notes


def _judged_repeats(snapshot: MeasurementSnapshot, sex: str) -> dict[str, ReportRepeat]:
    """The repeat record of each parameter id, its candidates judged against the norms."""
    repeats: dict[str, ReportRepeat] = {}
    for repeat in snapshot.report_repeats:
        judged = _judged_repeat(repeat, sex)
        for row in repeat.parameter_ids:
            repeats[row] = judged
    return repeats


def build_report_groups(
    snapshot: MeasurementSnapshot | None,
    *,
    sex: str = "",
    length_display_unit: str = "mm",
    include_inputs: bool = True,
    value_order: Iterable[str] = (),
) -> tuple[ReportGroup, ...]:
    """Group every measurement of the study snapshot by anatomical structure.

    ``include_inputs`` gates every machine-generated footnote under the
    parameter tables: the calculations notes, the provenance notes of the
    «Прочие» group and the strain-method notes under the LV group.  With it
    off, the routine report prints the tables and nothing else — values are
    unchanged either way.
    """
    if snapshot is None:
        return ()
    context = _ReportContext.for_snapshot(snapshot, sex=sex, length_display_unit=length_display_unit)
    values: list[ReportValue] = []
    for section in _VALUE_SECTIONS:
        section(values, snapshot, context)
    calculation_notes = _append_calculation_values(values, snapshot, include_inputs=include_inputs)
    notes = _group_notes(snapshot, calculation_notes, include_inputs=include_inputs)
    ranks = {key: index for index, key in enumerate(dict.fromkeys(value_order))}
    repeats = _judged_repeats(snapshot, sex)
    grouped: list[ReportGroup] = []
    for key in GROUP_ORDER:
        group_values = tuple(value for value in values if value.group == key)
        if group_values:
            grouped.append(
                ReportGroup(
                    title=tr(f"report.group.{key}"),
                    key=key,
                    values=_keyed_values(key, group_values, ranks, repeats),
                    notes=notes.get(key, ()),
                )
            )
    return tuple(grouped)


def _readings_verdict(readings: tuple[tuple[str, float], ...], sex: str) -> bool | None:
    """``True``/``False`` from the norms of every known reading, else ``None``."""
    outside = False
    known = False
    for label, value in readings:
        flagged, norm_text = is_pathological(label, value, sex)
        if not norm_text:
            continue
        known = True
        outside = outside or flagged
    return outside if known else None


def _judged_repeat(repeat: ReportRepeat, sex: str) -> ReportRepeat:
    """Stamp each source candidate with its norm verdict (2026-11-18, item 1).

    Selection records the readings but never judges them: only the builder
    knows the patient's sex, so the hover card's green/red comes from here.
    """
    judged = tuple(
        replace(
            candidate, pathological=_readings_verdict(tuple(pair for part in candidate.readings for pair in part), sex)
        )
        if candidate.readings
        else candidate
        for candidate in repeat.candidates
    )
    return replace(repeat, candidates=judged) if judged != repeat.candidates else repeat


def _keyed_values(
    group_key: str, values: tuple[ReportValue, ...], ranks: Mapping[str, int], repeats: Mapping[str, ReportRepeat]
) -> tuple[ReportValue, ...]:
    """Key before sorting/hiding; never derive a preference from translated prose."""
    counters: dict[str, int] = {}
    keyed = []
    for value in values:
        parameter = value.parameter_id or value.label
        ordinal = counters.get(parameter, 0)
        counters[parameter] = ordinal + 1
        keyed.append(replace(value, key=f"{group_key}:{parameter}:{ordinal}", repeat=repeats.get(parameter)))
    if ranks:
        keyed.sort(key=lambda value: ranks.get(value.key, len(ranks)))
    return tuple(keyed)


def _calculator_inputs(
    calculations: CalculationsSnapshot, calculator_id: str, output_id: str
) -> tuple[OriginInput, ...]:
    """Inputs one calculator output consumed, with their recorded sources.

    The calculator engine already carries per-input provenance (``measured``,
    ``dicom``, ``manual``…), so the report does not infer anything: the card
    lists exactly the inputs that entered the formula (Э11, QH-1b).
    """
    from echo_personal_tool.domain.calculators.registry import calculator_spec, input_spec

    spec = calculator_spec(calculator_id)
    if spec is None:
        return ()
    inputs: list[OriginInput] = []
    for input_id in spec.input_closure(output_id):
        value = calculations.input(input_id)
        if value is None or not value.available:
            continue
        label = input_spec(input_id)
        text = f"{value.value:g}" if value.value is not None else ""
        if label is not None and text:
            text = f"{text} {label.unit}".strip()
        inputs.append(
            OriginInput(
                id=label.label if label is not None else input_id,
                value=text,
                source=value.source,
            )
        )
    return tuple(inputs)


def _calculation_values(calculations: CalculationsSnapshot) -> list[ReportValue]:
    """Computed calculator outputs (Э11); shared outputs (LVOT area) appear once."""
    rows: list[ReportValue] = []
    seen: set[str] = set()
    for result in calculations.results:
        for output in result.outputs:
            if not output.computed or output.id in seen:
                continue
            seen.add(output.id)
            rows.append(
                ReportValue(
                    label=output.label,
                    parameter_id=f"calc.{output.id}",
                    value=output.formatted(),
                    unit=output.unit,
                    group=GROUP_CALCULATIONS,
                    origin=calculator_origin(
                        result.calculator_id,
                        inputs=_calculator_inputs(calculations, result.calculator_id, output.id),
                    ),
                )
            )
    return rows


def review_notices(snapshot: MeasurementSnapshot | None, *, draft: bool = False) -> tuple[str, ...]:
    """Warnings every export format must carry (#555, 6.2)."""
    notices: list[str] = []
    if draft:
        notices.append(tr("report.notice.draft"))
    if snapshot is None:
        return tuple(notices)
    if not snapshot.spacing_calibrated:
        notices.append(tr("report.notice.uncalibrated"))
    if snapshot.unreviewed_contours:
        notices.append(tr_plural("report.notice.unreviewed", snapshot.unreviewed_contours))
    for family in ("simpson", "doppler", "derived", "bsa"):
        status = getattr(snapshot, f"{family}_record_status", None)
        if status is not None and getattr(status, "needs_attention", False):
            notices.append(tr(f"report.notice.stale.{family}"))
    return tuple(notices)


def _with_export_status(document: ReportDocument, snapshot: MeasurementSnapshot | None, draft: bool) -> ReportDocument:
    return replace(document, draft=draft, notices=review_notices(snapshot, draft=draft))


def build_report_document(
    snapshot: MeasurementSnapshot | None,
    patient: PatientInfo | None = None,
    *,
    sex: str = "",
    length_display_unit: str = "mm",
    profile_id: str = "",
    include_inputs: bool = True,
    hidden_keys: Iterable[str] = (),
    value_order: Iterable[str] = (),
    study_profile_id: str = "",
    draft: bool = False,
) -> ReportDocument:
    """Assemble the full report: patient header plus grouped measurements.

    ``profile_id`` selects the report format (item 7 of the 2026-11-06 list):
    the groups the format does not print are dropped here, once, so every
    consumer — the preview, the PDF, the CSV and the JSON — sees the same
    document.  An empty id is the echocardiography format of the older builds.

    ``study_profile_id`` selects the examination (item 11 of the same list):
    the measures of the other studies are dropped before the groups are
    built, so no derived row of another examination reaches the protocol; an
    empty id keeps the whole study.

    ``hidden_keys`` drops rows the physician hid (item 9) after the group is
    built and keyed, so hiding and restoring are the same operation.
    """
    from echo_personal_tool.domain.services.report_profiles import profile, profile_title
    from echo_personal_tool.domain.services.report_scope import restrict_snapshot_to_profile
    from echo_personal_tool.domain.study_profiles import is_explicit, study_profile

    info = patient or PatientInfo()
    if snapshot is not None and is_explicit(study_profile_id):
        snapshot = restrict_snapshot_to_profile(snapshot, study_profile(study_profile_id))
    if info.bsa_m2 is None and snapshot is not None and snapshot.indexed is not None:
        info = PatientInfo(**{**info.__dict__, "bsa_m2": snapshot.indexed.bsa_m2})
    groups = build_report_groups(
        snapshot,
        sex=sex,
        length_display_unit=length_display_unit,
        include_inputs=include_inputs,
        value_order=value_order,
    )
    document = ReportDocument(patient=info, groups=groups)
    if profile_id:
        chosen = profile(profile_id)
        document = replace(
            document, groups=chosen.groups(groups), title=profile_title(chosen.id, tr), profile_id=chosen.id
        )
    if snapshot is not None and study_profile_id:
        from echo_personal_tool.domain.services.report_zscore import zscore_report_values

        document = with_extra_values(
            document, zscore_report_values(snapshot, document.patient, study_profile_id=study_profile_id)
        )
    return _with_export_status(without_values(document, hidden_keys), snapshot, draft)


def with_extra_values(document: ReportDocument, rows: tuple[ReportValue, ...]) -> ReportDocument:
    """Append rows that are not measurements of the snapshot (PR-5 marks).

    «не оценивалось» is a statement of the physician, not a study value, so it
    is appended to the printed document here instead of being invented inside
    the snapshot.  Existing groups keep their order and their notes; a group
    the document did not have yet is added in :data:`GROUP_ORDER` position.
    """
    if not rows:
        return document
    groups = list(document.groups)
    for row in rows:
        index = next((i for i, group in enumerate(groups) if group.key == row.group), None)
        if index is None:
            groups.append(ReportGroup(title=tr(f"report.group.{row.group}"), key=row.group, values=(row,)))
            order = {key: position for position, key in enumerate(GROUP_ORDER)}
            groups.sort(key=lambda group: order.get(group.key, len(order)))
        else:
            group = groups[index]
            groups[index] = replace(group, values=group.values + (row,))
    return replace(document, groups=tuple(groups))
