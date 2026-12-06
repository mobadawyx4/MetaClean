"""Contracts for the redesigned Metadata Scanner results experience.

These tests exercise the real backend report and the real widgets; they do not
stub scoring or detection.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtWidgets import QApplication

from metaclean_gui.widgets.cards import RiskSummaryCard, ScannerRiskSummaryCard
from metaclean_gui.widgets.metadata_view import MetadataValueDialog

from .helpers import process_events, wait_for, wait_until_idle

LEVEL_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFORMATIONAL": 4}


def _scan(window, qapp, path: Path):
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(path)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)
    return page


def _long_value_image(tmp_path: Path) -> Path:
    path = tmp_path / "long_value.jpg"
    image = Image.new("RGB", (48, 36), (40, 80, 120))
    exif = image.getexif()
    exif[0x010E] = "Sensitive description " * 40
    exif[0x013B] = "Alice Example"
    image.save(path, "JPEG", exif=exif)
    return path


def test_risk_card_is_compact_and_score_matches_backend(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    report = page.results[0].privacy_report
    card = page.risk_card

    assert card.score_label.text() == str(report.risk_score)
    assert card.bar.value() == int(report.risk_score)
    assert card.details_container.isVisible() is False
    assert card.details_toggle.isVisible() is True
    # The compact card must not describe the score as a probability.
    assert "probability" not in card.narrative.text().lower()

    card.details_toggle.click()
    process_events(qapp)
    assert card.details_container.isVisible() is True
    assert str(report.risk_score) in card.cap_label.text()
    assert "heuristic" in card.detail.text().lower()
    for comp in report.score_components:
        if comp.count:
            expected = (
                f"{comp.level}: {comp.count} × {comp.weight_per_tag} = "
                f"{comp.raw_contribution} (capped at {comp.capped_contribution})"
            )
            labels = [
                card.components_layout.itemAt(i).widget().text()
                for i in range(card.components_layout.count())
            ]
            assert expected in labels


def test_scanner_uses_the_scanner_specific_risk_card(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    assert isinstance(page.risk_card, ScannerRiskSummaryCard)
    assert not isinstance(page.risk_card, RiskSummaryCard)
    assert page.risk_card.details_toggle.isVisible() is True


def test_risk_score_is_the_sum_of_capped_components(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    report = page.results[0].privacy_report
    recomputed = min(
        100,
        sum(component.capped_contribution for component in report.score_components),
    )
    assert report.risk_score == recomputed
    assert page.risk_card.score_label.text() == str(recomputed)


def test_sensitive_findings_are_sorted_and_counters_match_rows(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    card = page.metadata_panel.sensitive_card

    levels = [item.risk_level.value for item in card._rows]
    assert levels == sorted(levels, key=lambda level: LEVEL_ORDER[level])
    assert [row.item for row in card.finding_rows] == card._rows

    counted = 0
    for level in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
        expected = sum(1 for item in card._rows if item.risk_level.value == level)
        label = card.counter_labels[level]
        assert label.text().endswith(str(expected))
        counted += expected
    assert counted == len(card._rows)
    assert card.count_badge.text() == f"{len(card._rows)} detected"


def test_sensitive_summary_distinguishes_tag_and_assessment_counts(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    panel = page.metadata_panel
    card = panel.sensitive_card
    scan = page.results[0]
    assessed = len(scan.privacy_report.items)

    summary = card.summary_label.text()
    assert f"{len(card._rows)} sensitive finding(s)" in summary
    assert f"{assessed} assessed field(s)" in summary
    assert f"{scan.total_embedded_tags} embedded tags returned" in card.counts_label.text()
    assert "raw tag" in panel.count_label.text()
    assert "assessed" in panel.count_label.text()
    assert "sensitive" in panel.count_label.text()


def test_finding_rows_expand_mask_and_copy(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    panel = page.metadata_panel
    card = panel.sensitive_card
    row = card.finding_rows[0]

    assert row.details.isVisible() is False
    row.toggle_button.click()
    process_events(qapp)
    assert row.details.isVisible() is True
    row.toggle_button.click()
    process_events(qapp)
    assert row.details.isVisible() is False

    panel.mask_sensitive.setChecked(True)
    process_events(qapp)
    assert "hidden" in row.value_label.text()
    assert "hidden" in row._detail_values["Detected value"].text()
    assert row.copy_value_button.isEnabled() is False
    card._select_row(0)
    card._copy_selected()
    assert "hidden" in QApplication.clipboard().text()
    card.copy_button.click()
    assert "hidden" in QApplication.clipboard().text()

    panel.mask_sensitive.setChecked(False)
    process_events(qapp)
    assert row.value_label.text() == (row.item.value_preview or "(empty)")
    row.copy_value_button.click()
    assert QApplication.clipboard().text() == row.full_value


def test_finding_long_value_view_uses_full_value(
    window, qapp, tmp_path: Path, monkeypatch
) -> None:
    page = _scan(window, qapp, _long_value_image(tmp_path))
    card = page.metadata_panel.sensitive_card
    row = next(
        (
            candidate
            for candidate in card.finding_rows
            if len(candidate.full_value) > len(candidate.item.value_preview)
        ),
        None,
    )
    assert row is not None
    captured: dict[str, str] = {}

    def fake_exec(dialog):
        captured["value"] = dialog.value_edit.toPlainText()
        return 0

    monkeypatch.setattr(MetadataValueDialog, "exec", fake_exec)
    row._show_full()
    assert captured["value"] == row.full_value


def test_sensitive_copy_findings_includes_actions(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    card = page.metadata_panel.sensitive_card
    card.copy_button.click()
    text = QApplication.clipboard().text()
    assert text.startswith("Sensitive Data Findings")
    assert "Why:" in text
    assert "Action:" in text


def test_gps_card_is_compact_until_expanded(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    card = page.metadata_panel.gps_card
    gps = page.results[0].gps_coordinates
    assert gps is not None

    assert card.summary_container.isVisible() is True
    assert card.details_container.isVisible() is False
    # L12: a single, unambiguous default coordinate string.
    coords = card.compact_rows["Coordinates"].text()
    assert coords
    assert "Latitude" not in card.compact_rows
    assert "Longitude" not in card.compact_rows
    assert card.details_toggle.isVisible() is True

    card.details_toggle.click()
    process_events(qapp)
    assert card.details_container.isVisible() is True
    assert "Latitude (decimal)" in card._rows
    assert "Longitude (decimal)" in card._rows
    assert "Formatted coordinates" in card._rows
    assert card.copy_coords_button.isEnabled() is True
    assert card.lookup_button.isEnabled() is False


def test_gps_card_is_hidden_without_gps(window, qapp, clean_jpeg: Path) -> None:
    page = _scan(window, qapp, clean_jpeg)
    card = page.metadata_panel.gps_card
    assert card.isVisible() is False
    assert card.has_data is False
    assert "No GPS data" in card.status.text()


def test_category_counts_sum_to_browser_fields(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    panel = page.metadata_panel
    total = sum(card.total_count for card in panel._section_cards)
    assert total > 0
    rail = panel.category_list
    assert rail._items["all"].count_label.text() == str(total)
    category_total = sum(
        int(item.count_label.text())
        for key, item in rail._items.items()
        if key != "all"
    )
    assert category_total == total
    # The browser count label must use the same field total.
    assert panel.count_label.text().startswith(
        f"{total} field" if total == 1 else f"{total} fields"
    )


def test_scanner_page_orders_results_for_reading(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    layout = page.stack.widget(1).layout()
    widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
    assert widgets[0] is page.risk_card
    assert widgets[1] is page.metadata_panel
    # File overview and preview are in the bottom row, after the metadata browser.
    assert page.file_card.parentWidget() is not None
    assert page.preview_card.parentWidget() is not None


def test_both_themes_and_responsive_widths(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    card = page.metadata_panel.sensitive_card
    for theme in ("dark", "light"):
        window.apply_theme(theme, persist=False)
        process_events(qapp)
        assert page.risk_card.isVisible() is True
        assert card.isVisible() is True
        assert card.finding_rows

    for width, height in (
        (1920, 1080),
        (1600, 900),
        (1366, 768),
        (1100, 760),
        (1080, 720),
    ):
        window.resize(width, height)
        # Windows delivers the resize/layout over real event-loop turns; a
        # single processEvents pass can leave children at their previous size.
        wait_for(lambda: page.risk_card.width() <= page.width(), 5000)
        assert page.risk_card.width() <= page.width()
        assert page.file_card.width() <= page.width()
        assert page.metadata_panel.width() <= page.width()
        assert page.scroll.horizontalScrollBar().maximum() == 0
