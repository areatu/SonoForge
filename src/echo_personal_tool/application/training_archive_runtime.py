"""Composition and thin runtime bridge for the local archive."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol
from weakref import WeakKeyDictionary

import numpy as np

from echo_personal_tool import __version__
from echo_personal_tool.application import auto_view_sink
from echo_personal_tool.application.confirmed_material import (
    ConfirmedMaterial,
    ManualViewLookup,
    build_material,
)
from echo_personal_tool.application.training_archive import MeasurementArchiveCapture
from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.domain.models.training_archive import ArchiveContext
from echo_personal_tool.domain.models.viewer_state import ViewerState

# Composition supplies the optional capability. This module never imports the
# composition root (including lazily), keeping the complete import graph acyclic.
_BINDINGS: WeakKeyDictionary[object, tuple[MeasurementArchiveCapture, Callable[[], ViewerState]]] = WeakKeyDictionary()
# Optional fan-out context (Auto-view / Gold). Kept apart from ``_BINDINGS`` so
# the archive capture contract stays unchanged.
_VIEW_LOOKUPS: WeakKeyDictionary[object, ManualViewLookup] = WeakKeyDictionary()
# Material of the confirmation currently in flight: set only while
# ``capture.confirm`` runs, so a synchronous ``saved`` receiver (the prompt)
# pairs each receipt with the exact clip/frame that produced it.
_IN_FLIGHT: WeakKeyDictionary[object, ConfirmedMaterial] = WeakKeyDictionary()
# Persists a confirmed view as a MANUAL view decision (badge + restore). Bound by
# the entrypoint from the view-recognition coordinator; optional.
_VIEW_CONFIRMERS: WeakKeyDictionary[object, Callable[[ConfirmedMaterial], None]] = WeakKeyDictionary()


def bind_view_confirmer(controller: object, confirmer: Callable[[ConfirmedMaterial], None] | None) -> None:
    if confirmer is None:
        _VIEW_CONFIRMERS.pop(controller, None)
    else:
        _VIEW_CONFIRMERS[controller] = confirmer


def bind_archive(
    controller: object,
    capture: MeasurementArchiveCapture | None,
    snapshot: Callable[[], ViewerState],
    manual_view: ManualViewLookup | None = None,
) -> None:
    if capture is None:
        _BINDINGS.pop(controller, None)
        _VIEW_LOOKUPS.pop(controller, None)
    else:
        _BINDINGS[controller] = capture, snapshot
        if manual_view is not None:
            _VIEW_LOOKUPS[controller] = manual_view


def _binding(controller: object) -> tuple[MeasurementArchiveCapture, Callable[[], ViewerState]] | None:
    try:
        return _BINDINGS.get(controller)
    except TypeError:
        return None


def local_archive_capture(*, permitted: bool) -> MeasurementArchiveCapture | None:
    """Collection defaults on in permitted source builds; explicit opt-out wins.

    An absolute external directory is mandatory: never put patient pixels in
    source trees, release assets, diagnostic logs or the disposable app cache.
    Frozen/public binaries and Presenter deliberately cannot opt in yet.
    """
    import sys

    if not permitted or getattr(sys, "frozen", False):
        return None
    from echo_personal_tool.infrastructure.local_ml_storage import load_settings

    quota = None
    # Explicit environment configuration takes precedence over persisted UI opt-in.
    if "SONOFORGE_LOCAL_TRAINING_ARCHIVE" in os.environ:
        if os.environ["SONOFORGE_LOCAL_TRAINING_ARCHIVE"] != "1":
            return None
        value = os.environ.get("SONOFORGE_LOCAL_TRAINING_ARCHIVE_DIR", "")
    else:
        try:
            settings = load_settings()
            if not settings["enabled"]:
                return None
            value = settings["directory"]
            quota = settings["quota_bytes"]
            if type(quota) is not int or not 16 * 1024**2 <= quota <= 1024**4:
                return None
        except (OSError, ValueError, KeyError, TypeError):
            logging.getLogger(__name__).warning("Local training archive disabled: invalid local settings")
            return None
    configured = Path(value)
    try:
        path = configured.resolve()
        valid = configured.is_absolute() and not any((root / ".git").exists() for root in (path, *path.parents))
    except (OSError, RuntimeError):
        valid = False
    if not valid:
        logging.getLogger(__name__).warning("Local training archive disabled: external absolute directory required")
        return None
    from echo_personal_tool.infrastructure.training_archive import SqliteMeasurementArchive

    return MeasurementArchiveCapture(
        SqliteMeasurementArchive(path / "measurement-training.sqlite3", quota_bytes=quota),
        lambda: logging.getLogger(__name__).warning("Local training archive skipped; clinical measurement unchanged"),
    )


def archive_state_changed(capture: MeasurementArchiveCapture, state: object) -> None:
    if not isinstance(state, ViewerState):
        return
    instance = state.instance
    capture.transition(instance.sop_instance_uid if instance else "", state.current_frame_index)


def observe_archive(
    controller: object,
    contours: Sequence[Contour],
    pixels: np.ndarray | None,
    loaded_index: int | None,
    study_uid: str,
) -> None:
    binding = _binding(controller)
    if binding is None:
        return
    capture, snapshot = binding
    state = snapshot()
    instance = state.instance
    if instance is None:
        return
    context = ArchiveContext(
        f"{instance.issuer_of_patient_id}:{instance.patient_id}" if instance.patient_id else "",
        study_uid,
        instance.series_uid,
        instance.sop_instance_uid,
        __version__,
        state.effective_pixel_spacing,
    )

    def spacing_for(contour: Contour) -> tuple[float, float] | None:
        selected = state.calibration_for_points(contour.points, frame_index=contour.frame_index)
        return selected.context.spacing if selected.context is not None else None

    capture.observe(contours, pixels, loaded_index, context, spacing_for=spacing_for)


def confirm_archive(controller: object) -> None:
    """Shared explicit apply; AI acceptance calls this after clearing pending."""
    binding = _binding(controller)
    if binding is None:
        return
    capture, snapshot = binding
    state = snapshot()
    if state.instance is None:
        return
    material = None
    try:
        material = build_material(state, _study_uid(controller, state), _VIEW_LOOKUPS.get(controller))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # fan-out never blocks the archive
        logging.getLogger(__name__).warning("Confirmed-material capture failed")
    if material is not None:
        _IN_FLIGHT[controller] = material
    try:
        capture.confirm(state.instance.sop_instance_uid, state.current_frame_index)
    finally:
        _IN_FLIGHT.pop(controller, None)


def _study_uid(controller: object, state: ViewerState) -> str:
    resolve = getattr(controller, "_resolve_study_uid", None)
    if callable(resolve):
        try:
            return str(resolve(state.instance))
        except (LookupError, AttributeError, TypeError, ValueError):  # fall back to the default key
            logging.getLogger(__name__).debug("Study UID resolution failed; default study key used")
    return "__default__"


def in_flight_material(controller: object) -> ConfirmedMaterial | None:
    """Material of the confirmation being saved right now (prompt pairing)."""
    try:
        return _IN_FLIGHT.get(controller)
    except TypeError:
        return None


def export_auto_view(controller: object, material: ConfirmedMaterial) -> Path | None:
    """Write the confirmed clip view to the Auto-view corpus; ``None`` if impossible.

    Independent of the Training archive binding. On success the same view is
    also persisted as a MANUAL view decision, so the badge and later reloads
    agree with the corpus (the user explicitly confirmed this exact label).
    """
    if not material.auto_view_ready:
        return None
    directory = auto_view_sink.auto_view_directory()
    if directory is None:
        return None
    try:
        auto_view_sink.record(material, directory)
    except (OSError, ValueError):
        logging.getLogger(__name__).warning("Auto-view sample skipped; clinical measurement unchanged")
        return None
    confirmer = _VIEW_CONFIRMERS.get(controller)
    if confirmer is not None and not material.view_is_manual:
        try:
            confirmer(material)
        except (OSError, ValueError, KeyError, TypeError):  # corpus row written; decision best-effort
            logging.getLogger(__name__).warning("Manual view decision not persisted after Auto-view write")
    return auto_view_sink.manifest_path(directory)


def export_gold(controller: object, material: ConfirmedMaterial, *, chamber: str, phase: str) -> bool:
    """Delegate to the existing gold export; refuse if the clip has changed.

    ``save_gold_annotation`` reads the live snapshot, so it may only run while
    the confirmed clip is still on screen. Its own gate and validation apply
    (and report through its own status messages).
    """
    binding = _binding(controller)
    save = getattr(controller, "save_gold_annotation", None)
    if binding is None or not callable(save) or not material.sop_instance_uid:
        return False
    instance = binding[1]().instance
    if instance is None or instance.sop_instance_uid != material.sop_instance_uid:
        return False
    save(phase=phase, frame_index=material.frame_index, chamber=chamber)
    return True


class _ContourConfirmationHost(Protocol):
    def on_contours_changed(self, contours: object) -> None: ...


def complete_archive(controller: _ContourConfirmationHost, contours: Sequence[Contour]) -> None:
    """Read final post-snap geometry only when capture is enabled.

    Disabled archive must not add a second clinical recomputation per tool.
    """
    if _binding(controller) is None:
        return
    controller.on_contours_changed(list(contours))
    confirm_archive(controller)


def reset_archive(controller: object, study_uid: str) -> None:
    binding = _binding(controller)
    if binding is not None:
        binding[0].reset(study_uid)
