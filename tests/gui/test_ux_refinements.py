"""Regression tests for the 2.0.4 UI/UX refinements."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from modules.batch_processor import BatchFileResult, BatchSummary
from metaclean_gui import services
from metaclean_gui import util as util_mod
from metaclean_gui.pages.scanner import ScannerPage
from metaclean_gui.settings import Settings
from metaclean_gui.widgets.cards import PathValue

from .helpers import process_events, wait_for, wait_until_idle


def test_sidebar_labels_match_their_destinations(window, qapp) -> None:
    assert window._nav_buttons["batch"].text() == "Batch Processing"
    assert window._nav_buttons["reports"].text() == "Reports"
    assert set(window._section_labels) == {"WORKFLOWS", "MANAGE"}

    # Every sidebar entry opens the page whose title it advertises.
    for key, title in (
        ("dashboard", "Dashboard"),
        ("scanner", "Metadata Scanner"),
        ("cleaner", "Privacy Cleaner"),
        ("verification", "Verification"),
        ("sharecheck", "Share Check"),
        ("batch", "Batch Processing"),
        ("reports", "Reports"),
        ("settings", "Settings"),
        ("about", "About MetaClean"),
    ):
        window.navigate(key)
        process_events(qapp)
        assert window.title_label.text() == title
        assert window.stack.currentWidget() is window.pages[key]
        assert window._nav_buttons[key].isChecked() is True


def test_theme_toggle_has_accessible_name_and_shortcut(window, qapp) -> None:
    button = window.theme_button
    assert button.accessibleName()
    assert button.toolTip()
    assert button.shortcut().toString() == "Ctrl+Shift+T"
    before = button.toolTip()
    window._toggle_theme()
    process_events(qapp)
    assert button.toolTip() != before
    assert button.accessibleName()
    window._toggle_theme()
    process_events(qapp)


def test_final_feedback_uses_one_channel(window, qapp) -> None:
    window.controller.end("Cleaning finished", "success")
    process_events(qapp)
    assert window.operation_bar.status_label.text() == "Cleaning finished"
    assert window.toast.isVisible() is False


def test_flow_strip_is_informational_not_interactive(window, qapp) -> None:
    assert "informational" in window.flow.toolTip().lower()
    assert window.flow.accessibleName() == "Workflow overview"
    assert "not interactive" in window.flow.accessibleDescription().lower()


def test_dashboard_has_a_single_source_of_session_numbers(window, qapp) -> None:
    dashboard = window.pages["dashboard"]
    assert dashboard.summary_scanned is dashboard.scanned_card.value_label
    assert dashboard.summary_sensitive is dashboard.sensitive_card.value_label
    assert dashboard.summary_verified is dashboard.verified_card.value_label
    texts = [child.text() for child in dashboard.findChildren(type(dashboard.scanned_card.title_label))]
    assert "SESSION TOTALS" not in texts


def test_cleaner_auto_builds_the_plan_and_gates_execution(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.load_file(str(jpeg_with_gps_and_date))
    process_events(qapp)

    assert wait_for(lambda: page._source_scan_runner is None, 20000)
    assert wait_for(lambda: page._plan is not None, 20000)
    process_events(qapp)

    assert page.clean_button.isEnabled() is True
    assert "ready" in page.plan_status.text().lower()
    labels = [child.text() for child in page.preview_body.parentWidget().findChildren(type(page.source_scan_label))]
    assert "CLEANING PLAN" in labels


def test_cleaner_refuses_a_stale_plan(
    window, qapp, jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.confirmer = lambda *args, **kwargs: True
    output = temp_dir / "stale-plan-output.jpg"
    page.load_file(str(jpeg_with_gps_and_date))
    page.output_selector.set_path(str(output))
    assert wait_for(lambda: page._plan is not None, 20000)

    # Change the source identity after the plan was built.
    future = jpeg_with_gps_and_date.stat().st_mtime + 5
    os.utime(jpeg_with_gps_and_date, (future, future))
    page.start_clean()
    process_events(qapp)

    assert output.exists() is False
    assert "source changed" in page.banner.title_label.text().lower()
    assert page._plan is None or page._plan.is_source_current() is False
    wait_for(lambda: page._source_scan_runner is None, 20000)


def test_scanner_respects_saved_mode_and_uses_short_summary(window, qapp) -> None:
    window.settings.set_default_scan_mode("deep")
    page = ScannerPage(window.session, window.controller, window.settings)
    try:
        assert page.mode_combo.currentData() == "deep"
        assert len(page.mode_hint.text()) < 80
        assert "structured" in page.mode_hint.text().lower()
        assert len(page.mode_hint.toolTip()) > len(page.mode_hint.text())

        # Selecting a different mode is remembered for the next session.
        index = page.mode_combo.findData("full")
        page.mode_combo.setCurrentIndex(index)
        process_events(qapp)
        assert window.settings.default_scan_mode() == "full"
    finally:
        page.deleteLater()
        window.settings.set_default_scan_mode("standard")


def test_batch_cancellation_distinguishes_all_outcomes(window, qapp) -> None:
    window.navigate("batch")
    page = window.pages["batch"]
    summary = BatchSummary(
        total_found=5,
        processed_count=2,
        success_count=1,
        failure_count=1,
        cancelled=True,
        cancelled_count=3,
    )
    page._on_finished(summary)
    process_events(qapp)

    text = page.banner.text_label.text()
    assert "Verified clean: 0" in text
    assert "Needs review: 0" in text
    assert "Failed: 1" in text
    assert "Skipped: 0" in text
    assert "Not started because of the cancellation: 3" in text
    assert "half-written" in text or "between files" in text


def test_path_value_keeps_full_path_copyable(tmp_path: Path) -> None:
    full = str(tmp_path / ("very-long-name-" + "x" * 90) / "output.jpg")
    widget = PathValue(full)
    try:
        assert widget.path() == full
        assert widget.label.toolTip() == full
        assert widget.label.accessibleName().endswith(full)
        assert widget.copy_button.accessibleName()
    finally:
        widget.deleteLater()


# ----------------------------------------------------------------------
# Clipboard data-safety regressions (H2 / H3)
# ----------------------------------------------------------------------

@pytest.fixture
def clipboard_dir(tmp_path: Path, monkeypatch) -> Path:
    """Isolate the clipboard cache so cleanup tests never touch real files."""
    directory = tmp_path / "clipboard-cache"
    directory.mkdir()
    monkeypatch.setattr(util_mod, "clipboard_temp_dir", lambda: directory)
    return directory


def _age(path: Path, hours: int) -> None:
    stamp = time.time() - hours * 3600
    os.utime(path, (stamp, stamp))


def test_clipboard_cleanup_only_removes_old_app_files(clipboard_dir: Path) -> None:
    old_import = clipboard_dir / "clipboard-abc123.png"
    old_import.write_bytes(b"png")
    os.chmod(old_import, 0o600)
    _age(old_import, 48)

    # An output the user produced, an unrelated file and a fresh import must all
    # survive, even when they sit in the same directory.
    cleaned_output = clipboard_dir / "holiday_clean.png"
    cleaned_output.write_bytes(b"user output")
    os.chmod(cleaned_output, 0o600)
    _age(cleaned_output, 48)

    unrelated = clipboard_dir / "notes.txt"
    unrelated.write_text("keep me", encoding="utf-8")
    _age(unrelated, 48)

    fresh_import = clipboard_dir / "clipboard-fresh.png"
    fresh_import.write_bytes(b"png")
    os.chmod(fresh_import, 0o600)

    util_mod.cleanup_clipboard_temp_files(max_age_hours=24)

    assert old_import.exists() is False
    assert cleaned_output.exists() is True
    assert unrelated.exists() is True
    assert fresh_import.exists() is True


def test_clipboard_cleanup_ignores_posix_mode_bits_on_windows(
    clipboard_dir: Path,
) -> None:
    """On Windows ``os.chmod`` cannot clear group/other bits.

    ``st_mode`` for a normal file is ``0o666`` there, so a POSIX-only
    "private mode" guard would leak clipboard imports forever.  The cleanup
    logic must honour that platform difference while still only removing
    app-created names (never outputs, unrelated files or symlinks).

    This checks the branch predicate directly; it is a unit-level check, not a
    substitute for a real Windows run (see the ``windows-latest`` CI job).
    """
    source = util_mod.cleanup_clipboard_temp_files.__doc__ or ""
    import inspect

    code = inspect.getsource(util_mod.cleanup_clipboard_temp_files)
    # The guard must be POSIX-scoped, not an unconditional st_mode check.
    assert 'os.name' in code and "0o077" in code, code
    assert "os.name != \"posix\"" in code

    # Functional check on the current (POSIX) platform: an old app-created file
    # with private mode bits is removed; a user-named file and unrelated file
    # survive even when they are older than the cutoff.
    old_import = clipboard_dir / "clipboard-xyz789.png"
    old_import.write_bytes(b"png")
    os.chmod(old_import, 0o600)
    _age(old_import, 48)
    user_output = clipboard_dir / "holiday_clean.png"
    user_output.write_bytes(b"user output")
    os.chmod(user_output, 0o600)
    _age(user_output, 48)
    unrelated = clipboard_dir / "README.txt"
    unrelated.write_text("keep", encoding="utf-8")
    _age(unrelated, 48)

    util_mod.cleanup_clipboard_temp_files(max_age_hours=24)

    assert old_import.exists() is False
    assert user_output.exists() is True
    assert unrelated.exists() is True
    assert source  # docstring retained


def test_clipboard_cleanup_never_follows_or_deletes_symlinks(clipboard_dir: Path) -> None:
    target = clipboard_dir.parent / "outside.png"
    target.write_bytes(b"outside")
    link = clipboard_dir / "clipboard-link.png"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are not available on this platform")
    _age(link, 48)

    util_mod.cleanup_clipboard_temp_files(max_age_hours=24)

    assert link.exists() is True
    assert target.exists() is True
    assert util_mod.is_clipboard_temp_path(link) is False


def test_clipboard_path_detection_rejects_unrelated_files(
    clipboard_dir: Path, tmp_path: Path
) -> None:
    inside = clipboard_dir / "clipboard-x.png"
    inside.write_bytes(b"png")
    outside = tmp_path / "photo.png"
    outside.write_bytes(b"png")

    assert util_mod.is_clipboard_temp_path(inside) is True
    assert util_mod.is_clipboard_temp_path(outside) is False
    assert util_mod.is_clipboard_temp_path(None) is False


def test_suggested_outputs_never_target_the_clipboard_cache(
    clipboard_dir: Path,
) -> None:
    source = clipboard_dir / "clipboard-source.png"
    source.write_bytes(b"png")
    settings = Settings(QSettings(str(clipboard_dir.parent / "settings.ini"), QSettings.Format.IniFormat))

    cleaned = Path(settings.suggested_output(str(source)))
    report = Path(settings.suggested_report_path(str(source), "html"))

    assert clipboard_dir.resolve() not in cleaned.resolve().parents
    assert clipboard_dir.resolve() not in report.resolve().parents
    assert cleaned.name == "clipboard-source_clean.png"
    assert report.name == "clipboard-source_report.html"


def test_scanner_labels_clipboard_source_with_limitation(window, qapp) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    image = QImage(16, 12, QImage.Format.Format_RGB32)
    image.fill(0xFF223344)
    QApplication.clipboard().setImage(image)
    process_events(qapp)

    page.paste_image()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert page.results, "clipboard paste should produce a scan result"
    assert page.clipboard_notice.isVisible() is True
    source_value = next(
        value.text()
        for key, value in page.file_card._rows
        if key.text() == "Source"
    )
    assert source_value.startswith("Clipboard image")
    assert "original" in page._clipboard_notice_text.text().lower()
    assert page._clipboard_notice_button.isVisible() is True

    # The notice disappears once a normal file is selected.
    page._update_clipboard_notice([])
    assert page.clipboard_notice.isVisible() is False


# ----------------------------------------------------------------------
# H1: never overstate verification in batch results
# ----------------------------------------------------------------------

def _result(**kwargs) -> BatchFileResult:
    defaults = dict(input_path=Path("/tmp/in.jpg"), output_path=Path("/tmp/out.jpg"))
    defaults.update(kwargs)
    return BatchFileResult(**defaults)


def test_batch_status_distinguishes_failure_from_review() -> None:
    assert services.batch_file_status(_result(skipped=True)) == "Skipped"
    assert services.batch_file_status(_result(success=True, verification_outcome="SCAN ONLY")) == "Scanned"
    assert (
        services.batch_file_status(
            _result(success=True, verification_outcome="VERIFIED CLEAN")
        )
        == "Verified clean"
    )
    assert (
        services.batch_file_status(
            _result(success=True, verification_outcome="PARTIALLY CLEANED")
        )
        == "Needs review"
    )
    assert (
        services.batch_file_status(
            _result(success=True, verification_outcome="SENSITIVE DATA REMAINS")
        )
        == "Needs review"
    )
    assert (
        services.batch_file_status(
            _result(success=True, verification_outcome="UNVERIFIED")
        )
        == "Needs review"
    )
    assert (
        services.batch_file_status(
            _result(success=False, error_message="boom")
        )
        == "Failed"
    )


def test_batch_summary_counts_review_rows_and_sorts_them_first() -> None:
    results = [
        _result(input_path=Path("/tmp/clean.jpg"), success=True, verification_outcome="VERIFIED CLEAN"),
        _result(input_path=Path("/tmp/review.jpg"), success=True, verification_outcome="PARTIALLY CLEANED"),
        _result(input_path=Path("/tmp/fail.jpg"), success=False, error_message="boom"),
        _result(input_path=Path("/tmp/skip.jpg"), skipped=True),
    ]
    summary = BatchSummary(
        total_found=4,
        success_count=2,
        failure_count=1,
        verified_clean_count=1,
        partially_cleaned_count=1,
        file_results=results,
    )
    assert services.batch_needs_review_count(summary) == 1

    from metaclean_gui.pages.batch import BatchTableModel

    model = BatchTableModel()
    for item in results:
        model.append(services.batch_progress_payload(item, 0, len(results)))
    model.sort_needing_review_first()
    statuses = [row["status"] for row in model.rows()]
    assert statuses[0] == "Failed"
    assert statuses[1] == "Needs review"
    assert statuses[-1] == "Skipped"



# ----------------------------------------------------------------------
# M1: the Scanner never reports green success when nothing was scanned
# ----------------------------------------------------------------------

def test_scanner_reports_failure_when_all_files_are_rejected(
    window, qapp, tmp_path: Path
) -> None:
    from modules.metadata_scanner import MetadataScanner

    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"not an image")

    window.navigate("scanner")
    page = window.pages["scanner"]
    results = [MetadataScanner().scan(bad)]
    assert results[0].validation.is_valid is False
    page._on_scan_finished(results)
    process_events(qapp)

    assert "could not be read" in page.banner.text_label.text().lower() or (
        "no image could be scanned" in page.banner.title_label.text().lower()
    )
    assert page.banner.property("level") == "error"
    # The global status bar must not say "success" either.
    assert "failed" in window.operation_bar.status_label.text().lower()


def test_scanner_reports_mixed_results_as_warning(
    window, qapp, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    from modules.metadata_scanner import MetadataScanner

    bad = tmp_path / "broken.jpg"
    bad.write_bytes(b"not an image")
    scanner = MetadataScanner()
    good = scanner.scan(jpeg_with_gps_and_date)
    bad_result = scanner.scan(bad)

    window.navigate("scanner")
    page = window.pages["scanner"]
    page._on_scan_finished([good, bad_result])
    process_events(qapp)

    assert page.banner.property("level") == "warning"
    assert "rejected" in page.banner.text_label.text().lower()
    # The global status bar shows the same outcome with a warning icon, not a
    # green check; assert the controller's last level rather than the colour.
    assert window.controller.last_level == "warning"
    assert "rejected" in window.operation_bar.status_label.text().lower()


# ----------------------------------------------------------------------
# M9 / L8: workflow step states and distinct warning vs error icons
# ----------------------------------------------------------------------

def test_flow_steps_mark_current_step(window, qapp) -> None:
    window.navigate("scanner")
    process_events(qapp)
    states = window.flow.step_states()
    assert states[0] == "current"
    assert states[1] == "upcoming"
    window.navigate("verification")
    process_events(qapp)
    assert window.flow.step_states()[1] == "current"


def test_warning_and_error_banners_use_different_icons(window, qapp) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    from metaclean_gui import icons

    page.banner.show_message("warning", "W", "x")
    process_events(qapp)
    assert icons._ICONS.get("alert") is not None
    assert icons._ICONS.get("error") is not None
    assert icons._ICONS["alert"] != icons._ICONS["error"]
    # Accessible name conveys level, not just colour.
    page.banner.show_message("error", "Broken", "details")
    process_events(qapp)
    assert page.banner.accessibleName().startswith("Error:")


# ----------------------------------------------------------------------
# L1: status bar keeps the last outcome (never flashes green "Ready")
# ----------------------------------------------------------------------

def test_status_bar_keeps_failure_outcome(window, qapp) -> None:
    window.controller.begin("Working")
    window.controller.end("Operation failed", "error")
    process_events(qapp)
    assert window.operation_bar.status_label.text() == "Operation failed"
    assert window.controller.last_level == "error"


# ----------------------------------------------------------------------
# M6: one invalid file does not reject the whole multi-selection
# ----------------------------------------------------------------------

def test_scanner_accepts_valid_files_and_reports_rejected(
    window, qapp, jpeg_with_gps_and_date: Path, tmp_path: Path
) -> None:
    bad = tmp_path / "note.txt"
    bad.write_text("not an image", encoding="utf-8")
    window.navigate("scanner")
    page = window.pages["scanner"]

    ok = page._apply_paths([str(jpeg_with_gps_and_date), str(bad)], auto_scan=False)
    process_events(qapp)
    assert ok is True
    assert page.selector.paths() == [str(jpeg_with_gps_and_date)]
    assert page.banner.title_label.text() == "Some files were skipped"


# ----------------------------------------------------------------------
# L12: a single clear default coordinate string
# ----------------------------------------------------------------------

def test_gps_shows_single_coordinate_row(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    from .helpers import wait_until_idle

    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(jpeg_with_gps_and_date)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)
    card = page.metadata_panel.gps_card
    assert "Coordinates" in card.compact_rows
    assert "Latitude" not in card.compact_rows


# ----------------------------------------------------------------------
# L6: the last-used directory is remembered and validated
# ----------------------------------------------------------------------

def test_last_directory_is_remembered_and_validated(
    window, tmp_path: Path
) -> None:
    settings = window.settings
    folder = tmp_path / "pictures"
    folder.mkdir()
    settings.set_last_directory(str(folder / "image.jpg"))
    assert settings.last_directory() == str(folder)

    # A deleted folder falls back safely instead of returning a stale path.
    import shutil

    shutil.rmtree(folder)
    assert settings.last_directory() == ""


# ----------------------------------------------------------------------
# L5: JSON preview is monospace
# ----------------------------------------------------------------------

def test_json_preview_is_monospace(window, qapp) -> None:
    window.navigate("reports")
    page = window.pages["reports"]
    assert "monospace" in page.json_preview.styleSheet().lower()


def test_temp_dir_uses_platform_standard_paths(qapp) -> None:
    """Clipboard cache resolves through Qt standard paths, not a hard-coded dir."""
    from metaclean_gui.util import _private_cache_base

    base = _private_cache_base()
    assert base.is_absolute()
    assert base.name == "metaclean"


def test_batch_residual_risk_always_presents_needs_review() -> None:
    residual = _result(
        success=False,
        removal_status="COMPLETED",
        verification_state="RESIDUAL RISK",
        verification_outcome="PARTIALLY CLEANED",
    )
    residual_verified_outcome = _result(
        success=False,
        removal_status="COMPLETED",
        verification_state="RESIDUAL RISK",
        verification_outcome="VERIFIED CLEAN",
    )
    assert services.batch_file_status(residual) == "Needs review"
    assert services.batch_file_status(residual_verified_outcome) == "Needs review"


def test_batch_summary_dict_exposes_warnings_and_incomplete_only() -> None:
    summary = BatchSummary(warning_count=2, incomplete_count=3)
    data = services.batch_summary_dict(summary)
    assert data["warnings"] == 2
    assert data["incomplete"] == 3
    assert "needs_review" not in data


# ---------------------------------------------------------------------------
# Issue 6: Mask values must also cover the GPS card and search filtering
# ---------------------------------------------------------------------------
def _open_scanner_scan(window, qapp, path: Path):
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(path)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)
    return page


def test_gps_card_masks_values_geocode_and_blocks_actions(
    window, qapp, monkeypatch, jpeg_with_gps_and_date: Path
) -> None:
    import metaclean_gui.widgets.metadata_view as metadata_view
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QApplication
    from metaclean_gui.geocoding import GeocodeResult

    page = _open_scanner_scan(window, qapp, jpeg_with_gps_and_date)
    panel = page.metadata_panel
    card = panel.gps_card
    card.details_toggle.click()
    process_events(qapp)
    original_coords = card.compact_rows["Coordinates"].text()
    assert "37.774" in original_coords

    window.settings.set_geocoding_enabled(True)
    card.refresh_geocoding_availability()
    result = GeocodeResult(
        display_name="1 Example Street, Testville, Testland",
        city="Testville",
        region="Test Region",
        country="Testland",
        postcode="12345",
        precision="Street-level (provider-reported)",
        precision_detail="Provider-reported address; treat as approximate.",
    )
    calls = {"geocode": 0, "open": 0}
    card.confirmer = lambda *args, **kwargs: True

    def fake_geocode(lat, lon):
        calls["geocode"] += 1
        return result

    monkeypatch.setattr(metadata_view, "reverse_geocode", fake_geocode)
    card._lookup_location()
    assert wait_for(lambda: card._geo_runner is None, 10000)
    process_events(qapp)
    assert "Testville" in card.location_label.text()
    assert card.lookup_button.isEnabled() is True

    def fake_open(url):
        calls["open"] += 1
        return True

    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(fake_open))
    QApplication.clipboard().setText("sentinel")
    panel.mask_sensitive.setChecked(True)
    process_events(qapp)

    assert "37.774" not in card.compact_rows["Coordinates"].text()
    assert "hidden" in card.compact_rows["Coordinates"].text()
    for label in card._rows.values():
        assert "37.774" not in label.text()
        assert "122.419" not in label.text()
        assert "hidden" in label.text() or label.text() in ("—", "")
    for label in (card.location_label, card.precision_label, card.geo_status):
        assert "Testville" not in label.text()
        assert "37.774" not in label.text()
    assert card.copy_coords_button.isEnabled() is False
    assert card.open_map_button.isEnabled() is False
    assert card.lookup_button.isEnabled() is False

    before = calls["geocode"]
    card._copy_coords()
    card._open_map()
    card._lookup_location()
    process_events(qapp)
    assert QApplication.clipboard().text() == "sentinel"
    assert calls["open"] == 0
    assert calls["geocode"] == before

    panel.mask_sensitive.setChecked(False)
    process_events(qapp)
    assert card.compact_rows["Coordinates"].text() == original_coords
    assert "Testville" in card.location_label.text()
    assert "Street-level" in card.precision_label.text()
    assert "37.774" in card._rows["Latitude (decimal)"].text()
    assert card.copy_coords_button.isEnabled() is True
    assert card.open_map_button.isEnabled() is True
    assert card.lookup_button.isEnabled() is True


def test_masked_search_excludes_sensitive_values_but_keeps_names(
    window, qapp, tmp_path: Path
) -> None:
    from PIL import Image

    image_path = tmp_path / "masked_search.jpg"
    image = Image.new("RGB", (48, 36), (30, 90, 140))
    exif = image.getexif()
    exif[0x013B] = "MASKED_AUTHOR_TOKEN_98765"
    image.save(image_path, "JPEG", exif=exif)

    page = _open_scanner_scan(window, qapp, image_path)
    panel = page.metadata_panel
    panel.set_technical_visible(True)
    process_events(qapp)
    token = "MASKED_AUTHOR_TOKEN_98765"

    panel.search.setText(token)
    process_events(qapp)
    assert panel.model.filtered_rows() > 0
    author = next(
        card for card in panel._section_cards if card.section.key == "author"
    )
    assert author.isVisible() is True

    panel.mask_sensitive.setChecked(True)
    process_events(qapp)
    assert panel.model.filtered_rows() == 0
    assert author.isVisible() is False

    panel.search.setText("Artist")
    process_events(qapp)
    assert panel.model.filtered_rows() > 0
    assert author.isVisible() is True
    matching = [
        row for row in author._rows
        if row.prop.raw_name == "Artist" and row.is_matched()
    ]
    assert matching
    assert token not in matching[0].value_label.text()
    assert "hidden" in matching[0].value_label.text()

    # The table model itself must re-apply its search when masking changes.
    panel.search.clear()
    process_events(qapp)
    panel.mask_sensitive.setChecked(False)
    process_events(qapp)
    panel.model.set_search(token)
    assert panel.model.filtered_rows() > 0
    panel.model.set_mask_sensitive(True)
    assert panel.model.filtered_rows() == 0
    panel.model.set_search("Artist")
    assert panel.model.filtered_rows() > 0
