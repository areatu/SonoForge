"""Reentrant state delivery through the viewer facade (seam 127)."""

import pytest

from tests.unit.viewer_characterization import make_state, make_viewer, viewer_surface

pytestmark = pytest.mark.gui


def test_reentrant_state_delivery_keeps_latest_request(qtbot, monkeypatch):
    viewer = make_viewer(qtbot)
    original = viewer.transport.apply_state
    delivered = []

    def apply_state(**kwargs):
        delivered.append(kwargs["frame_index"])
        if len(delivered) == 1:
            viewer.set_state(make_state(frame=1, total=10))
            viewer.set_state(make_state(frame=7, total=10))
        original(**kwargs)

    monkeypatch.setattr(viewer.transport, "apply_state", apply_state)
    viewer.set_state(make_state(frame=0, total=10))
    assert delivered == [0, 7]
    assert viewer.current_state().current_frame_index == 7
    assert viewer_surface(viewer)["timeline"] == (0, 9, 7)
