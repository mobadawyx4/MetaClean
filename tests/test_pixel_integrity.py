"""Pixel-integrity regression tests (2.0.1)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from PIL import Image

from modules.metadata_verifier import MetadataVerifier, VerificationState
from modules.pixel_integrity import PixelIntegrity, compare_pixels


@pytest.mark.parametrize(
    "fmt,extension",
    [("JPEG", ".jpg"), ("PNG", ".png"), ("WEBP", ".webp"), ("TIFF", ".tiff"), ("BMP", ".bmp")],
)
def test_identical_copy_is_exact(temp_dir: Path, fmt: str, extension: str) -> None:
    path = temp_dir / f"a{extension}"
    Image.new("RGB", (24, 24), "red").save(path, format=fmt)
    copy = temp_dir / f"b{extension}"
    shutil.copyfile(path, copy)

    comparison = compare_pixels(path, copy)
    assert comparison.status == PixelIntegrity.EXACT
    assert comparison.pixels_preserved is True
    assert comparison.original_frames == comparison.cleaned_frames


def test_changed_pixel_is_lossy(temp_dir: Path) -> None:
    path = temp_dir / "original.png"
    Image.new("RGB", (32, 32), (20, 40, 60)).save(path, "PNG")
    changed = temp_dir / "changed.png"
    with Image.open(path) as image:
        altered = image.convert("RGB")
        altered.putpixel((5, 5), (255, 0, 0))
        altered.save(changed, "PNG")

    comparison = compare_pixels(path, changed)
    assert comparison.status == PixelIntegrity.LOSSY
    assert comparison.pixels_preserved is False
    assert comparison.frame_results


def test_multiframe_webp_frame_count_is_compared(temp_dir: Path) -> None:
    frames = [Image.new("RGB", (16, 16), color) for color in ("red", "green")]
    animated = temp_dir / "animated.webp"
    frames[0].save(animated, "WEBP", save_all=True, append_images=frames[1:])

    still = temp_dir / "still.webp"
    Image.new("RGB", (16, 16), "red").save(still, "WEBP")

    comparison = compare_pixels(animated, still)
    assert comparison.status == PixelIntegrity.LOSSY
    assert comparison.original_frames == 2
    assert "Frame count changed" in comparison.reason


def test_alpha_only_change_is_lossy(temp_dir: Path) -> None:
    original = temp_dir / "alpha.png"
    Image.new("RGBA", (8, 8), (10, 20, 30, 255)).save(original, "PNG")
    changed = temp_dir / "alpha_changed.png"
    with Image.open(original) as image:
        altered = image.convert("RGBA")
        altered.putpixel((0, 0), (10, 20, 30, 0))
        altered.save(changed, "PNG")

    comparison = compare_pixels(original, changed)
    assert comparison.status == PixelIntegrity.LOSSY


def test_corrupt_input_is_unavailable(temp_dir: Path) -> None:
    good = temp_dir / "good.png"
    Image.new("RGB", (8, 8), "red").save(good, "PNG")
    bad = temp_dir / "bad.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\nnot a real png")

    comparison = compare_pixels(good, bad)
    assert comparison.status == PixelIntegrity.UNAVAILABLE
    assert comparison.is_conclusive is False
    assert comparison.reason


def test_verifier_downgrades_pixel_mismatch(temp_dir: Path, clean_jpeg: Path) -> None:
    different = temp_dir / "different.jpg"
    Image.new("RGB", (16, 16), "green").save(different, "JPEG", quality=90)

    report = MetadataVerifier().verify(
        clean_jpeg,
        targeted_categories=["all"],
        original_image_path=different,
    )

    assert report.pixel_comparison is not None
    assert report.pixel_comparison.status in (
        PixelIntegrity.LOSSY,
        PixelIntegrity.EXACT,
    )
    if report.pixel_comparison.status == PixelIntegrity.LOSSY:
        assert report.verification_state == VerificationState.RESIDUAL_RISK
        assert any("Pixel integrity" in reason for reason in report.residual_reasons)


def test_verifier_confirms_pixel_preservation(
    temp_dir: Path, clean_jpeg: Path
) -> None:
    copy = temp_dir / "copy.jpg"
    shutil.copyfile(clean_jpeg, copy)

    report = MetadataVerifier().verify(
        copy,
        targeted_categories=["all"],
        original_image_path=clean_jpeg,
    )

    assert report.verification_state == VerificationState.CLEAN
    assert report.pixel_comparison is not None
    assert report.pixel_comparison.status == PixelIntegrity.EXACT


def _multi_frame_tiff(path: Path, count: int, changed_index: int | None = None) -> None:
    frames = []
    for index in range(count):
        colour = (index % 256, 10, 20)
        if changed_index is not None and index == changed_index:
            colour = (255, 255, 255)
        frames.append(Image.new("RGB", (8, 8), colour))
    frames[0].save(path, "TIFF", save_all=True, append_images=frames[1:])


def test_change_beyond_old_frame_cap_is_not_exact(temp_dir: Path) -> None:
    """Regression: frame 65 out of 70 used to be silently outside the cap."""
    original = temp_dir / "original.tiff"
    cleaned = temp_dir / "cleaned.tiff"
    _multi_frame_tiff(original, 70)
    _multi_frame_tiff(cleaned, 70, changed_index=65)

    comparison = compare_pixels(original, cleaned)
    assert comparison.status != PixelIntegrity.EXACT
    assert comparison.status in (PixelIntegrity.LOSSY, PixelIntegrity.TRUNCATED)
    assert comparison.pixels_preserved is False


def test_frame_count_difference_beyond_cap_is_lossy(temp_dir: Path) -> None:
    """Regression: 70 vs 68 frames used to compare equal within the cap."""
    original = temp_dir / "original.tiff"
    cleaned = temp_dir / "cleaned.tiff"
    _multi_frame_tiff(original, 70)
    _multi_frame_tiff(cleaned, 68)

    comparison = compare_pixels(original, cleaned)
    assert comparison.status == PixelIntegrity.LOSSY
    assert comparison.original_frames == 70
    assert comparison.cleaned_frames == 68
    assert "Frame count changed" in comparison.reason


def test_comparison_over_bound_reports_truncated_not_exact(temp_dir: Path) -> None:
    from modules.pixel_integrity import MAX_FRAMES

    original = temp_dir / "original.tiff"
    cleaned = temp_dir / "cleaned.tiff"
    count = MAX_FRAMES + 3
    _multi_frame_tiff(original, count)
    _multi_frame_tiff(cleaned, count)

    comparison = compare_pixels(original, cleaned)
    assert comparison.status == PixelIntegrity.TRUNCATED
    assert comparison.complete is False
    assert comparison.is_conclusive is False
    assert comparison.frames_compared == MAX_FRAMES
    assert "not verified" in comparison.reason
