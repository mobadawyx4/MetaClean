"""Report preview, redaction, validation and stale-state tests."""

from __future__ import annotations

import json
import os
from pathlib import Path

from metaclean_gui.widgets.cards import RiskSummaryCard, ScannerRiskSummaryCard

from .helpers import process_events, wait_until_idle


def _preview(window, qapp, image: Path, report_path: Path, *, report_format: str = "json"):
    window.navigate("reports")
    page = window.pages["reports"]
    page.confirmer = lambda *args, **kwargs: True
    page.load_file(str(image))
    index = page.format_combo.findData(report_format)
    page.format_combo.setCurrentIndex(index)
    page.output_selector.set_path(str(report_path))
    page.start_preview()
    wait_until_idle(window.controller)
    process_events(qapp)
    return page


def test_report_summary_uses_the_legacy_risk_card(
    window, qapp, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    page = _preview(window, qapp, jpeg_with_gps_and_date, tmp_path / "summary.json")
    report = page._bundle.scan.privacy_report
    legacy_cards = page.findChildren(RiskSummaryCard)
    compact_cards = page.findChildren(ScannerRiskSummaryCard)

    assert legacy_cards, "Reports must keep the original risk summary card"
    assert compact_cards == [], "Scanner-only risk card must not leak into Reports"
    card = legacy_cards[-1]
    assert card.score_label.text() == str(report.risk_score)
    assert card.narrative.text() == (report.summary_narrative or "")
    assert card.detail.text() == (report.score_explanation or "")
    assert card.detail.isVisible() is bool(report.score_explanation)


def test_report_export_is_redacted_by_default(
    window, qapp, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    report_path = tmp_path / "audit.json"
    page = _preview(window, qapp, jpeg_with_gps_and_date, report_path)

    assert page._bundle is not None
    assert page._bundle.redact is True
    assert page.redact_check.isChecked() is True
    assert '"redacted": true' in page._bundle.preview_json

    page.start_export()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert report_path.exists()
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["report"]["redacted"] is True
    assert data["gps"]["latitude"] == "[REDACTED]"
    text = report_path.read_text(encoding="utf-8")
    assert str(tmp_path) not in text
    assert jpeg_with_gps_and_date.name not in text
    if os.name == "posix":
        # POSIX enforces 0o600; Windows cannot express it through os.chmod.
        assert (report_path.stat().st_mode & 0o777) == 0o600


def test_report_preview_marked_stale_when_scan_mode_changes(
    window, qapp, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    page = _preview(window, qapp, jpeg_with_gps_and_date, tmp_path / "stale.json")
    assert page._bundle is not None

    page.mode_combo.setCurrentIndex(1)
    process_events(qapp)

    # H7: the preview is kept, but exporting is blocked until it is regenerated.
    assert page._bundle is not None
    assert page._results_stale is True
    assert page.export_button.isEnabled() is False
    assert page.banner.title_label.text() == "Results from previous settings"
    page.start_export()
    process_events(qapp)
    assert not (tmp_path / "stale.json").exists()


def test_report_preview_marked_stale_when_profile_changes(
    window, qapp, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    page = _preview(window, qapp, jpeg_with_gps_and_date, tmp_path / "stale-profile.json")
    assert page._bundle is not None

    page.profile_combo.setCurrentIndex(page.profile_combo.findData("maximum"))
    process_events(qapp)

    assert page._bundle is not None
    assert page._results_stale is True
    assert page.export_button.isEnabled() is False


def test_report_preview_is_invalidated_when_source_changes(
    window, qapp, jpeg_with_gps_and_date: Path, clean_jpeg: Path, tmp_path: Path
) -> None:
    page = _preview(window, qapp, jpeg_with_gps_and_date, tmp_path / "stale-source.json")
    assert page._bundle is not None

    page.load_file(str(clean_jpeg))
    process_events(qapp)

    assert page._bundle is None
    assert page.export_card.isVisible() is False


def test_report_preview_is_invalidated_when_cleaned_target_toggles(
    window, qapp, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    page = _preview(window, qapp, jpeg_with_gps_and_date, tmp_path / "stale-cleaned.json")
    assert page._bundle is not None

    page.cleaned_check.setChecked(True)
    process_events(qapp)

    assert page.cleaned_selector.isVisible() is True
    assert page._bundle is None
    assert page.export_card.isVisible() is False


def test_invalid_report_source_is_rejected_before_export(
    window, qapp, corrupted_image: Path, tmp_path: Path
) -> None:
    window.navigate("reports")
    page = window.pages["reports"]
    page.load_file(str(corrupted_image))
    page.output_selector.set_path(str(tmp_path / "invalid.html"))
    page.start_preview()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert page._bundle is None
    assert page.export_card.isVisible() is False
    assert page.banner.title_label.text() == "Report preview failed"
    assert page.banner.text_label.text()


def test_unredacted_report_requires_confirmation(
    window, qapp, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    window.navigate("reports")
    page = window.pages["reports"]
    page.confirmer = lambda *args, **kwargs: False
    page.load_file(str(jpeg_with_gps_and_date))

    assert page.redact_check.isChecked() is True
    page.redact_check.setChecked(False)
    process_events(qapp)

    assert page.redact_check.isChecked() is True
