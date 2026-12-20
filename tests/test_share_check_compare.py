"""Phase 1 tests for the Share Check measurement kit (experiments/share-check).

These tests exercise the measurement-only diff engine.  They do not touch
production modules and never assert any platform-specific stripping behavior.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageCms, ImageDraw


_SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "experiments"
    / "share-check"
    / "compare.py"
)


def _load_compare_module():
    spec = importlib.util.spec_from_file_location("share_check_compare", _SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


compare = _load_compare_module()


def _require_exiftool() -> str:
    path = shutil.which("exiftool")
    if not path:
        pytest.skip("ExifTool is required for Share Check compare integration tests")
    return path


def _synthetic_image(size=(320, 240), quality=90, with_icc=False, label="SYNTHETIC"):
    img = Image.new("RGB", size, color=(24, 36, 52))
    draw = ImageDraw.Draw(img)
    draw.rectangle((10, 10, size[0] - 11, 70), fill=(220, 225, 235))
    draw.text((20, 24), label, fill=(10, 10, 10))
    kwargs = {"quality": quality, "subsampling": 0}
    if with_icc:
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        kwargs["icc_profile"] = profile
    return img, kwargs


def _write_master_jpeg(path: Path, *, quality=90, with_icc=True, with_thumbnail=True):
    exiftool = _require_exiftool()
    img, kwargs = _synthetic_image(quality=quality, with_icc=with_icc, label="SYNTHETIC TEST IMAGE")
    img.save(path, "JPEG", **kwargs)

    args = [
        "-Make=AcmeCam",
        "-Model=AcmeCam X100 Pro",
        "-Artist=Alice Example",
        "-Copyright=Copyright 2026 Alice Example",
        "-DateTimeOriginal=2026:01:02 03:04:05",
        "-IPTC:Caption-Abstract=Synthetic test image for MetaClean Share Check",
        "-IPTC:By-line=Alice Example",
        "-IPTC:ObjectName=SYNTHETIC-0001",
        "-XMP-dc:Subject=synthetic",
        "-XMP-dc:Creator=Alice Example",
        "-SerialNumber=SYNTHETIC-0001",
        "-GPSLatitude=0.0005",
        "-GPSLatitudeRef=N",
        "-GPSLongitude=0.0005",
        "-GPSLongitudeRef=E",
    ]
    if with_thumbnail:
        thumb = path.with_suffix(".thumb.jpg")
        img.resize((80, 60)).save(thumb, "JPEG", quality=80)
        args.append(f"-ThumbnailImage<={thumb.resolve()}")
    subprocess.run(
        [exiftool, "-overwrite_original", *args, str(path)],
        check=True,
        capture_output=True,
        text=True,
    )


def _write_modified_received_jpeg(path: Path, *, quality=60, size=(320, 240)):
    """A re-encoded copy with some master tags dropped/changed and one new tag."""
    exiftool = _require_exiftool()
    img, kwargs = _synthetic_image(
        size=size, quality=quality, with_icc=False, label="RECEIVED COPY"
    )
    img.save(path, "JPEG", **kwargs)
    args = [
        "-Make=AcmeCam",  # kept
        "-Model=DifferentCam",  # changed device tag
        "-Artist=Alice Example",  # identity kept
        "-Copyright=Copyright 2026 Alice Example",
        "-IPTC:By-line=Alice Example",
        "-XMP-dc:Creator=Alice Example",
        "-IPTC:Caption-Abstract=Different caption",  # descriptive changed
        "-IPTC:ObjectName=SYNTHETIC-0001",  # descriptive kept
        "-IPTC:City=Platform City",  # descriptive/platform-added marker (gps category)
        "-Software=Receiver Re-encoder",  # added software tag
    ]
    subprocess.run(
        [exiftool, "-overwrite_original", *args, str(path)],
        check=True,
        capture_output=True,
        text=True,
    )


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def test_presence_verdicts():
    assert compare.presence_verdict(True, False) == "REMOVED"
    assert compare.presence_verdict(False, True) == "ADDED"
    assert compare.presence_verdict(True, True) == "KEPT"
    assert compare.presence_verdict(True, True, changed=True) == "CHANGED"
    assert compare.presence_verdict(False, False) == "NOT PRESENT"


def test_tag_share_category_mapping():
    tag = compare.MetadataTag(name="GPSLatitude", value=1, group="GPS", category="gps")
    assert compare.tag_share_category(tag) == "gps"
    make = compare.MetadataTag(name="Make", value="AcmeCam", group="IFD0", category="device")
    assert compare.tag_share_category(make) == "device"
    artist = compare.MetadataTag(name="Artist", value="Alice", group="IFD0", category="author")
    assert compare.tag_share_category(artist) == "identity"
    serial = compare.MetadataTag(
        name="Identifier", value="SYNTHETIC-0001", group="XMP-dc", category="identifiers"
    )
    assert compare.tag_share_category(serial) == "identity"
    date = compare.MetadataTag(
        name="DateTimeOriginal", value="2026:01:02 03:04:05", group="ExifIFD", category="date"
    )
    assert compare.tag_share_category(date) == "timestamps"
    caption = compare.MetadataTag(
        name="Caption-Abstract", value="hello", group="IPTC", category="comments"
    )
    assert compare.tag_share_category(caption) == "descriptive"
    thumb = compare.MetadataTag(
        name="ThumbnailImage", value=b"x", group="IFD1", category="thumbnail"
    )
    assert compare.tag_share_category(thumb) == "thumbnail"
    software = compare.MetadataTag(
        name="Software", value="App", group="IFD0", category="software"
    )
    assert compare.tag_share_category(software) is None


def test_jpeg_quantization_fingerprint_detects_quality(tmp_path):
    exiftool_free = Image.new("RGB", (64, 64), color=(100, 120, 140))
    high = tmp_path / "high.jpg"
    low = tmp_path / "low.jpg"
    high_copy = tmp_path / "high_copy.jpg"
    png = tmp_path / "flat.png"
    exiftool_free.save(high, "JPEG", quality=95)
    exiftool_free.save(high_copy, "JPEG", quality=95)
    exiftool_free.save(low, "JPEG", quality=40)
    exiftool_free.save(png, "PNG")

    fp_high = compare.quantization_fingerprint(high)
    fp_high_copy = compare.quantization_fingerprint(high_copy)
    fp_low = compare.quantization_fingerprint(low)
    fp_png = compare.quantization_fingerprint(png)

    assert fp_high["applicable"] is True
    assert fp_high["fingerprint"]
    assert fp_high["fingerprint"] == fp_high_copy["fingerprint"]
    assert fp_high["fingerprint"] != fp_low["fingerprint"]
    assert fp_png["applicable"] is False


# ---------------------------------------------------------------------------
# Integration through the reused MetaClean scanner/comparison modules
# ---------------------------------------------------------------------------


def test_compare_byte_identical_copy_keeps_everything(tmp_path):
    master = tmp_path / "master.jpg"
    received = tmp_path / "received.jpg"
    _write_master_jpeg(master)
    shutil.copyfile(master, received)

    report = compare.compare_files(
        master,
        received,
        run={
            "run_id": "control-01",
            "platform": "local",
            "mode": "unchanged-control",
            "measured_on": "2026-12-20",
        },
    )

    assert report["byte_identical"] is True
    assert report["checks"]["sha256"]["verdict"] == "KEPT"
    assert report["checks"]["dimensions"]["verdict"] == "KEPT"
    assert report["checks"]["size_bytes"]["verdict"] == "KEPT"
    assert report["checks"]["format"]["verdict"] == "KEPT"
    assert report["checks"]["jpeg_quantization"]["verdict"] == "KEPT"

    tags = report["tags"]
    assert tags["counts"]["removed"] == 0
    assert tags["counts"]["added"] == 0
    assert tags["counts"]["changed"] == 0
    assert tags["counts"]["kept"] > 0
    assert tags["removed"] == []
    assert tags["added"] == []
    assert tags["changed"] == []

    categories = report["categories"]
    for name in ("gps", "identity", "device", "timestamps", "descriptive", "thumbnail", "icc"):
        assert name in categories
        assert categories[name]["verdict"] == "KEPT", name

    assert report["thumbnail"]["verdict"] == "KEPT"
    assert report["icc"]["verdict"] == "KEPT"
    assert report["risk"]["score_drop"] == 0
    assert report["risk"]["before"]["score"] == report["risk"]["after"]["score"]
    # Core comparison module was actually reused.
    assert "core_comparison" in report
    assert report["core_comparison"]["removed_count"] == 0


def test_compare_reencoded_copy_reports_kept_changed_removed_added(tmp_path):
    master = tmp_path / "master.jpg"
    received = tmp_path / "received.jpg"
    _write_master_jpeg(master)
    _write_modified_received_jpeg(received)

    report = compare.compare_files(
        master,
        received,
        run={"run_id": "probe-01", "platform": "test", "mode": "probe"},
    )

    assert report["byte_identical"] is False
    assert report["checks"]["sha256"]["verdict"] == "CHANGED"
    assert report["checks"]["dimensions"]["verdict"] == "KEPT"
    assert report["checks"]["size_bytes"]["verdict"] == "CHANGED"

    tags = report["tags"]
    # Exact names are checked loosely against ExifTool group prefixes.
    assert any(k.endswith(":Make") for k in tags["kept"])
    assert any(k.endswith(":Artist") for k in tags["kept"])
    assert any(
        c["tag"].endswith(":Model") and c["before"] == "AcmeCam X100 Pro"
        for c in tags["changed"]
    )
    assert any(
        c["tag"].endswith(":Caption-Abstract") for c in tags["changed"]
    )
    assert any(k.endswith(":GPSLatitude") for k in tags["removed"])
    assert any(k.endswith(":DateTimeOriginal") for k in tags["removed"])
    assert any(k.endswith(":ThumbnailImage") for k in tags["removed"])
    assert any(k.endswith(":Software") for k in tags["added"])
    assert tags["counts"]["removed"] > 0
    assert tags["counts"]["added"] > 0
    assert tags["counts"]["changed"] > 0
    assert tags["counts"]["kept"] > 0

    categories = report["categories"]
    assert categories["gps"]["verdict"] == "CHANGED"  # GPS removed + IPTC City added
    assert "removed" in categories["gps"] and categories["gps"]["removed"]
    assert categories["device"]["verdict"] == "CHANGED"
    assert categories["identity"]["verdict"] == "KEPT"
    assert categories["timestamps"]["verdict"] == "REMOVED"
    assert categories["descriptive"]["verdict"] == "CHANGED"
    assert categories["thumbnail"]["verdict"] == "REMOVED"
    assert categories["icc"]["verdict"] == "REMOVED"

    assert report["thumbnail"]["before_present"] is True
    assert report["thumbnail"]["after_present"] is False
    assert report["icc"]["before_present"] is True
    assert report["icc"]["after_present"] is False
    assert report["checks"]["jpeg_quantization"]["before"]["applicable"] is True
    assert report["checks"]["jpeg_quantization"]["after"]["applicable"] is True
    assert report["checks"]["jpeg_quantization"]["verdict"] == "CHANGED"

    assert report["risk"]["before"]["score"] >= report["risk"]["after"]["score"]
    assert report["risk"]["score_drop"] >= 0


def test_compare_detects_dimension_change(tmp_path):
    master = tmp_path / "master.jpg"
    received = tmp_path / "received.jpg"
    _write_master_jpeg(master)
    _write_modified_received_jpeg(received, size=(160, 120))

    report = compare.compare_files(master, received)
    dims = report["checks"]["dimensions"]
    assert dims["verdict"] == "CHANGED"
    assert dims["before"] == {"width": 320, "height": 240}
    assert dims["after"] == {"width": 160, "height": 120}


def test_compare_manifest_sha_mismatch_is_rejected(tmp_path):
    master = tmp_path / "master.jpg"
    received = tmp_path / "received.jpg"
    _write_master_jpeg(master)
    shutil.copyfile(master, received)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"sha256": "0" * 64}), encoding="utf-8")

    with pytest.raises(ValueError, match="manifest"):
        compare.compare_files(master, received, manifest_path=manifest)


def test_received_filename_pattern_is_recorded_without_behavior_claims(tmp_path):
    exiftool_free = Image.new("RGB", (32, 32), color=(10, 20, 30))
    path = tmp_path / "photo.jpg"
    exiftool_free.save(path, "JPEG")

    wa = compare.classify_filename_pattern("IMG-20261220-WA0001.jpg")
    tg = compare.classify_filename_pattern("photo_2026-12-20_03-04-05.jpg")
    other = compare.classify_filename_pattern("my-download.jpg")

    assert wa == "whatsapp-img-wa-pattern"
    assert tg == "telegram-photo-timestamp-pattern"
    assert other == "unknown"
    assert "not evidence" in compare.FILENAME_PATTERN_NOTE.lower()

    report = compare.compare_files(path, path, run={"original_received_filename": "IMG-20261220-WA0001.jpg"})
    assert report["received_filename"]["original"] == "IMG-20261220-WA0001.jpg"
    assert report["received_filename"]["pattern"] == "whatsapp-img-wa-pattern"
    assert report["received_filename"]["extension"] == ".jpg"
