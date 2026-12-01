"""Unit tests for the properties panel refresh (seam 72).

``presentation.window.properties_panel`` pushes one viewer state into the
properties panel: calibration status on the system bar, the per-instance
cached DICOM snapshot, the Doppler DICOM acquisition mode, and the latest
linear measurement.  Unreadable files fall back to the instance fields;
no instance clears the panel.  The DICOM readers are monkeypatched at
``application.dicom_io`` (the handler imports them locally).
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.window import properties_panel

pytestmark = pytest.mark.gui


@dataclass
class Snapshot:
    modality: str = "US"
    series_desc: str = "A4C clip"
    frame_time_ms: float = 40.0
    number_of_frames: int = 25
    media_format: str = "dicom"
    depth_calibrated: bool = False
    mmode_calibrated: bool = False
    mmode_has_time_scale: bool = False
    mmode_vertical_mm_per_pixel: float | None = None
    mmode_horizontal_ms_per_pixel: float | None = None
    mmode_has_depth_from_dicom: bool = False
    mmode_has_time_from_dicom: bool = False
    doppler_calibrated: bool = False
    doppler_has_time_from_dicom: bool = False
    doppler_has_velocity_from_dicom: bool = False
    doppler_partial: bool = False


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class _MmodeState:
    def __init__(self, complete: bool = True, time_scale: bool = True) -> None:
        self.vertical_mm_per_pixel = 0.1
        self.horizontal_ms_per_pixel = 2.0
        self._complete = complete
        self._time_scale = time_scale

    def is_complete(self):
        return self._complete

    def has_time_scale(self):
        return self._time_scale

    def has_depth_from_dicom(self):
        return True

    def has_time_from_dicom(self):
        return False


class _DopplerState(_MmodeState):
    def has_time_scale_from_dicom(self):
        return True

    def has_velocity_scale_from_dicom(self):
        return True


class FakeWindow:
    def __init__(self) -> None:
        self.log: list = []
        self._properties_cache: dict = {}
        self._tool_panel = SimpleNamespace(
            properties_panel=SimpleNamespace(
                clear_all=_recorder(self.log, "clear_all"),
                update_from_snapshot=_recorder(self.log, "update_from_snapshot"),
                update_instance_info=_recorder(self.log, "update_instance_info"),
                update_measurement_info=_recorder(self.log, "update_measurement_info"),
            )
        )
        self._system_bar = SimpleNamespace(set_calibration_status=_recorder(self.log, "set_calibration_status"))
        self._viewer = SimpleNamespace(
            doppler=SimpleNamespace(
                set_dicom_mode=_recorder(self.log, "set_dicom_mode"),
                get_calibration_state=lambda: _DopplerState(),
            ),
            mmode=SimpleNamespace(calibration_state=_MmodeState()),
        )
        self._sync_tool_panel_context = _recorder(self.log, "sync_context")


def _state(instance=None, measurements=(), pixel_spacing=None):
    return SimpleNamespace(
        effective_calibration="1.0 mm/px",
        calibration_reason="manual",
        instance=instance,
        effective_pixel_spacing=pixel_spacing,
        linear_measurements=measurements,
    )


def _instance(path="study/1.dcm"):
    return SimpleNamespace(
        path=path,
        modality="US",
        series_description="A4C clip",
        frame_time_ms=40.0,
        number_of_frames=25,
        media_format="dicom",
    )


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(
        "echo_personal_tool.application.dicom_io.extract_properties_snapshot",
        lambda *_a, **_kw: Snapshot(),
    )
    monkeypatch.setattr(
        "echo_personal_tool.application.dicom_io.spectral_doppler_mode",
        lambda _snap: "pulsed",
    )


def test_no_instance_clears_the_panel_and_the_dicom_mode() -> None:
    w = FakeWindow()
    properties_panel.update_properties_panel(w, _state(instance=None))
    assert ("set_calibration_status", ("1.0 mm/px", "manual"), {"visible": False}) in w.log
    assert ("clear_all", (), {}) in w.log
    assert ("set_dicom_mode", (None,), {}) in w.log
    assert ("sync_context", (), {}) in w.log
    assert ("update_from_snapshot", (), {}) not in w.log


def test_the_first_pass_extracts_and_caches_the_snapshot() -> None:
    w = FakeWindow()
    properties_panel.update_properties_panel(w, _state(instance=_instance(), pixel_spacing=0.8))
    snapshot_calls = [entry for entry in w.log if entry[0] == "update_from_snapshot"]
    assert len(snapshot_calls) == 1
    assert w._properties_cache and list(w._properties_cache) == ["study/1.dcm"]
    assert ("set_dicom_mode", ("pulsed",), {}) in w.log
    assert ("sync_context", (), {}) in w.log


def test_the_cached_snapshot_is_reused_with_live_calibration_flags() -> None:
    w = FakeWindow()
    w._properties_cache["study/1.dcm"] = Snapshot()
    properties_panel.update_properties_panel(w, _state(instance=_instance(), pixel_spacing=0.8))
    snapshot_calls = [entry for entry in w.log if entry[0] == "update_from_snapshot"]
    snap = snapshot_calls[0][1][0]
    assert isinstance(snap, Snapshot)
    assert snap is not w._properties_cache["study/1.dcm"]  # replace() built a copy
    assert snap.depth_calibrated is True


def test_an_unreadable_file_falls_back_to_the_instance_fields(monkeypatch) -> None:
    def boom(*_a, **_kw):
        raise FileNotFoundError

    monkeypatch.setattr("echo_personal_tool.application.dicom_io.extract_properties_snapshot", boom)
    w = FakeWindow()
    properties_panel.update_properties_panel(w, _state(instance=_instance()))
    assert (
        "update_instance_info",
        (),
        {
            "modality": "US",
            "series_desc": "A4C clip",
            "frame_time_ms": 40.0,
            "number_of_frames": 25,
            "media_format": "dicom",
        },
    ) in w.log
    assert ("set_dicom_mode", (None,), {}) in w.log


def test_the_latest_linear_measurement_reaches_the_panel() -> None:
    w = FakeWindow()
    last = SimpleNamespace(label="LVEDD", millimeter_length=48.0, start=(1, 2), end=(3, 4))
    properties_panel.update_properties_panel(w, _state(instance=_instance(), measurements=[last]))
    assert (
        "update_measurement_info",
        (),
        {"label": "LVEDD", "value_mm": 48.0, "start": (1, 2), "end": (3, 4)},
    ) in w.log


def test_no_measurements_clears_the_measurement_info() -> None:
    w = FakeWindow()
    properties_panel.update_properties_panel(w, _state(instance=_instance()))
    assert ("update_measurement_info", (), {}) in w.log
