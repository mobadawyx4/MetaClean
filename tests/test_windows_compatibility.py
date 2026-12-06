"""Windows-relevant compatibility tests that also run on Linux.

These exercise behaviour that tends to differ across platforms — paths with
spaces and non-ASCII characters, case sensitivity, atomic replacement and
ExifTool invocation when the executable or files live under unusual paths — so
the same assertions run in the ``windows-latest`` CI job and locally.  They do
not fake ``os.name``; they check real filesystem behaviour on whatever platform
runs them.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from PIL import Image

import config
from modules.metadata_remover import MetadataRemover
from modules.metadata_scanner import MetadataScanner
from modules.report_generator import export_json_report


def _jpeg_with_metadata(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (48, 36), (12, 34, 56))
    exif = img.getexif()
    exif[0x013B] = "Compat Tester"
    exif[0x010F] = "CompatCam"
    img.save(path, format="JPEG", exif=exif, quality=90)
    return path


def test_scan_clean_and_report_with_spaces_and_non_ascii(tmp_path: Path) -> None:
    """Paths containing spaces and non-ASCII characters must work end to end."""
    awkward_dir = tmp_path / "Meta Clean Ünïcode" / "holiday photos"
    source = _jpeg_with_metadata(awkward_dir / "Sunset — café #1.jpg")
    output = awkward_dir / "Sunset — café #1_clean.jpg"
    report = awkward_dir / "Sunset — café #1_report.json"

    scan = MetadataScanner().scan(source)
    assert scan.validation.is_valid is True

    removal = MetadataRemover().clean(source, output, overwrite_output=True)
    assert removal.success is True, removal.errors
    assert source.exists() is True, "the original must be preserved"
    assert output.exists() is True

    export_json_report(report, scan)
    assert report.exists() is True


def test_exiftool_is_invoked_with_utf8_and_separator(tmp_path: Path) -> None:
    """ExifTool must receive ``-charset filename=UTF8`` and a ``--`` terminator."""
    from modules.exiftool_backend import ExifToolBackend

    backend = ExifToolBackend()
    assert backend.available is config.EXIFTOOL_AVAILABLE
    cmd = backend._build_command(["-json"], tmp_path / "a b.jpg")
    assert "-charset" in cmd and "filename=UTF8" in cmd
    # The path separator must be the final element, directly after ``--``.
    assert cmd[-2] == "--"
    assert cmd[-1] == str(tmp_path / "a b.jpg")


@pytest.mark.skipif(not config.EXIFTOOL_AVAILABLE, reason="ExifTool not installed")
def test_exiftool_reads_a_path_with_spaces_and_non_ascii(tmp_path: Path) -> None:
    source = _jpeg_with_metadata(tmp_path / "spaced dir Ü" / "photo one.jpg")
    result = MetadataScanner().scan(source)
    assert result.validation.is_valid is True
    assert result.privacy_report is not None


def test_atomic_replacement_does_not_leave_staging_files(tmp_path: Path) -> None:
    """A clean must not leave ``.metaclean-`` temp files behind (Windows handle leak)."""
    source = _jpeg_with_metadata(tmp_path / "input.jpg")
    output = tmp_path / "output.jpg"

    removal = MetadataRemover().clean(source, output, overwrite_output=True)
    assert removal.success is True, removal.errors
    assert output.exists() is True

    leftovers = [p.name for p in tmp_path.iterdir() if p.name.startswith(".metaclean-")]
    assert leftovers == [], f"staging files left behind: {leftovers}"


def test_case_sensitivity_matches_platform(tmp_path: Path) -> None:
    """Output collision handling must rely on the real filesystem, not case folding."""
    source = _jpeg_with_metadata(tmp_path / "Case.jpg")
    lower = tmp_path / "case.jpg"
    upper = tmp_path / "CASE.jpg"

    removal = MetadataRemover().clean(source, lower, overwrite_output=True)
    assert removal.success is True, removal.errors

    if os.name == "nt":
        # Windows is case-insensitive: the two names refer to the same file.
        assert lower.exists() and upper.exists()
    else:
        # POSIX is case-sensitive: they are distinct entries.
        assert lower.exists() and not upper.exists()


def test_temp_dir_is_used_through_platform_api() -> None:
    """Clipboard cache must resolve through Qt standard paths, not a hard-coded dir."""
    from metaclean_gui.util import _private_cache_base

    base = _private_cache_base()
    assert base.is_absolute()
    if os.name == "nt":
        assert "\\" in str(base) or str(base).startswith(str(Path.home()).split("\\")[0])
    else:
        assert str(base).startswith("/")
