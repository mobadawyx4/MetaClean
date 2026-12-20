"""CLI tests for the Share Check command (human, JSON, exit codes, safe copy)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import config
from modules.share_check import (
    SAFE_COPY_RESIDUAL_RISK,
    SAFE_COPY_UNVERIFIED,
    SAFE_COPY_VERIFIED_CLEAN,
    UNMEASURED_VERDICT,
    SafeCopyResult,
)
from main import _safe_copy_exit_code

ROOT = Path(__file__).resolve().parents[1]
MASTER = ROOT / "experiments" / "share-check" / "master.jpg"


def run_cli(*args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "main.py"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=ROOT,
        timeout=timeout,
        env=os.environ.copy(),
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_share_check_human_output_is_honest_and_masked(
    jpeg_with_gps_and_date: Path,
) -> None:
    result = run_cli(
        "share-check",
        str(jpeg_with_gps_and_date),
        "--platform",
        "whatsapp",
        "--mode",
        "photo",
        "--no-color",
    )
    assert result.returncode == config.EXIT_SUCCESS
    out = result.stdout
    assert UNMEASURED_VERDICT in out
    assert "Profile status: not measured yet" in out
    assert "Receiver exposure: not measured yet — no prediction is made." in out
    assert "Platform stripping is never guaranteed." in out
    assert "[MASKED]" in out
    assert "heuristic" in out.lower()
    # Raw sensitive values and coordinates must never appear in the output.
    assert "37.7746" not in out
    assert "122.4194" not in out
    assert "2026:06:15" not in out


def test_share_check_json_is_machine_readable_and_masked(
    jpeg_with_gps_and_date: Path,
) -> None:
    result = run_cli(
        "share-check",
        str(jpeg_with_gps_and_date),
        "--platform",
        "telegram",
        "--mode",
        "photo",
        "--json",
    )
    assert result.returncode == config.EXIT_SUCCESS, result.stderr
    payload = json.loads(result.stdout)
    assert payload["profile_status"] == "not measured yet"
    assert payload["profile"]["status"] == "not measured yet"
    assert payload["profile"]["measured"] is False
    assert payload["profile"]["categories"] == {}
    assert payload["measured_profile"] is False
    assert payload["verdict"] == UNMEASURED_VERDICT
    assert payload["receiver_exposures"] == []
    assert payload["values_masked"] is True
    assert payload["safe_copy"] is None
    assert payload["sensitive_categories"]
    for category in payload["sensitive_categories"]:
        for finding in category["findings"]:
            assert finding["value_preview"] == "[MASKED]"
    assert "37.7746" not in result.stdout
    assert "2026:06:15" not in result.stdout


def test_share_check_accepts_documented_mode_alias(
    jpeg_with_gps_and_date: Path,
) -> None:
    result = run_cli(
        "share-check",
        str(jpeg_with_gps_and_date),
        "--platform",
        "whatsapp",
        "--mode",
        "doc",
        "--json",
    )
    assert result.returncode == config.EXIT_SUCCESS, result.stderr
    payload = json.loads(result.stdout)
    assert payload["profile"]["key"] == "whatsapp-document"
    assert payload["profile_status"] == "not measured yet"


def test_share_check_usage_errors_exit_3(
    jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    unknown_mode = run_cli(
        "share-check", str(jpeg_with_gps_and_date),
        "--platform", "whatsapp", "--mode", "carrier-pigeon",
    )
    assert unknown_mode.returncode == config.EXIT_USAGE_ERROR
    assert "Unknown mode" in unknown_mode.stderr

    unknown_platform = run_cli(
        "share-check", str(jpeg_with_gps_and_date),
        "--platform", "signal", "--mode", "photo",
    )
    assert unknown_platform.returncode == config.EXIT_USAGE_ERROR

    output_without_prepare = run_cli(
        "share-check", str(jpeg_with_gps_and_date),
        "--platform", "whatsapp", "--mode", "photo",
        "--output-dir", str(temp_dir),
    )
    assert output_without_prepare.returncode == config.EXIT_USAGE_ERROR
    assert "--output-dir requires --prepare-safe-copy" in output_without_prepare.stderr


def test_share_check_invalid_image_exits_2(temp_dir: Path) -> None:
    missing = temp_dir / "missing.jpg"
    result = run_cli(
        "share-check", str(missing), "--platform", "whatsapp", "--mode", "photo"
    )
    assert result.returncode == config.EXIT_FAIL
    assert "ERROR" in result.stderr or "error" in result.stderr.lower()


def test_share_check_safe_copy_success_exit_0_and_original_untouched(
    jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    original_hash = _sha256(jpeg_with_gps_and_date)
    output_dir = temp_dir / "safe-copy"

    result = run_cli(
        "share-check",
        str(jpeg_with_gps_and_date),
        "--platform",
        "whatsapp",
        "--mode",
        "hd",
        "--prepare-safe-copy",
        "--output-dir",
        str(output_dir),
        "--no-color",
    )

    assert result.returncode == config.EXIT_SUCCESS, result.stdout + result.stderr
    out = result.stdout
    assert "Safe copy (maximum profile): VERIFIED CLEAN" in out
    assert "Original unchanged: yes" in out
    assert "The safe copy was independently verified clean." in out
    assert _sha256(jpeg_with_gps_and_date) == original_hash
    copy_path = output_dir / "gps_date_safe_copy.jpg"
    assert copy_path.is_file()
    assert _sha256(copy_path) != original_hash


def test_share_check_safe_copy_json_reports_verified_result(
    jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    result = run_cli(
        "share-check",
        str(jpeg_with_gps_and_date),
        "--platform",
        "facebook",
        "--mode",
        "post",
        "--prepare-safe-copy",
        "--output-dir",
        str(temp_dir),
        "--json",
    )
    assert result.returncode == config.EXIT_SUCCESS, result.stderr
    payload = json.loads(result.stdout)
    safe = payload["safe_copy"]
    assert safe["state"] == SAFE_COPY_VERIFIED_CLEAN
    assert safe["success"] is True
    assert safe["profile"] == "maximum"
    assert safe["original_unchanged"] is True
    assert safe["values_masked"] is True
    assert Path(safe["output_path"]).is_file()
    assert payload["profile_status"] == "not measured yet"


def test_share_check_safe_copy_unverified_exits_2(
    jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    original_hash = _sha256(jpeg_with_gps_and_date)
    blocking_file = temp_dir / "not-a-directory"
    blocking_file.write_text("occupied", encoding="utf-8")

    result = run_cli(
        "share-check",
        str(jpeg_with_gps_and_date),
        "--platform",
        "whatsapp",
        "--mode",
        "photo",
        "--prepare-safe-copy",
        "--output-dir",
        str(blocking_file),
        "--json",
    )

    assert result.returncode == config.EXIT_FAIL
    payload = json.loads(result.stdout)
    assert payload["safe_copy"]["state"] == SAFE_COPY_UNVERIFIED
    assert payload["safe_copy"]["success"] is False
    assert payload["safe_copy"]["output_path"] is None
    assert _sha256(jpeg_with_gps_and_date) == original_hash


def test_share_check_safe_copy_residual_risk_exits_1(tmp_path: Path) -> None:
    if not MASTER.is_file() or shutil.which("exiftool") is None:
        import pytest

        pytest.skip("Synthetic master and ExifTool are required for residual-risk test")
    original_hash = _sha256(MASTER)
    output_dir = tmp_path / "safe"

    result = run_cli(
        "share-check",
        str(MASTER),
        "--platform",
        "whatsapp",
        "--mode",
        "document",
        "--prepare-safe-copy",
        "--output-dir",
        str(output_dir),
        "--no-color",
    )

    assert result.returncode == config.EXIT_WARNING, result.stdout + result.stderr
    assert "Safe copy (maximum profile): RESIDUAL RISK" in result.stdout
    assert "Residual risk remains" in result.stdout
    assert _sha256(MASTER) == original_hash


def test_safe_copy_exit_code_mapping() -> None:
    def result(state: str, *, original_unchanged: bool = True) -> SafeCopyResult:
        return SafeCopyResult(
            source_path=Path("source.jpg"),
            output_path=Path("safe.jpg"),
            state=state,
            reason="test",
            original_unchanged=original_unchanged,
            original_sha256="abc",
        )

    assert _safe_copy_exit_code(result(SAFE_COPY_VERIFIED_CLEAN)) == config.EXIT_SUCCESS
    assert (
        _safe_copy_exit_code(result(SAFE_COPY_VERIFIED_CLEAN, original_unchanged=False))
        == config.EXIT_FAIL
    )
    assert _safe_copy_exit_code(result(SAFE_COPY_RESIDUAL_RISK)) == config.EXIT_WARNING
    assert _safe_copy_exit_code(result(SAFE_COPY_UNVERIFIED)) == config.EXIT_FAIL
