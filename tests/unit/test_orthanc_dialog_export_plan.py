"""Unit tests for planning Orthanc session disk exports (seam 110).

``presentation.orthanc_dialog.export_plan.plan_session_export`` maps
cached ``.dcm`` files to ``Instance/<study #>/<short-sop>.dcm``,
skipping empty study folders, reusing an ``Instance`` target root and
resolving short-name collisions with ``-N`` suffixes.
"""

from __future__ import annotations

from pathlib import Path

from echo_personal_tool.presentation.orthanc_dialog.export_plan import (
    plan_session_export,
)


def test_maps_studies_to_numbered_folders_and_skips_empty_studies(
    tmp_path: Path,
) -> None:
    session_dir = tmp_path / "session"
    empty_study = session_dir / "study_a_empty"
    empty_study.mkdir(parents=True)
    (empty_study / "notes.txt").write_text("ignore", encoding="utf-8")

    filled_study = session_dir / "study_b"
    filled_study.mkdir()
    dcm = filled_study / "clip.dcm"
    dcm.write_bytes(b"DICM")

    target = tmp_path / "out"
    plan = plan_session_export(session_dir, target, sop_uid_for=lambda _p: "1.2.3.4.98765")

    # study_a_empty had ordinal 1 (skipped before mkdir); study_b is ordinal 2
    assert plan == [(dcm, target / "Instance" / "2" / "98765.dcm")]
    assert not (target / "Instance" / "1").exists()


def test_reuses_target_dir_when_already_named_instance(tmp_path: Path) -> None:
    session_dir = tmp_path / "session"
    study_dir = session_dir / "study_1"
    study_dir.mkdir(parents=True)
    dcm = study_dir / "a.dcm"
    dcm.write_bytes(b"DICM")

    target = tmp_path / "instance"
    plan = plan_session_export(session_dir, target, sop_uid_for=lambda _p: "")

    assert plan == [(dcm, target / "1" / "a.dcm")]


def test_disambiguates_collisions_and_sanitizes_empty_stems(tmp_path: Path) -> None:
    session_dir = tmp_path / "session"
    study_dir = session_dir / "study_1"
    study_dir.mkdir(parents=True)
    first = study_dir / "one.dcm"
    second = study_dir / "two.dcm"
    third = study_dir / "three.dcm"
    for f in (first, second, third):
        f.write_bytes(b"DICM")

    target = tmp_path / "export"
    existing_study_dir = target / "Instance" / "1"
    existing_study_dir.mkdir(parents=True)
    (existing_study_dir / "image.dcm").write_bytes(b"PREEXISTING")

    plan = plan_session_export(session_dir, target, sop_uid_for=lambda _p: ".....")

    assert [dest.name for _, dest in plan] == [
        "image-2.dcm",
        "image-3.dcm",
        "image-4.dcm",
    ]
