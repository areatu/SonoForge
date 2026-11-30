#!/usr/bin/env python3
"""Verify every installed ONNX model against ``model_manifest.json``.

For each manifest entry whose file is present:

1. **Integrity** — SHA-256 of the graph file and, when it exists, of the
   ``.onnx.data`` external-weights sidecar. The graph digest alone does not
   cover external weights: a swapped sidecar of the right size would load and
   silently produce wrong masks.
2. **I/O contract** — tensor names, required inputs, rank and static sizes of
   the live session against the entry's ``onnx`` block.
3. **Smoke run** — two forward passes on different deterministic inputs:
   outputs must be finite, shaped as declared and must differ (an output that
   ignores its input means the weights did not bind).

``--pin`` records missing digests (graph ``sha256`` and sidecar
``external_data_sha256``) into the manifest. Pin only right after a verified
install (the release archive digest is checked by the launcher), otherwise a
damaged file gets pinned as "good".

Usage::

    python scripts/verify_models.py                    # default models dir
    python scripts/verify_models.py --models-dir models --report verify.json
    python scripts/verify_models.py --pin              # pin missing digests
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from echo_personal_tool.infrastructure.onnx_contract import (  # noqa: E402
    UNVERIFIED,
    VERIFIED,
    WEIGHTS_UNVERIFIED,
    ModelIntegrityError,
    OnnxIoContract,
    contract_problems,
    external_data_path,
    file_sha256,
    integrity_status,
    smoke_problems,
)


def _default_models_dir() -> Path:
    from echo_personal_tool.infrastructure.onnx_engine import _default_models_dir as resolve

    return resolve()


def _open_session(model_path: Path) -> Any:
    import onnxruntime as ort

    return ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])


def _pin(entry: dict[str, Any], model_path: Path) -> list[str]:
    pinned: list[str] = []
    if not entry.get("sha256"):
        entry["sha256"] = file_sha256(model_path)
        entry["file_size_bytes"] = model_path.stat().st_size
        pinned.append("sha256")
    sidecar = external_data_path(model_path)
    if sidecar.is_file() and not entry.get("external_data_sha256"):
        entry["external_data_sha256"] = file_sha256(sidecar)
        entry["external_data_size_bytes"] = sidecar.stat().st_size
        pinned.append("external_data_sha256")
    return pinned


def verify_entry(
    model_id: str,
    entry: dict[str, Any],
    models_dir: Path,
    *,
    pin: bool = False,
    smoke: bool = True,
    session_factory: Any = _open_session,
) -> dict[str, Any]:
    """Verify one manifest entry and return a JSON-safe result row."""
    filename = entry.get("filename")
    row: dict[str, Any] = {"model_id": model_id, "filename": filename, "problems": [], "warnings": []}
    if not filename or not (models_dir / str(filename)).is_file():
        row["status"] = "absent"
        return row
    model_path = models_dir / str(filename)
    if pin:
        row["pinned"] = _pin(entry, model_path)
    try:
        row["integrity"] = integrity_status(
            model_path,
            entry.get("sha256") or None,
            external_sha256=entry.get("external_data_sha256") or None,
        )
    except ModelIntegrityError as exc:
        row["integrity"] = "mismatch"
        row["problems"].append(str(exc))
        row["status"] = "fail"
        return row
    if row["integrity"] == UNVERIFIED:
        row["warnings"].append("no pinned sha256: the graph file is not verified")
    elif row["integrity"] == WEIGHTS_UNVERIFIED:
        row["warnings"].append("external weights sidecar has no pinned sha256")
    contract = OnnxIoContract.from_entry(entry)
    session = session_factory(model_path)
    row["problems"].extend(contract_problems(session, contract))
    if smoke and not row["problems"]:
        for problem in smoke_problems(session, contract):
            (row["warnings"] if problem.startswith("smoke test skipped") else row["problems"]).append(problem)
    row["status"] = "fail" if row["problems"] else ("ok" if row["integrity"] == VERIFIED else "warn")
    return row


def verify_models(models_dir: Path, *, pin: bool = False, smoke: bool = True) -> dict[str, Any]:
    """Verify all manifest entries; optionally pin missing digests in place."""
    manifest_path = models_dir / "model_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    models = manifest.get("models", {})
    rows = [
        verify_entry(model_id, entry, models_dir, pin=pin, smoke=smoke)
        for model_id, entry in models.items()
        if isinstance(entry, dict)
    ]
    if pin and any(row.get("pinned") for row in rows):
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    failed = [row["model_id"] for row in rows if row.get("status") == "fail"]
    return {"models_dir": str(models_dir), "rows": rows, "failed": failed}


def _print_report(report: dict[str, Any]) -> None:
    for row in report["rows"]:
        status = row.get("status", "?")
        integrity = row.get("integrity", "-")
        print(f"[{status:>6}] {row['model_id']}  integrity={integrity}")  # noqa: T201
        for problem in row.get("problems", []):
            print(f"         PROBLEM: {problem}")  # noqa: T201
        for warning in row.get("warnings", []):
            print(f"         warning: {warning}")  # noqa: T201
        if row.get("pinned"):
            print(f"         pinned: {', '.join(row['pinned'])}")  # noqa: T201


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models-dir", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None, help="Optional JSON report path")
    parser.add_argument("--pin", action="store_true", help="Record missing digests into the manifest")
    parser.add_argument("--no-smoke", action="store_true", help="Skip the forward-pass smoke test")
    args = parser.parse_args(argv)
    models_dir = args.models_dir or _default_models_dir()
    if not (models_dir / "model_manifest.json").is_file():
        print(f"model_manifest.json not found in {models_dir}")  # noqa: T201
        return 2
    report = verify_models(models_dir, pin=args.pin, smoke=not args.no_smoke)
    _print_report(report)
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
