"""Scanner page integration tests."""

from __future__ import annotations

from pathlib import Path

from modules.metadata_scanner import MetadataScanner

from .helpers import process_events, wait_until_idle


def _run_scan(window, qapp, paths, mode: str | None = None):
    page = window.pages["scanner"]
    window.navigate("scanner")
    if mode:
        index = page.mode_combo.findData(mode)
        page.mode_combo.setCurrentIndex(index)
    page.load_paths([str(p) for p in paths], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)
    return page


def test_scanner_integrates_with_backend(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    page = _run_scan(window, qapp, [jpeg_with_gps_and_date])

    assert len(page.results) == 1
    result = page.results[0]
    assert result.validation.is_valid is True
    assert result.privacy_report is not None
    assert result.privacy_report.risk_score >= 70
    assert result.categories["gps"].detected is True

    direct = MetadataScanner().scan(jpeg_with_gps_and_date)
    assert result.privacy_report.risk_score == direct.privacy_report.risk_score
    assert page.risk_card.score_label.text() == str(direct.privacy_report.risk_score)
    assert page.metadata_panel.model.total_rows() > 0
    assert page.stack.currentIndex() == 1
    assert page.result_combo.isVisible() is False
    assert page.showing_label.isVisible() is False


def test_scanner_multiple_files_and_result_selector(
    window, qapp, jpeg_with_gps_and_date: Path, clean_jpeg: Path
) -> None:
    page = _run_scan(window, qapp, [jpeg_with_gps_and_date, clean_jpeg])

    assert len(page.results) == 2
    assert page.stack.currentIndex() == 1
    assert page.result_combo.isVisible() is True
    assert page.showing_label.isVisible() is True
    assert page.result_combo.count() == 2

    page.result_combo.setCurrentIndex(1)
    process_events(qapp)
    assert page._current_index == 1


def test_scanner_keeps_results_but_marks_stale_when_mode_changes(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _run_scan(window, qapp, [jpeg_with_gps_and_date])
    assert page.results

    page.mode_combo.setCurrentIndex(1)
    process_events(qapp)

    # H7: option changes keep the previous results visible but label them as stale.
    assert page.results
    assert page.stack.currentIndex() == 1
    assert page._results_stale is True
    assert page.banner.title_label.text() == "Results from previous settings"
    assert page.banner.action_button.isVisible() is True

    # A new scan refreshes the results and clears the stale marker.
    page.start_scan()
    wait_until_idle(window.controller)
    process_events(qapp)
    assert page._results_stale is False


def test_scanner_clears_results_when_selection_is_cleared(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _run_scan(window, qapp, [jpeg_with_gps_and_date])
    page.selector.clear()
    process_events(qapp)

    assert page.results == []
    assert page.stack.currentIndex() == 0
    assert page.showing_label.isVisible() is False
