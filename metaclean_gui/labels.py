"""Human-readable labels shared by the desktop pages.

These are presentation strings only.  All classifications, scores and outcomes
come from the MetaClean backend.
"""

from __future__ import annotations

from typing import Dict

from modules.metadata_verifier import VerificationOutcome

CATEGORY_LABELS: Dict[str, str] = {
    "gps": "GPS Location",
    "date": "Timestamps",
    "device": "Camera & Device",
    "author": "Author & Identity",
    "copyright": "Copyright & Rights",
    "comments": "Comments & Text",
    "exif": "EXIF Block",
    "iptc": "IPTC Block",
    "xmp": "XMP Block",
    "software": "Software & Editing",
    "identifiers": "Unique Identifiers",
    "thumbnail": "Thumbnails & Previews",
    "makernotes": "MakerNotes",
    "informational": "Informational",
}

PROFILE_LABELS: Dict[str, str] = {
    "basic": "Basic privacy cleanup",
    "location": "Location removal",
    "personal": "Personal information removal",
    "maximum": "Maximum metadata cleanup",
    "custom": "Custom category removal",
}

SCAN_MODE_LABELS: Dict[str, str] = {
    "standard": "Standard",
    "deep": "Deep",
    "privacy": "Privacy-focused",
    "full": "Full / exhaustive",
}


def category_label(key: str) -> str:
    return CATEGORY_LABELS.get(key, key.replace("_", " ").title())


def category_description(key: str, descriptions: Dict[str, object]) -> str:
    value = descriptions.get(key)
    if isinstance(value, dict):
        return str(value.get("description") or "")
    return str(value or "")


def risk_label(level: str) -> str:
    value = (level or "").upper()
    return {
        "CRITICAL": "Critical",
        "HIGH": "High",
        "MEDIUM": "Medium",
        "LOW": "Low",
        "INFORMATIONAL": "Informational",
    }.get(value, value.title() or "Unknown")


def outcome_badge_level(outcome: VerificationOutcome | str) -> str:
    value = getattr(outcome, "value", str(outcome))
    if value == VerificationOutcome.VERIFIED_CLEAN.value:
        return "CLEAN"
    if value == VerificationOutcome.PARTIALLY_CLEANED.value:
        return "WARNING"
    if value == VerificationOutcome.SENSITIVE_DATA_REMAINS.value:
        return "DANGER"
    return "DANGER"


def outcome_is_verified_clean(outcome: VerificationOutcome | str) -> bool:
    """The only function in the GUI allowed to assert a clean result."""
    value = getattr(outcome, "value", str(outcome))
    return value == VerificationOutcome.VERIFIED_CLEAN.value


def outcome_headline(outcome: VerificationOutcome | str) -> str:
    value = getattr(outcome, "value", str(outcome))
    if value == VerificationOutcome.VERIFIED_CLEAN.value:
        return "VERIFIED CLEAN"
    if value == VerificationOutcome.PARTIALLY_CLEANED.value:
        return "NOT VERIFIED CLEAN — partially cleaned"
    if value == VerificationOutcome.SENSITIVE_DATA_REMAINS.value:
        return "NOT VERIFIED CLEAN — sensitive data remains"
    return "NOT VERIFIED CLEAN — verification failed"


def verification_status_level(status: str) -> str:
    return {
        "PASS": "CLEAN",
        "WARNING": "WARNING",
        "INCOMPLETE": "WARNING",
        "FAIL": "DANGER",
    }.get((status or "").upper(), "NEUTRAL")


def human_bytes(value: int | None) -> str:
    number = float(value or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(number) < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(number):,} B"
            return f"{number:,.1f} {unit}"
        number /= 1024.0
    return f"{int(value or 0):,} B"
