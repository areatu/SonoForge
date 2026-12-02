"""Regression tests for the 4 UI & clinical workflow issues:

1. Demo Anatomy («Демонстрационная анатомия»): real viewport double-click on
   contour border / zone / pill edits label; smoothing slider 0..4 goes from
   exact zero smoothing (0) to monotonically stronger noise-free smoothing (4).
2. Unified search: top inline command field is hidden; right-panel search finds
   tools across all modes (e.g. Area while in Doppler) case-insensitively.
3. Radial context menu: friendly annular rendering & wrapping for all catalog
   tools; «Ещё…» opens per-mode 7-tool customization for 2D, M, Doppler, US.
4. Non-anatomical M-mode sequential LV: finishing LVPWd in «ЛЖ-диастола» on a
   single-frame M-mode strip immediately activates vertical «КСР ЛЖ» on the
   same frame without frame-gate blocking or extra clicks.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt, QThreadPool
from PySide6.QtGui import QFont, QFontMetricsF, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QGraphicsPathItem,
    QGraphicsView,
    QLineEdit,
    QListWidget,
)

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.application.localization import get_language, set_language
from echo_personal_tool.application.prepared_anatomy import (
    parse_annotation,
    smooth_closed_contour,
    update_shape_label,
)
from echo_personal_tool.domain.measurement_catalog import CATALOG
from echo_personal_tool.domain.models.doppler_roi import DopplerSpectrogramRoi
from echo_personal_tool.domain.models.frame_panels import MmodeCalibrationState
from echo_personal_tool.domain.models.metadata import InstanceMetadata
from echo_personal_tool.domain.study_profiles import STUDY_PROFILE_ABDOMEN, STUDY_PROFILE_ECHO
from echo_personal_tool.domain.tool_panel_view import RADIAL_MODES
from echo_personal_tool.infrastructure.user_preferences import default_user_preferences
from echo_personal_tool.presentation.main_window import MainWindow
from echo_personal_tool.presentation.prepared_anatomy_layer import (
    PreparedAnatomyLayer,
    TeachingZoneLabelItem,
)
from echo_personal_tool.presentation.radial_menu import (
    SECTOR_LABEL_MAX_LINES,
    SECTOR_LABEL_MAX_WIDTH,
    SHOW_DELAY_MS,
    RadialMenu,
    RadialMenuController,
    format_sector_label,
)
from echo_personal_tool.presentation.radial_menu_settings_dialog import (
    RadialMenuSettingsDialog,
    apply_radial_layout_to_window,
    resolve_window_radial_context,
    window_layout_v3,
)
from echo_personal_tool.presentation.system_bar import SystemBar
from echo_personal_tool.presentation.tool_panel import ToolPanel
from echo_personal_tool.presentation.tool_panel_v2.panel import ToolPanelV2
from echo_personal_tool.presentation.viewer_widget import ViewerWidget
from echo_personal_tool.presentation.window_chrome.title_bar import WindowTitleBar

pytestmark = pytest.mark.gui


def _make_calibrated_viewer(qtbot, tmp_path: Path) -> ViewerWidget:
    dummy = tmp_path / "demo.dcm"
    dummy.write_bytes(b"demo")
    inst = InstanceMetadata(
        sop_instance_uid="1.2.840.10008.demo.1",
        series_uid="1.2.840.10008.ser.1",
        modality="US",
        number_of_frames=1,
        pixel_spacing=(0.2, 0.2),
        frame_time_ms=33.3,
        series_description="Demo",
        path=dummy,
        media_format="dicom",
    )
    viewer = ViewerWidget()
    qtbot.addWidget(viewer)
    viewer.resize(320, 240)
    viewer.show()
    from echo_personal_tool.domain.models.viewer_state import ViewerState

    viewer.show_frame(np.zeros((240, 320), dtype=np.uint8))
    viewer.set_state(
        ViewerState(
            instance=inst,
            current_frame_index=0,
            total_frames=1,
            frame_time_ms=33.3,
            is_playing=False,
        )
    )
    QApplication.processEvents()
    return viewer


def _bending_energy(pts: tuple[tuple[float, float], ...] | list[tuple[float, float]]) -> float:
    arr = np.asarray(pts, dtype=np.float64)
    d2 = np.roll(arr, -1, axis=0) - 2.0 * arr + np.roll(arr, 1, axis=0)
    closed = np.vstack([arr, arr[:1]])
    ds = float(np.mean(np.hypot(*np.diff(closed, axis=0).T)))
    return float(np.mean(np.sum((d2 / (ds**2)) ** 2, axis=1)))


def _make_window(qtbot, monkeypatch: pytest.MonkeyPatch) -> tuple[MainWindow, AppController]:
    monkeypatch.setattr(QThreadPool, "start", lambda *_a, **_kw: None)
    monkeypatch.setattr("echo_personal_tool.presentation.main_window.save_user_preferences", lambda *_a, **_kw: None)
    prefs = default_user_preferences()
    ctrl = AppController()
    win = MainWindow(controller=ctrl, user_preferences=prefs)
    qtbot.addWidget(win)
    return win, ctrl


def test_issue_1_demo_anatomy_viewport_double_click_and_monotonic_smoothing(qtbot, tmp_path: Path) -> None:
    prev_lang = get_language()
    try:
        set_language("ru")
        noisy = [
            (
                0.5 + (0.28 + 0.025 * math.sin(19 * th) + 0.015 * math.cos(37 * th)) * math.cos(th),
                0.5 + (0.24 + 0.025 * math.cos(23 * th) + 0.015 * math.sin(41 * th)) * math.sin(th),
            )
            for th in np.linspace(0.0, 2.0 * math.pi, 320, endpoint=False)
        ]
        assert smooth_closed_contour(noisy, 0) == tuple((float(x), float(y)) for x, y in noisy)
        energies = [_bending_energy(smooth_closed_contour(noisy, lvl)) for lvl in range(5)]
        assert energies[0] > energies[1] > energies[2] > energies[3] > energies[4]

        viewer = _make_calibrated_viewer(qtbot, tmp_path)
        layer = PreparedAnatomyLayer(viewer)
        layer.annotation = parse_annotation(
            {
                "version": 1,
                "source_sha256": hashlib.sha256(b"demo").hexdigest(),
                "width": 320,
                "height": 240,
                "view": "A4C",
                "position": "other",
                "frames": {"0": [{"id": "lv", "points": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]}]},
            }
        )
        layer.fill_alpha = 0
        layer.smoothing_level = 3

        def _apply_edit(frame_idx: int, structure: str, new_lbl: str | None) -> None:
            assert layer.annotation is not None
            layer.annotation = update_shape_label(layer.annotation, frame_idx, structure, new_lbl)
            layer.render(frame_idx, (240, 320))

        layer.on_label_edited = _apply_edit
        layer.render(0, (240, 320))

        gfx = viewer.findChild(QGraphicsView)
        assert gfx is not None
        vp = gfx.viewport()

        # Map a point directly on the contour stroke border (+3 px outside interior)
        contour_items = [
            it for it in gfx.scene().items() if isinstance(it, QGraphicsPathItem) and not it.path().isEmpty()
        ]
        assert contour_items
        contour_item = contour_items[0]
        raw_pt = contour_item.path().pointAtPercent(0.5)
        border_scene_pt = contour_item.mapToScene(QPointF(raw_pt.x(), raw_pt.y() + 2.0))
        border_vp_pt = gfx.mapFromScene(border_scene_pt)
        layer.label_prompt_fn = lambda *_a, **_kw: (True, "ЛЖ (контур)")
        QTest.mouseDClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, border_vp_pt)
        QApplication.processEvents()

        items = [it for it in gfx.scene().items() if isinstance(it, TeachingZoneLabelItem)]
        assert [it.text() for it in items] == ["ЛЖ (контур)"]

        # While a measurement tool is active, double-click does NOT hijack into label editing
        viewer.start_linear_caliper_for("Dist1")
        layer.label_prompt_fn = lambda *_a, **_kw: (True, "НЕ ДОЛЖНО")
        QTest.mouseDClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, border_vp_pt)
        QApplication.processEvents()
        items_after = [it for it in gfx.scene().items() if isinstance(it, TeachingZoneLabelItem)]
        assert [it.text() for it in items_after] == ["ЛЖ (контур)"]
    finally:
        set_language(prev_lang)


def test_issue_2_single_search_bar_and_cross_mode_case_insensitive_search(
    qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    prev_lang = get_language()
    win, ctrl = _make_window(qtbot, monkeypatch)
    try:
        set_language("ru")
        win.show()
        QApplication.processEvents()

        title_bar = win.findChild(WindowTitleBar)
        viewer = win.findChild(ViewerWidget)
        v2 = win.findChild(ToolPanelV2)
        assert title_bar is not None and viewer is not None and v2 is not None

        # Top inline command search bar is hidden in WindowTitleBar
        assert title_bar.command_field.isHidden()

        # Switch panel to Doppler mode and load a frame with an armed Doppler peak tool
        viewer.show_frame(np.zeros((240, 320), dtype=np.uint8))
        viewer.doppler.set_tool_mode("peak", peak_label="E")
        v2.set_view_context("doppler", "cw")

        search_box = v2.findChild(QLineEdit, "panelSearch")
        results_list = v2.findChild(QListWidget, "panelSearchResults")
        assert search_box is not None and results_list is not None

        for query in ("площадь", "ПЛОЩАДЬ", "Площадь", "area", "AREA", "Gkjoflm"):
            search_box.setText(query)
            ids = [results_list.item(row).data(Qt.ItemDataRole.UserRole) for row in range(results_list.count())]
            assert "tool.area" in ids, f"Area tool missing in Doppler search for {query!r}"

        # Activating Area from Doppler search cancels Doppler peak tool and starts Area contour
        search_box.setText("ПЛОЩАДЬ")
        for row in range(results_list.count()):
            it = results_list.item(row)
            if it.data(Qt.ItemDataRole.UserRole) == "tool.area":
                results_list.itemClicked.emit(it)
                break
        assert viewer.doppler.get_tool_mode() == "none"
        assert viewer.is_contour_mode_active
    finally:
        ctrl.measurement_persistence.close()
        set_language(prev_lang)


def test_issue_3_radial_menu_wrapping_glow_and_four_mode_customization(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    prev_lang = get_language()
    win, ctrl = _make_window(qtbot, monkeypatch)
    try:
        set_language("ru")
        base_font = QFont(QApplication.font())
        for lang in ("ru", "en"):
            for tid, spec in CATALOG.items():
                fnt, lines = format_sector_label(spec.label(lang).short, base_font, hovered=True)
                metrics = QFontMetricsF(fnt)
                widest = max(metrics.horizontalAdvance(line) for line in lines)
                assert len(lines) <= SECTOR_LABEL_MAX_LINES, f"{tid} ({lang})"
                assert widest <= SECTOR_LABEL_MAX_WIDTH + 1.0, f"{tid} ({lang})"

        wheel = RadialMenu(QPointF(200.0, 200.0), [("mmode.anatomic", "Анатомический М-режим")])
        wheel.set_pointer(QPointF(200.0, 80.0))
        img = QImage(wheel.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        wheel.render(img)
        wheel.close()

        calls: list[str] = []
        rctrl = RadialMenuController(
            sectors=lambda: (("tool.caliper", "Калипер"),),
            on_tool=lambda tid: calls.append(f"tool:{tid}"),
            on_more=lambda: calls.append("more"),
            on_configure=lambda: calls.append("configure"),
        )
        rctrl.on_right_press(QPointF(300.0, 300.0))
        rctrl.on_right_release(QPointF(300.0, 300.0))
        assert calls == ["more"]

        calls.clear()
        rctrl.on_right_press(QPointF(300.0, 300.0))
        qtbot.wait(SHOW_DELAY_MS + 80)
        assert rctrl.menu is not None
        rctrl.menu.select_sector(7)  # Sector 8 («Ещё…»)
        assert calls == ["configure"]

        custom_by_mode: dict[str, tuple[str, ...]] = {
            "2d": ("tool.caliper", "tool.area", "tool.volume", "lv.linear_ed", "lv.lvesd", "av.d", "la.ap"),
            "m": (
                "lv.linear_ed.m",
                "lv.lvesd.m",
                "mmode.caliper",
                "mmode.time_hr",
                "rv.tapse",
                "ivc.d_exp",
                "ivc.d_insp",
            ),
            "doppler": ("mv.e", "mv.a", "mv.dt", "av.vmax", "av.vti", "tr.vmax", "lvot.vti"),
            "us": (
                "tool.area",
                "tool.caliper",
                "tool.organ_volume",
                "liver.llt",
                "liver.rlt",
                "kidney.right_length",
                "thyroid.isthmus",
            ),
        }
        dlg = RadialMenuSettingsDialog(window_layout_v3(win), initial_mode="us")
        qtbot.addWidget(dlg)
        assert set(RADIAL_MODES) == {"2d", "m", "doppler", "us"}
        for mode, tool_ids in custom_by_mode.items():
            dlg.set_mode(mode)
            dlg.set_mode_tools(mode, tool_ids)
            assert dlg.mode_tools(mode) == tool_ids
        dlg.accept()
        dlg._on_save()
        assert dlg.result() == QDialog.DialogCode.Accepted
        saved_layout = dlg.result_layout()
        assert saved_layout is not None
        apply_radial_layout_to_window(win, saved_layout)

        sys_bar = win.findChild(SystemBar)
        tool_panel = win.findChild(ToolPanel)
        assert sys_bar is not None and tool_panel is not None

        sys_bar.study_profile_changed.emit(STUDY_PROFILE_ECHO)
        tool_panel.set_view_context("2d", None)
        assert resolve_window_radial_context(win) == "2d"
        assert tool_panel.radial_sectors(resolve_window_radial_context(win))[:7] == custom_by_mode["2d"]

        sys_bar.study_profile_changed.emit(STUDY_PROFILE_ABDOMEN)
        tool_panel.set_view_context("2d", None)
        assert resolve_window_radial_context(win) == "us"
        assert tool_panel.radial_sectors(resolve_window_radial_context(win))[:7] == custom_by_mode["us"]

        tool_panel.set_view_context("m", None)
        assert resolve_window_radial_context(win) == "m"
        assert tool_panel.radial_sectors(resolve_window_radial_context(win))[:7] == custom_by_mode["m"]

        tool_panel.set_view_context("doppler", "cw")
        assert resolve_window_radial_context(win) == "doppler"
        assert tool_panel.radial_sectors(resolve_window_radial_context(win))[:7] == custom_by_mode["doppler"]
    finally:
        ctrl.measurement_persistence.close()
        set_language(prev_lang)


def test_issue_4_mmode_sequential_lv_diastole_activates_lvesd_on_same_frame(
    qtbot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    prev_lang = get_language()
    win, ctrl = _make_window(qtbot, monkeypatch)
    try:
        set_language("ru")
        win.resize(1100, 720)
        win.show()
        QApplication.processEvents()

        viewer = win.findChild(ViewerWidget)
        tool_panel = win.findChild(ToolPanel)
        assert viewer is not None and tool_panel is not None

        dcm_path = tmp_path / "11.dcm"
        dcm_path.write_bytes(b"mmode")
        inst = InstanceMetadata(
            sop_instance_uid="1.2.840.10008.mmode.11",
            series_uid="1.2.840.10008.mmode.ser",
            modality="US",
            number_of_frames=1,
            pixel_spacing=None,
            frame_time_ms=None,
            series_description="M-mode sweep",
            path=dcm_path,
            media_format="dicom",
            clip_mode="mmode",
        )
        ctrl.state_manager.set_instance(inst, total_frames=1, frame_time_ms=None)
        viewer.show_frame(np.zeros((300, 400), dtype=np.uint8))
        viewer.set_state(ctrl.state_manager.snapshot)
        viewer.mmode.apply_calibration_state(
            MmodeCalibrationState(
                roi=DopplerSpectrogramRoi(x0=0, y0=0, width=400, height=300),
                vertical_mm_per_pixel=0.5,
                horizontal_ms_per_pixel=4.0,
                from_dicom_tags=True,
                depth_from_dicom_tags=True,
                time_from_dicom_tags=True,
            )
        )
        tool_panel.set_view_context("m", None)

        recorded: list[Any] = []
        viewer.linear_measurements_changed.connect(recorded.append)

        # Start M-mode LV-diastole («ЛЖ-диастола»: IVSd -> LVEDD -> LVPWd)
        tool_panel.activate_tool("lv.linear_ed.m")
        assert viewer.is_linear_caliper_active
        assert viewer.last_caliper_sequence() == ("IVSd", "LVEDD", "LVPWd")

        gfx = viewer.findChild(QGraphicsView)
        assert gfx is not None
        vp = gfx.viewport()

        def _click_scene(x: float, y: float) -> None:
            vp_pt = gfx.mapFromScene(QPointF(x, y))
            QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vp_pt)
            QApplication.processEvents()

        # 4 clicks complete IVSd (20 px = 10 mm), LVEDD (100 px = 50 mm), LVPWd (20 px = 10 mm)
        _click_scene(120.0, 60.0)
        _click_scene(120.0, 80.0)
        _click_scene(120.0, 180.0)
        _click_scene(120.0, 200.0)

        # Immediately after LVPWd finishes: NO frame-gate, LVESD is already active on the SAME frame!
        assert viewer.armed_next() is None
        assert viewer.armed_next_waits_for_another_frame() is False
        assert viewer.is_linear_caliper_active is True
        assert viewer.last_caliper_sequence() == ("LVESD",)

        # Next 2 clicks at the systolic trough on the SAME frame place LVESD (64 px = 32 mm)
        _click_scene(210.0, 88.0)
        _click_scene(210.0, 152.0)

        assert viewer.is_linear_caliper_active is False
        assert recorded
        by_label = {str(m.label): m.millimeter_length for m in recorded[-1]}
        assert by_label["IVSd"] > 0.0
        assert by_label["LVEDD"] / by_label["IVSd"] == pytest.approx(5.0, abs=0.05)
        assert by_label["LVPWd"] / by_label["IVSd"] == pytest.approx(1.0, abs=0.05)
        assert by_label["LVESD"] / by_label["IVSd"] == pytest.approx(3.2, abs=0.05)
    finally:
        ctrl.measurement_persistence.close()
        set_language(prev_lang)
