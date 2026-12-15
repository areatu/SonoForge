"""Advisory reporting must preserve evidence and never join the blocking gate."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import report_complexity as reporter


class ComplexityReportTests(unittest.TestCase):
    def test_summary_counts_methods_once_and_bounds_hotspots(self):
        method = {"type": "method", "name": "m", "lineno": 3, "complexity": 45}
        cc = {"a.py": [{"type": "class", "name": "A", "lineno": 1, "complexity": 99, "methods": [method]}, method]}
        cc.update({f"file{i}.py": [{"type": "function", "name": "f", "lineno": 1, "complexity": 2}] for i in range(25)})
        text = reporter.render_summary(cc, {"a.py": {"mi": 0.0, "rank": "C"}})
        self.assertIn("Functions/methods/closures: **26**", text)
        self.assertIn("CC ≥ 40: **1**", text)
        self.assertIn("| 45 | a.py:3 | m |", text)
        self.assertNotIn("| 99 |", text)
        self.assertEqual(text.count("| 2 |"), 19)
        self.assertIn("| 0.00 | C | a.py |", text)

    def test_radon_file_errors_are_not_reported_as_zero_complexity(self):
        with self.assertRaises(ValueError):
            reporter.render_summary({"bad.py": {"error": "invalid syntax"}}, {})
        with self.assertRaises(ValueError):
            reporter.render_summary({}, {"bad.py": {"error": "invalid syntax"}})

    def test_collect_keeps_raw_evidence_and_publishes_summary(self):
        cc = '{"sample.py": [{"type": "function", "name": "f", "lineno": 1, "complexity": 41}]}'
        mi = '{"sample.py": {"mi": 0, "rank": "C"}}'
        responses = [subprocess.CompletedProcess([], 0, text, "") for text in (cc, mi, "sample.py - C (0.00)\n")]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            summary = Path(directory) / "job-summary.md"
            with patch.object(reporter.subprocess, "run", side_effect=responses) as run:
                with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                    self.assertEqual(reporter.main(["--output", str(output)]), 0)
            self.assertEqual((output / "cc.json").read_text(), cc)
            self.assertEqual(json.loads((output / "mi.json").read_text())["sample.py"]["mi"], 0)
            self.assertEqual(summary.read_text(), (output / "summary.md").read_text())
            self.assertIn("CC ≥ 40: **1**", summary.read_text())
            self.assertEqual(run.call_count, 3)
            self.assertEqual(run.call_args_list[0].args[0][3:6], ["cc", "-s", "-j"])
            self.assertTrue(all(call.kwargs["check"] for call in run.call_args_list))

    def test_missing_tool_and_empty_metrics_fail_visibly(self):
        for failure in (FileNotFoundError("radon"), subprocess.CalledProcessError(1, "radon")):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory:
                with patch.object(reporter.subprocess, "run", side_effect=failure):
                    self.assertEqual(reporter.main(["--output", directory]), 1)
                self.assertFalse((Path(directory) / "summary.md").exists())
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(reporter.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "{}", "")):
                self.assertEqual(reporter.main(["--output", directory]), 1)

    def test_summary_escapes_source_identifiers(self):
        self.assertEqual(reporter.cell("<a|b>`"), "&lt;a&#124;b&gt;&#96;")

    def test_workflow_is_independent_advisory_and_uploads_even_on_failure(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text()
        job = workflow.split("  complexity-report:\n", 1)[1].split("\n  test-pure-core:", 1)[0]
        self.assertIn("continue-on-error: true", job)
        self.assertIn("if: always()", job)
        self.assertIn("actions/upload-artifact@v7", job)
        self.assertIn("locked_version.py radon", job)
        self.assertIn("runner.temp", job)
        for line in workflow.splitlines():
            if "needs:" in line:
                self.assertNotIn("complexity-report", line)


if __name__ == "__main__":
    unittest.main()
