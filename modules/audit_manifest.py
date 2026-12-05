"""Optional audit manifest (2.0.1).

The manifest ties a cleaning result to the exact files that produced it:

* original file SHA-256
* cleaned file SHA-256
* optional report SHA-256
* tool version, privacy ruleset version, verification state
* processing timestamp and the effective cleaning scope

A digest establishes **integrity relative to the recorded bytes**.  It does not
prove image authenticity, authorship, ownership, or that embedded metadata is
true.  The manifest states this explicitly so it cannot be mistaken for a
provenance certificate.

The manifest deliberately stores no metadata values and no absolute paths by
default.  Paths are optional and off by default.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import config

MANIFEST_SCHEMA_VERSION = 1
MANIFEST_DISCLAIMER = (
    "SHA-256 digests establish file integrity relative to the bytes recorded in this "
    "manifest. They do not prove image authenticity, ownership, authorship, or the "
    "truth of any metadata, and they do not detect steganographic content."
)


def sha256_file(path: Path | str, chunk_size: int = 1024 * 1024) -> str:
    """Hashes a file in bounded chunks without reading it into memory."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class AuditManifest:
    """Serialisable manifest for one cleaning operation."""

    original_sha256: str
    cleaned_sha256: str
    original_size: int
    cleaned_size: int
    verification_state: str
    profile: Optional[str] = None
    categories: List[str] = field(default_factory=list)
    ruleset_version: str = ""
    report_sha256: Optional[str] = None
    original_path: Optional[str] = None
    cleaned_path: Optional[str] = None
    report_path: Optional[str] = None
    generated_utc: str = ""
    tool_version: str = config.APP_VERSION

    def to_dict(self) -> Dict[str, Any]:
        return {
            "manifest_schema_version": MANIFEST_SCHEMA_VERSION,
            "tool": config.APP_NAME,
            "tool_version": self.tool_version,
            "generated_utc": self.generated_utc,
            "verification_state": self.verification_state,
            "profile": self.profile,
            "categories": list(self.categories),
            "ruleset_version": self.ruleset_version,
            "files": {
                "original": {
                    "path": self.original_path,
                    "sha256": self.original_sha256,
                    "size_bytes": self.original_size,
                },
                "cleaned": {
                    "path": self.cleaned_path,
                    "sha256": self.cleaned_sha256,
                    "size_bytes": self.cleaned_size,
                },
                "report": (
                    {
                        "path": self.report_path,
                        "sha256": self.report_sha256,
                    }
                    if self.report_sha256
                    else None
                ),
            },
            "disclaimer": MANIFEST_DISCLAIMER,
        }


def build_manifest(
    original_path: Path | str,
    cleaned_path: Path | str,
    *,
    verification_state: str,
    profile: Optional[str] = None,
    categories: Optional[List[str]] = None,
    ruleset_version: str = "",
    report_path: Optional[Path | str] = None,
    include_paths: bool = False,
    timestamp: Optional[str] = None,
) -> AuditManifest:
    """Builds a manifest from real files (read-only; neither file is modified)."""
    original = Path(original_path)
    cleaned = Path(cleaned_path)
    report = Path(report_path) if report_path is not None else None

    manifest = AuditManifest(
        original_sha256=sha256_file(original),
        cleaned_sha256=sha256_file(cleaned),
        original_size=original.stat().st_size,
        cleaned_size=cleaned.stat().st_size,
        verification_state=verification_state,
        profile=profile,
        categories=list(categories or []),
        ruleset_version=ruleset_version,
        generated_utc=timestamp or datetime.datetime.now(datetime.timezone.utc).isoformat(),
        original_path=str(original) if include_paths else None,
        cleaned_path=str(cleaned) if include_paths else None,
    )
    if report is not None:
        manifest.report_sha256 = sha256_file(report)
        manifest.report_path = str(report) if include_paths else None
    return manifest


def write_manifest(path: Path | str, manifest: AuditManifest) -> Path:
    """Atomically writes the manifest as UTF-8 JSON."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=str(destination.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(manifest.to_dict(), handle, ensure_ascii=False, indent=2, sort_keys=True)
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
