"""Versioned, measurement-backed platform profiles for Share Check.

A profile may describe what happens to metadata after an image is sent through
a platform and mode **only** when a recorded VALID run exists in
``experiments/share-check/RESULTS.md``.  Every profile that has not been
measured ships with the exact status ``"not measured yet"`` and makes no
category claims.

The measurement protocol and the results table are the single source of truth.
This module never infers platform behaviour from documentation, expectations,
or assumptions; :func:`validate_profile_claims` rejects any claim that is not
backed by a VALID measurement row (and, when supplied, the measured comparison
report for that run).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

PROFILE_SCHEMA_VERSION = "2026.12.1"

UNMEASURED_STATUS = "not measured yet"
MEASURED_STATUS = "measured"

CATEGORY_ORDER: Tuple[str, ...] = (
    "gps",
    "identity",
    "device",
    "timestamps",
    "descriptive",
    "thumbnail",
    "icc",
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

# Observed behaviour of one measured category in the received file.
CATEGORY_OUTCOMES: Tuple[str, ...] = (
    "survived",
    "stripped",
    "altered",
    "not present",
)

# Measurement-protocol row values -> profile category outcomes.
_VERDICT_TO_OUTCOME: Dict[str, str] = {
    "KEPT": "survived",
    "SURVIVED": "survived",
    "REMOVED": "stripped",
    "STRIPPED": "stripped",
    "CHANGED": "altered",
    "ADDED": "altered",
    "ALTERED": "altered",
    "NOT PRESENT": "not present",
    "NOT_PRESENT": "not present",
}

PLATFORMS: Dict[str, str] = {
    "whatsapp": "WhatsApp",
    "telegram": "Telegram",
    "facebook": "Facebook",
}

MODE_CHOICES: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "whatsapp": (
        ("photo", "Photo"),
        ("hd", "HD Photo"),
        ("document", "Document"),
    ),
    "telegram": (
        ("photo", "Photo"),
        ("file", "File"),
    ),
    "facebook": (
        ("post", "Post"),
        ("messenger", "Messenger photo"),
    ),
}

# Internal profile specifications: (platform_key, mode_key, platform display,
# mode display, protocol run ID from PROTOCOL.md when one is defined).
_PROFILE_SPECS: Tuple[Tuple[str, str, str, str, str], ...] = (
    ("whatsapp", "photo", "WhatsApp", "Photo", "wa-photo-01"),
    ("whatsapp", "hd", "WhatsApp", "HD Photo", "wa-hd-01"),
    ("whatsapp", "document", "WhatsApp", "Document", "wa-doc-01"),
    ("telegram", "photo", "Telegram", "Photo", "tg-photo-01"),
    ("telegram", "file", "Telegram", "File", "tg-file-01"),
    ("facebook", "post", "Facebook", "Post", "fb-post-01"),
    ("facebook", "messenger", "Facebook Messenger", "Photo", "fb-msg-01"),
)


@dataclass(frozen=True)
class PlatformProfile:
    """One measured (or explicitly unmeasured) platform + mode profile."""

    key: str
    platform_key: str
    platform: str
    mode_key: str
    mode: str
    status: str = UNMEASURED_STATUS
    measured_on: Optional[str] = None
    run_ids: Tuple[str, ...] = ()
    categories: Dict[str, str] = field(default_factory=dict)
    resize_notes: str = ""
    recompression_notes: str = ""

    @property
    def measured(self) -> bool:
        return self.status == MEASURED_STATUS

    @property
    def display_name(self) -> str:
        return f"{self.platform} · {self.mode}"


def _alias_mode(platform_key: str, mode: str) -> str:
    text = (mode or "").strip().lower().replace("_", "-")
    aliases = {
        "hd-photo": "hd",
        "hd-photo-": "hd",
        "messenger-photo": "messenger",
        "messenger-photo-": "messenger",
    }
    text = aliases.get(text, text)
    if platform_key == "whatsapp" and text == "doc":
        return "document"
    return text


def platform_choices() -> List[Tuple[str, str]]:
    """Platform identifiers and display names for selectors."""
    return [(key, PLATFORMS[key]) for key in PLATFORMS]


def profile_key_for(platform: str, mode: str) -> Optional[str]:
    """Returns the canonical profile key for a platform/mode pair, if any."""
    platform_key = (platform or "").strip().lower()
    if platform_key not in PLATFORMS:
        return None
    mode_key = _alias_mode(platform_key, mode)
    valid_modes = {key for key, _label in MODE_CHOICES[platform_key]}
    if mode_key not in valid_modes:
        return None
    return f"{platform_key}-{mode_key}"


def mode_choices(platform_key: str) -> List[Tuple[str, str]]:
    """Mode identifiers and display labels for one platform."""
    key = (platform_key or "").strip().lower()
    return list(MODE_CHOICES.get(key, ()))


def _build_builtin_profiles() -> Tuple[PlatformProfile, ...]:
    profiles: List[PlatformProfile] = []
    for platform_key, mode_key, platform_name, mode_name, _protocol_run in _PROFILE_SPECS:
        profiles.append(
            PlatformProfile(
                key=f"{platform_key}-{mode_key}",
                platform_key=platform_key,
                platform=platform_name,
                mode_key=mode_key,
                mode=mode_name,
                status=UNMEASURED_STATUS,
            )
        )
    return tuple(profiles)


BUILTIN_PROFILES: Tuple[PlatformProfile, ...] = _build_builtin_profiles()


def list_platform_profiles() -> Tuple[PlatformProfile, ...]:
    """All shipped platform/mode profiles."""
    return BUILTIN_PROFILES


def resolve_profile(platform: str, mode: str) -> Optional[PlatformProfile]:
    """Looks up a profile by platform and mode; returns None if unknown."""
    profile_key = profile_key_for(platform, mode)
    if profile_key is None:
        return None
    for profile in BUILTIN_PROFILES:
        if profile.key == profile_key:
            return profile
    return None


def profile_to_dict(profile: PlatformProfile) -> Dict[str, object]:
    """Serializes a profile for CLI JSON output or embedding in assessments."""
    return {
        "profile_version": PROFILE_SCHEMA_VERSION,
        "key": profile.key,
        "platform_key": profile.platform_key,
        "platform": profile.platform,
        "mode_key": profile.mode_key,
        "mode": profile.mode,
        "status": profile.status,
        "measured": profile.measured,
        "measured_on": profile.measured_on,
        "run_ids": list(profile.run_ids),
        "categories": dict(profile.categories),
        "resize_notes": profile.resize_notes,
        "recompression_notes": profile.recompression_notes,
    }


def describe_profiles() -> List[Dict[str, object]]:
    """Serializable description of every shipped profile."""
    return [profile_to_dict(profile) for profile in BUILTIN_PROFILES]


# ---------------------------------------------------------------------------
# RESULTS.md parsing + honesty guard
# ---------------------------------------------------------------------------
def parse_results_rows(results_markdown: str) -> List[Dict[str, str]]:
    """Parses rows from the ``## Measurements`` table in RESULTS.md.

    Only the Measurements table is parsed; the planned-run checklist and the
    invalid-attempts table are deliberately ignored so they can never be read
    as measured results.
    """
    rows: List[Dict[str, str]] = []
    in_measurements = False
    headers: Optional[List[str]] = None
    for raw_line in (results_markdown or "").splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            heading = line[3:].strip().lower()
            in_measurements = heading == "measurements"
            headers = None
            continue
        if not in_measurements:
            continue
        if not line.startswith("|"):
            if headers is not None:
                break
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if headers is None:
            headers = [cell.lower() for cell in cells]
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        if not any(cells):
            continue
        row = {headers[i]: (cells[i] if i < len(cells) else "") for i in range(len(headers))}
        rows.append(row)
    return rows


def _row_platform_key(value: str) -> str:
    text = (value or "").strip().lower()
    if "messenger" in text:
        return "facebook"
    if "whatsapp" in text:
        return "whatsapp"
    if "telegram" in text:
        return "telegram"
    if "facebook" in text or text == "meta":
        return "facebook"
    return text


def _row_mode_key(platform_key: str, value: str) -> str:
    text = (value or "").strip().lower().replace("_", " ").replace("-", " ")
    if "messenger" in text:
        return "messenger"
    if platform_key == "whatsapp":
        if "document" in text or text == "doc":
            return "document"
        if "hd" in text.split():
            return "hd"
        if "photo" in text:
            return "photo"
    elif platform_key == "telegram":
        if "file" in text:
            return "file"
        if "photo" in text:
            return "photo"
    elif platform_key == "facebook":
        if "post" in text:
            return "post"
        if "messenger" in text:
            return "messenger"
    return text


def _normalize_outcome(value: str) -> str:
    return (value or "").strip().lower().replace("_", " ")


def load_report_verdicts(
    results_markdown: str, reports_dir: Optional[Path] = None
) -> Dict[str, Dict[str, str]]:
    """Loads compare.py category verdicts for VALID rows that reference reports.

    ``RESULTS.md`` only records that a report exists; the category claims
    themselves live in the generated ``reports/<run-id>.json`` files.  This
    helper reads those reports so :func:`validate_profile_claims` can verify
    every encoded category outcome against the measured data instead of trying
    to parse prose.
    """
    directory = Path(reports_dir) if reports_dir is not None else default_reports_dir()
    verdicts: Dict[str, Dict[str, str]] = {}
    for row in parse_results_rows(results_markdown):
        run_id = (row.get("run id") or "").strip()
        if not run_id or (row.get("status") or "").strip().upper() != "VALID":
            continue
        candidates: List[Path] = [directory / f"{run_id}.json"]
        report_cell = (row.get("report") or "").strip()
        if report_cell:
            # The report cell may contain one or more paths.  Keep only JSON
            # references, and resolve relative paths against the repository's
            # experiments folder when needed.
            for token in report_cell.replace(",", " ").split():
                cleaned = token.strip("`'\"")
                if cleaned.lower().endswith(".json"):
                    candidate = Path(cleaned)
                    if not candidate.is_absolute():
                        candidate = default_results_path().parent.parent.parent / candidate
                    candidates.append(candidate)
        for path in candidates:
            if not path.is_file():
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            categories = payload.get("categories")
            if not isinstance(categories, dict):
                continue
            extracted: Dict[str, str] = {}
            for category, entry in categories.items():
                if isinstance(entry, dict) and isinstance(entry.get("verdict"), str):
                    extracted[str(category)] = str(entry["verdict"]).upper()
            if extracted:
                verdicts[run_id] = extracted
                break
    return verdicts


def validate_profile_claims(
    profiles: Sequence[PlatformProfile],
    results_markdown: str,
    report_verdicts: Optional[Mapping[str, Mapping[str, str]]] = None,
) -> List[str]:
    """Returns a list of honesty violations for the supplied profiles.

    Rules:
    * An ``unmeasured`` profile must not carry a date, run IDs, category
      claims or resize/recompression notes.
    * A ``measured`` profile must cite at least one VALID run from the
      ``## Measurements`` table whose platform/mode match the profile, date
      match the cited rows, and record at least one category observation.
    * When ``report_verdicts`` is supplied (run ID -> category -> compare.py
      verdict), every claimed category outcome must match the measured report.
    """
    violations: List[str] = []
    rows = parse_results_rows(results_markdown)
    valid_rows: Dict[str, Dict[str, str]] = {}
    for row in rows:
        run_id = (row.get("run id") or "").strip()
        if not run_id:
            continue
        if (row.get("status") or "").strip().upper() == "VALID":
            valid_rows[run_id] = row

    for profile in profiles:
        label = profile.key or "<unnamed profile>"
        if profile.status not in (UNMEASURED_STATUS, MEASURED_STATUS):
            violations.append(
                f"{label}: invalid status {profile.status!r}; expected "
                f"{UNMEASURED_STATUS!r} or {MEASURED_STATUS!r}"
            )
            continue

        normalized_categories: Dict[str, str] = {}
        for category, outcome in profile.categories.items():
            if category not in CATEGORY_ORDER:
                violations.append(f"{label}: unknown category {category!r}")
                continue
            normalized = _normalize_outcome(outcome)
            if normalized not in CATEGORY_OUTCOMES:
                violations.append(
                    f"{label}: category {category!r} has invalid outcome {outcome!r}"
                )
                continue
            normalized_categories[category] = normalized

        if profile.status == UNMEASURED_STATUS:
            if profile.measured_on:
                violations.append(f"{label}: unmeasured profile must not carry measured_on")
            if profile.run_ids:
                violations.append(f"{label}: unmeasured profile must not cite run_ids")
            if profile.categories:
                violations.append(
                    f"{label}: unmeasured profile must not make category claims"
                )
            if profile.resize_notes or profile.recompression_notes:
                violations.append(
                    f"{label}: unmeasured profile must not make resize/recompression claims"
                )
            continue

        # Measured profile checks.
        if not profile.measured_on:
            violations.append(f"{label}: measured profile requires measured_on")
        if not profile.run_ids:
            violations.append(f"{label}: measured profile requires at least one run_id")
        if not normalized_categories:
            violations.append(
                f"{label}: measured profile requires at least one category observation"
            )

        cited_dates: List[str] = []
        for run_id in profile.run_ids:
            row = valid_rows.get(run_id)
            if row is None:
                violations.append(
                    f"{label}: cites run {run_id!r}, which is not a VALID row in RESULTS.md"
                )
                continue
            row_platform = _row_platform_key(row.get("platform", ""))
            row_mode = _row_mode_key(
                row_platform, row.get("mode / setting") or row.get("mode/setting") or ""
            )
            if row_platform != profile.platform_key or row_mode != profile.mode_key:
                violations.append(
                    f"{label}: run {run_id!r} measured {row_platform}/{row_mode}, "
                    f"not {profile.platform_key}/{profile.mode_key}"
                )
            date_value = (row.get("date") or "").strip()
            if date_value:
                cited_dates.append(date_value)
            if report_verdicts is not None:
                report = report_verdicts.get(run_id)
                if report is None:
                    violations.append(
                        f"{label}: run {run_id!r} has no measured report verdicts supplied"
                    )
                    continue
                for category, claim in normalized_categories.items():
                    measured = report.get(category)
                    if measured is None:
                        violations.append(
                            f"{label}: report for {run_id!r} has no measured {category!r} result"
                        )
                        continue
                    expected = _VERDICT_TO_OUTCOME.get(str(measured).strip().upper())
                    if expected is None:
                        expected = _normalize_outcome(str(measured))
                    if expected != claim:
                        violations.append(
                            f"{label}: claims {category} is {claim!r}, but report "
                            f"{run_id!r} measured {measured!r}"
                        )
        if profile.measured_on and cited_dates:
            if profile.measured_on not in cited_dates:
                violations.append(
                    f"{label}: measured_on {profile.measured_on!r} does not match the "
                    f"cited measurement date(s) {', '.join(cited_dates)}"
                )
    return violations


def default_results_path() -> Path:
    return (
        Path(__file__).resolve().parents[1]
        / "experiments"
        / "share-check"
        / "RESULTS.md"
    )


def default_reports_dir() -> Path:
    return default_results_path().parent / "reports"


def audit_builtin_profiles(
    results_markdown: Optional[str] = None,
    report_verdicts: Optional[Mapping[str, Mapping[str, str]]] = None,
    reports_dir: Optional[Path] = None,
) -> List[str]:
    """Audits the shipped profiles against RESULTS.md and measured reports.

    When ``report_verdicts`` is omitted the generated reports directory is read
    so that any measured profile must match the actual compare.py verdicts.
    """
    text = results_markdown
    if text is None:
        path = default_results_path()
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
    verdicts = report_verdicts
    if verdicts is None:
        verdicts = load_report_verdicts(text, reports_dir=reports_dir)
    # Only require report-backed verdicts when RESULTS.md actually contains a
    # VALID measurement row; an empty table keeps unmeasured profiles valid.
    return validate_profile_claims(BUILTIN_PROFILES, text, verdicts)
