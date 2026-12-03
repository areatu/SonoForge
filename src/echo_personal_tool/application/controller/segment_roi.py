"""Segmentation ROI resolution (extracted from AppController).

B-mode ROI for ONNX: DICOM tags for DICOM, the frozen cine ROI (or
``None`` for the full frame) for cine files.  The cine ROI is probed
once per instance from the first emitted frame — the tick detector
costs 14–38 ms at 720p and must not sit in the playback tick.  The
temporal-fusion config and the auto-refine switch come from the model
manifest.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

from echo_personal_tool.application.composition import services_of
from echo_personal_tool.domain.models import TemporalFusionConfig
from echo_personal_tool.domain.services.segment_roi import (
    resolve_cine_segment_roi_xyxy,
    resolve_segment_roi_xyxy,
)
from echo_personal_tool.domain.services.segmentation_service import open_arc_from_cavity_mask
from echo_personal_tool.infrastructure.dicom_frame_panels import try_parse_from_path
from echo_personal_tool.infrastructure.onnx_engine import _default_models_dir, _load_manifest

logger = logging.getLogger(__name__)


def frozen_cine_segment_roi(w: Any) -> tuple[float, float, float, float] | None:
    instance = w._current_instance
    if instance is None or instance.media_format == "dicom":
        return None
    roi: tuple[float, float, float, float] | None = w._measurement_session.get_cine_segment_roi(
        w._resolve_study_uid(),
        instance.sop_instance_uid,
    )
    return roi


def cache_cine_segment_roi(
    w: Any,
    roi_xyxy: tuple[float, float, float, float] | None,
) -> None:
    instance = w._current_instance
    if instance is None or instance.media_format == "dicom" or roi_xyxy is None:
        return
    w._measurement_session.set_cine_segment_roi(
        w._resolve_study_uid(),
        instance.sop_instance_uid,
        roi_xyxy,
    )


def maybe_cache_cine_roi_from_frame(
    w: Any,
    frame: np.ndarray,
    frame_index: int,
) -> None:
    """Detect the cine time-scale ROI once per instance, from the first emitted frame.

    ``resolve_cine_segment_roi_xyxy()`` converts the frame to grayscale and runs the
    tick detector: 14.4-14.9 ms per 720p frame (23.3 ms on noisy RGB, 38.1 ms on
    uint16), so it must not sit in the playback tick.

    - DICOM never uses the result: ``_frozen_cine_segment_roi()`` and
      ``_cache_cine_segment_roi()`` both refuse ``media_format == "dicom"`` (DICOM
      resolves the ROI from tags in ``_resolve_segment_roi_bounds()``), so the old
      ``is not None`` guard never tripped and detection ran on every frame only to be
      thrown away.
    - For cine files whose frame yields no ROI the guard never tripped either, so
      detection was retried every frame; the probe key makes it once per instance.
    """
    instance = w._current_instance
    if instance is None or instance.media_format == "dicom":
        return
    probe_key = (str(instance.path), instance.sop_instance_uid)
    if w._cine_roi_probe_key == probe_key:
        return
    w._cine_roi_probe_key = probe_key
    if w._frozen_cine_segment_roi() is not None:
        return
    roi = resolve_cine_segment_roi_xyxy(frame)
    logger.debug("cine segment ROI from frame %d: %s", frame_index, roi)
    w._cache_cine_segment_roi(roi)


def resolve_segment_roi_bounds(
    w: Any,
    frame: np.ndarray,
    instance_path: Path | None,
    *,
    media_format: str = "dicom",
    phase: str | None = None,
) -> tuple[float, float, float, float] | None:
    """B-mode ROI for ONNX: DICOM tags for DICOM; frozen ROI or None for cine.

    The header read stays here in the application adapter; the pure
    ROI resolver receives the parsed panel layout instead of a file path.
    """
    if media_format == "dicom":
        panel_layout = try_parse_from_path(instance_path) if instance_path is not None else None
        roi: tuple[float, float, float, float] | None = resolve_segment_roi_xyxy(
            frame,
            media_format=media_format,
            panel_layout=panel_layout,
        )
        return roi
    # Cine: use frozen ROI from frame 0, or None (full frame)
    frozen: tuple[float, float, float, float] | None = w._frozen_cine_segment_roi()
    if frozen is not None:
        return frozen
    return None


def open_arc_from_cleaned_mask(
    cleaned_mask: np.ndarray,
    *,
    original_shape: tuple[int, int],
    view: str,
) -> tuple[
    list[tuple[float, float]],
    tuple[tuple[float, float], tuple[float, float]],
    tuple[float, float],
]:
    return open_arc_from_cavity_mask(
        cleaned_mask,
        original_shape=original_shape,
        num_nodes=32,
        view_hint=view,
    )


def auto_segment_context_matches(
    w: Any,
    instance_path: Path | None,
    frame_index: int,
) -> bool:
    return (
        w._current_instance is not None
        and w._current_instance.path == instance_path
        and w._loaded_frame_index == frame_index
        and w._state_manager.snapshot.current_frame_index == frame_index
    )


def should_auto_refine_after_segment(w: Any, manifest_section: str = "inference") -> bool:
    bound = services_of(w)
    models_dir = bound.paths.models_dir if bound is not None else _default_models_dir()
    manifest = _load_manifest(models_dir)
    if not manifest:
        return False
    inference = manifest.get(manifest_section, {})
    if not isinstance(inference, dict):
        return False
    return bool(inference.get("auto_refine_after_segment", False))


def resolve_temporal_fusion_config(w: Any) -> TemporalFusionConfig | None:
    bound = services_of(w)
    models_dir = bound.paths.models_dir if bound is not None else _default_models_dir()
    manifest = _load_manifest(models_dir)
    if not manifest:
        return None
    tf = manifest.get("temporal_fusion")
    if not isinstance(tf, dict) or not tf.get("enabled", False):
        return None
    return TemporalFusionConfig(
        window=tf.get("window", 2),
        vote_threshold=tf.get("vote_threshold", 3),
        max_node_shift_ratio_ed=tf.get("max_node_shift_ratio_ed", 0.03),
        max_node_shift_ratio_es=tf.get("max_node_shift_ratio_es", 0.025),
        apex_max_shift_ratio_ed=tf.get("apex_max_shift_ratio_ed", 0.02),
        apex_max_shift_ratio_es=tf.get("apex_max_shift_ratio_es", 0.015),
        annulus_max_shift_ratio_ed=tf.get("annulus_max_shift_ratio_ed", 0.015),
        annulus_max_shift_ratio_es=tf.get("annulus_max_shift_ratio_es", 0.012),
        apex_direction_lock=tf.get("apex_direction_lock", True),
        confidence_weighted=tf.get("confidence_weighted", True),
        outlier_rejection=tf.get("outlier_rejection", True),
        max_neighbor_shift_ratio=tf.get("max_neighbor_shift_ratio", 0.15),
        min_confidence_score=tf.get("min_confidence_score", 0.3),
    )
