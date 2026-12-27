"""Managed local FastAPI process for the desktop application."""
from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse

from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, pyqtSignal


class LocalBackend(QObject):
    output = pyqtSignal(str)
    state_changed = pyqtSignal(str)

    def __init__(self, api_url: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.api_url = api_url
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.started.connect(lambda: self.state_changed.emit("starting"))
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(
            lambda error: self.output.emit(f"Backend process error: {error.name}")
        )

    @property
    def running(self) -> bool:
        return self.process.state() != QProcess.ProcessState.NotRunning

    def set_api_url(self, api_url: str) -> None:
        self.api_url = api_url

    def start(self) -> bool:
        if self.running:
            return False
        parsed = urlparse(self.api_url)
        if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            self.output.emit("Auto-start is only available for a local API URL.")
            return False
        port = parsed.port or 8000
        project_root = Path(__file__).resolve().parents[1]
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PORT", str(port))
        environment.insert("HOST", "127.0.0.1")
        self.process.setProcessEnvironment(environment)
        self.process.setWorkingDirectory(str(project_root))
        self.process.setProgram(sys.executable)
        self.process.setArguments(["-m", "amava_api"])
        self.output.emit(f"Starting local backend on 127.0.0.1:{port} …")
        self.process.start()
        return True

    def stop(self) -> None:
        if not self.running:
            return
        self.output.emit("Stopping local backend …")
        self.process.terminate()
        QTimer.singleShot(3000, self._kill_if_running)

    def _kill_if_running(self) -> None:
        if self.running:
            self.process.kill()

    def _read_output(self) -> None:
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if text.strip():
            self.output.emit(text.rstrip())

    def _finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        self.output.emit(f"Local backend exited with code {exit_code}.")
        self.state_changed.emit("stopped")
