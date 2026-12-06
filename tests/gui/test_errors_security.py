"""Error handling, invalid input and symlink security tests."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from .helpers import process_events, wait_until_idle


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_scanner_handles_invalid_image_without_crashing(
    window, qapp, corrupted_image: Path
) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(corrupted_image)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)

    assert len(page.results) == 1
    assert page.results[0].validation.is_valid is False
    # A single rejected file is reported as a scan failure, not a success.
    assert page.banner.property("level") == "error"
    assert "scanned" in page.banner.title_label.text().lower()
    assert window.controller.busy is False


def test_cleaner_refuses_symlink_input_and_preserves_target(
    window, qapp, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    link = tmp_path / "link-input.jpg"
    try:
        os.symlink(jpeg_with_gps_and_date, link)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are not available on this platform")

    output = tmp_path / "should-not-exist.jpg"
    before = _sha256(jpeg_with_gps_and_date)
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.confirmer = lambda *args, **kwargs: True
    page.load_file(str(link))
    page.output_selector.set_path(str(output))
    page.start_clean()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert output.exists() is False
    assert _sha256(jpeg_with_gps_and_date) == before
    assert page.banner.title_label.text() == "Metadata removal failed"
    assert "symbolic links" in page.banner.text_label.text().lower()
    assert str(tmp_path) not in page.banner.text_label.text()


def test_invalid_cleaner_input_fails_cleanly(
    window, qapp, corrupted_image: Path, tmp_path: Path
) -> None:
    output = tmp_path / "invalid-clean.jpg"
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.confirmer = lambda *args, **kwargs: True
    page.load_file(str(corrupted_image))
    page.output_selector.set_path(str(output))
    page.start_clean()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert output.exists() is False
    assert page.banner.title_label.text() == "Metadata removal failed"
    assert window.controller.busy is False


def test_confirmation_dialog_uses_plain_text(qapp) -> None:
    from PySide6.QtWidgets import QLabel, QPlainTextEdit

    from metaclean_gui.util import ConfirmDialog

    dialog = ConfirmDialog(
        None,
        "Confirm",
        "Clean <b>not bold</b>?",
        details="/tmp/<b>literal</b>",
    )
    try:
        details = dialog.findChildren(QPlainTextEdit)
        assert len(details) == 1
        assert details[0].toPlainText() == "/tmp/<b>literal</b>"
        for label_widget in dialog.findChildren(QLabel):
            assert label_widget.textFormat().name == "PlainText"
    finally:
        dialog.close()
