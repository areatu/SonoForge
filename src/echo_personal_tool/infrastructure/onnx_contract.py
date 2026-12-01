"""Load-time contract checks for ONNX assets (Infrastructure).

A model file that hashes correctly can still be the *wrong* model for its
manifest slot: an export with renamed tensors, a different input size or an
extra required input only fails later, inside ``session.run``, with an opaque
onnxruntime error. Worse, a model whose weights did not bind (a partial load)
runs without any error and simply returns the same output for every input.

This module keeps those checks in one place:

* :func:`integrity_status` — SHA-256 against the manifest (``verified`` /
  ``unverified`` when the manifest records no digest; a mismatch raises).
* :func:`contract_problems` — tensor names, required inputs, rank and static
  dimensions of the live session against the manifest ``onnx`` block.
* :func:`smoke_problems` — one deterministic forward pass with two different
  inputs: outputs must be finite, shaped as declared and must not be identical
  (an "inert" model). It costs a real inference, so runtime adapters do not
  call it on every load; ``scripts/verify_models.py`` does.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

#: Integrity outcome when the manifest records the digest and it matches.
VERIFIED = "verified"
#: Integrity outcome when the manifest records no digest (nothing to compare).
UNVERIFIED = "unverified"
#: The graph file matches, but its external-weights sidecar has no pinned digest.
WEIGHTS_UNVERIFIED = "weights_unverified"

#: Suffix torch.onnx uses for the external-weights sidecar (``model.onnx.data``).
EXTERNAL_DATA_SUFFIX = ".data"

Dim = int | str | None

_HASH_CHUNK = 1 << 20


class ModelIntegrityError(RuntimeError):
    """Raised when an ONNX model fails SHA-256 or I/O-contract verification."""


@dataclass(frozen=True)
class OnnxIoContract:
    """What the manifest promises about a model's single input and output."""

    input_name: str = "input"
    output_name: str = "logits"
    input_shape: tuple[Dim, ...] | None = None
    output_shape: tuple[Dim, ...] | None = None

    @classmethod
    def from_entry(cls, entry: Mapping[str, Any] | None) -> OnnxIoContract:
        """Build the contract from a ``model_manifest.json`` model entry."""
        onnx_meta = entry.get("onnx") if isinstance(entry, Mapping) else None
        if not isinstance(onnx_meta, Mapping):
            return cls()
        return cls(
            input_name=str(onnx_meta.get("input_name", "input")),
            output_name=str(onnx_meta.get("output_name", "logits")),
            input_shape=_shape_or_none(onnx_meta.get("input_shape")),
            output_shape=_shape_or_none(onnx_meta.get("output_shape")),
        )


def _shape_or_none(raw: object) -> tuple[Dim, ...] | None:
    if not isinstance(raw, (list, tuple)):
        return None
    dims: list[Dim] = []
    for value in raw:
        if isinstance(value, bool):
            dims.append(None)
        elif isinstance(value, int):
            dims.append(value)
        elif value is None:
            dims.append(None)
        else:
            dims.append(str(value))
    return tuple(dims)


def file_sha256(path: Path) -> str:
    """Stream a file through SHA-256 (models can be hundreds of MB)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_HASH_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


#: Digests already confirmed in this process, keyed by path + size + mtime.
#: The segmentation worker builds an engine per call inside long-lived pool
#: processes; re-hashing a 158 MB sidecar on every call would double load time.
_CONFIRMED: dict[tuple[str, int, int, str], bool] = {}


def external_data_path(model_path: Path) -> Path:
    """Return the conventional external-weights sidecar path for ``model_path``."""
    return model_path.with_name(model_path.name + EXTERNAL_DATA_SUFFIX)


def _check_digest(path: Path, expected: str) -> None:
    stat = path.stat()
    key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns, expected)
    if _CONFIRMED.get(key):
        return
    actual = file_sha256(path)
    if actual != expected:
        raise ModelIntegrityError(
            f"Model integrity check failed for {path.name}: expected {expected[:16]}…, got {actual[:16]}…",
        )
    _CONFIRMED[key] = True


def integrity_status(
    model_path: Path,
    expected_sha256: str | None,
    *,
    external_sha256: str | None = None,
) -> str:
    """Verify a model (and its external-weights sidecar) against the manifest.

    Returns :data:`VERIFIED`, :data:`WEIGHTS_UNVERIFIED` (graph matches but a
    ``.onnx.data`` sidecar has no pinned digest — the graph hash alone does not
    cover the weights) or :data:`UNVERIFIED` (no digest at all; the file is not
    read). Any mismatch raises :class:`ModelIntegrityError`.
    """
    if not expected_sha256:
        return UNVERIFIED
    _check_digest(model_path, expected_sha256)
    sidecar = external_data_path(model_path)
    if external_sha256:
        if not sidecar.is_file():
            raise ModelIntegrityError(f"Model integrity check failed for {model_path.name}: missing {sidecar.name}")
        _check_digest(sidecar, external_sha256)
        return VERIFIED
    return WEIGHTS_UNVERIFIED if sidecar.is_file() else VERIFIED


def reset_integrity_cache() -> None:
    """Forget confirmed digests (tests and the verify script)."""
    _CONFIRMED.clear()


def _static_size(dim: object) -> int | None:
    """Return a positive static size, or ``None`` for dynamic/unknown axes."""
    if isinstance(dim, int) and not isinstance(dim, bool) and dim > 0:
        return dim
    return None


def _is_static(dim: object) -> bool:
    return _static_size(dim) is not None


def _shape_problems(kind: str, name: str, expected: Sequence[Dim] | None, actual: Sequence[object] | None) -> list[str]:
    if expected is None or actual is None:
        return []
    if len(expected) != len(actual):
        return [f"{kind} '{name}' rank {len(actual)} != manifest rank {len(expected)}"]
    problems: list[str] = []
    for axis, (want, have) in enumerate(zip(expected, actual, strict=True)):
        if _is_static(want) and _is_static(have) and want != have:
            problems.append(f"{kind} '{name}' dim {axis} is {have}, manifest says {want}")
    return problems


def contract_problems(session: Any, contract: OnnxIoContract) -> list[str]:
    """Compare a live onnxruntime session with the manifest contract.

    Dynamic dimensions (strings, ``None``, non-positive ints) on either side
    are compatible with anything; only two static sizes can disagree. A
    session object that exposes no I/O metadata at all (a duck-typed double or
    custom runtime) cannot be checked and yields no problems — every real
    onnxruntime session has at least one input.
    """
    get_inputs = getattr(session, "get_inputs", None)
    get_outputs = getattr(session, "get_outputs", None)
    if not callable(get_inputs) or not callable(get_outputs):
        return []
    inputs = {str(item.name): item for item in get_inputs()}
    outputs = {str(item.name): item for item in get_outputs()}
    if not inputs and not outputs:
        return []
    problems: list[str] = []
    model_input = inputs.get(contract.input_name)
    if model_input is None:
        problems.append(f"input '{contract.input_name}' not found; model inputs: {sorted(inputs)}")
    else:
        problems.extend(_shape_problems("input", contract.input_name, contract.input_shape, model_input.shape))
    extra = sorted(name for name in inputs if name != contract.input_name)
    if extra:
        problems.append(f"model requires extra inputs the adapter never feeds: {extra}")
    model_output = outputs.get(contract.output_name)
    if model_output is None:
        problems.append(f"output '{contract.output_name}' not found; model outputs: {sorted(outputs)}")
    else:
        problems.extend(_shape_problems("output", contract.output_name, contract.output_shape, model_output.shape))
    return problems


def _probe_shape(contract: OnnxIoContract, session_shape: Sequence[object] | None) -> tuple[int, ...] | None:
    expected = contract.input_shape
    if session_shape is None and expected is None:
        return None
    length = len(session_shape) if session_shape is not None else len(expected or ())
    dims: list[int] = []
    for axis in range(length):
        have = session_shape[axis] if session_shape is not None else None
        want = expected[axis] if expected is not None and axis < len(expected) else None
        size = _static_size(have) or _static_size(want)
        if size is None and axis == 0:
            size = 1
        if size is None:
            return None
        dims.append(size)
    return tuple(dims)


def smoke_problems(session: Any, contract: OnnxIoContract, *, seed: int = 0) -> list[str]:
    """Run two deterministic forward passes and report anomalies.

    Flags non-finite outputs, an output shape that contradicts the manifest
    and identical outputs for two different inputs — the signature of a model
    whose weights did not load (it ignores its input).
    """
    session_inputs = {str(item.name): item for item in session.get_inputs()}
    model_input = session_inputs.get(contract.input_name)
    shape = _probe_shape(contract, getattr(model_input, "shape", None))
    if shape is None:
        return ["smoke test skipped: input shape is dynamic and the manifest gives no size"]
    rng = np.random.default_rng(seed)
    first = rng.standard_normal(shape).astype(np.float32)
    second = rng.standard_normal(shape).astype(np.float32)
    out_a = np.asarray(session.run([contract.output_name], {contract.input_name: first})[0])
    out_b = np.asarray(session.run([contract.output_name], {contract.input_name: second})[0])
    problems: list[str] = []
    if not np.all(np.isfinite(out_a)) or not np.all(np.isfinite(out_b)):
        problems.append("output contains NaN or Inf")
    problems.extend(_shape_problems("output", contract.output_name, contract.output_shape, out_a.shape))
    if out_a.shape == out_b.shape and np.array_equal(out_a, out_b):
        problems.append("output is identical for two different inputs (weights may not be bound)")
    return problems


def apply_model_digests(entry: dict[str, Any], model_path: Path) -> dict[str, Any]:
    """Pin the graph digest and, when present, the external-weights digest.

    Export/fine-tune scripts call this right after writing a model so that the
    manifest covers *both* files; a stale sidecar digest is dropped when the
    new export has no ``.onnx.data`` file. Returns ``entry`` for chaining.
    """
    entry["sha256"] = file_sha256(model_path)
    entry["file_size_bytes"] = model_path.stat().st_size
    sidecar = external_data_path(model_path)
    if sidecar.is_file():
        entry["external_data_sha256"] = file_sha256(sidecar)
        entry["external_data_size_bytes"] = sidecar.stat().st_size
    else:
        entry.pop("external_data_sha256", None)
        entry.pop("external_data_size_bytes", None)
    return entry
