"""On-screen pixel pool extracted from :class:`ViewerWidget`.

Seam of the ViewerWidget decomposition: the pool owns the pixel state the
widget used to keep as bare attributes — the grayscale frame shown on
screen, the colour display source, the sticky colour-clip memory, the
per-instance display-mode key and the edge map used by active contours.
It owns no Qt objects: the widget keeps the render sequencing (setImage,
levels, view range) and asks the pool for pixels and decisions.

Two invariants preserved from the widget era:

* colour is *sticky per instance* — once a clip showed a colour Doppler
  jet, every frame of it is drawn in colour (a small or absent jet must
  not fall back to gray and flicker), bounded by
  ``_COLOR_INSTANCE_MEMORY`` so a long playlist re-detects the oldest
  clips instead of growing without bound;
* the display mode is cached per *instance* (file), not per frame —
  keying by ``id(frame)`` made re-detection run every playback frame and
  the colour/grayscale decision flicker.
"""

from __future__ import annotations

import cv2
import numpy as np

from echo_personal_tool.domain.services.contour_edge_snap import EdgeMap, build_edge_map
from echo_personal_tool.imaging.display import is_color_frame

#: How many clips remember their colour at once (was ``viewer_widget``).
_COLOR_INSTANCE_MEMORY = 64


class PixelPool:
    """One owner of the viewer's on-screen pixels and display-mode memory."""

    def __init__(self) -> None:
        #: The grayscale (or single-channel) frame shown on screen.
        self.gray: np.ndarray | None = None
        #: The RGB copy used while a colour source is displayed.
        self.color_rgb: np.ndarray | None = None
        #: Identity of the instance whose display mode is cached (never
        #: ``None`` once a frame was seen: the widget keys by UID or ``id``).
        self.display_mode_key: object = None
        #: Clips that showed colour at least once (sticky colour memory).
        self._color_instances: set[object] = set()
        self._edge_map: EdgeMap | None = None
        self._edge_map_key: tuple[int, tuple[float, float] | None, bool] | None = None

    # ── display mode ─────────────────────────────────────────────────

    def frame_confirms_color(self, instance_key: object, frame: np.ndarray) -> bool:
        """Whether this frame (or an earlier one of the same clip) carries colour.

        Returning True also records the instance, so the caller renders the
        RGB frame instead of the grayscale copy.
        """
        if instance_key in self._color_instances:
            return True
        if frame.ndim != 3 or frame.shape[2] < 3 or not is_color_frame(frame):
            return False
        if len(self._color_instances) >= _COLOR_INSTANCE_MEMORY:
            # A long playlist must not grow the memory without a bound; the
            # oldest clip simply re-detects its colour on the next frame.
            self._color_instances.pop()
        self._color_instances.add(instance_key)
        return True

    def resolve_display_mode(self, frame: np.ndarray) -> tuple[bool, bool]:
        """Return (color_display, window_level_enabled).

        Colour is decided by :func:`~echo_personal_tool.imaging.display.is_color_frame`
        alone, for DICOM and video alike.  The former «effectively grayscale at
        tolerance 24» gate was evaluated *before* the colour test, so a frame
        whose colour box is small — a spectral Doppler screen with a 2D colour
        reference, the usual echo layout — was declared grayscale and its ЦДК
        disappeared (UI acceptance 2026-10-23, item 6).  A packed B-mode frame
        still answers «no colour»: its channels are equal, so the coloured share
        is zero.  Window/level belongs to monochrome frames only.
        """
        if frame.ndim == 3 and frame.shape[2] >= 3 and is_color_frame(frame):
            return True, False
        return False, True

    # ── edge map (active contours) ───────────────────────────────────

    def edge_map(
        self,
        frame: np.ndarray | None,
        levels: tuple[float, float] | None,
        is_color: bool,
    ) -> EdgeMap | None:
        """Edge map of the current frame for the given levels, cached by identity."""
        if frame is None:
            return None
        cache_key = (id(frame), levels, is_color)
        if self._edge_map is not None and self._edge_map_key == cache_key:
            return self._edge_map
        self._edge_map = build_edge_map(
            frame,
            display_levels=levels,
        )
        self._edge_map_key = cache_key
        return self._edge_map

    def invalidate_edge_map(self) -> None:
        """Drop the cached edge map (a new frame or new levels invalidated it)."""
        self._edge_map = None
        self._edge_map_key = None


def fast_grayscale(frame: np.ndarray, channel_order: str) -> np.ndarray:
    """Playback-path grayscale conversion, kept off the float64 detour.

    pyqtgraph displays uint8 directly, so the fast path converts with OpenCV
    (which returns a *writable* contiguous uint8 array) instead of the
    general ``to_grayscale_array``; 2-D frames pass through untouched.
    """
    if frame.ndim == 2:
        return frame
    if frame.ndim == 3 and frame.shape[2] >= 3:
        frame_c = np.ascontiguousarray(frame)  # Safety for cv2
        if channel_order == "bgr":
            return cv2.cvtColor(frame_c[..., :3], cv2.COLOR_BGR2GRAY)
        return cv2.cvtColor(frame_c[..., :3], cv2.COLOR_RGB2GRAY)
    return frame[..., 0] if frame.ndim == 3 else frame
