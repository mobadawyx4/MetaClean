"""Scanner result section layout, copy and filtering tests."""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtWidgets import QApplication, QSizePolicy

from metaclean_gui.labels import human_bytes
from metaclean_gui.metadata_sections import _FILE_TAG_NAMES, _normalise
from metaclean_gui.widgets.metadata_view import MetadataValueDialog

from .helpers import process_events, wait_for, wait_until_idle


def _scan(window, qapp, path: Path):
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(path)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp)
    page.metadata_panel.set_technical_visible(True)
    process_events(qapp)
    return page


def _sections(page):
    return {card.section.key: card for card in page.metadata_panel._section_cards}


def _long_description_image(tmp_path: Path) -> Path:
    path = tmp_path / "long_description.jpg"
    image = Image.new("RGB", (48, 36), (40, 80, 120))
    exif = image.getexif()
    exif[0x010E] = "Long description " * 220
    exif[0x013B] = "Alice Example"
    image.save(path, "JPEG", exif=exif)
    return path


def test_sections_are_present_and_use_actual_file_facts(
    window, qapp, jpeg_with_category_metadata: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_category_metadata)
    sections = _sections(page)
    assert list(sections) == ["file", "camera", "date", "author", "other"]

    file_card = sections["file"]
    labels = [row.prop.label for row in file_card._rows]
    for expected in ("File Name", "File Format", "File Size", "File Path", "Image Width", "Image Height", "Dimensions"):
        assert expected in labels
    values = {row.prop.label: row.prop.value for row in file_card._rows}
    scan = page.results[0]
    assert values["File Name"] == jpeg_with_category_metadata.name
    assert Path(values["File Path"]).resolve() == jpeg_with_category_metadata.resolve()
    assert values["File Format"] == scan.validation.format_name
    assert values["File Size"] == human_bytes(scan.validation.file_size)
    width, height = scan.validation.dimensions
    assert values["Dimensions"] == f"{width} × {height}"

    camera = [row.prop.label for row in sections["camera"]._rows]
    assert any(label.startswith("Camera Make") for label in camera)
    assert any(label.startswith("Camera Model") for label in camera)
    assert any(row.prop.label.startswith("Date Taken") for row in sections["date"]._rows)
    assert any(
        row.prop.label.startswith("Artist / Author")
        for row in sections["author"]._rows
    )
    assert page.metadata_panel.gps_card.isVisible()
    assert page.metadata_panel.model.total_rows() > 0


def test_rows_are_aligned_wrapped_and_never_empty(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    card = _sections(page)["file"]
    card.set_expanded(True)
    process_events(qapp)

    widths = {row.label_label.width() for row in card._rows}
    assert widths == {190}
    for row in card._rows:
        assert row.prop.value.strip()
        assert row.value_label.wordWrap() is True
        # The value column must occupy the available width and wrap.  ``Ignored``
        # is used on Windows-metric layouts so a long unbreakable value (e.g. a
        # temp path) cannot pin the page's minimum width; both policies fill the
        # row, so either is acceptable here.
        assert row.value_label.sizePolicy().horizontalPolicy() in (
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Ignored,
        )
        assert row.value_label.geometry().x() > row.label_label.geometry().x()


def test_long_value_preview_copy_and_full_view(
    window, qapp, tmp_path: Path
) -> None:
    page = _scan(window, qapp, _long_description_image(tmp_path))
    author = _sections(page)["author"]
    author.set_expanded(True)
    process_events(qapp)
    row = next(
        row for row in author._rows if row.prop.raw_name == "ImageDescription"
    )
    assert row._long is True
    assert row.view_button.isVisible() is True
    assert len(row.value_label.text()) < len(row.prop.value)
    assert row.prop.value.strip()

    row.copy_button.click()
    assert QApplication.clipboard().text() == row.prop.value

    dialog = MetadataValueDialog(row.prop, window)
    assert dialog.value_edit.toPlainText() == row.prop.value
    dialog._copy()
    assert QApplication.clipboard().text() == row.prop.value
    dialog.close()


def test_copy_value_section_and_all(
    window, qapp, jpeg_with_category_metadata: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_category_metadata)
    panel = page.metadata_panel
    file_card = _sections(page)["file"]
    row = next(row for row in file_card._rows if row.prop.label == "File Name")
    row.copy_button.click()
    assert QApplication.clipboard().text() == jpeg_with_category_metadata.name

    file_card.copy_section()
    section_text = QApplication.clipboard().text()
    assert section_text.startswith("[FILE INFORMATION]")
    assert f"File Name: {jpeg_with_category_metadata.name}" in section_text
    assert "File Path:" in section_text

    panel.copy_all_button.click()
    all_text = QApplication.clipboard().text()
    assert "[FILE INFORMATION]" in all_text
    assert "[CAMERA INFORMATION]" in all_text
    assert "[DATE & TIME]" in all_text
    assert "[AUTHOR & PERSONAL INFORMATION]" in all_text


def test_sections_collapse_and_expand_all(
    window, qapp, jpeg_with_category_metadata: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_category_metadata)
    panel = page.metadata_panel
    cards = panel._section_cards
    author = _sections(page)["author"]
    assert author.rows_container.isHidden() is True

    author.toggle_button.click()
    process_events(qapp)
    assert author.rows_container.isHidden() is False

    panel.collapse_all_button.click()
    process_events(qapp)
    assert all(card.rows_container.isHidden() for card in cards)

    panel.expand_all_button.click()
    process_events(qapp)
    assert all(card.rows_container.isHidden() is False for card in cards)


def test_search_category_severity_and_mask(
    window, qapp, jpeg_with_category_metadata: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_category_metadata)
    panel = page.metadata_panel
    sections = _sections(page)

    panel.search.setText("AcmeCam")
    process_events(qapp)
    assert sections["camera"].isVisible() is True
    assert sections["file"].isVisible() is False

    panel.search.clear()
    process_events(qapp)
    panel._on_category("device")
    process_events(qapp)
    assert sections["camera"].isVisible() is True
    assert sections["date"].isVisible() is False

    panel._on_category("all")
    panel.severity_filter.setCurrentIndex(panel.severity_filter.findData("HIGH"))
    process_events(qapp)
    assert sections["author"].isVisible() is True
    for card in panel._section_cards:
        for row in card._rows:
            if row.is_matched():
                assert row.prop.risk == "HIGH"

    panel.severity_filter.setCurrentIndex(panel.severity_filter.findData("all"))
    panel.sensitive_only.setChecked(True)
    process_events(qapp)
    for card in panel._section_cards:
        for row in card._rows:
            if row.isVisible():
                assert row.prop.sensitive is True
    panel.sensitive_only.setChecked(False)

    author = sections["author"]
    author.set_expanded(True)
    process_events(qapp)
    row = next(row for row in author._rows if row.prop.sensitive)
    panel.mask_sensitive.setChecked(True)
    process_events(qapp)
    assert "hidden" in row.value_label.text()
    assert row.copy_button.isEnabled() is False
    author.copy_section()
    masked_text = QApplication.clipboard().text()
    assert "hidden while Mask values" in masked_text

    panel.mask_sensitive.setChecked(False)
    process_events(qapp)
    assert row.value_label.text()
    assert row.copy_button.isEnabled() is True
    author.copy_section()
    assert "hidden while Mask values" not in QApplication.clipboard().text()


def test_gps_category_and_empty_search_messages(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    panel = page.metadata_panel
    panel._on_category("gps")
    process_events(qapp)
    assert panel.empty_label.isVisible() is True
    assert "Location & GPS" in panel.empty_label.text()

    panel._on_category("all")
    panel.search.setText("latitude")
    process_events(qapp)
    assert panel.empty_label.isVisible() is True
    assert "Location & GPS" in panel.empty_label.text()

    panel.search.setText("no-such-metadata-field")
    process_events(qapp)
    assert panel.empty_label.isVisible() is True
    assert "match" in panel.empty_label.text()

    panel.search.clear()
    process_events(qapp)
    assert panel.empty_label.isVisible() is False
    assert panel.sections_container.isVisible() is True


def test_responsive_resize_and_both_themes(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    panel = page.metadata_panel
    file_card = _sections(page)["file"]

    for width in (1080, 1500):
        window.resize(width, 820)
        # Windows delivers the resize/layout over real event-loop turns.
        wait_for(lambda: panel.technical_section.width() <= window.width(), 5000)
        panel.set_technical_visible(True)
        wait_for(lambda: panel.technical_section.isVisible(), 5000)
        wait_for(lambda: panel.technical_section.width() <= window.width(), 5000)
        # Compare against the actual window width: Qt may refuse to shrink below
        # its real minimum size, and the meaningful invariant is that no child
        # is wider than the window it lives in (no horizontal overflow).
        assert panel.technical_section.width() <= window.width()
        assert file_card.isVisible() is True
        assert all(row.value_label.wordWrap() for row in file_card._rows)

    for theme in ("dark", "light"):
        window.apply_theme(theme, persist=False)
        process_events(qapp)
        panel.set_technical_visible(True)
        process_events(qapp)
        assert panel.technical_section.isVisible() is True
        assert file_card.isVisible() is True


def test_every_non_gps_tag_appears_in_exactly_one_section(
    window, qapp, jpeg_with_category_metadata: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_category_metadata)
    panel = page.metadata_panel
    sections = _sections(page)
    tag_keys = [
        row.prop.tag_key
        for card in sections.values()
        for row in card._rows
        if row.prop.tag_key
    ]
    assert len(tag_keys) == len(set(tag_keys))

    for row in panel._build_rows(page.results[0]):
        tag = row.tag
        if not row.value.strip():
            continue
        if tag.category == "gps" or tag.group.upper() == "GPS" or "gps" in tag.name.casefold():
            continue
        if _normalise(tag.name) in _FILE_TAG_NAMES:
            continue
        assert tag.key in tag_keys, f"{tag.name} was not placed in a section"


def test_set_scan_none_clears_sections(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    panel = page.metadata_panel
    panel.set_scan(None)
    process_events(qapp)
    assert panel._section_cards == []
    assert "No scan loaded" in panel.empty_label.text()
    assert panel.technical_section.isVisible() is False


def test_missing_or_empty_values_are_omitted(
    window, qapp, clean_jpeg: Path
) -> None:
    page = _scan(window, qapp, clean_jpeg)
    sections = _sections(page)
    assert "file" in sections
    assert "other" in sections
    assert "camera" not in sections
    assert "date" not in sections
    assert "author" not in sections
    for card in sections.values():
        for row in card._rows:
            assert row.prop.value.strip()
            assert row.prop.value not in ("—", "(empty)")
    labels = [row.prop.label for row in sections["file"]._rows]
    if "Color Mode" in labels:
        value = next(
            row.prop.value for row in sections["file"]._rows if row.prop.label == "Color Mode"
        )
        assert value.strip()


def test_category_rail_click_filters_sections(
    window, qapp, jpeg_with_category_metadata: Path
) -> None:
    page = _scan(window, qapp, jpeg_with_category_metadata)
    panel = page.metadata_panel
    rail = panel.category_list
    assert "all" in rail._items
    assert "device" in rail._items
    rail._items["device"].clicked.emit("device")
    process_events(qapp)
    assert panel._category == "device"
    assert rail._items["device"].property("active") is True
    assert _sections(page)["camera"].isVisible() is True
    assert _sections(page)["date"].isVisible() is False
