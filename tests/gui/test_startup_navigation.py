"""Application startup, branding and navigation tests."""

from __future__ import annotations

from PySide6.QtGui import QShortcut

from metaclean_gui import icons

from .helpers import process_events


PAGES = (
    ("dashboard", "Dashboard"),
    ("scanner", "Metadata Scanner"),
    ("cleaner", "Privacy Cleaner"),
    ("verification", "Verification"),
    ("sharecheck", "Share Check"),
    ("batch", "Batch Processing"),
    ("reports", "Reports"),
    ("settings", "Settings"),
    ("about", "About MetaClean"),
)


def test_application_startup_and_branding(window, qapp) -> None:
    assert window.windowTitle() == "MetaClean — Metadata Privacy Suite"
    assert not window.windowIcon().isNull()
    assert not icons.app_icon().isNull()
    assert len(window.pages) == 9
    assert window.controller.busy is False
    assert window.stack.currentWidget() is window.pages["dashboard"]


def test_all_pages_are_connected_to_navigation(window, qapp) -> None:
    for key, title in PAGES:
        window.navigate(key)
        process_events(qapp)
        assert window.stack.currentWidget() is window.pages[key]
        assert window._current_key == key
        assert window.title_label.text() == title
        assert window._nav_buttons[key].isChecked()


def test_keyboard_navigation_shortcuts(window, qapp) -> None:
    shortcuts = window.findChildren(QShortcut)
    assert len(shortcuts) >= 9
    sequences = {shortcut.key().toString() for shortcut in shortcuts}
    for index in range(1, 10):
        assert f"Ctrl+{index}" in sequences
