"""Tests for Share Check platform profiles and the measurement honesty guard."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from modules.share_check_profiles import (
    BUILTIN_PROFILES,
    MEASURED_STATUS,
    UNMEASURED_STATUS,
    PlatformProfile,
    audit_builtin_profiles,
    load_report_verdicts,
    parse_results_rows,
    profile_to_dict,
    resolve_profile,
    validate_profile_claims,
)


RESULTS_HEADER = """# MetaClean Share Check — Measured Results

## Measurements

| Run ID | Date | Platform | Mode / setting | App version | Quality toggle | Original received filename | Saved as | Status | Report | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
"""


def _results_with_row(
    *,
    run_id: str = "wa-photo-01",
    date: str = "2026-12-20",
    platform: str = "WhatsApp",
    mode: str = "photo",
    status: str = "VALID",
) -> str:
    row = (
        f"| {run_id} | {date} | {platform} | {mode} | 2.0.5 | off | photo.jpg | "
        f"{run_id}.jpg | {status} | reports/{run_id}.json | synthetic test row |\n"
    )
    return RESULTS_HEADER + row


def test_builtin_profiles_cover_every_protocol_platform_and_mode() -> None:
    keys = {profile.key for profile in BUILTIN_PROFILES}
    assert keys == {
        "whatsapp-photo",
        "whatsapp-hd",
        "whatsapp-document",
        "telegram-photo",
        "telegram-file",
        "facebook-post",
        "facebook-messenger",
    }
    for platform_key, mode_key in (
        ("whatsapp", "photo"),
        ("whatsapp", "hd"),
        ("whatsapp", "document"),
        ("whatsapp", "doc"),
        ("telegram", "photo"),
        ("telegram", "file"),
        ("facebook", "post"),
        ("facebook", "messenger"),
    ):
        assert resolve_profile(platform_key, mode_key) is not None
    assert resolve_profile("whatsapp", "unknown") is None
    assert resolve_profile("signal", "photo") is None


def test_shipped_profiles_claim_nothing_beyond_recorded_results() -> None:
    from modules.share_check_profiles import default_results_path

    results_text = default_results_path().read_text(encoding="utf-8")
    valid_rows = [
        row
        for row in parse_results_rows(results_text)
        if (row.get("status") or "").strip().upper() == "VALID"
    ]
    # The shipped RESULTS.md currently contains no measured runs.  If a future
    # commit records measured runs, the guard below still enforces honesty.
    if not valid_rows:
        for profile in BUILTIN_PROFILES:
            assert profile.status == UNMEASURED_STATUS
            assert profile.measured is False
            assert profile.measured_on is None
            assert profile.run_ids == ()
            assert profile.categories == {}
            assert profile.resize_notes == ""
            assert profile.recompression_notes == ""
            payload = profile_to_dict(profile)
            assert payload["status"] == "not measured yet"
            assert payload["measured"] is False

    # The built-in profiles always pass the honesty audit against the real
    # RESULTS.md and measured report files.
    assert audit_builtin_profiles() == []


def test_parser_reads_only_the_measurements_table() -> None:
    text = (
        RESULTS_HEADER
        + "| wa-photo-01 | 2026-12-20 | WhatsApp | photo | 2.0.5 | off | a.jpg | b.jpg | VALID | r.json | ok |\n"
        + "\n## Planned run checklist\n\n"
        + "| Run ID | Platform | Mode / setting | Status |\n| --- | --- | --- | --- |\n"
        + "| tg-photo-01 | Telegram | photo | VALID |\n"
    )
    rows = parse_results_rows(text)
    assert [row["run id"] for row in rows] == ["wa-photo-01"]
    assert rows[0]["status"] == "VALID"


def _measured_profile(**overrides) -> PlatformProfile:
    base = PlatformProfile(
        key="whatsapp-photo",
        platform_key="whatsapp",
        platform="WhatsApp",
        mode_key="photo",
        mode="Photo",
        status=MEASURED_STATUS,
        measured_on="2026-12-20",
        run_ids=("wa-photo-01",),
        categories={"gps": "stripped", "identity": "survived"},
        resize_notes="1600px long edge",
    )
    return replace(base, **overrides) if overrides else base


def test_measured_profile_is_accepted_only_with_matching_valid_row_and_report() -> None:
    results = _results_with_row()
    verdicts = {"wa-photo-01": {"gps": "REMOVED", "identity": "KEPT"}}
    profile = _measured_profile()

    assert validate_profile_claims([profile], results, verdicts) == []


def test_measured_profile_rejects_missing_or_non_valid_run() -> None:
    profile = _measured_profile()
    verdicts = {"wa-photo-01": {"gps": "REMOVED", "identity": "KEPT"}}

    assert validate_profile_claims([profile], RESULTS_HEADER, verdicts)
    assert validate_profile_claims(
        [profile], _results_with_row(status="INVALID"), verdicts
    )
    assert validate_profile_claims(
        [profile], _results_with_row(run_id="other-run"), verdicts
    )


def test_measured_profile_rejects_wrong_platform_mode_or_date() -> None:
    verdicts = {"wa-photo-01": {"gps": "REMOVED", "identity": "KEPT"}}

    wrong_platform = _measured_profile()
    assert validate_profile_claims(
        [wrong_platform], _results_with_row(platform="Telegram"), verdicts
    )
    wrong_mode = _measured_profile()
    assert validate_profile_claims(
        [wrong_mode], _results_with_row(mode="document"), verdicts
    )
    wrong_date = _measured_profile(measured_on="2026-12-21")
    assert validate_profile_claims([wrong_date], _results_with_row(), verdicts)


def test_measured_profile_rejects_claims_not_backed_by_report_verdicts() -> None:
    results = _results_with_row()
    verdicts = {"wa-photo-01": {"gps": "REMOVED", "identity": "REMOVED"}}
    profile = _measured_profile(
        categories={"gps": "stripped", "identity": "survived"}
    )
    violations = validate_profile_claims([profile], results, verdicts)
    assert any("identity" in item for item in violations)

    missing_report = validate_profile_claims(
        [profile], results, {"wa-photo-01": {"gps": "REMOVED"}}
    )
    assert any("identity" in item for item in missing_report)

    no_verdicts = validate_profile_claims([profile], results, {})
    assert any("no measured report verdicts" in item for item in no_verdicts)


def test_measured_profile_requires_date_run_and_category_observation() -> None:
    results = _results_with_row()
    verdicts = {"wa-photo-01": {"gps": "REMOVED", "identity": "KEPT"}}

    assert validate_profile_claims(
        [_measured_profile(measured_on=None)], results, verdicts
    )
    assert validate_profile_claims(
        [_measured_profile(run_ids=())], results, verdicts
    )
    assert validate_profile_claims(
        [_measured_profile(categories={})], results, verdicts
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"measured_on": "2026-12-20"},
        {"run_ids": ("wa-photo-01",)},
        {"categories": {"gps": "stripped"}},
        {"resize_notes": "resized"},
        {"recompression_notes": "recompressed"},
    ],
)
def test_unmeasured_profile_must_not_carry_any_claim(overrides) -> None:
    profile = _measured_profile(status=UNMEASURED_STATUS, **overrides)
    violations = validate_profile_claims([profile], RESULTS_HEADER, {})
    assert violations


def test_profile_status_must_be_known() -> None:
    bad = _measured_profile(status="guessed")
    violations = validate_profile_claims([bad], RESULTS_HEADER, {})
    assert any("invalid status" in item for item in violations)


def test_unknown_category_or_outcome_is_rejected() -> None:
    results = _results_with_row()
    verdicts = {"wa-photo-01": {"gps": "REMOVED"}}

    bad_category = _measured_profile(categories={"no_such_category": "stripped"})
    assert any(
        "unknown category" in item
        for item in validate_profile_claims([bad_category], results, verdicts)
    )

    bad_outcome = _measured_profile(categories={"gps": "vanished"})
    assert any(
        "invalid outcome" in item
        for item in validate_profile_claims([bad_outcome], results, verdicts)
    )


def test_report_loader_reads_valid_compare_json_and_ignores_invalid_rows(
    tmp_path,
) -> None:
    report = tmp_path / "fb-msg-01.json"
    report.write_text(
        json.dumps(
            {
                "categories": {
                    "gps": {"verdict": "REMOVED"},
                    "identity": {"verdict": "KEPT"},
                }
            }
        ),
        encoding="utf-8",
    )
    invalid_report = tmp_path / "fb-msg-invalid.json"
    invalid_report.write_text(
        json.dumps({"categories": {"gps": {"verdict": "KEPT"}}}),
        encoding="utf-8",
    )
    results = (
        RESULTS_HEADER
        + "| fb-msg-01 | 2026-12-20 | Facebook Messenger | messenger-photo | "
        "2.0.5 | n/a | photo.jpg | fb-msg-01.jpg | VALID | reports/fb-msg-01.json | ok |\n"
        + "| fb-msg-invalid | 2026-12-20 | Facebook Messenger | messenger-photo | "
        "2.0.5 | n/a | photo.jpg | fb-msg-invalid.jpg | INVALID | "
        "reports/fb-msg-invalid.json | screenshot |\n"
    )
    verdicts = load_report_verdicts(results, reports_dir=tmp_path)
    assert verdicts == {"fb-msg-01": {"gps": "REMOVED", "identity": "KEPT"}}

    profile = PlatformProfile(
        key="facebook-messenger",
        platform_key="facebook",
        platform="Facebook Messenger",
        mode_key="messenger",
        mode="Messenger photo",
        status=MEASURED_STATUS,
        measured_on="2026-12-20",
        run_ids=("fb-msg-01",),
        categories={"gps": "stripped", "identity": "survived"},
    )
    assert validate_profile_claims([profile], results, verdicts) == []
