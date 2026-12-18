"""Resolve calculator inputs from a study, with provenance (Э11).

Precedence for every input: a value typed by the user wins, then the study
(measurements, DICOM header, automatic estimate).  An input nothing provides
stays *missing* — no typical values are ever substituted.

The resolver is a pure function over plain values, so it is tested without
Qt or a running controller; :class:`CalculatorInputStore` mirrors the active
manual values per study.  Study-mode values are persisted as explicit,
allowlisted primary inputs by QH-1d; standalone values remain session-only.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from echo_personal_tool.domain.calculations.body_surface import bsa_du_bois_m2
from echo_personal_tool.domain.calculations.right_atrial_pressure import rap_from_ivc_pair
from echo_personal_tool.domain.calculators.engine import evaluate
from echo_personal_tool.domain.calculators.models import (
    SOURCE_DERIVED,
    SOURCE_ESTIMATE,
    SOURCE_MANUAL,
    SOURCE_MEASURED,
    SOURCE_MISSING,
    SOURCE_PATIENT,
    CalculationsSnapshot,
    InputValue,
)
from echo_personal_tool.domain.calculators.registry import all_input_ids, input_spec
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.domain.models.measurements import DopplerResults
from echo_personal_tool.domain.services.doppler_repeats import mean_of_last

#: Caliper labels that measure the LVOT diameter (menu: ``LVOTd``).
LVOT_DIAMETER_LABELS = frozenset({"lvotd", "lvot d", "lvot"})
#: Caliper labels of the PISA radius on a colour-flow frame (Э11б/в).
PISA_RADIUS_LABELS: dict[str, frozenset[str]] = {
    "pisa_r_tr": frozenset({"pisa tr"}),
    "pisa_r_mr": frozenset({"pisa mr", "pisa r mr", "pisa_mr"}),
    "pisa_r_ar": frozenset({"pisa ar", "pisa r ar", "pisa_ar"}),
    "pisa_r_ms": frozenset({"pisa ms", "pisa r ms", "pisa_ms"}),
}
#: Other caliper inputs (Э11в), mean of the newest measurements in cm.
#: ``RVOTd`` is the diameter at the RVOT PW sample site (menu: valves group);
#: the RV-size caliper ``RVOT`` is a different level and is not used.
#: ``LVEDD``/``LVESD`` come from the 2D LV calipers and the M-mode Teichholz.
CALIPER_INPUT_LABELS: dict[str, frozenset[str]] = {
    **PISA_RADIUS_LABELS,
    "rvot_d": frozenset({"rvotd", "rvot d", "rvot_d"}),
    "lvedd": frozenset({"lvedd", "lvidd", "lv_edd"}),
    "lvesd": frozenset({"lvesd", "lvids", "lv_esd"}),
}
VC_INPUT_LABELS: dict[str, frozenset[str]] = {
    "tr_vc_mm": frozenset({"tr vc"}),
    "pr_vc_mm": frozenset({"pr vc"}),
    "mr_vc_mm": frozenset({"mr vc"}),
    "ar_vc_mm": frozenset({"ar vc"}),
    "ar_jet_area_ratio_pct": frozenset({"ar jet %s"}),
    "ar_jet_diameter_ratio_pct": frozenset({"ar jet %d"}),
}
#: Spectral inputs read from the study-wide Doppler results:
#: input id → (flow site, field, divisor to the input unit).
_DOPPLER_INPUTS: dict[str, tuple[str, str, float]] = {
    "lvot_vti": ("LVOT", "vti", 1.0),
    "av_vti": ("AV", "vti", 1.0),
    "lvot_vmax": ("LVOT", "vmax", 1.0),
    "av_vmax": ("AV", "vmax", 100.0),
    "av_mean_gradient": ("AV", "pgmean", 1.0),
    "mr_vti": ("MR", "vti", 1.0),
    "mr_vmax": ("MR", "vmax", 100.0),
    "ar_vti": ("AR", "vti", 1.0),
    "ar_vmax": ("AR", "vmax", 100.0),
    "mv_vmax": ("MV", "vmax", 100.0),
    "tr_vti": ("TR", "vti", 1.0),
    "tr_vmax": ("TR", "vmax", 100.0),
    "rvot_vti": ("RVOT", "vti", 1.0),
}
#: Direct scalar Doppler fields (not per-flow-site): input id → field name.
_DOPPLER_SCALAR_INPUTS: dict[str, str] = {
    "e_over_e_prime": "e_over_e_prime",
    "e_prime_sept": "e_prime_sept_cm_s",
    "e_prime_lat": "e_prime_lat_cm_s",
}
#: Doppler time intervals: input id → ``DopplerResults`` field (ms).
_INTERVAL_INPUTS: dict[str, str] = {
    "pr_pht": "pr_pht_ms",
    "mv_pht": "mv_pht_ms",
    "rvot_at": "rvot_at_ms",
    "mr_dpdt_dt": "mr_dpdt_ms",
    "tr_dpdt_dt": "tr_dpdt_ms",
}


@dataclass(frozen=True)
class HeartRateCandidate:
    bpm: float
    source: str  # SOURCE_DICOM | SOURCE_ESTIMATE
    detail: str = ""


def caliper_mean_cm(measurements: Iterable[LinearMeasurement], labels: frozenset[str]) -> tuple[float | None, int]:
    """Mean of the most recent calibrated calipers with one of *labels* (D-23 window), in cm, and their count."""
    values = [
        item.millimeter_length / 10.0
        for item in measurements
        if not item.doppler
        and item.millimeter_length is not None
        and item.millimeter_length > 0
        and item.label.casefold().strip() in labels
    ]
    return mean_of_last(values), len(values)


def caliper_mean_mm(measurements: Iterable[LinearMeasurement], labels: frozenset[str]) -> tuple[float | None, int]:
    """Mean of the newest calibrated calipers with one of *labels*, in mm."""
    values = [
        item.millimeter_length
        for item in measurements
        if not item.doppler
        and item.millimeter_length is not None
        and item.millimeter_length > 0
        and item.label.casefold().strip() in labels
    ]
    return mean_of_last(values), len(values)


def _pr_jet_ratio(measurements: Iterable[LinearMeasurement]) -> tuple[float | None, int]:
    """Only combine unambiguous calibrated widths on the very same frame."""
    pairs: dict[tuple[str, int], dict[str, list[float]]] = {}
    for item in measurements:
        label = item.label.casefold().strip()
        if label not in {"pr jet width", "pr annulus width"}:
            continue
        value = item.millimeter_length
        if (
            item.doppler
            or not item.sop_instance_uid
            or item.frame_index is None
            or value is None
            or not 0 < value < float("inf")
        ):
            continue
        frame = pairs.setdefault((item.sop_instance_uid, item.frame_index), {})
        frame.setdefault(label, []).append(value)
    ratios = []
    for frame in pairs.values():
        jet = frame.get("pr jet width", [])
        annulus = frame.get("pr annulus width", [])
        if len(jet) == len(annulus) == 1 and jet[0] <= annulus[0]:
            ratios.append(100 * jet[0] / annulus[0])
    return mean_of_last(ratios), len(ratios)


def lvot_diameter_cm(measurements: Iterable[LinearMeasurement]) -> tuple[float | None, int]:
    """Mean of the most recent LVOTd calipers (D-23 window), in cm, and their count."""
    return caliper_mean_cm(measurements, LVOT_DIAMETER_LABELS)


def _doppler_input(input_id: str, doppler: DopplerResults | None) -> InputValue:
    site, field_name, divisor = _DOPPLER_INPUTS[input_id]
    flow = doppler.flow(site) if doppler is not None else None
    if flow is None:
        if input_id == "tr_vmax" and doppler is not None and doppler.tr_vmax_cm_s is not None:
            # Legacy records keep TR Vmax only in the generic field.
            return _measured(input_id, abs(doppler.tr_vmax_cm_s) / divisor, source=SOURCE_MEASURED)
        return InputValue(input_id, None)
    if field_name == "pgmean":
        return _measured(input_id, flow.pgmean_mmhg, source=SOURCE_MEASURED, repeats=flow.vti_repeats)
    if field_name == "vti":
        value = abs(flow.vti_cm) if flow.vti_cm is not None else None
        return _measured(input_id, value, source=SOURCE_MEASURED, repeats=flow.vti_repeats)
    value = abs(flow.vmax_cm_s) / divisor if flow.vmax_cm_s is not None else None
    return _measured(
        input_id,
        value,
        source=SOURCE_MEASURED,
        repeats=flow.vmax_repeats,
        detail="trace" if flow.vmax_repeats == 0 else "",
    )


def _measured(input_id: str, value: float | None, *, source: str, repeats: int = 0, detail: str = "") -> InputValue:
    if value is None or value <= 0:
        return InputValue(input_id, None)
    return InputValue(input_id, float(value), source=source, repeats=repeats, detail=detail)


def _apply_manual(auto: InputValue, manual: Mapping[str, float]) -> InputValue:
    value = manual.get(auto.id)
    if value is None:
        return auto
    return InputValue(
        auto.id,
        float(value),
        source=SOURCE_MANUAL,
        auto_value=auto.value,
        auto_source=auto.source if auto.value is not None else SOURCE_MISSING,
    )


def _bsa(height: InputValue, weight: InputValue) -> InputValue:
    if height.value is None or weight.value is None:
        return InputValue("bsa", None)
    bsa = bsa_du_bois_m2(height.value, weight.value)
    if bsa is None:
        return InputValue("bsa", None)
    return InputValue("bsa", bsa, source=SOURCE_DERIVED, detail="Du Bois")


def _ivc_pair_mm(measurements: Iterable[LinearMeasurement]) -> tuple[float | None, float | None]:
    """Newest M-mode IVC diameters (expiration, inspiration) in mm.

    Tuple order is insertion order — the last entry of each label wins; the
    Doppler-zone calipers and uncalibrated lengths are not IVC diameters.
    """
    exp = insp = None
    for item in measurements:
        if item.doppler or item.millimeter_length is None:
            continue
        key = item.label.strip().upper()
        if key == "IVC-EXP":
            exp = item.millimeter_length
        elif key == "IVC-INSP":
            insp = item.millimeter_length
    return exp, insp


def resolve_study_inputs(
    *,
    doppler: DopplerResults | None,
    indexed: object | None = None,
    linear_measurements: Iterable[LinearMeasurement] = (),
    height_cm: float | None = None,
    weight_kg: float | None = None,
    height_source: str = "",
    weight_source: str = "",
    heart_rate: HeartRateCandidate | None = None,
    age_years: float | None = None,
    manual: Mapping[str, float] | None = None,
) -> dict[str, InputValue]:
    """Inputs for every calculator from study-wide measurements."""
    manual = manual or {}
    measurements = tuple(linear_measurements)
    diameter, diameter_n = lvot_diameter_cm(measurements)
    auto: dict[str, InputValue] = {
        "lvot_d": _measured("lvot_d", diameter, source=SOURCE_MEASURED, repeats=diameter_n),
    }
    for input_id in _DOPPLER_INPUTS:
        auto[input_id] = _doppler_input(input_id, doppler)
    for input_id, field_name in _DOPPLER_SCALAR_INPUTS.items():
        value = getattr(doppler, field_name, None) if doppler is not None else None
        auto[input_id] = _measured(input_id, value, source=SOURCE_MEASURED)
    for input_id, field_name in _INTERVAL_INPUTS.items():
        interval = getattr(doppler, field_name, None) if doppler is not None else None
        auto[input_id] = _measured(input_id, abs(interval) if interval is not None else None, source=SOURCE_MEASURED)
    for input_id, labels in CALIPER_INPUT_LABELS.items():
        mean_cm, count = caliper_mean_cm(measurements, labels)
        auto[input_id] = _measured(input_id, mean_cm, source=SOURCE_MEASURED, repeats=count)
    for input_id, labels in VC_INPUT_LABELS.items():
        mean_mm, count = caliper_mean_mm(measurements, labels)
        auto[input_id] = _measured(input_id, mean_mm, source=SOURCE_MEASURED, repeats=count)
    ratio, count = _pr_jet_ratio(measurements)
    auto["pr_jet_ratio_pct"] = _measured("pr_jet_ratio_pct", ratio, source=SOURCE_MEASURED, repeats=count)
    # LAVi from indexed volumes: prefer biplane Simpson, fall back to 4C.
    lav_i = None
    if indexed is not None:
        lav_i = getattr(indexed, "lav_bi_index_ml_m2", None) or getattr(indexed, "lav_4c_index_ml_m2", None)
    auto["lav_index"] = _measured("lav_index", lav_i, source=SOURCE_MEASURED)
    # Age comes from patient demographics (manual override wins below).
    auto["age_years"] = _measured("age_years", age_years, source=SOURCE_PATIENT)
    for input_id in all_input_ids():
        spec = input_spec(input_id)
        if spec is not None and spec.manual_only:
            auto[input_id] = InputValue(input_id, None)
    # RAP from the M-mode IVC pair: the physician's manual value still wins
    # (_apply_manual below), but the guideline estimate fills the gap (item 3).
    exp_mm, insp_mm = _ivc_pair_mm(measurements)
    rap = None
    if exp_mm is not None and insp_mm is not None:
        _, rap = rap_from_ivc_pair(exp_mm, insp_mm)
    auto["rap"] = _measured("rap", float(rap) if rap is not None else None, source=SOURCE_DERIVED, detail="IVC")
    auto.update(
        {
            "hr": (
                _measured("hr", heart_rate.bpm, source=heart_rate.source, detail=heart_rate.detail)
                if heart_rate is not None
                else InputValue("hr", None)
            ),
            "height": _measured("height", height_cm, source=SOURCE_PATIENT, detail=height_source),
            "weight": _measured("weight", weight_kg, source=SOURCE_PATIENT, detail=weight_source),
        }
    )
    resolved = {input_id: _apply_manual(value, manual) for input_id, value in auto.items()}
    resolved["bsa"] = _apply_manual(_bsa(resolved["height"], resolved["weight"]), manual)
    return resolved


def resolve_standalone_inputs(manual: Mapping[str, float]) -> dict[str, InputValue]:
    """Standalone mode: numbers typed from the scanner screen, nothing else."""
    resolved: dict[str, InputValue] = {}
    for input_id in all_input_ids():
        if input_id == "bsa":
            continue
        value = manual.get(input_id)
        resolved[input_id] = (
            InputValue(input_id, float(value), source=SOURCE_MANUAL)
            if value is not None
            else InputValue(input_id, None)
        )
    resolved["bsa"] = _apply_manual(_bsa(resolved["height"], resolved["weight"]), manual)
    return resolved


def evaluate_standalone(manual: Mapping[str, float]) -> CalculationsSnapshot:
    return evaluate(resolve_standalone_inputs(manual), standalone=True)


def sanitize_manual_value(input_id: str, value: float | None) -> float | None:
    """Validate a typed value against the editor bounds; ``None`` clears it."""
    if value is None:
        return None
    spec = input_spec(input_id)
    if spec is None:
        raise KeyError(input_id)
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{input_id}=non_finite_or_non_numeric")
    low, high = spec.editor_range
    if not (low <= value <= high):
        raise ValueError(f"{input_id}={value} outside {low}..{high}")
    return float(value)


@dataclass
class CalculatorInputStore:
    """Manual calculator values per study, plus the latest cine HR estimate."""

    _manual: dict[str, dict[str, float]] = field(default_factory=dict)
    _hr_estimate: dict[str, HeartRateCandidate] = field(default_factory=dict)

    def manual(self, study_uid: str | None) -> dict[str, float]:
        return dict(self._manual.get(study_uid or "", {}))

    def set_manual(self, study_uid: str | None, input_id: str, value: float | None) -> bool:
        """Set or clear one value; returns whether anything changed."""
        key = study_uid or ""
        value = sanitize_manual_value(input_id, value)
        current = self._manual.get(key, {})
        if value is None:
            if input_id not in current:
                return False
            updated = {k: v for k, v in current.items() if k != input_id}
        else:
            if current.get(input_id) == value:
                return False
            updated = {**current, input_id: value}
        if updated:
            self._manual[key] = updated
        else:
            self._manual.pop(key, None)
        return True

    def restore_manual(self, study_uid: str | None, values: Mapping[str, float]) -> None:
        """Replace one study's trusted disk-backed overrides before calculation.

        The codec has already enforced the disk allowlist and bounds.  Applying
        the editor validation again protects the in-memory boundary too, and a
        legacy record without the field clears stale values instead of carrying
        them into the newly restored study.
        """
        key = study_uid or ""
        restored = {
            input_id: validated
            for input_id, value in values.items()
            if (validated := sanitize_manual_value(input_id, value)) is not None
        }
        if restored:
            self._manual[key] = restored
        else:
            self._manual.pop(key, None)

    def hr_estimate(self, study_uid: str | None) -> HeartRateCandidate | None:
        return self._hr_estimate.get(study_uid or "")

    def set_hr_estimate(self, study_uid: str | None, bpm: float, method: str) -> None:
        if bpm > 0:
            self._hr_estimate[study_uid or ""] = HeartRateCandidate(float(bpm), SOURCE_ESTIMATE, method)

    def clear_study(self, study_uid: str | None) -> None:
        self._manual.pop(study_uid or "", None)
        self._hr_estimate.pop(study_uid or "", None)

    def clear(self) -> None:
        """Forget session-only state when the whole open-study set changes."""
        self._manual.clear()
        self._hr_estimate.clear()
