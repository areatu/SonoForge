"""ONNX segmentation inference (Infrastructure)."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any, cast

logger = logging.getLogger(__name__)

import numpy as np

try:  # optional dependency — absent in the Presenter (lite) profile
    import onnxruntime as ort
except ImportError:  # pragma: no cover - depends on installed extras
    ort = None

from scipy import ndimage

from echo_personal_tool.domain.services.segmentation_preprocess import (
    prepare_segmentation_input,
)
from echo_personal_tool.domain.services.segmentation_service import (
    embed_echonet_mask,
    logits_to_mask,
)
from echo_personal_tool.infrastructure.onnx_contract import (
    UNVERIFIED,
    WEIGHTS_UNVERIFIED,
    ModelIntegrityError,
    OnnxIoContract,
    contract_problems,
    integrity_status,
)
from echo_personal_tool.infrastructure.paths import models_dirs_for_read

__all__ = ["ModelIntegrityError", "OnnxInferenceEngine"]

#: Model paths already reported as lacking a pinned digest (warn once per process).
_UNPINNED_WARNED: set[str] = set()


def _default_models_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass is not None:
        candidate = Path(meipass) / "models"
        if (candidate / "model_manifest.json").is_file():
            return candidate
    # Canonical user data dir first, then the previous location for one release.
    for user_models in models_dirs_for_read():
        if (user_models / "model_manifest.json").is_file():
            return user_models
    # Ancestor traversal (dev mode)
    for ancestor in Path(__file__).resolve().parents:
        manifest_path = ancestor / "models" / "model_manifest.json"
        if manifest_path.is_file():
            return manifest_path.parent
    return Path(__file__).resolve().parents[3] / "models"


def _load_manifest(models_dir: Path) -> dict[str, Any] | None:
    manifest_path = models_dir / "model_manifest.json"
    if not manifest_path.is_file():
        return None
    with manifest_path.open(encoding="utf-8") as handle:
        return cast(dict[str, Any], json.load(handle))


def _resolve_effective_model_id(
    models_dir: Path,
    manifest: dict[str, Any],
    *,
    manifest_section: str = "inference",
) -> str | None:
    models = manifest.get("models", {})
    if not isinstance(models, dict):
        return None
    section = manifest.get(manifest_section, {})
    primary = section.get("active_model") if isinstance(section, dict) else None
    fallback = section.get("fallback_model") if isinstance(section, dict) else None
    if primary and isinstance(models.get(primary), dict):
        primary_entry = models[primary]
        primary_file = primary_entry.get("filename")
        if primary_file and (models_dir / str(primary_file)).is_file():
            return str(primary)
        if fallback and isinstance(models.get(fallback), dict):
            fallback_file = models[fallback].get("filename")
            if fallback_file and (
                (models_dir / str(fallback_file)).is_file() or primary_entry.get("status") == "not_exported"
            ):
                return str(fallback)
        return str(primary)
    if fallback and isinstance(models.get(fallback), dict):
        return str(fallback)
    default_active = manifest.get("active_model")
    return str(default_active) if default_active else None


def _resolve_model_path(
    models_dir: Path,
    manifest: dict[str, Any],
    *,
    manifest_section: str = "inference",
) -> Path | None:
    active_model = _resolve_effective_model_id(
        models_dir,
        manifest,
        manifest_section=manifest_section,
    )
    if not active_model:
        return None
    models = manifest.get("models", {})
    entry = models.get(active_model)
    if not isinstance(entry, dict):
        return None
    filename = entry.get("filename")
    if not filename:
        return None
    return models_dir / str(filename)


def _resolve_io_names(
    manifest: dict[str, Any],
    *,
    manifest_section: str = "inference",
    models_dir: Path | None = None,
) -> tuple[str, str]:
    if models_dir is not None:
        active_model = _resolve_effective_model_id(
            models_dir,
            manifest,
            manifest_section=manifest_section,
        )
    else:
        section = manifest.get(manifest_section, {})
        active_model = section.get("active_model") if isinstance(section, dict) else None
        if not active_model:
            active_model = manifest.get("active_model")
    models = manifest.get("models", {})
    entry = models.get(active_model, {}) if active_model else {}
    onnx_meta = entry.get("onnx", {}) if isinstance(entry, dict) else {}
    input_name = str(onnx_meta.get("input_name", "input"))
    output_name = str(onnx_meta.get("output_name", "logits"))
    return input_name, output_name


def _verify_model_integrity(model_path: Path, expected_sha256: str | None) -> None:
    """Check SHA256 of ONNX model against manifest.

    Raises ModelIntegrityError if checksum does not match, preventing
    corrupted or tampered models from being used for inference.
    """
    integrity_status(model_path, expected_sha256)


def _warn_unpinned_once(model_path: Path, status: str) -> None:
    key = f"{model_path}:{status}"
    if key in _UNPINNED_WARNED:
        return
    _UNPINNED_WARNED.add(key)
    if status == UNVERIFIED:
        logger.warning(
            "ONNX model %s has no pinned SHA-256 in the manifest; integrity is not verified", model_path.name
        )
    elif status == WEIGHTS_UNVERIFIED:
        logger.warning(
            "ONNX model %s: graph verified, external weights sidecar has no pinned SHA-256",
            model_path.name,
        )


def _load_verified_session(model_path: Path, entry: dict[str, Any]) -> tuple[Any, str]:
    """Hash-check the files, open the session and check its I/O contract."""
    expected = entry.get("sha256")
    external = entry.get("external_data_sha256")
    status = integrity_status(
        model_path,
        str(expected) if expected else None,
        external_sha256=str(external) if external else None,
    )
    _warn_unpinned_once(model_path, status)
    session = _create_session(model_path)
    problems = contract_problems(session, OnnxIoContract.from_entry(entry))
    if problems:
        raise ModelIntegrityError(f"ONNX I/O contract mismatch for {model_path.name}: " + "; ".join(problems))
    return session, status


def _create_session(model_path: Path) -> Any:
    if ort is None:
        raise RuntimeError("onnxruntime is not available in this build")
    return ort.InferenceSession(
        str(model_path),
        providers=["CPUExecutionProvider"],
    )


def _upscale_mask(mask: np.ndarray, target_shape: tuple[int, int]) -> np.ndarray:
    target_height, target_width = target_shape
    if mask.shape == (target_height, target_width):
        return mask

    zoom_y = target_height / mask.shape[0]
    zoom_x = target_width / mask.shape[1]
    # scipy is a `follow_imports = "skip"` dependency (#325).
    upscaled = cast(np.ndarray, ndimage.zoom(mask.astype(np.float32), (zoom_y, zoom_x), order=1))
    return (upscaled >= 0.5).astype(np.uint8)


class OnnxInferenceEngine:
    """Infrastructure implementation of IOnnxSegmenter."""

    def __init__(
        self,
        *,
        models_dir: Path | None = None,
        session: Any | None = None,
        manifest_section: str = "inference",
    ) -> None:
        self._models_dir = models_dir or _default_models_dir()
        self._manifest = _load_manifest(self._models_dir)
        self._manifest_section = manifest_section
        self._model_path = (
            _resolve_model_path(
                self._models_dir,
                self._manifest,
                manifest_section=manifest_section,
            )
            if self._manifest is not None
            else None
        )
        if self._manifest is not None:
            self._input_name, self._output_name = _resolve_io_names(
                self._manifest,
                manifest_section=manifest_section,
                models_dir=self._models_dir,
            )
            self._resolved_model_id = (
                _resolve_effective_model_id(
                    self._models_dir,
                    self._manifest,
                    manifest_section=manifest_section,
                )
                or ""
            )
        else:
            self._input_name, self._output_name = "input", "logits"
            self._resolved_model_id = ""
        self._input_size = self._resolve_input_size()

        #: "verified" / "weights_unverified" / "unverified", "injected" for a
        #: caller-provided session, "" when no model was loaded.
        self._integrity = ""
        if session is not None:
            self._session = session
            self._integrity = "injected"
        elif ort is not None and self._model_path is not None and self._model_path.is_file():
            self._session, self._integrity = _load_verified_session(self._model_path, self._active_entry())
        else:
            self._session = None

    def is_available(self) -> bool:
        return (
            ort is not None
            and self._manifest is not None
            and self._model_path is not None
            and self._model_path.is_file()
        )

    @property
    def model_id(self) -> str:
        """Resolved model identifier in model_manifest.json."""
        return self._resolved_model_id

    @property
    def integrity(self) -> str:
        """Load-time integrity status of the active model (see ``onnx_contract``)."""
        return self._integrity

    @property
    def model_sha256(self) -> str:
        """Expected SHA256 digest of the resolved model, or empty string."""
        return self._resolve_sha256() or ""

    @property
    def crop_mode(self) -> str:
        """Crop mode from model manifest inference section."""
        if self._manifest is None:
            return "center_square"
        section = self._manifest.get(self._manifest_section, {})
        crop_mode = section.get("crop_mode")
        return crop_mode if isinstance(crop_mode, str) else "center_square"

    def segment(
        self,
        frame: np.ndarray,
        *,
        roi_xyxy: tuple[float, float, float, float] | None = None,
        crop_mode: str = "center_square",
    ) -> np.ndarray:
        if self._session is None:
            msg = "ONNX segmentation model is not available"
            raise RuntimeError(msg)

        array = np.asarray(frame)
        if array.ndim == 2:
            original_shape = (int(array.shape[0]), int(array.shape[1]))
        elif array.ndim == 3 and array.shape[2] == 3:
            original_shape = (int(array.shape[0]), int(array.shape[1]))
        else:
            msg = "frame must be grayscale H×W or color H×W×3"
            raise ValueError(msg)

        fixed_mean, fixed_std = self._resolve_normalization_params()
        tensor, transform = prepare_segmentation_input(
            array,
            roi_xyxy=roi_xyxy,
            crop_mode=crop_mode,
            target_size=self._input_size,
            fixed_mean=fixed_mean,
            fixed_std=fixed_std,
        )
        outputs = self._session.run(
            [self._output_name],
            {self._input_name: tensor},
        )

        logit_threshold = self._resolve_logit_threshold()
        mask = logits_to_mask(outputs[0], threshold=logit_threshold)
        embedded = embed_echonet_mask(mask, transform)
        if embedded.shape != original_shape:
            return _upscale_mask(embedded, original_shape)
        return embedded

    def _resolve_normalization_params(
        self,
    ) -> tuple[list[float] | None, list[float] | None]:
        """Resolve fixed mean/std from manifest preprocessing config."""
        if self._manifest is None:
            return None, None
        preprocessing = self._manifest.get("preprocessing", {})
        if not isinstance(preprocessing, dict):
            return None, None
        mode = preprocessing.get("normalization_mode", "per_frame")
        if mode == "per_frame":
            return None, None
        fixed_mean = preprocessing.get("fixed_mean")
        fixed_std = preprocessing.get("fixed_std")
        if fixed_mean is None or fixed_std is None:
            return None, None
        return list(fixed_mean), list(fixed_std)

    def _resolve_logit_threshold(self) -> float | None:
        """Resolve logit threshold from manifest inference config."""
        if self._manifest is None:
            return None
        inference = self._manifest.get("inference", {})
        if not isinstance(inference, dict):
            return None
        threshold = inference.get("logit_threshold")
        if threshold is None:
            return None
        return float(threshold)

    def _effective_models_dir(self) -> Path:
        models_dir = getattr(self, "_models_dir", None)
        if isinstance(models_dir, Path):
            return models_dir
        model_path = getattr(self, "_model_path", None)
        if isinstance(model_path, Path):
            return model_path.parent
        return Path(".")

    def _resolve_input_size(self) -> int:
        """Resolve model input spatial size from manifest, default 112."""
        if self._manifest is None:
            return 112
        models = self._manifest.get("models", {})
        manifest_section = getattr(self, "_manifest_section", "inference")
        active = _resolve_effective_model_id(
            self._effective_models_dir(),
            self._manifest,
            manifest_section=manifest_section,
        )
        entry = models.get(active, {}) if (active and isinstance(models, dict)) else {}
        onnx_meta = entry.get("onnx", {}) if isinstance(entry, dict) else {}
        shape = onnx_meta.get("input_shape", [1, 3, 112, 112])
        if isinstance(shape, (list, tuple)) and len(shape) >= 3:
            return int(shape[2])
        return 112

    def _active_entry(self) -> dict[str, Any]:
        """Manifest entry of the resolved active model (empty when unknown)."""
        if self._manifest is None:
            return {}
        models = self._manifest.get("models", {})
        entry = models.get(self._resolved_model_id, {}) if isinstance(models, dict) else {}
        return entry if isinstance(entry, dict) else {}

    def _resolve_sha256(self) -> str | None:
        """Resolve expected SHA256 hash from manifest for the active model."""
        if self._manifest is None:
            return None
        models = self._manifest.get("models", {})
        manifest_section = getattr(self, "_manifest_section", "inference")
        active = _resolve_effective_model_id(
            self._effective_models_dir(),
            self._manifest,
            manifest_section=manifest_section,
        )
        entry = models.get(active, {}) if (active and isinstance(models, dict)) else {}
        return entry.get("sha256") if isinstance(entry, dict) else None
