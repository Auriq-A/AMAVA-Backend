"""Reusable desktop UI widgets."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Iterable

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class Card(QFrame):
    def __init__(self, title: str, description: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(20, 18, 20, 18)
        self.layout.setSpacing(12)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        self.layout.addWidget(heading)
        if description:
            body = QLabel(description)
            body.setWordWrap(True)
            body.setObjectName("muted")
            self.layout.addWidget(body)


class NoticeBar(QFrame):
    retry_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("notice")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        self.label = QLabel()
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        self.retry_button = QPushButton("Retry")
        self.retry_button.clicked.connect(self.retry_requested)
        layout.addWidget(self.retry_button)
        self.close_button = QPushButton("Dismiss")
        self.close_button.clicked.connect(self.hide)
        layout.addWidget(self.close_button)
        self.hide()

    def show_message(self, message: str, *, level: str = "error", retry: bool = True) -> None:
        self.setProperty("level", level)
        self.style().unpolish(self)
        self.style().polish(self)
        self.label.setText(message)
        self.retry_button.setVisible(retry)
        self.show()


class DataTable(QTableWidget):
    """Simple list-of-dicts table with consistent formatting and CSV export."""

    def __init__(
        self,
        columns: list[tuple[str, str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.columns = columns
        self.rows_data: list[dict[str, Any]] = []
        self.setColumnCount(len(columns))
        self.setHorizontalHeaderLabels([label for _key, label in columns])
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.verticalHeader().setVisible(False)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSortingEnabled(True)

    def set_rows(self, rows: Iterable[dict[str, Any]]) -> None:
        self.setSortingEnabled(False)
        self.rows_data = list(rows)
        self.setRowCount(len(self.rows_data))
        for row_index, row in enumerate(self.rows_data):
            for column_index, (key, _label) in enumerate(self.columns):
                value = row.get(key, "")
                if isinstance(value, bool):
                    text = "Yes" if value else "No"
                elif value is None:
                    text = ""
                elif isinstance(value, (list, dict)):
                    text = str(value)
                else:
                    text = str(value)
                item = QTableWidgetItem(text)
                raw_sort = value if isinstance(value, (int, float)) else text.lower()
                item.setData(Qt.ItemDataRole.UserRole, raw_sort)
                if str(row.get("eligibility", "")).lower() == "gated":
                    item.setBackground(QColor("#3f2026"))
                elif str(row.get("eligibility", "")).lower() == "ungated":
                    item.setBackground(QColor("#17362b"))
                self.setItem(row_index, column_index, item)
        self.setSortingEnabled(True)
        self.resizeRowsToContents()

    def export_csv(self, parent: QWidget, suggested_name: str) -> Path | None:
        path, _ = QFileDialog.getSaveFileName(
            parent,
            "Export CSV",
            suggested_name,
            "CSV files (*.csv)",
        )
        if not path:
            return None
        target = Path(path)
        if target.suffix.lower() != ".csv":
            target = target.with_suffix(".csv")
        with target.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=[key for key, _ in self.columns])
            writer.writeheader()
            for row in self.rows_data:
                writer.writerow({key: row.get(key, "") for key, _ in self.columns})
        return target
