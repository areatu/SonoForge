"""Auto-view corpus: relocatable sources, roots, UID relocation, curation, settings."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from echo_personal_tool.application import auto_view_sink
from echo_personal_tool.application.confirmed_material import ConfirmedMaterial
from echo_personal_tool.domain.models.view_recognition import UNKNOWN_VIEW
from echo_personal_tool.infrastructure import local_ml_storage
from echo_personal_tool.infrastructure.dicom_uid_index import index_sop_uids
from echo_personal_tool.infrastructure.view_recognition_dataset import (
    build_dicom_clip_provider,
    encode_source_path,
    load_manifest,
    load_roots,
    locate_source,
    resolve_source_path,
    save_roots,
)


def _material(path: Path, *, sop: str = "1.2.3.4", study: str = "study-1", view: str = "A4C") -> ConfirmedMaterial:
    return ConfirmedMaterial(study, "1.2.3", sop, path, "dicom", 0, view, True)


def _write_dicom(path: Path, sop: str) -> Path:
    from pydicom.dataset import FileDataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, generate_uid

    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.3.1"
    meta.MediaStorageSOPInstanceUID = sop
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.ImplementationClassUID = generate_uid()
    dataset = FileDataset(str(path), {}, file_meta=meta, preamble=b"\0" * 128)
    dataset.SOPInstanceUID = sop
    dataset.SOPClassUID = meta.MediaStorageSOPClassUID
    dataset.Modality = "US"
    path.parent.mkdir(parents=True, exist_ok=True)
    dataset.save_as(path, enforce_file_format=True)
    return path


# ── source encoding ─────────────────────────────────────────────────────


def test_deepest_root_wins_and_round_trips(tmp_path: Path) -> None:
    roots = {"all": tmp_path / "data", "echo": tmp_path / "data" / "echo"}
    clip = tmp_path / "data" / "echo" / "p1" / "c.dcm"
    encoded = encode_source_path(clip, tmp_path / "av", roots)
    assert encoded == "@echo/p1/c.dcm"
    assert resolve_source_path(encoded, tmp_path / "av", roots) == roots["echo"] / "p1" / "c.dcm"


def test_unmapped_root_raises_key_error(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        resolve_source_path("@gone/c.dcm", tmp_path, {})


def test_roots_file_round_trip_and_rejects_bad_names(tmp_path: Path) -> None:
    save_roots(tmp_path, {"echo": tmp_path / "e"})
    assert load_roots(tmp_path) == {"echo": tmp_path / "e"}
    with pytest.raises(ValueError):
        save_roots(tmp_path, {"../x": tmp_path})
    (tmp_path / "roots.json").write_text("not json", encoding="utf-8")
    assert load_roots(tmp_path) == {}


def test_locate_source_keeps_legacy_cwd_relative_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "legacy").mkdir()
    (tmp_path / "legacy" / "c.dcm").write_bytes(b"x")
    assert locate_source("legacy/c.dcm", tmp_path / "manifests") == Path("legacy/c.dcm")


def test_clip_provider_reads_roots_json_next_to_the_manifest(tmp_path: Path) -> None:
    seen: list[Path] = []

    class Reader:
        def read_pixels(self, path: Path, frame_index: int = 0) -> np.ndarray:
            seen.append(path)
            return np.zeros((2, 2), dtype=np.float32)

    save_roots(tmp_path / "av", {"echo": tmp_path / "moved"})
    build_dicom_clip_provider(Reader(), n_frames=1, root=tmp_path / "av")("@echo/p1/c.dcm")
    assert seen == [tmp_path / "moved" / "p1" / "c.dcm"]


# ── roots workflow ──────────────────────────────────────────────────────


def test_record_uses_roots_and_moving_data_needs_only_a_root_change(tmp_path: Path) -> None:
    av = tmp_path / "av"
    auto_view_sink.set_roots(av, {"echo": tmp_path / "old"})
    auto_view_sink.record(_material(tmp_path / "old" / "p1" / "c.dcm"), av)
    sample = load_manifest(auto_view_sink.manifest_path(av)).samples[0]
    assert sample.source_path == "@echo/p1/c.dcm"

    auto_view_sink.set_roots(av, {"echo": tmp_path / "new"})
    assert resolve_source_path(sample.source_path, av) == tmp_path / "new" / "p1" / "c.dcm"


def test_rebase_rewrites_resolvable_rows_into_root_form(tmp_path: Path) -> None:
    av = tmp_path / "av"
    auto_view_sink.record(_material(tmp_path / "data" / "c.dcm"), av)
    assert not load_manifest(auto_view_sink.manifest_path(av)).samples[0].source_path.startswith("@")
    auto_view_sink.set_roots(av, {"data": tmp_path / "data"})
    assert auto_view_sink.rebase_to_roots(av) == 1
    assert load_manifest(auto_view_sink.manifest_path(av)).samples[0].source_path == "@data/c.dcm"


def test_set_roots_requires_absolute_folders(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        auto_view_sink.set_roots(tmp_path, {"rel": Path("relative/folder")})


# ── relocation by UID ───────────────────────────────────────────────────


def test_index_finds_dicom_by_uid_and_skips_other_files(tmp_path: Path) -> None:
    _write_dicom(tmp_path / "a" / "IMG0001", "1.2.3.4")
    (tmp_path / "a" / "notes.txt").write_text("not dicom", encoding="utf-8")
    assert index_sop_uids(tmp_path, {"1.2.3.4"}) == {"1.2.3.4": tmp_path / "a" / "IMG0001"}


def test_relocate_missing_refinds_moved_clips(tmp_path: Path) -> None:
    av = tmp_path / "av"
    old = _write_dicom(tmp_path / "old" / "c.dcm", "1.2.3.4")
    auto_view_sink.record(_material(old), av)
    moved = tmp_path / "new" / "renamed" / "IMG0042"
    moved.parent.mkdir(parents=True)
    old.rename(moved)

    assert auto_view_sink.inventory(av)["missing"] == 1
    assert auto_view_sink.relocate_missing(av, tmp_path / "new") == {"fixed": 1, "missing": 0}
    assert auto_view_sink.inventory(av)["missing"] == 0


def test_relocate_with_nothing_missing_does_not_scan(tmp_path: Path) -> None:
    av = tmp_path / "av"
    auto_view_sink.record(_material(_write_dicom(tmp_path / "c.dcm", "1.2.3.4")), av)
    assert auto_view_sink.relocate_missing(av, tmp_path / "nowhere") == {"fixed": 0, "missing": 0}


# ── curation / read model ───────────────────────────────────────────────


def test_inventory_counts_balance_and_hides_identifiers(tmp_path: Path) -> None:
    av = tmp_path / "av"
    auto_view_sink.record(_material(tmp_path / "a.dcm", sop="1.1", study="s1", view="A4C"), av)
    auto_view_sink.record(_material(tmp_path / "b.dcm", sop="1.2", study="s1", view="PLAX"), av)
    inventory = auto_view_sink.inventory(av)
    assert inventory["total"] == 2 and inventory["studies"] == 1 and inventory["missing"] == 2
    assert inventory["per_view"] == {"A4C": 1, "PLAX": 1}
    assert "A3C" in inventory["uncovered"] and "A4C" not in inventory["uncovered"]
    visible = json.dumps([{k: v for k, v in row.items() if k != "sample_id"} for row in inventory["rows"]])
    assert "1.1" not in visible and str(tmp_path) not in visible


def test_relabel_and_remove(tmp_path: Path) -> None:
    av = tmp_path / "av"
    auto_view_sink.record(_material(tmp_path / "a.dcm", sop="1.1"), av)
    auto_view_sink.record(_material(tmp_path / "b.dcm", sop="1.2"), av)
    assert auto_view_sink.relabel(av, {"1.1"}, "A2C") == 1
    assert {s.sample_id: s.view for s in load_manifest(auto_view_sink.manifest_path(av)).samples} == {
        "1.1": "A2C",
        "1.2": "A4C",
    }
    assert auto_view_sink.relabel(av, {"1.2"}, UNKNOWN_VIEW) == 1
    assert auto_view_sink.remove(av, {"1.1"}) == 1
    assert load_manifest(auto_view_sink.manifest_path(av)).samples == ()


# ── location setting ────────────────────────────────────────────────────


@pytest.fixture
def config_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv(auto_view_sink.AUTO_VIEW_ENV, raising=False)
    monkeypatch.setattr(local_ml_storage, "settings_path", lambda: tmp_path / "cfg" / "local-ml.json")
    return tmp_path


def test_directory_defaults_to_archive_subfolder(config_home: Path) -> None:
    local_ml_storage.save_settings(enabled=True, directory=config_home / "arch", quota_bytes=64 * 1024**2)
    assert auto_view_sink.auto_view_directory() == (config_home / "arch" / "view-recognition").resolve()


def test_explicit_directory_setting_wins_and_old_files_stay_valid(config_home: Path) -> None:
    local_ml_storage.save_settings(
        enabled=False,
        directory=config_home / "arch",
        quota_bytes=64 * 1024**2,
        auto_view_directory=config_home / "elsewhere",
    )
    assert auto_view_sink.auto_view_directory() == (config_home / "elsewhere").resolve()
    assert local_ml_storage.load_settings()["enabled"] is False


def test_relative_directory_is_rejected(config_home: Path) -> None:
    with pytest.raises(ValueError):
        local_ml_storage.save_settings(
            enabled=True,
            directory=config_home / "arch",
            quota_bytes=64 * 1024**2,
            auto_view_directory=Path("relative"),
        )


def test_directory_from_desk_fields(tmp_path: Path) -> None:
    assert auto_view_sink.directory_from("", str(tmp_path / "arch")) == (tmp_path / "arch" / "view-recognition")
    assert auto_view_sink.directory_from(str(tmp_path / "x"), str(tmp_path / "arch")) == tmp_path / "x"
    with pytest.raises(ValueError):
        auto_view_sink.directory_from("relative", "")
