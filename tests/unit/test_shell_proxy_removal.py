"""Removed delegates stay removed, rather than moving into a hidden mixin."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
PRESENTATION = ROOT / "src" / "echo_personal_tool" / "presentation"
REMOVED = json.loads((ROOT / "tests/architecture/removed_shell_proxies.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "class_name,filename,package",
    [
        ("ViewerWidget", "viewer_widget.py", "viewer"),
        ("MainWindow", "main_window.py", "window"),
    ],
)
def test_deleted_proxy_names_have_no_definitions_or_internal_calls(class_name, filename, package):
    names = set(REMOVED[class_name])
    assert names
    paths = [PRESENTATION / filename, *sorted((PRESENTATION / package).glob("*.py"))]
    found = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            name = None
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = node.name
            elif isinstance(node, ast.Attribute):
                name = node.attr
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                # getattr/setattr and string-named callback registries count too.
                name = node.value
            if name in names:
                found.append((path.name, node.lineno, name))
    assert found == []


def test_deleted_widget_proxies_are_outside_the_reviewed_contract():
    contract = json.loads((ROOT / "tests/architecture/viewer_contract_allowlist.json").read_text(encoding="utf-8"))
    protected = set(contract["facade"]) | set(contract["promoted"]) | set(contract["other_objects"])
    assert not (set(REMOVED["ViewerWidget"]) & protected)
