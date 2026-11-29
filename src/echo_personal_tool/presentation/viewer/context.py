"""ViewerContext — explicit per-frame/tab/pane identity for QH-3 composition.

Spec §7.1: ViewerContext carries study identity, source identity, frame,
pane/tab/session token and generation, plus the view transforms/calibration the
controllers need to interpret gestures.  It is *not* a second store — the
authoritative measurements remain in `StudyMeasurementSessionStore`; the context
only names *which* source is currently displayed so invalidation, barrier and
S-02 isolation checks have a single stable key.

Persistent identity (`study_uid` / `sop_instance_uid` / `series_uid`) survives
pane/tab reuse; ephemeral IDs (`pane_id`, `tab_id`, `session_generation`) allow
workers to discard late callbacks without touching disk (§6.1 «Generation»).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class ViewerPaneIdentity:
    """Stable source identity (S-01) — never derived from file path or tab name."""

    study_uid: str = ""
    sop_instance_uid: str = ""
    series_uid: str = ""
    # For non-DICOM: content hash so a moved file can be rematched explicitly,
    # not by heuristic auto-restore (S-06, QH-1c hash-remap).
    fingerprint: str = ""


@dataclass(frozen=True, slots=True)
class ViewTransform:
    """Image ↔ view mapping needed by gesture controllers.

    `view_range` is (x0, x1, y0, y1) in view coordinates; `viewport_size` is
    (width, height) in logical pixels; `device_pixel_ratio` is for HiDPI
    hit-testing.  All values are optional — controllers handle None gracefully
    during early init before the first frame is shown.
    """

    view_range: tuple[float, float, float, float] | None = None
    viewport_size: tuple[float, float] | None = None
    device_pixel_ratio: float = 1.0
    image_size: tuple[int, int] | None = None  # (width, height) of current frame


@dataclass(frozen=True, slots=True)
class ViewerContext:
    """Explicit context passed to every controller/command.

    * `identity` — authoritative study/source (S-01, S-02)
    * `frame_index` + `total_frames` — which frame of the cine is shown
    * `generation` — incremented on every source replacement; late worker
      callbacks carry the generation they were spawned for (A-05, §5.2)
    * `pane_id` / `tab_id` — ephemeral container, never used for provenance
    * `pixel_spacing` — effective spacing (manual overrides real; None = uncalibrated)
    * `view_transform` — geometry for hit-testing without reaching into ViewBox
    * `extra` — escape hatch for per-slice state (kept bounded; not a second store)
    """

    identity: ViewerPaneIdentity = field(default_factory=ViewerPaneIdentity)
    frame_index: int = 0
    total_frames: int = 0
    generation: int = 0
    pane_id: str = "main"
    tab_id: str = ""
    pixel_spacing: tuple[float, float] | None = None
    calibration_version: str = ""
    view_transform: ViewTransform = field(default_factory=ViewTransform)
    extra: dict[str, Any] | None = None

    # -- queries -----------------------------------------------------------

    def matches_source(self, other: ViewerContext) -> bool:
        """True when two contexts refer to the same source (S-01)."""
        return (
            self.identity.study_uid == other.identity.study_uid
            and self.identity.sop_instance_uid == other.identity.sop_instance_uid
        )

    def is_same_generation(self, generation: int) -> bool:
        """Whether a worker result for `generation` is still current (stale → discard)."""
        return self.generation == generation

    def with_frame(self, frame_index: int) -> ViewerContext:
        return ViewerContext(
            identity=self.identity,
            frame_index=frame_index,
            total_frames=self.total_frames,
            generation=self.generation,
            pane_id=self.pane_id,
            tab_id=self.tab_id,
            pixel_spacing=self.pixel_spacing,
            calibration_version=self.calibration_version,
            view_transform=self.view_transform,
            extra=self.extra,
        )

    def with_generation(self, generation: int) -> ViewerContext:
        return ViewerContext(
            identity=self.identity,
            frame_index=self.frame_index,
            total_frames=self.total_frames,
            generation=generation,
            pane_id=self.pane_id,
            tab_id=self.tab_id,
            pixel_spacing=self.pixel_spacing,
            calibration_version=self.calibration_version,
            view_transform=self.view_transform,
            extra=self.extra,
        )

    # -- compat helper -----------------------------------------------------

    @classmethod
    def from_viewer_state(
        cls,
        instance: Any | None,
        frame_index: int,
        total_frames: int,
        *,
        generation: int = 0,
        pane_id: str = "main",
        tab_id: str = "",
        pixel_spacing: tuple[float, float] | None = None,
        view_transform: ViewTransform | None = None,
    ) -> ViewerContext:
        """Build context from the existing ViewerState/AppController state.

        Keeps the migration incremental: old code still produces ViewerState,
        new controllers read ViewerContext.  No behavioural change (QH-0 harness).
        """
        if instance is None:
            identity = ViewerPaneIdentity()
        else:
            identity = ViewerPaneIdentity(
                study_uid=getattr(instance, "study_uid", "") or "",
                sop_instance_uid=getattr(instance, "sop_instance_uid", "") or "",
                series_uid=getattr(instance, "series_uid", "") or "",
                fingerprint="",
            )
        return cls(
            identity=identity,
            frame_index=int(frame_index),
            total_frames=int(total_frames),
            generation=int(generation),
            pane_id=str(pane_id),
            tab_id=str(tab_id),
            pixel_spacing=pixel_spacing,
            view_transform=view_transform or ViewTransform(),
        )


__all__ = ["ViewerContext", "ViewerPaneIdentity", "ViewTransform"]


def sync_viewer_context(viewer: Any, *, bump_generation: bool = False) -> ViewerContext:
    """Rebuild :class:`ViewerContext` from the widget's current state.

    Extracted from ``ViewerWidget._sync_viewer_context`` (seam of the
    decomposition): the widget keeps only the one-line delegate.  *viewer*
    is the widget (or a test double) exposing the state the snapshot reads —
    current state, pixel pool frame, view/graphics and the QH-3 controller
    inventory the context propagates to.  A degraded snapshot (no view, no
    viewport, dead frame) is an explicit, logged decision rather than a
    silent swallow.
    """
    import logging

    from echo_personal_tool.application.diagnostics import log_boundary_failure

    logger = logging.getLogger(__name__)

    state = viewer._current_state
    instance = state.instance if state is not None else None
    if instance is not None:
        identity = ViewerPaneIdentity(
            study_uid=getattr(instance, "study_uid", "") or "",
            sop_instance_uid=getattr(instance, "sop_instance_uid", "") or "",
            series_uid=getattr(instance, "series_uid", "") or "",
        )
    else:
        identity = ViewerPaneIdentity()
    # Generation bumps on source change (see the proposal's dependency map)
    prev_context = getattr(viewer, "_viewer_context", None)
    prev_uid = prev_context.identity.sop_instance_uid if prev_context is not None else ""
    new_uid = identity.sop_instance_uid
    generation = getattr(viewer, "_generation", None)
    if bump_generation or (prev_uid and new_uid and prev_uid != new_uid):
        generation = (generation or 0) + 1
    elif generation is None:
        generation = 0
    viewer._generation = generation
    # View transform (image size + view range) for hit-testing.
    # S2-02: narrow catches; a degraded snapshot is an explicit, logged
    # decision rather than a silent broad swallow.
    try:
        x_range, y_range = viewer._view.viewRange() if hasattr(viewer, "_view") else (None, None)
        view_range = (
            (float(x_range[0]), float(x_range[1]), float(y_range[0]), float(y_range[1]))
            if x_range and y_range
            else None
        )
    except (ArithmeticError, AttributeError, IndexError, RuntimeError, TypeError, ValueError) as exc:
        log_boundary_failure(logger, "viewer.context_sync", exc, code="invalid", level=logging.DEBUG)
        view_range = None
    try:
        vp_size = (
            (float(viewer._graphics.viewport().width()), float(viewer._graphics.viewport().height()))
            if hasattr(viewer, "_graphics")
            else None
        )
    except (ArithmeticError, AttributeError, IndexError, RuntimeError, TypeError, ValueError) as exc:
        log_boundary_failure(logger, "viewer.context_sync", exc, code="invalid", level=logging.DEBUG)
        vp_size = None
    frame = getattr(viewer, "_current_frame", None)
    try:
        img_size = tuple(frame.shape[1::-1]) if frame is not None else None  # (w,h)
    except (ArithmeticError, AttributeError, IndexError, RuntimeError, TypeError, ValueError) as exc:
        log_boundary_failure(logger, "viewer.context_sync", exc, code="invalid", level=logging.DEBUG)
        img_size = None
    vt = ViewTransform(
        view_range=view_range,
        viewport_size=vp_size,
        device_pixel_ratio=float(viewer._graphics.devicePixelRatioF()) if hasattr(viewer, "_graphics") else 1.0,
        image_size=img_size,
    )
    spacing = getattr(state, "effective_pixel_spacing", None) if state is not None else None
    if callable(spacing):
        spacing = spacing()
    ctx = ViewerContext(
        identity=identity,
        frame_index=state.current_frame_index if state is not None else 0,
        total_frames=state.total_frames if state is not None else 0,
        generation=generation,
        pixel_spacing=spacing,
        view_transform=vt,
    )
    viewer._viewer_context = ctx
    # Propagate to all controllers (isolation: each sees one context)
    for controller in getattr(viewer, "_all_qh3_controllers", ()):
        if hasattr(controller, "set_context"):
            try:
                controller.set_context(ctx)
            except Exception as exc:  # noqa: BLE001, S110
                log_boundary_failure(logger, "viewer.context_propagate", exc, code="ui", level=logging.DEBUG)
        else:
            try:
                controller.context = ctx
            except Exception as exc:  # noqa: BLE001, S110
                log_boundary_failure(logger, "viewer.context_propagate", exc, code="ui", level=logging.DEBUG)
    return ctx
