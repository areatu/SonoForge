"""The armed «next click starts the paired tool» entry points (viewer glue).

Paired tools (diastole/systole calipers, ED→ES contours) arm the second half
after the first one: the operator scrolls to the next frame and the first
click there already starts the paired step — no button press in between.
The chain state and its frame gate live in
:class:`~echo_personal_tool.presentation.viewer.armed_next.ArmedNextChain`;
the functions here are the viewer-facing side of it: arming the two step
shapes, reporting the pending step for the status line, explaining a gated
click (item 13, no silent no-op) and dispatching the armed step to the tool
start helpers that remain on the widget.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr


def arm_next_caliper(v: Any, label: str) -> None:
    """Make the next click on the image start the caliper *label*.

    Used by the paired diastole/systole tools: after «МЖП · КДР ЛЖ · ЗСЛЖ»
    the operator scrolls to the systolic frame, and that first click is
    already the first point of LVESD — no button press in between (ТЗ п. 2).
    """
    v._armed_next_chain.arm(
        ("caliper", str(label)),
        current_frame=v._current_frame_index(),
        current_uid=v.current_instance_uid(),
    )


def arm_next_contour(
    v: Any,
    *,
    chamber: str,
    view: str,
    phase: str,
    model: bool = False,
) -> None:
    """Make the next click on the image start this contour (ES after ED)."""
    v._armed_next_chain.arm(
        (
            "contour",
            str(chamber).upper(),
            str(view).upper(),
            str(phase).upper(),
            bool(model),
        ),
        current_frame=v._current_frame_index(),
        current_uid=v.current_instance_uid(),
    )


def clear_armed_next(v: Any) -> None:
    """Forget the chained step (Esc, tool switch, another clip)."""
    v._armed_next_chain.clear()


def armed_next(v: Any) -> tuple | None:
    """What the next click would start, for tests and the status line."""
    pending = v._armed_next_chain.pending()
    return None if pending is None else tuple(pending)


def armed_next_waits_for_another_frame(v: Any) -> bool:
    """Whether the chain is armed but the operator is still on that frame.

    ``True`` while the armed step must not start: the click belongs to the
    contour that was just drawn.  A missing frame index (a still image, so
    no systole to scroll to) never blocks: there is no other frame to wait
    for, and the click keeps its old meaning.
    """
    return bool(
        v._armed_next_chain.waits_for_another_frame(
            current_frame=v._current_frame_index(),
            current_uid=v.current_instance_uid(),
        )
    )


def hint_armed_next_needs_another_frame(v: Any) -> None:
    """Tell the operator why the click did nothing (item 13, no silent no-op)."""
    phase = v._armed_next_chain.hint_phase()
    v.set_hint(tr("viewer.armed_next_scroll", phase=phase) if phase else tr("viewer.armed_next_scroll_generic"))


def start_armed_next(v: Any, *, force: bool = False) -> bool:
    """Start the armed step now.  ``False`` when nothing is armed/frame-less.

    ``force=True`` skips the «scroll to another frame first» gate: the panel
    button and the protocol step are explicit requests for the tool, while a
    click on the image is an ambiguous one (see
    :meth:`ArmedNextChain.waits_for_another_frame`).
    """
    pending = v._armed_next_chain.pending()
    if pending is None:
        return False
    if not force and armed_next_waits_for_another_frame(v):
        return False
    v._armed_next_chain.clear()
    if pending[0] == "caliper":
        return bool(v.start_linear_caliper_for(pending[1]))
    _kind, chamber, view, phase, model = pending
    if model:
        return bool(v.start_model_contour(chamber=chamber, phase=phase, view=view))
    return bool(v.start_contour(chamber=chamber, phase=phase, view=view))
