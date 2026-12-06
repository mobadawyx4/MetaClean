"""Background task execution for the desktop UI.

All backend calls run off the GUI thread.  Workers communicate exclusively
through Qt signals; no widget is touched from a worker thread.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot

from metaclean_gui.util import safe_error_text


WorkFunction = Callable[[Callable[[int, int, str], None],
                         Callable[[dict], None]], Any]


class _CallableWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, str)
    file_progress = Signal(object)

    def __init__(self, work: WorkFunction) -> None:
        super().__init__()
        self._work = work

    @Slot()
    def run(self) -> None:
        try:
            result = self._work(self.progress.emit, self.file_progress.emit)
        except Exception as exc:  # backend errors become plain, scrubbed messages
            self.failed.emit(safe_error_text(exc))
            return
        self.finished.emit(result)


class TaskRunner(QObject):
    """Owns one QThread for one backend operation.

    The page that creates a runner keeps it alive for the duration of the
    operation.  ``finished``/``failed`` are emitted on the GUI thread.

    Cancellation is *cooperative*: ``request_cancel()`` sets a flag the work
    function can poll.  The backend never has an atomic write interrupted
    mid-way; a checked operation stops at its next safe checkpoint.
    """

    finished = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, str)
    file_progress = Signal(object)
    running_changed = Signal(bool)

    def __init__(self, work: WorkFunction, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._work = work
        self._thread: QThread | None = None
        self._worker: _CallableWorker | None = None
        self._running = False
        self._finished = False
        self._cancel_requested = False
        self._cancel_event = threading.Event()

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def has_live_thread(self) -> bool:
        thread = self._thread
        return thread is not None and thread.isRunning()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_requested

    def request_cancel(self) -> bool:
        """Ask the running work function to stop at its next safe checkpoint.

        Returns ``True`` if a cancellation was newly requested.  Work functions
        receive the event via ``cancellable`` closures (see pages that pass
        ``runner.cancel_event``).
        """
        if not self._running or self._cancel_requested:
            return False
        self._cancel_requested = True
        self._cancel_event.set()
        return True

    @property
    def cancel_event(self) -> threading.Event:
        return self._cancel_event

    def share_cancel_event(self, event: threading.Event) -> None:
        """Use an external cancel event (e.g. a batch processor's own event)."""
        self._cancel_event = event

    def start(self) -> bool:
        if self._running:
            return False
        self._finished = False
        self._running = True
        self._thread = QThread()
        self._worker = _CallableWorker(self._work)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self.progress)
        self._worker.file_progress.connect(self.file_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        # ``QThread.quit`` is thread-safe.  A direct connection guarantees the
        # thread stops even when the GUI thread is blocked in ``wait()`` during
        # shutdown; a queued connection would deadlock until the event loop
        # resumes and leave a modal "worker still finishing" dialog behind.
        self._worker.finished.connect(
            self._thread.quit, Qt.ConnectionType.DirectConnection
        )
        self._worker.failed.connect(
            self._thread.quit, Qt.ConnectionType.DirectConnection
        )
        self._thread.finished.connect(self._cleanup)

        self.running_changed.emit(True)
        self._thread.start()
        return True

    @Slot(object)
    def _on_finished(self, result: object) -> None:
        if self._finished:
            return
        self._finished = True
        self._running = False
        self.running_changed.emit(False)
        self.finished.emit(result)

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        if self._finished:
            return
        self._finished = True
        self._running = False
        self.running_changed.emit(False)
        self.failed.emit(message)

    @Slot()
    def _cleanup(self) -> None:
        worker = self._worker
        thread = self._thread
        self._worker = None
        self._thread = None
        self._running = False
        if worker is not None:
            worker.deleteLater()
        if thread is not None:
            thread.deleteLater()

    def wait(self, timeout_ms: int = 60000) -> bool:
        thread = self._thread
        if thread is None:
            return True
        return thread.wait(timeout_ms)

    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """Wait for the worker to finish; never terminate it unsafely."""
        return self.wait(timeout_ms)


class OperationController(QObject):
    """Serialises operations across all pages and updates the global status bar."""

    busy_changed = Signal(bool)
    status_changed = Signal(str)
    progress_changed = Signal(int, int)
    message = Signal(str, str)  # message, level

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._busy = False
        self._label = ""
        self._last_message = ""
        self._last_level = "info"

    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def last_message(self) -> str:
        return self._last_message

    @property
    def last_level(self) -> str:
        return self._last_level

    def begin(self, label: str) -> bool:
        if self._busy:
            self.message.emit(
                "Another operation is still running. Wait for it to finish first.",
                "warning",
            )
            return False
        self._busy = True
        self._label = label
        self.busy_changed.emit(True)
        self.status_changed.emit(label)
        self.progress_changed.emit(0, 0)
        return True

    def update(self, current: int, total: int, message: str = "") -> None:
        if message:
            self.status_changed.emit(message)
        self.progress_changed.emit(current, total)

    def end(self, message: str = "", level: str = "info") -> None:
        self._busy = False
        self._label = ""
        self.busy_changed.emit(False)
        # L1: never flash a green "Ready" after a failure.  Keep the last
        # meaningful outcome visible until the next operation starts.
        if message:
            self._last_message = message
            self._last_level = level
            self.status_changed.emit(message)
            self.message.emit(message, level)
        else:
            self.status_changed.emit("Ready")
