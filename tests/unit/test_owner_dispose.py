""" ""Unit tests for the owner-scoped teardown (seam 28).

``presentation.viewer.dispose.dispose_viewer_resources`` tears the widget
down idempotently: controller ``dispose`` hooks (RuntimeError-tolerant), the
transport, the loupe relay cycle, the stray timer and the measurement
undo/redo store.  Each fake below records its call; a missing attribute
modelled by ``SimpleNamespace`` deletion exercises the ``getattr`` guards.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.viewer.dispose import dispose_viewer_resources


class FakeTimer:
    def __init__(self) -> None:
        self.stopped = 0
        self.disconnected = 0
        # ``timeout`` mirrors the Qt signal attribute (not a method).
        self.timeout = SimpleNamespace(disconnect=self.disconnect)

    def stop(self) -> None:
        self.stopped += 1

    def disconnect(self) -> None:
        self.disconnected += 1


class FakeViewer:
    def __init__(self) -> None:
        self.controller_disposed = 0
        self._all_qh3_controllers = [SimpleNamespace(dispose=self.count_controller)]
        self.doppler = SimpleNamespace(dispose=self.count_doppler)
        self.doppler_disposed = 0
        self.transport = SimpleNamespace(dispose=lambda: self.calls.append("transport"))
        self.calls: list[str] = []
        self.relay_removed = 0
        self._loupe_key_relay = object()
        self._calibration_ok_timer: FakeTimer | None = FakeTimer()
        self.undo_cleared = 0

    def count_controller(self) -> None:
        self.controller_disposed += 1

    def count_doppler(self) -> None:
        self.doppler_disposed += 1

    def _remove_loupe_key_relay(self) -> None:
        self.relay_removed += 1
        self._loupe_key_relay = None

    def clear_undo_redo(self) -> None:
        self.undo_cleared += 1


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_every_controller_gets_its_dispose_hook(owner: FakeViewer) -> None:
    dispose_viewer_resources(owner)
    assert owner.controller_disposed == 1


def test_a_controller_without_dispose_is_skipped_without_touching_the_rest() -> None:
    owner = FakeViewer()
    owner._all_qh3_controllers = [SimpleNamespace(), "not-a-controller"]
    dispose_viewer_resources(owner)
    assert owner.doppler_disposed == 1
    assert owner.calls == ["transport"]


def test_a_controller_raising_runtime_error_does_not_abort(owner: FakeViewer) -> None:
    def boom() -> None:
        raise RuntimeError("deleted")

    owner._all_qh3_controllers = [SimpleNamespace(dispose=boom)]
    dispose_viewer_resources(owner)
    assert owner.doppler_disposed == 1


def test_the_doppler_controller_is_disposed(owner: FakeViewer) -> None:
    dispose_viewer_resources(owner)
    assert owner.doppler_disposed == 1


def test_a_doppler_raising_runtime_error_does_not_abort() -> None:
    owner = FakeViewer()
    owner.doppler = SimpleNamespace(dispose=lambda: (_ for _ in ()).throw(RuntimeError("gone")))
    dispose_viewer_resources(owner)
    assert owner.calls == ["transport"]


def test_the_transport_is_disposed(owner: FakeViewer) -> None:
    dispose_viewer_resources(owner)
    assert owner.calls == ["transport"]


def test_a_missing_transport_is_skipped(owner: FakeViewer) -> None:
    del owner.transport
    dispose_viewer_resources(owner)  # must not raise
    assert owner.undo_cleared == 1


def test_the_loupe_relay_cycle_is_removed(owner: FakeViewer) -> None:
    dispose_viewer_resources(owner)
    assert owner.relay_removed == 1


def test_a_missing_relay_leaves_the_removal_alone(owner: FakeViewer) -> None:
    owner._loupe_key_relay = None
    dispose_viewer_resources(owner)
    assert owner.relay_removed == 0


def test_the_calibration_timer_is_stopped_and_disconnected(owner: FakeViewer) -> None:
    timer = owner._calibration_ok_timer
    dispose_viewer_resources(owner)
    assert timer is not None
    assert timer.stopped == 1
    assert timer.disconnected == 1


def test_a_failing_timer_disconnect_does_not_abort(owner: FakeViewer) -> None:
    def boom() -> None:
        raise RuntimeError("no such signal")

    timer = FakeTimer()
    timer.timeout = SimpleNamespace(disconnect=boom)
    owner._calibration_ok_timer = timer
    dispose_viewer_resources(owner)
    assert timer.stopped == 1
    assert owner.undo_cleared == 1


def test_a_missing_timer_is_skipped(owner: FakeViewer) -> None:
    owner._calibration_ok_timer = None
    dispose_viewer_resources(owner)  # must not raise
    assert owner.undo_cleared == 1


def test_the_undo_redo_store_is_cleared(owner: FakeViewer) -> None:
    dispose_viewer_resources(owner)
    assert owner.undo_cleared == 1


def test_disposal_is_idempotent(owner: FakeViewer) -> None:
    dispose_viewer_resources(owner)
    owner._loupe_key_relay = None
    dispose_viewer_resources(owner)
    assert owner.calls == ["transport", "transport"]
    assert owner.undo_cleared == 2
