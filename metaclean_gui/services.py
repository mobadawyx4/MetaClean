"""Thin, GUI-facing adapters over the existing MetaClean backend.

No scanning, cleaning, verification, redaction or report logic is duplicated
here.  Every operation delegates to the modules that the CLI already uses.
"""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import config
from modules.batch_processor import BatchFileResult, BatchProcessor, BatchSummary
from modules.metadata_remover import MetadataRemover, RemovalResult
from modules.metadata_scanner import MetadataScanner, ScanResult
from modules.metadata_verifier import MetadataVerifier, VerificationReport
from modules.image_validator import validate_image
from modules.report_generator import (
    build_file_report_dict,
    build_html_report,
    export_batch_report,
    export_report,
)
from modules.json_encoder import dumps_report
from modules.report_redaction import ReportRedactor
from modules.sanitizer_profiles import (
    PROFILES,
    SanitizationProfile,
    get_profile,
    resolve_profile,
)
from modules.presets import PresetStore
from modules.share_check import (
    SafeCopyResult,
    ShareAssessment,
    assess_image,
    prepare_safe_copy,
)
from modules.share_check_profiles import (
    MODE_CHOICES,
    PLATFORMS,
    PlatformProfile,
    platform_choices,
    mode_choices,
    resolve_profile as resolve_share_profile,
)

PRESET_PREFIX = "preset:"

from metaclean_gui.util import basename, safe_error_text


ProgressFn = Callable[[int, int, str], None]
FileProgressFn = Callable[[Dict[str, Any]], None]


@dataclass
class CleanOutcome:
    removal: RemovalResult
    verification: Optional[VerificationReport]
    scan: Optional[ScanResult]


@dataclass
class ReportBundle:
    scan: ScanResult
    verification: Optional[VerificationReport]
    preview_html: str
    preview_json: str
    redact: bool
    report_format: str


def _noop_progress(current: int, total: int, message: str) -> None:
    return None


# ----------------------------------------------------------------------
# Scans
# ----------------------------------------------------------------------
def scan_many(
    paths: List[str],
    mode: str = "standard",
    progress: ProgressFn | None = None,
    cancel_event=None,
) -> List[ScanResult]:
    """Scan each path in turn.  Cancellation stops *between* files only.

    Any file already scanned keeps its result, so a cancel never discards
    completed read-only work.
    """
    progress = progress or _noop_progress
    scanner = MetadataScanner()
    results: List[ScanResult] = []
    total = max(1, len(paths))
    for index, path in enumerate(paths, 1):
        if cancel_event is not None and cancel_event.is_set():
            break
        progress(index, total, f"Scanning {basename(path)}")
        results.append(scanner.scan(path, mode=mode))
    return results


def scan_single(path: str, mode: str = "standard") -> ScanResult:
    return MetadataScanner().scan(path, mode=mode)


# ----------------------------------------------------------------------
# Cleaning + verification
# ----------------------------------------------------------------------
def clean_and_verify(
    input_path: str,
    output_path: str,
    categories: List[str] | str | None,
    overwrite: bool,
    profile: str | None,
    scan_mode: str = "standard",
    progress: ProgressFn | None = None,
) -> CleanOutcome:
    progress = progress or _noop_progress
    preset_categories = _resolve_preset_categories(profile) if profile else None
    if preset_categories is not None:
        categories = preset_categories
        profile = None
    progress(0, 2, "Writing a sanitized copy…")
    remover = MetadataRemover()
    removal = remover.clean(
        input_path=input_path,
        output_path=output_path,
        categories=categories,
        overwrite_output=overwrite,
        profile=profile,
    )
    if not removal.success:
        return CleanOutcome(removal=removal, verification=None, scan=None)

    progress(1, 2, "Running independent verification…")
    verifier = MetadataVerifier()
    verification = verifier.verify(
        image_path=output_path,
        targeted_categories=categories,
        original_image_path=input_path,
        profile=profile,
        scan_mode=scan_mode,
    )
    progress(2, 2, "Verification complete")
    return CleanOutcome(
        removal=removal,
        verification=verification,
        scan=verification.scan_result,
    )


def verify_image(
    image_path: str,
    targets: List[str] | str | None = None,
    original_image_path: str | None = None,
    profile: str | None = None,
    scan_mode: str = "standard",
) -> VerificationReport:
    preset_categories = _resolve_preset_categories(profile) if profile else None
    if preset_categories is not None:
        targets = preset_categories
        profile = None
    return MetadataVerifier().verify(
        image_path=image_path,
        targeted_categories=targets,
        original_image_path=original_image_path,
        profile=profile,
        scan_mode=scan_mode,
    )


# ----------------------------------------------------------------------
# Batch
# ----------------------------------------------------------------------
def batch_file_status(item: BatchFileResult) -> str:
    """Presentation status that never overstates verification.

    Execution success and verification success are deliberately separate:
    only the backend outcome ``VERIFIED CLEAN`` may produce that label.
    """
    if item.skipped:
        return "Skipped"
    outcome = (item.verification_outcome or "").upper()
    if outcome == "SCAN ONLY":
        return "Scanned"
    state = (item.verification_state or "").replace("_", " ").upper()
    if state == "RESIDUAL RISK":
        return "Needs review"
    if item.error_message and not item.success:
        return "Failed"
    if item.success and outcome == "VERIFIED CLEAN":
        return "Verified clean"
    if outcome in ("PARTIALLY CLEANED", "SENSITIVE DATA REMAINS"):
        return "Needs review"
    if outcome == "VERIFICATION FAILED":
        return "Needs review" if item.removal_status == "COMPLETED" else "Failed"
    if item.success:
        if state in ("RESIDUAL RISK", "UNVERIFIED") or outcome == "UNVERIFIED":
            return "Needs review"
        return "Processed"
    return "Incomplete"


def _batch_status(item: BatchFileResult) -> str:
    return batch_file_status(item)


def batch_needs_review_count(summary: BatchSummary) -> int:
    return sum(1 for item in summary.file_results if batch_file_status(item) == "Needs review")


def batch_progress_payload(item: BatchFileResult, current: int, total: int) -> Dict[str, Any]:
    """Create a plain, thread-safe snapshot for the GUI progress table."""
    return {
        "current": current,
        "total": total,
        "file": basename(item.input_path),
        "output": basename(item.output_path) if item.output_path else "—",
        "status": batch_file_status(item),
        "success": bool(item.success),
        "skipped": bool(item.skipped),
        "duplicate": bool(item.duplicate_of),
        "risk": item.privacy_risk,
        "score": item.risk_score,
        "outcome": item.verification_outcome,
        "verification_state": item.verification_state,
        "removal_status": item.removal_status,
        "format": item.format_name,
        "original_size": item.original_size,
        "cleaned_size": item.cleaned_size,
        "error": safe_error_text(item.error_message) if item.error_message else "",
        "warnings": [safe_error_text(w) for w in item.warnings[:4]],
    }


def run_batch(
    input_dir: str,
    output_dir: str | None,
    categories: List[str] | str | None,
    overwrite: bool,
    recursive: bool,
    scan_only: bool,
    skip_duplicates: bool,
    follow_symlinks: bool,
    scan_mode: str,
    profile: str | None,
    max_files: int | None,
    progress: ProgressFn | None = None,
    file_progress: FileProgressFn | None = None,
    cancel_event=None,
    queue=None,
) -> BatchSummary:
    progress = progress or _noop_progress
    preset_categories = _resolve_preset_categories(profile) if profile else None
    if preset_categories is not None:
        categories = preset_categories
        profile = None

    def callback(item: BatchFileResult, current: int, total: int) -> None:
        progress(current, total, f"Processing {basename(item.input_path)}")
        if file_progress is not None:
            file_progress(batch_progress_payload(item, current, total))

    processor = BatchProcessor()
    return processor.process_batch(
        input_dir=input_dir,
        output_dir=output_dir,
        categories=categories,
        overwrite=overwrite,
        recursive=recursive,
        progress_callback=callback,
        scan_only=scan_only,
        skip_duplicates=skip_duplicates,
        follow_symlinks=follow_symlinks,
        scan_mode=scan_mode,
        profile=profile,
        max_files=max_files,
        cancel_event=cancel_event,
        queue=queue,
    )


def batch_records(summary: BatchSummary) -> List[Dict[str, Any]]:
    """Report rows for the existing batch exporters.

    This is a presentation mapping identical in shape to the CLI's batch
    records.  Scanning, cleaning and verification remain in the backend.
    """
    records: List[Dict[str, Any]] = []
    for result in summary.file_results:
        records.append(
            {
                "file_name": result.input_path.name,
                "validation": result.validation_status,
                "format": result.format_name,
                "original_size": result.original_size,
                "cleaned_size": result.cleaned_size,
                "bytes_saved": max(0, result.original_size - result.cleaned_size),
                "privacy_risk": result.privacy_risk,
                "risk_score": result.risk_score,
                "gps_detected": result.gps_detected,
                "author_detected": result.author_detected,
                "date_detected": result.date_detected,
                "removal_status": result.removal_status,
                "verification_status": result.verification_status,
                "verification_outcome": result.verification_outcome,
                "output_path": str(result.output_path) if result.output_path else "",
                "notes": result.error_message
                or (f"duplicate of {result.duplicate_of}" if result.duplicate_of else ""),
            }
        )
    return records


def batch_summary_dict(summary: BatchSummary) -> Dict[str, Any]:
    return {
        "total": summary.total_found,
        "success": summary.success_count,
        "failed": summary.failure_count,
        "warnings": summary.warning_count,
        "incomplete": summary.incomplete_count,
        "verified_clean": summary.verified_clean_count,
        "partially_cleaned": summary.partially_cleaned_count,
        "sensitive_remaining": summary.sensitive_remaining_count,
        "verification_failed": summary.verification_failed_count,
        "skipped_duplicates": summary.skipped_duplicates,
        "skipped_symlinks": summary.skipped_symlinks,
        "total_tags": summary.total_tags,
        "total_sensitive_tags": summary.total_sensitive_tags,
        "bytes_saved": summary.total_bytes_saved,
        "scan_only": summary.scan_only,
    }


def export_batch_summary(
    summary: BatchSummary,
    output_path: str,
    report_format: str,
    redact: bool = True,
) -> Path:
    return export_batch_report(
        batch_records(summary),
        output_path,
        report_format=report_format,
        summary=batch_summary_dict(summary),
        redact=redact,
    )


# ----------------------------------------------------------------------
# Reports
# ----------------------------------------------------------------------
def export_single_report(
    output_path: str,
    report_format: str,
    scan: ScanResult,
    removal: RemovalResult | None = None,
    verification: VerificationReport | None = None,
    redact: bool = True,
) -> Path:
    return export_report(
        output_path,
        report_format,
        scan=scan,
        removal=removal,
        verification=verification,
        redact=redact,
    )


def validate_report_sources(image_path: str, cleaned_path: str | None = None) -> None:
    """Validate the source image immediately before report export.

    The optional cleaned image is deliberately not rejected here: the CLI's
    report command still produces a report when verification of a cleaned file
    fails, and the report must be able to record that failed verification.
    """
    source = validate_image(image_path)
    if not source.is_valid:
        detail = "; ".join(source.errors) or "The source is not a readable supported image."
        raise ValueError(f"Source image validation failed: {detail}")


def build_report_preview(
    scan: ScanResult,
    verification: VerificationReport | None = None,
    removal: RemovalResult | None = None,
    redact: bool = True,
    report_format: str = "html",
) -> ReportBundle:
    """Build a preview entirely in memory using the backend report builder."""
    data = build_file_report_dict(
        scan,
        removal,
        verification,
        redact=redact,
    )
    html = build_html_report(data) if report_format in ("html", "csv") else ""
    json_text = dumps_report(data) if report_format == "json" else ""
    return ReportBundle(
        scan=scan,
        verification=verification,
        preview_html=html,
        preview_json=json_text,
        redact=redact,
        report_format=report_format,
    )


def prepare_report(
    image_path: str,
    scan_mode: str,
    cleaned_path: str | None = None,
    profile: str | None = None,
    redact: bool = True,
    report_format: str = "html",
    progress: ProgressFn | None = None,
) -> ReportBundle:
    progress = progress or _noop_progress
    progress(1, 3, "Scanning source image…")
    scanner = MetadataScanner()
    scan = scanner.scan(image_path, mode=scan_mode)
    if not scan.validation.is_valid:
        detail = "; ".join(scan.validation.errors) or "The file is not a readable supported image."
        raise ValueError(f"Image validation failed: {detail}")
    verification = None
    if cleaned_path:
        progress(2, 3, "Verifying cleaned image…")
        verifier = MetadataVerifier(scanner=scanner)
        verification_targets = None
        verification_profile = profile
        preset_categories = (
            _resolve_preset_categories(profile) if profile else None
        )
        if preset_categories is not None:
            verification_targets = preset_categories
            verification_profile = None
        verification = verifier.verify(
            cleaned_path,
            targeted_categories=verification_targets,
            original_image_path=image_path,
            profile=verification_profile,
            scan_mode=scan_mode,
        )
    progress(3, 3, "Building report preview…")
    return build_report_preview(
        scan,
        verification=verification,
        redact=redact,
        report_format=report_format,
    )


# ----------------------------------------------------------------------
# Profile / category helpers (backend-owned definitions)
# ----------------------------------------------------------------------
def profile_choices() -> List[tuple[str, str]]:
    """Built-in profiles plus every valid user preset.

    Presets are addressed with a ``preset:`` prefix so they can never shadow a
    built-in profile key.  An unreadable preset file degrades to built-ins only;
    the Settings page shows the error separately.
    """
    choices: List[tuple[str, str]] = [
        (key, f"{profile.name}") for key, profile in PROFILES.items()
    ]
    try:
        store = PresetStore()
        for preset in store.list():
            choices.append((f"{PRESET_PREFIX}{preset.name}", f"{preset.name} (preset)"))
    except Exception:
        pass
    return choices


def profile_details(profile_key: str) -> Optional[Any]:
    if profile_key.startswith(PRESET_PREFIX):
        name = profile_key[len(PRESET_PREFIX):]
        try:
            preset = PresetStore().get(name)
        except Exception:
            return None
        if preset is None:
            return None
        return SanitizationProfile(
            key=profile_key,
            name=preset.name,
            description=preset.description or "User-defined named preset.",
            categories=tuple(preset.categories),
            full_clean="all" in preset.categories,
            note="Loaded from the local preset store.",
        )
    return get_profile(profile_key)


def _resolve_preset_categories(profile_key: str) -> Optional[List[str]]:
    if not profile_key.startswith(PRESET_PREFIX):
        return None
    preset = PresetStore().get(profile_key[len(PRESET_PREFIX):])
    return list(preset.categories) if preset is not None else None


def resolved_categories(profile_key: str, custom: List[str] | None) -> List[str]:
    _profile, categories = resolve_profile(profile_key, custom)
    return categories


def categories_for_display() -> List[str]:
    return [key for key in config.METADATA_CATEGORIES if key != "all"]


# ----------------------------------------------------------------------
# Share Check (delegates to modules.share_check; no duplicated logic)
# ----------------------------------------------------------------------
def share_check_platforms() -> List[tuple[str, str]]:
    return platform_choices()


def share_check_modes(platform_key: str) -> List[tuple[str, str]]:
    return mode_choices(platform_key)


def share_check_profile(platform_key: str, mode_key: str) -> Optional[PlatformProfile]:
    return resolve_share_profile(platform_key, mode_key)


def share_check_assess(
    image_path: str,
    platform: str,
    mode: str,
    scan_mode: str = "standard",
) -> ShareAssessment:
    return assess_image(image_path, platform, mode, scan_mode=scan_mode)


def prepare_share_safe_copy(
    image_path: str,
    output_dir: Optional[str] = None,
    scan_mode: str = "standard",
) -> SafeCopyResult:
    return prepare_safe_copy(image_path, output_dir=output_dir, scan_mode=scan_mode)


# ----------------------------------------------------------------------
# Runtime information
# ----------------------------------------------------------------------
def exiftool_status() -> Dict[str, Any]:
    return {
        "available": bool(config.EXIFTOOL_AVAILABLE),
        "path": config.EXIFTOOL_PATH or "",
        "version": config.EXIFTOOL_VERSION or "",
    }


def environment_info() -> Dict[str, str]:
    try:
        import PySide6

        pyside = PySide6.__version__
    except Exception:
        pyside = "unavailable"
    return {
        "app": f"{config.APP_NAME} {config.APP_VERSION}",
        "description": config.APP_DESCRIPTION,
        "python": sys.version.split()[0],
        "qt": pyside,
        "platform": platform.platform(),
        "supported_formats": ", ".join(sorted(config.SUPPORTED_EXTENSIONS)),
        "max_file_size": f"{config.MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB",
        "max_pixels": f"{config.MAX_IMAGE_PIXELS:,}",
        "timeout": f"{config.SUBPROCESS_TIMEOUT_SECONDS}s",
        "batch_limit": f"{config.MAX_BATCH_FILES:,}",
        "batch_ceiling": f"{config.MAX_BATCH_FILES_CEILING:,}",
    }


def redactor_for_scan(scan: ScanResult) -> ReportRedactor:
    return ReportRedactor.for_scan(scan)
