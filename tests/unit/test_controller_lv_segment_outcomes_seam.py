"""Worker-free LV segmentation and acceptance outcomes (seam 138)."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from echo_personal_tool.application.controller import lv_segment_outcomes as seam
from echo_personal_tool.domain.models import Contour


def contour(**changes):
    return Contour(phase="ED", view="A4C", chamber="LV", points=[(0, 0), (1, 1), (2, 0)], **changes)


def test_accept_only_matching_pending_ai_contours_and_revoke_fusion(monkeypatch):
    pending = contour(source="ai", review_pending=True)
    other = replace(pending, chamber="LA", phase="ES")
    manual = contour(source="manual")
    confirm = Mock()
    monkeypatch.setattr(seam.training_archive_runtime, "confirm_archive", confirm)
    c = SimpleNamespace(
        _state_manager=SimpleNamespace(snapshot=SimpleNamespace(contours=[pending, other, manual])),
        _clear_fusion_state=Mock(),
        on_contours_changed=Mock(),
        status_message=Mock(),
    )
    assert seam.accept_ai_contour_review(c, "a4c", "ed") is True
    updated = c.on_contours_changed.call_args.args[0]
    assert updated == [replace(pending, review_pending=False), other, manual]
    assert pending.review_pending is True
    c._clear_fusion_state.assert_called_once_with()
    confirm.assert_called_once_with(c)
    assert seam.accept_ai_contour_review(c, "a2c", "ed") is False
    assert confirm.call_count == 1


@pytest.mark.parametrize(
    ("changes", "matches"),
    [
        ({}, True),
        ({"review_pending": True}, False),
        ({"frame_index": 4}, False),
        ({"frame_index": 3}, True),
        ({"chamber": "LA"}, False),
        ({"view": "A2C"}, False),
        ({"phase": "ES"}, False),
    ],
)
def test_gold_contour_requires_accepted_matching_context(changes, matches):
    assert seam.gold_contour_matches(replace(contour(), **changes), chamber="LV", phase="ED", frame_index=3) is matches


@pytest.mark.parametrize("mask", [object(), np.zeros((8, 8), dtype=np.uint8)])
def test_invalid_or_small_mask_does_not_publish(mask):
    c = SimpleNamespace(
        _auto_segment_context_matches=lambda *args: True,
        status_message=Mock(),
        on_contours_changed=Mock(),
    )
    seam.on_auto_segment_finished(c, "ED", "A4C", "LV", None, 0, (8, 8), mask)
    assert c._segment_in_progress is False
    c.on_contours_changed.assert_not_called()


def test_stale_completion_and_failure_do_not_publish_status():
    c = SimpleNamespace(_auto_segment_context_matches=lambda *args: False, status_message=Mock())
    seam.on_auto_segment_finished(c, "ED", "A4C", "LV", None, 0, (8, 8), object())
    seam.on_auto_segment_failed(c, None, 0, "static-code")
    assert c._segment_in_progress is False
    c.status_message.emit.assert_not_called()


def test_open_arc_adapter_keeps_roi_geometry_contract(monkeypatch):
    mask = np.ones((8, 8), dtype=np.uint8)
    extract = Mock(return_value=([(1, 2)], ((0, 0), (2, 0)), (1, 2)))
    monkeypatch.setattr(seam, "roi_open_arc_from_cleaned_mask", extract)
    assert seam.open_arc_from_cleaned_mask(None, mask, original_shape=(16, 16), view="A2C") == extract.return_value
    extract.assert_called_once_with(mask, original_shape=(16, 16), view="A2C")
