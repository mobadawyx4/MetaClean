"""Shared helpers for the GUI test suite."""

from __future__ import annotations

import time
from typing import Callable

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication


def process_events(app: QApplication, rounds: int = 3) -> None:
    for _ in range(rounds):
        app.processEvents()


def wait_until_idle(controller, timeout_ms: int = 180_000) -> None:
    """Wait for the shared operation controller to become idle."""
    if not controller.busy:
        return
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timed_out = {"value": False}

    def on_timeout() -> None:
        timed_out["value"] = True
        loop.quit()

    def on_busy(busy: bool) -> None:
        if not busy:
            timer.stop()
            loop.quit()

    timer.timeout.connect(on_timeout)
    controller.busy_changed.connect(on_busy)
    timer.start(timeout_ms)
    loop.exec()
    controller.busy_changed.disconnect(on_busy)
    timer.stop()
    if timed_out["value"]:
        pytest.fail(f"GUI operation did not become idle within {timeout_ms} ms")


def wait_for_signal(signal, timeout_ms: int = 30_000):
    """Wait for a one-shot signal and return its arguments."""
    received = []
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)

    def on_signal(*args) -> None:
        received.append(args)
        timer.stop()
        loop.quit()

    signal.connect(on_signal)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)
    loop.exec()
    signal.disconnect(on_signal)
    timer.stop()
    return received[0] if received else None


def wait_for(predicate: Callable[[], bool], timeout_ms: int = 10_000,
             interval_ms: int = 10) -> bool:
    """Process the event loop until predicate is true or the timeout expires."""
    deadline = time.monotonic() + timeout_ms / 1000
    app = QApplication.instance()
    while time.monotonic() < deadline:
        if predicate():
            return True
        if app is not None:
            app.processEvents()
        time.sleep(interval_ms / 1000)
    return predicate()
