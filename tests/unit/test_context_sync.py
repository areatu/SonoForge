"""Unit tests for the viewer context snapshot builder.

``viewer.context.sync_viewer_context`` rebuilds the explicit
``ViewerContext`` from the widget's current state and propagates it to the
QH-3 controllers; the widget keeps only a one-line delegate.  These tests
drive the builder on fakes, so the generation semantics, the degraded
snapshot logging and the two controller-propagation paths stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.viewer.context import (
    ViewerContext,
    ViewerPaneIdentity,
    sync_viewer_context,
)


class FakeView:
    def __init__(self, ranges: tuple[tuple[float, float], tuple[float, float]] | None = None) -> None:
        self._ranges = ranges

    def viewRange(self) -> tuple[tuple[float, float], tuple[float, float]]:
        if self._ranges is None:
            raise RuntimeError("no view yet")
        return self._ranges


class FakeGraphics:
    def __init__(self, vp: tuple[float, float] = (800.0, 600.0), ratio: float = 2.0) -> None:
        self._vp = vp
        self._ratio = ratio

    def viewport(self) -> SimpleNamespace:
        if self._vp is None:
            raise RuntimeError("no viewport")
        # QWidget.viewport().width()/height() are *methods* on real Qt.
        return SimpleNamespace(width=lambda: self._vp[0], height=lambda: self._vp[1])

    def devicePixelRatioF(self) -> float:
        return self._ratio


class SetContextController:
    def __init__(self) -> None:
        self.received: ViewerContext | None = None

    def set_context(self, ctx: ViewerContext) -> None:
        self.received = ctx


class AttrController:
    pass


def make_viewer(**attrs: object) -> SimpleNamespace:
    return SimpleNamespace(**attrs)


def test_first_sync_without_state_builds_defaults() -> None:
    owner = make_viewer(_current_state=None, _view=FakeView(), _graphics=FakeGraphics())
    ctx = sync_viewer_context(owner)
    assert ctx.identity == ViewerPaneIdentity()
    assert ctx.frame_index == 0
    assert ctx.total_frames == 0
    assert ctx.generation == 0
    assert owner._generation == 0
    assert ctx.view_transform.image_size is None
    assert ctx.view_transform.viewport_size == (800.0, 600.0)
    assert ctx.view_transform.device_pixel_ratio == 2.0
    assert owner._viewer_context is ctx


def test_identity_comes_from_instance() -> None:
    instance = SimpleNamespace(study_uid="st", sop_instance_uid="so", series_uid="se")
    owner = make_viewer(
        _current_state=SimpleNamespace(instance=instance, current_frame_index=7, total_frames=42),
        _view=FakeView(),
        _graphics=FakeGraphics(),
    )
    ctx = sync_viewer_context(owner)
    assert ctx.identity == ViewerPaneIdentity(study_uid="st", sop_instance_uid="so", series_uid="se")
    assert ctx.frame_index == 7
    assert ctx.total_frames == 42


def test_generation_bumps_on_source_change_and_stays_on_same_source() -> None:
    def owner_with_uid(uid: str) -> SimpleNamespace:
        return make_viewer(
            _current_state=SimpleNamespace(
                instance=SimpleNamespace(study_uid="st", sop_instance_uid=uid, series_uid="se"),
                current_frame_index=0,
                total_frames=1,
            ),
            _view=FakeView(),
            _graphics=FakeGraphics(),
        )

    owner = owner_with_uid("a")
    sync_viewer_context(owner)
    assert owner._generation == 0
    sync_viewer_context(owner_with_uid("a"))  # new widget, no prev context
    owner._current_state.instance.sop_instance_uid = "b"
    sync_viewer_context(owner)
    assert owner._generation == 1
    sync_viewer_context(owner)
    assert owner._generation == 1  # same source: no bump


def test_explicit_bump_generation_forces_increment() -> None:
    owner = make_viewer(_current_state=None, _view=FakeView(), _graphics=FakeGraphics())
    sync_viewer_context(owner, bump_generation=True)
    assert owner._generation == 1


def test_degraded_view_and_graphics_snapshot_without_raising() -> None:
    owner = make_viewer(_current_state=None, _view=FakeView(None), _graphics=FakeGraphics(vp=None))
    ctx = sync_viewer_context(owner)
    assert ctx.view_transform.view_range is None
    assert ctx.view_transform.viewport_size is None


def test_degraded_frame_shape_is_tolerated() -> None:
    class BrokenFrame:
        @property
        def shape(self) -> tuple[int, ...]:
            raise RuntimeError("freed buffer")

    owner = make_viewer(_current_state=None, _view=FakeView(), _graphics=FakeGraphics(), _current_frame=BrokenFrame())
    ctx = sync_viewer_context(owner)
    assert ctx.view_transform.image_size is None


def test_view_range_and_image_size_are_snapshotted() -> None:
    frame = __import__("numpy").zeros((120, 200), dtype="uint8")
    owner = make_viewer(
        _current_state=None,
        _view=FakeView(((0.0, 10.0), (0.0, 5.0))),
        _graphics=FakeGraphics(),
        _current_frame=frame,
    )
    ctx = sync_viewer_context(owner)
    assert ctx.view_transform.view_range == (0.0, 10.0, 0.0, 5.0)
    assert ctx.view_transform.image_size == (200, 120)


def test_pixel_spacing_callable_is_invoked() -> None:
    owner = make_viewer(
        _current_state=SimpleNamespace(
            instance=None,
            current_frame_index=0,
            total_frames=0,
            effective_pixel_spacing=lambda: (0.1, 0.1),
        ),
        _view=FakeView(),
        _graphics=FakeGraphics(),
    )
    ctx = sync_viewer_context(owner)
    assert ctx.pixel_spacing == (0.1, 0.1)


def test_context_propagates_to_controllers() -> None:
    setter = SetContextController()
    attr = AttrController()
    owner = make_viewer(
        _current_state=None,
        _view=FakeView(),
        _graphics=FakeGraphics(),
        _all_qh3_controllers=[setter, attr],
    )
    ctx = sync_viewer_context(owner)
    assert setter.received is ctx
    assert attr.context is ctx


def test_failing_controller_propagation_is_swallowed() -> None:
    class Broken:
        def set_context(self, ctx: ViewerContext) -> None:
            raise RuntimeError("controller gone")

    owner = make_viewer(
        _current_state=None,
        _view=FakeView(),
        _graphics=FakeGraphics(),
        _all_qh3_controllers=[Broken()],
    )
    ctx = sync_viewer_context(owner)  # must not raise
    assert ctx.generation == 0


def test_qt_not_needed_for_builder(monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ARG001
    """The builder is importable and callable without any Qt object."""
    owner = make_viewer(_current_state=None)
    ctx = sync_viewer_context(owner)
    assert isinstance(ctx, ViewerContext)
