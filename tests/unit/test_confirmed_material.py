"""Fan-out of a confirmed contour to the optional Auto-view and Gold sinks."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.application import auto_view_sink
from echo_personal_tool.application import training_archive_runtime as runtime
from echo_personal_tool.application.auto_view_sink import auto_view_split, manifest_path
from echo_personal_tool.application.confirmed_material import (
    ConfirmedMaterial,
    build_material,
    material_from_instance,
)
from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.domain.models.metadata import InstanceMetadata
from echo_personal_tool.domain.models.view_recognition import (
    UNKNOWN_VIEW,
    ViewDecision,
    ViewDecisionSource,
    ViewRecognitionManifest,
    ViewRecognitionSample,
    ViewSampleMetadata,
)
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.infrastructure.view_recognition_dataset import (
    build_dicom_clip_provider,
    encode_source_path,
    load_manifest,
    save_manifest,
)


def _instance(path: Path | None, *, sop: str = "1.2.3.4", media_format: str = "dicom") -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid=sop,
        series_uid="1.2.3",
        modality="US",
        number_of_frames=10,
        pixel_spacing=(0.3, 0.3),
        frame_time_ms=20.0,
        series_description="",
        path=path,
        media_format=media_format,
    )


def _state(instance: InstanceMetadata | None, *contours: Contour, frame: int = 2) -> ViewerState:
    return ViewerState(
        instance=instance,
        current_frame_index=frame,
        total_frames=10,
        frame_time_ms=20.0,
        is_playing=False,
        contours=tuple(contours),
    )


def _material(path: Path, *, study: str = "study-1", view: str = "A4C") -> ConfirmedMaterial:
    return ConfirmedMaterial(
        study_uid=study,
        series_uid="1.2.3",
        sop_instance_uid="1.2.3.4",
        instance_path=path,
        media_format="dicom",
        frame_index=2,
        view=view,
        view_is_manual=False,
    )


# ── schema / writer ────────────────────────────────────────────────────


def test_metadata_identity_fields_round_trip_and_old_dicts_still_load() -> None:
    meta = ViewSampleMetadata(study_uid="s", series_uid="r", sop_instance_uid="i", view_source="manual")
    assert ViewSampleMetadata.from_dict(meta.to_dict()) == meta
    legacy = ViewSampleMetadata.from_dict({"protocol_name": "AP4"})
    assert legacy.protocol_name == "AP4" and legacy.view_source == "" and legacy.sop_instance_uid == ""


def test_save_manifest_round_trips_through_load_manifest(tmp_path: Path) -> None:
    manifest = ViewRecognitionManifest(samples=(ViewRecognitionSample("s1", "a.dcm", "A4C", "train"),))
    target = tmp_path / "nested" / "manifest.json"
    save_manifest(target, manifest)
    assert load_manifest(target) == manifest


def test_clip_provider_resolves_relative_paths_against_root(tmp_path: Path) -> None:
    seen: list[Path] = []

    class Reader:
        def read_pixels(self, path: Path, frame_index: int = 0) -> np.ndarray:
            seen.append(path)
            return np.zeros((2, 2), dtype=np.float32)

    build_dicom_clip_provider(Reader(), n_frames=1, root=tmp_path)("../clips/a.dcm")
    build_dicom_clip_provider(Reader(), n_frames=1, root=tmp_path)(str(tmp_path / "abs.dcm"))
    assert seen == [tmp_path / "../clips/a.dcm", tmp_path / "abs.dcm"]


# ── material capture ───────────────────────────────────────────────────


def test_material_takes_the_view_of_confirmed_contours_on_the_frame(tmp_path: Path) -> None:
    contour = Contour("ED", view="A2C", frame_index=2)
    pending = Contour("ES", view="A4C", frame_index=2, review_pending=True)
    material = build_material(_state(_instance(tmp_path / "a.dcm"), contour, pending), "study-1")
    assert material is not None
    assert material.view == "A2C" and not material.view_is_manual
    assert material.clip_uid == "1.2.3.4" and material.frame_index == 2


def test_material_with_mixed_views_is_not_auto_view_ready(tmp_path: Path) -> None:
    state = _state(_instance(tmp_path / "a.dcm"), Contour("ED", view="A2C", frame_index=2), Contour("ED", view="A4C"))
    material = build_material(state, "study-1")
    assert material is not None and material.view == UNKNOWN_VIEW and not material.auto_view_ready


def test_persisted_manual_view_wins_over_contour_view(tmp_path: Path) -> None:
    calls: list[tuple[str, str]] = []

    def lookup(study: str, key: str) -> ViewDecision | None:
        calls.append((study, key))
        return ViewDecision(study, key, "PLAX", ViewDecisionSource.MANUAL, 1.0, None) if key == "1.2.3.4" else None

    material = build_material(_state(_instance(tmp_path / "a.dcm"), Contour("ED", view="A4C")), "study-1", lookup)
    assert material is not None and material.view == "PLAX" and material.view_is_manual
    assert calls[0] == ("study-1", "1.2.3.4")


def test_failing_manual_lookup_never_blocks_capture(tmp_path: Path) -> None:
    def broken(study: str, key: str) -> ViewDecision | None:
        raise OSError("store unavailable")

    material = build_material(_state(_instance(tmp_path / "a.dcm"), Contour("ED", view="A4C")), "s", broken)
    assert material is not None and material.view == "A4C"


def test_no_instance_means_no_material() -> None:
    assert build_material(_state(None), "s") is None


# ── Auto-view sink ─────────────────────────────────────────────────────


def test_split_is_deterministic_per_study() -> None:
    assert auto_view_split("study-1") == auto_view_split("study-1")
    assert {auto_view_split(f"study-{i}") for i in range(200)} == {"train", "val"}


def test_source_path_is_relative_to_the_manifest_directory(tmp_path: Path) -> None:
    clip = tmp_path / "studies" / "p1" / "clip.dcm"
    manifest_dir = tmp_path / "archive" / "view-recognition"
    assert encode_source_path(clip, manifest_dir, {}) == "../../studies/p1/clip.dcm"


def test_record_writes_manual_clip_grain_sample_without_absolute_path(tmp_path: Path) -> None:
    directory = tmp_path / "archive" / "view-recognition"
    clip = tmp_path / "studies" / "clip.dcm"
    auto_view_sink.record(_material(clip, view="A4C"), directory)
    auto_view_sink.record(_material(clip, view="A2C"), directory)  # re-confirmation replaces

    raw = json.loads(manifest_path(directory).read_text(encoding="utf-8"))
    assert str(tmp_path) not in json.dumps(raw)
    manifest = load_manifest(manifest_path(directory))
    assert len(manifest.samples) == 1
    sample = manifest.samples[0]
    assert sample.sample_id == "1.2.3.4" and sample.view == "A2C"
    assert sample.split == auto_view_split("study-1")
    assert (directory / sample.source_path).resolve() == clip.resolve()
    assert sample.metadata is not None
    assert sample.metadata.view_source == "manual"
    assert (sample.metadata.study_uid, sample.metadata.sop_instance_uid) == ("study-1", "1.2.3.4")


def test_record_unknown_removes_the_clip(tmp_path: Path) -> None:
    auto_view_sink.record(_material(tmp_path / "c.dcm"), tmp_path)
    assert auto_view_sink.record(_material(tmp_path / "c.dcm", view=UNKNOWN_VIEW), tmp_path) is None
    assert load_manifest(manifest_path(tmp_path)).samples == ()


def test_record_unknown_on_empty_corpus_writes_nothing(tmp_path: Path) -> None:
    auto_view_sink.record(_material(tmp_path / "c.dcm", view=UNKNOWN_VIEW), tmp_path)
    assert not manifest_path(tmp_path).exists()


def test_material_from_instance_is_a_manual_clip_confirmation(tmp_path: Path) -> None:
    material = material_from_instance(_instance(tmp_path / "a.dcm"), "study-1", "ap4")
    assert material.view == "A4C" and material.view_is_manual and material.auto_view_ready


# ── runtime bridge ─────────────────────────────────────────────────────


class _Controller:
    def __init__(self, study_uid: str = "study-1") -> None:
        self.study_uid = study_uid
        self.gold_calls: list[dict[str, object]] = []

    def _resolve_study_uid(self, instance: object = None) -> str:
        return self.study_uid

    def save_gold_annotation(self, *, phase: str, frame_index: int, chamber: str = "LV") -> None:
        self.gold_calls.append({"phase": phase, "frame_index": frame_index, "chamber": chamber})


class _Capture:
    def __init__(self, path: Path) -> None:
        self.archive = SimpleNamespace(path=path)
        self.seen: list[ConfirmedMaterial | None] = []
        self.controller: object = None

    def confirm(self, instance_key: str, frame_index: int) -> None:
        self.seen.append(runtime.in_flight_material(self.controller))


@pytest.fixture
def bound(tmp_path: Path):
    controller = _Controller()
    capture = _Capture(tmp_path / "archive" / "measurement-training.sqlite3")
    capture.controller = controller
    holder = {"state": _state(_instance(tmp_path / "clip.dcm"), Contour("ED", view="A4C", frame_index=2))}
    runtime.bind_archive(controller, capture, lambda: holder["state"])  # type: ignore[arg-type]
    yield controller, capture, holder
    runtime.bind_archive(controller, None, lambda: holder["state"])


def test_confirm_pairs_receipt_with_material_only_while_saving(bound) -> None:
    controller, capture, _ = bound
    runtime.confirm_archive(controller)
    assert capture.seen and capture.seen[0] is not None and capture.seen[0].view == "A4C"
    assert runtime.in_flight_material(controller) is None


def test_export_auto_view_writes_to_the_configured_folder_and_confirms_view(
    bound, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, _, holder = bound
    monkeypatch.setenv(auto_view_sink.AUTO_VIEW_ENV, str(tmp_path / "av"))
    confirmed: list[ConfirmedMaterial] = []
    runtime.bind_view_confirmer(controller, confirmed.append)
    material = build_material(holder["state"], "study-1")
    assert material is not None
    written = runtime.export_auto_view(controller, material)
    assert written == tmp_path / "av" / "manifest.json"
    assert load_manifest(written).samples[0].view == "A4C"
    assert [m.view for m in confirmed] == ["A4C"]
    runtime.bind_view_confirmer(controller, None)


def test_export_auto_view_does_not_need_the_training_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(auto_view_sink.AUTO_VIEW_ENV, str(tmp_path / "av"))
    written = runtime.export_auto_view(_Controller(), _material(tmp_path / "c.dcm"))
    assert written is not None and written.is_file()


def test_already_manual_view_is_not_reconfirmed(bound, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    controller, _, _ = bound
    monkeypatch.setenv(auto_view_sink.AUTO_VIEW_ENV, str(tmp_path / "av"))
    confirmed: list[ConfirmedMaterial] = []
    runtime.bind_view_confirmer(controller, confirmed.append)
    runtime.export_auto_view(controller, replace(_material(tmp_path / "c.dcm"), view_is_manual=True))
    assert confirmed == []
    runtime.bind_view_confirmer(controller, None)


def test_export_gold_delegates_only_while_the_confirmed_clip_is_on_screen(bound, tmp_path: Path) -> None:
    controller, _, holder = bound
    material = build_material(holder["state"], "study-1")
    assert material is not None
    assert runtime.export_gold(controller, material, chamber="LV", phase="ED")
    assert controller.gold_calls == [{"phase": "ED", "frame_index": 2, "chamber": "LV"}]

    holder["state"] = replace(holder["state"], instance=_instance(tmp_path / "other.dcm", sop="9.9"))
    assert not runtime.export_gold(controller, material, chamber="LV", phase="ED")
    assert len(controller.gold_calls) == 1


def test_unbound_controller_exports_no_gold(tmp_path: Path) -> None:
    assert not runtime.export_gold(_Controller(), _material(tmp_path / "c.dcm"), chamber="LV", phase="ED")


def test_export_auto_view_without_a_folder_is_a_no_op(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auto_view_sink, "auto_view_directory", lambda: None)
    assert runtime.export_auto_view(_Controller(), _material(tmp_path / "c.dcm")) is None


def test_lav_a2c_receipt_overrides_stale_a4c_in_auto_view_manifest(bound, tmp_path, monkeypatch):
    from echo_personal_tool.application.confirmed_material import material_for_receipt
    from echo_personal_tool.domain.models.training_archive import ArchiveContext
    from echo_personal_tool.domain.services.training_archive import archive_decision, make_archive_sample

    controller, _, holder = bound
    state = holder["state"]
    contour = Contour("ES", view="A2C", chamber="LA", frame_index=2, points=[(1, 1), (8, 1), (1, 8)])
    sample = make_archive_sample(
        contour, np.zeros((16, 16), dtype=np.uint8), ArchiveContext("p", "s", "ser", "clip", "test"), "sample"
    )
    decision = archive_decision(sample)
    assert decision.view == "A2C"
    stale = build_material(state, "study-1")
    assert stale is not None and stale.view == "A4C"
    material = material_for_receipt(replace(stale, view_is_manual=True), decision)
    assert material is not None and material.view == "A2C" and not material.view_is_manual
    assert material.clip_uid == stale.clip_uid and material.frame_index == 2
    assert material_for_receipt(stale, replace(decision, frame_index=3)) is None
    monkeypatch.setenv(auto_view_sink.AUTO_VIEW_ENV, str(tmp_path / "av"))
    confirmed = []
    runtime.bind_view_confirmer(controller, confirmed.append)
    try:
        auto_view_sink.record(stale, tmp_path / "av")
        manifest = runtime.export_auto_view(controller, material)
        assert manifest is not None
        assert [(s.sample_id, s.view) for s in load_manifest(manifest).samples] == [(stale.clip_uid, "A2C")]
        assert confirmed == [material]
    finally:
        runtime.bind_view_confirmer(controller, None)
