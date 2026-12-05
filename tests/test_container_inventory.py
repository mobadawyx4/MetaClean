"""Regression tests for the read-only container inventory (2.0.1).

These tests are intentionally built from small synthetic files.  They verify
that the inventory is bounded, defensive, and honest about coverage rather than
that it agrees with a particular decoder.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest
from PIL import Image

from modules.container_inventory import (
    StructureClass,
    TrailingKind,
    inspect_container,
)

FORMATS = [
    ("JPEG", ".jpg"),
    ("PNG", ".png"),
    ("WEBP", ".webp"),
    ("TIFF", ".tiff"),
    ("BMP", ".bmp"),
]


def _image(path: Path, fmt: str, size: tuple[int, int] = (32, 32)) -> Path:
    Image.new("RGB", size, "red").save(path, format=fmt)
    return path


@pytest.mark.parametrize("fmt,extension", FORMATS)
def test_clean_container_is_fully_inspected(
    temp_dir: Path, fmt: str, extension: str
) -> None:
    path = _image(temp_dir / f"clean{extension}", fmt)
    inventory = inspect_container(path)

    assert inventory.detected_format == fmt
    assert inventory.inspected_completely is True
    assert inventory.errors == []
    assert inventory.suspicious_structures == []
    assert inventory.unknown_structures == []
    assert inventory.trailing_kind in (TrailingKind.NONE, TrailingKind.PADDING)
    assert inventory.has_residual_risk is False
    assert inventory.structures


@pytest.mark.parametrize("fmt,extension", FORMATS)
def test_appended_data_is_recorded_not_interpreted(
    temp_dir: Path, fmt: str, extension: str
) -> None:
    path = _image(temp_dir / f"base{extension}", fmt)
    appended = temp_dir / f"appended{extension}"
    appended.write_bytes(path.read_bytes() + b"\xde\xad\xbe\xef" * 8)

    inventory = inspect_container(appended)
    assert inventory.inspected_completely is True
    assert inventory.trailing_bytes == 32
    assert inventory.trailing_kind == TrailingKind.APPENDED
    assert inventory.trailing_preview_hex.startswith("deadbeef")
    assert inventory.has_residual_risk is True
    assert any("non-padding data follow" in reason for reason in inventory.describe_residual_risk())


def test_jpeg_padding_is_not_treated_as_residual_risk(
    temp_dir: Path, clean_jpeg: Path
) -> None:
    path = temp_dir / "padded.jpg"
    path.write_bytes(clean_jpeg.read_bytes() + b"\x00" * 24)

    inventory = inspect_container(path)
    assert inventory.trailing_bytes == 24
    assert inventory.trailing_kind == TrailingKind.PADDING
    assert inventory.has_residual_risk is False


def test_png_unidentified_trailing_data_after_padding_is_not_clean(temp_dir: Path) -> None:
    """Padding followed by hidden bytes must not be classified as padding."""
    path = _image(temp_dir / "base.jpg", "JPEG")
    hidden = path.read_bytes() + b"\x00" * 4096 + b"hidden-payload"
    appended = temp_dir / "hidden.jpg"
    appended.write_bytes(hidden)

    inventory = inspect_container(appended)
    assert inventory.trailing_kind == TrailingKind.APPENDED
    assert inventory.has_residual_risk is True


def test_very_long_padding_is_not_certified(temp_dir: Path) -> None:
    import config

    path = _image(temp_dir / "base.jpg", "JPEG")
    padded = temp_dir / "long_padding.jpg"
    padded.write_bytes(
        path.read_bytes() + b"\x00" * (config.STRUCTURE_PROBE_BYTES + 16)
    )

    inventory = inspect_container(padded)
    assert inventory.trailing_kind == TrailingKind.UNKNOWN
    assert inventory.has_residual_risk is True


def test_png_unknown_ancillary_chunk_is_recorded(temp_dir: Path) -> None:
    path = _image(temp_dir / "base.png", "PNG")
    data = path.read_bytes()
    iend = data.rfind(b"IEND") - 4  # length field of the IEND chunk
    assert iend > 0
    payload = b"unclassified payload"
    chunk_type = b"vpAg"  # lowercase first byte -> ancillary chunk
    body = struct.pack(">I", len(payload)) + chunk_type + payload
    chunk = body + struct.pack(">I", zlib.crc32(chunk_type + payload) & 0xFFFFFFFF)
    path.write_bytes(data[:iend] + chunk + data[iend:])

    inventory = inspect_container(path)
    assert any(s.type == "chunk_vpAg" for s in inventory.structures)
    assert len(inventory.unknown_structures) == 1
    assert inventory.unknown_structures[0].inspected is False
    assert inventory.inspected_completely is True
    assert inventory.has_residual_risk is True


def test_png_bad_crc_is_not_reported_as_fully_inspected(temp_dir: Path) -> None:
    path = _image(temp_dir / "crc.png", "PNG")
    data = bytearray(path.read_bytes())
    # Corrupt the first CRC byte after IHDR (IHDR: 8 sig + 4 len + 4 type + 13 data).
    data[8 + 4 + 4 + 13] ^= 0xFF
    path.write_bytes(bytes(data))

    inventory = inspect_container(path)
    assert inventory.inspected_completely is False
    assert inventory.errors
    assert any("invalid CRC" in error for error in inventory.errors)


def test_truncated_png_is_unverified(temp_dir: Path) -> None:
    path = _image(temp_dir / "trunc.png", "PNG")
    truncated = temp_dir / "truncated.png"
    truncated.write_bytes(path.read_bytes()[:-20])

    inventory = inspect_container(truncated)
    assert inventory.inspected_completely is False
    assert inventory.errors


def test_truncated_webp_is_unverified(temp_dir: Path) -> None:
    path = _image(temp_dir / "base.webp", "WEBP")
    truncated = temp_dir / "truncated.webp"
    truncated.write_bytes(path.read_bytes()[:20])

    inventory = inspect_container(truncated)
    assert inventory.inspected_completely is False
    assert inventory.errors


def test_bmp_size_mismatch_is_unverified(temp_dir: Path) -> None:
    path = _image(temp_dir / "base.bmp", "BMP")
    truncated = temp_dir / "truncated.bmp"
    truncated.write_bytes(path.read_bytes()[:20])

    inventory = inspect_container(truncated)
    assert inventory.inspected_completely is False
    assert any("truncated" in error for error in inventory.errors)


def test_tiff_multipage_page_count(temp_dir: Path) -> None:
    first = Image.new("RGB", (16, 16), "red")
    second = Image.new("RGB", (16, 16), "blue")
    path = temp_dir / "multipage.tiff"
    first.save(path, format="TIFF", save_all=True, append_images=[second])

    inventory = inspect_container(path)
    assert inventory.inspected_completely is True
    assert inventory.page_count == 2
    assert any(s.type == "IFD:IFD1" for s in inventory.structures)
    assert inventory.has_residual_risk is False


def test_tiff_unclassified_tag_is_marked_unknown(temp_dir: Path) -> None:
    """A private TIFF tag outside the baseline grammar must not be claimed clean."""
    path = _image(temp_dir / "tags.tiff", "TIFF")
    data = bytearray(path.read_bytes())
    # Append a second IFD with one unknown private tag (0xC7A1) and rewrite the
    # next-IFD pointer of IFD0 to point at it.  This is deliberately small.
    first_ifd = struct.unpack("<I", data[4:8])[0]
    count = struct.unpack("<H", data[first_ifd:first_ifd + 2])[0]
    next_pointer = first_ifd + 2 + count * 12
    new_ifd = len(data)
    entry = struct.pack("<HHI", 0xC7A1, 3, 1) + b"\x00\x00\x00\x00"
    data[next_pointer:next_pointer + 4] = struct.pack("<I", new_ifd)
    data.extend(struct.pack("<H", 1) + entry + struct.pack("<I", 0))
    path.write_bytes(bytes(data))

    inventory = inspect_container(path)
    assert any(s.type == "TIFF_tag_0xc7a1" for s in inventory.structures)
    assert inventory.unknown_structures
    assert inventory.has_residual_risk is True


def test_jpeg_thumbnail_data_region_is_privacy_related(temp_dir: Path) -> None:
    """An IFD1 thumbnail region is expected to be walked, not invented."""
    base = _image(temp_dir / "base.jpg", "JPEG")
    inventory = inspect_container(base)
    # A plain Pillow JPEG has no IFD1, so there must be no fabricated thumbnail.
    assert not any("Thumbnail" in s.detail for s in inventory.structures)
    assert all(isinstance(s.classification, StructureClass) for s in inventory.structures)


def test_jfxx_thumbnail_is_inventoried(temp_dir: Path) -> None:
    """A JFXX APP0 thumbnail must be recorded, not folded into the header."""
    base = _image(temp_dir / "base.jpg", "JPEG")
    data = base.read_bytes()
    thumbnail = b"\xff\xd8thumbnail-bytes\xff\xd9"
    payload = b"JFXX\x00" + b"\x10" + thumbnail
    segment = b"\xff\xe0" + struct.pack(">H", len(payload) + 2) + payload
    path = temp_dir / "jfxx.jpg"
    path.write_bytes(data[:2] + segment + data[2:])

    inventory = inspect_container(path)
    thumbnails = inventory.thumbnail_structures
    assert thumbnails, "JFXX thumbnail must appear in the inventory"
    assert any(s.type == "JFXX_thumbnail" for s in thumbnails)
    assert all(s.privacy_related for s in thumbnails)


def test_tiff_offset_array_truncation_is_reported(temp_dir: Path, monkeypatch) -> None:
    """A huge offset array must produce a coverage error, never silent truncation."""
    import modules.container_inventory as inventory_module

    monkeypatch.setattr(inventory_module, "_MAX_TIFF_ARRAY_ENTRIES", 2)

    header = b"II" + struct.pack("<H", 42) + struct.pack("<I", 8)
    # Two IFD entries: ImageWidth and StripOffsets with four LONG values.
    entry1 = struct.pack("<HHI", 0x0100, 3, 1) + struct.pack("<H", 8) + b"\x00\x00"
    entry2 = struct.pack("<HHI", 0x0111, 4, 4) + struct.pack("<I", 38)
    ifd = struct.pack("<H", 2) + entry1 + entry2 + struct.pack("<I", 0)
    offset_array = struct.pack("<IIII", 70, 80, 90, 100)
    payload = header + ifd + offset_array + b"\x00" * 60
    path = temp_dir / "limit.tiff"
    path.write_bytes(payload)

    inventory = inventory_module.inspect_container(path)
    assert inventory.inspected_completely is False
    assert any("only the first 2" in error for error in inventory.errors)
