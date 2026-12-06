"""Image input workflow and opt-in reverse geocoding tests."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from metaclean_gui.geocoding import GeocodeError, GeocodeResult
import metaclean_gui.widgets.metadata_view as metadata_view

from .helpers import process_events, wait_for, wait_until_idle


def _scan(window, qapp, path: Path):
    page = window.pages["scanner"]
    window.navigate("scanner")
    page.load_paths([str(path)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)
    return page


def test_manual_path_enter_loads_and_scans(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.path_edit.setText(str(jpeg_with_gps_and_date))
    QTest.keyClick(page.path_edit, Qt.Key.Key_Return)
    wait_until_idle(window.controller)
    process_events(qapp)
    assert len(page.results) == 1
    assert page.results[0].file_path.resolve() == jpeg_with_gps_and_date.resolve()
    assert page.stack.currentIndex() == 1
    assert page.path_edit.text() == str(jpeg_with_gps_and_date)


def test_manual_path_button_loads_and_scans(window, qapp, clean_jpeg: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.path_edit.setText(str(clean_jpeg))
    page.load_path_button.click()
    wait_until_idle(window.controller)
    process_events(qapp)
    assert len(page.results) == 1


def test_manual_path_invalid_and_unsupported(window, qapp, tmp_path: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.path_edit.setText(str(tmp_path / "missing.jpg"))
    page.load_manual_path()
    process_events(qapp)
    assert page.banner.title_label.text() == "Image path not found"
    assert page.results == []

    not_image = tmp_path / "notes.txt"
    not_image.write_text("hello", encoding="utf-8")
    page.path_edit.setText(str(not_image))
    page.load_manual_path()
    process_events(qapp)
    assert page.banner.title_label.text() == "Unsupported image format"
    assert page.results == []


def test_open_dialog_loads_and_auto_scans(window, qapp, monkeypatch, clean_jpeg: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileNames",
        staticmethod(lambda *args, **kwargs: ([str(clean_jpeg)], "")),
    )
    page.choose_file()
    wait_until_idle(window.controller)
    process_events(qapp)
    assert len(page.results) == 1
    assert page.results[0].file_path.resolve() == clean_jpeg.resolve()


def test_loading_second_image_clears_previous_results(window, qapp, jpeg_with_gps_and_date: Path, clean_jpeg: Path) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    assert page.results
    page.load_paths([str(clean_jpeg)], auto_scan=False)
    process_events(qapp)
    assert page.results == []
    assert page.stack.currentIndex() == 0
    assert page.path_edit.text() == str(clean_jpeg)


def test_paste_qpixmap_uses_real_qt_clipboard(window, qapp) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    pixmap = QPixmap(20, 14)
    pixmap.fill(Qt.GlobalColor.darkCyan)
    QApplication.clipboard().setPixmap(pixmap)
    process_events(qapp)
    page.paste_image()
    wait_until_idle(window.controller)
    process_events(qapp)
    assert len(page.results) == 1
    assert Path(page.selector.paths()[0]).exists()


def test_recent_temporary_clipboard_file_is_not_cleaned(window, qapp) -> None:
    from metaclean_gui.util import cleanup_clipboard_temp_files

    window.navigate("scanner")
    page = window.pages["scanner"]
    image = QImage(12, 12, QImage.Format.Format_RGB32)
    image.fill(0xFF112233)
    QApplication.clipboard().setImage(image)
    page.paste_image()
    wait_until_idle(window.controller)
    copied = Path(page.selector.paths()[0])
    cleanup_clipboard_temp_files(max_age_hours=24)
    assert copied.exists()


def test_geocoding_never_runs_automatically(window, qapp, monkeypatch, jpeg_with_gps_and_date: Path) -> None:
    called = {"value": False}

    def should_not_be_called(*args, **kwargs):
        called["value"] = True
        raise AssertionError("automatic geocoding is forbidden")

    monkeypatch.setattr(metadata_view, "reverse_geocode", should_not_be_called)
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    assert called["value"] is False
    # Default setting is disabled.
    assert page.metadata_panel.gps_card.lookup_button.isEnabled() is False


def test_geocoding_requires_confirmation(window, qapp, monkeypatch, jpeg_with_gps_and_date: Path) -> None:
    called = {"value": False}
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    card = page.metadata_panel.gps_card
    window.settings.set_geocoding_enabled(True)
    card.refresh_geocoding_availability()
    card.confirmer = lambda *args, **kwargs: False

    def should_not_run(*args, **kwargs):
        called["value"] = True
        raise AssertionError("consent was refused")

    monkeypatch.setattr(metadata_view, "reverse_geocode", should_not_run)
    card._lookup_location()
    process_events(qapp)
    assert called["value"] is False


def test_geocoding_success_updates_card(window, qapp, monkeypatch, jpeg_with_gps_and_date: Path) -> None:
    result = GeocodeResult(
        display_name="1 Example Street, Testville, Testland",
        city="Testville",
        region="Test Region",
        country="Testland",
        postcode="12345",
        precision="Street-level (provider-reported)",
        precision_detail="Provider-reported address; treat as approximate.",
    )
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    card = page.metadata_panel.gps_card
    window.settings.set_geocoding_enabled(True)
    card.refresh_geocoding_availability()
    card.confirmer = lambda *args, **kwargs: True
    monkeypatch.setattr(metadata_view, "reverse_geocode", lambda lat, lon: result)
    card._lookup_location()
    assert wait_for(lambda: card._geo_runner is None, 10000)
    process_events(qapp)
    assert "Testville" in card.location_label.text()
    assert "Street-level" in card.precision_label.text()


def test_geocoding_failure_is_reported(window, qapp, monkeypatch, jpeg_with_gps_and_date: Path) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    card = page.metadata_panel.gps_card
    window.settings.set_geocoding_enabled(True)
    card.refresh_geocoding_availability()
    card.confirmer = lambda *args, **kwargs: True

    def fail(lat, lon):
        raise GeocodeError("no internet connection")

    monkeypatch.setattr(metadata_view, "reverse_geocode", fail)
    card._lookup_location()
    assert wait_for(lambda: card._geo_runner is None, 10000)
    process_events(qapp)
    assert "no internet connection" in card.geo_status.text()


def test_cleaner_manual_path(window, qapp, clean_jpeg: Path) -> None:
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.path_edit.setText(str(clean_jpeg))
    QTest.keyClick(page.path_edit, Qt.Key.Key_Return)
    process_events(qapp)
    assert page.selector.path() == str(clean_jpeg)


def test_technical_metadata_area_is_visible_then_collapsible(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    panel = page.metadata_panel
    assert panel.technical_section.isVisible() is True
    assert "Hide all metadata" in panel.technical_toggle.text()
    panel.toggle_technical()
    process_events(qapp)
    assert panel.technical_section.isVisible() is False
    assert "Show all metadata" in panel.technical_toggle.text()
    panel.toggle_technical()
    process_events(qapp)
    assert panel.technical_section.isVisible() is True


def test_metadata_search_and_severity_filters(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    panel = page.metadata_panel
    total = panel.model.total_rows()
    assert total > 0
    panel.search.setText("GPSLatitude")
    process_events(qapp)
    assert panel.model.filtered_rows() <= total
    panel.search.clear()
    index = panel.severity_filter.findData("CRITICAL")
    panel.severity_filter.setCurrentIndex(index)
    process_events(qapp)
    visible = panel.model.visible_rows()
    assert all(row.risk == "CRITICAL" for row in visible)


def test_dashboard_sensitive_findings_are_real(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    report = page.results[0].privacy_report
    assert window.session.sensitive_findings == report.sensitive_count
    window.navigate("dashboard")
    process_events(qapp)
    assert window.pages["dashboard"].sensitive_card.value_label.text() == str(report.sensitive_count)


def test_cleaner_source_analysis_is_automatic(window, qapp, jpeg_with_gps_and_date: Path) -> None:
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.load_file(str(jpeg_with_gps_and_date))
    process_events(qapp)
    assert wait_for(lambda: page._source_scan_runner is None, 15000)
    process_events(qapp)
    assert page.source_scan_button.isEnabled() is True
    assert page.source_scan_button.text() == "Re-scan source"
    assert "analysis complete" in page.source_scan_label.text().lower()
    assert "sensitive" in page.source_scan_label.text().lower()
    assert page._plan is not None


def test_ctrl_v_in_path_field_with_image_imports_image(window, qapp) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    image = QImage(22, 16, QImage.Format.Format_RGB32)
    image.fill(0xFF2266AA)
    QApplication.clipboard().setImage(image)
    process_events(qapp)
    page.path_edit.setFocus()
    QTest.keyClick(page.path_edit, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    wait_until_idle(window.controller)
    process_events(qapp)
    assert len(page.results) == 1
    assert page.path_edit.text() == page.selector.paths()[0]


def test_ctrl_v_in_path_field_with_text_pastes_text(window, qapp, clean_jpeg: Path) -> None:
    window.navigate("scanner")
    page = window.pages["scanner"]
    QApplication.clipboard().setText(str(clean_jpeg))
    process_events(qapp)
    page.path_edit.clear()
    page.path_edit.setFocus()
    QTest.keyClick(page.path_edit, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    process_events(qapp)
    assert page.path_edit.text() == str(clean_jpeg)
    assert page.results == []


def test_copy_coordinates_and_map_open_are_explicit(window, qapp, monkeypatch, jpeg_with_gps_and_date: Path) -> None:
    from PySide6.QtGui import QDesktopServices

    page = _scan(window, qapp, jpeg_with_gps_and_date)
    card = page.metadata_panel.gps_card
    card._copy_coords()
    assert QApplication.clipboard().text() == "37.774933, -122.419400"

    opened = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString()) or True)
    )
    card._open_map()
    assert opened == ["https://www.google.com/maps?q=37.774933,-122.419400"]
