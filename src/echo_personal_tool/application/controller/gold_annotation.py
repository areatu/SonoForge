"""Saving accepted contours as gold annotations (extracted from AppController).

Reads the gold-export switch (user preferences with an env override),
finds the accepted contour matching chamber/phase/frame, merges it into
the per-study gold file and rebuilds the manifest.  Qt feedback goes
through the controller's ``status_message`` signal.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from echo_personal_tool.application.localization import tr


def save_gold_annotation(
    w: Any,
    *,
    phase: str,
    frame_index: int,
    chamber: str = "LV",
) -> None:
    """Save the accepted contour on the given frame as gold annotation."""
    from echo_personal_tool.domain.services.gold_store import (
        gold_filename,
        make_gold_frame,
        make_gold_study,
        merge_frame_into_gold,
        rebuild_manifest_from_gold_dir,
        save_gold,
        try_load_gold,
    )

    chamber = chamber.upper()
    if chamber == "LA":
        if phase != "ES":
            w.status_message.emit(tr("app.gold_la_requires_es_a4c"))
            return

    snapshot = w._state_manager.snapshot
    instance = snapshot.instance
    if instance is None or instance.media_format != "dicom":
        return

    import os

    from echo_personal_tool.infrastructure.user_preferences import _read_bool, _settings_store

    store = _settings_store()
    gold_enabled = _read_bool(store.value("gold_annotation_enabled"), False)
    if not gold_enabled and os.environ.get("ECHO_GOLD_EXPORT", "") != "1":
        return

    gold_path_str = str(store.value("gold_dataset_path", ""))
    if not gold_path_str:
        gold_path_str = os.environ.get("ECHO_GOLD_PATH", "")
    gold_root = Path(gold_path_str)
    if not gold_root.is_dir():
        w.status_message.emit(tr("app.gold_path_invalid"))
        return

    study_uid = w._resolve_study_uid(instance)
    gold_dir = gold_root / "gold"
    gold_path = gold_dir / gold_filename(study_uid, chamber)

    # Find accepted contour on this frame matching chamber
    contour = None
    for c in snapshot.contours:
        if not w._gold_contour_matches(c, chamber=chamber, phase=phase, frame_index=frame_index):
            continue
        contour = c
        break
    if contour is None:
        w.status_message.emit(tr("app.gold_no_contour", phase=phase, chamber=chamber))
        return
    if chamber == "LA" and contour.view != "A4C":
        w.status_message.emit(tr("app.gold_la_requires_es_a4c"))
        return
    if contour.mitral_annulus is None:
        w.status_message.emit(tr("app.gold_no_annulus", chamber=chamber))
        return

    pixel_spacing = snapshot.effective_pixel_spacing
    ps_mm = list(pixel_spacing) if pixel_spacing else [0.0, 0.0]
    source = "ai_corrected" if contour.source == "ai" else "manual"

    frame_data = make_gold_frame(
        frame_index=frame_index,
        phase=phase,
        chamber=chamber,
        points=[list(p) for p in contour.points],
        mitral_annulus=[list(contour.mitral_annulus[0]), list(contour.mitral_annulus[1])],
        apex_landmark=list(contour.apex_landmark) if contour.apex_landmark else None,
        source=source,
        annotator="",
        view="A4C",
        sop_instance_uid=instance.sop_instance_uid,
        instance_path=str(instance.path),
    )

    existing = try_load_gold(gold_path)
    if existing is not None:
        merged = merge_frame_into_gold(existing, frame_data)
    else:
        merged = make_gold_study(
            study_id=study_uid,
            instance_path=str(instance.path),
            pixel_spacing_mm=ps_mm,
            chamber=chamber,
            sop_instance_uid=instance.sop_instance_uid,
        )
        merged = merge_frame_into_gold(merged, frame_data)

    gold_path.parent.mkdir(parents=True, exist_ok=True)
    save_gold(gold_path, merged)

    rebuild_manifest_from_gold_dir(gold_root)

    w.status_message.emit(tr("app.gold_saved", phase=phase, frame=frame_index + 1, path=str(gold_path)))
