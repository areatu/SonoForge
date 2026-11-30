"""Unit tests for the floating overlay label positioning (seam 40).

``presentation.viewer.overlay_labels`` repositions the frame-overlay banner
(centred for calibration notices, top-left otherwise), delegates the results
overlay to its controller, repositions the tags overlay and keeps the
view-recognition badge pinned to the top-right corner.  Pure fakes record
every geometry call — no real Qt widgets are needed.
"""

from __future__ import annotations

from types import SimpleNamespace

from echo_personal_tool.presentation.viewer.overlay_labels import (
    add_view_badge,
    position_overlay_labels,
    position_view_badge,
)


class Geo:
    def __init__(self, x: int, y: int, w: int, h: int) -> None:
        self._x, self._y, self._w, self._h = x, y, w, h

    def x(self) -> int:
        return self._x

    def y(self) -> int:
        return self._y

    def width(self) -> int:
        return self._w

    def height(self) -> int:
        return self._h


class FakeLabel:
    def __init__(self, *, visible: bool, w: int = 100, h: int = 20) -> None:
        self._visible = visible
        self._w, self._h = w, h
        self.moved: list[tuple[int, int]] = []
        self.sized = 0

    def isVisible(self) -> bool:
        return self._visible

    def adjustSize(self) -> None:
        self.sized += 1

    def width(self) -> int:
        return self._w

    def height(self) -> int:
        return self._h

    def move(self, x: int, y: int) -> None:
        self.moved.append((x, y))


class FakeBadge(FakeLabel):
    def __init__(self, visible: bool = True) -> None:
        super().__init__(visible=visible, w=60, h=18)
        self.raised = 0
        self.parent: object = None
        self.filters: list = []
        self.modes: list[bool] = []

    def setParent(self, obj: object) -> None:
        self.parent = obj

    def set_overlay_mode(self, flag: bool) -> None:
        self.modes.append(flag)

    def installEventFilter(self, obj: object) -> None:
        self.filters.append(obj)

    def raise_(self) -> None:
        self.raised += 1


def _viewer(**label_kwargs: object) -> SimpleNamespace:
    v = SimpleNamespace()
    v._graphics = SimpleNamespace(geometry=lambda: Geo(0, 0, 400, 300))
    v._overlay_label = FakeLabel(visible=bool(label_kwargs.get("overlay_visible", True)))
    v._frame_overlay_model = SimpleNamespace(
        is_calibration_prompt=lambda: bool(label_kwargs.get("prompt", False)),
        is_calibration_success=lambda: bool(label_kwargs.get("success", False)),
    )
    repositions: list[bool] = []
    v._results_overlay_controller = SimpleNamespace(
        reposition=lambda *, reposition_results: repositions.append(reposition_results)
    )
    v.repositions = repositions
    v.tags_overlay = SimpleNamespace(reposition=lambda: v.tags_calls.append(1))
    v.tags_calls: list[int] = []
    v._view_badge = label_kwargs.get("badge")
    v._positioning_view_badge = False
    v._ste_sensitivity = FakeLabel(visible=bool(label_kwargs.get("ste_visible", False)))
    v._position_ste_overlay = lambda: v.ste_positioned.append(1)
    v.ste_positioned: list[int] = []
    v._vessel_sensitivity = FakeLabel(visible=bool(label_kwargs.get("vessel_visible", False)))
    v._position_vessel_sensitivity_overlay = lambda: v.vessel_positioned.append(1)
    v.vessel_positioned: list[int] = []
    return v


def test_a_plain_banner_is_pinned_top_left() -> None:
    v = _viewer()
    position_overlay_labels(v)
    assert v._overlay_label.moved == [(8, 8)]
    assert v._overlay_label.sized == 1


def test_a_calibration_banner_is_centred_near_the_top() -> None:
    v = _viewer(prompt=True)
    position_overlay_labels(v)
    # (400-100)//2 = 150; 300//6 - 20//2 = 40
    assert v._overlay_label.moved == [(150, 40)]


def test_the_success_banner_is_centred_too() -> None:
    v = _viewer(success=True)
    position_overlay_labels(v)
    assert v._overlay_label.moved == [(150, 40)]


def test_a_hidden_banner_is_not_moved() -> None:
    v = _viewer(overlay_visible=False)
    position_overlay_labels(v)
    assert v._overlay_label.moved == []


def test_the_results_reposition_flag_is_forwarded() -> None:
    v = _viewer()
    position_overlay_labels(v, reposition_results=True)
    assert v.repositions == [True]


def test_the_tags_overlay_is_repositioned() -> None:
    v = _viewer()
    position_overlay_labels(v)
    assert v.tags_calls == [1]


def test_visible_sensitivity_panels_are_positioned() -> None:
    v = _viewer(ste_visible=True, vessel_visible=True)
    position_overlay_labels(v)
    assert v.ste_positioned == [1]
    assert v.vessel_positioned == [1]


def test_hidden_sensitivity_panels_are_skipped() -> None:
    v = _viewer()
    position_overlay_labels(v)
    assert v.ste_positioned == []
    assert v.vessel_positioned == []


def test_add_view_badge_mounts_and_positions_the_badge() -> None:
    v = _viewer(badge=None)
    badge = FakeBadge()
    add_view_badge(v, badge)
    assert badge.parent is v
    assert badge.modes == [True]
    assert badge.filters == [v]
    assert v._view_badge is badge
    # (400-60-8)=332, y=8
    assert badge.moved == [(332, 8)]
    assert badge.raised == 1


def test_a_badge_without_the_overlay_mode_setter_is_still_mounted() -> None:
    v = _viewer(badge=None)
    badge = FakeBadge()
    badge.set_overlay_mode = None  # present but not callable → skipped
    add_view_badge(v, badge)
    assert badge.modes == []  # the optional setter was skipped, not called
    assert badge.filters == [v]


def test_a_hidden_badge_is_not_moved() -> None:
    v = _viewer(badge=FakeBadge(visible=False))
    position_view_badge(v)
    badge = v._view_badge
    assert badge.moved == []


def test_a_zero_sized_graphics_area_is_skipped() -> None:
    v = _viewer(badge=FakeBadge())
    v._graphics = SimpleNamespace(geometry=lambda: Geo(0, 0, 0, 0))
    position_view_badge(v)
    assert v._view_badge.moved == []


def test_a_missing_graphics_attribute_is_skipped() -> None:
    v = _viewer(badge=FakeBadge())
    del v._graphics
    position_view_badge(v)
    assert v._view_badge.moved == []  # nothing to position against


def test_reentrancy_is_guarded() -> None:
    v = _viewer(badge=FakeBadge())

    def recursive_move(x: int, y: int) -> None:
        position_view_badge(v)

    v._view_badge.move = recursive_move
    position_view_badge(v)
    assert v._view_badge.raised == 1  # the inner call bailed out via the guard
