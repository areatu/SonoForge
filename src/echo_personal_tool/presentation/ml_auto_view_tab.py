"""Auto-view tab of the local ML desk: corpus balance, relabel, roots, relocation.

Shows no paths or UIDs: rows are identified by a short hash. All I/O runs on
the desk's bounded worker through ``run``; results come back via :meth:`show`.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application import auto_view_sink
from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.view_recognition import EXTENDED_KNOWN_VIEWS, UNKNOWN_VIEW

Runner = Callable[[Callable[[], Any]], None]


class AutoViewTab(QWidget):
    """Browse and curate the human-confirmed view corpus."""

    def __init__(self, directory: Callable[[], Path], run: Runner, report: Callable[[str], None]) -> None:
        super().__init__()
        self._directory = directory
        self._run = run
        self._report = report
        self._rows: list[dict[str, Any]] = []
        layout = QVBoxLayout(self)
        self.summary = QLabel(tr("ml.av_empty"))
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        tools = QHBoxLayout()
        for key, action in (
            ("ml.refresh", self.refresh),
            ("ml.av_relocate", self.relocate),
            ("ml.av_rebase", self.rebase),
            ("ml.av_remove", self.remove_selected),
        ):
            button = QPushButton(tr(key))
            button.clicked.connect(action)
            tools.addWidget(button)
        self.view_combo = QComboBox()
        self.view_combo.addItems([*EXTENDED_KNOWN_VIEWS, UNKNOWN_VIEW])
        relabel = QPushButton(tr("ml.av_relabel"))
        relabel.clicked.connect(self.relabel_selected)
        tools.addWidget(self.view_combo)
        tools.addWidget(relabel)
        layout.addLayout(tools)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([tr(f"ml.av_col_{k}") for k in ("id", "view", "split", "file", "where")])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)
        layout.addWidget(self._build_roots())

    def _build_roots(self) -> QGroupBox:
        box = QGroupBox(tr("ml.av_roots"))
        layout = QVBoxLayout(box)
        hint = QLabel(tr("ml.av_roots_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.roots = QTableWidget(0, 2)
        self.roots.setHorizontalHeaderLabels([tr("ml.av_root_name"), tr("ml.av_root_path")])
        layout.addWidget(self.roots)
        row = QHBoxLayout()
        for key, action in (
            ("ml.av_root_add", self.add_root),
            ("ml.av_root_remove", self.remove_root),
            ("ml.av_root_save", self.save_roots),
        ):
            button = QPushButton(tr(key))
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        return box

    # ── actions ─────────────────────────────────────────────────────

    def _target(self) -> Path | None:
        try:
            return self._directory()
        except (OSError, ValueError):
            self._report(tr("ml.av_dir_invalid"))
            return None

    def _with_inventory(self, action: Callable[[Path], object], message: Callable[[object], str] | None = None) -> None:
        directory = self._target()
        if directory is None:
            return

        def job() -> dict[str, Any]:
            outcome = action(directory)
            result = auto_view_sink.inventory(directory)
            if message is not None:
                result["message"] = message(outcome)
            return result

        self._run(job)

    def refresh(self) -> None:
        self._with_inventory(lambda _d: None)

    def _selected_ids(self) -> set[str]:
        rows = {index.row() for index in self.table.selectedIndexes()}
        return {self._rows[row]["sample_id"] for row in rows if 0 <= row < len(self._rows)}

    def remove_selected(self) -> None:
        ids = self._selected_ids()
        if ids:
            self._with_inventory(lambda d: auto_view_sink.remove(d, ids), lambda n: tr("ml.av_removed", count=n))

    def relabel_selected(self) -> None:
        ids, view = self._selected_ids(), self.view_combo.currentText()
        if ids:
            self._with_inventory(
                lambda d: auto_view_sink.relabel(d, ids, view), lambda n: tr("ml.av_relabelled", count=n, view=view)
            )

    def rebase(self) -> None:
        self._with_inventory(auto_view_sink.rebase_to_roots, lambda n: tr("ml.av_rebased", count=n))

    def relocate(self) -> None:
        value = QFileDialog.getExistingDirectory(self, tr("ml.av_relocate"))
        if not value:
            return
        search = Path(value)

        def message(outcome: object) -> str:
            counts = outcome if isinstance(outcome, dict) else {}
            return tr("ml.av_relocated", fixed=counts.get("fixed", 0), missing=counts.get("missing", 0))

        self._with_inventory(lambda d: auto_view_sink.relocate_missing(d, search), message)

    def add_root(self) -> None:
        value = QFileDialog.getExistingDirectory(self, tr("ml.av_root_add"))
        if not value:
            return
        folder = Path(value)
        base = "".join(c if c.isalnum() or c in "-_." else "_" for c in folder.name)[:64] or "data"
        cells = (self.roots.item(r, 0) for r in range(self.roots.rowCount()))
        existing = {cell.text() for cell in cells if cell is not None}
        name, suffix = base, 2
        while name in existing:
            name, suffix = f"{base}_{suffix}", suffix + 1
        row = self.roots.rowCount()
        self.roots.insertRow(row)
        self.roots.setItem(row, 0, QTableWidgetItem(name))
        self.roots.setItem(row, 1, QTableWidgetItem(str(folder)))

    def remove_root(self) -> None:
        for row in sorted({i.row() for i in self.roots.selectedIndexes()}, reverse=True):
            self.roots.removeRow(row)

    def current_roots(self) -> dict[str, Path]:
        mapping: dict[str, Path] = {}
        for row in range(self.roots.rowCount()):
            name, path = self.roots.item(row, 0), self.roots.item(row, 1)
            if name is not None and path is not None and name.text().strip() and path.text().strip():
                mapping[name.text().strip()] = Path(path.text().strip())
        return mapping

    def save_roots(self) -> None:
        mapping = self.current_roots()
        self._with_inventory(lambda d: auto_view_sink.set_roots(d, mapping), lambda _n: tr("ml.av_roots_saved"))

    # ── result ──────────────────────────────────────────────────────

    def show_inventory(self, inventory: dict[str, Any]) -> None:
        self._rows = list(inventory["rows"])
        self.table.setRowCount(len(self._rows))
        yes, no = tr("ml.av_file_ok"), tr("ml.av_file_missing")
        for row, item in enumerate(self._rows):
            values = (
                item["handle"],
                item["view"],
                item["split"],
                yes if item["exists"] else no,
                tr(f"ml.av_where_{item['location']}"),
            )
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(str(value)))
        self.roots.setRowCount(0)
        for name, path in sorted(inventory["roots"].items()):
            row = self.roots.rowCount()
            self.roots.insertRow(row)
            self.roots.setItem(row, 0, QTableWidgetItem(name))
            self.roots.setItem(row, 1, QTableWidgetItem(path))
        self.summary.setText(summary_text(inventory))
        if inventory.get("message"):
            self._report(str(inventory["message"]))


def summary_text(inventory: dict[str, Any]) -> str:
    """One-glance balance: totals, per-view train/val, uncovered standard views."""
    if not inventory["total"]:
        return tr("ml.av_empty")
    per_split = inventory["per_split"]
    views = sorted(inventory["per_view"], key=lambda v: (-inventory["per_view"][v], v))
    parts = [
        f"{view}: {inventory['per_view'][view]} ({per_split['train'].get(view, 0)}/{per_split['val'].get(view, 0)})"
        for view in views
    ]
    lines = [
        tr("ml.av_totals", total=inventory["total"], studies=inventory["studies"], missing=inventory["missing"]),
        tr("ml.av_balance") + " " + " · ".join(parts),
    ]
    if inventory["uncovered"]:
        lines.append(tr("ml.av_uncovered", views=", ".join(inventory["uncovered"])))
    return "\n".join(lines)


__all__ = ["AutoViewTab", "summary_text"]
