"""Offscreen PySide6 widget regression tests for the 10 user-reported issues."""

from __future__ import annotations

import ctypes
import hashlib
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pydicom
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt, QThreadPool
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QGraphicsView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QWidget,
)

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.application.localization import get_language, set_language, tr
from echo_personal_tool.application.prepared_anatomy import parse_annotation, update_shape_label
from echo_personal_tool.application.study_measurement_session import StudyMeasurementSessionStore
from echo_personal_tool.domain.models import (
    InstanceMetadata,
    LinearMeasurement,
    SeriesMetadata,
    StudyMetadata,
    ViewerState,
)
from echo_personal_tool.domain.models.orthanc import (
    SeriesInfo,
    StudyEnrichment,
    StudyInfo,
    StudyStatistics,
)
from echo_personal_tool.infrastructure.orthanc_cache import OrthancSessionCache
from echo_personal_tool.presentation.dicom_tag_inspector_widget import DicomTagInspectorWidget
from echo_personal_tool.presentation.orthanc_study_delegate import checkbox_rect
from echo_personal_tool.presentation.orthanc_study_dialog import OrthancStudyDialog
from echo_personal_tool.presentation.pacs_title_bar import build_pacs_title_bar
from echo_personal_tool.presentation.prepared_anatomy_controls import PreparedAnatomyControls
from echo_personal_tool.presentation.prepared_anatomy_layer import (
    PreparedAnatomyLayer,
    TeachingZoneLabelItem,
    ZoneLabelEditDialog,
)
from echo_personal_tool.presentation.styled_dialogs import _attach_recents_bar, _style_dialog
from echo_personal_tool.presentation.system_bar import SystemBar
from echo_personal_tool.presentation.viewer_widget import ViewerWidget
from echo_personal_tool.presentation.window.start_page_recents import refresh_start_page_recents
from echo_personal_tool.presentation.window_chrome.win32_chrome import (
    MSG,
    WM_NCACTIVATE,
    WM_NCCALCSIZE,
    Win32Chrome,
)
from tests.unit.mmode_fakes import FakeMModeViewer

pytestmark = pytest.mark.gui


def _set_calibrated_frame(viewer: ViewerWidget, frame: np.ndarray, tmp_path: Path) -> None:
    inst = InstanceMetadata(
        sop_instance_uid="1.2.3.4",
        series_uid="1.2.3",
        modality="US",
        number_of_frames=1,
        pixel_spacing=(0.2, 0.2),
        frame_time_ms=33.0,
        series_description="2D",
        path=tmp_path / "inst.dcm",
    )
    viewer.set_state(
        ViewerState(
            instance=inst,
            current_frame_index=0,
            total_frames=1,
            frame_time_ms=33.0,
            is_playing=False,
        )
    )
    viewer.show_frame(frame)


def _send_mouse_move(
    widget: QWidget,
    pos: QPoint,
    *,
    buttons: Qt.MouseButton = Qt.MouseButton.NoButton,
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> None:
    """Deliver a deterministic in-process MouseMove without X11 XWarpPointer races across xdist workers."""
    ev = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(pos),
        QPointF(widget.mapToGlobal(pos)),
        Qt.MouseButton.NoButton,
        buttons,
        modifiers,
    )
    QApplication.sendEvent(widget, ev)


def test_issue_1_generic_dist_crosshair_stays_armed_and_shared_endpoints_drag_independently(
    qtbot, tmp_path: Path
) -> None:
    viewer = ViewerWidget()
    qtbot.addWidget(viewer)
    viewer.resize(500, 400)
    viewer.show()
    frame = np.zeros((300, 400), dtype=np.uint8)
    _set_calibrated_frame(viewer, frame, tmp_path)
    QApplication.processEvents()

    gfx = viewer.findChild(QGraphicsView)
    assert gfx is not None
    viewport = gfx.viewport()

    # 1) Generic Dist caliper stays armed with CrossCursor during movement and after placement.
    viewer.activate_generic_dist_caliper()
    assert viewer.is_linear_caliper_active
    assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor

    latest_measurements: list[tuple[LinearMeasurement, ...]] = []
    viewer.linear_measurements_changed.connect(lambda items: latest_measurements.append(tuple(items)))
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(120, 120))
    _send_mouse_move(viewport, QPoint(220, 120))
    assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(220, 120))
    _send_mouse_move(viewport, QPoint(80, 260))
    QApplication.processEvents()
    assert latest_measurements and any(m.label.startswith("Dist") for m in latest_measurements[-1])
    assert viewer.is_linear_caliper_active
    assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    viewer.cancel_active_tool()

    # 2) Shared endpoint between IVSd and LVEDD: placing LVEDD's second endpoint right onto IVSd's
    # endpoint succeeds (not swallowed by IVSd's handle/line), dragging without Shift moves BOTH
    # linked endpoints together cleanly, and holding Shift unlinks to move ONLY the selected caliper.
    shared_pt = QPoint(200, 180)
    viewer.start_linear_caliper_for("IVSd")
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(150, 180))
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, shared_pt)
    QApplication.processEvents()

    viewer.start_linear_caliper_for("LVEDD")
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(300, 180))
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, shared_pt)
    QApplication.processEvents()

    by_label_before = {m.label: m.millimeter_length for m in latest_measurements[-1]}
    assert "IVSd" in by_label_before and "LVEDD" in by_label_before
    ivsd_before = by_label_before["IVSd"]
    lvedd_before = by_label_before["LVEDD"]

    # Default drag on shared endpoint -> moves both linked septum endpoints together!
    moved_pt = QPoint(215, 180)
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, shared_pt)
    _send_mouse_move(viewport, moved_pt, buttons=Qt.MouseButton.LeftButton)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, moved_pt)
    QApplication.processEvents()

    by_label_linked = {m.label: m.millimeter_length for m in latest_measurements[-1]}
    assert by_label_linked["LVEDD"] != pytest.approx(lvedd_before)
    assert by_label_linked["IVSd"] != pytest.approx(ivsd_before)

    # Shift-drag on shared endpoint -> unlinks and moves ONLY the selected caliper!
    ivsd_mid = by_label_linked["IVSd"]
    lvedd_mid = by_label_linked["LVEDD"]
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, moved_pt)
    _send_mouse_move(
        viewport,
        QPoint(230, 180),
        buttons=Qt.MouseButton.LeftButton,
        modifiers=Qt.KeyboardModifier.ShiftModifier,
    )
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, QPoint(230, 180))
    QApplication.processEvents()

    by_label_unlinked = {m.label: m.millimeter_length for m in latest_measurements[-1]}
    assert by_label_unlinked["LVEDD"] != pytest.approx(lvedd_mid)
    assert by_label_unlinked["IVSd"] == pytest.approx(ivsd_mid)


def test_issue_2_system_bar_keeps_patient_metrics_visible_when_space_available(qtbot) -> None:
    bar = SystemBar()
    qtbot.addWidget(bar)
    host = bar.patient_metrics_host()
    host_layout = host.layout()
    assert host_layout is not None
    metrics_label = QLabel("178 см · 82 кг · 2,01 м²", host)
    host_layout.addWidget(metrics_label)

    bar.set_study_context("Иванов Иван Иванович · ЭхоКГ", "US")
    bar.resize(1280, 42)
    bar.show()
    QApplication.processEvents()

    assert host.isVisible()
    assert not host.isHidden()

    # Even at 1020 px (where actions compact to icons), patient metrics remain visible.
    bar.resize(1020, 42)
    QApplication.processEvents()
    assert host.isVisible()


def test_issue_3_start_page_recents_reflect_live_in_memory_measurements_without_disk(qtbot) -> None:
    captured: list[list[object]] = []
    store = StudyMeasurementSessionStore()
    uid = "1.2.840.777.1"
    sop = "1.2.840.777.1.1"
    store.set_linear_measurements_for_instance(
        uid,
        sop,
        (
            LinearMeasurement("IVSd", 10.0, 50.0, 0, sop_instance_uid=sop),
            LinearMeasurement("LVEDD", 49.0, 245.0, 0, sop_instance_uid=sop),
        ),
    )
    record = SimpleNamespace(
        study_uid=uid,
        downloaded_at="2026-11-30T10:00:00",
        clip_count=4,
        description="ЭхоКГ",
        study_datetime=datetime(2026, 11, 30, 10, 0),
    )
    fake_win = SimpleNamespace(
        _start_page=SimpleNamespace(set_recent_studies=lambda rows: captured.append(list(rows))),
        _folder_study_roots={uid: "/studies/ivanov"},
        _folder_study_history=SimpleNamespace(records=lambda: [record], patient_surname=lambda _u: "Иванов"),
        _download_history=SimpleNamespace(records=lambda: [], patient_surname=lambda _u: ""),
        _user_preferences=SimpleNamespace(
            start_page_show_patient_data=True,
            measurement_persistence_enabled=False,
        ),
        _controller=SimpleNamespace(_measurement_session=store),
        _tabs=SimpleNamespace(tabs=()),
    )
    refresh_start_page_recents(fake_win)
    assert captured and len(captured[-1]) == 1
    row = captured[-1][0]
    assert row.measurement_count == 2


def test_issue_4_pacs_title_bar_centers_icons_and_toggles_maximize(qtbot) -> None:
    tokens = {
        "surface.0": "#101014",
        "text.1": "#e6e6ea",
        "text.2": "#9a9aa4",
        "state.warn": "#e0a030",
    }
    host = QWidget()
    qtbot.addWidget(host)
    toggled: list[bool] = []
    bar, _server, _transport, title_lbl, close_btn = build_pacs_title_bar(
        host,
        tokens,
        on_close=lambda: None,
        on_toggle_maximize=lambda: toggled.append(True),
    )
    max_btn = bar.findChild(QPushButton, "maximizeButton")
    assert max_btn is not None
    assert max_btn.toolTip() == tr("system_bar.maximize")
    assert max_btn.accessibleName() == tr("system_bar.maximize")

    # Icons must be square (gap_ratio=0.0), not widened on the right like toolbar text buttons.
    for btn in (max_btn, close_btn):
        sizes = btn.icon().availableSizes()
        assert sizes
        assert sizes[0].width() == sizes[0].height()

    max_btn.click()
    assert len(toggled) == 1

    # Double-clicking the title bar also triggers maximize/restore.
    dbl = QMouseEvent(
        QEvent.Type.MouseButtonDblClick,
        QPointF(8.0, 8.0),
        QPointF(8.0, 8.0),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(title_lbl, dbl)
    assert len(toggled) == 2


def test_issue_5_styled_file_dialog_recents_bar_layout_and_localization(qtbot) -> None:
    prev_lang = get_language()
    long_path = "C:/Users/Cardiologist/Documents/EchoArchive/2026/Hospital_Department_Very_Long_Folder_Name_Study_001"
    fake_store: Any = SimpleNamespace(
        enabled=True,
        entries=lambda: [SimpleNamespace(path=long_path, pinned=False, exists=True)],
        is_pinned=lambda _p: False,
        toggle_pinned=lambda _p: False,
        remove=lambda _p: None,
        clear=lambda: None,
    )
    dlg = QFileDialog(None, "Select", "/tmp")
    qtbot.addWidget(dlg)
    dlg.setFileMode(QFileDialog.FileMode.Directory)
    dlg.setOption(QFileDialog.Option.DontUseNativeDialog, True)
    dlg.setOption(QFileDialog.Option.ShowDirsOnly, True)
    try:
        set_language("ru")
        _attach_recents_bar(dlg, fake_store)
        dlg.resize(750, 600)
        _style_dialog(dlg)
        # Qt may retranslate the built-in accept caption during show.  The
        # dialog must restore the application's wording afterwards (#772).
        dlg.setLabelText(QFileDialog.DialogLabel.Accept, "Открыть")
        dlg.show()
        QApplication.processEvents()

        combo = dlg.findChild(QComboBox, "recentFoldersCombo")
        pin_btn = dlg.findChild(QPushButton, "recentPinButton")
        rm_btn = dlg.findChild(QPushButton, "recentRemoveButton")
        clr_btn = dlg.findChild(QPushButton, "recentClearButton")
        assert combo is not None and pin_btn is not None and rm_btn is not None and clr_btn is not None
        assert combo.sizeAdjustPolicy() == QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        assert combo.toolTip() == long_path
        # None of the action buttons may extend beyond the 750 px dialog width.
        bar = dlg.findChild(QWidget, "recentFoldersBar")
        assert bar is not None
        assert clr_btn.geometry().right() <= bar.width()

        # Standard QFileDialog labels & buttons localized in Russian:
        assert dlg.labelText(QFileDialog.DialogLabel.LookIn) == "Папка:"
        assert dlg.labelText(QFileDialog.DialogLabel.FileName) == "Имя папки:"
        assert dlg.labelText(QFileDialog.DialogLabel.Accept) == "Выбрать"
        assert dlg.labelText(QFileDialog.DialogLabel.Reject) == "Отмена"
    finally:
        set_language(prev_lang)
        dlg.close()


class _OfflineStudyClient:
    def __init__(self, study: StudyInfo, series: list[SeriesInfo]) -> None:
        self._study = study
        self._series = series

    def ping(self) -> bool:
        return True

    def query_studies(self, **_kwargs: object) -> list[StudyInfo]:
        return [self._study]

    def query_series(self, _study_uid: str) -> list[SeriesInfo]:
        return list(self._series)

    def study_statistics(self, _study_uid: str) -> StudyStatistics:
        return StudyStatistics(instances=42, series=len(self._series), size_mb=64.0, is_stable=True)

    def query_study_enrichments(self, study_uids: list[str], **_kwargs: object) -> dict[str, StudyEnrichment]:
        return {
            uid: StudyEnrichment(
                study_uid=uid,
                modes=frozenset({"2D", "PW"}),
                device_model="Samsung RS85",
            )
            for uid in study_uids
        }


def test_issue_6_pacs_checkbox_single_click_selects_study_and_shows_full_details(qtbot, tmp_path: Path) -> None:
    study = StudyInfo(
        study_uid="1.2.840.900.1",
        patient_name="ПЕТРОВ^АЛЕКСЕЙ",
        patient_id="ID-900",
        study_date="20261120",
        study_time="091500",
        study_description="Эхокардиография покоя",
        patient_birth_date="19720510",
        patient_sex="M",
        accession_number="A-900",
        institution_name="Клиника №5",
        modalities_in_study="US",
        series_count=2,
        instances_count=42,
    )
    series = [
        SeriesInfo(series_uid="s-1", study_uid=study.study_uid, modality="US", description="PLAX", instance_count=20),
        SeriesInfo(series_uid="s-2", study_uid=study.study_uid, modality="US", description="A4C", instance_count=22),
    ]
    client: Any = _OfflineStudyClient(study, series)
    cache = OrthancSessionCache(tmp_path / "orthanc_cache")
    dlg = OrthancStudyDialog(client, cache)
    qtbot.addWidget(dlg)
    dlg.show()

    study_tree = dlg.findChild(QTreeWidget, "studyList")
    series_tree = dlg.findChild(QTreeWidget, "seriesList")
    banner = dlg.findChild(QLabel, "patientBanner")
    assert study_tree is not None and series_tree is not None and banner is not None

    qtbot.waitUntil(lambda: study_tree.topLevelItemCount() == 1, timeout=3000)
    item = study_tree.topLevelItem(0)
    assert item is not None
    assert study_tree.currentItem() is None

    # Single-click directly inside the left selection checkbox of row 0!
    cb_center = checkbox_rect(study_tree.visualItemRect(item)).center()
    QTest.mouseClick(study_tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cb_center)

    qtbot.waitUntil(lambda: series_tree.topLevelItemCount() == 2, timeout=3000)
    assert study_tree.currentItem() is item
    assert dlg.selection.is_whole(study.study_uid)
    banner_text = banner.text()
    assert "Петров Алексей" in banner_text
    assert "Эхокардиография покоя" in banner_text
    assert "Клиника №5" in banner_text
    assert "№ A-900" in banner_text
    assert study.study_uid in banner_text
    dlg.close()


def test_issue_7_tag_inspector_widget_and_win32_chrome_ncactivate(qtbot, tmp_path: Path) -> None:
    # 1) DicomTagInspectorWidget skips background pydicom reads on .mp4 clips.
    inspector = DicomTagInspectorWidget()
    qtbot.addWidget(inspector)
    mp4 = tmp_path / "clip.mp4"
    mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pydicom, "dcmread", MagicMock(side_effect=AssertionError("must not read mp4")))
        inspector.load_instance(mp4)
        QApplication.processEvents()

    # 2) Win32Chrome handles WM_NCCALCSIZE(wParam=0) -> (True, 0) and WM_NCACTIVATE -> (True, 1)
    # without falling back to classic white Win10 non-client border painting.
    painted: list[int] = []
    fake_api: Any = SimpleNamespace(
        dwm_def_window_proc=lambda *_a: (False, 0),
        paint_nonclient_band=lambda hwnd, _color: painted.append(hwnd) or True,
        get_window_style=lambda _h: 0,
        set_window_style=lambda _h, _s: 0,
        notify_frame_changed=lambda _h: True,
        set_dwm_attribute=lambda *_a: 0,
        extend_frame_into_client_area=lambda *_a: 0,
        is_zoomed=lambda _h: False,
        frame_padding=lambda _h: (0, 0),
        screen_to_client=lambda _h, x, y: (x, y),
        track_nonclient_mouse_leave=lambda _h: True,
    )
    win_host = QWidget()
    qtbot.addWidget(win_host)
    chrome = Win32Chrome(win_host, geometry_provider=lambda: (QRect(0, 0, 1200, 40), {}, []), api=fake_api)

    msg_calc = MSG(hWnd=101, message=WM_NCCALCSIZE, wParam=0, lParam=12345)
    assert chrome.handle_native_event(b"windows_generic_MSG", ctypes.addressof(msg_calc)) == (True, 0)

    msg_act = MSG(hWnd=101, message=WM_NCACTIVATE, wParam=0, lParam=0)
    assert chrome.handle_native_event(b"windows_generic_MSG", ctypes.addressof(msg_act)) == (True, 1)
    assert painted == [101]


def test_issue_8_mp4_auto_calibration_ok_disarms_manual_calibration_and_passive_mmode(qtbot, tmp_path: Path) -> None:
    viewer = ViewerWidget()
    qtbot.addWidget(viewer)
    viewer.resize(400, 300)
    viewer.show()
    viewer.show_frame(np.zeros((240, 320), dtype=np.uint8))
    viewer.start_calibration_caliper()
    assert viewer.is_calibration_active

    # Auto-calibration succeeded -> must disarm manual calibration and clear crosshair cursor!
    viewer.show_calibration_ok_overlay()
    assert not viewer.is_calibration_active
    gfx = viewer.findChild(QGraphicsView)
    assert gfx is not None
    assert gfx.viewport().cursor().shape() != Qt.CursorShape.CrossCursor

    # Passive MModeController.restore_state(None) must NOT arm calibration tool!
    fake_mm = FakeMModeViewer(frame=np.zeros((200, 300), dtype=np.uint8))
    fake_mm.controller.restore_state(None)
    assert fake_mm.controller.cal_step is None
    assert not fake_mm.calibration_active

    # AppController.needs_manual_calibration returns False once spacing is stored for the .mp4 instance.
    mp4_path = tmp_path / "echo.mp4"
    mp4_path.write_bytes(b"mp4")
    inst = InstanceMetadata(
        sop_instance_uid="mp4.1",
        series_uid="ser.1",
        modality="US",
        number_of_frames=10,
        pixel_spacing=None,
        frame_time_ms=33.0,
        series_description="Clip",
        path=mp4_path,
        media_format="mp4",
    )
    series = SeriesMetadata(series_uid="ser.1", study_uid="stu.1", modality="US", description="Clip", instances=(inst,))
    study = StudyMetadata(study_uid="stu.1", study_datetime=datetime(2026, 11, 30, 10, 0), series=(series,))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(QThreadPool, "start", lambda *_a, **_kw: None)
        app_ctrl = AppController()
        assert app_ctrl.load_pre_scanned_studies([study])
        app_ctrl.load_instance(inst)
        assert app_ctrl.needs_manual_calibration() is True
        assert app_ctrl.on_manual_calibration((0.25, 0.25)) is True
        assert app_ctrl.needs_manual_calibration() is False
        app_ctrl.measurement_persistence.close()


def test_issue_10_teaching_anatomy_controls_labels_position_smoothing_and_double_click(qtbot, tmp_path: Path) -> None:
    prev_lang = get_language()
    try:
        set_language("ru")
        controls = PreparedAnatomyControls()
        qtbot.addWidget(controls)
        controls.disclosure.setChecked(True)
        controls.show()
        QApplication.processEvents()

        raw = {
            "version": 1,
            "source_sha256": hashlib.sha256(b"demo").hexdigest(),
            "width": 320,
            "height": 240,
            "view": "A4C",
            "position": "left_lateral",
            "frames": {
                "0": [
                    {"id": "lv", "points": [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]},
                ]
            },
        }
        annotation = parse_annotation(raw)
        controls.set_annotation(annotation)

        # (2) Patient position is hidden in controls and omitted from source_label!
        assert controls.position_label.isHidden()
        assert controls.position_combo.isHidden()
        assert "на левом боку" not in controls.source_label.text()

        # (4) 5-division smoothing slider (0..4) sits below fill_combo and is enabled.
        assert controls.smoothing_slider.minimum() == 0
        assert controls.smoothing_slider.maximum() == 4
        assert controls.smoothing_slider.isEnabled()
        body_layout = controls.body.layout()
        assert body_layout is not None
        fill_idx = body_layout.indexOf(controls.fill_combo)
        smooth_idx = body_layout.indexOf(controls.smoothing_slider)
        assert fill_idx >= 0 and smooth_idx > fill_idx

        # Render on a real ViewerWidget and verify (1) crisp TeachingZoneLabelItem,
        # (2) no patient position in badge, and (3) double-click edit & delete!
        host_viewer = ViewerWidget()
        qtbot.addWidget(host_viewer)
        host_viewer.resize(320, 240)
        host_viewer.show()
        _set_calibrated_frame(host_viewer, np.zeros((240, 320), dtype=np.uint8), tmp_path)
        QApplication.processEvents()

        layer = PreparedAnatomyLayer(host_viewer)
        layer.annotation = annotation
        layer.smoothing_level = 3
        edits: list[tuple[int, str, str | None]] = []

        def _apply_edit(frame_idx: int, structure: str, new_lbl: str | None) -> None:
            assert layer.annotation is not None
            edits.append((frame_idx, structure, new_lbl))
            layer.annotation = update_shape_label(layer.annotation, frame_idx, structure, new_lbl)
            layer.render(frame_idx, (240, 320))

        layer.on_label_edited = _apply_edit
        layer.render(0, (240, 320))

        badge = host_viewer.findChild(QLabel, "teachingAnatomyBadge")
        assert badge is not None
        assert "на левом боку" not in badge.text()
        assert "A4C" in badge.text()

        gfx = host_viewer.findChild(QGraphicsView)
        assert gfx is not None
        label_items = [it for it in gfx.scene().items() if isinstance(it, TeachingZoneLabelItem)]
        assert len(label_items) == 1
        assert label_items[0].text() == "ЛЖ"

        # Double-click inside LV zone -> rename to custom label!
        layer.label_prompt_fn = lambda *_a, **_kw: (True, "ЛЖ (дилатация)")
        center_scene = QPointF(gfx.viewport().rect().center())
        assert layer.handle_double_click(gfx.mapToScene(center_scene.toPoint()))
        label_items = [it for it in gfx.scene().items() if isinstance(it, TeachingZoneLabelItem)]
        assert len(label_items) == 1
        assert label_items[0].text() == "ЛЖ (дилатация)"

        # Double-click again -> delete label ("") -> contour stays, label item disappears!
        layer.label_prompt_fn = lambda *_a, **_kw: (True, "")
        assert layer.handle_double_click(gfx.mapToScene(center_scene.toPoint()))
        label_items = [it for it in gfx.scene().items() if isinstance(it, TeachingZoneLabelItem)]
        assert len(label_items) == 0

        # Verify ZoneLabelEditDialog delete / save / reset buttons directly.
        edit_dlg = ZoneLabelEditDialog(None, structure="lv", current_label="Custom")
        qtbot.addWidget(edit_dlg)
        edit_dlg.delete_button.click()
        assert edit_dlg.outcome() == (True, "")

        reset_dlg = ZoneLabelEditDialog(None, structure="lv", current_label="")
        qtbot.addWidget(reset_dlg)
        reset_dlg.reset_button.click()
        assert reset_dlg.outcome() == (True, None)

        layer.dispose()
    finally:
        set_language(prev_lang)
