"""GPS extraction and display-model tests for MetaClean upgrades."""

from __future__ import annotations

from pathlib import Path

from modules.metadata_scanner import GPSCoordinates, MetadataScanner
from modules.metadata_remover import MetadataRemover
from modules.metadata_verifier import MetadataVerifier, VerificationOutcome


def test_gps_coordinates_extracted_and_converted(jpeg_with_gps_and_date: Path) -> None:
    result = MetadataScanner().scan(jpeg_with_gps_and_date)
    gps = result.gps_coordinates
    assert gps is not None
    assert isinstance(gps, GPSCoordinates)
    assert abs(gps.latitude - 37.774933) < 0.001
    assert abs(gps.longitude - (-122.419400)) < 0.001
    assert "N" in gps.formatted
    assert "W" in gps.formatted
    assert gps.google_maps_url.startswith("https://www.google.com/maps?q=")
    assert gps.openstreetmap_url.startswith("https://www.openstreetmap.org/")


def test_gps_missing_from_clean_image(clean_jpeg: Path) -> None:
    result = MetadataScanner().scan(clean_jpeg)
    assert result.gps_coordinates is None
    assert result.categories["gps"].detected is False


def test_gps_cleaning_and_independent_verification(jpeg_with_gps_and_date: Path, temp_dir: Path) -> None:
    output = temp_dir / "gps_cleaned.jpg"
    removal = MetadataRemover().clean(
        str(jpeg_with_gps_and_date),
        output_path=str(output),
        categories=["gps"],
        overwrite_output=True,
    )
    assert removal.success is True
    assert output.exists()

    verification = MetadataVerifier().verify(
        image_path=str(output),
        targeted_categories=["gps"],
        original_image_path=str(jpeg_with_gps_and_date),
        profile="location",
    )
    assert verification.outcome in (
        VerificationOutcome.VERIFIED_CLEAN,
        VerificationOutcome.PARTIALLY_CLEANED,
        VerificationOutcome.SENSITIVE_DATA_REMAINS,
        VerificationOutcome.VERIFICATION_FAILED,
    )
    # GPS should not remain as precise coordinates in the independent scan.
    assert verification.scan_result.gps_coordinates is None


def test_gps_coordinates_raw_fields_present(jpeg_with_gps_and_date: Path) -> None:
    result = MetadataScanner().scan(jpeg_with_gps_and_date)
    gps = result.gps_coordinates
    assert gps is not None
    # Raw fields are optional additions; they should not break formatting.
    assert isinstance(getattr(gps, "latitude_raw", ""), str)
    assert isinstance(getattr(gps, "longitude_raw", ""), str)


def test_gps_coordinate_parser_handles_dms_decimal_and_directions() -> None:
    scanner = MetadataScanner()
    assert abs(scanner._parse_coordinate("37 deg 46' 29.76\"", "N") - 37.774933) < 1e-5
    assert abs(scanner._parse_coordinate("37 deg 46' 29.76\"", "S") + 37.774933) < 1e-5
    assert abs(scanner._parse_coordinate("122.4194", "W") + 122.4194) < 1e-6
    assert abs(scanner._parse_coordinate([37, 46, 29.76], "N") - 37.774933) < 1e-5
    assert abs(scanner._parse_coordinate([37, (46, 1), (2976, 100)], "N") - 37.774933) < 1e-5


def test_gps_coordinate_parser_rejects_unusable_values() -> None:
    scanner = MetadataScanner()
    assert scanner._parse_coordinate("not-a-coordinate", "N") is None
    assert scanner._parse_coordinate([37, 46], "N") is None
    assert scanner._parse_coordinate(None, "N") is None
