"""Pytest fixtures for the MetaClean desktop interface."""

from __future__ import annotations

import os

# Must be set before PySide6 creates a platform plugin.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from metaclean_gui.main_window import MainWindow
from metaclean_gui.settings import Settings

from .helpers import process_events, wait_until_idle


@pytest.fixture(scope="session", autouse=True)
def qapp():
    """Create one offscreen QApplication for the GUI test session."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


@pytest.fixture
def window(qapp, tmp_path):
    """Create a fully initialised main window with isolated QSettings."""
    settings_path = tmp_path / "gui-settings.ini"
    qsettings = QSettings(str(settings_path), QSettings.Format.IniFormat)
    qsettings.setValue("appearance/theme", "dark")
    qsettings.sync()
    settings = Settings(qsettings)

    main = MainWindow(settings)
    main.resize(1360, 860)
    main.show()
    process_events(qapp)

    yield main

    # Never leave a threaded operation running into the next test.
    if main.controller.busy:
        wait_until_idle(main.controller, 60_000)
    main._wait_for_active_workers(5_000)
    main.close()
    process_events(qapp)
    main.deleteLater()
    process_events(qapp)
