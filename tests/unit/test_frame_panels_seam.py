"""Frame panel layout detection and panel outlines (seam 145)."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from echo_personal_tool.presentation.viewer import frame_panels as seam


def viewer(*, frame=None, instance=None, show=False, layout=None):
    v = SimpleNamespace(
        _current_frame=frame,
        _current_state=SimpleNamespace(instance=instance) if instance is not None else None,
        _frame_panel_layout="stale",
        _frame_panels_from_dicom=True,
        _panel_frame_items=[],
        _show_panel_frames=show,
        _resolve_frame_panels=Mock(return_value=layout),
        _view=SimpleNamespace(addItem=Mock(), removeItem=Mock()),
    )
    v._clear_panel_frame_graphics = lambda: seam.clear_panel_frame_graphics(v)
    return v


def test_without_a_frame_the_layout_is_reset(monkeypatch):
    heuristic = Mock()
    monkeypatch.setattr(seam, "detect_panels_heuristic", heuristic)
    v = viewer()

    seam.refresh_frame_panel_layout(v)

    assert v._frame_panel_layout is None
    assert v._frame_panels_from_dicom is False
    heuristic.assert_not_called()


def test_a_dicom_layout_wins_over_the_heuristic(monkeypatch):
    dicom_layout = object()
    parse = Mock(return_value=dicom_layout)
    heuristic = Mock()
    monkeypatch.setattr(seam, "try_parse_dicom_frame_panels", parse)
    monkeypatch.setattr(seam, "detect_panels_heuristic", heuristic)
    instance = SimpleNamespace(media_format="dicom", path=Path("clip.dcm"))
    v = viewer(frame=np.zeros((4, 4), dtype=np.uint8), instance=instance)

    seam.refresh_frame_panel_layout(v)

    parse.assert_called_once_with(Path("clip.dcm"))
    heuristic.assert_not_called()
    assert v._frame_panel_layout is dicom_layout
    assert v._frame_panels_from_dicom is True


@pytest.mark.parametrize("media_format", ["dicom", "video"])
def test_the_heuristic_runs_on_a_grayscale_copy(monkeypatch, media_format):
    heuristic_layout = object()
    heuristic = Mock(return_value=heuristic_layout)
    monkeypatch.setattr(seam, "try_parse_dicom_frame_panels", Mock(return_value=None))
    monkeypatch.setattr(seam, "detect_panels_heuristic", heuristic)
    rgb = np.zeros((4, 6, 3), dtype=np.uint8)
    rgb[..., 0] = 30
    instance = SimpleNamespace(media_format=media_format, path=Path("clip"))
    v = viewer(frame=rgb, instance=instance)

    seam.refresh_frame_panel_layout(v)

    (gray,) = heuristic.call_args.args
    assert gray.shape == (4, 6)
    assert np.allclose(gray, 10.0)
    assert v._frame_panel_layout is heuristic_layout
    assert v._frame_panels_from_dicom is False


def test_outlines_are_cleared_and_not_redrawn_when_switched_off():
    v = viewer(show=False)
    old = object()
    v._panel_frame_items.append(old)

    seam.refresh_panel_frame_graphics(v)

    v._view.removeItem.assert_called_once_with(old)
    assert v._panel_frame_items == []
    v._resolve_frame_panels.assert_not_called()
    v._view.addItem.assert_not_called()


@pytest.mark.gui
def test_one_closed_outline_per_panel(qapp):
    bounds = SimpleNamespace(x0=1.0, x1=5.0, y0=2.0, y1=8.0)
    layout = SimpleNamespace(panels=[SimpleNamespace(bounds=bounds), SimpleNamespace(bounds=bounds)])
    v = viewer(show=True, layout=layout)

    seam.refresh_panel_frame_graphics(v)

    assert len(v._panel_frame_items) == 2
    assert v._view.addItem.call_count == 2
    item = v._panel_frame_items[0]
    xs, ys = item.getData()
    assert list(xs) == [1.0, 5.0, 5.0, 1.0, 1.0]
    assert list(ys) == [2.0, 2.0, 8.0, 8.0, 2.0]
    assert item.zValue() == seam.PANEL_FRAME_Z


def test_no_outline_without_a_resolved_layout():
    v = viewer(show=True, layout=None)

    seam.refresh_panel_frame_graphics(v)

    assert v._panel_frame_items == []
    v._view.addItem.assert_not_called()
