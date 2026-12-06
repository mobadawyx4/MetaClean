"""End-to-end CLI tests: exit codes, quiet/color output, reports."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args: str, timeout: int = 90) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "main.py"), *args],
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=timeout,
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_version_flag() -> None:
    result = run_cli("--version")
    assert result.returncode == 0
    assert "MetaClean 2.0.4" in result.stdout


def test_info_json_is_machine_readable() -> None:
    result = run_cli("info", "--json")
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["name"] == "MetaClean"
    assert payload["scan_modes"] == ["standard", "deep", "privacy", "full"]
    assert {p["key"] for p in payload["profiles"]} == {
        "basic", "location", "personal", "maximum", "custom"
    }
    assert len(payload["privacy_levels"]) == 5
    assert payload["exit_codes"]["0"].startswith("success")


def test_scan_quiet_has_no_stdout(clean_jpeg: Path) -> None:
    result = run_cli("scan", str(clean_jpeg), "-q")
    assert result.returncode == 0
    assert result.stdout.strip() == ""


def test_scan_no_color(temp_dir: Path) -> None:
    image = temp_dir / "color.jpg"
    from PIL import Image
    Image.new("RGB", (16, 16), "red").save(image, "JPEG")

    result = run_cli("scan", str(image), "--no-color")
    assert result.returncode == 0
    assert "\033[" not in result.stdout


def test_scan_invalid_file_exits_2(temp_dir: Path) -> None:
    missing = temp_dir / "missing.jpg"
    result = run_cli("scan", str(missing))
    assert result.returncode == 2
    assert "validation failed" in result.stderr.lower()


def test_scan_fail_on_risk(jpeg_with_gps_and_date: Path) -> None:
    result = run_cli("scan", str(jpeg_with_gps_and_date), "--fail-on-risk", "-q")
    assert result.returncode == 1


def test_clean_verify_roundtrip(jpeg_with_gps_and_date: Path, temp_dir: Path) -> None:
    original_hash = _sha256(jpeg_with_gps_and_date)
    output = temp_dir / "cli_clean.jpg"

    clean = run_cli(
        "clean", str(jpeg_with_gps_and_date),
        "--profile", "maximum", "--output", str(output), "--yes", "-q",
    )
    assert clean.returncode == 0, clean.stderr
    assert output.exists()
    assert _sha256(jpeg_with_gps_and_date) == original_hash

    verify = run_cli(
        "verify", str(output),
        "--profile", "maximum", "--original", str(jpeg_with_gps_and_date), "-q",
    )
    assert verify.returncode == 0, verify.stderr


def test_clean_dry_run_creates_no_output(jpeg_with_gps_and_date: Path, temp_dir: Path) -> None:
    output = temp_dir / "dry_run.jpg"
    original_hash = _sha256(jpeg_with_gps_and_date)

    result = run_cli(
        "clean", str(jpeg_with_gps_and_date),
        "--profile", "maximum", "--output", str(output), "--dry-run", "-q",
    )

    assert result.returncode == 0, result.stderr
    assert not output.exists()
    assert _sha256(jpeg_with_gps_and_date) == original_hash
    assert "Cleaning plan" in result.stdout
    assert "Will remove:" in result.stdout
    assert "Will preserve:" in result.stdout
    assert "Dry run" in result.stdout


def test_clean_dry_run_rejects_missing_input(temp_dir: Path) -> None:
    result = run_cli(
        "clean", str(temp_dir / "missing.jpg"), "--dry-run", "-q"
    )
    assert result.returncode != 0
    assert "does not exist" in result.stderr


def test_clean_dry_run_reports_appended_data(
    temp_dir: Path, clean_jpeg: Path
) -> None:
    source = temp_dir / "appended.jpg"
    source.write_bytes(clean_jpeg.read_bytes() + b"\xde\xad\xbe\xef")
    output = temp_dir / "appended_clean.jpg"

    result = run_cli(
        "clean", str(source), "--output", str(output), "--dry-run", "-q",
    )

    assert result.returncode == 0, result.stderr
    assert not output.exists()
    assert "trailing byte" in result.stdout.lower()


def test_clean_selective_reports_warning(jpeg_with_exif: Path, temp_dir: Path) -> None:
    output = temp_dir / "selective.jpg"
    result = run_cli(
        "clean", str(jpeg_with_exif),
        "--profile", "location", "--output", str(output), "--yes",
    )
    # Location profile leaves author data intact, so verification is partial.
    assert result.returncode == 1
    assert "PARTIALLY CLEANED" in result.stdout
    assert output.exists()


def test_report_defaults_to_redacted(jpeg_with_gps_and_date: Path, temp_dir: Path) -> None:
    output = temp_dir / "report.json"
    result = run_cli("report", str(jpeg_with_gps_and_date), "-o", str(output), "-q")
    assert result.returncode == 0, result.stderr
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["report"]["redacted"] is True
    assert data["gps"]["latitude"] == "[REDACTED]"


def test_report_unredacted_opt_in_warns(jpeg_with_gps_and_date: Path, temp_dir: Path) -> None:
    output = temp_dir / "plain.json"
    result = run_cli(
        "report", str(jpeg_with_gps_and_date),
        "-o", str(output), "--no-redact", "--yes", "-q",
    )
    assert result.returncode == 0
    assert "unredacted sensitive" in result.stderr.lower()
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["report"]["redacted"] is False
    assert isinstance(data["gps"]["latitude"], float)


def test_scan_html_report(temp_dir: Path) -> None:
    from PIL import Image
    image = temp_dir / "html.jpg"
    Image.new("RGB", (16, 16), "green").save(image, "JPEG")
    output = temp_dir / "scan.html"

    result = run_cli(
        "scan", str(image), "--report", str(output), "--format", "html", "-q"
    )
    assert result.returncode == 0, result.stderr
    assert output.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_batch_scan_only_json(temp_dir: Path) -> None:
    from PIL import Image
    in_dir = temp_dir / "batch"
    in_dir.mkdir()
    Image.new("RGB", (16, 16), "red").save(in_dir / "a.jpg", "JPEG")
    Image.new("RGB", (16, 16), "blue").save(in_dir / "b.jpg", "JPEG")
    report = temp_dir / "summary.json"

    result = run_cli(
        "batch", str(in_dir), "--scan-only", "--format", "json",
        "--report", str(report), "-q",
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["summary"]["scan_only"] is True
    assert data["summary"]["total"] == 2
    assert len(data["results"]) == 2


def test_usage_error_exit_code() -> None:
    result = run_cli("this-command-does-not-exist")
    assert result.returncode == 3
    assert "error" in result.stderr.lower()


def test_help_exits_zero() -> None:
    result = run_cli("--help")
    assert result.returncode == 0
    assert "scan" in result.stdout
    assert "info" in result.stdout


def test_plan_save_and_execute(jpeg_with_gps_and_date: Path, temp_dir: Path) -> None:
    original_hash = _sha256(jpeg_with_gps_and_date)
    output = temp_dir / "planned_clean.jpg"
    plan_file = temp_dir / "plan.json"

    built = run_cli(
        "plan", "--image", str(jpeg_with_gps_and_date),
        "--profile", "maximum", "--output", str(output),
        "--save", str(plan_file),
    )
    assert built.returncode == 0, built.stderr
    assert plan_file.exists()
    assert not output.exists()
    assert _sha256(jpeg_with_gps_and_date) == original_hash

    executed = run_cli("plan", "--execute", str(plan_file), "--yes")
    assert executed.returncode == 0, executed.stdout + executed.stderr
    assert output.exists()
    assert _sha256(jpeg_with_gps_and_date) == original_hash


def test_plan_execute_rejects_changed_source(
    jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    output = temp_dir / "stale_clean.jpg"
    plan_file = temp_dir / "stale_plan.json"
    built = run_cli(
        "plan", "--image", str(jpeg_with_gps_and_date),
        "--profile", "maximum", "--output", str(output),
        "--save", str(plan_file),
    )
    assert built.returncode == 0, built.stderr

    # Change the source after the plan was reviewed.
    jpeg_with_gps_and_date.write_bytes(jpeg_with_gps_and_date.read_bytes() + b"\x00")
    executed = run_cli("plan", "--execute", str(plan_file), "--yes")
    assert executed.returncode == 3
    assert "no longer matches" in executed.stderr.lower()
    assert not output.exists()


def test_batch_all_queue_skipped_is_not_success(
    jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    in_dir = temp_dir / "input"
    in_dir.mkdir()
    target = in_dir / "a.jpg"
    target.write_bytes(jpeg_with_gps_and_date.read_bytes())
    out_dir = temp_dir / "out"
    queue_path = temp_dir / "queue.json"

    first = run_cli(
        "batch", str(in_dir), "--output-dir", str(out_dir),
        "--profile", "basic", "--queue", str(queue_path), "--yes",
    )
    assert first.returncode in (0, 1, 2), first.stderr
    second = run_cli(
        "batch", str(in_dir), "--output-dir", str(out_dir),
        "--profile", "basic", "--queue", str(queue_path), "--yes",
    )
    assert "Skipped by queue:        1" in second.stdout
    assert second.returncode != 0


def test_scan_escapes_terminal_control_in_metadata(temp_dir: Path) -> None:
    import struct

    from PIL import Image

    path = temp_dir / "escape.jpg"
    Image.new("RGB", (16, 16), "red").save(path, "JPEG")
    payload = b"safe\x1b]0;pwned\x07text"
    comment = b"\xff\xfe" + struct.pack(">H", len(payload) + 2) + payload
    data = path.read_bytes()
    path.write_bytes(data[:2] + comment + data[2:])

    result = run_cli("scan", str(path), "--detailed", "--no-color")
    assert result.returncode == 0
    assert "\x1b]" not in result.stdout
    assert "pwned" in result.stdout  # shown as inert escaped text
