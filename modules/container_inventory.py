"""Read-only structural inventory for supported raster containers.

MetaClean's verification must never report a file as clcan merely because the
metadata parser returned no tags: a truncated container, an unknown chunk, or
data appended after the logical end of the image can all escape a tag-oriented
scan.  This module walks the physical container (JPEG, PNG, WebP, TIFF, BMP)
with strict bounds checks and records what it saw, what it could inspect, and
what it could not.

Design rules
------------
* Read-only.  The parser never opens a file for writing and never modifies it.
* Defensive.  Every declared length is validated against the real file size
  before it is used; a malformed length is recorded as an error, not trusted.
* Bounded.  Segment/chunk/IFD walks are capped by ``config.STRUCTURE_MAX_*``
  so a crafted file cannot force unbounded work or memory use.
* Honest.  ``inspected_completely`` is False whenever a structure could not be
  parsed within bounds.  Unknown structures are recorded and left
  ``inspected=False``; they are never labelled malicious on their own.

The inventory deliberately does not decode pixel data; Pillow and ExifTool own
semantic extraction.  It only maps the container so the verifier can reason
about coverage and residual risk.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import BinaryIO, Dict, List, Optional, Set, Tuple

import config
from modules.image_validator import check_magic_bytes


class StructureClass(str, Enum):
    """How a container structure relates to rendering and privacy."""

    ESSENTIAL = "essential"      # required to decode/render the image
    PRIVACY = "privacy"          # user/metadata content, normally removable
    TECHNICAL = "technical"      # neutral container/colour-management data
    UNKNOWN = "unknown"          # recognised only as a region; not inspected
    SUSPICIOUS = "suspicious"    # malformed/unknown-critical structure
    PADDING = "padding"          # permitted trailing padding


class TrailingKind(str, Enum):
    """Classification of data outside the format's declared/logical end."""

    NONE = "none"
    PADDING = "padding"
    UNKNOWN = "unknown"
    APPENDED = "appended"


@dataclass
class ContainerStructure:
    """One segment, chunk, IFD, or data region discovered by the walk."""

    type: str
    offset: int
    size: int
    classification: StructureClass = StructureClass.UNKNOWN
    inspected: bool = False
    essential: bool = False
    privacy_related: bool = False
    detail: str = ""
    crc_ok: Optional[bool] = None
    data_offset: Optional[int] = None

    @property
    def end(self) -> int:
        return self.offset + max(0, self.size)


@dataclass
class ContainerInventory:
    """Complete read-only map of a container file."""

    detected_format: Optional[str] = None
    file_size: int = 0
    structures: List[ContainerStructure] = field(default_factory=list)
    trailing_bytes: int = 0
    trailing_kind: TrailingKind = TrailingKind.NONE
    trailing_offset: Optional[int] = None
    trailing_preview_hex: str = ""
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    inspected_completely: bool = True
    declared_end: Optional[int] = None
    frame_count: int = 1
    page_count: int = 1
    parser: str = ""

    # ------------------------------------------------------------------
    def add(self, structure: ContainerStructure) -> None:
        self.structures.append(structure)

    def note_error(self, message: str) -> None:
        """Record a structural error; a structural error means coverage is partial."""
        self.errors.append(message)
        self.inspected_completely = False

    def note_warning(self, message: str) -> None:
        self.warnings.append(message)

    @property
    def privacy_structures(self) -> List[ContainerStructure]:
        return [s for s in self.structures if s.privacy_related]

    @property
    def unknown_structures(self) -> List[ContainerStructure]:
        return [s for s in self.structures if s.classification == StructureClass.UNKNOWN]

    @property
    def suspicious_structures(self) -> List[ContainerStructure]:
        return [s for s in self.structures if s.classification == StructureClass.SUSPICIOUS]

    @property
    def uninspected_structures(self) -> List[ContainerStructure]:
        return [s for s in self.structures if not s.inspected]

    @property
    def thumbnail_structures(self) -> List[ContainerStructure]:
        """Structures that reference or contain an embedded thumbnail/preview."""
        return [
            s for s in self.structures
            if s.privacy_related and "thumbnail" in s.detail.lower()
        ]

    def coverage(self) -> Dict[str, object]:
        """Per-frame/per-page coverage for multi-image containers.

        Structural coverage is all-or-nothing: the walk either reached the
        logical end of every frame/page or it did not.  This method never
        upgrades partial coverage to complete.
        """
        frames = max(1, int(self.frame_count))
        pages = max(1, int(self.page_count))
        complete = self.inspected_completely
        return {
            "frame_count": frames,
            "page_count": pages,
            "multi_frame": frames > 1,
            "multi_page": pages > 1,
            "frames_inspected": frames if complete else None,
            "pages_inspected": pages if complete else None,
            "complete": complete,
            "reason": "" if complete else "; ".join(self.errors[:3])
            or "container walk did not complete.",
        }

    @property
    def has_residual_risk(self) -> bool:
        """True when the container itself shows an unresolved privacy/structure issue."""
        if self.trailing_bytes and self.trailing_kind in (
            TrailingKind.APPENDED,
            TrailingKind.UNKNOWN,
        ):
            return True
        if self.suspicious_structures:
            return True
        if any(
            s.classification == StructureClass.UNKNOWN and not s.inspected
            for s in self.structures
        ):
            return True
        return False

    def describe_residual_risk(self) -> List[str]:
        """Human-readable reasons the container cannot be considered clean."""
        reasons: List[str] = []
        if self.errors:
            reasons.append(
                f"{len(self.errors)} structural parsing error(s) mean the container was not "
                "fully inspected."
            )
        appended = [
            s for s in self.suspicious_structures
            if s.classification == StructureClass.SUSPICIOUS
        ]
        if appended:
            reasons.append(
                f"{len(appended)} malformed or unknown-critical structure(s) were found."
            )
        unknown = self.unknown_structures
        if unknown:
            reasons.append(
                f"{len(unknown)} unrecognised container structure(s) could not be classified "
                "or inspected."
            )
        if self.trailing_kind in (TrailingKind.APPENDED, TrailingKind.UNKNOWN):
            reasons.append(
                f"{self.trailing_bytes} byte(s) of non-padding data follow the logical end of "
                f"the {self.detected_format or 'container'} "
                f"({self.trailing_kind.value} data)."
            )
        return reasons

    def describe_permitted_padding(self) -> List[str]:
        """Informational notes about padding that is allowed by the format.

        Permitted padding is not a residual risk: it is part of the container's
        legitimate layout and does not carry metadata.  It is reported
        separately so a CLEAN result is never presented as if padding were a
        problem.
        """
        if self.trailing_kind == TrailingKind.PADDING and self.trailing_bytes:
            return [
                f"{self.trailing_bytes} byte(s) of permitted padding follow the logical end "
                "of the container; this is normal for the format and is not metadata."
            ]
        return []


# ----------------------------------------------------------------------
# Shared helpers
# ----------------------------------------------------------------------
def _read_at(handle: BinaryIO, offset: int, size: int) -> bytes:
    """Reads at most ``size`` bytes at ``offset``; never raises for short reads."""
    if size <= 0:
        return b""
    handle.seek(offset)
    return handle.read(size)


def _is_padding(data: bytes) -> bool:
    return bool(data) and all(byte in config.STRUCTURE_PADDING_BYTES for byte in data)


def _classify_trailing(handle: BinaryIO, offset: int, file_size: int) -> Tuple[TrailingKind, str]:
    """Scans a trailing region and classifies it as padding or opaque data.

    The whole region is inspected up to ``STRUCTURE_PROBE_BYTES``.  A tail
    longer than that is never called padding on the strength of a sample alone:
    it becomes ``UNKNOWN`` so the verifier cannot certify it.
    """
    length = max(0, file_size - offset)
    if length == 0:
        return TrailingKind.NONE, ""
    scan_limit = min(length, config.STRUCTURE_PROBE_BYTES)
    first = _read_at(handle, offset, min(length, 64))
    cursor = 0
    while cursor < scan_limit:
        take = min(scan_limit - cursor, 1 << 16)
        chunk = _read_at(handle, offset + cursor, take)
        if not chunk:
            break
        if not _is_padding(chunk):
            return TrailingKind.APPENDED, first[:16].hex()
        cursor += len(chunk)
    if length > scan_limit:
        # Only the first ``scan_limit`` bytes were checked; do not certify the
        # rest as padding.
        return TrailingKind.UNKNOWN, first[:16].hex()
    return TrailingKind.PADDING, first[:16].hex()


def _record_trailing(
    inventory: ContainerInventory,
    handle: BinaryIO,
    end_offset: int,
    file_size: int,
) -> None:
    if end_offset >= file_size:
        inventory.trailing_bytes = 0
        return
    kind, preview = _classify_trailing(handle, end_offset, file_size)
    inventory.trailing_bytes = file_size - end_offset
    inventory.trailing_kind = kind
    inventory.trailing_offset = end_offset
    inventory.trailing_preview_hex = preview
    inventory.add(
        ContainerStructure(
            type="trailing_data",
            offset=end_offset,
            size=file_size - end_offset,
            classification=(
                StructureClass.PADDING if kind == TrailingKind.PADDING
                else StructureClass.UNKNOWN
            ),
            inspected=(kind == TrailingKind.PADDING),
            detail=(
                "Permitted padding after the logical end of the container."
                if kind == TrailingKind.PADDING
                else "Data outside the declared/logical end of the container; it is not "
                     "part of the image and was not interpreted."
            ),
        )
    )
    if kind != TrailingKind.PADDING:
        inventory.note_warning(
            f"{inventory.trailing_bytes} byte(s) of appended/unknown data follow the "
            f"logical end of the {inventory.detected_format} container."
        )


# ----------------------------------------------------------------------
# JPEG
# ----------------------------------------------------------------------
_JPEG_STANDALONE = set(range(0xD0, 0xD8)) | {0x01}

_JPEG_ESSENTIAL = {
    0xD8: "SOI (start of image)",
    0xC0: "SOF0 (baseline frame header)",
    0xC1: "SOF1 (extended sequential frame header)",
    0xC2: "SOF2 (progressive frame header)",
    0xC3: "SOF3 (lossless frame header)",
    0xC5: "SOF5 (differential frame header)",
    0xC6: "SOF6 (differential frame header)",
    0xC7: "SOF7 (differential frame header)",
    0xC9: "SOF9 (arithmetic frame header)",
    0xCA: "SOF10 (arithmetic progressive frame header)",
    0xCB: "SOF11 (arithmetic lossless frame header)",
    0xCD: "SOF13 (arithmetic differential frame header)",
    0xCE: "SOF14 (arithmetic differential frame header)",
    0xCF: "SOF15 (arithmetic differential frame header)",
    0xC4: "DHT (Huffman table)",
    0xCC: "DAC (arithmetic conditioning)",
    0xDA: "SOS (start of scan)",
    0xDB: "DQT (quantisation table)",
    0xDC: "DNL (number of lines)",
    0xDD: "DRI (restart interval)",
    0xDE: "DHP (hierarchical progression)",
    0xDF: "EXP (expand reference components)",
    0xFE: "COM (comment)",
}

_JPEG_PRIVACY_APP = {
    0xE1: "APP1 (EXIF/XMP metadata)",
    0xED: "APP13 (IPTC/Photoshop metadata)",
    0xEE: "APP14 (Adobe colour transform)",
}


def _jpeg_app_classification(marker: int, payload: bytes) -> Tuple[StructureClass, str, bool, bool]:
    if marker == 0xE0:
        name = "APP0 (JFIF/JFXX)"
        if payload.startswith(b"JFIF") or payload.startswith(b"JFXX"):
            return StructureClass.ESSENTIAL, name, True, False
        return StructureClass.UNKNOWN, "APP0 (unknown application segment)", False, False
    if marker == 0xE1:
        if payload.startswith(b"Exif\x00\x00"):
            return StructureClass.PRIVACY, "APP1 (EXIF metadata)", False, True
        if payload.startswith(b"http://ns.adobe.com/xap/1.0/"):
            return StructureClass.PRIVACY, "APP1 (XMP metadata)", False, True
        if payload.startswith(b"http://ns.adobe.com/xmp/extension/"):
            return StructureClass.PRIVACY, "APP1 (extended XMP metadata)", False, True
        return StructureClass.UNKNOWN, "APP1 (unrecognised application segment)", False, False
    if marker == 0xE2:
        if payload.startswith(b"ICC_PROFILE"):
            return StructureClass.ESSENTIAL, "APP2 (ICC colour profile)", True, False
        return StructureClass.UNKNOWN, "APP2 (unknown application segment)", False, False
    if marker == 0xED:
        if payload.startswith(b"Photoshop") or payload.startswith(b"Adobe_Photoshop"):
            return StructureClass.PRIVACY, "APP13 (Photoshop/IPTC metadata)", False, True
        return StructureClass.UNKNOWN, "APP13 (unknown application segment)", False, False
    if marker == 0xEE:
        return StructureClass.TECHNICAL, "APP14 (Adobe colour transform)", True, False
    if marker == 0xFE:
        return StructureClass.PRIVACY, "COM (free-text comment)", False, True
    if marker in _JPEG_ESSENTIAL:
        return StructureClass.ESSENTIAL, _JPEG_ESSENTIAL[marker], True, False
    if 0xE0 <= marker <= 0xEF:
        return StructureClass.UNKNOWN, f"APP{marker - 0xE0} (unknown application segment)", False, False
    return StructureClass.UNKNOWN, f"JPEG marker 0xFF{marker:02X}", False, False


def _inspect_jpeg(handle: BinaryIO, file_size: int, inventory: ContainerInventory) -> None:
    inventory.parser = "jpeg"
    if _read_at(handle, 0, 2) != b"\xff\xd8":
        inventory.note_error("JPEG SOI marker is missing.")
        return
    inventory.add(ContainerStructure(
        type="SOI", offset=0, size=2, classification=StructureClass.ESSENTIAL,
        inspected=True, essential=True, detail="Start of image.",
    ))

    offset = 2
    segments = 0
    saw_eoi = False
    saw_sos = False
    while offset < file_size:
        if segments >= config.STRUCTURE_MAX_SEGMENTS:
            inventory.note_error("JPEG segment limit reached; inspection stopped.")
            return
        segments += 1

        if _read_at(handle, offset, 1) != b"\xff":
            # Entropy-coded data is skipped by _skip_jpeg_scan until the next
            # marker, so reaching this branch means the file is malformed.
            inventory.note_error(
                f"Expected a JPEG marker at offset {offset}; the segment chain is malformed."
            )
            return

        marker_offset = offset
        offset += 1
        marker_byte = _read_at(handle, offset, 1)
        while marker_byte == b"\xff":
            offset += 1
            marker_byte = _read_at(handle, offset, 1)
        if not marker_byte:
            inventory.note_error("JPEG file ended while reading a marker.")
            return
        marker = marker_byte[0]
        offset += 1

        if marker == 0xD9:
            inventory.add(ContainerStructure(
                type="EOI", offset=marker_offset, size=offset - marker_offset,
                classification=StructureClass.ESSENTIAL, inspected=True, essential=True,
                detail="End of image.",
            ))
            saw_eoi = True
            break
        if marker in _JPEG_STANDALONE:
            inventory.add(ContainerStructure(
                type=f"marker_0xFF{marker:02X}", offset=marker_offset,
                size=offset - marker_offset, classification=StructureClass.TECHNICAL,
                inspected=True, detail="Standalone JPEG marker.",
            ))
            continue

        if offset + 2 > file_size:
            inventory.note_error(
                f"JPEG segment at offset {marker_offset} is truncated before its length field."
            )
            return
        (length,) = struct.unpack(">H", _read_at(handle, offset, 2))
        if length < 2:
            inventory.note_error(
                f"JPEG segment at offset {marker_offset} declares an invalid length ({length})."
            )
            return
        segment_end = offset + length
        if segment_end > file_size:
            inventory.note_error(
                f"JPEG segment at offset {marker_offset} declares {length} bytes but the "
                "file ends first."
            )
            return

        payload = _read_at(handle, offset + 2, max(0, length - 2))
        structure_class, detail, essential, privacy = _jpeg_app_classification(marker, payload)
        inventory.add(ContainerStructure(
            type=f"marker_0xFF{marker:02X}", offset=marker_offset,
            size=segment_end - marker_offset, classification=structure_class,
            inspected=structure_class != StructureClass.UNKNOWN,
            essential=essential, privacy_related=privacy, detail=detail,
            data_offset=offset + 2,
        ))
        if marker == 0xE0 and payload.startswith(b"JFXX") and len(payload) >= 6:
            # JFXX carries an embedded thumbnail after a 5-byte identifier and
            # a one-byte extension code.  It is privacy-relevant preview data,
            # not part of the JFIF header, so record it explicitly instead of
            # treating the whole APP0 segment as purely essential.
            extension_code = payload[5]
            thumbnail_size = max(0, len(payload) - 6)
            inventory.add(ContainerStructure(
                type="JFXX_thumbnail",
                offset=offset + 2,
                size=thumbnail_size,
                classification=StructureClass.PRIVACY,
                inspected=True,
                essential=False,
                privacy_related=True,
                detail=(
                    f"JFXX embedded thumbnail preview (extension 0x{extension_code:02X}, "
                    f"{thumbnail_size} byte(s))."
                ),
                data_offset=offset + 8,
            ))
        offset = segment_end

        if marker == 0xDA:
            saw_sos = True
            offset = _skip_jpeg_scan(handle, offset, file_size, inventory)
            if offset is None:
                return

    if not saw_eoi:
        inventory.note_error("JPEG end-of-image (EOI) marker was not found.")
        return
    if not saw_sos:
        inventory.note_warning("JPEG contains no start-of-scan segment.")
    _record_trailing(inventory, handle, offset, file_size)


def _skip_jpeg_scan(
    handle: BinaryIO, offset: int, file_size: int, inventory: ContainerInventory
) -> Optional[int]:
    """Advances past JPEG entropy-coded data to the next real marker."""
    while offset < file_size:
        chunk = _read_at(handle, offset, 2)
        if len(chunk) < 2:
            inventory.note_error("JPEG ended inside entropy-coded scan data.")
            return None
        if chunk[0] != 0xFF:
            offset += 1
            continue
        following = chunk[1]
        if following == 0x00 or 0xD0 <= following <= 0xD7 or following == 0xFF:
            # Stuffed byte, restart marker, or fill byte.
            offset += 2 if following != 0xFF else 1
            continue
        return offset
    inventory.note_error("JPEG ended before a marker followed the scan data.")
    return None


# ----------------------------------------------------------------------
# PNG
# ----------------------------------------------------------------------
_PNG_ESSENTIAL = {
    b"IHDR": ("Image header", True),
    b"PLTE": ("Palette", True),
    b"IDAT": ("Image data", True),
    b"IEND": ("Image end", True),
    b"iCCP": ("Embedded ICC colour profile", True),
    b"gAMA": ("Gamma", True),
    b"cHRM": ("Chromaticity", True),
    b"sRGB": ("sRGB rendering intent", True),
    b"cICP": ("Coding-independent code points", True),
    b"mDCv": ("Mastering display colour volume", True),
    b"cLLi": ("Content light level", True),
    b"sBIT": ("Significant bits", True),
    b"bKGD": ("Background colour", True),
    b"tRNS": ("Transparency", True),
    b"pHYs": ("Physical pixel dimensions", False),
    b"tIME": ("Last-modification time", False),
}
_PNG_PRIVACY = {
    b"eXIf": "Embedded EXIF metadata",
    b"tEXt": "Uncompressed text metadata",
    b"zTXt": "Compressed text metadata",
    b"iTXt": "International text metadata",
    b"dSIG": "Digital signature",
}
_PNG_KNOWN_ANCILLARY = set(_PNG_ESSENTIAL) | set(_PNG_PRIVACY) | {
    b"sPLT", b"hIST", b"oFFs", b"sCAL", b"gIFg", b"gIFx", b"gIFt",
    b"fRAc", b"pCAL", b"sTER", b"acTL", b"fcTL", b"fdAT",
}


def _png_chunk_name(raw: bytes) -> str:
    try:
        return raw.decode("ascii")
    except UnicodeDecodeError:
        return raw.hex()


def _inspect_png(handle: BinaryIO, file_size: int, inventory: ContainerInventory) -> None:
    inventory.parser = "png"
    if _read_at(handle, 0, 8) != b"\x89PNG\r\n\x1a\n":
        inventory.note_error("PNG signature is missing.")
        return
    inventory.add(ContainerStructure(
        type="signature", offset=0, size=8, classification=StructureClass.ESSENTIAL,
        inspected=True, essential=True, detail="PNG file signature.",
    ))

    offset = 8
    chunks = 0
    saw_ihdr = False
    saw_iend = False
    while offset < file_size:
        if chunks >= config.STRUCTURE_MAX_CHUNKS:
            inventory.note_error("PNG chunk limit reached; inspection stopped.")
            return
        chunks += 1
        if offset + 8 > file_size:
            inventory.note_error(
                f"PNG chunk header at offset {offset} is truncated."
            )
            return
        (length,) = struct.unpack(">I", _read_at(handle, offset, 4))
        chunk_type = _read_at(handle, offset + 4, 4)
        if length > config.MAX_FILE_SIZE_BYTES:
            inventory.note_error(
                f"PNG chunk {_png_chunk_name(chunk_type)} declares an implausible "
                f"length ({length})."
            )
            return
        data_offset = offset + 8
        chunk_end = data_offset + length + 4
        if chunk_end > file_size:
            inventory.note_error(
                f"PNG chunk {_png_chunk_name(chunk_type)} declares {length} data bytes "
                "but the file ends first."
            )
            return

        crc_expected = struct.unpack(">I", _read_at(handle, data_offset + length, 4))[0]
        crc = 0
        cursor = 0
        crc = zlib.crc32(chunk_type)
        remaining = length
        while remaining > 0:
            take = min(remaining, 1 << 20)
            crc = zlib.crc32(_read_at(handle, data_offset + cursor, take), crc)
            cursor += take
            remaining -= take
        crc_ok = (crc & 0xFFFFFFFF) == crc_expected

        name = _png_chunk_name(chunk_type)
        essential = False
        privacy = False
        if chunk_type in _PNG_ESSENTIAL:
            detail, essential = _PNG_ESSENTIAL[chunk_type]
            structure_class = StructureClass.ESSENTIAL if essential else StructureClass.TECHNICAL
        elif chunk_type in _PNG_PRIVACY:
            detail = _PNG_PRIVACY[chunk_type]
            structure_class = StructureClass.PRIVACY
            privacy = True
        elif chunk_type in _PNG_KNOWN_ANCILLARY:
            detail = "Known ancillary PNG chunk."
            structure_class = StructureClass.TECHNICAL
        else:
            crc_critical = bool(chunk_type[:1].isupper()) if chunk_type else True
            detail = (
                "Unknown critical PNG chunk." if crc_critical
                else "Unknown ancillary PNG chunk."
            )
            structure_class = (
                StructureClass.SUSPICIOUS if crc_critical else StructureClass.UNKNOWN
            )

        inspected = structure_class != StructureClass.UNKNOWN
        if not crc_ok:
            inventory.note_error(
                f"PNG chunk {name} at offset {offset} has an invalid CRC "
                f"(stored={crc_expected:08x}, computed={crc & 0xFFFFFFFF:08x})."
            )
            inspected = False
            if structure_class != StructureClass.SUSPICIOUS:
                structure_class = StructureClass.SUSPICIOUS

        inventory.add(ContainerStructure(
            type=f"chunk_{name}", offset=offset, size=chunk_end - offset,
            classification=structure_class, inspected=inspected,
            essential=essential, privacy_related=privacy, detail=detail,
            crc_ok=crc_ok, data_offset=data_offset,
        ))

        if chunk_type == b"IHDR":
            saw_ihdr = True
        if chunk_type == b"acTL":
            # APNG animation control: frame count follows the two chunk lengths.
            if length >= 4:
                frames = struct.unpack(">I", _read_at(handle, data_offset, 4))[0]
                inventory.frame_count = max(1, int(frames))
        offset = chunk_end
        if chunk_type == b"IEND":
            saw_iend = True
            break

    if not saw_ihdr:
        inventory.note_error("PNG IHDR chunk was not found.")
    if not saw_iend:
        inventory.note_error("PNG IEND chunk was not found.")
        return
    _record_trailing(inventory, handle, offset, file_size)


# ----------------------------------------------------------------------
# WebP / RIFF
# ----------------------------------------------------------------------
_WEBP_ESSENTIAL = {
    b"VP8 ": "VP8 lossy image data",
    b"VP8L": "VP8L lossless image data",
    b"VP8X": "Extended WebP header",
    b"ALPH": "Alpha channel data",
    b"ANIM": "Animation parameters",
    b"ANMF": "Animation frame",
    b"ICCP": "Embedded ICC colour profile",
}
_WEBP_PRIVACY = {
    b"EXIF": "Embedded EXIF metadata",
    b"XMP ": "Embedded XMP metadata",
}


def _inspect_webp(handle: BinaryIO, file_size: int, inventory: ContainerInventory) -> None:
    inventory.parser = "webp"
    header = _read_at(handle, 0, 12)
    if len(header) < 12 or header[:4] != b"RIFF" or header[8:12] != b"WEBP":
        inventory.note_error("WebP RIFF/WEBP header is missing or truncated.")
        return
    declared = struct.unpack("<I", header[4:8])[0] + 8
    inventory.declared_end = declared
    inventory.add(ContainerStructure(
        type="RIFF_header", offset=0, size=12, classification=StructureClass.ESSENTIAL,
        inspected=True, essential=True,
        detail=f"RIFF header declares {declared} bytes.",
    ))
    if declared < 12:
        inventory.note_error(f"WebP RIFF size {declared} is smaller than the header.")
        return

    limit = min(declared, file_size)
    offset = 12
    chunks = 0
    while offset < limit:
        if chunks >= config.STRUCTURE_MAX_CHUNKS:
            inventory.note_error("WebP chunk limit reached; inspection stopped.")
            return
        chunks += 1
        if offset + 8 > limit:
            inventory.note_error(f"WebP chunk header at offset {offset} is truncated.")
            break
        fourcc = _read_at(handle, offset, 4)
        (length,) = struct.unpack("<I", _read_at(handle, offset + 4, 4))
        padded = length + (length & 1)
        chunk_end = offset + 8 + padded
        if offset + 8 + length > limit or chunk_end > declared:
            inventory.note_error(
                f"WebP chunk {fourcc!r} at offset {offset} declares {length} bytes, "
                "which exceeds the RIFF boundary."
            )
            break

        if fourcc == b"ANMF" and length >= 16:
            inventory.frame_count += 1
        if fourcc in _WEBP_ESSENTIAL:
            detail = _WEBP_ESSENTIAL[fourcc]
            structure_class = StructureClass.ESSENTIAL
            essential = True
            privacy = False
        elif fourcc in _WEBP_PRIVACY:
            detail = _WEBP_PRIVACY[fourcc]
            structure_class = StructureClass.PRIVACY
            essential = False
            privacy = True
        elif fourcc == b"ANMF":
            detail = "Animation frame"
            structure_class = StructureClass.ESSENTIAL
            essential = True
            privacy = False
        else:
            detail = f"Unknown RIFF chunk {fourcc!r}"
            structure_class = StructureClass.UNKNOWN
            essential = False
            privacy = False

        inventory.add(ContainerStructure(
            type=f"chunk_{fourcc.decode('latin-1', 'replace').strip() or fourcc.hex()}",
            offset=offset, size=chunk_end - offset, classification=structure_class,
            inspected=structure_class != StructureClass.UNKNOWN, essential=essential,
            privacy_related=privacy, detail=detail, data_offset=offset + 8,
        ))
        offset = chunk_end

    if file_size < declared:
        inventory.note_error(
            f"WebP file is {file_size} bytes but the RIFF header declares {declared}; "
            "the container is truncated."
        )
        return
    if file_size > declared:
        _record_trailing(inventory, handle, declared, file_size)


# ----------------------------------------------------------------------
# TIFF
# ----------------------------------------------------------------------
_TIFF_TYPE_SIZES = {
    1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2,
    9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8,
}
_TIFF_PRIVACY_TAGS = {
    0x010E: "ImageDescription", 0x010F: "Make", 0x0110: "Model",
    0x0131: "Software", 0x0132: "DateTime", 0x013B: "Artist",
    0x8298: "Copyright", 0x8769: "ExifIFD pointer", 0x8825: "GPSIFD pointer",
    0xA005: "InteropIFD pointer", 0x02BC: "XMP packet",
    0x8649: "Photoshop/IPTC block", 0x9C9B: "XPTitle",
    0x9C9C: "XPComment", 0x9C9D: "XPAuthor", 0x9C9E: "XPKeywords",
    0x9C9F: "XPSubject", 0x013C: "HostComputer",
    0x0213: "YCbCrPositioning", 0x010C: "Compression",
}
_TIFF_ESSENTIAL_TAGS = {
    0x0100: "ImageWidth", 0x0101: "ImageLength", 0x0102: "BitsPerSample",
    0x0103: "Compression", 0x0106: "PhotometricInterpretation",
    0x0111: "StripOffsets", 0x0112: "Orientation", 0x0115: "SamplesPerPixel",
    0x0116: "RowsPerStrip", 0x0117: "StripByteCounts", 0x011A: "XResolution",
    0x011B: "YResolution", 0x011C: "PlanarConfiguration", 0x0128: "ResolutionUnit",
    0x013D: "Predictor", 0x0140: "ColorMap", 0x0142: "TileWidth",
    0x0143: "TileLength", 0x0144: "TileOffsets", 0x0145: "TileByteCounts",
    0x014A: "SubIFDs", 0x0152: "ExtraSamples", 0x0153: "SampleFormat",
    0x0211: "YCbCrCoefficients", 0x0212: "YCbCrSubSampling",
    0x0214: "ReferenceBlackWhite", 0x8773: "ICC profile",
}
_TIFF_TECHNICAL_TAGS = {
    0x0118: "MinSampleValue", 0x0119: "MaxSampleValue", 0x011D: "PageName",
    0x011E: "XPosition", 0x011F: "YPosition", 0x0122: "GrayResponseUnit",
    0x0123: "GrayResponseCurve", 0x0124: "T4Options", 0x0125: "T6Options",
    0x0129: "PageNumber", 0x012D: "TransferFunction", 0x013E: "WhitePoint",
    0x013F: "PrimaryChromaticities", 0x0156: "TransferRange",
    0x0200: "JPEGProc", 0x0209: "DOTRange", 0x0213: "YCbCrPositioning",
    0x828D: "CFARepeatPatternDim", 0x828E: "CFAPattern", 0x828F: "BatteryLevel",
}
_TIFF_SUB_IFD_POINTERS = {0x8769, 0x8825, 0xA005}
_TIFF_THUMBNAIL_POINTERS = {0x0201, 0x0202}
# A pathological file can declare an offset array with millions of entries.
# Follow a bounded prefix, but record the limitation as a coverage error so the
# remainder is never silently certified or misreported as trailing data.
_MAX_TIFF_ARRAY_ENTRIES = 512


def _inspect_tiff(handle: BinaryIO, file_size: int, inventory: ContainerInventory) -> None:
    inventory.parser = "tiff"
    header = _read_at(handle, 0, 8)
    if len(header) < 8:
        inventory.note_error("TIFF header is truncated.")
        return
    if header[:2] == b"II":
        endian = "<"
        order = "little-endian"
    elif header[:2] == b"MM":
        endian = ">"
        order = "big-endian"
    else:
        inventory.note_error("TIFF byte-order marker is invalid.")
        return
    if struct.unpack(endian + "H", header[2:4])[0] != 42:
        inventory.note_error("TIFF magic number (42) is missing.")
        return
    first_ifd = struct.unpack(endian + "I", header[4:8])[0]
    inventory.add(ContainerStructure(
        type="TIFF_header", offset=0, size=8, classification=StructureClass.ESSENTIAL,
        inspected=True, essential=True, detail=f"TIFF header ({order}).",
    ))

    visited: Set[int] = set()
    referenced_end = 8
    queue: List[Tuple[int, int, str]] = [(first_ifd, 0, "IFD0")]
    pages = 0
    while queue:
        ifd_offset, depth, label = queue.pop(0)
        if ifd_offset == 0:
            continue
        if ifd_offset in visited:
            continue
        if depth > 8:
            inventory.note_warning(f"TIFF {label}: IFD nesting depth limit reached.")
            continue
        if ifd_offset + 2 > file_size:
            inventory.note_error(
                f"TIFF {label} offset {ifd_offset} lies outside the file."
            )
            continue
        visited.add(ifd_offset)

        (count,) = struct.unpack(endian + "H", _read_at(handle, ifd_offset, 2))
        if count > 4096:
            inventory.note_error(
                f"TIFF {label} declares {count} entries, which exceeds the safety limit."
            )
            continue
        table_end = ifd_offset + 2 + count * 12 + 4
        if table_end > file_size:
            inventory.note_error(
                f"TIFF {label} at offset {ifd_offset} is truncated "
                f"({count} entries do not fit in the file)."
            )
            continue
        inventory.add(ContainerStructure(
            type=f"IFD:{label}", offset=ifd_offset, size=table_end - ifd_offset,
            classification=StructureClass.ESSENTIAL, inspected=True, essential=True,
            detail=f"TIFF IFD with {count} entries.",
        ))
        referenced_end = max(referenced_end, table_end)
        if depth == 0:
            pages += 1

        # Pre-read the strip/tile byte-count arrays so offset arrays can be
        # paired with their lengths regardless of tag ordering.
        entry_values: Dict[int, List[int]] = {}
        for index in range(count):
            entry_offset = ifd_offset + 2 + index * 12
            entry = _read_at(handle, entry_offset, 12)
            tag, type_id, value_count = struct.unpack(endian + "HHI", entry[:8])
            if tag not in (0x0117, 0x0145):
                continue
            type_size = _TIFF_TYPE_SIZES.get(type_id)
            if not type_size or type_size > 4:
                continue
            value_bytes = type_size * value_count
            data_offset = (
                entry_offset + 8 if value_bytes <= 4
                else struct.unpack(endian + "I", entry[8:12])[0]
            )
            if value_bytes > 4 and data_offset + value_bytes > file_size:
                continue
            values: List[int] = []
            if value_count > _MAX_TIFF_ARRAY_ENTRIES:
                inventory.note_error(
                    f"TIFF tag 0x{tag:04x} declares {value_count} array entries; only the "
                    f"first {_MAX_TIFF_ARRAY_ENTRIES} were inspected."
                )
            for value_index in range(min(value_count, _MAX_TIFF_ARRAY_ENTRIES)):
                raw = _read_at(handle, data_offset + value_index * type_size, type_size)
                if len(raw) == type_size:
                    values.append(int.from_bytes(raw, "little" if endian == "<" else "big"))
            entry_values[tag] = values

        for index in range(count):
            entry_offset = ifd_offset + 2 + index * 12
            entry = _read_at(handle, entry_offset, 12)
            tag, type_id, value_count = struct.unpack(endian + "HHI", entry[:8])
            type_size = _TIFF_TYPE_SIZES.get(type_id)
            if type_size is None:
                inventory.add(ContainerStructure(
                    type=f"TIFF_tag_0x{tag:04x}", offset=entry_offset, size=12,
                    classification=StructureClass.UNKNOWN, inspected=False,
                    detail=f"Unknown TIFF field type {type_id}; value not interpreted.",
                ))
                continue
            value_bytes = type_size * value_count
            if value_bytes > config.MAX_FILE_SIZE_BYTES:
                inventory.note_error(
                    f"TIFF tag 0x{tag:04x} declares an implausible value size "
                    f"({value_bytes} bytes)."
                )
                continue

            if value_bytes <= 4:
                data_offset = entry_offset + 8
                in_bounds = True
            else:
                data_offset = struct.unpack(endian + "I", entry[8:12])[0]
                in_bounds = data_offset + value_bytes <= file_size

            if tag in _TIFF_ESSENTIAL_TAGS:
                structure_class = StructureClass.ESSENTIAL
                detail = f"{_TIFF_ESSENTIAL_TAGS[tag]} (type {type_id}, {value_count} value(s))"
                essential = True
                privacy = False
            elif tag in _TIFF_PRIVACY_TAGS:
                structure_class = StructureClass.PRIVACY
                detail = f"{_TIFF_PRIVACY_TAGS[tag]} (type {type_id}, {value_count} value(s))"
                essential = False
                privacy = True
            elif tag in _TIFF_TECHNICAL_TAGS:
                structure_class = StructureClass.TECHNICAL
                detail = f"{_TIFF_TECHNICAL_TAGS[tag]} (type {type_id}, {value_count} value(s))"
                essential = False
                privacy = False
            elif label.startswith(("ExifIFD", "GPSIFD", "InteropIFD")):
                # Inside a known metadata sub-IFD, an unlisted tag is still
                # metadata; treat it as privacy-related rather than unknown.
                structure_class = StructureClass.PRIVACY
                detail = (
                    f"Unlisted {label} tag 0x{tag:04x} "
                    f"(type {type_id}, {value_count} value(s))"
                )
                essential = False
                privacy = True
            else:
                structure_class = StructureClass.UNKNOWN
                detail = f"Unclassified TIFF tag 0x{tag:04x} (type {type_id}, {value_count} value(s))"
                essential = False
                privacy = False

            if tag in _TIFF_SUB_IFD_POINTERS and value_count >= 1 and value_bytes >= 4:
                pointer = struct.unpack(endian + "I", _read_at(handle, data_offset, 4))[0]
                label_for_pointer = _TIFF_PRIVACY_TAGS.get(tag, f"SubIFD_{tag:04x}")
                queue.append((pointer, depth + 1, str(label_for_pointer)))
            if tag in (0x0111, 0x0144) and value_count >= 1 and value_bytes >= 4:
                # Strip/Tile offset arrays point at the pixel payload.  Follow
                # them so the pixel data is not misreported as trailing data.
                if value_count > _MAX_TIFF_ARRAY_ENTRIES:
                    inventory.note_error(
                        f"TIFF tag 0x{tag:04x} declares {value_count} pixel offsets; only "
                        f"the first {_MAX_TIFF_ARRAY_ENTRIES} were followed."
                    )
                offsets = [
                    struct.unpack(endian + "I", _read_at(handle, data_offset + 4 * i, 4))[0]
                    for i in range(min(value_count, _MAX_TIFF_ARRAY_ENTRIES))
                ]
                byte_counts_tag = 0x0117 if tag == 0x0111 else 0x0145
                if byte_counts_tag in entry_values:
                    counts = entry_values[byte_counts_tag]
                    for payload_index, pixel_offset in enumerate(offsets):
                        payload_size = (
                            counts[payload_index] if payload_index < len(counts) else 0
                        )
                        if (
                            pixel_offset
                            and payload_size
                            and pixel_offset + payload_size <= file_size
                        ):
                            inventory.add(ContainerStructure(
                                type="TIFF_pixel_data" if tag == 0x0111 else "TIFF_tile_data",
                                offset=pixel_offset, size=payload_size,
                                classification=StructureClass.ESSENTIAL,
                                inspected=True, essential=True,
                                detail="Pixel payload referenced by an offset array.",
                            ))
                            referenced_end = max(referenced_end, pixel_offset + payload_size)

            if tag == 0x0201 and value_bytes >= 4:
                thumb_offset = struct.unpack(endian + "I", _read_at(handle, data_offset, 4))[0]
                inventory.note_warning(
                    f"TIFF thumbnail data region referenced at offset {thumb_offset}."
                )
            if tag in _TIFF_THUMBNAIL_POINTERS:
                structure_class = StructureClass.PRIVACY
                privacy = True
                detail = f"IFD1 thumbnail pointer ({_TIFF_PRIVACY_TAGS.get(tag, 'thumbnail')})"

            inspected = (in_bounds if value_bytes > 4 else True)
            if structure_class == StructureClass.UNKNOWN:
                # The bytes may be inside the file, but the meaning of an
                # unclassified tag is unknown, so it is not "inspected" in the
                # sense the verification model requires.
                inspected = False
            if not in_bounds:
                inventory.note_error(
                    f"TIFF tag 0x{tag:04x} points to data outside the file "
                    f"(offset {data_offset}, {value_bytes} bytes)."
                )
                structure_class = StructureClass.SUSPICIOUS
            inventory.add(ContainerStructure(
                type=f"TIFF_tag_0x{tag:04x}", offset=entry_offset, size=12,
                classification=structure_class, inspected=inspected,
                essential=essential, privacy_related=privacy,
                detail=detail, data_offset=data_offset if value_bytes > 4 else None,
            ))
            if in_bounds:
                referenced_end = max(referenced_end, data_offset + value_bytes)

        next_ifd = struct.unpack(endian + "I", _read_at(handle, ifd_offset + 2 + count * 12, 4))[0]
        if next_ifd:
            queue.append((next_ifd, depth, f"IFD{pages}"))

    inventory.page_count = max(1, pages)
    if referenced_end < file_size:
        _record_trailing(inventory, handle, referenced_end, file_size)


# ----------------------------------------------------------------------
# BMP
# ----------------------------------------------------------------------
def _inspect_bmp(handle: BinaryIO, file_size: int, inventory: ContainerInventory) -> None:
    inventory.parser = "bmp"
    file_header = _read_at(handle, 0, 14)
    if len(file_header) < 14 or file_header[:2] != b"BM":
        inventory.note_error("BMP file header is missing or truncated.")
        return
    declared = struct.unpack("<I", file_header[2:6])[0]
    pixel_offset = struct.unpack("<I", file_header[10:14])[0]
    inventory.declared_end = declared
    inventory.add(ContainerStructure(
        type="BMP_file_header", offset=0, size=14, classification=StructureClass.ESSENTIAL,
        inspected=True, essential=True, detail=f"BMP header declares {declared} bytes.",
    ))

    if declared == 0:
        inventory.note_error("BMP header declares a zero file size.")
        return
    if declared > file_size:
        inventory.note_error(
            f"BMP header declares {declared} bytes but the file is only {file_size}; "
            "the container is truncated."
        )
        return
    if declared < 14:
        inventory.note_error(f"BMP declared size {declared} is smaller than its header.")
        return

    if 14 <= pixel_offset < declared:
        dib_size = struct.unpack("<I", _read_at(handle, 14, 4))[0] if 18 <= declared else 0
        dib_end = 14 + dib_size
        if 14 < dib_end <= pixel_offset:
            inventory.add(ContainerStructure(
                type="BMP_DIB_header", offset=14, size=dib_end - 14,
                classification=StructureClass.ESSENTIAL, inspected=True,
                essential=True, detail=f"DIB header ({dib_size} bytes).",
            ))
            if dib_end < pixel_offset:
                inventory.add(ContainerStructure(
                    type="BMP_palette_or_gap", offset=dib_end, size=pixel_offset - dib_end,
                    classification=StructureClass.TECHNICAL, inspected=True,
                    detail="Palette, bit masks, or header padding before pixel data.",
                ))
        else:
            inventory.note_warning("BMP pixel offset overlaps or precedes the DIB header.")
        inventory.add(ContainerStructure(
            type="BMP_pixel_data", offset=pixel_offset, size=declared - pixel_offset,
            classification=StructureClass.ESSENTIAL, inspected=True, essential=True,
            detail="Pixel array.",
        ))
    else:
        inventory.note_error(
            f"BMP pixel-data offset {pixel_offset} is outside the declared file size."
        )

    if file_size > declared:
        _record_trailing(inventory, handle, declared, file_size)


# ----------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------
def inspect_container(file_path: str | Path) -> ContainerInventory:
    """Builds a read-only structural inventory of a supported container.

    The function never raises for parse problems: malformed input is recorded in
    ``ContainerInventory.errors`` and ``inspected_completely`` is set False.
    An unexpected OS error is also captured rather than propagated.
    """
    path = Path(file_path)
    inventory = ContainerInventory()
    try:
        inventory.file_size = path.stat().st_size
    except OSError as exc:
        inventory.note_error(f"Container could not be read: {exc}")
        return inventory

    try:
        magic = check_magic_bytes(path)
    except Exception as exc:  # defensive: magic inspection should not crash a scan
        inventory.note_error(f"Could not identify container signature: {exc}")
        return inventory

    if magic is None:
        inventory.note_error("Unrecognised container signature.")
        return inventory
    detected = "TIFF" if magic.startswith("TIFF") else magic
    inventory.detected_format = detected

    try:
        with open(path, "rb") as handle:
            if detected == "JPEG":
                _inspect_jpeg(handle, inventory.file_size, inventory)
            elif detected == "PNG":
                _inspect_png(handle, inventory.file_size, inventory)
            elif detected == "WEBP":
                _inspect_webp(handle, inventory.file_size, inventory)
            elif detected == "TIFF":
                _inspect_tiff(handle, inventory.file_size, inventory)
            elif detected == "BMP":
                _inspect_bmp(handle, inventory.file_size, inventory)
            else:
                inventory.note_error(f"No inventory parser for {detected}.")
                return inventory
    except OSError as exc:
        inventory.note_error(f"Container inspection stopped on an I/O error: {exc}")
    except Exception as exc:  # pragma: no cover - defensive last resort
        inventory.note_error(f"Container inspection failed unexpectedly: {exc}")
    return inventory


def summarize(inventory: ContainerInventory) -> Dict[str, object]:
    """Returns a compact, JSON-safe summary suitable for reports and plans."""
    return {
        "format": inventory.detected_format,
        "file_size": inventory.file_size,
        "inspected_completely": inventory.inspected_completely,
        "parser": inventory.parser,
        "structure_count": len(inventory.structures),
        "privacy_structures": [
            {"type": s.type, "offset": s.offset, "size": s.size, "detail": s.detail}
            for s in inventory.privacy_structures
        ],
        "unknown_structures": [
            {"type": s.type, "offset": s.offset, "size": s.size, "detail": s.detail}
            for s in inventory.unknown_structures
        ],
        "suspicious_structures": [
            {"type": s.type, "offset": s.offset, "size": s.size, "detail": s.detail}
            for s in inventory.suspicious_structures
        ],
        "trailing_bytes": inventory.trailing_bytes,
        "trailing_kind": inventory.trailing_kind.value,
        "trailing_preview_hex": inventory.trailing_preview_hex,
        "frame_count": inventory.frame_count,
        "page_count": inventory.page_count,
        "coverage": inventory.coverage(),
        "thumbnail_structures": [
            {"type": s.type, "offset": s.offset, "size": s.size, "detail": s.detail}
            for s in inventory.thumbnail_structures
        ],
        "errors": list(inventory.errors),
        "warnings": list(inventory.warnings),
    }
