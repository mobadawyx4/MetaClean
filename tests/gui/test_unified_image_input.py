"""Unified image-input behaviour shared by the Scanner and Cleaner pages."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QLabel

from metaclean_gui import services
from metaclean_gui.widgets.cards import Badge
from metaclean_gui.widgets.image_input import ImageInput

from .helpers import process_events


def test_scanner_uses_one_unified_image_input(window) -> None:
    page = window.pages["scanner"]

    assert isinstance(page.selector, ImageInput)
    assert page.open_button is page.selector.choose_button
    assert page.paste_button is page.selector.paste_button
    assert page.path_edit is page.selector.line_edit
    assert page.load_path_button is page.selector.use_path_button


def test_cleaner_uses_one_unified_image_input(window) -> None:
    page = window.pages["cleaner"]

    assert isinstance(page.selector, ImageInput)
    assert page.open_button is page.selector.choose_button
    assert page.paste_button is page.selector.paste_button
    assert page.path_edit is page.selector.line_edit
    assert page.load_path_button is page.selector.use_path_button


def test_scanner_and_cleaner_do_not_duplicate_the_input_cta(window, qapp) -> None:
    for name in ("scanner", "cleaner"):
        window.navigate(name)
        process_events(qapp)
        page = window.pages[name]
        button = page.empty_state.action_button
        assert button is None or button.isHidden()


def test_invalid_manual_path_keeps_previous_scanner_selection(
    window, qapp, clean_jpeg: Path, tmp_path: Path
) -> None:
    page = window.pages["scanner"]
    page.load_paths([str(clean_jpeg)], auto_scan=False)
    process_events(qapp)
    before = page.selector.paths()

    page.path_edit.setText(str(tmp_path / "missing.png"))
    assert page.path_edit.text().endswith("missing.png")
    assert page.selector.load_manual_path() is False
    process_events(qapp)

    assert page.selector.paths() == before
    assert page.banner.title_label.text() == "Image path not found"
    assert page.scan_button.isEnabled() is True


def test_removing_scanner_selection_clears_state(
    window, qapp, clean_jpeg: Path
) -> None:
    page = window.pages["scanner"]
    page.load_paths([str(clean_jpeg)], auto_scan=False)
    process_events(qapp)
    assert page.scan_button.isEnabled() is True

    page.selector.clear()
    process_events(qapp)

    assert page.selector.paths() == []
    assert page.path_edit.text() == ""
    assert page.scan_button.isEnabled() is False
    assert page.stack.currentIndex() == 0


def test_scanner_accepts_and_reports_multiple_images(
    window, qapp, clean_jpeg: Path, jpeg_with_gps_and_date: Path
) -> None:
    page = window.pages["scanner"]
    page.load_paths([str(clean_jpeg), str(jpeg_with_gps_and_date)], auto_scan=False)
    process_events(qapp)

    assert page.selector.paths() == [str(clean_jpeg), str(jpeg_with_gps_and_date)]
    assert page.selector.count_label.text() == "2 images"
    assert page.selector.selection_label.text() == "2 images selected"
    assert page.scan_button.isEnabled() is True
    assert page.stack.currentIndex() == 0


def test_cleaner_invalid_path_keeps_previous_selection(
    window, qapp, clean_jpeg: Path, tmp_path: Path
) -> None:
    page = window.pages["cleaner"]
    page.load_file(str(clean_jpeg))
    process_events(qapp)
    before = page.selector.paths()

    page.path_edit.setText(str(tmp_path / "missing.jpg"))
    assert page.path_edit.text().endswith("missing.jpg")
    # Cleaner validation is routed through the shared input and banner.
    assert page.selector.load_manual_path() is False
    process_events(qapp)

    assert page.selector.paths() == before
    assert page.banner.title_label.text() == "Image path not found"


def test_cleaner_result_separates_execution_from_verification(
    window, qapp, clean_jpeg: Path, tmp_path: Path
) -> None:
    page = window.pages["cleaner"]
    removal = services.RemovalResult(
        success=True,
        input_path=clean_jpeg,
        output_path=tmp_path / "output-without-verification.jpg",
        categories_requested=["all"],
        output_validated=True,
        method_used="exiftool",
    )
    outcome = services.CleanOutcome(removal=removal, verification=None, scan=None)

    page._render_result(outcome)
    process_events(qapp)

    badges = page.result_card.findChildren(Badge)
    texts = [badge.text() for badge in badges]
    assert "CLEANING SUCCEEDED" in texts
    assert "CLEAN" not in texts
    assert "VERIFIED CLEAN" not in texts
    execution = next(badge for badge in badges if badge.text() == "CLEANING SUCCEEDED")
    assert execution.property("level") == "NEUTRAL"

    labels = [label.text() for label in page.result_card.findChildren(QLabel)]
    assert any("Treat the output as unverified" in text for text in labels)
