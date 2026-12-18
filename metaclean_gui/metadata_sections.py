"""Build display sections from real scanner output.

The scanner returns every tag it observed, but a flat table is hard to read.
This module maps those tags (and a few file facts already present on
``ScanResult``) into human-friendly sections without inventing values:

* File Information — derived only from the scanned path/validation/tags.
* Camera Information — device and software tags.
* Date & Time — every date-category tag that was actually returned.
* Author & Personal Information — author, copyright and personal free-text tags.
* Other Metadata — every remaining non-GPS tag, with its original tag name.

GPS is deliberately not duplicated here: the Scanner shows a dedicated
Location & GPS card with coordinates, raw values, map/copy actions and the
optional reverse-geocoding lookup.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Iterable, List, Optional, Sequence

from modules.metadata_scanner import MetadataTag, ScanResult

from metaclean_gui.labels import human_bytes

SECTION_FILE = "file"
SECTION_CAMERA = "camera"
SECTION_DATE = "date"
SECTION_AUTHOR = "author"
SECTION_OTHER = "other"

_FILE_TAG_NAMES = {
    "filename",
    "filetype",
    "filetypeextension",
    "mimetype",
    "filesize",
    "directory",
    "sourcefile",
    "imagewidth",
    "imageheight",
    "imagesize",
    "colormode",
    "colormodel",
}

_CAMERA_LABELS = {
    "make": "Camera Make",
    "model": "Camera Model",
    "lens": "Lens Model",
    "lensmodel": "Lens Model",
    "lensid": "Lens Model",
    "lensinfo": "Lens Model",
    "software": "Software",
    "hostcomputer": "Host Computer",
    "serialnumber": "Serial Number",
    "cameraserialnumber": "Camera Serial Number",
    "bodyserialnumber": "Camera Serial Number",
    "lensserialnumber": "Lens Serial Number",
    "internalserialnumber": "Internal Serial Number",
}

_CAMERA_ORDER = (
    "Camera Make",
    "Camera Model",
    "Lens Model",
    "Software",
    "Host Computer",
    "Serial Number",
    "Camera Serial Number",
    "Lens Serial Number",
    "Internal Serial Number",
)

_SERIAL_NAMES = {
    "serialnumber",
    "cameraserialnumber",
    "bodyserialnumber",
    "lensserialnumber",
    "internalserialnumber",
}

_DATE_LABELS = {
    "datetimeoriginal": "Date Taken",
    "createdate": "Date Created",
    "modifydate": "Date Modified",
    "filemodifydate": "Date Modified",
    "datetimedigitized": "Digitized Date/Time",
    "digitizeddate": "Digitized Date/Time",
    "digitizeddatetime": "Digitized Date/Time",
    "datetime": "Date/Time",
    "originaldate": "Original Date/Time",
    "originaldatetime": "Original Date/Time",
}

_DATE_ORDER = (
    "Date Taken",
    "Date Created",
    "Date Modified",
    "Original Date/Time",
    "Digitized Date/Time",
    "Date/Time",
)

_AUTHOR_LABELS = {
    "artist": "Artist / Author",
    "creator": "Artist / Author",
    "byline": "Artist / Author",
    "xpauthor": "Artist / Author",
    "ownername": "Owner Name",
    "copyright": "Copyright",
    "copyrightnotice": "Copyright",
    "rights": "Rights",
    "usageterms": "Rights",
    "imagedescription": "Description",
    "description": "Description",
    "captionabstract": "Description",
    "usercomment": "User Comment",
    "xpcomment": "User Comment",
    "headline": "Headline",
    "credit": "Credit",
    "source": "Source",
}

_AUTHOR_ORDER = (
    "Artist / Author",
    "Owner Name",
    "Copyright",
    "Rights",
    "Description",
    "User Comment",
    "Headline",
    "Credit",
    "Source",
)

_AUTHOR_COMMENT_NAMES = {
    "imagedescription",
    "description",
    "captionabstract",
    "usercomment",
    "xpcomment",
    "headline",
    "credit",
    "source",
}


@dataclass
class Property:
    """One label/value row in the Scanner results."""

    label: str
    value: str
    category: str = "informational"
    risk: str = "INFORMATIONAL"
    sensitive: bool = False
    raw_name: str = ""
    group: str = ""
    value_type: str = "string"
    tag_key: str = ""
    derived: bool = False

    def search_text_for(self, *, mask_sensitive: bool = False) -> str:
        parts = [
            self.label,
            self.raw_name,
            self.group,
            self.category,
            self.risk,
        ]
        if not (mask_sensitive and self.sensitive):
            parts.insert(1, self.value)
        return " ".join(parts).casefold()

    @property
    def search_text(self) -> str:
        return self.search_text_for()


@dataclass
class Section:
    """A named group of display rows."""

    key: str
    title: str
    properties: List[Property] = field(default_factory=list)
    expanded: bool = False


def _normalise(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").casefold())


def _scan_tag_value(scan: ScanResult, names: Iterable[str]) -> str:
    wanted = {_normalise(name) for name in names}
    for tag in scan.image_metadata.values():
        if _normalise(tag.name) in wanted:
            value = (tag.display_value or "").strip()
            if value:
                return value
    return ""


def _make_property(
    label: str,
    value: object,
    *,
    category: str = "informational",
    risk: str = "INFORMATIONAL",
    sensitive: bool = False,
    raw_name: str = "",
    group: str = "",
    value_type: str = "string",
    tag_key: str = "",
    derived: bool = False,
) -> Optional[Property]:
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    return Property(
        label=label,
        value=text,
        category=category or "informational",
        risk=risk or "INFORMATIONAL",
        sensitive=bool(sensitive),
        raw_name=raw_name or label,
        group=group,
        value_type=value_type or "string",
        tag_key=tag_key,
        derived=derived,
    )


def _row_property(row, label: str) -> Optional[Property]:
    tag: MetadataTag = row.tag
    return _make_property(
        label,
        row.value,
        category=tag.category,
        risk=row.risk,
        sensitive=row.sensitive,
        raw_name=tag.name,
        group=tag.group,
        value_type=tag.value_type,
        tag_key=tag.key,
    )


def _dedupe_labels(properties: Sequence[Property]) -> List[Property]:
    """Give duplicate labels their group/name so rows stay distinguishable."""

    counts = {}
    for prop in properties:
        counts[prop.label] = counts.get(prop.label, 0) + 1
    for prop in properties:
        if counts.get(prop.label, 0) > 1:
            suffix = prop.group or prop.raw_name
            if suffix:
                prop.label = f"{prop.label} ({suffix})"
    return list(properties)


def _sort_by_label(properties: Sequence[Property], order: Sequence[str]) -> List[Property]:
    rank = {label: index for index, label in enumerate(order)}

    def key(prop: Property) -> tuple[int, str]:
        base = prop.label.split(" (", 1)[0]
        return (rank.get(base, len(rank)), prop.label.casefold())

    return sorted(properties, key=key)


def build_file_section(scan: Optional[ScanResult]) -> Section:
    """Build File Information exclusively from facts present on the scan."""

    section = Section(SECTION_FILE, "FILE INFORMATION", [], expanded=True)
    if scan is None:
        return section

    path = scan.file_path
    validation = scan.validation
    analysis = scan.file_analysis
    width = height = None
    if validation.dimensions:
        width, height = validation.dimensions
    if not width:
        try:
            width = int(_scan_tag_value(scan, ("ImageWidth",)))
            height = int(_scan_tag_value(scan, ("ImageHeight",)))
        except (TypeError, ValueError):
            width = height = None

    props: List[Property] = []
    for prop in (
        _make_property("File Name", path.name, raw_name="File Name", derived=True),
        _make_property(
            "File Format",
            validation.format_name
            or (analysis.detected_format if analysis else "")
            or _scan_tag_value(scan, ("FileType", "FileTypeExtension")),
            raw_name="File Format",
            derived=True,
        ),
        _make_property(
            "File Extension",
            _scan_tag_value(scan, ("FileTypeExtension",)) or path.suffix.lstrip("."),
            raw_name="File Extension",
            derived=True,
        ),
        _make_property(
            "MIME Type",
            (analysis.mime_type if analysis else "")
            or _scan_tag_value(scan, ("MIMEType",)),
            raw_name="MIME Type",
            derived=True,
        ),
        _make_property(
            "File Size",
            human_bytes(validation.file_size) if validation.file_size else "",
            raw_name="File Size",
            derived=True,
        ),
        _make_property("File Path", str(path), raw_name="File Path", derived=True),
        _make_property(
            "Image Width",
            f"{width} px" if width else "",
            raw_name="Image Width",
            derived=True,
        ),
        _make_property(
            "Image Height",
            f"{height} px" if height else "",
            raw_name="Image Height",
            derived=True,
        ),
        _make_property(
            "Dimensions",
            f"{width} × {height}" if width and height else _scan_tag_value(scan, ("ImageSize",)),
            raw_name="Dimensions",
            derived=True,
        ),
        _make_property(
            "Color Mode",
            (
                (analysis.color_mode or analysis.color_model)
                if analysis
                else ""
            )
            or _scan_tag_value(scan, ("ColorMode", "ColorModel")),
            raw_name="Color Mode",
            derived=True,
        ),
    ):
        if prop is not None:
            props.append(prop)
    section.properties = _dedupe_labels(props)
    return section


def _camera_section(rows: Sequence, used: set[str]) -> Section:
    props: List[Property] = []
    for row in rows:
        tag = row.tag
        name = _normalise(tag.name)
        if tag.category not in ("device", "software") and name not in _CAMERA_LABELS and name not in _SERIAL_NAMES:
            continue
        if tag.category == "gps":
            continue
        prop = _row_property(row, _CAMERA_LABELS.get(name, tag.name))
        if prop is None:
            continue
        props.append(prop)
        used.add(tag.key)
    return Section(SECTION_CAMERA, "CAMERA INFORMATION", _dedupe_labels(_sort_by_label(props, _CAMERA_ORDER)), expanded=True)


def _date_section(rows: Sequence, used: set[str]) -> Section:
    props: List[Property] = []
    for row in rows:
        tag = row.tag
        if tag.category != "date":
            continue
        name = _normalise(tag.name)
        prop = _row_property(row, _DATE_LABELS.get(name, tag.name))
        if prop is None:
            continue
        props.append(prop)
        used.add(tag.key)
    return Section(SECTION_DATE, "DATE & TIME", _dedupe_labels(_sort_by_label(props, _DATE_ORDER)), expanded=True)


def _author_section(rows: Sequence, used: set[str]) -> Section:
    props: List[Property] = []
    for row in rows:
        tag = row.tag
        name = _normalise(tag.name)
        if tag.category not in ("author", "copyright") and name not in _AUTHOR_COMMENT_NAMES:
            continue
        prop = _row_property(row, _AUTHOR_LABELS.get(name, tag.name))
        if prop is None:
            continue
        props.append(prop)
        used.add(tag.key)
    return Section(
        SECTION_AUTHOR,
        "AUTHOR & PERSONAL INFORMATION",
        _dedupe_labels(_sort_by_label(props, _AUTHOR_ORDER)),
        expanded=False,
    )


def _other_section(rows: Sequence, used: set[str]) -> Section:
    props: List[Property] = []
    for row in rows:
        tag = row.tag
        if tag.key in used:
            continue
        if tag.category == "gps" or tag.group.upper() == "GPS" or "gps" in tag.name.casefold():
            continue
        if _normalise(tag.name) in _FILE_TAG_NAMES:
            continue
        prop = _row_property(row, tag.name)
        if prop is None:
            continue
        props.append(prop)
    props = _dedupe_labels(props)
    props.sort(key=lambda p: (p.category, p.label.casefold()))
    return Section(SECTION_OTHER, "OTHER METADATA", props, expanded=False)


def build_sections(scan: ScanResult, rows: Sequence, *, include_file: bool = True) -> List[Section]:
    """Group actual scanner rows into the Scanner result sections."""

    used: set[str] = set()
    sections: List[Section] = []
    if include_file:
        sections.append(build_file_section(scan))
    sections.extend(
        (
            _camera_section(rows, used),
            _date_section(rows, used),
            _author_section(rows, used),
            _other_section(rows, used),
        )
    )
    return [section for section in sections if section.properties]
