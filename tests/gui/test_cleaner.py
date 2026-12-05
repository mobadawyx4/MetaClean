"""Cleaner integration and independent verification tests."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtWidgets import QLabel
from metaclean_gui.widgets.cards import Badge

from .helpers import process_events, wait_until_idle


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_cleaner_cleans_and_verifies_independently(
    window, qapp, jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.confirmer = lambda *args, **kwargs: True
    output = temp_dir / "cleaned_by_gui.jpg"
    before = _sha256(jpeg_with_gps_and_date)

    page.load_file(str(jpeg_with_gps_and_date))
    page.output_selector.set_path(str(output))
    page.start_clean()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert output.exists()
    assert _sha256(jpeg_with_gps_and_date) == before
    assert page.result_card.isVisible() is True
    assert window.session.files_cleaned == 1
    assert window.session.files_verified_clean == 1

    labels = [b.text() for b in page.result_body.parentWidget().findChildren(Badge)]
    assert "VERIFIED CLEAN" in labels
    assert "CLEANING SUCCEEDED" in labels
    execution = next(
        b
        for b in page.result_body.parentWidget().findChildren(Badge)
        if b.text() == "CLEANING SUCCEEDED"
    )
    assert execution.property("level") == "NEUTRAL"
    assert "INDEPENDENT VERIFICATION" in [
        label.text() for label in page.result_body.parentWidget().findChildren(QLabel)
    ]


def test_cleaner_confirmation_refusal_prevents_writing(
    window, qapp, jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.confirmer = lambda *args, **kwargs: False
    output = temp_dir / "refused.jpg"

    page.load_file(str(jpeg_with_gps_and_date))
    page.output_selector.set_path(str(output))
    page.start_clean()
    process_events(qapp)

    assert output.exists() is False
    assert window.controller.busy is False
    assert page.result_card.isVisible() is False


def test_cleaner_preview_shows_deterministic_plan(
    window, qapp, jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    from metaclean_gui import services

    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.load_file(str(jpeg_with_gps_and_date))
    page._source_scan = services.scan_single(str(jpeg_with_gps_and_date), "standard")
    page._refresh_preview()

    texts = [label.text() for label in page.preview_body.parentWidget().findChildren(QLabel)]
    assert any("CLEANING PLAN" in text for text in texts)
    assert any(text.startswith("Remove:") for text in texts)
    assert any(text.startswith("Preserve:") for text in texts)


def test_cleaner_does_not_claim_verified_clean_when_data_remains(
    window, qapp, jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.confirmer = lambda *args, **kwargs: True
    output = temp_dir / "gps_only_clean.jpg"

    page.load_file(str(jpeg_with_gps_and_date))
    page.apply_categories(["gps"])
    page.output_selector.set_path(str(output))
    page.start_clean()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert output.exists()
    assert page.banner.title_label.text() == "Cleaning completed — not verified clean"
    labels = [b.text() for b in page.result_body.parentWidget().findChildren(Badge)]
    assert "VERIFIED CLEAN" not in labels
    assert any("NOT VERIFIED CLEAN" in text for text in labels)
    assert "CLEANING SUCCEEDED" in labels
    execution = next(
        b
        for b in page.result_body.parentWidget().findChildren(Badge)
        if b.text() == "CLEANING SUCCEEDED"
    )
    assert execution.property("level") == "NEUTRAL"
    assert window.session.files_verified_clean == 0
