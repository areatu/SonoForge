"""Archive lifecycle through the real composition, controller and viewer signals."""

from dataclasses import replace

import numpy as np
import pydicom
import pyqtgraph as pg
import pytest
from PySide6.QtCore import QPointF, Qt, QThreadPool
from PySide6.QtWidgets import QStackedWidget

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.application.composition import in_memory_app_services
from echo_personal_tool.application.training_archive import MeasurementArchiveCapture
from echo_personal_tool.application.training_archive_runtime import confirm_archive
from echo_personal_tool.domain.models import Contour, InstanceMetadata
from echo_personal_tool.infrastructure.training_archive import SqliteMeasurementArchive
from echo_personal_tool.presentation.main_window import MainWindow
from echo_personal_tool.presentation.viewer_widget import ViewerWidget
from tests.fixtures.generate_synthetic_dicom import write_synthetic_multiframe_dicom

pytestmark = pytest.mark.gui


@pytest.fixture
def live_archive(tmp_path, qtbot):
    path = write_synthetic_multiframe_dicom(tmp_path / "source.dcm", frame_count=3, moving=True)
    ds = pydicom.dcmread(path)
    archive = SqliteMeasurementArchive(tmp_path / "archive" / "measurement-training.sqlite3")
    skipped = []
    services = replace(
        in_memory_app_services(), training_archive=MeasurementArchiveCapture(archive, lambda: skipped.append(True))
    )
    pool = QThreadPool()
    controller = AppController(services, thread_pool=pool)
    window = MainWindow(controller=controller)
    qtbot.addWidget(window)
    frames = []
    controller.frame_loaded.connect(lambda pixels: frames.append(pixels.copy()))
    instance = InstanceMetadata(
        str(ds.SOPInstanceUID), str(ds.SeriesInstanceUID), "US", 3, (0.5, 0.4), 40.0, "Test", path=path
    )
    controller.load_instance(instance)
    qtbot.waitUntil(lambda: len(frames) > 0 and not controller.state_manager.snapshot.decode_in_progress, timeout=10000)
    yield archive, controller, window.findChild(ViewerWidget), ds.pixel_array, skipped
    controller.state_manager.set_playing(False)
    pool.waitForDone(10000)
    controller.measurement_persistence.close()
    assert not skipped


def test_real_controller_navigation_archives_old_decoded_frame_once(live_archive):
    archive, controller, _, pixels, _ = live_archive
    contour = Contour(
        "ED",
        points=[(10.0, 45.0), (30.0, 10.0), (50.0, 45.0)],
        mitral_annulus=((10.0, 45.0), (50.0, 45.0)),
        apex_landmark=(30.0, 10.0),
        frame_index=0,
    )
    controller.on_contours_changed([contour])
    assert archive.records() == []
    controller.step_frame(1)
    [record] = archive.records()
    assert record["frame_index"] == 0
    np.testing.assert_array_equal(archive.frame(record["frame_hash"]), pixels[0])
    controller.step_frame(1)
    assert len(archive.records()) == 1 and archive.records()[0]["revision"] == 1


def test_real_viewer_finish_cancel_delete_and_undo(live_archive):
    archive, controller, viewer, pixels, _ = live_archive
    assert viewer.start_atrial_area_length_contour(chamber="RA", phase="ES")
    assert viewer.handle_contour_click((10.0, 45.0))
    viewer.cancel_active_tool()
    assert archive.records() == []
    assert viewer.start_atrial_area_length_contour(chamber="RA", phase="ES")
    for point in [(10.0, 45.0), (12.0, 20.0), (40.0, 10.0), (50.0, 45.0)]:
        assert viewer.handle_contour_click(point)
    assert archive.records() == []
    assert viewer.finish_contour()
    [record] = archive.records()
    assert record["chamber"] == "RA" and record["phase_semantics"] == "atrial_maximum"
    assert record["points"] == [list(p) for p in viewer.contours()[0].points]
    np.testing.assert_array_equal(archive.frame(record["frame_hash"]), pixels[0])
    confirm_archive(controller)
    assert archive.records()[0]["revision"] == 1
    assert viewer.delete_contour_for_current_phase()
    assert archive.records() == []
    assert viewer.undo()
    confirm_archive(controller)
    assert archive.records()[0]["revision"] == 3


def test_real_ai_acceptance_retains_automatic_origin(live_archive):
    archive, controller, _, _, _ = live_archive
    contour = Contour(
        "ES", source="ai", review_pending=True, points=[(10.0, 45.0), (30.0, 10.0), (50.0, 45.0)], frame_index=0
    )
    controller.on_contours_changed([contour])
    confirm_archive(controller)
    assert archive.records() == []
    assert controller.accept_ai_contour_review("A4C", "ES")
    [record] = archive.records()
    assert record["origin"] == "AUTO_ACCEPTED" and record["source"] == "ai"
    assert controller.state_manager.snapshot.contours[0].review_pending is False


def test_study_reset_excludes_archive_and_drops_staged_edits(live_archive):
    archive, controller, _, _, _ = live_archive
    contour = Contour("ES", points=[(10.0, 45.0), (30.0, 10.0), (50.0, 45.0)], frame_index=0)
    controller.on_contours_changed([contour])
    confirm_archive(controller)
    assert len(archive.records()) == 1
    controller.on_contours_changed([Contour("ED", points=contour.points, frame_index=0)])
    controller.reset_measurements_and_calibration()
    confirm_archive(controller)
    assert archive.records() == []
    assert all(r["excluded"] for r in archive.records(include_excluded=True))


def test_disabled_archive_completion_adds_no_clinical_recomputation(qapp, monkeypatch):
    from echo_personal_tool.application.training_archive_runtime import complete_archive

    services = in_memory_app_services()
    controller = AppController(services)
    calls = []
    monkeypatch.setattr(controller, "on_contours_changed", lambda contours: calls.append(contours))
    complete_archive(controller, [Contour("ED")])
    assert services.training_archive is None and calls == []
    assert controller.measurement_persistence.close()


@pytest.mark.parametrize("chamber", ["LV", "LA", "RV"])
def test_real_viewer_ai_node_drag_stays_pending_and_archives_as_edited(live_archive, chamber, qtbot):
    from echo_personal_tool.domain.services.contour_geometry import resample_open_arc

    archive, controller, viewer, _, _ = live_archive
    points = resample_open_arc([(10.0, 45.0), (30.0, 10.0), (50.0, 45.0)], num_nodes=32)
    contour = Contour(
        "ES",
        chamber=chamber,
        source="ai",
        review_pending=True,
        points=points,
        mitral_annulus=(points[0], points[-1]),
        apex_landmark=(30.0, 10.0),
        num_nodes=32,
        frame_index=0,
    )
    controller.on_contours_changed([contour])
    assert len(viewer.contours()) == 1
    original_points = tuple(viewer.contours()[0].points)
    # Avoid the apex, which lies against the view's top clipping edge.
    middle = len(points) // 4
    x, y = points[middle]
    # Drive the real input route via public Qt/pyqtgraph APIs rather than
    # pinning the test to the viewer's private drag implementation.
    stack = viewer.parentWidget()
    assert isinstance(stack, QStackedWidget)
    stack.setCurrentWidget(viewer)
    viewer.window().resize(1280, 800)
    viewer.window().show()
    # An offscreen window can be visible before its native surface is exposed.
    # Mouse input sent in that interval is discarded, making the drag a no-op.
    qtbot.waitExposed(viewer.window())
    graphics = viewer.findChild(pg.GraphicsLayoutWidget)
    assert graphics is not None
    view_box = graphics.getItem(0, 0)
    qtbot.waitUntil(
        lambda: (
            graphics.viewport().isVisible()
            and graphics.viewport().width() > 0
            and graphics.viewport().height() > 0
            and view_box.sceneBoundingRect().width() > 100
            and view_box.sceneBoundingRect().height() > 100
        )
    )
    # Target the actual rendered node item, not a separately reconstructed
    # data-to-scene transform that can drift while the view is laying out.
    node = None
    for item in graphics.scene().items():
        if not isinstance(item, pg.ScatterPlotItem) or item.zValue() != 30:
            continue
        node_x, node_y = item.getData()
        if (
            node_x is not None
            and node_y is not None
            and len(node_x) == len(node_y) == 1
            and np.isclose(node_x[0], x)
            and np.isclose(node_y[0], y)
        ):
            node = item
            break
    assert node is not None
    start = view_box.mapViewToDevice(QPointF(x, y)).toPoint()
    end = view_box.mapViewToDevice(QPointF(x + 5.0, y + 5.0)).toPoint()
    # QGraphicsView's cell/border decorations remain geometrically above the
    # plot, so verify the target is present under the cursor rather than the
    # topmost (possibly mouse-transparent) scene item.
    assert node in graphics.items(start)
    viewport = graphics.viewport()
    qtbot.mousePress(viewport, Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(viewport, pos=end)
    qtbot.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=end)
    [edited] = controller.state_manager.snapshot.contours
    assert edited.auto_edited and edited.review_pending
    assert tuple(edited.points) != original_points
    assert edited.source == "ai"
    confirm_archive(controller)
    assert archive.records() == []
    assert controller.accept_ai_contour_review("A4C", "ES")
    [record] = archive.records()
    assert record["origin"] == "AUTO_EDITED"
    assert record["chamber"] == chamber
