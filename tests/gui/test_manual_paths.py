"""Manual output path preservation tests for Cleaner, Reports and Batch."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from .helpers import process_events, wait_until_idle


def test_cleaner_browse_path_is_not_overwritten_by_a_new_source(
    window, qapp, monkeypatch, jpeg_with_gps_and_date: Path, clean_jpeg: Path, tmp_path: Path
) -> None:
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    chosen = tmp_path / "chosen-clean.jpg"

    page.load_file(str(jpeg_with_gps_and_date))
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda *args, **kwargs: (str(chosen), "")),
    )
    page.output_selector.browse()
    process_events(qapp)
    assert page.output_selector.path() == str(chosen)

    page.load_file(str(clean_jpeg))
    process_events(qapp)
    assert page.output_selector.path() == str(chosen)


def test_reports_browse_path_survives_format_change(
    window, qapp, monkeypatch, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    window.navigate("reports")
    page = window.pages["reports"]
    chosen = tmp_path / "chosen-report.json"

    page.load_file(str(jpeg_with_gps_and_date))
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda *args, **kwargs: (str(chosen), "")),
    )
    page.output_selector.browse()
    process_events(qapp)
    assert page.output_selector.path() == str(chosen)

    page.format_combo.setCurrentIndex(page.format_combo.findData("html"))
    process_events(qapp)
    assert page.output_selector.path() == str(chosen)


def test_batch_summary_browse_path_survives_format_change(
    window, qapp, monkeypatch, tmp_path: Path, jpeg_with_gps_and_date: Path
) -> None:
    batch_dir = tmp_path / "batch-manual"
    batch_dir.mkdir()
    shutil.copy2(jpeg_with_gps_and_date, batch_dir / "image.jpg")

    window.navigate("batch")
    page = window.pages["batch"]
    page.load_input(str(batch_dir))
    page.scan_only_check.setChecked(True)
    page.start_batch()
    wait_until_idle(window.controller)
    process_events(qapp)

    chosen = tmp_path / "chosen-batch.json"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda *args, **kwargs: (str(chosen), "")),
    )
    page.report_selector.browse()
    process_events(qapp)
    assert page.report_selector.path() == str(chosen)

    page.format_combo.setCurrentIndex(page.format_combo.findData("html"))
    process_events(qapp)
    assert page.report_selector.path() == str(chosen)
