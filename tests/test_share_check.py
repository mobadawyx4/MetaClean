"""Tests for the local Share Check assessment and safe-copy workflow."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from modules.metadata_verifier import VerificationState
from modules.share_check import (
    MASKED_VALUE,
    SAFE_COPY_RESIDUAL_RISK,
    SAFE_COPY_UNVERIFIED,
    SAFE_COPY_VERIFIED_CLEAN,
    UNMEASURED_VERDICT,
    ShareCheckError,
    assessment_to_dict,
    assess_image,
    prepare_safe_copy,
    safe_copy_to_dict,
)
from modules.share_check_profiles import resolve_profile

MASTER = Path(__file__).resolve().parents[1] / "experiments" / "share-check" / "master.jpg"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _gps_image(path: Path) -> Path:
    from fractions import Fraction

    from PIL import Image

    image = Image.new("RGB", (64, 64), color=(50, 200, 100))
    exif = image.getexif()
    exif[0x8769] = {
        0x9003: "2026:06:15 14:30:00",
        0x9004: "2026:06:15 14:30:00",
    }
    exif[0x8825] = {
        0x0001: "N",
        0x0002: (Fraction(37), Fraction(46), Fraction(2976, 100)),
        0x0003: "W",
        0x0004: (Fraction(122), Fraction(25), Fraction(984, 100)),
        0x0006: Fraction(15, 1),
    }
    image.save(path, format="JPEG", exif=exif)
    return path


def test_unmeasured_assessment_uses_exact_honest_verdict(temp_dir: Path) -> None:
    assessment = assess_image(_gps_image(temp_dir / "photo.jpg"), "whatsapp", "photo")
    assert assessment.verdict == UNMEASURED_VERDICT
    assert assessment.verdict == (
        "Platform behavior not measured yet — do not rely on the platform to "
        "strip this; prepare a safe copy."
    )
    assert assessment.measured_profile is False
    assert assessment.receiver_exposures == []
    assert assessment.profile.status == "not measured yet"
    assert assessment.values_masked is True


def test_present_categories_are_masked_for_a_real_image() -> None:
    if not MASTER.exists():
        pytest.skip("Share Check synthetic master is not present")
    assessment = assess_image(MASTER, "telegram", "file")
    keys = [category.key for category in assessment.sensitive_categories]
    assert "gps" in keys
    assert "identity" in keys
    assert "device" in keys
    assert "timestamps" in keys
    assert "descriptive" in keys
    assert "thumbnail" in keys
    assert assessment.verdict == UNMEASURED_VERDICT
    assert assessment.receiver_exposures == []
    assert assessment.copy_rules == (
        "Platform stripping is never guaranteed.",
        "Metadata stripped by a platform cannot be recovered from the received "
        "copy; cleaning before sending is the protection.",
        "The privacy score is an additive heuristic, not a probability.",
    )
    for category in assessment.sensitive_categories:
        for finding in category.findings:
            assert finding.value_preview == MASKED_VALUE
    payload = assessment_to_dict(assessment)
    serialized = str(payload)
    assert "Alice Example" not in serialized
    assert "alice@example.com" not in serialized
    assert "SYNTHETIC-0001" not in serialized
    assert "AcmeCam" not in serialized
    for category in payload["sensitive_categories"]:
        for finding in category["findings"]:
            assert finding["value_preview"] == "[MASKED]"


def test_unknown_platform_or_mode_is_rejected() -> None:
    with pytest.raises(ShareCheckError):
        assess_image(MASTER, "whatsapp", "carrier-pigeon")
    with pytest.raises(ShareCheckError):
        assess_image(MASTER, "signal", "photo")


def test_measured_profile_predicts_only_recorded_categories() -> None:
    if not MASTER.exists():
        pytest.skip("Share Check synthetic master is not present")
    base = resolve_profile("whatsapp", "photo")
    assert base is not None
    measured = replace(
        base,
        status="measured",
        measured_on="2026-12-20",
        run_ids=("wa-photo-01",),
        categories={"gps": "stripped", "identity": "survived"},
    )
    import modules.share_check as share_check_module

    original = share_check_module.resolve_profile
    share_check_module.resolve_profile = lambda platform, mode: (
        measured if (platform, mode) == ("whatsapp", "photo") else original(platform, mode)
    )
    try:
        assessment = assess_image(MASTER, "whatsapp", "photo")
    finally:
        share_check_module.resolve_profile = original

    assert assessment.measured_profile is True
    assert "Measured on 2026-12-20 (run wa-photo-01)" in assessment.verdict
    assert "Platform stripping is never guaranteed" in assessment.verdict
    exposures = {item.category: item for item in assessment.receiver_exposures}
    assert exposures["gps"].behavior == "stripped"
    assert "stripped" in exposures["gps"].prediction
    assert exposures["identity"].behavior == "survived"
    assert "survive" in exposures["identity"].prediction
    assert exposures["device"].behavior == "unknown"
    assert "Not measured" in exposures["device"].prediction


def test_safe_copy_creates_separate_verified_file_and_keeps_original(
    temp_dir: Path,
) -> None:
    source = _gps_image(temp_dir / "gps_photo.jpg")
    original_hash = _sha256(source)
    output_dir = temp_dir / "safe"

    result = prepare_safe_copy(source, output_dir=output_dir)

    assert result.state == SAFE_COPY_VERIFIED_CLEAN
    assert result.success is True
    assert result.original_unchanged is True
    assert result.original_sha256 == original_hash == _sha256(source)
    assert result.output_created is True
    assert result.output_path is not None
    assert result.output_path != source
    assert result.output_path.parent == output_dir
    assert result.output_path.exists()
    assert result.profile == "maximum"
    assert result.verification_state == "CLEAN"
    assert result.remaining_sensitive == []

    payload = safe_copy_to_dict(result)
    assert payload["state"] == SAFE_COPY_VERIFIED_CLEAN
    assert payload["success"] is True
    assert payload["original_unchanged"] is True
    assert payload["values_masked"] is True


def test_safe_copy_uses_unique_names_without_overwriting(temp_dir: Path) -> None:
    source = _gps_image(temp_dir / "photo.jpg")
    first = prepare_safe_copy(source, output_dir=temp_dir / "out")
    second = prepare_safe_copy(source, output_dir=temp_dir / "out")
    assert first.output_path is not None and second.output_path is not None
    assert first.output_path != second.output_path
    assert first.output_path.name == "photo_safe_copy.jpg"
    assert second.output_path.name == "photo_safe_copy_2.jpg"


def test_safe_copy_missing_source_is_unverified(temp_dir: Path) -> None:
    missing = temp_dir / "missing.jpg"
    result = prepare_safe_copy(missing)
    assert result.state == SAFE_COPY_UNVERIFIED
    assert result.success is False
    assert result.output_path is None
    assert result.output_created is False


def test_safe_copy_verification_failure_is_report_unverified(
    temp_dir: Path, monkeypatch
) -> None:
    source = _gps_image(temp_dir / "photo.jpg")
    original_hash = _sha256(source)

    def broken_verify(*_args, **_kwargs):
        raise RuntimeError("verification backend unavailable")

    monkeypatch.setattr(
        "modules.share_check.MetadataVerifier.verify", broken_verify
    )
    result = prepare_safe_copy(source, output_dir=temp_dir)

    assert result.state == SAFE_COPY_UNVERIFIED
    assert result.success is False
    assert result.removal_success is True
    assert result.output_created is True
    assert result.original_unchanged is True
    assert _sha256(source) == original_hash
    assert "verification could not complete" in result.reason.lower()


def test_safe_copy_residual_risk_is_not_marked_clean(
    temp_dir: Path, monkeypatch
) -> None:
    source = _gps_image(temp_dir / "photo.jpg")
    residual = SimpleNamespace(
        verification_state=VerificationState.RESIDUAL_RISK,
        state_reason="Residual sensitive metadata remains",
        outcome_reason="Some sensitive metadata remains",
        summary_message="",
        residual_reasons=["A residual tag remains"],
        limitations=[],
        remaining_sensitive_tags=[],
    )
    monkeypatch.setattr(
        "modules.share_check.MetadataVerifier.verify",
        lambda *_args, **_kwargs: residual,
    )
    result = prepare_safe_copy(source, output_dir=temp_dir)

    assert result.state == SAFE_COPY_RESIDUAL_RISK
    assert result.success is False
    assert result.removal_success is True
    assert result.residual_reasons == ["A residual tag remains"]
    assert result.original_unchanged is True


def test_safe_copy_marks_unverified_if_original_changes_during_run(
    temp_dir: Path, monkeypatch
) -> None:
    source = _gps_image(temp_dir / "photo.jpg")
    state_holder = {}

    real_verify = __import__(
        "modules.metadata_verifier", fromlist=["MetadataVerifier"]
    ).MetadataVerifier.verify

    def verify_that_tampers(self, **kwargs):
        report = real_verify(self, **kwargs)
        state_holder["report"] = report
        # Simulate an unexpected external modification of the original.
        source.write_bytes(source.read_bytes() + b"\x00")
        return report

    monkeypatch.setattr(
        "modules.metadata_verifier.MetadataVerifier.verify",
        verify_that_tampers,
    )
    result = prepare_safe_copy(source, output_dir=temp_dir)

    assert result.state == SAFE_COPY_UNVERIFIED
    assert result.success is False
    assert result.original_unchanged is False
    assert "original image changed" in result.reason.lower()
