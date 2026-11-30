"""Unit tests for the caliper line pen refresh (seam 66).

``presentation.viewer.caliper_pens`` re-paints the active linear caliper
line and marker with the base caliper color, the persistent measurement
graphics and the calibration line/marker with the Doppler variant, and
skips every optional item that is absent.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation import dark_theme

from echo_personal_tool.presentation.viewer import caliper_pens

pytestmark = pytest.mark.gui


class FakePenItem:
    def __init__(self, name: str) -> None:
        self.name = name
        self.pens: list = []

    def setPen(self, pen) -> None:
        self.pens.append(pen)


_TOKENS = dark_theme.get_theme_tokens()
BASE = _TOKENS["overlay.caliper"]
DOPPLER = _TOKENS["overlay.caliper.doppler"]


def _viewer(*, line=None, marker=None, persistent=None, cal_line=None, cal_marker=None):
    pens: list = []

    def _caliper_pen(color: str):
        pens.append(color)
        return f"pen-for({color})"

    v = SimpleNamespace(
        _caliper_pen=_caliper_pen,
        _linear_caliper_line_item=line,
        _linear_caliper_marker_item=marker,
        _persistent_linear_graphics=persistent if persistent is not None else [],
        _calibration_line_item=cal_line,
        _calibration_marker_item=cal_marker,
    )
    return v, pens


def test_the_active_caliper_line_and_marker_get_the_base_caliper_pen() -> None:
    line = FakePenItem("line")
    marker = FakePenItem("marker")
    v, pens = _viewer(line=line, marker=marker)
    caliper_pens.refresh_caliper_line_pens(v)
    assert pens == [BASE, BASE]
    assert line.pens == ["pen-for(" + BASE + ")"]
    assert marker.pens == ["pen-for(" + BASE + ")"]


def test_persistent_measurements_get_the_doppler_pen_on_all_three_items() -> None:
    line, start, end = FakePenItem("pline"), FakePenItem("pstart"), FakePenItem("pend")
    v, pens = _viewer(persistent=[(line, start, end)])
    caliper_pens.refresh_caliper_line_pens(v)
    assert pens == [DOPPLER]
    assert line.pens == start.pens == end.pens == ["pen-for(" + DOPPLER + ")"]


def test_the_calibration_line_and_marker_get_the_doppler_pen() -> None:
    cal_line = FakePenItem("calline")
    cal_marker = FakePenItem("calmarker")
    v, pens = _viewer(cal_line=cal_line, cal_marker=cal_marker)
    caliper_pens.refresh_caliper_line_pens(v)
    assert pens == [DOPPLER, DOPPLER]
    assert cal_line.pens == ["pen-for(" + DOPPLER + ")"]
    assert cal_marker.pens == ["pen-for(" + DOPPLER + ")"]


def test_missing_optional_items_are_skipped() -> None:
    v, pens = _viewer()
    caliper_pens.refresh_caliper_line_pens(v)
    assert pens == []


def test_pens_are_refreshed_for_every_persistent_measurement() -> None:
    first = (FakePenItem("l1"), FakePenItem("s1"), FakePenItem("e1"))
    second = (FakePenItem("l2"), FakePenItem("s2"), FakePenItem("e2"))
    v, _ = _viewer(persistent=[first, second])
    caliper_pens.refresh_caliper_line_pens(v)
    for item in (*first, *second):
        assert item.pens == ["pen-for(" + DOPPLER + ")"]
