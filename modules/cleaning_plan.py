"""Deterministic cleaning plan shared by preview and execution.

The plan is a pure description of what MetaClean intends to do.  The same
object is shown by the CLI ``clean --dry-run`` path and the GUI Cleaner page,
and it is passed to :class:`modules.metadata_remover.MetadataRemover` when the
user executes the operation.  Preview and execution therefore cannot disagree
about the requested categories.

The plan is deliberately conservative about claims:

* it lists detected metadata, but never claims an unknown structure is private;
* it states which structures are preserved and why;
* it records uninspected/unknown structures and expected verification limits;
* it does not promise pixel identity unless a pixel comparison was performed.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import config
from modules.container_inventory import ContainerInventory, inspect_container
from modules.metadata_scanner import MetadataScanner, ScanResult
from modules.privacy_analyzer import RuleBasedPrivacyAnalyzer
from modules.safe_display import sanitize_text
from modules.sanitizer_profiles import get_profile

PLAN_SCHEMA_VERSION = "2.0.2"
PLAN_DOCUMENT_TYPE = "metaclean_cleaning_plan"
MAX_PLAN_DOCUMENT_BYTES = 2 * 1024 * 1024


class PlanError(ValueError):
    """Raised when a serialized cleaning plan cannot be trusted."""


@dataclass(frozen=True)
class PlannedAction:
    """One remove/preserve/verify action in the plan."""

    action: str  # remove | preserve | inspect | verify
    target: str
    category: str = ""
    reason: str = ""


@dataclass
class CleaningPlan:
    """Deterministic, serialisable cleaning plan."""

    schema_version: str
    input_path: Path
    output_path: Optional[Path]
    profile: Optional[str]
    requested_categories: List[str]
    resolved_categories: List[str]
    is_full_clean: bool
    detected_fields: Dict[str, List[str]] = field(default_factory=dict)
    detected_field_count: int = 0
    removals: List[PlannedAction] = field(default_factory=list)
    preserved: List[PlannedAction] = field(default_factory=list)
    inspections: List[PlannedAction] = field(default_factory=list)
    unknown_structures: List[str] = field(default_factory=list)
    expected_output: Dict[str, Any] = field(default_factory=dict)
    verification_requirements: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    container_inventory: Optional[ContainerInventory] = None
    # Identity of the exact source version the plan was built against.  It is
    # used to refuse execution against a file that changed after preview.
    source_identity: Dict[str, Any] = field(default_factory=dict)
    projected_risk: Dict[str, Any] = field(default_factory=dict)

    def is_source_current(self) -> bool:
        """True when the source still matches the version the plan described."""
        current = _source_identity(self.input_path)
        return bool(self.source_identity) and current == self.source_identity

    @property
    def plan_fingerprint(self) -> str:
        """Stable fingerprint over the entire serialised plan content.

        It is not a signature and does not prove authenticity, but it makes
        accidental or casual edits to any field detectable on load.
        """
        material = json.dumps(
            self._content_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]

    def _content_dict(self) -> Dict[str, Any]:
        """JSON-safe plan content excluding the derived fingerprint."""
        return {
            "schema_version": self.schema_version,
            "input_path": str(self.input_path),
            "output_path": str(self.output_path) if self.output_path else None,
            "profile": self.profile,
            "requested_categories": list(self.requested_categories),
            "resolved_categories": list(self.resolved_categories),
            "is_full_clean": self.is_full_clean,
            "detected_fields": {k: sorted(v) for k, v in sorted(self.detected_fields.items())},
            "detected_field_count": self.detected_field_count,
            "removals": [a.__dict__ for a in self.removals],
            "preserved": [a.__dict__ for a in self.preserved],
            "inspections": [a.__dict__ for a in self.inspections],
            "unknown_structures": list(self.unknown_structures),
            "expected_output": dict(self.expected_output),
            "verification_requirements": list(self.verification_requirements),
            "warnings": list(self.warnings),
            "limitations": list(self.limitations),
            "source_identity": dict(self.source_identity),
            "projected_risk": dict(self.projected_risk),
        }

    def to_dict(self) -> Dict[str, Any]:
        """JSON-safe representation for previews and reports."""
        payload = {"plan_fingerprint": self.plan_fingerprint}
        payload.update(self._content_dict())
        return payload

    def to_document(self) -> Dict[str, Any]:
        """Versioned, self-describing document suitable for saving/review."""
        return {
            "document_type": PLAN_DOCUMENT_TYPE,
            "schema_version": PLAN_SCHEMA_VERSION,
            "plan": self.to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: object) -> "CleaningPlan":
        """Strictly reconstructs a plan from a previously serialised document.

        Every field is type-checked and unknown fields are rejected.  Nothing
        is executed during loading; callers must still revalidate the source
        identity immediately before acting on the plan.
        """
        if not isinstance(raw, dict):
            raise PlanError("Cleaning plan must be a JSON object.")
        allowed = {
            "schema_version",
            "plan_fingerprint",
            "input_path",
            "output_path",
            "profile",
            "requested_categories",
            "resolved_categories",
            "is_full_clean",
            "detected_fields",
            "detected_field_count",
            "removals",
            "preserved",
            "inspections",
            "unknown_structures",
            "expected_output",
            "verification_requirements",
            "warnings",
            "limitations",
            "source_identity",
            "projected_risk",
        }
        unknown = set(raw) - allowed
        if unknown:
            raise PlanError(
                "Cleaning plan contains unsupported fields: " + ", ".join(sorted(unknown))
            )
        if raw.get("schema_version") != PLAN_SCHEMA_VERSION:
            raise PlanError(
                f"Unsupported cleaning plan schema version: {raw.get('schema_version')!r}."
            )

        def _text(value: object, name: str, *, optional: bool = False) -> Optional[str]:
            if value is None and optional:
                return None
            if not isinstance(value, str) or not value:
                raise PlanError(f"Cleaning plan field '{name}' must be a non-empty string.")
            return value

        def _text_list(value: object, name: str) -> List[str]:
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise PlanError(f"Cleaning plan field '{name}' must be a list of strings.")
            return list(value)

        def _actions(value: object, name: str) -> List[PlannedAction]:
            if not isinstance(value, list):
                raise PlanError(f"Cleaning plan field '{name}' must be a list.")
            actions: List[PlannedAction] = []
            action_keys = {"action", "target", "category", "reason"}
            for index, item in enumerate(value):
                if not isinstance(item, dict) or set(item) - action_keys:
                    raise PlanError(f"Cleaning plan action {index} has unsupported fields.")
                actions.append(PlannedAction(
                    action=str(item.get("action", "")),
                    target=str(item.get("target", "")),
                    category=str(item.get("category", "")),
                    reason=str(item.get("reason", "")),
                ))
            return actions

        input_path = _text(raw.get("input_path"), "input_path")
        output_raw = raw.get("output_path")
        output_path = None
        if output_raw is not None:
            output_path = Path(_text(output_raw, "output_path"))
        profile = raw.get("profile")
        if profile is not None:
            profile = _text(profile, "profile")
        is_full = raw.get("is_full_clean")
        if not isinstance(is_full, bool):
            raise PlanError("Cleaning plan field 'is_full_clean' must be a boolean.")
        detected_fields_raw = raw.get("detected_fields", {})
        if not isinstance(detected_fields_raw, dict):
            raise PlanError("Cleaning plan field 'detected_fields' must be an object.")
        detected_fields = {
            str(key): _text_list(value, f"detected_fields.{key}")
            for key, value in detected_fields_raw.items()
        }
        detected_count = raw.get("detected_field_count", 0)
        if not isinstance(detected_count, int) or isinstance(detected_count, bool) or detected_count < 0:
            raise PlanError("Cleaning plan field 'detected_field_count' is invalid.")
        expected_output = raw.get("expected_output", {})
        if not isinstance(expected_output, dict):
            raise PlanError("Cleaning plan field 'expected_output' must be an object.")
        projected_risk = raw.get("projected_risk", {})
        if not isinstance(projected_risk, dict):
            raise PlanError("Cleaning plan field 'projected_risk' must be an object.")

        source_identity = raw.get("source_identity")
        if not isinstance(source_identity, dict):
            raise PlanError("Cleaning plan is missing its source identity.")
        identity_keys = {"path", "size", "mtime_ns", "sha256"}
        if set(source_identity) - identity_keys:
            raise PlanError("Cleaning plan source identity contains unsupported fields.")
        _text(source_identity.get("path"), "source_identity.path")
        for key in ("size", "mtime_ns"):
            value = source_identity.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise PlanError(f"Cleaning plan source identity '{key}' is invalid.")
        sha = source_identity.get("sha256")
        if not isinstance(sha, str) or len(sha) != 64 or any(
            ch not in "0123456789abcdef" for ch in sha.lower()
        ):
            raise PlanError("Cleaning plan source identity has an invalid SHA-256 value.")

        plan = cls(
            schema_version=PLAN_SCHEMA_VERSION,
            input_path=Path(input_path),
            output_path=output_path,
            profile=profile,
            requested_categories=_text_list(
                raw.get("requested_categories", []), "requested_categories"
            ),
            resolved_categories=_text_list(
                raw.get("resolved_categories", []), "resolved_categories"
            ),
            is_full_clean=is_full,
            detected_fields=detected_fields,
            detected_field_count=detected_count,
            removals=_actions(raw.get("removals", []), "removals"),
            preserved=_actions(raw.get("preserved", []), "preserved"),
            inspections=_actions(raw.get("inspections", []), "inspections"),
            unknown_structures=_text_list(
                raw.get("unknown_structures", []), "unknown_structures"
            ),
            expected_output=dict(expected_output),
            verification_requirements=_text_list(
                raw.get("verification_requirements", []), "verification_requirements"
            ),
            warnings=_text_list(raw.get("warnings", []), "warnings"),
            limitations=_text_list(raw.get("limitations", []), "limitations"),
            container_inventory=None,
            source_identity=dict(source_identity),
            projected_risk=dict(projected_risk),
        )
        stored_fingerprint = raw.get("plan_fingerprint")
        if stored_fingerprint != plan.plan_fingerprint:
            raise PlanError(
                "Cleaning plan fingerprint does not match its contents; the document "
                "was modified after it was created."
            )
        return plan


def _resolve_categories(
    requested: List[str], profile: Optional[str]
) -> tuple[List[str], bool]:
    """Resolves a profile to categories; mirrors the remover's own resolution."""
    prof = get_profile(profile) if profile else None
    if prof is not None:
        if prof.key == "maximum":
            return [c for c in config.METADATA_CATEGORIES if c != "all"], True
        if prof.categories:
            return list(prof.categories), False
    categories = [str(c).strip().lower() for c in requested if str(c).strip()]
    if not categories or "all" in categories:
        return [c for c in config.METADATA_CATEGORIES if c != "all"], True
    return categories, False


def _source_identity(path: Path | str) -> Dict[str, Any]:
    """Returns a bounded identity for the source version.

    Size + mtime + SHA-256 catches both a touch and a content replacement.
    The hash is streamed, so a large file is never loaded into memory.  If the
    file cannot be read the identity is empty, which makes ``is_source_current``
    return False rather than silently accepting a stale plan.
    """
    target = Path(path)
    digest = hashlib.sha256()
    try:
        with open(target, "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        stat = target.stat()
        identity_path = str(target.resolve())
    except OSError:
        return {}
    return {
        "path": identity_path,
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "sha256": digest.hexdigest(),
    }


def _human_category(category: str) -> str:
    definition = config.METADATA_CATEGORIES.get(category, {})
    return str(definition.get("description", category))


def build_cleaning_plan(
    input_path: str | Path,
    categories: Optional[List[str]] = None,
    *,
    profile: Optional[str] = None,
    output_path: Optional[str | Path] = None,
    scan: Optional[ScanResult] = None,
    scan_mode: str = "deep",
) -> CleaningPlan:
    """Builds a deterministic plan without modifying the input file.

    Args:
        input_path: Source image.
        categories: Requested category keys (``["all"]`` or a subset).
        profile: Optional named profile; it takes precedence for resolution.
        output_path: Destination that will be used at execution time.
        scan: Pre-computed scan to avoid duplicate work (optional).
        scan_mode: Mode used when ``scan`` is not supplied.
    """
    requested = list(categories or ["all"])
    resolved, is_full = _resolve_categories(requested, profile)
    if scan is None:
        scan = MetadataScanner().scan(input_path, mode=scan_mode)
    inventory = inspect_container(input_path)

    detected: Dict[str, List[str]] = {}
    for tag in scan.image_metadata.values():
        if getattr(tag, "derived", False):
            continue
        if config.is_structural_tag(tag.group, tag.name):
            continue
        bucket = detected.setdefault(tag.category or "other", [])
        if tag.name not in bucket:
            bucket.append(tag.name)
    for names in detected.values():
        names.sort()

    removals: List[PlannedAction] = []
    preserved: List[PlannedAction] = []
    if is_full:
        removals.append(PlannedAction(
            "remove",
            "All writable metadata blocks (EXIF, GPS, IPTC, XMP, MakerNotes, comments, thumbnails)",
            "all",
            "Full-clean profile requested.",
        ))
    else:
        for category in sorted(resolved):
            removals.append(PlannedAction(
                "remove",
                f"Metadata category '{category}'",
                category,
                _human_category(category),
            ))

    # Structural fields are always retained because removing them can break
    # rendering.  They are described as preserved so the preview is honest.
    preserved.append(PlannedAction(
        "preserve",
        "Container structure (headers, image data, end markers)",
        "structural",
        "Required to decode/render the image.",
    ))
    preserved.append(PlannedAction(
        "preserve",
        "Colour-space/ICC profile and orientation",
        "structural",
        "Required for correct colour interpretation and display orientation.",
    ))
    if not is_full:
        for category in sorted(set(config.METADATA_CATEGORIES) - set(resolved) - {"all"}):
            if category in ("exif", "iptc", "xmp", "makernotes"):
                continue
            preserved.append(PlannedAction(
                "preserve",
                f"Metadata category '{category}'",
                category,
                "Not selected for removal; residual sensitive data will be reported, not silently ignored.",
            ))

    inspections: List[PlannedAction] = []
    for structure in inventory.unknown_structures:
        inspections.append(PlannedAction(
            "inspect",
            f"{structure.type} at offset {structure.offset} ({structure.size} bytes)",
            "container",
            "Unrecognised structure; recorded but not interpreted as private metadata.",
        ))
    unknown_structures = sorted(
        {f"{s.type}@{s.offset}:{s.size}" for s in inventory.unknown_structures}
    )
    if inventory.trailing_kind.value in ("appended", "unknown") and inventory.trailing_bytes:
        inspections.append(PlannedAction(
            "inspect",
            f"{inventory.trailing_bytes} trailing byte(s) at offset {inventory.trailing_offset}",
            "container",
            "Data outside the logical image boundary; not part of the image and not interpreted.",
        ))

    analysis = getattr(scan, "file_analysis", None)
    expected_output: Dict[str, Any] = {
        "format": inventory.detected_format or scan.validation.format_name,
        "dimensions": list(scan.validation.dimensions) if scan.validation.dimensions else None,
        "frame_count": int(getattr(scan.validation, "n_frames", 1) or 1),
        "animated": bool(getattr(scan.validation, "is_animated", False)),
        "preserves_icc_profile": True,
        "preserves_orientation": True,
        "lossless_metadata_edit_expected": scan.scanner_backend == "exiftool",
        # A size change is not predictable from metadata alone, so no estimate
        # is fabricated.  The executed result reports the measured size.
        "size_estimate_available": False,
    }
    if analysis is not None and getattr(analysis, "has_icc_profile", False):
        expected_output["icc_profile_bytes"] = getattr(analysis, "icc_profile_bytes", 0)

    verification_requirements = [
        "Independent re-scan of the output with the same or deeper scan mode.",
        "Container inventory (markers/chunks/IFDs/boundaries) of the output.",
        "Byte-level check that no data lies outside the logical container boundary.",
        "Known privacy fields from targeted categories must be absent.",
        "Before/after comparison when the original is available.",
    ]

    warnings: List[str] = []
    limitations: List[str] = list(scan.limitations)
    if scan.scanner_backend == "pillow_fallback":
        warnings.append(
            "ExifTool is unavailable; selective removal is unsupported and verification coverage is limited."
        )
    if not is_full:
        warnings.append(
            "Selective cleaning leaves unselected categories in place; the verification state may be RESIDUAL RISK."
        )
    if inventory.unknown_structures:
        warnings.append(
            f"{len(inventory.unknown_structures)} unknown container structure(s) will be recorded, not removed."
        )
    if inventory.trailing_kind.value in ("appended", "unknown") and inventory.trailing_bytes:
        warnings.append(
            f"{inventory.trailing_bytes} trailing byte(s) are outside the image and are not removed by metadata cleaning."
        )
    if not inventory.inspected_completely:
        limitations.append(
            "Container inspection is incomplete: " + "; ".join(inventory.errors[:3])
        )
    if expected_output["frame_count"] > 1:
        limitations.append(
            "Multi-frame/multi-page metadata is summarised; per-frame private metadata may be "
            "reported as a single scan result and is marked UNVERIFIED when coverage is incomplete."
        )

    projected_risk: Dict[str, Any] = {}
    if scan.privacy_report is not None:
        try:
            projected_risk = RuleBasedPrivacyAnalyzer().project_after_removal(
                scan.privacy_report, resolved, full_clean=is_full
            )
        except Exception:
            # A projection is optional; never fail a plan because an estimate
            # could not be produced.
            projected_risk = {}

    return CleaningPlan(
        schema_version=PLAN_SCHEMA_VERSION,
        input_path=Path(input_path).absolute(),
        output_path=Path(output_path).absolute() if output_path else None,
        profile=profile,
        requested_categories=requested,
        resolved_categories=sorted(resolved),
        is_full_clean=is_full,
        detected_fields=detected,
        detected_field_count=sum(len(v) for v in detected.values()),
        removals=removals,
        preserved=preserved,
        inspections=inspections,
        unknown_structures=unknown_structures,
        expected_output=expected_output,
        verification_requirements=verification_requirements,
        warnings=warnings,
        limitations=limitations,
        container_inventory=inventory,
        source_identity=_source_identity(input_path),
        projected_risk=projected_risk,
    )


def render_plan_text(plan: CleaningPlan) -> str:
    """Renders a compact human-readable plan for CLI/terminal preview."""
    lines: List[str] = []
    lines.append(f"Cleaning plan (schema {plan.schema_version}, fingerprint {plan.plan_fingerprint})")
    lines.append(f"  Input : {sanitize_text(plan.input_path, limit=500)}")
    if plan.output_path:
        lines.append(f"  Output: {sanitize_text(plan.output_path, limit=500)}")
    lines.append(f"  Profile: {sanitize_text(plan.profile or '(custom categories)', limit=120)}")
    lines.append(f"  Scope  : {'FULL' if plan.is_full_clean else 'SELECTIVE'}")
    lines.append(f"  Detected metadata fields: {plan.detected_field_count}")
    lines.append("  Will remove:")
    for action in plan.removals:
        lines.append(
            f"    - {sanitize_text(action.target, limit=300)} "
            f"[{sanitize_text(action.category, limit=80)}]"
        )
    if not plan.removals:
        lines.append("    (nothing)")
    lines.append("  Will preserve:")
    for action in plan.preserved:
        lines.append(
            f"    - {sanitize_text(action.target, limit=300)}: "
            f"{sanitize_text(action.reason, limit=300)}"
        )
    if plan.inspections:
        lines.append("  Unknown / uninspected (recorded, NOT assumed private):")
        for action in plan.inspections:
            lines.append(f"    - {sanitize_text(action.target, limit=300)}")
    lines.append("  Expected output:")
    for key, value in plan.expected_output.items():
        lines.append(
            f"    - {sanitize_text(key, limit=120)}: {sanitize_text(value, limit=300)}"
        )
    lines.append("  Verification requirements:")
    for requirement in plan.verification_requirements:
        lines.append(f"    - {sanitize_text(requirement, limit=300)}")
    if plan.projected_risk:
        projection = plan.projected_risk
        lines.append("  Risk projection (ESTIMATE — not a verified result):")
        lines.append(
            f"    - score {projection.get('score_before')} -> "
            f"~{projection.get('score_after_estimate')} "
            f"({projection.get('level_before')} -> "
            f"~{projection.get('level_after_estimate')})"
        )
        lines.append(
            f"    - estimated remaining sensitive items: "
            f"{projection.get('estimated_remaining_sensitive')}"
        )
        lines.append(f"    - basis: {sanitize_text(projection.get('basis'), limit=300)}")
    if plan.warnings:
        lines.append("  Warnings:")
        for warning in plan.warnings:
            lines.append(f"    ! {sanitize_text(warning, limit=300)}")
    if plan.limitations:
        lines.append("  Limitations:")
        for limitation in plan.limitations:
            lines.append(f"    ! {sanitize_text(limitation, limit=300)}")
    return "\n".join(lines)


def save_plan(plan: CleaningPlan, path: str | Path) -> Path:
    """Atomically writes a reviewed plan document.

    The plan is a local JSON file containing no image metadata values: only
    categories, paths, structure types and a source-content hash.  It is data,
    never executable content.
    """
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        raise PlanError(f"Refusing to write a cleaning plan through a symbolic link: {destination}")
    payload = plan.to_document()
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=str(destination.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, destination)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    return destination


def load_plan(path: str | Path) -> CleaningPlan:
    """Loads and strictly validates a previously saved cleaning plan."""
    source = Path(path)
    if source.is_symlink():
        raise PlanError(f"Refusing to read a cleaning plan through a symbolic link: {source}")
    try:
        size = source.stat().st_size
        if size > MAX_PLAN_DOCUMENT_BYTES:
            raise PlanError(
                f"Cleaning plan is too large ({size} bytes; limit "
                f"{MAX_PLAN_DOCUMENT_BYTES})."
            )
        document = json.loads(source.read_text(encoding="utf-8"))
    except PlanError:
        raise
    except (OSError, json.JSONDecodeError) as exc:
        raise PlanError(f"Could not read cleaning plan: {exc}") from exc
    if not isinstance(document, dict):
        raise PlanError("Cleaning plan document must be a JSON object.")
    if document.get("document_type") != PLAN_DOCUMENT_TYPE:
        raise PlanError("The file is not a MetaClean cleaning plan document.")
    if document.get("schema_version") != PLAN_SCHEMA_VERSION:
        raise PlanError(
            f"Unsupported cleaning plan document version: {document.get('schema_version')!r}."
        )
    if set(document) != {"document_type", "schema_version", "plan"}:
        raise PlanError("Cleaning plan document contains unsupported fields.")
    return CleaningPlan.from_dict(document.get("plan"))
