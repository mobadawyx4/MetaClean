"""Tests for the optional audit manifest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from modules.audit_manifest import (
    MANIFEST_DISCLAIMER,
    MANIFEST_SCHEMA_VERSION,
    build_manifest,
    sha256_file,
    write_manifest,
)


def test_sha256_matches_hashlib(temp_dir: Path) -> None:
    target = temp_dir / "a.bin"
    target.write_bytes(b"hello world")
    assert sha256_file(target) == hashlib.sha256(b"hello world").hexdigest()


def test_build_manifest_hashes_both_files(temp_dir: Path) -> None:
    original = temp_dir / "orig.jpg"
    cleaned = temp_dir / "clean.jpg"
    original.write_bytes(b"original")
    cleaned.write_bytes(b"cleaned")
    manifest = build_manifest(original, cleaned, verification_state="CLEAN")
    assert manifest.original_sha256 == hashlib.sha256(b"original").hexdigest()
    assert manifest.cleaned_sha256 == hashlib.sha256(b"cleaned").hexdigest()
    assert manifest.verification_state == "CLEAN"


def test_manifest_omits_paths_by_default(temp_dir: Path) -> None:
    original = temp_dir / "orig.jpg"
    cleaned = temp_dir / "clean.jpg"
    original.write_bytes(b"a")
    cleaned.write_bytes(b"b")
    manifest = build_manifest(original, cleaned, verification_state="CLEAN")
    data = manifest.to_dict()
    assert data["files"]["original"]["path"] is None
    assert data["files"]["cleaned"]["path"] is None


def test_manifest_can_include_paths(temp_dir: Path) -> None:
    original = temp_dir / "orig.jpg"
    cleaned = temp_dir / "clean.jpg"
    original.write_bytes(b"a")
    cleaned.write_bytes(b"b")
    manifest = build_manifest(
        original, cleaned, verification_state="CLEAN", include_paths=True
    )
    data = manifest.to_dict()
    assert data["files"]["original"]["path"] == str(original)


def test_manifest_includes_report_hash(temp_dir: Path) -> None:
    original = temp_dir / "orig.jpg"
    cleaned = temp_dir / "clean.jpg"
    report = temp_dir / "report.json"
    original.write_bytes(b"a")
    cleaned.write_bytes(b"b")
    report.write_bytes(b"report-bytes")
    manifest = build_manifest(
        original, cleaned, verification_state="CLEAN", report_path=report
    )
    assert manifest.report_sha256 == hashlib.sha256(b"report-bytes").hexdigest()


def test_manifest_has_disclaimer(temp_dir: Path) -> None:
    original = temp_dir / "orig.jpg"
    cleaned = temp_dir / "clean.jpg"
    original.write_bytes(b"a")
    cleaned.write_bytes(b"b")
    data = build_manifest(original, cleaned, verification_state="CLEAN").to_dict()
    assert data["disclaimer"] == MANIFEST_DISCLAIMER
    assert data["manifest_schema_version"] == MANIFEST_SCHEMA_VERSION


def test_write_manifest_is_json(temp_dir: Path) -> None:
    original = temp_dir / "orig.jpg"
    cleaned = temp_dir / "clean.jpg"
    original.write_bytes(b"a")
    cleaned.write_bytes(b"b")
    manifest = build_manifest(
        original,
        cleaned,
        verification_state="CLEAN",
        profile="maximum",
        categories=["all"],
        ruleset_version="2026.12.1",
    )
    out = write_manifest(temp_dir / "manifest.json", manifest)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["verification_state"] == "CLEAN"
    assert data["profile"] == "maximum"
    assert data["ruleset_version"] == "2026.12.1"


def test_write_manifest_atomic_no_temp(temp_dir: Path) -> None:
    original = temp_dir / "orig.jpg"
    cleaned = temp_dir / "clean.jpg"
    original.write_bytes(b"a")
    cleaned.write_bytes(b"b")
    manifest = build_manifest(original, cleaned, verification_state="CLEAN")
    write_manifest(temp_dir / "manifest.json", manifest)
    leftovers = [p.name for p in temp_dir.iterdir() if p.name.startswith(".")]
    assert leftovers == []


def test_build_manifest_missing_file_raises(temp_dir: Path) -> None:
    with pytest.raises(OSError):
        build_manifest(
            temp_dir / "missing.jpg",
            temp_dir / "also_missing.jpg",
            verification_state="CLEAN",
        )
