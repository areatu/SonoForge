"""Label application for the viewer's label picker.

Seam of the ViewerWidget decomposition: once the picker offers a name
for a target (a traced planimeter polygon, a stored caliper, a
committed Doppler trace) this module performs the rename wherever the
single source of the name lives — the contour model, the linear
measurement store keyed by ``(label, frame)``, or the Doppler overlay's
last trace.  The identity helper for contours is
:func:`_contour_picker_reference`.

These are free functions over the viewer: the picker keeps its own
state on the widget (``label_picker_owner``), every step calls back
into the viewer, so ``patch.object(viewer, ...)`` seams keep
intercepting.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from echo_personal_tool.domain.calculations.planimeter import GENERIC_AREA_CHAMBER
from echo_personal_tool.domain.models import Contour


def _contour_picker_reference(contour: Contour) -> str:
    """Identity of a contour for the label picker (item 10 of the 2026-11-06 list).

    A stored ``measurement_id`` is the stable name; older documents have none,
    and then the clip/frame/chamber triple identifies the polygon well enough
    for the picker that was just opened for it.
    """
    if contour.measurement_id:
        return f"id:{contour.measurement_id}"
    return ":".join(
        (
            "legacy",
            contour.sop_instance_uid or "",
            str(contour.frame_index if contour.frame_index is not None else ""),
            contour.chamber.upper(),
            contour.view.upper(),
            contour.phase.upper(),
        )
    )


def apply_contour_label(v: Any, reference: object, label: str) -> bool:
    """Rename the traced polygon the picker was opened for (item 10)."""
    if not label:
        return False
    target = str(reference or "")
    for index, contour in enumerate(v.contour_state.stored):
        if _contour_picker_reference(contour) != target:
            continue
        if label in {"3D MR VCA", "3D AR VCA"} and contour.chamber.upper() != GENERIC_AREA_CHAMBER:
            return False
        if contour.measurement_label == label:
            return True
        renamed = replace(contour, measurement_label=label, revision=contour.revision + 1)
        v.contour_state.stored[index] = renamed
        v._render_contours_for_current_frame()
        v._refresh_frame_overlays()
        if not v._syncing_state:
            v.contours_changed.emit(v.contours())
        return True
    return False


def apply_picked_label(v: Any, option: object, target: tuple[str, Any] | None = None) -> None:
    if target is None:
        target = v.label_picker_owner.take_target()
    if target is None:
        return
    target_kind, target_ref = target
    target_label = str(getattr(option, "target_label", "") or "")
    option_kind = str(getattr(option, "kind", "") or "")
    if not target_label:
        return

    if target_kind == "contour":
        # Item 10: the name of a traced polygon lives in the contour, so it
        # reaches the overlay, the report, the JSON and the DICOM annotation
        # through the one path a contour already travels.
        apply_contour_label(v, target_ref, target_label)
        return

    if target_kind == "caliper" and isinstance(target_ref, tuple):
        measurement = v._stored_linear_measurements.get(target_ref)
        if measurement is None:
            return
        del v._stored_linear_measurements[target_ref]
        if option_kind == "caliper" and measurement.doppler:
            mm_length = measurement.millimeter_length
            if mm_length is None and measurement.start is not None and measurement.end is not None:
                mm_length = v._calculate_mm_length(
                    measurement.start,
                    measurement.end,
                    label=target_label,
                )
                recompute_fn = getattr(v, "_linear_measurement_from_endpoints", None)
                if mm_length is None and callable(recompute_fn):
                    recomputed = recompute_fn(
                        measurement.start,
                        measurement.end,
                        target_label,
                        spatial_only=True,
                    )
                    mm_length = recomputed.millimeter_length
            updated = replace(
                measurement,
                label=target_label,
                millimeter_length=mm_length,
                doppler=False,
                time_ms=None,
                velocity_cm_s=None,
            )
        else:
            updated = replace(measurement, label=target_label)
        new_key = v._linear_measurement_key(updated)
        v._stored_linear_measurements[new_key] = updated
        if v._selected_caliper_key == target_ref:
            v._selected_caliper_key = new_key

        if measurement.doppler and v.doppler.overlay.axis_mapping().has_roi_calibration:
            mapping = v.doppler.overlay.axis_mapping()
            if option_kind == "peak":
                v_start = mapping.velocity_cm_s_from_y(measurement.start[1])
                v_end = mapping.velocity_cm_s_from_y(measurement.end[1])
                if abs(v_end) >= abs(v_start):
                    peak_t = mapping.time_ms_from_x(measurement.end[0])
                    peak_v = v_end
                else:
                    peak_t = mapping.time_ms_from_x(measurement.start[0])
                    peak_v = v_start
                v.doppler.overlay.record_labeled_peak(
                    target_label,
                    peak_t,
                    peak_v,
                    mode=measurement.doppler_mode or v.doppler.resolved_mode(),
                )
            elif option_kind == "interval":
                t0 = mapping.time_ms_from_x(measurement.start[0])
                t1 = mapping.time_ms_from_x(measurement.end[0])
                v.doppler.overlay.record_labeled_interval(target_label, t0, t1)

        v._measurement_label.setText(updated.display_text(length_unit=v._length_display_unit))
        v._emit_stored_linear_measurements()
        v._render_persistent_linear_calipers()
        v._refresh_frame_overlays()
        return

    if target_kind == "trace":
        from echo_personal_tool.domain.doppler_catalog import flow_site_from_peak_label

        trace_label = target_label
        if option_kind == "peak":
            site = flow_site_from_peak_label(target_label)
            if site is not None:
                trace_label = f"{site} VTI"
        if v.doppler.overlay.relabel_last_trace(trace_label, measurement_id=str(target_ref or "")):
            metrics = v.doppler.last_committed_metrics()
            if metrics is not None:
                v._measurement_label.setText(
                    v.doppler.trace_summary(metrics, v.doppler.overlay.last_committed_trace_label())
                )
