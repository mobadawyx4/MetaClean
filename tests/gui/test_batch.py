"""Batch processing, skipped symlinks and stale-summary tests."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from metaclean_gui.widgets.cards import StatCard

from .helpers import process_events, wait_until_idle


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_scan_batch(window, qapp, directory: Path):
    window.navigate("batch")
    page = window.pages["batch"]
    page.load_input(str(directory))
    page.scan_only_check.setChecked(True)
    page.start_batch()
    wait_until_idle(window.controller)
    process_events(qapp)
    return page


def test_batch_scan_only_reports_skipped_symlinks(
    window, qapp, tmp_path: Path, jpeg_with_gps_and_date: Path
) -> None:
    batch_dir = tmp_path / "batch-with-link"
    batch_dir.mkdir()
    real = batch_dir / "real.jpg"
    shutil.copy2(jpeg_with_gps_and_date, real)
    link = batch_dir / "link.jpg"
    try:
        os.symlink(real, link)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are not available on this platform")

    page = _run_scan_batch(window, qapp, batch_dir)

    assert page._summary is not None
    assert page._summary.total_found == 1
    assert page._summary.success_count == 1
    assert page._summary.skipped_symlinks == 1
    assert page._summary.scan_only is True

    cards = {card.title_label.text(): card.value_label.text()
             for card in page.summary_card.findChildren(StatCard)}
    assert cards["DISCOVERED"] == "1"
    assert cards["SKIPPED"] == "1"
    assert cards["FAILED"] == "0"


def test_batch_clean_preserves_inputs_and_verifies(
    window, qapp, tmp_path: Path, jpeg_with_gps_and_date: Path, clean_jpeg: Path
) -> None:
    input_dir = tmp_path / "batch-clean-in"
    output_dir = tmp_path / "batch-clean-out"
    input_dir.mkdir()
    output_dir.mkdir()
    first = input_dir / "first.jpg"
    second = input_dir / "second.jpg"
    shutil.copy2(jpeg_with_gps_and_date, first)
    shutil.copy2(clean_jpeg, second)
    before = {p.name: _sha256(p) for p in (first, second)}

    window.navigate("batch")
    page = window.pages["batch"]
    page.confirmer = lambda *args, **kwargs: True
    page.load_input(str(input_dir))
    page.output_selector.set_path(str(output_dir))
    page.scan_only_check.setChecked(False)
    page.profile_combo.setCurrentIndex(page.profile_combo.findData("maximum"))
    page.start_batch()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert page._summary is not None
    assert page._summary.total_found == 2
    assert page._summary.failure_count == 0
    assert page._summary.verified_clean_count == 2
    assert {p.name for p in output_dir.iterdir()} == {"first.jpg", "second.jpg"}
    assert {p.name: _sha256(p) for p in (first, second)} == before


def test_batch_keeps_summary_but_marks_stale_when_options_change(
    window, qapp, tmp_path: Path, jpeg_with_gps_and_date: Path
) -> None:
    batch_dir = tmp_path / "batch-stale"
    batch_dir.mkdir()
    shutil.copy2(jpeg_with_gps_and_date, batch_dir / "image.jpg")

    page = _run_scan_batch(window, qapp, batch_dir)
    assert page._summary is not None

    page.recursive_check.setChecked(True)
    process_events(qapp)

    # H7: option changes keep the summary visible but mark it as stale.
    assert page._summary is not None
    assert page._results_stale is True
    assert page.summary_card.isVisible() is True
    assert page.banner.title_label.text() == "Results from previous settings"
    assert page.banner.action_button.isVisible() is True


def test_batch_clears_summary_when_input_changes(
    window, qapp, tmp_path: Path, jpeg_with_gps_and_date: Path
) -> None:
    batch_dir = tmp_path / "batch-stale-input"
    batch_dir.mkdir()
    shutil.copy2(jpeg_with_gps_and_date, batch_dir / "image.jpg")

    page = _run_scan_batch(window, qapp, batch_dir)
    assert page._summary is not None

    # A different input subject is a new batch: clear the previous summary.
    page._on_input_paths_changed([str(batch_dir)])
    process_events(qapp)

    assert page._summary is None
    assert page.summary_card.isVisible() is False
    assert page.banner.title_label.text() == "Previous batch results cleared"
