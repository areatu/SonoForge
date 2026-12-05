"""Drag-step throttling and contour commit (seam 126)."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.presentation.viewer import contour_drag_apply as seam


def viewer(contour):
    nodes = [SimpleNamespace(setData=Mock()) for _ in contour.points]
    v = SimpleNamespace(
        contour_state=SimpleNamespace(visible=[contour], stored=[], upsert=Mock()),
        _drag_session=(0, 0.0, 0.0, 1, 2),
        _last_drag_apply_pos=None,
        _contour_nodes=[nodes],
        _refresh_rendered_contour_geometry=Mock(),
        _flush_drag_paint=Mock(),
        _snap_open_arc_endpoints=Mock(),
        _locked_drag_weights=Mock(return_value=np.array([0.0, 1.0, 0.5])),
        _rbf_highlight_color=Mock(return_value="color"),
        _update_contour_node_highlights=Mock(),
        _resolve_locked_tier=Mock(return_value=2),
        _start_drag_session=Mock(),
        _cancel_contour_drag=Mock(),
        _end_drag_overlay=Mock(),
        _refresh_mitral_annulus_line=Mock(),
        _clear_contour_node_highlights=Mock(),
        _clear_drag_session=Mock(),
        _clear_contour_hover=Mock(),
        contours_changed=SimpleNamespace(emit=Mock()),
        contours=Mock(return_value=(contour,)),
        _contour_frame_index=Mock(return_value=1),
        _refresh_frame_overlays=Mock(),
        _apply_magnetic_snap_to_contour=Mock(),
    )
    v._apply_rbf_drag_step = lambda *a, **kw: seam.apply_rbf_drag_step(v, *a, **kw)
    return v


def test_planimeter_step_updates_single_node_and_throttles_repeats():
    contour = Contour(phase="GEN", chamber="AREA", points=[(0, 0), (1, 1), (2, 2)])
    v = viewer(contour)
    assert seam.apply_rbf_drag_step(v, 0, 3, 4, grab_index=1)
    assert contour.points == [(0, 0), (3, 4), (2, 2)]
    assert v._drag_session == (0, 3, 4, 1, 2)
    assert not seam.apply_rbf_drag_step(v, 0, 3, 4, grab_index=1)
    assert seam.apply_rbf_drag_step(v, 0, 3, 4, grab_index=1, force=True)
    assert v._flush_drag_paint.call_count == 2
    v._locked_drag_weights.assert_not_called()


def test_rbf_step_uses_locked_weights_and_invalid_index_is_ignored():
    contour = Contour(phase="ED", points=[(0, 0), (1, 1), (2, 2)])
    v = viewer(contour)
    assert not seam.apply_rbf_drag_step(v, 1, 1, 1, grab_index=1)
    assert seam.apply_rbf_drag_step(v, 0, 2, 2, grab_index=1)
    v._locked_drag_weights.assert_called_once_with(contour, 1, 2)
    assert contour.points[0] == (0, 0)
    assert contour.points[1] == (1.8, 1.8)
    assert contour.points[2] == (2.4, 2.4)
    v._update_contour_node_highlights.assert_called_once()


def test_commit_updates_provenance_and_emits_after_store():
    contour = Contour(
        phase="ED", points=[(0, 0), (1, 1), (2, 2)], source="model", refine_step=3, refine_locked_indices=(1,)
    )
    v = viewer(contour)
    seam.finalize_contour_point_drag(v, 0, 1, 2, 2)
    committed = v.contour_state.upsert.call_args.args[0]
    assert committed.auto_edited and committed.refine_step == 0 and committed.refine_locked_indices == ()
    v.contours_changed.emit.assert_called_once_with((contour,))
    v._clear_drag_session.assert_called_once()
    v._end_drag_overlay.assert_called_once_with(0)


def test_commit_invalid_index_cancels():
    v = viewer(Contour(phase="ED", points=[(0, 0)]))
    seam.finalize_contour_point_drag(v, 4, 0, 1, 1)
    v._cancel_contour_drag.assert_called_once()
    v.contours_changed.emit.assert_not_called()


def test_open_arc_commit_updates_annulus_and_refreshes_frame():
    contour = Contour(
        phase="ED",
        points=[(0, 0), (2, -3), (4, 0)],
        mitral_annulus=((0, 0), (4, 0)),
        num_nodes=3,
        frame_index=1,
        auto_generated=True,
    )
    v = viewer(contour)
    v._drag_session = (0, 0.0, 0.0, 0, 1)
    seam.finalize_contour_point_drag(v, 0, 0, 1, 1)
    committed = v.contour_state.upsert.call_args.args[0]
    assert committed.mitral_annulus == ((1.0, 1.0), (4.0, 0.0))
    assert committed.auto_edited
    assert len(committed.points) == 3
    v._apply_magnetic_snap_to_contour.assert_called_once()
    v._refresh_frame_overlays.assert_called_once()


def test_planimeter_commit_recalculates_area_pair(monkeypatch):
    contour = Contour(phase="GEN", chamber="AREA", points=[(0, 0), (1, 1), (2, 2)], frame_index=1)
    v = viewer(contour)
    v._comparison_state = SimpleNamespace(kind="area", frame_index=1)
    v._stored_linear_measurements = {}
    v._current_state = None
    v.current_instance_uid = Mock(return_value="clip")
    v._emit_stored_linear_measurements = Mock()
    recalculate = Mock(return_value=(3.0, 4.0))
    monkeypatch.setattr(seam, "recalculate_area_pair", recalculate)
    seam.finalize_contour_point_drag(v, 0, 1, 2, 2)
    assert (v._comparison_state.contour1_area_cm2, v._comparison_state.contour2_area_cm2) == (3.0, 4.0)
    recalculate.assert_called_once_with("area", {}, [], None, 1, "clip")
    v._emit_stored_linear_measurements.assert_called_once()
    v._refresh_frame_overlays.assert_called_once()
