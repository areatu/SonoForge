"""Temporal fusion state, neighbor delivery and publication gates (seam 140)."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from echo_personal_tool.application.controller import temporal_fusion_outcomes as seam
from echo_personal_tool.domain.models import Contour, TemporalFusionConfig


def test_clear_revokes_ticket_and_releases_intermediate_state(monkeypatch):
    jobs = Mock()
    monkeypatch.setattr(seam, "fusion_jobs_of", lambda c: jobs)
    c = SimpleNamespace()
    seam.clear_fusion_state(c)
    jobs.invalidate.assert_called_once_with()
    assert c._fusion_in_progress is False
    assert c._fusion_config is c._fusion_result is c._fusion_instance_path is None
    assert c._fusion_anchor_frame == -1
    assert c._fusion_masks == c._fusion_contours == {}
    assert c._fusion_processed == set()
    assert c._fusion_window == []


def test_start_anchors_state_before_queuing_neighbors(monkeypatch):
    config = TemporalFusionConfig(window=1)
    mask = np.ones((8, 8), dtype=np.uint8)
    center = object()
    ticket = object()
    begin = Mock(return_value=ticket)
    monkeypatch.setattr(seam, "begin_fusion_run", begin)
    c = SimpleNamespace(
        _resolve_temporal_fusion_config=lambda: config,
        _current_instance=SimpleNamespace(number_of_frames=5),
        status_message=Mock(),
        _queue_neighbor_segment=Mock(),
    )
    seam.maybe_start_temporal_fusion(
        c,
        phase="ED",
        view="A4C",
        chamber="LV",
        instance_path=None,
        frame_index=2,
        original_shape=(8, 8),
        mask=mask,
        center_contour=center,
    )
    assert c._fusion_in_progress is True
    assert c._fusion_masks[2] is mask
    assert c._fusion_contours[2] is center
    assert c._fusion_processed == {2}
    assert c._fusion_window == [1, 2, 3]
    begin.assert_called_once_with(c, anchor_frame=2, window=(1, 2, 3), original_shape=(8, 8))
    assert c._queue_neighbor_segment.call_count == 2
    c._queue_neighbor_segment.assert_any_call(1, "ED", "A4C", "LV", None, ticket)
    c._queue_neighbor_segment.assert_any_call(3, "ED", "A4C", "LV", None, ticket)


def test_stale_neighbor_cannot_touch_current_run(monkeypatch):
    monkeypatch.setattr(seam, "fusion_jobs_of", lambda c: SimpleNamespace(owns=lambda ticket: False))
    c = SimpleNamespace(_fusion_masks={"new-run": "retained"}, _on_neighbor_segment_failed=Mock())
    seam.on_neighbor_segment_finished(
        c,
        object(),
        phase="ED",
        view="A4C",
        chamber="LV",
        instance_path=None,
        neighbor_idx=1,
        original_shape=(8, 8),
        ticket=object(),
    )
    assert c._fusion_masks == {"new-run": "retained"}
    c._on_neighbor_segment_failed.assert_not_called()


def test_invalid_neighbor_marks_failure_without_publication(monkeypatch):
    monkeypatch.setattr(seam, "fusion_jobs_of", lambda c: SimpleNamespace(owns=lambda ticket: True))
    c = SimpleNamespace(_on_neighbor_segment_failed=Mock())
    ticket = object()
    seam.on_neighbor_segment_finished(
        c,
        object(),
        phase="ED",
        view="A4C",
        chamber="LV",
        instance_path=None,
        neighbor_idx=1,
        original_shape=(8, 8),
        ticket=ticket,
    )
    c._on_neighbor_segment_failed.assert_called_once_with(1, ticket=ticket)


@pytest.mark.parametrize("chamber", ["LV", "LA"])
def test_neighbor_records_geometry_and_tries_completion(monkeypatch, chamber):
    from echo_personal_tool.domain.services import la_segmentation_service

    monkeypatch.setattr(seam, "fusion_jobs_of", lambda c: SimpleNamespace(owns=lambda ticket: True))
    geometry = ([(0, 0), (1, 2), (2, 0)], ((0, 0), (2, 0)), (1, 2))
    monkeypatch.setattr(la_segmentation_service, "la_mask_to_contour", lambda *args, **kwargs: geometry)
    monkeypatch.setattr(seam, "exclude_papillary_concavities", lambda points, *args, **kwargs: points)
    mask = np.ones((16, 16), dtype=np.uint8)
    c = SimpleNamespace(
        _current_instance=SimpleNamespace(sop_instance_uid="clip"),
        _open_arc_from_cleaned_mask=lambda *args, **kwargs: geometry,
        _fusion_masks={},
        _fusion_contours={},
        _fusion_processed=set(),
        _fusion_window=[0, 1, 2],
        status_message=Mock(),
        _try_complete_temporal_fusion=Mock(),
    )
    ticket = object()
    seam.on_neighbor_segment_finished(
        c,
        mask,
        phase="ED",
        view="A4C",
        chamber=chamber,
        instance_path=None,
        neighbor_idx=1,
        original_shape=(16, 16),
        ticket=ticket,
    )
    assert c._fusion_masks[1] is mask
    assert c._fusion_contours[1].chamber == chamber
    assert c._fusion_contours[1].sop_instance_uid == "clip"
    assert c._fusion_processed == {1}
    c._try_complete_temporal_fusion.assert_called_once_with(ticket)


@pytest.mark.parametrize(("processed", "valid", "completes"), [(2, 2, False), (3, 3, True), (5, 1, True)])
def test_completion_threshold_precedes_single_use_ticket_gate(monkeypatch, processed, valid, completes):
    finish = Mock(return_value=False)
    monkeypatch.setattr(seam, "finish_fusion_run", finish)
    c = SimpleNamespace(
        _fusion_in_progress=True,
        _fusion_window=list(range(5)),
        _fusion_processed=set(range(processed)),
        _fusion_masks=dict.fromkeys(range(valid)),
        _fusion_config=TemporalFusionConfig(),
        _clear_fusion_state=Mock(),
    )
    ticket = object()
    seam.try_complete_temporal_fusion(c, ticket)
    assert finish.call_count == int(completes)
    assert c._clear_fusion_state.call_count == int(completes)
    assert c._fusion_in_progress is (not completes)


def test_completed_run_publishes_fused_contour_and_releases_masks(monkeypatch):
    center = Contour(phase="ED", view="A4C", chamber="LV", points=[(0, 0), (1, 2), (2, 0)])
    other = Contour(phase="ES", view="A4C", chamber="LV", points=center.points)
    fused = Contour(phase="ED", view="A4C", chamber="LV", points=center.points, source="ai")
    result = SimpleNamespace(frames_used=1, frames_requested=1)
    finalize = Mock(return_value=(result, fused))
    monkeypatch.setattr(seam, "finish_fusion_run", lambda *args: True)
    monkeypatch.setattr(seam, "finalize_fused_contour", finalize)
    c = SimpleNamespace(
        _fusion_in_progress=True,
        _fusion_window=[2],
        _fusion_processed={2},
        _fusion_masks={2: np.ones((8, 8))},
        _fusion_contours={2: center},
        _fusion_anchor_frame=2,
        _fusion_phase="ED",
        _fusion_config=TemporalFusionConfig(),
        _fusion_original_shape=(8, 8),
        _fusion_chamber="LV",
        _current_frame_pixels=None,
        _current_instance=None,
        _state_manager=SimpleNamespace(snapshot=SimpleNamespace(contours=[center, other])),
        on_contours_changed=Mock(),
        status_message=Mock(),
    )
    seam.try_complete_temporal_fusion(c, object())
    assert c._fusion_result is result
    c.on_contours_changed.assert_called_once_with([other, fused])
    assert c._fusion_masks == c._fusion_contours == {}
    assert c._fusion_processed == set()
    assert finalize.call_args.kwargs["refine_pixels"] is None
