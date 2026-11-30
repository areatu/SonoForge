"""Transport-only state projection (extracted from ViewerWidget).

Multiview panes drive frames through their own loader instead of a
``ViewerState``; this projection updates just the transport widgets —
timeline, counters, phase annotation caption and the loop controls — so a
pane never inherits the annotations of another clip.  A ``RuntimeError``
from a widget already destroyed during window teardown is swallowed.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.presentation.loop_controls import LoopControls


def set_transport_state(
    v: Any,
    *,
    frame_index: int,
    total_frames: int,
    frame_time_ms: float | None,
    is_playing: bool,
) -> None:
    """Update only the transport widgets (slider, counters, play button)."""
    try:
        total = max(0, int(total_frames))
        target = min(max(0, int(frame_index)), max(0, total - 1))
        v.transport.apply_frame_time(
            frame_index=frame_index,
            total_frames=total,
            frame_time_ms=frame_time_ms,
            is_playing=is_playing,
        )
        v._phase_annotation.set_total_frames(total)
        v._phase_annotation.set_current_frame(target)
        loop = v.findChild(LoopControls)
        if loop is not None:
            loop.set_total_frames(total)
            loop.set_current_frame(target)
        v._phase_annotation.update_caption(frame=target)
    except RuntimeError:
        # Widget already destroyed during window teardown.
        return
