"""Cancellable background work for a responsive Qt interface."""
from __future__ import annotations

import threading
import traceback
from dataclasses import dataclass
from typing import Any, Callable

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal, pyqtSlot


@dataclass(slots=True)
class WorkerFailure:
    exception: Exception
    message: str
    traceback: str


class WorkerSignals(QObject):
    result = pyqtSignal(object)
    progress = pyqtSignal(object)
    error = pyqtSignal(object)
    finished = pyqtSignal()


class FunctionWorker(QRunnable):
    """Run ``function(cancel_event)`` on a ``QThreadPool`` thread."""

    def __init__(
        self,
        function: Callable[..., Any],
        *,
        with_progress: bool = False,
    ) -> None:
        super().__init__()
        self.function = function
        self.with_progress = with_progress
        self.cancel_event = threading.Event()
        self.signals = WorkerSignals()

    def cancel(self) -> None:
        self.cancel_event.set()

    @pyqtSlot()
    def run(self) -> None:
        try:
            if self.with_progress:
                result = self.function(self.cancel_event, self.signals.progress.emit)
            else:
                result = self.function(self.cancel_event)
        except Exception as exc:  # delivered to the GUI thread
            self.signals.error.emit(WorkerFailure(exc, str(exc), traceback.format_exc()))
        else:
            self.signals.result.emit(result)
        finally:
            self.signals.finished.emit()
