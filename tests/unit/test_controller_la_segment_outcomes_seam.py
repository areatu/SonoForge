"""LA availability, invalid outcomes and single-use assist delivery (seam 139)."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from echo_personal_tool.application.controller import la_segment_outcomes as seam
from echo_personal_tool.domain.services import la_segmentation_service
from echo_personal_tool.infrastructure import onnx_engine


def test_capability_denial_precedes_manifest_access(monkeypatch):
    monkeypatch.setattr(
        seam, "services_of", lambda c: SimpleNamespace(capabilities=SimpleNamespace(ai_segmentation=False))
    )
    load = Mock()
    monkeypatch.setattr(onnx_engine, "_load_manifest", load)
    assert seam.la_segmenter_available(object()) is False
    load.assert_not_called()


@pytest.mark.parametrize("exists", [False, True])
def test_la_model_availability_uses_bound_model_directory(monkeypatch, tmp_path, exists):
    path = tmp_path / "la.onnx"
    if exists:
        path.touch()
    monkeypatch.setattr(
        seam,
        "services_of",
        lambda c: SimpleNamespace(
            capabilities=SimpleNamespace(ai_segmentation=True), paths=SimpleNamespace(models_dir=tmp_path)
        ),
    )
    load = Mock(return_value={"la_inference": {}})
    resolve = Mock(return_value=path)
    monkeypatch.setattr(onnx_engine, "_load_manifest", load)
    monkeypatch.setattr(onnx_engine, "_resolve_model_path", resolve)
    assert seam.la_segmenter_available(object()) is exists
    load.assert_called_once_with(tmp_path)
    resolve.assert_called_once_with(tmp_path, load.return_value, manifest_section="la_inference")


@pytest.mark.parametrize("mask", [object(), np.zeros((8, 8), dtype=np.uint8)])
def test_invalid_la_mask_does_not_publish_contours(mask):
    c = SimpleNamespace(
        _auto_segment_context_matches=lambda *args: True, status_message=Mock(), on_contours_changed=Mock()
    )
    seam.on_la_auto_segment_finished(c, "ES", "A4C", "LA", None, 0, (8, 8), mask)
    assert c._segment_in_progress is False
    c.on_contours_changed.assert_not_called()


@pytest.mark.parametrize("legacy_payload", [False, True])
def test_assist_admits_single_use_ticket_before_building_contour(monkeypatch, legacy_payload):
    mask = np.ones((8, 8), dtype=np.uint8)
    result = SimpleNamespace(points=[(1, 2)])
    build = Mock(return_value=result)
    finish = Mock(side_effect=[True, False])
    monkeypatch.setattr(seam, "finish_assist_request", finish)
    monkeypatch.setattr(la_segmentation_service, "build_la_assist_contour", build)
    c = SimpleNamespace(la_assist_contour_ready=Mock())
    ticket = object()
    kwargs = dict(ticket=ticket, user_septal=(0, 0), user_lateral=(2, 0), user_apex=(1, 2), frame_index=3)
    payload = {"mask": mask} if legacy_payload else mask
    seam.on_la_assist_finished(c, payload, **kwargs)
    seam.on_la_assist_finished(c, payload, **kwargs)
    assert build.call_count == 1
    assert build.call_args.args[0] is mask
    c.la_assist_contour_ready.emit.assert_called_once_with(result)
    finish.assert_called_with(c, ticket)


def test_assist_fallback_keeps_geometric_contour(monkeypatch):
    monkeypatch.setattr(seam, "finish_assist_request", lambda *args: True)
    monkeypatch.setattr(la_segmentation_service, "build_la_assist_contour", lambda *args, **kwargs: None)
    c = SimpleNamespace(la_assist_contour_ready=Mock())
    seam.on_la_assist_finished(
        c, object(), ticket=object(), user_septal=(0, 0), user_lateral=(2, 0), user_apex=(1, 2), frame_index=0
    )
    c.la_assist_contour_ready.emit.assert_not_called()
