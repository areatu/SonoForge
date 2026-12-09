"""Unit tests for the gallery MP4 export request (seam 84).

``presentation.window.export_mp4`` gates the export behind the
``EXPORT_DATA`` permission, ignores non-instance payloads without a
path, asks for a frame range and a destination, anonymizes via the
frame masker, copies true-MP4 clips without re-encoding and otherwise
starts an MP4 export worker with queued progress/finished/failed
signals.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.presentation.window import export_mp4

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _instance(fmt="dicom", path=Path("/a.dcm") or None) -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid="sop-1",
        series_uid="series-1",
        modality="US",
        number_of_frames=25,
        pixel_spacing=(0.8, 0.8),
        frame_time_ms=40.0,
        series_description="A4C",
        path=path,
        media_format=fmt,
    )


class FakeSignals:
    def __init__(self, log: list) -> None:
        self.log = log

    def __getattr__(self, name):
        return SimpleNamespace(connect=_recorder(self.log, f"signal.{name}.connect"))


class FakeWindow:
    def __init__(self, *, allowed=True, frame_range=None, dest="/d/out.mp4", phi=True, layer=None) -> None:
        self.log: list = []
        self._ask_frame_range = _recorder(self.log, "_ask_frame_range", frame_range)
        self.export_burn_layer = _recorder(self.log, "export_burn_layer", layer)
        self._viewer = SimpleNamespace(phi_masking_enabled=phi)
        self._show_status = _recorder(self.log, "_show_status")
        self._on_mp4_export_progress = _recorder(self.log, "_on_mp4_export_progress")
        self._on_mp4_export_finished = _recorder(self.log, "_on_mp4_export_finished")
        self._on_mp4_export_failed = _recorder(self.log, "_on_mp4_export_failed")
        self.allowed = allowed
        self.dest = dest


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    state: dict = {}

    def fake_check(w, permission):
        state["permission"] = permission
        return w.allowed

    def fake_save(w, *args, **kwargs):
        state["save_args"] = args
        return w.dest, None

    def fake_masker(path, *, enabled):
        state["masker_args"] = (path, enabled)
        return state.get("mask", "MASK")

    workers: list = []

    class WorkerKwargs:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.signals = FakeSignals(state.setdefault("signal_log", []))
            workers.append(self)

    import echo_personal_tool.application.workers.mp4_export_worker as worker_mod
    import echo_personal_tool.presentation.styled_dialogs as dialogs

    monkeypatch.setattr(export_mp4, "check_window_permission", fake_check)
    monkeypatch.setattr(export_mp4, "frame_masker", fake_masker)
    monkeypatch.setattr(dialogs, "styled_save_file", fake_save)
    monkeypatch.setattr(worker_mod, "Mp4ExportWorker", WorkerKwargs)
    monkeypatch.setattr(
        export_mp4,
        "QThreadPool",
        SimpleNamespace(
            globalInstance=lambda: SimpleNamespace(start=_recorder(state.setdefault("pool_log", []), "start"))
        ),
    )
    monkeypatch.setattr(export_mp4, "tr", lambda key, **kw: f"TR[{key}{('|' + str(kw)) if kw else ''}]")
    return SimpleNamespace(state=state, workers=workers)


def test_without_the_export_permission_nothing_happens(_patch) -> None:
    w = FakeWindow(allowed=False)
    export_mp4.on_export_mp4_requested(w, _instance())
    assert _patch.state["permission"].name == "EXPORT_DATA"
    assert w.log == []


def test_a_non_instance_or_pathless_payload_is_ignored(_patch) -> None:
    w = FakeWindow()
    export_mp4.on_export_mp4_requested(w, "not-an-instance")
    export_mp4.on_export_mp4_requested(w, _instance(path=None))
    assert w.log == []


def test_a_declined_frame_range_aborts_the_export(_patch) -> None:
    w = FakeWindow(frame_range=False)
    export_mp4.on_export_mp4_requested(w, _instance())
    assert [e for e in w.log if e[0] == "_ask_frame_range"] != []
    assert [e for e in w.log if e[0] == "_show_status"] == []


def test_a_declined_destination_aborts_the_export(_patch) -> None:
    w = FakeWindow(dest=None)
    export_mp4.on_export_mp4_requested(w, _instance())
    assert [e for e in w.log if e[0] == "_show_status"] == []


def test_the_mask_resolves_from_the_file_header(_patch) -> None:
    w = FakeWindow(frame_range=(3, 9))
    export_mp4.on_export_mp4_requested(w, _instance(fmt="dicom"))
    path, enabled = _patch.state["masker_args"]
    assert path == Path("/a.dcm")
    assert enabled is True


def test_a_true_mp4_clip_without_a_mask_is_copied(_patch, monkeypatch) -> None:
    copies: list = []
    w = FakeWindow(phi=False)
    _patch.state["mask"] = None
    monkeypatch.setattr(shutil, "copy2", lambda src, dst: copies.append((src, dst)))
    export_mp4.on_export_mp4_requested(w, _instance(fmt="mp4", path=Path("/a.mp4")))
    assert copies == [("/a.mp4", "/d/out.mp4")]
    assert ("_show_status", ("TR[status.mp4_copied|{'dest': '/d/out.mp4'}]",), {}) in w.log
    assert _patch.workers == []


def test_the_worker_starts_with_the_clip_facts(_patch) -> None:
    w = FakeWindow(frame_range=(3, 9))
    export_mp4.on_export_mp4_requested(w, _instance(fmt="dicom"))
    kwargs = _patch.workers[0].kwargs
    assert kwargs["source_path"] == Path("/a.dcm")
    assert kwargs["dest_path"] == "/d/out.mp4"
    assert kwargs["media_format"] == "dicom"
    assert kwargs["frame_time_ms"] == 40.0
    assert kwargs["mask"] == "MASK"
    assert kwargs["frame_range"] == (3, 9)
    assert kwargs["parent"] is w
    assert ("_show_status", ("TR[status.mp4_exporting]",), {}) in w.log


def test_the_worker_signals_are_queued(_patch) -> None:
    w = FakeWindow()
    export_mp4.on_export_mp4_requested(w, _instance())
    log = _patch.state["signal_log"]
    names = [e[0] for e in log if e[0].endswith(".connect")]
    assert names == ["signal.progress.connect", "signal.finished.connect", "signal.failed.connect"]
    from PySide6.QtCore import Qt

    progress = [e for e in log if e[0] == "signal.progress.connect"]
    assert progress[0][1] == (w._on_mp4_export_progress, Qt.ConnectionType.QueuedConnection)


def test_the_worker_enters_the_global_pool(_patch) -> None:
    w = FakeWindow()
    export_mp4.on_export_mp4_requested(w, _instance())
    assert _patch.state["pool_log"] == [("start", (_patch.workers[0],), {})]


def test_export_privacy_choice_overrides_viewer_setting(_patch) -> None:
    w = FakeWindow(phi=False, frame_range=((3, 9), True))
    export_mp4.on_export_mp4_requested(w, _instance())
    assert _patch.state["masker_args"][1] is True
    assert _patch.workers[0].kwargs["frame_range"] == (3, 9)


def test_export_privacy_can_be_disabled(_patch) -> None:
    w = FakeWindow(phi=True, frame_range=(None, False))
    export_mp4.on_export_mp4_requested(w, _instance())
    assert _patch.state["masker_args"][1] is False


# ── burn-in ───────────────────────────────────────────────────────


def test_without_a_layer_the_burn_in_switch_is_not_offered(_patch) -> None:
    w = FakeWindow(frame_range=(3, 9))
    export_mp4.on_export_mp4_requested(w, _instance(fmt="dicom"))
    _name, _args, kwargs = [e for e in w.log if e[0] == "_ask_frame_range"][0]
    assert kwargs["offer_burn_in"] is False
    assert _patch.workers[0].kwargs["burn_layer"] is None


def test_choosing_burn_in_hands_the_worker_the_layer_in_colour(_patch) -> None:
    from echo_personal_tool.application.controller.burn_in import source_for
    from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement

    layer = source_for(
        measurements=[
            LinearMeasurement("GB-L", 10.0, 5.0, frame_index=0, start=(1.0, 2.0), end=(9.0, 8.0))
        ]
    )
    w = FakeWindow(frame_range=((3, 9), True, True), layer=layer)
    export_mp4.on_export_mp4_requested(w, _instance(fmt="dicom"))
    _name, _args, kwargs = [e for e in w.log if e[0] == "_ask_frame_range"][0]
    assert kwargs["offer_burn_in"] is True
    sent = _patch.workers[0].kwargs["burn_layer"]
    assert sent is not None and sent.color is True  # MP4 keeps the cyan layer


def test_not_choosing_burn_in_sends_no_layer_even_when_one_existed(_patch) -> None:
    w = FakeWindow(frame_range=((3, 9), True, False), layer=object())
    export_mp4.on_export_mp4_requested(w, _instance(fmt="dicom"))
    assert _patch.workers[0].kwargs["burn_layer"] is None


def test_a_plain_mp4_copy_is_skipped_when_a_layer_must_be_burned(_patch, monkeypatch) -> None:
    """The fast byte-for-byte copy would silently drop the layer."""
    from echo_personal_tool.application.controller.burn_in import source_for
    from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement

    layer = source_for(
        measurements=[
            LinearMeasurement("GB-L", 10.0, 5.0, frame_index=0, start=(1.0, 2.0), end=(9.0, 8.0))
        ]
    )
    copies: list = []
    w = FakeWindow(phi=False, frame_range=(None, True, True), layer=layer)
    _patch.state["mask"] = None
    monkeypatch.setattr(shutil, "copy2", lambda src, dst: copies.append((src, dst)))
    export_mp4.on_export_mp4_requested(w, _instance(fmt="mp4", path=Path("/a.mp4")))
    assert copies == []
    assert len(_patch.workers) == 1
