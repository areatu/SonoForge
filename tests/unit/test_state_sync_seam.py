"""The in-flight state coalescer (seam 127)."""

from types import SimpleNamespace

from echo_personal_tool.presentation.viewer.state_sync import apply_viewer_state


def test_inflight_update_is_coalesced_without_rendering():
    pending, latest = object(), object()
    owner = SimpleNamespace(_syncing_state=True, _pending_viewer_state=None)
    apply_viewer_state(owner, pending)
    apply_viewer_state(owner, latest)
    assert owner._pending_viewer_state is latest
    assert owner._syncing_state is True
