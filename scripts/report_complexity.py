#!/usr/bin/env python3
"""Write advisory Radon evidence and a bounded Markdown summary (no thresholds).

Run from the repository root. Tool/parse failures return nonzero; the CI job is
explicitly non-blocking, rather than disguising missing evidence as success.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def complexity_rows(report: dict) -> list[tuple[int, str, int, str]]:
    """Flatten function/method/closure scores without double counting methods."""
    rows: dict[tuple[str, int, str], int] = {}

    def visit(path: str, block: dict) -> None:
        name = block.get("fullname", block["name"])
        if block["type"] != "class":
            rows[path, block["lineno"], name] = block["complexity"]
        for child in block.get("methods", []) + block.get("closures", []):
            visit(path, child)

    for path, blocks in report.items():
        if not isinstance(blocks, list):
            raise ValueError(f"Radon CC did not analyze {path}: {blocks}")
        for block in blocks:
            visit(path, block)
    return sorted(((score, *key) for key, score in rows.items()), key=lambda row: (-row[0], row[1:]))


def cell(value: str) -> str:
    """Keep source identifiers from breaking summary tables/HTML."""
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("|", "&#124;")
        .replace("`", "&#96;")
    )


def render_summary(cc: dict, mi: dict) -> str:
    rows = complexity_rows(cc)
    for path, entry in mi.items():
        if "mi" not in entry or "rank" not in entry:
            raise ValueError(f"Radon MI did not analyze {path}: {entry}")
    lines = [
        "## Complexity (advisory)",
        "",
        "Radon 6.0.1; static source metrics, not a pass/fail quality gate. "
        "Class aggregate scores are excluded from function counts. "
        "Existing complexity/size ratchets remain enforced separately.",
        "",
        f"Functions/methods/closures: **{len(rows)}**; "
        f"CC ≥ 20: **{sum(row[0] >= 20 for row in rows)}**; "
        f"CC ≥ 40: **{sum(row[0] >= 40 for row in rows)}**.",
        f"MI modules: **{len(mi)}**; "
        + ", ".join(f"{rank}: **{sum(entry['rank'] == rank for entry in mi.values())}**" for rank in "ABC")
        + ".",
        "",
        "### Highest cyclomatic complexity (top 20)",
        "",
        "| CC | File:line | Block |",
        "| ---: | --- | --- |",
    ]
    lines.extend(f"| {score} | {cell(path)}:{line} | {cell(name)} |" for score, path, line, name in rows[:20])
    lines += ["", "### Lowest maintainability index (top 20)", "", "| MI | Rank | File |", "| ---: | --- | --- |"]
    lines.extend(
        f"| {entry['mi']:.2f} | {entry['rank']} | {cell(path)} |"
        for path, entry in sorted(mi.items(), key=lambda item: (item[1]["mi"], item[0]))[:20]
    )
    lines += ["", "Full results: `complexity-report` artifact (`cc.json`, `mi.json`, `mi.txt`, `summary.md`).", ""]
    return "\n".join(lines)


def collect(source: str, output: Path) -> str:
    output.mkdir(parents=True, exist_ok=True)
    reports = {}
    for metric in ("cc", "mi"):
        result = subprocess.run(
            [sys.executable, "-m", "radon", metric, "-s", "-j", source],
            capture_output=True,
            text=True,
            check=True,
            timeout=180,
        )
        (output / f"{metric}.json").write_text(result.stdout, encoding="utf-8")
        reports[metric] = json.loads(result.stdout)
    if not reports["cc"] or not reports["mi"]:
        raise ValueError("Radon returned no source metrics")
    result = subprocess.run(
        [sys.executable, "-m", "radon", "mi", "-s", source],
        capture_output=True,
        text=True,
        check=True,
        timeout=180,
    )
    (output / "mi.txt").write_text(result.stdout, encoding="utf-8")
    summary = render_summary(reports["cc"], reports["mi"])
    (output / "summary.md").write_text(summary, encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="src/echo_personal_tool")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        summary = collect(args.source, args.output)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
                stream.write(summary)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        sys.stderr.write(f"Complexity report unavailable: {exc}\n")
        return 1
    sys.stdout.write(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
