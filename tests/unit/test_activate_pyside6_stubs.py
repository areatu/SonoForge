"""The bundled Qt stubs must be activated without version drift (#325)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).parents[2]
_SPEC = importlib.util.spec_from_file_location("activate_pyside6_stubs", _ROOT / "scripts/activate_pyside6_stubs.py")
assert _SPEC is not None and _SPEC.loader is not None
activation = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = activation
_SPEC.loader.exec_module(activation)


def test_activation_is_idempotent_and_missing_packages_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "PySide6"
    package.mkdir()
    init = package / "__init__.py"
    init.write_text("", encoding="utf-8")

    def find_spec(name: str) -> importlib.machinery.ModuleSpec | None:
        if name == "PySide6":
            return importlib.util.spec_from_file_location(name, init)
        return None

    monkeypatch.setattr(activation.importlib.util, "find_spec", find_spec)

    marker = activation.activate("PySide6")

    assert marker == package / "py.typed"
    assert marker.exists()
    assert activation.activate("PySide6") == marker
    assert activation.activate("missing-package") is None


def test_main_reports_a_missing_qt_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(activation, "activate", lambda _package: None)

    with pytest.raises(SystemExit, match="not installed"):
        activation.main()
