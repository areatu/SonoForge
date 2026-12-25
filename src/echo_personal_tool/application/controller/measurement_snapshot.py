"""Building the measurement snapshot (extracted from AppController).

Recomputes every clinical metric from study-wide measurements:
LVEF (Simpson Biplane with study-wide LV contours), Teichholz, chamber
volumes, linear/LVM/RWT, RV FAC, planimetry, Doppler indices, diastology,
indexed values (one BSA for the whole study) and per-family record
statuses.  Spacing resolution and the metric calculators stay on the
controller; this module only orchestrates them.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import Any

from echo_personal_tool.application.contour_calibration import (
    contour_spacing_resolver,
    express_contours_on_grid,
)
from echo_personal_tool.application.localization import get_language
from echo_personal_tool.application.study_measurement_session import (
    StudyMeasurementData,
    report_measurement_sources,
)
from echo_personal_tool.domain.calculations.body_surface import (
    compute_indexed_measurements,
    resolve_bsa_basis,
)
from echo_personal_tool.domain.calculations.chamber_simpson import calculate_chamber
from echo_personal_tool.domain.calculations.doppler_metrics import compute
from echo_personal_tool.domain.calculations.la_area_length import (
    from_measurements as la_from_measurements,
)
from echo_personal_tool.domain.calculations.lvef_simpson import calculate
from echo_personal_tool.domain.calculations.lvm import (
    from_linear_measurements as lvm_from_linear,
)
from echo_personal_tool.domain.calculations.rv_fac import from_rv_contours
from echo_personal_tool.domain.calculations.rwt import (
    from_linear_measurements as rwt_from_linear,
)
from echo_personal_tool.domain.calculations.teichholz import from_linear_measurements
from echo_personal_tool.domain.models import (
    Contour,
    DopplerMeasurementDTO,
    LinearMeasurement,
    VesselMeasurement,
)
from echo_personal_tool.domain.models.measurements import MeasurementSnapshot
from echo_personal_tool.domain.models.report_repeat import ReportRepeat
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.domain.services.diastology_workflow import diastology_for_snapshot
from echo_personal_tool.domain.services.planimeter_formatter import planimeter_results_from_contours


def build_measurement_snapshot(
    w: Any,
    *,
    contours: tuple[Contour, ...],
    linear_measurements: tuple[LinearMeasurement, ...],
    doppler_dto: DopplerMeasurementDTO | None,
    display_doppler_dto: DopplerMeasurementDTO | None = None,
    state: ViewerState,
    session: StudyMeasurementData,
    vessel_measurements: tuple[VesselMeasurement, ...] = (),
    report_choices: Mapping[str, str] | None = None,
    doppler_scoped: bool = False,
) -> MeasurementSnapshot:
    doppler = compute(doppler_dto) if doppler_dto is not None else None
    display_doppler = compute(display_doppler_dto) if display_doppler_dto is not None else None
    # ``doppler`` stays study-wide: the calculators combine clips by design
    # (a continuity equation needs the LVOT diameter of one clip and the VTI
    # of another).  What the *image* may show is a different question — a
    # scoped snapshot answers it with ``display_doppler`` only.
    image_doppler = display_doppler if doppler_scoped else doppler
    pixel_spacing, spacing_calibrated = w._resolve_pixel_spacing(
        state,
        session.manual_pixel_spacing,
    )

    spacing_for_contour = contour_spacing_resolver(
        state, session, w._instance_metadata, w.measurement_persistence.sources
    )
    contours = express_contours_on_grid(contours, pixel_spacing, spacing_for_contour)
    repeats: tuple[ReportRepeat, ...] = ()
    if report_choices is not None:
        session, repeats = report_measurement_sources(
            dataclasses.replace(session, contours=contours), report_choices, pixel_spacing, spacing_calibrated
        )
        contours, linear_measurements, vessel_measurements = (
            session.contours,
            session.linear_measurements,
            session.vessel_measurements,
        )
    lvef = calculate(contours, pixel_spacing)
    if report_choices is None and lvef is not None and lvef.method != "simpson_biplan":
        # Simpson Biplane combines LV 4C (one file) with LV 2C (another file).
        # Contours from the whole study let BP volumes appear on the overlay even
        # when the current instance holds only a single view.
        lv_study_contours = tuple(c for c in session.contours if c.chamber.upper() == "LV")
        study_lvef = calculate(
            express_contours_on_grid(lv_study_contours, pixel_spacing, spacing_for_contour), pixel_spacing
        )
        if study_lvef is not None and study_lvef.method == "simpson_biplan":
            lvef = dataclasses.replace(
                lvef,
                edv_bi_ml=study_lvef.edv_bi_ml,
                esv_bi_ml=study_lvef.esv_bi_ml,
            )
    # Millimetres on a caliper are evidence even when the 2D spacing is ambiguous.
    linear_ok = spacing_calibrated or any(m.millimeter_length is not None for m in linear_measurements)
    teichholz = from_linear_measurements(linear_measurements, spacing_calibrated=linear_ok)
    la_simpson = calculate_chamber(contours, "LA", pixel_spacing)
    ra_simpson = calculate_chamber(contours, "RA", pixel_spacing)
    rv_simpson = calculate_chamber(contours, "RV", pixel_spacing)
    la_volume = la_from_measurements(contours, linear_measurements, pixel_spacing if spacing_calibrated else None)
    lvm_g = lvm_from_linear(linear_measurements, spacing_calibrated=linear_ok)
    rwt = rwt_from_linear(linear_measurements)
    rv_fac_percent = from_rv_contours(contours, pixel_spacing) if spacing_calibrated else None
    planimeter = planimeter_results_from_contours(
        contours,
        pixel_spacing,
        spacing_calibrated=spacing_calibrated,
    )
    base_snapshot = MeasurementSnapshot(
        doppler=doppler,
        lvef=lvef,
        teichholz=teichholz,
        la_volume=la_volume,
        la_simpson=la_simpson,
        ra_simpson=ra_simpson,
        rv_simpson=rv_simpson,
        lvm_g=lvm_g,
        rwt=rwt,
        rv_fac_percent=rv_fac_percent,
        linear_measurements=linear_measurements,
        spacing_calibrated=spacing_calibrated,
        unreviewed_contours=sum(1 for c in contours if c.review_pending),
        height_cm=session.height_cm,
        weight_kg=session.weight_kg,
        planimeter=planimeter,
        vessel_measurements=vessel_measurements,
    )
    # One BSA for the whole study: a typed value wins over Du Bois for the
    # indexed panel exactly as for every calculator output, report and PDF.
    manual_bsa = w._calculator_inputs.manual(w._resolve_study_uid(state.instance)).get("bsa")
    bsa_basis = resolve_bsa_basis(
        height_cm=session.height_cm,
        weight_kg=session.weight_kg,
        manual_bsa_m2=manual_bsa,
    )
    indexed = compute_indexed_measurements(
        base_snapshot,
        height_cm=session.height_cm,
        weight_kg=session.weight_kg,
        manual_bsa_m2=manual_bsa,
    )
    bsa_record_status = w._bsa_record_status(session, bsa_basis)
    # per-family freshness (Simpson/Doppler/derived)
    simpson_current = w._current_simpson_basis(session, pixel_spacing, lvef)
    simpson_record_status = w._simpson_record_status(session, simpson_current)
    doppler_current = w._current_doppler_basis(session)
    doppler_record_status = w._doppler_record_status(session, doppler_current)
    # Turnkey diastology (plan А.10): fields + criteria + honest gaps even
    # when the grade itself is insufficient (no LAVi, few criteria).
    diastology, diastology_grade = diastology_for_snapshot(
        image_doppler, indexed=indexed, la_simpson=la_simpson, language=get_language()
    )
    calculations = w._compute_calculations(doppler, session, state, indexed=indexed)
    derived_record_status = w._derived_record_status(session, calculations)
    return MeasurementSnapshot(
        doppler=doppler,
        display_doppler=display_doppler,
        doppler_scoped=doppler_scoped,
        report_repeats=repeats,
        lvef=lvef,
        teichholz=teichholz,
        la_volume=la_volume,
        la_simpson=la_simpson,
        ra_simpson=ra_simpson,
        rv_simpson=rv_simpson,
        lvm_g=lvm_g,
        rwt=rwt,
        rv_fac_percent=rv_fac_percent,
        diastology_grade=diastology_grade,
        diastology=diastology,
        linear_measurements=linear_measurements,
        spacing_calibrated=spacing_calibrated,
        unreviewed_contours=sum(1 for c in contours if c.review_pending),
        height_cm=session.height_cm,
        weight_kg=session.weight_kg,
        indexed=indexed,
        planimeter=planimeter,
        vessel_measurements=vessel_measurements,
        strain=session.strain,
        stress_echo=session.stress_echo,
        calculations=calculations,
        bsa_record_status=bsa_record_status,
        simpson_record_status=simpson_record_status,
        doppler_record_status=doppler_record_status,
        derived_record_status=derived_record_status,
    )
