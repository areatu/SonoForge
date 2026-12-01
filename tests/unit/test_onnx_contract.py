"""Tests for ONNX integrity / I/O-contract / smoke helpers (onnx_contract)."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from echo_personal_tool.infrastructure import onnx_contract as oc
from echo_personal_tool.infrastructure.onnx_contract import (
    UNVERIFIED,
    VERIFIED,
    WEIGHTS_UNVERIFIED,
    ModelIntegrityError,
    OnnxIoContract,
    apply_model_digests,
    contract_problems,
    external_data_path,
    file_sha256,
    integrity_status,
    smoke_problems,
)


@dataclass
class _Arg:
    name: str
    shape: list[Any]


@dataclass
class _FakeSession:
    inputs: list[_Arg]
    outputs: list[_Arg]
    behaviour: str = "echo"
    calls: list[dict[str, np.ndarray]] = field(default_factory=list)

    def get_inputs(self) -> list[_Arg]:
        return self.inputs

    def get_outputs(self) -> list[_Arg]:
        return self.outputs

    def run(self, _names: list[str], feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.calls.append(feeds)
        x = next(iter(feeds.values()))
        if self.behaviour == "inert":
            return [np.zeros((x.shape[0], 1, x.shape[2], x.shape[3]), dtype=np.float32)]
        if self.behaviour == "nan":
            return [np.full((x.shape[0], 1, x.shape[2], x.shape[3]), np.nan, dtype=np.float32)]
        if self.behaviour == "wrong_shape":
            return [x[:, :1, ::2, ::2]]
        return [x[:, :1]]


SEG_ENTRY = {
    "onnx": {
        "input_name": "input",
        "output_name": "logits",
        "input_shape": [1, 3, 112, 112],
        "output_shape": [1, 1, 112, 112],
    }
}


def _seg_session(**kwargs: Any) -> _FakeSession:
    return _FakeSession(
        inputs=[_Arg("input", ["batch", 3, 112, 112])],
        outputs=[_Arg("logits", ["batch", 1, 112, 112])],
        **kwargs,
    )


@pytest.fixture(autouse=True)
def _fresh_cache() -> None:
    oc.reset_integrity_cache()


# --- integrity --------------------------------------------------------------


def test_file_sha256_streams_matches_hashlib(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    payload = b"x" * (3 * (1 << 20) + 17)
    path.write_bytes(payload)
    assert file_sha256(path) == hashlib.sha256(payload).hexdigest()


def test_integrity_unverified_without_digest(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"graph")
    assert integrity_status(path, None) == UNVERIFIED


def test_integrity_verified_graph_only(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"graph")
    assert integrity_status(path, hashlib.sha256(b"graph").hexdigest()) == VERIFIED


def test_integrity_mismatch_raises(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"graph")
    with pytest.raises(ModelIntegrityError, match="integrity check failed"):
        integrity_status(path, "0" * 64)


def test_sidecar_without_pinned_digest_is_weights_unverified(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"graph")
    external_data_path(path).write_bytes(b"weights")
    assert integrity_status(path, hashlib.sha256(b"graph").hexdigest()) == WEIGHTS_UNVERIFIED


def test_sidecar_digest_verified_and_tamper_detected(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"graph")
    sidecar = external_data_path(path)
    sidecar.write_bytes(b"weights")
    graph_sha = hashlib.sha256(b"graph").hexdigest()
    weights_sha = hashlib.sha256(b"weights").hexdigest()
    assert integrity_status(path, graph_sha, external_sha256=weights_sha) == VERIFIED
    sidecar.write_bytes(b"swapped weights")
    with pytest.raises(ModelIntegrityError, match=r"m\.onnx\.data"):
        integrity_status(path, graph_sha, external_sha256=weights_sha)


def test_pinned_sidecar_missing_raises(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"graph")
    with pytest.raises(ModelIntegrityError, match="missing"):
        integrity_status(path, hashlib.sha256(b"graph").hexdigest(), external_sha256="ab" * 32)


def test_confirmed_digest_is_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"graph")
    expected = hashlib.sha256(b"graph").hexdigest()
    calls: list[Path] = []
    real = oc.file_sha256

    def counting(p: Path) -> str:
        calls.append(p)
        return real(p)

    monkeypatch.setattr(oc, "file_sha256", counting)
    integrity_status(path, expected)
    integrity_status(path, expected)
    assert len(calls) == 1


def test_apply_model_digests_pins_both_and_drops_stale(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"graph")
    sidecar = external_data_path(path)
    sidecar.write_bytes(b"weights")
    entry: dict[str, Any] = {}
    apply_model_digests(entry, path)
    assert entry["sha256"] == hashlib.sha256(b"graph").hexdigest()
    assert entry["external_data_sha256"] == hashlib.sha256(b"weights").hexdigest()
    assert entry["external_data_size_bytes"] == len(b"weights")
    sidecar.unlink()
    apply_model_digests(entry, path)
    assert "external_data_sha256" not in entry


# --- I/O contract -----------------------------------------------------------


def test_contract_from_entry_defaults_and_symbolic_dims() -> None:
    assert OnnxIoContract.from_entry(None) == OnnxIoContract()
    contract = OnnxIoContract.from_entry({"onnx": {"output_shape": [1, "num_classes"]}})
    assert contract.output_shape == (1, "num_classes")


def test_contract_matching_session_has_no_problems() -> None:
    assert contract_problems(_seg_session(), OnnxIoContract.from_entry(SEG_ENTRY)) == []


def test_contract_reports_renamed_output() -> None:
    session = _FakeSession(inputs=[_Arg("input", [1, 3, 112, 112])], outputs=[_Arg("out", [1, 1, 112, 112])])
    problems = contract_problems(session, OnnxIoContract.from_entry(SEG_ENTRY))
    assert any("output 'logits' not found" in p for p in problems)


def test_contract_reports_wrong_input_size() -> None:
    session = _FakeSession(inputs=[_Arg("input", [1, 3, 224, 224])], outputs=[_Arg("logits", [1, 1, 224, 224])])
    problems = contract_problems(session, OnnxIoContract.from_entry(SEG_ENTRY))
    assert any("input 'input' dim 2 is 224" in p for p in problems)


def test_contract_reports_extra_required_input_and_rank() -> None:
    session = _FakeSession(
        inputs=[_Arg("input", [1, 3, 112]), _Arg("prompt", [1, 4])],
        outputs=[_Arg("logits", [1, 1, 112, 112])],
    )
    problems = contract_problems(session, OnnxIoContract.from_entry(SEG_ENTRY))
    assert any("rank 3" in p for p in problems)
    assert any("extra inputs" in p and "prompt" in p for p in problems)


def test_contract_skips_sessions_without_metadata() -> None:
    assert contract_problems(object(), OnnxIoContract.from_entry(SEG_ENTRY)) == []


# --- smoke ------------------------------------------------------------------


def test_smoke_passes_for_input_dependent_model() -> None:
    assert smoke_problems(_seg_session(), OnnxIoContract.from_entry(SEG_ENTRY)) == []


def test_smoke_flags_inert_model() -> None:
    problems = smoke_problems(_seg_session(behaviour="inert"), OnnxIoContract.from_entry(SEG_ENTRY))
    assert any("identical" in p for p in problems)


def test_smoke_flags_nan_and_wrong_shape() -> None:
    contract = OnnxIoContract.from_entry(SEG_ENTRY)
    assert any("NaN" in p for p in smoke_problems(_seg_session(behaviour="nan"), contract))
    assert any("dim 2" in p for p in smoke_problems(_seg_session(behaviour="wrong_shape"), contract))


def test_smoke_skipped_when_shape_unknown() -> None:
    session = _FakeSession(inputs=[_Arg("input", ["b", 3, "h", "w"])], outputs=[_Arg("logits", ["b", 1, "h", "w"])])
    problems = smoke_problems(session, OnnxIoContract())
    assert problems and problems[0].startswith("smoke test skipped")


# --- engines ----------------------------------------------------------------


def _write_seg_models_dir(models_dir: Path, *, output_name: str = "logits") -> Path:
    models_dir.mkdir(parents=True, exist_ok=True)
    onnx_path = models_dir / "seg.onnx"
    onnx_path.write_bytes(b"graph")
    manifest = {
        "models": {
            "seg": {
                "filename": onnx_path.name,
                "sha256": hashlib.sha256(b"graph").hexdigest(),
                "onnx": {**SEG_ENTRY["onnx"], "output_name": output_name},
            }
        },
        "inference": {"active_model": "seg"},
    }
    (models_dir / "model_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return onnx_path


def test_engine_rejects_contract_mismatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from echo_personal_tool.infrastructure import onnx_engine

    _write_seg_models_dir(tmp_path / "models", output_name="mask")
    monkeypatch.setattr(onnx_engine, "_create_session", lambda _p: _seg_session())
    with pytest.raises(ModelIntegrityError, match="I/O contract mismatch"):
        onnx_engine.OnnxInferenceEngine(models_dir=tmp_path / "models")


def test_engine_reports_integrity_and_warns_for_unpinned_sidecar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from echo_personal_tool.infrastructure import onnx_engine

    onnx_path = _write_seg_models_dir(tmp_path / "models")
    monkeypatch.setattr(onnx_engine, "_create_session", lambda _p: _seg_session())
    engine = onnx_engine.OnnxInferenceEngine(models_dir=tmp_path / "models")
    assert engine.integrity == VERIFIED
    external_data_path(onnx_path).write_bytes(b"weights")
    with caplog.at_level(logging.WARNING, logger=onnx_engine.logger.name):
        engine = onnx_engine.OnnxInferenceEngine(models_dir=tmp_path / "models")
        onnx_engine.OnnxInferenceEngine(models_dir=tmp_path / "models")
    assert engine.integrity == WEIGHTS_UNVERIFIED
    assert sum("external weights" in r.getMessage() for r in caplog.records) == 1


def test_view_recognizer_disabled_not_crashing_on_mismatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from echo_personal_tool.infrastructure import view_recognition_onnx as vro

    models_dir = tmp_path / "models"
    models_dir.mkdir()
    (models_dir / "vr.onnx").write_bytes(b"graph")
    manifest = {
        "models": {
            "vr": {
                "filename": "vr.onnx",
                "sha256": "0" * 64,
                "onnx": {"input_name": "input", "output_name": "logits", "input_shape": [1, 3, 224, 224]},
            }
        },
        "view_recognition": {"active_model": "vr"},
    }
    (models_dir / "model_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(vro, "_create_session", lambda _p: object())
    recognizer = vro.OnnxViewRecognizer(models_dir=models_dir)
    assert recognizer.is_available() is False
    assert recognizer.integrity == "rejected"
    assert "integrity check failed" in recognizer.load_problem
