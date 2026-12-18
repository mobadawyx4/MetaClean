"""Verification outcome and stale-result tests."""

from __future__ import annotations

from pathlib import Path

from metaclean_gui import services
from modules.metadata_remover import MetadataRemover
from modules.metadata_verifier import (
    VerificationOutcome,
    VerificationState,
)
from modules.presets import PresetStore
from metaclean_gui.labels import (
    outcome_badge_level,
    outcome_headline,
    outcome_is_verified_clean,
)

from .helpers import process_events, wait_until_idle


def _verify(window, qapp, image: Path, *, profile: str | None = "maximum"):
    window.navigate("verification")
    page = window.pages["verification"]
    if profile:
        page.profile_combo.setCurrentIndex(page.profile_combo.findData(profile))
    page.load_file(str(image))
    page.start_verify()
    wait_until_idle(window.controller)
    process_events(qapp)
    return page


def test_verified_clean_is_shown_only_for_exact_backend_outcome(
    window, qapp, clean_jpeg: Path
) -> None:
    page = _verify(window, qapp, clean_jpeg, profile="maximum")
    assert page.banner.title_label.text() == "VERIFIED CLEAN"
    assert page._has_result is True


def test_unclean_image_never_shows_verified_clean(
    window, qapp, jpeg_with_gps_and_date: Path
) -> None:
    page = _verify(window, qapp, jpeg_with_gps_and_date, profile="maximum")
    assert page.banner.title_label.text() != "VERIFIED CLEAN"
    assert page.banner.title_label.text().startswith("NOT VERIFIED CLEAN")
    assert page._has_result is True


def test_outcome_helper_rejects_every_non_clean_outcome() -> None:
    assert outcome_is_verified_clean(VerificationOutcome.VERIFIED_CLEAN) is True
    assert outcome_is_verified_clean(VerificationOutcome.PARTIALLY_CLEANED) is False
    assert outcome_is_verified_clean(VerificationOutcome.SENSITIVE_DATA_REMAINS) is False
    assert outcome_is_verified_clean(VerificationOutcome.VERIFICATION_FAILED) is False


def test_non_clean_outcomes_never_use_the_green_clean_presentation() -> None:
    assert outcome_headline(VerificationOutcome.VERIFIED_CLEAN) == "VERIFIED CLEAN"
    assert outcome_badge_level(VerificationOutcome.VERIFIED_CLEAN) == "CLEAN"

    for outcome in (
        VerificationOutcome.PARTIALLY_CLEANED,
        VerificationOutcome.SENSITIVE_DATA_REMAINS,
        VerificationOutcome.VERIFICATION_FAILED,
    ):
        assert not outcome_is_verified_clean(outcome)
        assert outcome_headline(outcome).startswith("NOT VERIFIED CLEAN")
        assert outcome_badge_level(outcome) != "CLEAN"


def test_partially_cleaned_headline_names_the_state() -> None:
    assert (
        outcome_headline(VerificationOutcome.PARTIALLY_CLEANED)
        == "NOT VERIFIED CLEAN — partially cleaned"
    )


def _clean_gps_only(source: Path, destination: Path) -> None:
    removal = MetadataRemover().clean(
        input_path=source,
        output_path=destination,
        categories=["gps"],
        overwrite_output=True,
    )
    assert removal.success is True, removal.errors


def test_verify_image_uses_preset_categories(
    jpeg_with_gps_and_date: Path, tmp_path: Path, monkeypatch
) -> None:
    """A preset: profile must resolve to its categories during verification."""
    preset_path = tmp_path / "presets.json"
    monkeypatch.setenv("METACLEAN_PRESETS_PATH", str(preset_path))
    PresetStore(preset_path).load().create("GpsOnly", ["gps"])
    cleaned = tmp_path / "gps_only_cleaned.jpg"
    _clean_gps_only(jpeg_with_gps_and_date, cleaned)

    report = services.verify_image(
        str(cleaned),
        original_image_path=str(jpeg_with_gps_and_date),
        profile="preset:GpsOnly",
    )

    assert report.targeted_categories == ["gps"]
    assert report.outcome == VerificationOutcome.PARTIALLY_CLEANED
    assert report.verification_state == VerificationState.RESIDUAL_RISK


def test_prepare_report_uses_preset_categories(
    jpeg_with_gps_and_date: Path, tmp_path: Path, monkeypatch
) -> None:
    """Report verification must also resolve preset: profiles to categories."""
    preset_path = tmp_path / "presets.json"
    monkeypatch.setenv("METACLEAN_PRESETS_PATH", str(preset_path))
    PresetStore(preset_path).load().create("GpsOnly", ["gps"])
    cleaned = tmp_path / "gps_only_cleaned.jpg"
    _clean_gps_only(jpeg_with_gps_and_date, cleaned)

    bundle = services.prepare_report(
        str(jpeg_with_gps_and_date),
        scan_mode="standard",
        cleaned_path=str(cleaned),
        profile="preset:GpsOnly",
        report_format="json",
    )

    assert bundle.verification is not None
    assert bundle.verification.targeted_categories == ["gps"]
    assert bundle.verification.outcome == VerificationOutcome.PARTIALLY_CLEANED
    assert bundle.verification.verification_state == VerificationState.RESIDUAL_RISK


def test_verification_keeps_result_but_marks_stale_when_options_change(
    window, qapp, clean_jpeg: Path
) -> None:
    page = _verify(window, qapp, clean_jpeg, profile="maximum")
    assert page._has_result is True

    page.mode_combo.setCurrentIndex(1)
    process_events(qapp)

    # H7: option changes keep the previous verification but mark it stale.
    assert page._has_result is True
    assert page._result_stale is True
    assert page.stack.currentIndex() == 1
    assert page.banner.title_label.text() == "Results from previous settings"
    assert page.banner.action_button.isVisible() is True
