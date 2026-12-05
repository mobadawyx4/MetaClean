"""Optional local-only batch correlation summary (2.0.1).

The summary answers a narrow question: *which files share a metadata value?*
It does **not** answer who owns the files.  Every output is a correlation, not
an identity or ownership claim.

Rules enforced here:

* Local only.  This module performs no network I/O and imports no network
  library.
* Opt-in.  The caller decides whether to build a summary.
* Value-redacted by default.  Group labels and member identifiers are masked;
  serial numbers and coordinates are never emitted verbatim in redacted mode.
* No persistence.  The module returns an in-memory report; it does not write a
  database or store raw identifiers.
* Minimum group size.  A value seen in only one file is not a correlation and
  is not reported.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

REDACTED = "[REDACTED]"


@dataclass
class CorrelationGroup:
    """A set of files that share one metadata value."""

    kind: str
    label: str
    members: List[str]
    value_preview: str = REDACTED
    explanation: str = ""


@dataclass
class CorrelationReport:
    """In-memory correlation result.  Never an ownership inference."""

    groups: List[CorrelationGroup] = field(default_factory=list)
    files_analyzed: int = 0
    total_findings: int = 0
    disclaimer: str = (
        "These are metadata correlations only. Shared device identifiers, serials, "
        "locations or timestamps do not establish that images belong to the same person, "
        "nor who owns them. Correlation is not attribution."
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "files_analyzed": self.files_analyzed,
            "group_count": len(self.groups),
            "total_findings": self.total_findings,
            "groups": [
                {
                    "kind": group.kind,
                    "label": group.label,
                    "members": list(group.members),
                    "value_preview": group.value_preview,
                    "explanation": group.explanation,
                }
                for group in self.groups
            ],
            "disclaimer": self.disclaimer,
        }


def _tag_text(tag: Any) -> str:
    value = getattr(tag, "display_value", None)
    if value is None:
        value = getattr(tag, "value", None)
    return str(value or "").strip()


def _iter_tags(scan: Any) -> Iterable[Any]:
    metadata = getattr(scan, "image_metadata", {}) or {}
    if isinstance(metadata, dict):
        return metadata.values()
    return metadata


def _scan_values(scan: Any) -> Dict[str, List[Tuple[str, str]]]:
    """Extracts only the handful of values used for correlation."""
    values: Dict[str, List[Tuple[str, str]]] = {
        "device": [],
        "serial": [],
        "software": [],
        "gps": [],
        "timestamp": [],
    }
    make = model = ""
    for tag in _iter_tags(scan):
        name = str(getattr(tag, "name", "")).strip()
        lower = name.lower().replace(" ", "")
        text = _tag_text(tag)
        if not text:
            continue
        if lower in ("make", "cameramake", "manufacturer"):
            make = text
        elif lower in ("model", "cameramodel", "devicemodel"):
            model = text
        elif "serial" in lower or lower in ("camerabodyid", "uniqueid", "imageuniqueid"):
            values["serial"].append((name, text))
        elif lower in ("software", "creatortool", "processingsoftware", "xmptoolkit"):
            values["software"].append((name, text))
        elif "datetimeoriginal" in lower or lower == "createdate":
            values["timestamp"].append((name, text))
    if make or model:
        values["device"].append(("Make/Model", f"{make} {model}".strip()))

    gps = getattr(scan, "gps_coordinates", None)
    if gps is not None:
        try:
            values["gps"].append(
                ("GPS", f"{float(gps.latitude):.2f},{float(gps.longitude):.2f}")
            )
        except (TypeError, ValueError):
            pass
    return values


def _mask(value: str) -> str:
    """Returns a non-reversible hint instead of the raw value.

    No suffix or prefix of the value is emitted: even the last two characters
    of a serial number or coordinate are identifying and must not leak.  Only
    the character length is retained, which is enough to tell groups apart
    without disclosing content.
    """
    cleaned = value.strip()
    if not cleaned:
        return REDACTED
    return f"[REDACTED {len(cleaned)} chars]"


def correlate(
    scans: Sequence[Tuple[str, Any]],
    *,
    redact: bool = True,
    min_members: int = 2,
) -> CorrelationReport:
    """Groups files by shared metadata values.

    ``scans`` is a sequence of ``(display_name, ScanResult)``.  In redacted
    mode member names become stable labels (``image #1``) and values are
    masked.  Only groups with at least ``min_members`` distinct files are kept.
    """
    report = CorrelationReport(files_analyzed=len(scans))
    buckets: Dict[Tuple[str, str], List[str]] = {}
    raw_values: Dict[Tuple[str, str], str] = {}
    labels: List[str] = []

    for index, (name, scan) in enumerate(scans):
        label = f"image #{index + 1}" if redact else str(name)
        labels.append(label)
        extracted = _scan_values(scan)
        for kind, entries in extracted.items():
            for _tag_name, text in entries:
                key = (kind, text.casefold())
                buckets.setdefault(key, [])
                if label not in buckets[key]:
                    buckets[key].append(label)
                raw_values.setdefault(key, text)

    kind_explanations = {
        "device": "Files share the same camera/device make and model.",
        "serial": "Files share the same serial or unique device identifier.",
        "software": "Files were processed by the same software or toolchain.",
        "gps": "Files round to the same approximate location (~1 km grid).",
        "timestamp": "Files share the same capture timestamp value.",
    }
    for (kind, _normalised), members in sorted(buckets.items()):
        if len(members) < max(2, min_members):
            continue
        raw = raw_values[(kind, _normalised)]
        report.groups.append(
            CorrelationGroup(
                kind=kind,
                label=f"{kind} group ({len(members)} files)",
                members=list(members),
                value_preview=_mask(raw) if redact else raw,
                explanation=kind_explanations.get(kind, "Shared metadata value."),
            )
        )
    report.total_findings = sum(len(group.members) for group in report.groups)
    return report


def render_correlation_text(report: CorrelationReport) -> str:
    """Human-readable summary with the correlation-not-ownership disclaimer."""
    lines = [
        f"Batch correlation summary ({report.files_analyzed} file(s) analysed)",
        "-" * 60,
    ]
    if not report.groups:
        lines.append("No shared metadata values were found across at least two files.")
    for group in report.groups:
        lines.append(
            f"• {group.label}: {', '.join(group.members)} "
            f"[value {group.value_preview}]"
        )
        if group.explanation:
            lines.append(f"    {group.explanation}")
    lines.append("")
    lines.append(report.disclaimer)
    return "\n".join(lines)
