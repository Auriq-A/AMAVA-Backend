"""Application bootstrap."""
from __future__ import annotations

import sys

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication

from .main_window import MainWindow


def create_application(argv: list[str] | None = None) -> tuple[QApplication, MainWindow]:
    args = list(argv if argv is not None else sys.argv)
    checker_only = "--checker" in args
    args = [argument for argument in args if argument != "--checker"]
    QCoreApplication.setOrganizationName("AMAVA")
    QCoreApplication.setApplicationName(
        "AMAVA Checker" if checker_only else "AMAVA Desktop"
    )
    app = QApplication(args)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    window = MainWindow(checker_only=checker_only)
    return app, window


def main(argv: list[str] | None = None) -> int:
    app, window = create_application(argv)
    window.show()
    return app.exec()
