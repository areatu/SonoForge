"""Unit tests for building the on-image overlay snapshot (seam 96).

``application.controller.overlay_snapshot.compute_overlay_snapshot``
recomputes the results of the clip/frame on screen: it filters contours
and linear/vessel measurements to the current instance, picks the
Doppler DTO of *this* clip and frame (the clip-wide record only for a
single-frame clip) and delegates the metric math to the
measurement-snapshot builder.  Instanceless states produce no snapshot.

A measurement made on another clip — or on another frame of this clip —
is never part of the image's own results (2026-12-25).
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from echo_personal_tool.application.controller.overlay_snapshot import compute_overlay_snapshot
from echo_personal_tool.application.study_measurement_session import (
    StudyMeasurementData,
    StudyMeasurementSessionStore,
)
from echo_personal_tool.domain.models import DopplerMeasurementDTO, DopplerPeakMarker
from echo_personal_tool.domain.services.mbs_lite_service import fit_contour_from_landmarks

pytestmark = pytest.mark.gui


def _instance(sop="1.2.3.4.5", frames=4):
    return SimpleNamespace(
        sop_instance_uid=sop,
        number_of_frames=frames,
        study_uid="study-1",
    )


class _FakeController:
    """The collaborator surface ``compute_overlay_snapshot`` touches."""

    def __init__(self):
        self.instance = _instance()
        self._measurement_session = StudyMeasurementSessionStore()
        self.builder_calls: list[dict] = []
        self.builder_result = object()

    def _resolve_study_uid(self, instance=None):
        return "study-1"

    def _build_measurement_snapshot(self, **kwargs):
        self.builder_calls.append(kwargs)
        return self.builder_result


def _state(controller):
    return SimpleNamespace(instance=controller.instance, current_frame_index=0)


def _contour(view="A4C", phase="ED", sop="1.2.3.4.5"):
    contour = fit_contour_from_landmarks(
        septal=(10.0, 40.0), lateral=(50.0, 40.0), apex=(30.0, 10.0), phase=phase, view=view
    )
    return replace(contour, sop_instance_uid=sop)


def _linear(label, sop, mm):
    from echo_personal_tool.domain.models import LinearMeasurement

    return LinearMeasurement(label=label, pixel_length=100.0, millimeter_length=mm, sop_instance_uid=sop)


def _doppler(velocity=250.0) -> DopplerMeasurementDTO:
    return DopplerMeasurementDTO(
        peaks=(DopplerPeakMarker(label="Vmax", time_ms=150.0, velocity_cm_s=velocity),),
        intervals=(),
        traces=(),
    )


def test_an_instanceless_state_has_no_snapshot() -> None:
    controller = _FakeController()
    controller.instance = None
    assert compute_overlay_snapshot(controller, _state(controller)) is None


def test_the_snapshot_filters_measurements_to_the_current_instance() -> None:
    controller = _FakeController()
    controller._measurement_session.restore(
        "study-1",
        StudyMeasurementData(
            contours=(_contour(), _contour(sop="foreign-clip")),
            linear_measurements=(
                _linear("LVEDD", "1.2.3.4.5", 50.0),
                _linear("LVESD", "foreign-clip", 40.0),
            ),
        ),
    )
    session = controller._measurement_session.get("study-1")

    result = compute_overlay_snapshot(controller, _state(controller))

    assert result is controller.builder_result
    call = controller.builder_calls[-1]
    assert [c.sop_instance_uid for c in call["contours"]] == ["1.2.3.4.5"]
    assert [m.label for m in call["linear_measurements"]] == ["LVEDD"]
    assert call["session"] is session


def test_the_doppler_of_another_frame_is_not_displayed() -> None:
    """A multi-frame clip shows the frame on screen, not its other frames."""
    controller = _FakeController()
    controller._measurement_session.restore(
        "study-1",
        StudyMeasurementData(doppler_by_instance=(("1.2.3.4.5", _doppler()),)),
    )

    compute_overlay_snapshot(controller, _state(controller))

    call = controller.builder_calls[-1]
    assert call["display_doppler_dto"] is None


def test_the_doppler_of_another_clip_is_not_displayed() -> None:
    """The cardiac clip's markers never reach the thyroid frame."""
    controller = _FakeController()
    controller._measurement_session.restore(
        "study-1",
        StudyMeasurementData(
            doppler_by_instance=(("cardiac-clip", _doppler()),),
            doppler_by_instance_frame=(("cardiac-clip", 0, _doppler()),),
        ),
    )

    compute_overlay_snapshot(controller, _state(controller))

    call = controller.builder_calls[-1]
    assert call["display_doppler_dto"] is None
    # The study-wide DTO still goes to the builder: the calculators combine
    # clips by design — it is the image that may not show them.
    assert call["doppler_dto"] is not None
    assert call["doppler_scoped"] is True


def test_the_doppler_of_this_frame_is_displayed() -> None:
    controller = _FakeController()
    controller._measurement_session.restore(
        "study-1",
        StudyMeasurementData(
            doppler_by_instance_frame=(("1.2.3.4.5", 0, _doppler(200.0)),),
        ),
    )

    compute_overlay_snapshot(controller, _state(controller))

    call = controller.builder_calls[-1]
    assert call["display_doppler_dto"] == _doppler(200.0)


def test_the_doppler_of_a_sibling_frame_is_not_displayed() -> None:
    controller = _FakeController()
    controller._measurement_session.restore(
        "study-1",
        StudyMeasurementData(
            doppler_by_instance_frame=(("1.2.3.4.5", 3, _doppler(200.0)),),
        ),
    )

    compute_overlay_snapshot(controller, _state(controller))

    assert controller.builder_calls[-1]["display_doppler_dto"] is None


def test_a_single_frame_instance_falls_back_to_the_instance_wide_dto() -> None:
    controller = _FakeController()
    controller.instance = _instance(frames=1)
    controller._measurement_session.restore(
        "study-1",
        StudyMeasurementData(doppler_by_instance=(("1.2.3.4.5", _doppler(180.0)),)),
    )

    compute_overlay_snapshot(controller, _state(controller))

    call = controller.builder_calls[-1]
    assert call["display_doppler_dto"] == _doppler(180.0)


def test_a_session_without_doppler_produces_no_display_payload() -> None:
    controller = _FakeController()

    compute_overlay_snapshot(controller, _state(controller))

    call = controller.builder_calls[-1]
    assert call["display_doppler_dto"] is None


# ── volumes from three dimensions ──────────────────────────────────

_HERE = "1.2.3.4.5"


def _overlay_volumes(*measurements) -> list[tuple[str, float]]:
    from echo_personal_tool.domain.models.measurements import MeasurementSnapshot

    controller = _FakeController()
    controller.builder_result = MeasurementSnapshot()
    controller._measurement_session.restore("study-1", StudyMeasurementData(linear_measurements=measurements))
    snapshot = compute_overlay_snapshot(controller, _state(controller))
    assert snapshot is not None
    return [(volume.measurement_id, round(volume.volume_ml, 1)) for volume in snapshot.derived_volumes]


def test_the_bladder_volume_reaches_the_overlay_with_the_third_dimension() -> None:
    dimensions = (_linear("BL-L", _HERE, 100.0), _linear("BL-W", _HERE, 80.0), _linear("BL-D", _HERE, 60.0))
    assert _overlay_volumes(*dimensions[:2]) == []
    assert _overlay_volumes(*dimensions) == [("bladder.volume", 251.0)]


def test_dimensions_from_several_clips_give_the_volume_on_each_of_them() -> None:
    dimensions = (
        _linear("ORGAN-VOL-1", "clip-2", 100.0),
        _linear("ORGAN-VOL-2", "clip-2", 50.0),
        _linear("ORGAN-VOL-3", _HERE, 40.0),
    )
    assert _overlay_volumes(*dimensions) == [("organ.volume", 104.6)]


def test_a_clip_without_the_calipers_does_not_show_the_volume() -> None:
    assert (
        _overlay_volumes(
            _linear("LVEDD", _HERE, 50.0),
            _linear("BL-L", "clip-2", 100.0),
            _linear("BL-W", "clip-2", 80.0),
            _linear("BL-D", "clip-2", 60.0),
        )
        == []
    )


def test_the_calipers_of_the_shown_clip_win_over_a_repeat_on_another_one() -> None:
    assert _overlay_volumes(
        _linear("BL-L", _HERE, 100.0),
        _linear("BL-W", _HERE, 80.0),
        _linear("BL-D", _HERE, 60.0),
        _linear("BL-D", "clip-2", 30.0),
    ) == [("bladder.volume", 251.0)]


def test_an_uncalibrated_dimension_gives_no_overlay_volume() -> None:
    assert (
        _overlay_volumes(_linear("BL-L", _HERE, 100.0), _linear("BL-W", _HERE, None), _linear("BL-D", _HERE, 60.0))
        == []
    )
