"""Tests for GUI upgrade features: open/paste/drag, GPS, sensitive findings."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDropEvent, QImage
from PySide6.QtWidgets import QApplication

from modules.metadata_scanner import GPSCoordinates, MetadataScanner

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


def test_scanner_has_open_and_paste_buttons(window) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    assert page.open_button.isVisible()
    assert page.paste_button.isVisible()
    assert "Choose" in page.open_button.text()
    assert "Paste" in page.paste_button.text()


def test_scanner_paste_image_from_clipboard(window, qapp, tmp_path: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    image = QImage(24, 18, QImage.Format.Format_RGB32)
    image.fill(0xFF336699)
    QApplication.clipboard().setImage(image)
    process_events(qapp)

    page.paste_image()
    process_events(qapp)

    assert len(page.selector.paths()) == 1
    pasted = Path(page.selector.paths()[0])
    assert pasted.exists()
    assert pasted.suffix.lower() == ".png"
    if os.name == "posix":
        # Windows cannot express 0o600 via os.chmod (read-only bit only).
        assert pasted.stat().st_mode & 0o777 == 0o600
    assert page.banner.isVisible()


def test_scanner_paste_empty_clipboard_shows_warning(window, qapp) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    QApplication.clipboard().clear()
    process_events(qapp)
    page.paste_image()
    process_events(qapp)
    assert page.banner.isVisible()
    assert "clipboard" in page.banner.title_label.text().lower() or "clipboard" in page.banner.text_label.text().lower()
    assert page.selector.paths() == []


def test_scanner_paste_invalid_clipboard_text_shows_warning(window, qapp) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    QApplication.clipboard().setText("not an image")
    process_events(qapp)
    page.paste_image()
    process_events(qapp)
    assert page.selector.paths() == []
    assert page.banner.isVisible()


def test_scanner_drag_and_drop_loads_file(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    event = _FakeDropEvent([jpeg_with_gps_and_date])
    page.dropEvent(event)
    process_events(qapp)
    assert page.selector.paths() == [str(jpeg_with_gps_and_date)]


def test_scanner_gps_and_sensitive_cards_populated(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(jpeg_with_gps_and_date)])
    page.start_scan()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert page.metadata_panel.gps_card.isVisible()
    assert page.metadata_panel.sensitive_card.isVisible()
    assert page.metadata_panel.gps_card.copy_coords_button.isEnabled()
    assert page.metadata_panel.sensitive_card.summary_label.text()
    assert "sensitive" in page.metadata_panel.sensitive_card.summary_label.text().lower()


def test_scanner_open_image_shortcut_routes(window, qapp, monkeypatch) -> None:
    called = {"value": False}

    def fake_choose(auto_scan=False):
        called["value"] = True

    window.navigate("scanner")
    monkeypatch.setattr(window.pages["scanner"], "choose_file", fake_choose)
    window._shortcut_open_image()
    assert called["value"] is True


def test_scanner_ctrl_v_shortcut_routes(window, qapp, monkeypatch) -> None:
    called = {"value": False}

    def fake_paste():
        called["value"] = True

    window.navigate("scanner")
    monkeypatch.setattr(window.pages["scanner"], "paste_image", fake_paste)
    window._shortcut_paste_image()
    assert called["value"] is True


def test_cleaner_paste_image_from_clipboard(window, qapp) -> None:
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.fill(0xFF00AA55)
    QApplication.clipboard().setImage(image)
    process_events(qapp)
    page.paste_image()
    process_events(qapp)
    assert len(page.selector.paths()) == 1
    assert Path(page.selector.paths()[0]).exists()


def test_sensitive_card_lists_only_sensitive_fields(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(jpeg_with_gps_and_date)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)
    card = page.metadata_panel.sensitive_card
    assert card._rows, "expected sensitive findings"
    assert all(item.is_sensitive for item in card._rows)
    assert card.finding_rows, "expected one row per sensitive finding"
    assert card.findings_scroll.isVisible() is True
    assert card.copy_button.isEnabled() is True
    assert card.copy_selected_button.isEnabled() is True
    assert card.cleaner_button.isVisible() is True
    first = card.finding_rows[0]
    first.copy_value_button.click()
    assert QApplication.clipboard().text() == first.full_value
    card._select_row(0)
    card._copy_selected()
    assert QApplication.clipboard().text() == first.displayed_value()


def test_sensitive_card_clean_image_has_no_empty_table(window, qapp, clean_jpeg: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(clean_jpeg)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)
    card = page.metadata_panel.sensitive_card
    assert card._rows == []
    assert card.finding_rows == []
    assert "No sensitive metadata" in card.summary_label.text()
    assert card.findings_scroll.isVisible() is False
    assert card.copy_button.isEnabled() is False


def test_open_in_cleaner_applies_sensitive_categories(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(jpeg_with_gps_and_date)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)
    page.metadata_panel.sensitive_card.cleaner_button.click()
    process_events(qapp)
    cleaner = window.pages["cleaner"]
    assert window.stack.currentWidget() is cleaner
    assert Path(cleaner.selector.path()).resolve() == jpeg_with_gps_and_date.resolve()
    assert cleaner.profile_combo.currentData() == "custom"
    checked = [key for key, box in cleaner._custom_boxes.items() if box.isChecked()]
    assert "gps" in checked
    assert len(checked) >= 1
