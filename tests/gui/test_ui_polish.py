"""Regression tests for the post-2.0.5 dashboard polish."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtWidgets import QLabel

from metaclean_gui.theme import DARK, LIGHT

from .helpers import process_events, wait_until_idle


class _FakeDropEvent:
    def __init__(self, paths: list[Path]):
        self._mime = QMimeData()
        self._mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
        self.accepted = False

    def mimeData(self):
        return self._mime

    def acceptProposedAction(self):
        self.accepted = True


def _relative_luminance(color: str) -> float:
    value = color.lstrip("#")
    channels = [int(value[index:index + 2], 16) / 255 for index in (0, 2, 4)]

    def linear(channel: float) -> float:
        if channel <= 0.04045:
            return channel / 12.92
        return ((channel + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast_ratio(foreground: str, background: str) -> float:
    lighter = max(_relative_luminance(foreground), _relative_luminance(background))
    darker = min(_relative_luminance(foreground), _relative_luminance(background))
    return (lighter + 0.05) / (darker + 0.05)


def test_dashboard_drag_and_drop_loads_file_in_scanner(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    window.navigate("dashboard")
    process_events(qapp)
    dashboard = window.pages["dashboard"]
    assert dashboard.acceptDrops() is True

    event = _FakeDropEvent([jpeg_with_gps_and_date])
    dashboard.dropEvent(event)
    wait_until_idle(window.controller)
    process_events(qapp)

    assert event.accepted is True
    assert window.stack.currentWidget() is window.pages["scanner"]
    assert window.pages["scanner"].selector.paths() == [
        str(jpeg_with_gps_and_date)
    ]


def test_invalid_drop_is_rejected_like_scanner(
    window, qapp, tmp_path: Path
) -> None:
    not_image = tmp_path / "notes.txt"
    not_image.write_text("not an image", encoding="utf-8")

    window.navigate("scanner")
    process_events(qapp)
    scanner = window.pages["scanner"]
    scanner_event = _FakeDropEvent([not_image])
    scanner.dropEvent(scanner_event)
    process_events(qapp)
    assert scanner_event.accepted is False
    assert scanner.selector.paths() == []
    assert scanner.banner.title_label.text() == "Unsupported image format"

    window.navigate("dashboard")
    process_events(qapp)
    dashboard = window.pages["dashboard"]
    dashboard_event = _FakeDropEvent([not_image])
    dashboard.dropEvent(dashboard_event)
    process_events(qapp)
    assert dashboard_event.accepted is False
    assert scanner.selector.paths() == []
    assert scanner.banner.title_label.text() == "Unsupported image format"


def test_offline_status_message_appears_once_across_pages(window, qapp) -> None:
    expected = "Offline by default · opt-in lookup"
    for key in window.pages:
        window.navigate(key)
        process_events(qapp)
        matches = [
            label for label in window.findChildren(QLabel) if label.text() == expected
        ]
        assert len(matches) == 1, f"{key}: expected one privacy status label"
        assert matches[0].isVisible() is True
        assert matches[0] is window.operation_bar.local_label


def test_muted_text_meets_wcag_aa_on_neutral_surfaces() -> None:
    surfaces = (
        "bg",
        "bg_alt",
        "sidebar",
        "sidebar_alt",
        "surface",
        "surface_alt",
        "surface_hover",
    )
    for theme_obj in (DARK, LIGHT):
        values = asdict(theme_obj)
        for surface in surfaces:
            ratio = _contrast_ratio(values["muted"], values[surface])
            assert ratio >= 4.5, (
                f"{theme_obj.key} muted on {surface}: {ratio:.2f}:1 "
                "is below WCAG AA 4.5:1"
            )
