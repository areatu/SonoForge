#!/usr/bin/env python
"""Expose the stubs bundled with PySide6/shiboken6 to PEP 561 consumers.

PySide6 wheels ship ``*.pyi`` but omit the ``py.typed`` marker, so mypy treats
the otherwise typed packages as untyped.  CI installs the runtime wheels
specifically for their stubs; activate those shipped stubs rather than adding
an independently versioned stub distribution.

Run this after installing PySide6 and before mypy.  It is idempotent and only
writes markers inside the active interpreter's installed packages.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def activate(package: str) -> Path | None:
    spec = importlib.util.find_spec(package)
    if spec is None or not spec.submodule_search_locations:
        return None
    root = Path(next(iter(spec.submodule_search_locations)))
    marker = root / "py.typed"
    marker.touch(exist_ok=True)
    return marker


def main() -> int:
    activated = [marker for package in ("PySide6", "shiboken6") if (marker := activate(package)) is not None]
    for marker in activated:
        print(f"activated bundled stubs: {marker.parent.name}")  # noqa: T201 - CLI feedback
    if not activated:
        raise SystemExit("PySide6/shiboken6 are not installed in the active interpreter")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
