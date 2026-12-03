"""Unit tests for segmentation ROI resolution (seam 125).

``application.controller.segment_roi`` resolves the B-mode ROI for
ONNX (DICOM tags for DICOM, the frozen cine ROI for cine files),
probes the cine ROI once per instance from the first emitted frame,
and reads the temporal-fusion config and auto-refine switch from the
model manifest.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.application.controller import segment_roi
from echo_personal_tool.application.controller.segment_roi import (
    auto_segment_context_matches,
    cache_cine_segment_roi,
    frozen_cine_segment_roi,
    maybe_cache_cine_roi_from_frame,
    open_arc_from_cleaned_mask,
    resolve_segment_roi_bounds,
    resolve_temporal_fusion_config,
    should_auto_refine_after_segment,
)
from echo_personal_tool.application.study_measurement_session import StudyMeasurementSessionStore

pytestmark = pytest.mark.gui

_ROI = (10.0, 20.0, 110.0, 120.0)


class _FakeController:
    """The collaborator surface the segment-ROI seam touches."""

    def __init__(self, *, media_format: str = "mp4") -> None:
        self.instance = SimpleNamespace(
            sop_instance_uid="1.2.3.4.5",
            media_format=media_format,
            path=Path("clip.mp4"),
        )
        self._current_instance = self.instance
        self._measurement_session = StudyMeasurementSessionStore()
        self._cine_roi_probe_key: tuple[str, str | None] | None = None
        self._loaded_frame_index: int | None = 0
        self._state_manager = SimpleNamespace(
            snapshot=SimpleNamespace(current_frame_index=0),
        )

    def _resolve_study_uid(self, instance=None) -> str:
        return "study-1"

    def _frozen_cine_segment_roi(self):
        return frozen_cine_segment_roi(self)

    def _cache_cine_segment_roi(self, roi_xyxy):
        return cache_cine_segment_roi(self, roi_xyxy)


def test_the_frozen_cine_roi_roundtrips() -> None:
    controller = _FakeController()

    cache_cine_segment_roi(controller, _ROI)

    assert frozen_cine_segment_roi(controller) == _ROI


def test_dicom_never_uses_the_frozen_cine_roi() -> None:
    controller = _FakeController(media_format="dicom")

    cache_cine_segment_roi(controller, _ROI)

    assert frozen_cine_segment_roi(controller) is None


def test_the_cine_roi_is_probed_once_per_instance(monkeypatch) -> None:
    controller = _FakeController()
    probes: list[object] = []

    def fake_probe(frame):
        probes.append(frame)
        return _ROI

    monkeypatch.setattr(segment_roi, "resolve_cine_segment_roi_xyxy", fake_probe)
    frame = np.zeros((8, 8), dtype=np.uint8)

    maybe_cache_cine_roi_from_frame(controller, frame, 0)
    maybe_cache_cine_roi_from_frame(controller, frame, 1)

    assert len(probes) == 1
    assert frozen_cine_segment_roi(controller) == _ROI


def test_a_frozen_roi_skips_the_probe(monkeypatch) -> None:
    controller = _FakeController()
    cache_cine_segment_roi(controller, _ROI)
    monkeypatch.setattr(
        segment_roi,
        "resolve_cine_segment_roi_xyxy",
        lambda frame: (_ for _ in ()).throw(AssertionError("must not probe")),
    )

    maybe_cache_cine_roi_from_frame(controller, np.zeros((8, 8), dtype=np.uint8), 0)

    assert frozen_cine_segment_roi(controller) == _ROI


def test_cine_bounds_use_the_frozen_roi_or_the_full_frame() -> None:
    controller = _FakeController()
    frame = np.zeros((8, 8), dtype=np.uint8)

    assert resolve_segment_roi_bounds(controller, frame, None, media_format="mp4") is None

    cache_cine_segment_roi(controller, _ROI)
    assert resolve_segment_roi_bounds(controller, frame, None, media_format="mp4") == _ROI


def test_dicom_bounds_delegate_to_the_tag_resolver(monkeypatch) -> None:
    controller = _FakeController(media_format="dicom")
    seen: dict[str, object] = {}

    def fake_resolve(frame, *, media_format, panel_layout):
        seen["media_format"] = media_format
        seen["panel_layout"] = panel_layout
        return _ROI

    monkeypatch.setattr(segment_roi, "resolve_segment_roi_xyxy", fake_resolve)

    assert resolve_segment_roi_bounds(controller, np.zeros((8, 8), dtype=np.uint8), None) == _ROI
    assert seen == {"media_format": "dicom", "panel_layout": None}


def test_the_open_arc_delegates_with_32_nodes(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def fake_open_arc(mask, *, original_shape, num_nodes, view_hint):
        seen.update(original_shape=original_shape, num_nodes=num_nodes, view_hint=view_hint)
        return ([(0.0, 0.0)], ((0.0, 0.0), (1.0, 1.0)), (0.5, 0.5))

    monkeypatch.setattr(segment_roi, "open_arc_from_cavity_mask", fake_open_arc)

    result = open_arc_from_cleaned_mask(np.zeros((8, 8), dtype=np.uint8), original_shape=(8, 8), view="A4C")

    assert seen == {"original_shape": (8, 8), "num_nodes": 32, "view_hint": "A4C"}
    assert result[2] == (0.5, 0.5)


def test_the_segment_context_matches_only_the_displayed_frame() -> None:
    controller = _FakeController()

    assert auto_segment_context_matches(controller, Path("clip.mp4"), 0) is True
    assert auto_segment_context_matches(controller, Path("other.mp4"), 0) is False
    assert auto_segment_context_matches(controller, Path("clip.mp4"), 7) is False


def test_without_a_manifest_there_is_no_refine_and_no_fusion(monkeypatch) -> None:
    controller = _FakeController()
    monkeypatch.setattr(segment_roi, "_load_manifest", lambda models_dir: None)

    assert should_auto_refine_after_segment(controller) is False
    assert resolve_temporal_fusion_config(controller) is None


def test_the_manifest_switches_are_honoured(monkeypatch) -> None:
    controller = _FakeController()
    manifest = {
        "inference": {"auto_refine_after_segment": True},
        "temporal_fusion": {"enabled": True, "window": 3},
    }
    monkeypatch.setattr(segment_roi, "_load_manifest", lambda models_dir: manifest)

    assert should_auto_refine_after_segment(controller) is True
    config = resolve_temporal_fusion_config(controller)
    assert config is not None
    assert config.window == 3
