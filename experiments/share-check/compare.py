#!/usr/bin/env python3
"""MetaClean Share Check — Phase 1 measurement-only comparison engine.

This script compares the deterministic synthetic master image against a file
that was actually received through a platform/mode, and reports only what was
observed in the two files.  It never claims platform behavior from assumptions
and never modifies any image.

It reuses the production MetaClean modules:

* ``modules.metadata_scanner.MetadataScanner`` for metadata/container scans and
  the rule-based privacy risk report.
* ``modules.comparison.compare_scans`` / ``comparison_to_dict`` for the
  KEPT / CHANGED / REMOVED / ADDED tag diff and risk deltas.

Run ``python experiments/share-check/compare.py --help`` for usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from modules.comparison import compare_scans, comparison_to_dict  # noqa: E402
from modules.metadata_scanner import MetadataScanner, MetadataTag  # noqa: E402

SCHEMA_VERSION = 1
TOOL_NAME = "share-check-compare-phase1"

FILENAME_PATTERN_NOTE = (
    "Filename patterns are recorded for provenance only; a matching name is "
    "not evidence of how any platform handles metadata."
)

CATEGORY_LABELS: Dict[str, str] = {
    "gps": "GPS location",
    "identity": "Identity (author / copyright / identifiers)",
    "device": "Device identifiers",
    "timestamps": "Timestamps",
    "descriptive": "Descriptive metadata",
    "thumbnail": "Embedded thumbnail",
    "icc": "ICC colour profile",
}
CATEGORY_ORDER = (
    "gps",
    "identity",
    "device",
    "timestamps",
    "descriptive",
    "thumbnail",
    "icc",
)

_DESCRIPTIVE_NAMES = {
    "title",
    "objectname",
    "identifier",
    "headline",
    "description",
    "caption-abstract",
    "caption",
    "keywords",
    "subject",
}

BOUNDARY_NOTE = (
    "This report is a measurement of the two files provided. It does not "
    "prove or predict platform behavior; platform profiles are encoded only "
    "from recorded runs in RESULTS.md. Metadata that a receiver or platform "
    "removed cannot be recovered from the received copy, so cleaning before "
    "sharing is the protection."
)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _value_text(tag: Any) -> str:
    value = getattr(tag, "display_value", None)
    if value is None:
        value = getattr(tag, "value", "")
    return str(value).strip()


def _level_value(level: Any) -> str:
    return getattr(level, "value", str(level))


def presence_verdict(
    present_before: bool, present_after: bool, changed: bool = False
) -> str:
    """Classifies presence of a container feature between two scans."""
    if present_before and not present_after:
        return "REMOVED"
    if not present_before and present_after:
        return "ADDED"
    if not present_before and not present_after:
        return "NOT PRESENT"
    return "CHANGED" if changed else "KEPT"


def tag_share_category(tag: Any) -> Optional[str]:
    """Maps a scanner tag to one Share Check reporting category (or None)."""
    category = str(getattr(tag, "category", "") or "").lower()
    name = str(getattr(tag, "name", "") or "")
    lower_name = name.lower()
    family = str(getattr(tag, "family", "") or "")
    if not family:
        group = str(getattr(tag, "group", "") or "")
        if group.startswith("GPS"):
            family = "GPS"
        elif group.startswith("MakerNotes"):
            family = "MakerNotes"

    if category == "gps" or family == "GPS":
        return "gps"
    if category == "thumbnail" or "thumbnail" in lower_name:
        return "thumbnail"
    if category == "device" or family == "MakerNotes":
        return "device"
    if category in ("author", "copyright", "identifiers"):
        return "identity"
    if category == "date":
        return "timestamps"
    if category == "comments" or lower_name in _DESCRIPTIVE_NAMES:
        return "descriptive"
    return None


def classify_filename_pattern(name: Optional[str]) -> str:
    """Heuristically labels a received filename; never used as behavior proof."""
    if not name:
        return "not-recorded"
    base = Path(str(name)).name.lower()
    if re.match(r"^img-\d{8}-wa\d{4}\.[a-z0-9]+$", base):
        return "whatsapp-img-wa-pattern"
    if re.match(r"^photo_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.[a-z0-9]+$", base):
        return "telegram-photo-timestamp-pattern"
    if re.match(r"^\d{10,}_\d+_\d+_n\.[a-z0-9]+$", base):
        return "numeric-underscore-n-pattern"
    return "unknown"


# ---------------------------------------------------------------------------
# File-level facts (reuses scanner container analysis where available)
# ---------------------------------------------------------------------------


def _image_facts(path: Path, scan: Any) -> Dict[str, Any]:
    path = Path(path)
    width = height = None
    fmt: Optional[str] = None
    try:
        with Image.open(path) as img:
            width, height = img.size
            fmt = img.format
    except Exception:
        pass
    analysis = getattr(scan, "file_analysis", None)
    if analysis is not None:
        dims = getattr(analysis, "dimensions", None)
        if (width is None or height is None) and dims:
            width, height = int(dims[0]), int(dims[1])
        detected = getattr(analysis, "detected_format", None)
        if detected:
            fmt = detected
    if width is None or height is None:
        width = width or 0
        height = height or 0
    return {
        "path": str(path),
        "name": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": _sha256_file(path),
        "dimensions": {"width": int(width), "height": int(height)},
        "format": str(fmt or ""),
    }


def quantization_fingerprint(path: Path) -> Dict[str, Any]:
    """Returns a stable fingerprint of a JPEG's quantization tables, if any."""
    try:
        with Image.open(path) as img:
            tables = getattr(img, "quantization", None)
            fmt = img.format
            if not tables:
                return {
                    "applicable": False,
                    "format": fmt,
                    "fingerprint": None,
                    "table_count": 0,
                }
            normalized: Dict[str, List[int]] = {}
            for key in sorted(tables, key=lambda value: int(value)):
                normalized[str(key)] = [int(v) for v in tables[key]]
    except Exception:
        return {
            "applicable": False,
            "format": None,
            "fingerprint": None,
            "table_count": 0,
        }
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
    return {
        "applicable": True,
        "format": fmt,
        "fingerprint": _sha256_bytes(payload.encode("utf-8")),
        "table_count": len(normalized),
    }


def icc_facts(path: Path, scan: Any) -> Dict[str, Any]:
    """ICC profile presence and content fingerprint (read via Pillow)."""
    data: Optional[bytes] = None
    try:
        with Image.open(path) as img:
            raw = img.info.get("icc_profile")
            if raw:
                data = bytes(raw)
    except Exception:
        data = None
    analysis = getattr(scan, "file_analysis", None)
    present = bool(data) or bool(getattr(analysis, "has_icc_profile", False))
    if data:
        size = len(data)
        digest = _sha256_bytes(data)
    else:
        size = int(getattr(analysis, "icc_profile_bytes", 0) or 0)
        digest = None
    return {
        "present": present,
        "bytes": size,
        "sha256": digest,
        "description": getattr(analysis, "icc_description", None),
    }


def thumbnail_facts(scan: Any) -> Dict[str, Any]:
    """Thumbnail/preview presence from the scanner container analysis and tags."""
    analysis = getattr(scan, "file_analysis", None)
    tags = sorted(
        str(name) for name in (getattr(analysis, "embedded_thumbnail_tags", None) or [])
    )
    structures = 0
    inventory = getattr(analysis, "inventory", None)
    if inventory is not None:
        structures = len(getattr(inventory, "thumbnail_structures", []) or [])
    tag_keys = sorted(
        key
        for key, tag in getattr(scan, "image_metadata", {}).items()
        if (str(getattr(tag, "category", "") or "").lower() == "thumbnail")
        or "thumbnail" in str(getattr(tag, "name", "") or "").lower()
    )
    present = bool(tags or structures or tag_keys)
    return {
        "present": present,
        "tags": tags or tag_keys,
        "structures": structures,
    }


# ---------------------------------------------------------------------------
# Risk and category views
# ---------------------------------------------------------------------------


def _risk_view(scan: Any) -> Dict[str, Any]:
    report = getattr(scan, "privacy_report", None)
    if report is None:
        return {
            "score": 0,
            "level": "",
            "ruleset_version": None,
            "category_breakdown": [],
        }
    breakdown = []
    for item in getattr(report, "category_breakdown", []) or []:
        breakdown.append(
            {
                "category": item.category,
                "count": int(item.count),
                "max_level": _level_value(item.max_level),
                "contribution": int(item.contribution),
                "examples": list(item.examples),
            }
        )
    return {
        "score": int(report.risk_score),
        "level": _level_value(report.overall_risk),
        "ruleset_version": getattr(report, "ruleset_version", None),
        "category_breakdown": breakdown,
    }


def _category_maps(scan: Any) -> Dict[str, Dict[str, str]]:
    maps: Dict[str, Dict[str, str]] = {
        name: {} for name in CATEGORY_ORDER if name != "icc"
    }
    for key, tag in getattr(scan, "image_metadata", {}).items():
        category = tag_share_category(tag)
        if category and category in maps:
            maps[category][key] = _value_text(tag)
    return maps


def _map_entry(category: str, before: Dict[str, str], after: Dict[str, str]) -> Dict[str, Any]:
    before_keys = set(before)
    after_keys = set(after)
    removed = sorted(before_keys - after_keys)
    added = sorted(after_keys - before_keys)
    changed = sorted(
        key
        for key in before_keys & after_keys
        if before[key] != after[key]
    )
    if not before and not after:
        verdict = "NOT PRESENT"
    elif before and not after:
        verdict = "REMOVED"
    elif after and not before:
        verdict = "ADDED"
    elif not removed and not added and not changed:
        verdict = "KEPT"
    else:
        verdict = "CHANGED"
    return {
        "label": CATEGORY_LABELS[category],
        "verdict": verdict,
        "before_tags": len(before),
        "after_tags": len(after),
        "removed": removed,
        "added": added,
        "changed": changed,
    }


def _categories(
    before_scan: Any,
    after_scan: Any,
    thumb_before: Dict[str, Any],
    thumb_after: Dict[str, Any],
    icc_before: Dict[str, Any],
    icc_after: Dict[str, Any],
) -> Dict[str, Dict[str, Any]]:
    before_maps = _category_maps(before_scan)
    after_maps = _category_maps(after_scan)
    result: Dict[str, Dict[str, Any]] = {}
    for category in ("gps", "identity", "device", "timestamps", "descriptive"):
        result[category] = _map_entry(
            category, before_maps[category], after_maps[category]
        )

    # Thumbnail: presence from container analysis, value comparison from tags.
    thumb_entry = _map_entry(
        "thumbnail", before_maps["thumbnail"], after_maps["thumbnail"]
    )
    thumb_entry["before_present"] = bool(thumb_before["present"])
    thumb_entry["after_present"] = bool(thumb_after["present"])
    values_differ = before_maps["thumbnail"] != after_maps["thumbnail"]
    thumb_entry["verdict"] = presence_verdict(
        bool(thumb_before["present"]),
        bool(thumb_after["present"]),
        changed=values_differ,
    )
    thumb_entry["before_tags"] = 1 if thumb_before["present"] else 0
    thumb_entry["after_tags"] = 1 if thumb_after["present"] else 0
    result["thumbnail"] = thumb_entry

    # ICC: presence + profile fingerprint.
    b_present = bool(icc_before["present"])
    a_present = bool(icc_after["present"])
    if b_present and a_present:
        b_sha, a_sha = icc_before.get("sha256"), icc_after.get("sha256")
        if b_sha is not None and a_sha is not None:
            same = b_sha == a_sha
        elif b_sha is None and a_sha is None:
            same = (
                icc_before.get("bytes") == icc_after.get("bytes")
                and icc_before.get("description") == icc_after.get("description")
            )
        else:
            same = False
        icc_verdict = "KEPT" if same else "CHANGED"
    else:
        icc_verdict = presence_verdict(b_present, a_present)
    result["icc"] = {
        "label": CATEGORY_LABELS["icc"],
        "verdict": icc_verdict,
        "before_present": b_present,
        "after_present": a_present,
        "before_tags": 1 if b_present else 0,
        "after_tags": 1 if a_present else 0,
        "before_sha256": icc_before.get("sha256"),
        "after_sha256": icc_after.get("sha256"),
        "removed": [],
        "added": [],
        "changed": [],
    }
    return result


# ---------------------------------------------------------------------------
# Report construction
# ---------------------------------------------------------------------------


def _run_metadata(run: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    raw = dict(run or {})
    normalized = {
        "run_id": raw.get("run_id") or "",
        "platform": raw.get("platform") or "",
        "mode": raw.get("mode") or "",
        "measured_on": raw.get("measured_on") or None,
        "app_version": raw.get("app_version") or None,
        "quality": raw.get("quality") or None,
        "original_received_filename": raw.get("original_received_filename") or None,
        "notes": raw.get("notes") or None,
    }
    for key, value in raw.items():
        if key not in normalized:
            normalized[key] = value
    return normalized


def _quantization_verdict(before: Dict[str, Any], after: Dict[str, Any]) -> str:
    if not before.get("applicable") and not after.get("applicable"):
        return "NOT APPLICABLE"
    if bool(before.get("applicable")) != bool(after.get("applicable")):
        return "CHANGED"
    return "KEPT" if before.get("fingerprint") == after.get("fingerprint") else "CHANGED"


def build_report(
    before_scan: Any,
    after_scan: Any,
    master_path: Path,
    received_path: Path,
    *,
    manifest: Optional[Dict[str, Any]] = None,
    run: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Builds the JSON-serialisable Share Check measurement report."""
    master_path = Path(master_path)
    received_path = Path(received_path)
    before_facts = _image_facts(master_path, before_scan)
    after_facts = _image_facts(received_path, after_scan)

    comparison = compare_scans(before_scan, after_scan)
    core = comparison_to_dict(comparison)

    quant_before = quantization_fingerprint(master_path)
    quant_after = quantization_fingerprint(received_path)
    thumb_before = thumbnail_facts(before_scan)
    thumb_after = thumbnail_facts(after_scan)
    icc_before = icc_facts(master_path, before_scan)
    icc_after = icc_facts(received_path, after_scan)

    categories = _categories(
        before_scan,
        after_scan,
        thumb_before,
        thumb_after,
        icc_before,
        icc_after,
    )

    risk_before = _risk_view(before_scan)
    risk_after = _risk_view(after_scan)
    run_meta = _run_metadata(run)
    original_name = run_meta.get("original_received_filename")

    same_sha = before_facts["sha256"] == after_facts["sha256"]
    same_dims = before_facts["dimensions"] == after_facts["dimensions"]
    same_format = before_facts["format"].upper() == after_facts["format"].upper()
    same_size = before_facts["size_bytes"] == after_facts["size_bytes"]

    report: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL_NAME,
        "run": run_meta,
        "manifest_used": {
            "present": manifest is not None,
            "master_sha256": manifest.get("sha256") if manifest else None,
            "master_sha256_matches": (manifest.get("sha256") == before_facts["sha256"])
            if manifest
            else None,
        },
        "files": {"master": before_facts, "received": after_facts},
        "byte_identical": same_sha,
        "checks": {
            "dimensions": {
                "before": before_facts["dimensions"],
                "after": after_facts["dimensions"],
                "verdict": "KEPT" if same_dims else "CHANGED",
            },
            "size_bytes": {
                "before": before_facts["size_bytes"],
                "after": after_facts["size_bytes"],
                "delta": after_facts["size_bytes"] - before_facts["size_bytes"],
                "verdict": "KEPT" if same_size else "CHANGED",
            },
            "format": {
                "before": before_facts["format"],
                "after": after_facts["format"],
                "verdict": "KEPT" if same_format else "CHANGED",
            },
            "sha256": {
                "before": before_facts["sha256"],
                "after": after_facts["sha256"],
                "byte_identical": same_sha,
                "verdict": "KEPT" if same_sha else "CHANGED",
            },
            "jpeg_quantization": {
                "before": quant_before,
                "after": quant_after,
                "verdict": _quantization_verdict(quant_before, quant_after),
            },
        },
        "tags": {
            "counts": {
                "before_total": int(comparison.before_total),
                "after_total": int(comparison.after_total),
                "kept": len(comparison.remaining_tags),
                "changed": len(comparison.changed_tags),
                "removed": len(comparison.removed_tags),
                "added": len(comparison.introduced_tags),
            },
            "kept": list(comparison.remaining_tags),
            "changed": [
                {"tag": item.key, "before": item.before, "after": item.after}
                for item in comparison.changed_tags
            ],
            "removed": list(comparison.removed_tags),
            "added": list(comparison.introduced_tags),
            "structural_remaining": list(comparison.structural_remaining),
        },
        "thumbnail": {
            "before_present": bool(thumb_before["present"]),
            "after_present": bool(thumb_after["present"]),
            "before_tags": thumb_before["tags"],
            "after_tags": thumb_after["tags"],
            "before_structures": thumb_before["structures"],
            "after_structures": thumb_after["structures"],
            "verdict": categories["thumbnail"]["verdict"],
        },
        "icc": {
            "before_present": bool(icc_before["present"]),
            "after_present": bool(icc_after["present"]),
            "before": icc_before,
            "after": icc_after,
            "verdict": categories["icc"]["verdict"],
        },
        "received_filename": {
            "original": original_name,
            "recorded": received_path.name,
            "extension": received_path.suffix.lower(),
            "pattern": classify_filename_pattern(original_name),
            "note": FILENAME_PATTERN_NOTE,
        },
        "risk": {
            "before": risk_before,
            "after": risk_after,
            "score_drop": risk_before["score"] - risk_after["score"],
            "level_before": risk_before["level"],
            "level_after": risk_after["level"],
        },
        "categories": categories,
        "core_comparison": core,
        "interpretation": {"boundary_note": BOUNDARY_NOTE},
    }
    return report


def compare_files(
    master_path: str | Path,
    received_path: str | Path,
    manifest_path: Optional[str | Path] = None,
    run: Optional[Dict[str, Any]] = None,
    scanner: Optional[MetadataScanner] = None,
) -> Dict[str, Any]:
    """Scans both files with MetaClean and returns the measurement report."""
    master = Path(master_path)
    received = Path(received_path)
    if not master.is_file():
        raise FileNotFoundError(f"master file not found: {master}")
    if not received.is_file():
        raise FileNotFoundError(f"received file not found: {received}")

    manifest: Optional[Dict[str, Any]] = None
    if manifest_path is not None:
        manifest_file = Path(manifest_path)
        try:
            loaded = json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - surfaced as validation error
            raise ValueError(f"manifest could not be read: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ValueError("manifest must be a JSON object")
        expected = loaded.get("sha256")
        if not isinstance(expected, str) or not expected:
            raise ValueError("manifest is missing a sha256 value")
        actual = _sha256_file(master)
        if expected.lower() != actual.lower():
            raise ValueError(
                "master file SHA-256 does not match the manifest "
                f"(expected {expected}, got {actual})"
            )
        manifest = loaded

    active_scanner = scanner or MetadataScanner()
    before_scan = active_scanner.scan(master, mode="full")
    after_scan = active_scanner.scan(received, mode="full")
    return build_report(
        before_scan,
        after_scan,
        master,
        received,
        manifest=manifest,
        run=run,
    )


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------


def _md_escape(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _md_cell(text: Any) -> str:
    value = _md_escape(text)
    return f"`{value}`" if value else ""


def render_markdown(report: Dict[str, Any]) -> str:
    """Renders a deterministic human-readable Markdown report."""
    run = report.get("run", {})
    files = report["files"]
    checks = report["checks"]
    tags = report["tags"]
    risk = report["risk"]
    lines: List[str] = []
    add = lines.append

    add("# MetaClean Share Check — Measurement Report")
    add("")
    add(f"- Tool: `{report.get('tool')}` (schema {report.get('schema_version')})")
    add(f"- Run ID: `{run.get('run_id') or 'not recorded'}`")
    add(f"- Platform: `{run.get('platform') or 'not recorded'}`")
    add(f"- Mode: `{run.get('mode') or 'not recorded'}`")
    add(f"- Measured on: `{run.get('measured_on') or 'not recorded'}`")
    add(f"- App version: `{run.get('app_version') or 'not recorded'}`")
    add(f"- Quality / setting: `{run.get('quality') or 'not recorded'}`")
    add("")

    add("## Files")
    add("")
    add("| Role | Path | Dimensions | Size (bytes) | Format | SHA-256 |")
    add("| --- | --- | --- | --- | --- | --- |")
    for role in ("master", "received"):
        item = files[role]
        dims = item["dimensions"]
        add(
            "| {role} | {path} | {w}x{h} | {size} | {fmt} | `{sha}` |".format(
                role=role,
                path=_md_escape(item["path"]),
                w=dims["width"],
                h=dims["height"],
                size=item["size_bytes"],
                fmt=_md_escape(item["format"]),
                sha=item["sha256"],
            )
        )
    add("")
    add(f"- Byte-identical: **{'yes' if report['byte_identical'] else 'no'}**")
    add("")

    add("## File-level checks")
    add("")
    add("| Check | Before | After | Verdict |")
    add("| --- | --- | --- | --- |")
    dims = checks["dimensions"]
    add(
        "| Dimensions | {bw}x{bh} | {aw}x{ah} | {v} |".format(
            bw=dims["before"]["width"],
            bh=dims["before"]["height"],
            aw=dims["after"]["width"],
            ah=dims["after"]["height"],
            v=dims["verdict"],
        )
    )
    size = checks["size_bytes"]
    add(
        "| Size (bytes) | {b} | {a} (delta {d:+d}) | {v} |".format(
            b=size["before"], a=size["after"], d=size["delta"], v=size["verdict"]
        )
    )
    fmt = checks["format"]
    add(f"| Format | {_md_escape(fmt['before'])} | {_md_escape(fmt['after'])} | {fmt['verdict']} |")
    sha = checks["sha256"]
    add(f"| SHA-256 | `{sha['before']}` | `{sha['after']}` | {sha['verdict']} |")
    quant = checks["jpeg_quantization"]
    qb = quant["before"]
    qa = quant["after"]
    add(
        "| JPEG quantization fingerprint | {b} | {a} | {v} |".format(
            b=f"`{qb['fingerprint']}` ({qb['table_count']} tables)"
            if qb["applicable"]
            else "not applicable",
            a=f"`{qa['fingerprint']}` ({qa['table_count']} tables)"
            if qa["applicable"]
            else "not applicable",
            v=quant["verdict"],
        )
    )
    add("")

    add("## Metadata tags")
    add("")
    counts = tags["counts"]
    add(
        "- Tags before: {bt}; after: {at}".format(
            bt=counts["before_total"], at=counts["after_total"]
        )
    )
    add(
        "- KEPT: {k}; CHANGED: {c}; REMOVED: {r}; ADDED: {a}".format(
            k=counts["kept"],
            c=counts["changed"],
            r=counts["removed"],
            a=counts["added"],
        )
    )
    add(
        "- Structural/container tags shared unchanged: {n}".format(
            n=len(tags.get("structural_remaining", []))
        )
    )
    add("")

    add(f"### KEPT ({counts['kept']})")
    add("")
    if tags["kept"]:
        for key in tags["kept"]:
            add(f"- `{key}`")
    else:
        add("- (none)")
    add("")

    add(f"### CHANGED ({counts['changed']})")
    add("")
    if tags["changed"]:
        add("| Tag | Before | After |")
        add("| --- | --- | --- |")
        for item in tags["changed"]:
            add(
                "| {tag} | {before} | {after} |".format(
                    tag=_md_cell(item["tag"]),
                    before=_md_cell(item["before"]),
                    after=_md_cell(item["after"]),
                )
            )
    else:
        add("- (none)")
    add("")

    add(f"### REMOVED ({counts['removed']})")
    add("")
    if tags["removed"]:
        for key in tags["removed"]:
            add(f"- `{key}`")
    else:
        add("- (none)")
    add("")

    add(f"### ADDED ({counts['added']})")
    add("")
    if tags["added"]:
        for key in tags["added"]:
            add(f"- `{key}`")
    else:
        add("- (none)")
    add("")

    add("## Thumbnail, ICC profile, and filename")
    add("")
    thumb = report["thumbnail"]
    add(
        "- Embedded thumbnail: before={b}, after={a}, verdict=**{v}**".format(
            b="present" if thumb["before_present"] else "absent",
            a="present" if thumb["after_present"] else "absent",
            v=thumb["verdict"],
        )
    )
    icc = report["icc"]
    icc_before_text = icc["before"].get("sha256") or "n/a"
    icc_after_text = icc["after"].get("sha256") or "n/a"
    add(
        "- ICC profile: before={b} (sha `{bs}`), after={a} (sha `{as_}`), verdict=**{v}**".format(
            b="present" if icc["before"]["present"] else "absent",
            a="present" if icc["after"]["present"] else "absent",
            bs=icc_before_text,
            as_=icc_after_text,
            v=icc["verdict"],
        )
    )
    fn = report["received_filename"]
    add(
        "- Received filename: recorded as `{rec}`; original name `{orig}`; "
        "extension `{ext}`; pattern `{pat}`".format(
            rec=fn["recorded"],
            orig=fn.get("original") or "not recorded",
            ext=fn["extension"],
            pat=fn["pattern"],
        )
    )
    add(f"  - {fn['note']}")
    add("")

    add("## Privacy risk (MetaClean rule-based score)")
    add("")
    add(
        "- Before: {bs} / 100 ({bl})".format(
            bs=risk["before"]["score"], bl=risk["before"]["level"]
        )
    )
    add(
        "- After: {as_} / 100 ({al})".format(
            as_=risk["after"]["score"], al=risk["after"]["level"]
        )
    )
    add(f"- Score drop (before - after): {risk['score_drop']}")
    add("")

    add("## Per-category verdicts")
    add("")
    add("| Category | Verdict | Before tags | After tags |")
    add("| --- | --- | --- | --- |")
    for name in CATEGORY_ORDER:
        item = report["categories"][name]
        add(
            "| {label} | {v} | {b} | {a} |".format(
                label=_md_escape(item["label"]),
                v=item["verdict"],
                b=item.get("before_tags", 0),
                a=item.get("after_tags", 0),
            )
        )
    add("")

    add("## Interpretation boundary")
    add("")
    add(report["interpretation"]["boundary_note"])
    add("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _output_path(raw: str) -> Optional[Path]:
    if raw == "-":
        return None
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = SCRIPT_DIR / candidate
    candidate = candidate.resolve()
    try:
        candidate.relative_to(SCRIPT_DIR.resolve())
    except ValueError as exc:
        raise ValueError(
            "Phase 1 outputs must stay inside experiments/share-check/ "
            f"(refused: {candidate})"
        ) from exc
    candidate.parent.mkdir(parents=True, exist_ok=True)
    return candidate


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compare MetaClean's synthetic master image against a file actually "
            "received from a platform/mode. Reports only observed differences."
        )
    )
    parser.add_argument("--master", required=True, help="Path to master.jpg")
    parser.add_argument(
        "--manifest", required=True, help="Path to master_manifest.json"
    )
    parser.add_argument("--received", required=True, help="Path to received file")
    parser.add_argument("--run-id", required=True, help="Run ID from PROTOCOL.md")
    parser.add_argument("--platform", required=True, help="Platform label")
    parser.add_argument("--mode", required=True, help="Platform mode/setting label")
    parser.add_argument("--measured-on", default=None, help="Measurement date (YYYY-MM-DD)")
    parser.add_argument("--app-version", default=None, help="Recorded app version")
    parser.add_argument("--quality", default=None, help="Recorded quality/setting")
    parser.add_argument(
        "--original-received-name",
        default=None,
        help="Original filename shown before saving into received/<run-id>.<ext>",
    )
    parser.add_argument(
        "--notes", default=None, help="Optional free-text note for the run record"
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="JSON report path inside experiments/share-check/, or '-' for stdout",
    )
    parser.add_argument(
        "--markdown-out",
        default=None,
        help="Markdown report path inside experiments/share-check/, or '-' for stdout",
    )
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    run = {
        "run_id": args.run_id,
        "platform": args.platform,
        "mode": args.mode,
        "measured_on": args.measured_on,
        "app_version": args.app_version,
        "quality": args.quality,
        "original_received_filename": args.original_received_name,
        "notes": args.notes,
    }
    try:
        report = compare_files(
            args.master,
            args.received,
            manifest_path=args.manifest,
            run=run,
        )
        markdown = render_markdown(report)
        json_text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        json_path = _output_path(args.json_out) if args.json_out else None
        md_path = _output_path(args.markdown_out) if args.markdown_out else None
    except (ValueError, FileNotFoundError) as exc:
        print(f"share-check compare error: {exc}", file=sys.stderr)
        return 2

    wrote_any = False
    if json_path is not None:
        json_path.write_text(json_text, encoding="utf-8")
        wrote_any = True
    if md_path is not None:
        md_path.write_text(markdown, encoding="utf-8")
        wrote_any = True
    if args.json_out == "-":
        sys.stdout.write(json_text)
        wrote_any = True
    if args.markdown_out == "-":
        sys.stdout.write(markdown)
        wrote_any = True
    if not wrote_any:
        sys.stdout.write(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
