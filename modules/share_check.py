"""Local, read-only Share Check assessment and safe-copy preparation.

Share Check answers two questions without any network access:

1. What sensitive metadata is in this image, and what is the selected
   platform/mode profile **measured** to do with it?
2. Can MetaClean prepare a separate safe copy with the ``maximum`` profile and
   independently verify it, leaving the original untouched?

The honesty boundary lives in :mod:`modules.share_check_profiles`: a platform
profile without a recorded valid run in ``experiments/share-check/RESULTS.md``
is displayed as ``"not measured yet"`` and never receives a guessed prediction.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from modules.metadata_remover import MetadataRemover
from modules.metadata_scanner import MetadataScanner, ScanResult
from modules.metadata_verifier import (
    MetadataVerifier,
    VerificationReport,
    VerificationState,
)
from modules.privacy_analyzer import RiskAssessmentItem, RiskLevel
from modules.share_check_profiles import (
    CATEGORY_LABELS,
    CATEGORY_ORDER,
    PlatformProfile,
    UNMEASURED_STATUS,
    list_platform_profiles,
    profile_to_dict,
    resolve_profile,
)

UNMEASURED_VERDICT = (
    "Platform behavior not measured yet — do not rely on the platform to strip "
    "this; prepare a safe copy."
)

COPY_RULES: Tuple[str, ...] = (
    "Platform stripping is never guaranteed.",
    "Metadata stripped by a platform cannot be recovered from the received copy; "
    "cleaning before sending is the protection.",
    "The privacy score is an additive heuristic, not a probability.",
)

MASKED_VALUE = "[MASKED]"

SAFE_COPY_VERIFIED_CLEAN = "VERIFIED CLEAN"
SAFE_COPY_RESIDUAL_RISK = "RESIDUAL RISK"
SAFE_COPY_UNVERIFIED = "UNVERIFIED"


class ShareCheckError(Exception):
    """Raised when Share Check cannot complete a local assessment."""


@dataclass(frozen=True)
class SensitiveFinding:
    tag_name: str
    risk_level: str
    category: str
    value_preview: str = MASKED_VALUE


@dataclass(frozen=True)
class SensitiveCategory:
    key: str
    label: str
    count: int
    highest_risk: str
    findings: Tuple[SensitiveFinding, ...] = ()


@dataclass(frozen=True)
class ReceiverExposure:
    category: str
    label: str
    behavior: str
    prediction: str
    basis: str


@dataclass
class ShareAssessment:
    image_path: Path
    profile: PlatformProfile
    scanner_backend: str
    scan_mode: str
    privacy_score: int
    overall_risk: str
    sensitive_categories: List[SensitiveCategory]
    total_sensitive: int
    verdict: str
    measured_profile: bool
    receiver_exposures: List[ReceiverExposure]
    values_masked: bool = True
    inspection_complete: bool = True
    limitations: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    copy_rules: Tuple[str, ...] = COPY_RULES


@dataclass
class SafeCopyResult:
    source_path: Path
    output_path: Optional[Path]
    state: str
    reason: str
    original_unchanged: bool
    original_sha256: Optional[str]
    output_sha256: Optional[str] = None
    output_created: bool = False
    success: bool = False
    verification_state: Optional[str] = None
    residual_reasons: List[str] = field(default_factory=list)
    remaining_sensitive: List[Dict[str, str]] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    removal_success: bool = False
    method_used: str = ""
    bytes_saved: int = 0
    profile: str = "maximum"
    verification: Optional[VerificationReport] = None


# ---------------------------------------------------------------------------
# Category mapping (sensitive privacy findings -> Share Check categories)
# ---------------------------------------------------------------------------
_ANALYZER_CATEGORY_TO_SHARE: Dict[str, str] = {
    "gps": "gps",
    "gps_coordinates": "gps",
    "gps_other": "gps",
    "date": "timestamps",
    "timestamp": "timestamps",
    "device": "device",
    "software": "device",
    "makernotes": "device",
    "author": "identity",
    "copyright": "identity",
    "identifiers": "identity",
    "identifier": "identity",
    "contact": "identity",
    "person": "identity",
    "person_region": "identity",
    "urls": "identity",
    "url": "identity",
    "comments": "descriptive",
    "thumbnail": "thumbnail",
}


def _share_category_for_item(item: RiskAssessmentItem) -> str:
    raw = str(getattr(item, "category", "") or "").strip().lower()
    share = _ANALYZER_CATEGORY_TO_SHARE.get(raw)
    if share:
        return share
    # Fall back to the analyzer's own category name rather than silently
    # dropping a sensitive finding.
    return raw or "other"


def _category_label(key: str) -> str:
    if key in CATEGORY_LABELS:
        return CATEGORY_LABELS[key]
    return key.replace("_", " ").title()


def _risk_value(level: Any) -> str:
    return str(getattr(level, "value", level))


def _risk_priority(level: str) -> int:
    try:
        return RiskLevel(level).priority
    except Exception:
        return 0


def _build_sensitive_categories(
    items: Sequence[RiskAssessmentItem],
) -> List[SensitiveCategory]:
    grouped: Dict[str, List[RiskAssessmentItem]] = {}
    for item in items:
        if not getattr(item, "is_sensitive", False):
            continue
        grouped.setdefault(_share_category_for_item(item), []).append(item)

    ordered_keys = [key for key in CATEGORY_ORDER if key in grouped]
    ordered_keys.extend(sorted(key for key in grouped if key not in ordered_keys))

    categories: List[SensitiveCategory] = []
    for key in ordered_keys:
        group = grouped[key]
        sorted_items = sorted(
            group,
            key=lambda item: (-_risk_priority(_risk_value(item.risk_level)), item.tag_name),
        )
        highest = sorted_items[0].risk_level
        findings = tuple(
            SensitiveFinding(
                tag_name=item.tag_name,
                risk_level=_risk_value(item.risk_level),
                category=key,
                value_preview=MASKED_VALUE,
            )
            for item in sorted_items
        )
        categories.append(
            SensitiveCategory(
                key=key,
                label=_category_label(key),
                count=len(sorted_items),
                highest_risk=_risk_value(highest),
                findings=findings,
            )
        )
    return categories


# ---------------------------------------------------------------------------
# Assessment
# ---------------------------------------------------------------------------
def _measured_verdict(profile: PlatformProfile) -> str:
    run_list = ", ".join(profile.run_ids) or "unknown run"
    label = "run" if len(profile.run_ids) == 1 else "runs"
    return (
        f"Measured on {profile.measured_on} ({label} {run_list}): platform behavior "
        "is predicted only for the categories observed in those recorded runs. "
        "Platform stripping is never guaranteed; prepare a safe copy if you need certainty."
    )


def _receiver_exposures(
    categories: Sequence[SensitiveCategory], profile: PlatformProfile
) -> List[ReceiverExposure]:
    if not profile.measured:
        return []
    run_list = ", ".join(profile.run_ids) or "unknown run"
    basis = f"Measured on {profile.measured_on} (run {run_list})"
    exposures: List[ReceiverExposure] = []
    for category in categories:
        behavior = profile.categories.get(category.key)
        if behavior is None:
            normalized = "unknown"
            prediction = (
                "Not measured for this category in the recorded run(s); do not rely "
                "on the platform to strip it."
            )
        else:
            normalized = str(behavior).strip().lower()
            prediction = {
                "survived": "Measured to survive in the received copy.",
                "stripped": "Measured to be stripped by the platform.",
                "altered": "Measured to be altered or re-encoded by the platform.",
                "not present": "Not present in the measured master image.",
            }.get(normalized, "Measured behavior is recorded as unknown.")
        exposures.append(
            ReceiverExposure(
                category=category.key,
                label=category.label,
                behavior=normalized,
                prediction=prediction,
                basis=basis,
            )
        )
    return exposures


def assess_scan(scan: ScanResult, profile: PlatformProfile) -> ShareAssessment:
    """Builds the local Share Check assessment from an existing scan."""
    if not scan.validation.is_valid:
        details = "; ".join(scan.validation.errors) or "image validation failed"
        raise ShareCheckError(f"Image validation failed: {details}")

    report = scan.privacy_report
    items = list(report.items) if report is not None else []
    categories = _build_sensitive_categories(items)
    total_sensitive = sum(1 for item in items if getattr(item, "is_sensitive", False))
    score = int(report.risk_score) if report is not None else 0
    overall = _risk_value(report.overall_risk) if report is not None else "UNKNOWN"

    if profile.measured:
        verdict = _measured_verdict(profile)
        measured_profile = True
    else:
        verdict = UNMEASURED_VERDICT
        measured_profile = False

    limitations = list(scan.limitations)
    if not scan.inspection_complete:
        note = (
            "Inspection was incomplete with the available backend, so this "
            "assessment may not list every embedded field."
        )
        if note not in limitations:
            limitations.append(note)

    return ShareAssessment(
        image_path=Path(scan.file_path),
        profile=profile,
        scanner_backend=scan.scanner_backend,
        scan_mode=scan.mode,
        privacy_score=score,
        overall_risk=overall,
        sensitive_categories=categories,
        total_sensitive=total_sensitive,
        verdict=verdict,
        measured_profile=measured_profile,
        receiver_exposures=_receiver_exposures(categories, profile),
        values_masked=True,
        inspection_complete=bool(scan.inspection_complete),
        limitations=limitations,
        warnings=list(scan.warnings),
    )


def assess_image(
    image_path: str | Path,
    platform: str,
    mode: str,
    scan_mode: str = "standard",
) -> ShareAssessment:
    """Scans locally and assesses the image for one platform/mode profile."""
    profile = resolve_profile(platform, mode)
    if profile is None:
        valid_modes: List[str] = []
        for candidate in list_platform_profiles():
            if candidate.platform_key == str(platform).strip().lower():
                valid_modes.append(candidate.mode_key)
        hint = f" Valid modes: {', '.join(valid_modes)}." if valid_modes else ""
        raise ShareCheckError(
            f"Unknown platform/mode combination: {platform!r}/{mode!r}.{hint}"
        )
    try:
        scan = MetadataScanner().scan(Path(image_path), mode=scan_mode)
    except Exception as exc:  # validation/scanner errors surface as assessment errors
        raise ShareCheckError(str(exc)) from exc
    return assess_scan(scan, profile)


def assessment_to_dict(assessment: ShareAssessment) -> Dict[str, Any]:
    """Serializable, masked-by-default representation of an assessment."""
    return {
        "image": str(assessment.image_path),
        "profile": profile_to_dict(assessment.profile),
        "profile_status": assessment.profile.status,
        "measured_profile": assessment.measured_profile,
        "scanner_backend": assessment.scanner_backend,
        "scan_mode": assessment.scan_mode,
        "inspection_complete": assessment.inspection_complete,
        "privacy_score": assessment.privacy_score,
        "overall_risk": assessment.overall_risk,
        "values_masked": assessment.values_masked,
        "total_sensitive": assessment.total_sensitive,
        "sensitive_categories": [
            {
                "key": category.key,
                "label": category.label,
                "count": category.count,
                "highest_risk": category.highest_risk,
                "findings": [
                    {
                        "tag_name": finding.tag_name,
                        "risk_level": finding.risk_level,
                        "category": finding.category,
                        "value_preview": finding.value_preview,
                    }
                    for finding in category.findings
                ],
            }
            for category in assessment.sensitive_categories
        ],
        "verdict": assessment.verdict,
        "receiver_exposures": [
            {
                "category": exposure.category,
                "label": exposure.label,
                "behavior": exposure.behavior,
                "prediction": exposure.prediction,
                "basis": exposure.basis,
            }
            for exposure in assessment.receiver_exposures
        ],
        "limitations": list(assessment.limitations),
        "warnings": list(assessment.warnings),
        "copy_rules": list(assessment.copy_rules),
    }


# ---------------------------------------------------------------------------
# Safe copy
# ---------------------------------------------------------------------------
def _sha256_file(path: Path) -> Optional[str]:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _unique_safe_copy_path(source: Path, output_dir: Optional[str | Path]) -> Path:
    parent = Path(output_dir) if output_dir else source.parent
    if parent.exists() and not parent.is_dir():
        raise ShareCheckError(
            "The safe-copy output path exists and is not a directory."
        )
    parent.mkdir(parents=True, exist_ok=True)
    candidate = parent / f"{source.stem}_safe_copy{source.suffix}"
    counter = 2
    while candidate.exists() or candidate.is_symlink():
        candidate = parent / f"{source.stem}_safe_copy_{counter}{source.suffix}"
        counter += 1
    return candidate


def _masked_remaining(items: Sequence[RiskAssessmentItem]) -> List[Dict[str, str]]:
    return [
        {
            "tag_name": item.tag_name,
            "risk_level": _risk_value(item.risk_level),
            "value_preview": MASKED_VALUE,
        }
        for item in items
    ]


def _failed_safe_copy(
    source: Path,
    *,
    reason: str,
    original_unchanged: bool,
    original_sha256: Optional[str],
    output_path: Optional[Path] = None,
    output_created: bool = False,
    removal_success: bool = False,
    method_used: str = "",
    bytes_saved: int = 0,
    residual_reasons: Optional[List[str]] = None,
    limitations: Optional[List[str]] = None,
    verification_state: Optional[str] = None,
) -> SafeCopyResult:
    return SafeCopyResult(
        source_path=source,
        output_path=output_path,
        state=SAFE_COPY_UNVERIFIED,
        reason=reason,
        original_unchanged=original_unchanged,
        original_sha256=original_sha256,
        output_sha256=_sha256_file(output_path) if output_path and output_path.is_file() else None,
        output_created=output_created,
        success=False,
        verification_state=verification_state,
        residual_reasons=list(residual_reasons or []),
        remaining_sensitive=[],
        limitations=list(limitations or []),
        removal_success=removal_success,
        method_used=method_used,
        bytes_saved=bytes_saved,
    )


def prepare_safe_copy(
    image_path: str | Path,
    output_dir: Optional[str | Path] = None,
    scan_mode: str = "standard",
) -> SafeCopyResult:
    """Cleans with the ``maximum`` profile into a new file and verifies it.

    The original is never modified.  The result is honest about all three
    verification states: ``VERIFIED CLEAN``, ``RESIDUAL RISK`` or ``UNVERIFIED``.
    """
    source = Path(image_path)
    if not source.exists() or not source.is_file():
        return _failed_safe_copy(
            source,
            reason="Safe copy was not created: the source image does not exist or is not a file.",
            original_unchanged=True,
            original_sha256=None,
        )
    original_sha256 = _sha256_file(source)
    if original_sha256 is None:
        return _failed_safe_copy(
            source,
            reason="Safe copy was not created: the source image could not be read.",
            original_unchanged=True,
            original_sha256=None,
        )

    try:
        output_path = _unique_safe_copy_path(source, output_dir)
    except (OSError, ShareCheckError) as exc:
        return _failed_safe_copy(
            source,
            reason=f"Safe copy was not created: {exc}",
            original_unchanged=_sha256_file(source) == original_sha256,
            original_sha256=original_sha256,
        )

    try:
        removal = MetadataRemover().clean(
            input_path=source,
            output_path=output_path,
            profile="maximum",
            overwrite_output=False,
        )
    except Exception as exc:
        reason = f"Safe copy was not created: {exc}"
        return _failed_safe_copy(
            source,
            reason=reason,
            original_unchanged=_sha256_file(source) == original_sha256,
            original_sha256=original_sha256,
            output_path=output_path if output_path.is_file() else None,
            output_created=output_path.is_file(),
        )

    if not removal.success:
        errors = "; ".join(str(error) for error in removal.errors if error)
        reason = "Metadata removal did not complete." + (f" {errors}" if errors else "")
        return _failed_safe_copy(
            source,
            reason=reason,
            original_unchanged=_sha256_file(source) == original_sha256,
            original_sha256=original_sha256,
            output_path=output_path if output_path.is_file() else None,
            output_created=output_path.is_file(),
            removal_success=False,
            method_used=str(getattr(removal, "method_used", "") or ""),
            bytes_saved=int(getattr(removal, "bytes_saved", 0) or 0),
        )

    output_created = output_path.is_file()
    try:
        verification = MetadataVerifier().verify(
            image_path=output_path,
            original_image_path=source,
            profile="maximum",
            scan_mode=scan_mode,
        )
    except Exception as exc:
        return _failed_safe_copy(
            source,
            reason=f"Independent verification could not complete: {exc}",
            original_unchanged=_sha256_file(source) == original_sha256,
            original_sha256=original_sha256,
            output_path=output_path if output_created else None,
            output_created=output_created,
            removal_success=True,
            method_used=str(getattr(removal, "method_used", "") or ""),
            bytes_saved=int(getattr(removal, "bytes_saved", 0) or 0),
        )

    state_map = {
        VerificationState.CLEAN: SAFE_COPY_VERIFIED_CLEAN,
        VerificationState.RESIDUAL_RISK: SAFE_COPY_RESIDUAL_RISK,
        VerificationState.UNVERIFIED: SAFE_COPY_UNVERIFIED,
    }
    state = state_map.get(verification.verification_state, SAFE_COPY_UNVERIFIED)
    verification_state = getattr(verification.verification_state, "value", None)
    reason = verification.state_reason or verification.summary_message or ""
    if (
        verification.verification_state == VerificationState.RESIDUAL_RISK
        and reason.strip().lower() == "partially cleaned"
        and verification.outcome_reason
    ):
        reason = verification.outcome_reason
    residual_reasons = list(verification.residual_reasons)
    limitations = list(verification.limitations)
    remaining = _masked_remaining(verification.remaining_sensitive_tags)

    original_unchanged = _sha256_file(source) == original_sha256
    if not original_unchanged and state == SAFE_COPY_VERIFIED_CLEAN:
        state = SAFE_COPY_UNVERIFIED
        reason = (
            "The original image changed during the operation; the safe copy "
            "cannot be certified. Do not use it without re-checking the original."
        )

    return SafeCopyResult(
        source_path=source,
        output_path=output_path if output_created else None,
        state=state,
        reason=reason,
        original_unchanged=original_unchanged,
        original_sha256=original_sha256,
        output_sha256=_sha256_file(output_path) if output_created else None,
        output_created=output_created,
        success=(state == SAFE_COPY_VERIFIED_CLEAN and original_unchanged),
        verification_state=verification_state,
        residual_reasons=residual_reasons,
        remaining_sensitive=remaining,
        limitations=limitations,
        removal_success=True,
        method_used=str(getattr(removal, "method_used", "") or ""),
        bytes_saved=int(getattr(removal, "bytes_saved", 0) or 0),
        profile="maximum",
        verification=verification,
    )


def safe_copy_to_dict(result: SafeCopyResult) -> Dict[str, Any]:
    """Serializable representation of a safe-copy outcome (values masked)."""
    return {
        "source": str(result.source_path),
        "output_path": str(result.output_path) if result.output_path else None,
        "state": result.state,
        "success": result.success,
        "reason": result.reason,
        "profile": result.profile,
        "verification_state": result.verification_state,
        "output_created": result.output_created,
        "removal_success": result.removal_success,
        "method_used": result.method_used,
        "bytes_saved": result.bytes_saved,
        "original_unchanged": result.original_unchanged,
        "original_sha256": result.original_sha256,
        "output_sha256": result.output_sha256,
        "residual_reasons": list(result.residual_reasons),
        "remaining_sensitive": [dict(item) for item in result.remaining_sensitive],
        "limitations": list(result.limitations),
        "values_masked": True,
    }
