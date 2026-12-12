"""The noqa baseline cannot be spent on another file, code or scope."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import check_noqa


def test_scanning_comments_only(tmp_path):
    (tmp_path / "sample.py").write_text(
        '"""# noqa: F401"""\n'
        'text = "# noqa"\n'
        "x = 1  # NoQA: F401, F811\n"
        "y = 2  # noqa\n"
        "# ruff: noqa: E402\n"
        "# flake8: noqa\n",
        encoding="utf-8",
    )
    assert check_noqa.scan_source(tmp_path) == {
        "sample.py": {"line:F401": 1, "line:F811": 1, "line:ALL": 1, "file:E402": 1, "file:ALL": 1}
    }


def test_each_bucket_only_shrinks():
    baseline = {"a.py": {"line:F401": 2}}
    assert not check_noqa.find_violations({"a.py": {"line:F401": 1}}, baseline)
    for current in (
        {"a.py": {"line:F401": 3}},
        {"b.py": {"line:F401": 1}},
        {"a.py": {"line:ALL": 1}},
        {"a.py": {"file:F401": 1}},
        {"a.py": {"line:F811": 1}},
    ):
        assert check_noqa.find_violations(current, baseline)


def test_fix_refuses_growth_and_records_cleanup(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    module = source / "a.py"
    baseline = tmp_path / "baseline.json"
    original = '{"version": 1, "files": {"a.py": {"line:F401": 1}}}\n'
    baseline.write_text(original, encoding="utf-8")
    module.write_text("x = 1  # noqa\n", encoding="utf-8")
    args = ["--source", str(source), "--baseline", str(baseline), "--fix"]
    assert check_noqa.main(args) == 1
    assert baseline.read_text(encoding="utf-8") == original
    module.write_text("x = 1\n", encoding="utf-8")
    assert check_noqa.main(args) == 0
    assert json.loads(baseline.read_text())["files"] == {}


def test_invalid_source_fails_closed(tmp_path):
    (tmp_path / "a.py").write_text('value = """unfinished', encoding="utf-8")
    assert check_noqa.main(["--source", str(tmp_path)]) == 2


def test_repository_and_ci_gate():
    baseline = json.loads((ROOT / "scripts/noqa_baseline.json").read_text())
    assert not check_noqa.find_violations(check_noqa.scan_source(ROOT / "src"), baseline["files"])
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "python scripts/check_noqa.py" in workflow
    assert "tests/unit/test_noqa_ratchet.py" in workflow
