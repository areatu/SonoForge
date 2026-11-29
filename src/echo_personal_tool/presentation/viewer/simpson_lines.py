"""Simpson hemiaxes rendering for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: the central axis and the
transverse disk lines of the Simpson biplane method, drawn from the
closed LV contour (``compute_simpson_lines``).  ``append`` adds the
lines of a freshly stored contour; ``update`` clears the previous
lines of the edited contour and redraws.  The item list
(``_contour_simpson_items``) stays on the widget — the shared
contour-clear path empties it alongside the other contour graphics.

Free functions over the viewer; the envelope extraction is imported
inside the call, so tests can script the calculator at its source
module.
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg

from echo_personal_tool.domain.models import Contour


def _draw_lines(v: Any, lines: Any) -> None:
    # Central axis line (MV midpoint → apex)
    base, tip = lines.central_line
    central_item = pg.PlotDataItem(pen=v._contour_pen_simpson)
    central_item.setZValue(15)
    central_item.setData([base[0], tip[0]], [base[1], tip[1]])
    v._view.addItem(central_item)
    v._contour_simpson_items.append(central_item)

    # Transverse disk lines
    for left, right in lines.disk_lines:
        disk_item = pg.PlotDataItem(pen=v._contour_pen_simpson)
        disk_item.setZValue(15)
        disk_item.setData([left[0], right[0]], [left[1], right[1]])
        v._view.addItem(disk_item)
        v._contour_simpson_items.append(disk_item)


def append_simpson_lines(v: Any, contour: Contour) -> None:
    """Add central axis + transverse disk lines for Simpson visualization."""
    from echo_personal_tool.domain.calculations.lvef_simpson import (
        compute_simpson_lines,
    )

    lines = compute_simpson_lines(contour)
    if lines is None:
        return
    _draw_lines(v, lines)


def update_simpson_lines(v: Any, contour_index: int, contour: Contour) -> None:
    """Remove old Simpson lines and re-render from updated contour."""
    from echo_personal_tool.domain.calculations.lvef_simpson import (
        compute_simpson_lines,
    )

    # Remove all existing Simpson lines
    for item in v._contour_simpson_items:
        v._view.removeItem(item)
    v._contour_simpson_items.clear()

    # Compute and render new lines
    lines = compute_simpson_lines(contour)
    if lines is None:
        return
    _draw_lines(v, lines)
