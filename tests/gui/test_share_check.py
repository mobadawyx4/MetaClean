"""Share Check GUI: honest verdicts, masked values and safe-copy flow."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtWidgets import QLabel

from metaclean_gui import services
from metaclean_gui.pages.share_check import ShareCheckPage
from metaclean_gui.widgets.image_input import ImageInput
from modules.share_check import (
    SAFE_COPY_RESIDUAL_RISK,
    SAFE_COPY_UNVERIFIED,
    SAFE_COPY_VERIFIED_CLEAN,
    UNMEASURED_VERDICT,
    SafeCopyResult,
)

from .helpers import process_events, wait_until_idle


def _all_label_texts(page) -> str:
    return "\n".join(
        widget.text() for widget in page.findChildren(QLabel) if widget.text()
    )


def _check(window, qapp, image: Path, *, platform: str = "whatsapp", mode: str = "photo"):
    window.navigate("sharecheck")
    page = window.pages["sharecheck"]
    platform_index = page.platform_combo.findData(platform)
    assert platform_index >= 0
    page.platform_combo.setCurrentIndex(platform_index)
    mode_index = page.mode_combo.findData(mode)
    assert mode_index >= 0, f"{mode} is not available for {platform}"
    page.mode_combo.setCurrentIndex(mode_index)
    page.load_path(str(image))
    page.start_check()
    wait_until_idle(window.controller)
    process_events(qapp)
    return page


def test_share_check_page_is_wired_and_uses_unified_image_input(window, qapp) -> None:
    window.navigate("sharecheck")
    process_events(qapp)
    page = window.pages["sharecheck"]
    assert isinstance(page, ShareCheckPage)
    assert isinstance(page.selector, ImageInput)
    assert window._nav_buttons["sharecheck"].isChecked() is True
    assert window.title_label.text() == "Share Check"
    assert page.safe_copy_button.text() == "Prepare safe copy"
    assert page.check_button.isEnabled() is False
    assert page.safe_copy_button.isEnabled() is False


def test_platform_selection_updates_mode_choices(window, qapp) -> None:
    window.navigate("sharecheck")
    page = window.pages["sharecheck"]
    expected = {
        "whatsapp": ["photo", "hd", "document"],
        "telegram": ["photo", "file"],
        "facebook": ["post", "messenger"],
    }
    for platform_key, modes in expected.items():
        page.platform_combo.setCurrentIndex(page.platform_combo.findData(platform_key))
        process_events(qapp)
        actual = [
            page.mode_combo.itemData(index)
            for index in range(page.mode_combo.count())
        ]
        assert actual == modes


def test_unmeasured_verdict_is_plain_language_and_masked(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _check(window, qapp, jpeg_with_gps_and_date)
    assert page._has_result is True
    assert page.last_assessment is not None
    assert page.verdict_label is not None
    assert page.verdict_label.text() == UNMEASURED_VERDICT
    assert page.profile_status_badge is not None
    assert page.profile_status_badge.text() == "not measured yet"
    assert page.banner.title_label.text() == "Platform behavior not measured yet"
    assert page.banner.text_label.text() == UNMEASURED_VERDICT
    assert page.receiver_exposure_note is not None
    assert (
        page.receiver_exposure_note.text()
        == "Receiver exposure: not measured yet — no prediction is made."
    )
    assert page.stack.currentIndex() == 1
    texts = _all_label_texts(page)
    assert "[MASKED]" in texts
    assert "Platform stripping is never guaranteed." in texts
    assert "additive heuristic, not a probability" in texts
    assert "37.7746" not in texts
    assert "122.4194" not in texts
    assert "2026:06:15" not in texts


def test_changing_target_clears_the_previous_result(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _check(window, qapp, jpeg_with_gps_and_date)
    assert page._has_result is True

    page.platform_combo.setCurrentIndex(page.platform_combo.findData("telegram"))
    process_events(qapp)

    assert page._has_result is False
    assert page.last_assessment is None
    assert page.stack.currentIndex() == 0
    assert page.banner.title_label.text() == "Previous Share Check cleared"
    assert page.mode_combo.currentData() == "photo"


def test_prepare_safe_copy_shows_verified_result_and_path(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    original_hash = hashlib.sha256(jpeg_with_gps_and_date.read_bytes()).hexdigest()
    page = _check(window, qapp, jpeg_with_gps_and_date)

    page.start_safe_copy()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert page.stack.currentIndex() == 1
    assert page._has_safe_copy is True
    assert page.last_safe_copy is not None
    assert page.last_safe_copy.state == SAFE_COPY_VERIFIED_CLEAN
    assert page.safe_copy_state_badge is not None
    assert page.safe_copy_state_badge.text() == SAFE_COPY_VERIFIED_CLEAN
    assert page.safe_copy_banner is not None
    assert page.safe_copy_banner.title_label.text() == "VERIFIED CLEAN"
    assert page.safe_copy_banner.property("level") == "success"
    assert page.safe_copy_path_value is not None
    output_path = Path(page.safe_copy_path_value.path())
    assert output_path.is_file()
    assert output_path.name == "gps_date_safe_copy.jpg"
    assert output_path != jpeg_with_gps_and_date
    assert (
        hashlib.sha256(jpeg_with_gps_and_date.read_bytes()).hexdigest()
        == original_hash
    )
    # The assessment stays visible above the safe-copy result.
    assert page.verdict_label is not None
    assert page.verdict_label.text() == UNMEASURED_VERDICT
    assert window.operation_bar.status_label.text() == "Safe copy verified clean"


def test_unverified_safe_copy_is_reported_honestly(
    window, qapp, jpeg_with_gps_and_date: Path, monkeypatch
) -> None:
    window.navigate("sharecheck")
    page = window.pages["sharecheck"]
    page.load_path(str(jpeg_with_gps_and_date))

    def fake_safe_copy(*_args, **_kwargs):
        return SafeCopyResult(
            source_path=jpeg_with_gps_and_date,
            output_path=None,
            state=SAFE_COPY_UNVERIFIED,
            reason="Verification backend unavailable.",
            original_unchanged=True,
            original_sha256="test",
        )

    monkeypatch.setattr(services, "prepare_share_safe_copy", fake_safe_copy)
    page.start_safe_copy()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert page.last_safe_copy is not None
    assert page.last_safe_copy.state == SAFE_COPY_UNVERIFIED
    assert page.safe_copy_state_badge is not None
    assert page.safe_copy_state_badge.text() == "UNVERIFIED"
    assert page.safe_copy_banner is not None
    assert page.safe_copy_banner.title_label.text() == "UNVERIFIED"
    assert page.safe_copy_banner.property("level") == "error"
    assert "Verification backend unavailable." in page.safe_copy_banner.text_label.text()
    assert "Do not rely on this copy" in page.safe_copy_banner.text_label.text()
    assert page.safe_copy_path_value is None
    assert window.operation_bar.status_label.text() == "Safe copy unverified"


def test_residual_risk_safe_copy_is_not_shown_as_clean(
    window, qapp, jpeg_with_gps_and_date: Path, monkeypatch
) -> None:
    window.navigate("sharecheck")
    page = window.pages["sharecheck"]
    page.load_path(str(jpeg_with_gps_and_date))

    def fake_safe_copy(*_args, **_kwargs):
        return SafeCopyResult(
            source_path=jpeg_with_gps_and_date,
            output_path=None,
            state=SAFE_COPY_RESIDUAL_RISK,
            reason="Non-structural metadata remains in the safe copy.",
            original_unchanged=True,
            original_sha256="test",
        )

    monkeypatch.setattr(services, "prepare_share_safe_copy", fake_safe_copy)
    page.start_safe_copy()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert page.safe_copy_state_badge is not None
    assert page.safe_copy_state_badge.text() == SAFE_COPY_RESIDUAL_RISK
    assert page.safe_copy_banner is not None
    assert page.safe_copy_banner.title_label.text() == "RESIDUAL RISK"
    assert page.safe_copy_banner.property("level") == "warning"
    assert page.safe_copy_banner.title_label.text() != "VERIFIED CLEAN"


def test_safe_copy_worker_failure_shows_unverified_state(
    window, qapp, jpeg_with_gps_and_date: Path, monkeypatch
) -> None:
    window.navigate("sharecheck")
    page = window.pages["sharecheck"]
    page.load_path(str(jpeg_with_gps_and_date))

    def exploding_safe_copy(*_args, **_kwargs):
        raise RuntimeError("unexpected verifier failure")

    monkeypatch.setattr(services, "prepare_share_safe_copy", exploding_safe_copy)
    page.start_safe_copy()
    wait_until_idle(window.controller)
    process_events(qapp)

    assert page.safe_copy_state_badge is not None
    assert page.safe_copy_state_badge.text() == "UNVERIFIED"
    assert page.safe_copy_banner is not None
    assert page.safe_copy_banner.title_label.text() == "UNVERIFIED"
    assert page.safe_copy_banner.property("level") == "error"
    assert page.safe_copy_path_value is None
    assert window.operation_bar.status_label.text() == "Safe copy failed"
