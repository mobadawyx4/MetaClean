"""Automated unit and integration tests for metadata_scanner and privacy_analyzer.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from modules.metadata_scanner import MetadataScanner
from modules.privacy_analyzer import RiskLevel, RuleBasedPrivacyAnalyzer


def test_scan_jpeg_with_gps_and_date(jpeg_with_gps_and_date: Path) -> None:
    """Verifies GPS and date extraction and CRITICAL privacy risk assessment.

    GPS coordinates are treated as CRITICAL because they directly locate a
    person's home/workplace and are not revocable after disclosure.
    """
    scanner = MetadataScanner()
    res = scanner.scan(jpeg_with_gps_and_date)

    assert res.validation.is_valid is True
    assert res.categories["gps"].detected is True
    assert len(res.categories["gps"].tags) > 0

    assert res.privacy_report is not None
    assert res.privacy_report.overall_risk == RiskLevel.CRITICAL
    assert res.privacy_report.risk_score >= 70
    assert res.privacy_report.high_risk_count > 0

    # Ensure GPS explanation is included
    critical_items = [i for i in res.privacy_report.items if i.risk_level == RiskLevel.CRITICAL]
    assert any("geographic coordinates" in i.explanation.lower() for i in critical_items)


def test_scan_jpeg_with_device_and_author(jpeg_with_exif: Path) -> None:
    """Verifies camera device, author, and copyright metadata detection."""
    scanner = MetadataScanner()
    res = scanner.scan(jpeg_with_exif)

    assert res.validation.is_valid is True
    assert res.categories["device"].detected is True
    assert res.categories["author"].detected is True
    assert res.categories["copyright"].detected is True

    # Device & author should be classified as MEDIUM or HIGH
    assert res.privacy_report is not None
    assert res.privacy_report.overall_risk in (RiskLevel.HIGH, RiskLevel.MEDIUM)


def test_scan_clean_image_without_metadata(clean_jpeg: Path) -> None:
    """Verifies clean images contain no detected categories and produce low/informational risk."""
    scanner = MetadataScanner()
    res = scanner.scan(clean_jpeg)

    assert res.validation.is_valid is True
    assert res.categories["gps"].detected is False
    assert res.categories["author"].detected is False

    assert res.privacy_report is not None
    assert res.privacy_report.overall_risk in (RiskLevel.LOW, RiskLevel.INFORMATIONAL)
    assert res.privacy_report.high_risk_count == 0


def test_filesystem_metadata_separation(clean_jpeg: Path) -> None:
    """Verifies filesystem attributes (mtime, ctime) are isolated from embedded tags."""
    scanner = MetadataScanner()
    res = scanner.scan(clean_jpeg)

    assert "fs_modified" in res.filesystem_metadata
    assert "fs_created" in res.filesystem_metadata
    # Filesystem attributes must not be included in image embedded tags
    for tag in res.image_metadata.values():
        assert tag.is_filesystem is False


def test_scanner_pillow_fallback_when_exiftool_missing(jpeg_with_exif: Path) -> None:
    """Verifies graceful fallback to Pillow engine when ExifTool is not available."""
    # Initialize scanner with simulated missing ExifTool
    scanner = MetadataScanner(exiftool_path=None)
    scanner.exiftool_available = False

    res = scanner.scan(jpeg_with_exif)
    assert res.validation.is_valid is True
    assert res.scanner_backend == "pillow_fallback"
    assert len(res.limitations) > 0
    assert any("fallback" in lim.lower() for lim in res.limitations)
    # Pillow fallback should still extract EXIF device tags
    assert res.categories["device"].detected is True


def test_scan_corrupted_image(corrupted_image: Path) -> None:
    """Verifies scanner handles corrupted images safely without crashing."""
    scanner = MetadataScanner()
    res = scanner.scan(corrupted_image)
    assert res.validation.is_valid is False
    assert res.scanner_backend == "none"
    assert len(res.image_metadata) == 0


def test_privacy_analyzer_direct_rules() -> None:
    """Unit test for RuleBasedPrivacyAnalyzer tag classification."""
    analyzer = RuleBasedPrivacyAnalyzer()

    # Critical risk GPS (coordinates pinpoint a real-world location)
    item_gps = analyzer.evaluate_tag("GPSLatitude", "37.7749", group="GPS")
    assert item_gps.risk_level == RiskLevel.CRITICAL
    assert "37.7749" in item_gps.value_preview

    # High risk Serial Number (persistent hardware fingerprint)
    item_serial = analyzer.evaluate_tag("SerialNumber", "SN12345678", group="ExifIFD")
    assert item_serial.risk_level == RiskLevel.HIGH
    assert "****" in item_serial.value_preview

    # Low risk technical ISO
    item_iso = analyzer.evaluate_tag("ISO", 100, group="ExifIFD")
    assert item_iso.risk_level == RiskLevel.LOW

    # Informational
    item_dim = analyzer.evaluate_tag("ImageWidth", 1920, group="File")
    assert item_dim.risk_level == RiskLevel.INFORMATIONAL
def test_icc_profile_tags_are_informational():
    """ICC color-profile tags must not be misclassified as personal metadata."""
    from modules.metadata_scanner import MetadataScanner

    scanner = MetadataScanner()

    assert scanner._classify_tag("ICC_Profile", "ProfileDateTime")[0] == "informational"
    assert scanner._classify_tag("ICC_Profile", "DeviceModel")[0] == "informational"
    assert scanner._classify_tag("ICC_Profile", "ProfileCreator")[0] == "informational"
    assert scanner._classify_tag("ICC_Profile", "ProfileCopyright")[0] == "informational"
    assert scanner._classify_tag("ICC_Profile", "ProfileDescription")[0] == "informational"


def test_real_gps_and_author_tags_are_still_detected():
    """Actual GPS and author tags must retain their sensitive classifications."""
    from modules.metadata_scanner import MetadataScanner

    scanner = MetadataScanner()

    assert scanner._classify_tag("GPS", "GPSLatitude")[0] == "gps"
    assert scanner._classify_tag("IFD0", "Artist")[0] == "author"


# ---------------------------------------------------------------------------
# Issue 5: honest scan-summary wording when no privacy category is detected
# ---------------------------------------------------------------------------
def test_scan_summary_wording_incomplete_says_cannot_confirm(clean_jpeg: Path) -> None:
    from modules.metadata_scanner import metadata_summary_message

    scanner = MetadataScanner(exiftool_path=None)
    scanner.exiftool_available = False
    scan = scanner.scan(clean_jpeg)
    assert not scan.categories["gps"].detected
    message = metadata_summary_message(scan)
    assert message == (
        "Metadata inspection was incomplete with the available backend; "
        "this scan cannot confirm the file is free of embedded metadata."
    )
    assert "clean" not in message.lower()


def test_scan_summary_wording_complete_zero_tags_says_image_is_clean() -> None:
    from modules.metadata_scanner import (
        ScanResult,
        ValidationResult,
        metadata_summary_message,
    )

    scan = ScanResult(
        file_path=__import__("pathlib").Path("empty.jpg"),
        validation=ValidationResult(
            file_path=__import__("pathlib").Path("empty.jpg"),
            is_valid=True,
        ),
        scanner_backend="exiftool",
        backend_version="test",
        filesystem_metadata={},
        image_metadata={},
        categories={
            "gps": __import__("modules.metadata_scanner", fromlist=["CategorySummary"]).CategorySummary(
                name="gps", description="", detected=False
            )
        },
        inspection_complete=True,
    )
    assert metadata_summary_message(scan) == "No embedded metadata found. Image is clean."


def test_scan_summary_wording_informational_only_counts_tags(clean_jpeg: Path) -> None:
    scan = MetadataScanner().scan(clean_jpeg)
    from modules.metadata_scanner import metadata_summary_message

    assert not any(cat.detected for cat in scan.categories.values())
    message = metadata_summary_message(scan)
    assert message == (
        "No privacy metadata categories were detected; "
        f"{scan.total_embedded_tags} informational, structural or unclassified "
        "tag(s) were reported."
    )


def test_cli_scan_clean_image_does_not_overclaim_clean(clean_jpeg: Path) -> None:
    import re
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "main.py", "scan", str(clean_jpeg), "--no-color"],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
        timeout=90,
    )
    assert result.returncode == 0, result.stderr
    assert "No privacy metadata categories were detected;" in result.stdout
    assert re.search(
        r"No privacy metadata categories were detected; \d+ informational, "
        r"structural or unclassified tag\(s\) were reported\.",
        result.stdout,
    )
    assert "No embedded metadata found. Image is clean." not in result.stdout
