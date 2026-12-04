"""Frame panel layout and its debug outlines (extracted from ViewerWidget).

A frame may hold several vendor panels (2D image, spectral strip, M-mode
sweep).  The layout comes from the DICOM sequence when the file carries
one, and from the pixel heuristic otherwise; ``_frame_panels_from_dicom``
records which.  The optional outlines (``_show_panel_frames``) are drawn
around every panel of ``_resolve_frame_panels()``, i.e. with the user's
spectral zone applied.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pyqtgraph as pg

from echo_personal_tool.application.dicom_io import try_parse_dicom_frame_panels
from echo_personal_tool.domain.services.frame_panel_parser import detect_panels_heuristic
from echo_personal_tool.presentation import dark_theme

#: Z-value of the panel outlines: above the image, below the calipers.
PANEL_FRAME_Z = 12


def refresh_frame_panel_layout(v: Any) -> None:
    """Re-detect the panel layout of the current frame (DICOM first, then pixels)."""
    v._frame_panel_layout = None
    v._frame_panels_from_dicom = False
    if v._current_frame is None:
        return
    instance = v._current_state.instance if v._current_state else None
    if instance is not None and instance.media_format == "dicom" and instance.path is not None:
        v._frame_panel_layout = try_parse_dicom_frame_panels(instance.path)
        v._frame_panels_from_dicom = v._frame_panel_layout is not None
    if v._frame_panel_layout is None:
        gray = v._current_frame
        if gray.ndim == 3:
            gray = np.mean(gray, axis=2)
        v._frame_panel_layout = detect_panels_heuristic(gray)


def clear_panel_frame_graphics(v: Any) -> None:
    """Remove every panel outline from the view."""
    for item in v._panel_frame_items:
        v._view.removeItem(item)
    v._panel_frame_items.clear()


def refresh_panel_frame_graphics(v: Any) -> None:
    """Redraw the panel outlines when they are switched on."""
    v._clear_panel_frame_graphics()
    if not v._show_panel_frames:
        return
    layout = v._resolve_frame_panels()
    if layout is None:
        return
    for panel in layout.panels:
        bounds = panel.bounds
        pen = pg.mkPen(dark_theme.get_theme_tokens()["overlay.point"], width=1)
        item = pg.PlotDataItem(pen=pen)
        item.setZValue(PANEL_FRAME_Z)
        item.setData(
            [bounds.x0, bounds.x1, bounds.x1, bounds.x0, bounds.x0],
            [bounds.y0, bounds.y0, bounds.y1, bounds.y1, bounds.y0],
        )
        v._view.addItem(item)
        v._panel_frame_items.append(item)
