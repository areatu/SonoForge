"""``run_speckle_tracking`` worker seam extracted from ``AppController`` (seam 150)."""

from echo_personal_tool.application.controller import speckle_tracking as seam


def test_speckle_tracking_exposes_run_speckle_tracking():
    assert hasattr(seam, "run_speckle_tracking")
    assert callable(seam.run_speckle_tracking)
