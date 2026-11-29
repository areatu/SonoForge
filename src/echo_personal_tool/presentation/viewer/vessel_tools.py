"""Vessel (Doppler) measurement tool flows for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: the vessel-mode measurements run
entirely against the Doppler service facade — the PSV caliper arming,
the auto-trace envelope with its weak-signal retry, the preset change
re-trace, the up-to-3-cycle averaging with its cycle-selection hint and
the accept/clear round-trip that emits :class:`VesselMeasurement`.  The
flows live here (:class:`VesselToolsController`); the envelope extractor
retry is a pure helper (:func:`auto_trace_envelope`).

The controller owns no state: ``_vessel_site_label``, the current
direction/preset and the sensitivity overlay stay on the widget, every
step is a call back into the viewer or its ``doppler`` facade.  The
sensitivity overlay is a top-level ``Qt.Tool`` window, so positioning
clamps it to the host's screen — the fullscreen presenter must not push
it to a second display.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr, tr_plural
from echo_personal_tool.keyboard_shortcuts import shortcut_label

# ── envelope extraction (pure) ───────────────────────────────────────


def auto_trace_envelope(
    frame: Any,
    roi: Any,
    baseline_y_px: Any,
    *,
    preset: str,
    direction: str | None,
    retry_low: bool = False,
) -> tuple[Any, str] | None:
    """Extract the Doppler envelope, optionally retrying with ``"low"``.

    Returns ``(envelope, used_preset)`` or ``None`` when no envelope was
    found.  The historical retry only fires when the initial preset is
    not already ``"low"`` — the weak AK/MK signals need the lower
    sensitivity preset once, never twice.
    """
    from echo_personal_tool.domain.services.doppler_envelope import (
        extract_doppler_envelope,
    )

    envelope = extract_doppler_envelope(
        frame,
        roi,
        baseline_y_px,
        preset=preset,
        force_direction=direction,
    )
    used_preset = preset
    if retry_low and not envelope and preset != "low":
        envelope = extract_doppler_envelope(
            frame,
            roi,
            baseline_y_px,
            preset="low",
            force_direction=direction,
        )
        used_preset = "low"
    if not envelope:
        return None
    return envelope, used_preset


# ── controller ───────────────────────────────────────────────────────


class VesselToolsController:
    """Drives the vessel measurement flows against the viewer."""

    def __init__(self, viewer: Any) -> None:
        self._viewer = viewer

    # ── mode / availability ──────────────────────────────────────────

    def set_measurement_mode(self, enabled: bool) -> None:
        """Explicit spatial override: Samsung acquisition tags remain untouched."""
        v = self._viewer
        enabled = bool(enabled)
        if enabled == v._vessel_measurement_mode:
            return
        v.cancel_active_tool()
        v._vessel_measurement_mode = enabled
        v.doppler.sync_manual_calibration_hint()

    def spatial_calibration_ready(self) -> bool:
        v = self._viewer
        if not v._vessel_measurement_mode or v._effective_pixel_spacing()[1]:
            return True
        prompt = tr("viewer.vessel_spatial_calibration_required")
        v._measurement_label.setText(prompt)
        v.set_hint(prompt)
        return False

    def is_available(self) -> bool:
        v = self._viewer
        if v._current_frame is None:
            return False
        if not v.doppler.is_velocity_calibrated():
            return False
        state = v.doppler.get_calibration_state()
        if state is None or state.baseline_y_px is None:
            return False
        return True

    # ── tool entries ─────────────────────────────────────────────────

    def start_psv(self, site_label: str = "") -> bool:
        v = self._viewer
        if not v.is_vessel_available():
            return False
        v.cancel_active_tool()
        v._vessel_site_label = site_label
        v.doppler.overlay.set_vessel_mode()
        v._measurement_label.setText(tr("viewer.vessel_psv_prompt"))
        v._measurement_label.show()
        return True

    def start_auto_trace(self, preset: str = "normal", direction: str | None = None) -> bool:
        """Run the auto-trace envelope over the current Doppler frame.

        When *direction* is ``"up"`` or ``"down"`` the envelope is forced
        to the corresponding side of the baseline; ``None`` picks the
        side with the strongest signal automatically.  If the initial
        preset yields no envelope, retries with the ``"low"`` preset to
        handle weak AK/MK signals.
        """
        v = self._viewer
        if not v.is_vessel_available():
            return False
        if v._current_frame is None:
            return False
        state = v.doppler.get_calibration_state()
        if state is None or state.roi is None or state.baseline_y_px is None:
            return False
        v.cancel_active_tool()
        found = auto_trace_envelope(
            v._current_frame,
            state.roi,
            state.baseline_y_px,
            preset=preset,
            direction=direction,
            retry_low=True,
        )
        if found is None:
            v._measurement_label.setText(tr("viewer.vessel_auto_trace_failed"))
            v._measurement_label.show()
            return False
        envelope, used_preset = found
        cycles = v.doppler.cardiac_cycles(envelope)
        result = v.doppler.overlay.apply_auto_trace(envelope, cycles=cycles)
        if result is None:
            v._measurement_label.setText(tr("viewer.vessel_auto_trace_failed"))
            v._measurement_label.show()
            return False
        psv, edv = result
        v._measurement_label.setText(tr("viewer.vessel_auto_trace_done", psv=psv, edv=edv))
        v._measurement_label.show()
        v._vessel_direction = direction
        v._vessel_current_preset = used_preset
        v._vessel_sensitivity.set_preset(used_preset)
        v._show_vessel_sensitivity_overlay()
        return True

    # ── sensitivity overlay ──────────────────────────────────────────

    def show_sensitivity_overlay(self) -> None:
        v = self._viewer
        v._vessel_sensitivity.show()
        self.position_sensitivity_overlay()

    def position_sensitivity_overlay(self) -> None:
        # A top-level Qt.Tool overlay takes global coordinates; clamp it to the
        # screen of the host so fullscreen presenter mode cannot push it to the
        # second display.
        v = self._viewer
        geo = v._graphics.geometry()
        vw = v._vessel_sensitivity.width()
        vh = v._vessel_sensitivity.height()
        x = geo.x() + geo.width() - vw - 5 + 235
        y = geo.y() + (geo.height() - vh) // 2 + 310
        screen = v._graphics.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = max(avail.x(), min(x, avail.x() + avail.width() - vw))
            y = max(avail.y(), min(y, avail.y() + avail.height() - vh))
        v._vessel_sensitivity.move(x, y)

    # ── preset re-trace ──────────────────────────────────────────────

    def on_preset_changed(self, preset: str) -> None:
        v = self._viewer
        if not v.is_vessel_available():
            return
        if v._current_frame is None:
            return
        state = v.doppler.get_calibration_state()
        if state is None or state.roi is None or state.baseline_y_px is None:
            return
        v._vessel_current_preset = preset
        found = auto_trace_envelope(
            v._current_frame,
            state.roi,
            state.baseline_y_px,
            preset=preset,
            direction=v._vessel_direction,
        )
        if found is None:
            return
        envelope, _used_preset = found
        cycles = v.doppler.cardiac_cycles(envelope)
        result = v.doppler.overlay.apply_auto_trace(envelope, cycles=cycles)
        if result is None:
            return
        psv, edv = result
        v._measurement_label.setText(tr("viewer.vessel_auto_trace_done", psv=psv, edv=edv))

    # ── cycle averaging ──────────────────────────────────────────────

    def average_cycles(self) -> bool:
        """Average PSV/EDV over up to 3 ECG cycles."""
        v = self._viewer
        if not v.is_vessel_available():
            return False
        if v._current_frame is None:
            return False
        envelope = v.doppler.extract_envelope()
        if not envelope or len(envelope) < 2:
            v._measurement_label.setText(tr("viewer.vessel_auto_trace_failed"))
            v._measurement_label.show()
            return False
        cycles = v.doppler.cardiac_cycles(envelope)
        result = v.doppler.overlay.apply_averaged_vessel(envelope, cycles=cycles)
        if result is None:
            v._measurement_label.setText(tr("viewer.vessel_average_failed"))
            v._measurement_label.show()
            return False
        psv, edv = result
        count = v.doppler.overlay.vessel_averaged_cycles()
        v._measurement_label.setText(tr_plural("viewer.vessel_average_done", count, psv=psv, edv=edv))
        v._measurement_label.show()
        if v.doppler.overlay.vessel_cycle_selection_active():
            v._update_vessel_cycle_selection_label()
        return True

    def update_cycle_selection_label(self) -> None:
        v = self._viewer
        candidate = v.doppler.overlay.vessel_cycle_candidate()
        index = v.doppler.overlay.vessel_cycle_index()
        count = v.doppler.overlay.vessel_cycle_count()
        if candidate is None:
            return
        v._measurement_label.setText(
            tr(
                "viewer.vessel_cycle_candidate",
                value=candidate,
                index=index + 1,
                count=count,
                left_key=shortcut_label("vessel_previous_cycle"),
                right_key=shortcut_label("vessel_next_cycle"),
                accept_key=shortcut_label("finish_tool"),
                cancel_key=shortcut_label("cancel_tool"),
            )
        )
        v._measurement_label.show()

    def restore_average_label(self) -> None:
        v = self._viewer
        values = v.doppler.overlay.get_vessel_values()
        if values is None:
            v._measurement_label.hide()
            return
        psv, edv = values
        count = v.doppler.overlay.vessel_averaged_cycles()
        v._measurement_label.setText(tr_plural("viewer.vessel_average_done", count, psv=psv, edv=edv))
        v._measurement_label.show()

    # ── accept / clear ───────────────────────────────────────────────

    def accept_measurement(self) -> bool:
        v = self._viewer
        if not v.is_vessel_available():
            return False
        metrics = v.doppler.overlay.get_vessel_metrics()
        if metrics is None:
            return False
        values = v.doppler.overlay.get_vessel_values()
        if values is None:
            return False
        psv, edv = values
        instance_uid = v.current_instance_uid()
        if instance_uid is None:
            return False
        from echo_personal_tool.domain.models.vessel_measurement import VesselMeasurement

        measurement = VesselMeasurement(
            psv_cm_s=psv,
            edv_cm_s=edv,
            ri=metrics.ri,
            sd=metrics.sd,
            mv_approx=metrics.mv_approx,
            sop_instance_uid=instance_uid,
            frame_index=v._current_frame_index() or 0,
            cycle_source=v.doppler.overlay.vessel_cycle_source() or "manual",
            averaged_cycles=v.doppler.overlay.vessel_averaged_cycles(),
            label=v._vessel_site_label,
        )
        v.vessel_accept_requested.emit(measurement)
        v.doppler.overlay.clear_vessel()
        v._measurement_label.hide()
        return True

    def clear_measurement(self) -> bool:
        v = self._viewer
        had = bool(v.doppler.overlay.vessel_status() != "none")
        v.doppler.overlay.clear_vessel()
        v._vessel_site_label = ""
        v._measurement_label.hide()
        v._vessel_sensitivity.hide()
        v._vessel_direction = None
        return had
