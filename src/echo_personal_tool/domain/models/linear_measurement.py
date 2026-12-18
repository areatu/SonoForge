"""Domain helpers for linear caliper measurements."""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, radians, sin, sqrt

from echo_personal_tool.domain.doppler_catalog import format_velocity_measurement
from echo_personal_tool.domain.measurement_catalog import (
    format_measurement,
    measurement_for_caliper,
)
from echo_personal_tool.domain.translation import tr

_LABEL_I18N_KEY: dict[str, str] = {
    "IVSd": "result.ivsd",
    "IVSD": "result.ivsd",
    "LVEDD": "result.lvedd",
    "LVPWd": "result.lvpwd",
    "LVPWD": "result.lvpwd",
    "LVESD": "result.lvesd",
    "LVOTd": "menu.lvotd",
    "MR VC": "menu.mr_vc",
    "AR VC": "menu.ar_vc",
    "PR VC": "menu.pr_vc",
    "TR VC": "menu.tr_vc",
    "AR Jet D1": "measure.ar_jet_d1",
    "AR Jet S1": "measure.ar_jet_s1",
    "LVOT S": "measure.lvot_s",
    "AR Jet %D": "measure.ar_jet_d_ratio",
    "AR Jet %S": "measure.ar_jet_s_ratio",
    "LA": "menu.la_lavir",
    "IVC": "menu.ivc",
    "IVC-EXP": "menu.ivc_exp",
    "IVC-INSP": "menu.ivc_insp",
    "%D": "result.percent_d",
    "%S": "result.percent_s",
    "%D стеноз": "result.percent_d_stenosis",
    "%S стеноз": "result.percent_s_stenosis",
    "S1": "result.s1",
    "S2": "result.s2",
    "LIV-LL": "menu.liver_llt",
    "LIV-RL": "menu.liver_rlt",
    "LIV-KVR": "menu.liver_kvr",
    "GB-L": "menu.gb_length",
    "GB-W": "menu.gb_width",
    "GB-WALL": "menu.gb_wall",
    "PV": "menu.portal_vein",
    "CBD": "menu.bile_duct",
    "PANC-H": "menu.pancreas_head",
    "PANC-B": "menu.pancreas_body",
    "PANC-T": "menu.pancreas_tail",
    "PANC-D": "menu.pancreas_duct",
    "SPL-L": "menu.spleen_length",
    "SPL-W": "menu.spleen_width",
    "AA": "menu.abd_aorta",
    "FET-AO": "menu.fetal_ao_root",
    "FET-PA": "menu.fetal_pa",
    "FET-LV": "menu.fetal_lv_dia",
    "FET-RV": "menu.fetal_rv_dia",
    "RK-L": "menu.kidney_r_length",
    "RK-W": "menu.kidney_r_width",
    "RK-T": "menu.kidney_r_thickness",
    "RK-PAR": "menu.kidney_r_parenchyma",
    "RK-SIN": "menu.kidney_r_sinus",
    "LK-L": "menu.kidney_l_length",
    "LK-W": "menu.kidney_l_width",
    "LK-T": "menu.kidney_l_thickness",
    "LK-PAR": "menu.kidney_l_parenchyma",
    "LK-SIN": "menu.kidney_l_sinus",
    "BL-L": "menu.bladder_length",
    "BL-W": "menu.bladder_width",
    "BL-D": "menu.bladder_depth",
    "BL-H": "menu.bladder_height",
    "BL-WALL": "menu.bladder_wall",
    # Three dimensions of the general «объём по трём измерениям» sequence.
    "ORGAN-VOL-1": "menu.organ_volume_dim_1",
    "ORGAN-VOL-2": "menu.organ_volume_dim_2",
    "ORGAN-VOL-3": "menu.organ_volume_dim_3",
    "TH-R-TH": "menu.thyroid_r_thick",
    "TH-R-W": "menu.thyroid_r_width",
    "TH-R-H": "menu.thyroid_r_height",
    "TH-L-TH": "menu.thyroid_l_thick",
    "TH-L-W": "menu.thyroid_l_width",
    "TH-L-H": "menu.thyroid_l_height",
    "TH-IST": "menu.thyroid_isthmus",
    "IMT-R": "menu.imt_right",
    "IMT-L": "menu.imt_left",
    "BCT": "menu.vessel_bct",
    "CCA-R": "menu.vessel_cca_right",
    "CCA-L": "menu.vessel_cca_left",
    "ICA-R": "menu.vessel_ica_right",
    "ICA-L": "menu.vessel_ica_left",
    "ECA-R": "menu.vessel_eca_right",
    "ECA-L": "menu.vessel_eca_left",
    "VA-R": "menu.vessel_va_right",
    "VA-L": "menu.vessel_va_left",
    "RA-R": "menu.vessel_renal_right",
    "RA-L": "menu.vessel_renal_left",
    # Echo tool labels (2026-11-18 list, item 4 — the aorta rows). The report
    # keeps the Latin wording the physician quotes («Prox Ao»), but every
    # caliper label must cross the i18n bridge so a rename stays a locale edit
    # (test_caliper_map_shares_labels_with_i18n).
    "AV": "caliper.av",
    "Annulus": "caliper.ao_annulus",
    "Ao Sinus": "caliper.ao_sinus",
    "Ao Junction": "caliper.ao_junction",
    "Prox Ao": "caliper.prox_ao",
    "MVd": "caliper.mvd",
    "RV basal": "caliper.rv_basal",
    "RV mid": "caliper.rv_mid",
    "RVOT": "caliper.rvot",
    "RVOTd": "caliper.rvotd",
    "PISA MS": "caliper.pisa_ms",
    "PISA MR": "caliper.pisa_mr",
    "PISA AR": "caliper.pisa_ar",
    "PISA TR": "menu.pisa_tr",
}

#: Labels whose ``millimeter_length`` holds a percentage, not a length.
#:
#: The comparison tools store a ratio under ``%D``/``%S``; the vessel stenosis
#: tools store a stenosis degree under ``%D стеноз``/``%S стеноз``. All four are
#: percentages and must never be formatted as a length.
PERCENT_LABELS = frozenset({"%D", "%S", "%D стеноз", "%S стеноз", "AR Jet %D", "AR Jet %S"})

#: Labels under which the area comparison tools store a planimeter area (cm²).
AREA_LABELS = frozenset({"S1", "S2", "AR Jet S1", "LVOT S"})

#: Prefix of the labels the generic distance caliper gives itself (Dist1…).
#: One constant for the viewer that creates the label and the report that must
#: not print it (2026-11-17 list, item 7).
GENERIC_DIST_LABEL_PREFIX = "Dist"

#: Anatomical labels the measurement tools assign outside the two registries
#: («TAPSE», «Ao Sinus», …).  They are fixed parameter names: the point-menu
#: never offers to rename them (2026-11-17 list, item 1).
ANATOMICAL_CALIPER_LABELS = frozenset(
    {
        "AV",
        "Annulus",
        "Ao Junction",
        "Ao Sinus",
        "IVC",
        "IVC-EXP",
        "IVC-INSP",
        "IVS",
        "LA",
        "LVIDd",
        "LVESD",
        "M-mode",
        "MVd",
        "PISA AR",
        "PISA TR",
        "PISA MR",
        "PISA MS",
        "Prox Ao",
        "RA",
        "RV basal",
        "RV mid",
        "RVOT",
        "RVOTd",
        "TAPSE",
        "Time",
    }
)


def is_unnamed_caliper_label(label: str) -> bool:
    """True for the generic distance caliper — a drawing, not a parameter.

    ``Dist1``/``Dist2``… are placeholders the viewer assigns itself so the
    physician can measure something the catalog has no name for; the label
    picker renames the caliper to a real parameter.  A row that still carries
    the placeholder has no clinical meaning and must not reach the report.
    """
    return (label or "").strip().startswith(GENERIC_DIST_LABEL_PREFIX)


@dataclass(frozen=True)
class LinearMeasurement:
    """A single linear measurement in pixels and millimeters.

    Unless explicitly overridden by spatial vessel mode, inside a calibrated
    Doppler ROI the caliper measures spectral axes: ``doppler`` marks it,
    ``time_ms`` holds the interval between the caliper points (Δt) and
    ``velocity_cm_s`` the velocity amplitude at the end point (relative to
    the Doppler baseline when known).
    """

    label: str
    pixel_length: float
    millimeter_length: float | None
    frame_index: int | None = None
    start: tuple[float, float] | None = None
    end: tuple[float, float] | None = None
    sop_instance_uid: str = ""
    time_ms: float | None = None
    velocity_cm_s: float | None = None
    doppler: bool = False
    #: Acquisition mode captured at measurement time (``CW`` | ``PW`` | ``TDI``,
    #: empty when unknown). Only meaningful for Doppler-zone calipers; selects
    #: m/s vs cm/s for the velocity part (Э2), storage stays in cm/s.
    doppler_mode: str = ""
    #: Stable measurement ID for provenance (QH-1b.1). Empty for legacy docs.
    measurement_id: str = ""
    #: Content revision, incremented on each edit (QH-1b.1).
    revision: int = 0
    #: Spatial vessel caliper: 0.1 mm / 0.01 cm display precision, never rounded storage.
    submillimeter: bool = False

    def doppler_value_parts(self) -> list[str]:
        """Formatted Δt / velocity / PGmax parts of a Doppler caliper.

        A velocity result reads with its peak gradient (Э2: scanners show
        PGmax next to every Vmax); a pure time result carries no PG.
        """
        # Local import: calculations/__init__ re-exports doppler_metrics, which
        # depends on this module — a top-level import would be circular.
        from echo_personal_tool.domain.calculations.bernoulli import pressure_gradient_mmhg

        parts: list[str] = []
        if self.time_ms is not None:
            parts.append(f"{format_measurement('doppler.time', self.time_ms, 'ms')} ms")
        if self.velocity_cm_s is not None:
            magnitude = abs(self.velocity_cm_s)
            vel_text, unit = format_velocity_measurement("doppler.vmax", magnitude, self.doppler_mode)
            parts.append(f"{vel_text} {unit}")
            pg = pressure_gradient_mmhg(magnitude)
            if pg is not None:
                pg_text = format_measurement("doppler.pg_peak", pg, "mmHg")
                parts.append(f"PGmax {pg_text} mmHg")
        return parts

    def display_text(self, *, length_unit: str = "mm") -> str:
        i18n_key = _LABEL_I18N_KEY.get(self.label)
        display_label = tr(i18n_key) if i18n_key else self.label
        if self.doppler:
            parts = self.doppler_value_parts()
            if parts:
                return f"{display_label}: {'  '.join(parts)}"
        if self.time_ms is not None:
            hr = 60000.0 / self.time_ms if self.time_ms > 0 else 0.0
            dt_text = format_measurement("doppler.time", self.time_ms, "ms")
            hr_text = format_measurement("hr", hr, "bpm")
            return f"{display_label}: {dt_text} ms  {tr('mmode.label_hr')} {hr_text}"
        if self.millimeter_length is None:
            px_text = format_measurement("caliper.pixel", self.pixel_length, "px")
            return f"{display_label}: {px_text} px"
        if self.label in PERCENT_LABELS:
            pct_text = format_measurement("caliper.stenosis_pct", self.millimeter_length, "%")
            return f"{display_label}: {pct_text}%"
        if self.label in AREA_LABELS:
            area_text = format_measurement("caliper.area", self.millimeter_length, "cm²")
            return f"{display_label}: {area_text} cm²"
        measurement_id = measurement_for_caliper(self.label)
        return (
            f"{display_label}: "
            f"{format_length_mm(self.millimeter_length, length_unit, submillimeter=self.submillimeter, measurement_id=measurement_id)}"
        )


def format_length_mm(
    millimeters: float,
    unit: str,
    *,
    submillimeter: bool = False,
    measurement_id: str | None = None,
) -> str:
    """D-12 defaults; vessel calipers keep one extra decimal in either unit."""
    target_unit = "cm" if unit == "cm" else "mm"
    scaled = millimeters / 10.0 if target_unit == "cm" else millimeters
    resolved_id = "caliper.length_submm" if submillimeter else (measurement_id or "caliper.length")
    return f"{format_measurement(resolved_id, scaled, target_unit)} {target_unit}"


def format_velocity_cm_s(velocity_cm_s: float) -> str:
    """Format a Doppler velocity, switching to m/s for high velocities.

    Scanners report low spectral velocities in cm/s and high jets in m/s;
    100 cm/s is the conventional switch-over point.
    """
    text, unit = format_velocity_measurement("doppler.vmax", velocity_cm_s, None)
    return f"{text} {unit}"


def inline_caliper_text(measurement: LinearMeasurement, *, length_unit: str = "mm") -> str:
    # The on-frame caliper label shows the clinical name, not the storage code
    # (e.g. «TH-R-TH» reads as «ЩЖ П длина»), matching the results overlay —
    # issue 558 follow-up: the same terms as the buttons and the report.
    i18n_key = _LABEL_I18N_KEY.get(measurement.label)
    display_label = tr(i18n_key) if i18n_key else measurement.label
    if measurement.doppler:
        parts = measurement.doppler_value_parts()
        if parts:
            return f"{display_label} {' '.join(parts)}"
    if measurement.time_ms is not None:
        hr = 60000.0 / measurement.time_ms if measurement.time_ms > 0 else 0.0
        dt_text = format_measurement("doppler.time", measurement.time_ms, "ms")
        hr_text = format_measurement("hr", hr, "bpm")
        return f"{display_label} {dt_text} ms  {tr('mmode.label_hr')} {hr_text}"
    if measurement.millimeter_length is None:
        px_text = format_measurement("caliper.pixel", measurement.pixel_length, "px")
        return f"{display_label} {px_text} px"
    if measurement.label in AREA_LABELS:
        return f"{display_label} {format_measurement('caliper.area', measurement.millimeter_length, 'cm²')} cm²"
    measurement_id = measurement_for_caliper(measurement.label)
    return (
        f"{display_label} "
        f"{format_length_mm(measurement.millimeter_length, length_unit, submillimeter=measurement.submillimeter, measurement_id=measurement_id)}"
    )


def pixel_to_mm_length(
    pixel_length: float,
    angle_degrees: float,
    pixel_spacing: tuple[float, float],
) -> float:
    """Convert a pixel length along a line angle into millimeters."""

    row_spacing, column_spacing = pixel_spacing
    angle_radians = radians(angle_degrees)
    x_pixels = pixel_length * cos(angle_radians)
    y_pixels = pixel_length * sin(angle_radians)
    return sqrt((x_pixels * column_spacing) ** 2 + (y_pixels * row_spacing) ** 2)
