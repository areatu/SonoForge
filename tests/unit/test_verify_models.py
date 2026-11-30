"""Tests for scripts/verify_models.py (integrity + contract + smoke report)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scripts import verify_models as vm

from echo_personal_tool.infrastructure.onnx_contract import reset_integrity_cache


@dataclass
class _Arg:
    name: str
    shape: list[Any]


class _Session:
    def __init__(self, *, inert: bool = False, output_name: str = "logits") -> None:
        self.inert = inert
        self.output_name = output_name

    def get_inputs(self) -> list[_Arg]:
        return [_Arg("input", ["batch", 3, 8, 8])]

    def get_outputs(self) -> list[_Arg]:
        return [_Arg(self.output_name, ["batch", 1, 8, 8])]

    def run(self, _names: list[str], feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        x = feeds["input"]
        return [np.zeros_like(x[:, :1]) if self.inert else x[:, :1]]


ENTRY_ONNX = {"input_name": "input", "output_name": "logits", "input_shape": [1, 3, 8, 8], "output_shape": [1, 1, 8, 8]}


@pytest.fixture(autouse=True)
def _fresh_cache() -> None:
    reset_integrity_cache()


def _models_dir(tmp_path: Path, *, sha: str | None = "auto", sidecar: bool = False) -> Path:
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True)
    (models_dir / "m.onnx").write_bytes(b"graph")
    if sidecar:
        (models_dir / "m.onnx.data").write_bytes(b"weights")
    entry: dict[str, Any] = {"filename": "m.onnx", "onnx": ENTRY_ONNX}
    if sha == "auto":
        entry["sha256"] = hashlib.sha256(b"graph").hexdigest()
    elif sha:
        entry["sha256"] = sha
    manifest = {"models": {"m": entry, "absent": {"filename": "nope.onnx"}}}
    (models_dir / "model_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return models_dir


def _entry(models_dir: Path) -> dict[str, Any]:
    return json.loads((models_dir / "model_manifest.json").read_text(encoding="utf-8"))["models"]["m"]


def test_verified_model_passes(tmp_path: Path) -> None:
    models_dir = _models_dir(tmp_path)
    row = vm.verify_entry("m", _entry(models_dir), models_dir, session_factory=lambda _p: _Session())
    assert row["status"] == "ok"
    assert row["integrity"] == "verified"


def test_inert_model_fails_smoke(tmp_path: Path) -> None:
    models_dir = _models_dir(tmp_path)
    row = vm.verify_entry("m", _entry(models_dir), models_dir, session_factory=lambda _p: _Session(inert=True))
    assert row["status"] == "fail"
    assert any("identical" in p for p in row["problems"])


def test_contract_and_digest_failures(tmp_path: Path) -> None:
    models_dir = _models_dir(tmp_path)
    row = vm.verify_entry("m", _entry(models_dir), models_dir, session_factory=lambda _p: _Session(output_name="out"))
    assert row["status"] == "fail"
    bad = _models_dir(tmp_path / "bad", sha="0" * 64)
    row = vm.verify_entry("m", _entry(bad), bad, session_factory=lambda _p: _Session())
    assert row["integrity"] == "mismatch"


def test_unpinned_sidecar_warns_then_pin_records_digests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    models_dir = _models_dir(tmp_path, sidecar=True)
    row = vm.verify_entry("m", _entry(models_dir), models_dir, session_factory=lambda _p: _Session())
    assert row["status"] == "warn"
    assert row["integrity"] == "weights_unverified"

    monkeypatch.setattr(vm, "_open_session", lambda _p: _Session())
    monkeypatch.setattr(vm, "verify_entry", _with_fake_session(vm.verify_entry))
    report = vm.verify_models(models_dir, pin=True)
    assert report["failed"] == []
    pinned = _entry(models_dir)
    assert pinned["external_data_sha256"] == hashlib.sha256(b"weights").hexdigest()
    absent = next(r for r in report["rows"] if r["model_id"] == "absent")
    assert absent["status"] == "absent"


def _with_fake_session(fn: Any) -> Any:
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        kwargs["session_factory"] = lambda _p: _Session()
        return fn(*args, **kwargs)

    return wrapper


def test_main_exit_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    models_dir = _models_dir(tmp_path, sha="0" * 64)
    monkeypatch.setattr(vm, "verify_entry", _with_fake_session(vm.verify_entry))
    report_path = tmp_path / "out" / "verify.json"
    assert vm.main(["--models-dir", str(models_dir), "--report", str(report_path)]) == 1
    assert json.loads(report_path.read_text(encoding="utf-8"))["failed"] == ["m"]
    assert vm.main(["--models-dir", str(tmp_path / "missing")]) == 2
