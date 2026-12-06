"""Verification outcome and stale-result tests."""

from __future__ import annotations

from pathlib import Path

from modules.metadata_verifier import VerificationOutcome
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
