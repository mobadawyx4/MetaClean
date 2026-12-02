"""Worker-thread and responsiveness tests."""

from __future__ import annotations

from PySide6.QtCore import QEventLoop, QThread, QTimer

from metaclean_gui.workers import TaskRunner


def test_task_runner_executes_off_gui_thread_and_keeps_event_loop_alive(qapp) -> None:
    observed = {}
    ticks = {"count": 0}

    def work(progress, file_progress):
        observed["worker_thread"] = QThread.currentThread()
        observed["gui_thread"] = qapp.thread()
        QThread.msleep(180)
        progress(1, 1, "done")
        return "result"

    runner = TaskRunner(work)
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    ticker = QTimer()
    ticker.timeout.connect(lambda: ticks.__setitem__("count", ticks["count"] + 1))
    ticker.start(15)

    results = []
    runner.finished.connect(lambda result: (results.append(result), loop.quit()))
    runner.failed.connect(lambda message: (results.append(message), loop.quit()))
    runner.start()
    timer.start(10_000)
    loop.exec()
    ticker.stop()
    runner.wait(2_000)

    assert results == ["result"]
    assert observed["worker_thread"] is not observed["gui_thread"]
    assert ticks["count"] > 0
    assert runner.is_running is False


def test_task_runner_reports_backend_exceptions_safely(qapp) -> None:
    def work(progress, file_progress):
        raise RuntimeError("failure containing /tmp/sensitive/path")

    runner = TaskRunner(work)
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    errors = []
    runner.failed.connect(lambda message: (errors.append(message), loop.quit()))
    runner.start()
    timer.start(5_000)
    loop.exec()
    runner.wait(2_000)

    assert errors
    assert "/tmp/sensitive/path" not in errors[0]
