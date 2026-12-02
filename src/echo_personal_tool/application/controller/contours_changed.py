"""Registering viewer contours on the controller (extracted from AppController).

The viewer reports every contour of the clip it shows: tag contours
without a frame/instance, observe the training archive and segmentation
owners, store them (``emit=False``), merge them study-wide with the
current clip authoritative, merge Simpson areas with resolved spacing
and recompute the metrics.  Silent no-op while a study is switching.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from echo_personal_tool.application import training_archive_runtime
from echo_personal_tool.application.composition import segmentation_jobs_of
from echo_personal_tool.application.contour_calibration import contour_spacing_resolver
from echo_personal_tool.application.fusion_delivery import observe_publication_owners
from echo_personal_tool.domain.models import Contour


def on_contours_changed(
    w: Any,
    contours: object,
) -> None:
    if w._study_switching:
        return
    if not isinstance(contours, list) or not all(isinstance(contour, Contour) for contour in contours):
        raise TypeError("Expected a list of Contour objects")

    instance = w._current_instance or w._state_manager.snapshot.instance
    if instance is None:
        return
    tagged: list[Contour] = []
    for contour in contours:
        if contour.frame_index is None:
            contour = dataclasses.replace(contour, frame_index=w._state_manager.snapshot.current_frame_index)
        if contour.sop_instance_uid != instance.sop_instance_uid:
            tagged.append(dataclasses.replace(contour, sop_instance_uid=instance.sop_instance_uid))
        else:
            tagged.append(contour)
    contour_tuple = tuple(tagged)
    training_archive_runtime.observe_archive(
        w, contour_tuple, w._current_frame_pixels, w._loaded_frame_index, w._resolve_study_uid()
    )
    w._state_manager.set_contours(contour_tuple, emit=False)
    segmentation_jobs_of(w).observe_state(
        w._state_manager.snapshot,
        w._current_instance,
        w._resolve_study_uid,
        w._study_load_generation,
        w._loaded_frame_index,
    )
    # emit=False bypasses _on_state_changed, so the fusion and assist owners are
    # observed here too: a contour edit mid-run/while pending revokes publication.
    observe_publication_owners(w, w._state_manager.snapshot)
    study_uid = w._resolve_study_uid()
    # The viewer reports every contour of the clip it shows, so for that
    # clip the report is authoritative: a planimeter polygon it no longer
    # lists was deleted and must not resurface on the next visit.
    w._measurement_session.merge_contours(
        study_uid,
        contour_tuple,
        authoritative_instance_uid=instance.sop_instance_uid,
    )
    active_state = w._state_manager.snapshot
    spacing = active_state.effective_pixel_spacing or (1.0, 1.0)
    session = w._measurement_session.get(study_uid)
    w._measurement_session.merge_simpson_areas(
        study_uid,
        contour_tuple,
        spacing,
        calibration_for=contour_spacing_resolver(
            active_state, session, w._instance_metadata, w.measurement_persistence.sources
        ),
    )
    w._recompute_measurements()
