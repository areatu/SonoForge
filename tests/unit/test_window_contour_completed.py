"""Unit tests for the contour-completed pipeline (seam 69).

``presentation.window.contour_completed`` reacts to a finished viewer
contour: completes the training archive, fans out by chamber (AREA/VOL
comparisons or planimeter, LV ED→ES arming, LA/RA ES volume lines, RV FAC
two-beat flow) and refreshes the frame and results overlays.  The
formatters are monkeypatched at their source modules (the handler imports
them locally), ``tr`` is stubbed to a deterministic ``TR[key]`` form, and
every consumer is a recorder.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.window import contour_completed

pytestmark = pytest.mark.gui


def _contour(chamber: str, phase: str = "ED", view: str = "A4C", *, source: str = "manual", open_arc: bool = True):
    annulus = ((0.0, 0.0), (10.0, 0.0)) if open_arc else None
    return Contour(
        phase=phase,
        view=view,
        chamber=chamber,
        points=[(1.0, 1.0), (5.0, 1.0), (5.0, 5.0)],
        source=source,
        mitral_annulus=annulus,
    )


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _entries(log: list, name: str) -> list:
    return [entry for entry in log if entry[0] == name]


class FakeViewer:
    def __init__(self, *, comparison_kind=None, protocol_active: bool = True) -> None:
        self.log: list = []
        self.contours = _recorder(self.log, "contours", [])
        self._comparison_state = SimpleNamespace(kind=comparison_kind)
        self._handle_area_compare_contour = _recorder(self.log, "area_compare")
        self._handle_stenosis_area_contour = _recorder(self.log, "stenosis_area")
        self._refresh_frame_overlays = _recorder(self.log, "refresh_overlays")
        self.is_protocol_active = lambda: protocol_active
        self.current_state = _recorder(self.log, "current_state", None)
        self.arm_next_contour = _recorder(self.log, "arm_next_contour")


class FakeWindow:
    def __init__(self, v: FakeViewer, *, pixel_spacing=None, measurement_snapshot=None) -> None:
        self.log: list = []
        self._viewer = v
        self._controller = SimpleNamespace(
            state_manager=SimpleNamespace(
                snapshot=SimpleNamespace(
                    measurement_snapshot=measurement_snapshot,
                    effective_pixel_spacing=pixel_spacing,
                )
            ),
            compute_overlay_snapshot=_recorder(self.log, "compute_overlay_snapshot", None),
        )
        self._tool_panel = SimpleNamespace(
            measure=SimpleNamespace(
                highlight_action=_recorder(self.log, "highlight_action"),
                clear_action_highlight=_recorder(self.log, "clear_action_highlight"),
            )
        )
        self._show_status = _recorder(self.log, "show_status")
        self._sync_results_overlay = _recorder(self.log, "sync_results_overlay")
        self._lav_bi_active = False
        self._rv_fac_awaiting_es = False


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    archive_calls: list = []
    monkeypatch.setattr(contour_completed, "spacing_for_points", lambda _state, _points: (0.8, True))
    monkeypatch.setattr(contour_completed, "complete_archive", _recorder(archive_calls, "complete_archive"))
    monkeypatch.setattr(contour_completed, "_archive_calls", archive_calls, raising=False)
    monkeypatch.setattr(contour_completed, "shortcut_label", lambda _sid, **_kw: "KEY")
    monkeypatch.setattr(contour_completed, "chamber_volume_status_lines", lambda _s, **_kw: ("vol-line",))
    monkeypatch.setattr(contour_completed, "_fmt", lambda _id, value, unit=None: f"{value:.0f}")

    def _tr(key: str, **kw) -> str:
        parts = [f"TR[{key}]"] + [f"{k}={v}" for k, v in kw.items()]
        return "|".join(parts)

    monkeypatch.setattr(contour_completed, "tr", _tr)
    monkeypatch.setattr(
        "echo_personal_tool.domain.services.planimeter_formatter.format_planimeter_overlay_line",
        lambda _c, _s, **_kw: "PLANIMETER-LINE",
    )
    monkeypatch.setattr(
        "echo_personal_tool.domain.calculations.lvef_simpson.format_contour_overlay",
        lambda _c, _s, **_kw: "SIMPSON-LINE",
    )
    monkeypatch.setattr(
        "echo_personal_tool.domain.calculations.rv_fac.format_rv_area_overlay_line",
        lambda _c, _s, **_kw: "RV-LINE",
    )


def test_a_non_contour_payload_is_ignored() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    contour_completed.on_contour_completed(w, "not-a-contour")
    assert contour_completed._archive_calls == []
    assert w.log == [] and v.log == []


def test_an_unknown_chamber_only_completes_the_archive() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    contour_completed.on_contour_completed(w, _contour("aorta"))
    assert _entries(v.log, "refresh_overlays") == []
    assert w.log == []


def test_area_contour_in_an_area_comparison_goes_to_the_compare_handler() -> None:
    v = FakeViewer(comparison_kind="area")
    w = FakeWindow(v)
    contour = _contour("area")
    contour_completed.on_contour_completed(w, contour)
    assert ("area_compare", (contour,), {}) in v.log
    assert _entries(v.log, "refresh_overlays") == []  # early return after sync
    assert ("sync_results_overlay", (w._controller.state_manager.snapshot,), {}) in w.log


def test_area_contour_in_a_stenosis_comparison_goes_to_the_stenosis_handler() -> None:
    v = FakeViewer(comparison_kind="stenosis_area")
    w = FakeWindow(v)
    contour = _contour("vol")
    contour_completed.on_contour_completed(w, contour)
    assert ("stenosis_area", (contour,), {}) in v.log
    assert _entries(v.log, "area_compare") == []


def test_a_plain_area_contour_publishes_the_planimeter_line() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    contour_completed.on_contour_completed(w, _contour("area"))
    assert ("show_status", ("TR[status.ready_done]|line=PLANIMETER-LINE",), {}) in w.log
    assert ("refresh_overlays", (), {}) in v.log  # the AREA branch calls it without kwargs
    assert ("sync_results_overlay", (w._controller.state_manager.snapshot,), {}) in w.log


def test_a_closed_lv_arc_returns_without_a_status_line() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    contour_completed.on_contour_completed(w, _contour("LV", open_arc=False))
    assert w.log == []


def test_lv_ed_manual_arms_the_es_contour_of_the_same_view() -> None:
    v = FakeViewer(protocol_active=False)
    w = FakeWindow(v)
    contour_completed.on_contour_completed(w, _contour("LV", "ED", "A2C"))
    assert (
        "highlight_action",
        (contour_completed.MeasurementAction.MANUAL_SIMPSON,),
        {"view": "A2C", "phase": "ES"},
    ) in w.log
    assert (
        "arm_next_contour",
        (),
        {"chamber": "LV", "view": "A2C", "phase": "ES", "model": False},
    ) in v.log
    assert any("TR[status.next_click_es]" in str(entry) for entry in w.log)


def test_lv_ed_model_source_uses_the_mbs_flow() -> None:
    v = FakeViewer(protocol_active=False)
    w = FakeWindow(v)
    contour_completed.on_contour_completed(w, _contour("LV", "ED", source="model"))
    assert (
        "highlight_action",
        (contour_completed.MeasurementAction.MBS_SIMPSON,),
        {"view": "A4C", "phase": "ES"},
    ) in w.log
    assert (
        "arm_next_contour",
        (),
        {"chamber": "LV", "view": "A4C", "phase": "ES", "model": True},
    ) in v.log


def test_lv_ed_without_calibration_appends_the_no_spacing_hint() -> None:
    v = FakeViewer(protocol_active=True)
    w = FakeWindow(v)
    contour_completed.on_contour_completed(w, _contour("LV", "ED"))
    assert _entries(v.log, "arm_next_contour") == []
    assert any("lv_no_pixel_spacing" in str(entry) for entry in w.log)


def test_lv_es_clears_the_action_highlight() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    contour_completed.on_contour_completed(w, _contour("LV", "ES"))
    assert ("clear_action_highlight", (), {}) in w.log
    assert ("refresh_overlays", (), {"extra_lines": ()}) in v.log


def test_la_es_with_the_biplane_flow_highlights_lav_bi() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    w._lav_bi_active = True
    contour_completed.on_contour_completed(w, _contour("LA", "ES", "A4C"))
    assert ("highlight_action", (contour_completed.MeasurementAction.LAV_BI,), {}) in w.log
    assert w._lav_bi_active is True
    assert any("TR[status.lavbi_go_2c]" in str(entry) for entry in v.log)


def test_la_es_a2c_clears_the_biplane_flow() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    w._lav_bi_active = True
    contour_completed.on_contour_completed(w, _contour("LA", "ES", "A2C"))
    assert ("clear_action_highlight", (), {}) in w.log
    assert w._lav_bi_active is False


def test_ra_es_appends_the_chamber_volume_lines() -> None:
    v = FakeViewer()
    w = FakeWindow(v, measurement_snapshot="snap")
    contour_completed.on_contour_completed(w, _contour("RA", "ES"))
    assert ("show_status", ("SIMPSON-LINE",), {}) in w.log
    assert ("refresh_overlays", (), {"extra_lines": ("vol-line",)}) in v.log
    assert ("sync_results_overlay", (w._controller.state_manager.snapshot,), {}) in w.log


def test_rv_ed_arms_the_fac_es_beat() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    contour_completed.on_contour_completed(w, _contour("RV", "ED"))
    assert w._rv_fac_awaiting_es is True
    assert ("highlight_action", (contour_completed.MeasurementAction.RV_FAC,), {}) in w.log
    assert any("TR[status.press_fac]" in str(entry) for entry in v.log)


def test_rv_es_clears_the_fac_flow_and_reports_the_percent() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    w._rv_fac_awaiting_es = True
    overlay = SimpleNamespace(rv_fac_percent=42.0)
    w._controller.compute_overlay_snapshot = _recorder(w.log, "compute_overlay_snapshot", overlay)
    contour_completed.on_contour_completed(w, _contour("RV", "ES"))
    assert w._rv_fac_awaiting_es is False
    assert ("clear_action_highlight", (), {}) in w.log
    assert any("FAC" in str(entry) for entry in v.log)
