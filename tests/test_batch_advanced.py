"""Tests for batch safety features: scan-only, duplicates, symlinks, limits."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PIL import Image

from modules.batch_processor import BatchProcessor, generate_collision_free_path
from modules.metadata_scanner import MetadataScanner
import config


def _make_image(path: Path, color: str = "red") -> None:
    Image.new("RGB", (24, 24), color).save(path, "JPEG")


def test_scan_only_writes_nothing(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    in_dir.mkdir()
    _make_image(in_dir / "a.jpg")
    _make_image(in_dir / "b.jpg", "blue")

    summary = BatchProcessor().process_batch(in_dir, scan_only=True)
    assert summary.scan_only is True
    assert summary.total_found == 2
    assert summary.success_count == 2
    assert summary.failure_count == 0
    assert all(result.output_path is None for result in summary.file_results)
    assert sorted(p.name for p in in_dir.iterdir()) == ["a.jpg", "b.jpg"]
    assert all(result.privacy_risk for result in summary.file_results)


def test_scan_only_needs_no_output_directory(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    in_dir.mkdir()
    _make_image(in_dir / "a.jpg")
    with pytest.raises(ValueError):
        BatchProcessor().process_batch(in_dir, output_dir=None, scan_only=False)


def test_duplicates_are_skipped_when_requested(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    in_dir.mkdir()
    _make_image(in_dir / "a.jpg", "green")
    (in_dir / "b.jpg").write_bytes((in_dir / "a.jpg").read_bytes())

    summary = BatchProcessor().process_batch(
        in_dir, out_dir, skip_duplicates=True, overwrite=True
    )
    assert summary.skipped_duplicates == 1
    assert len(summary.file_results) == 2
    skipped = [r for r in summary.file_results if r.skipped]
    assert len(skipped) == 1
    assert skipped[0].duplicate_of is not None


def test_symlinks_are_skipped_by_default(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    in_dir.mkdir()
    real = in_dir / "real.jpg"
    _make_image(real)
    link = in_dir / "link.jpg"
    try:
        os.symlink(real, link)
    except (OSError, NotImplementedError):  # pragma: no cover - platform dependent
        pytest.skip("Symlinks are not supported on this platform")

    summary = BatchProcessor().process_batch(in_dir, out_dir, overwrite=True)
    assert summary.skipped_symlinks >= 1
    names = [r.input_path.name for r in summary.file_results]
    assert names == ["real.jpg"]


def test_output_directory_is_excluded_from_recursive_discovery(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    out_dir = in_dir / "cleaned"
    (in_dir / "nested").mkdir(parents=True)
    _make_image(in_dir / "top.jpg")
    _make_image(in_dir / "nested" / "deep.jpg", "blue")

    processor = BatchProcessor()
    first = processor.process_batch(in_dir, out_dir, recursive=True, overwrite=True)
    assert first.total_found == 2
    assert (out_dir / "top.jpg").exists()

    second = processor.process_batch(in_dir, out_dir, recursive=True, overwrite=True)
    assert second.total_found == 2, "cleaned output must not be re-ingested as input"


def test_max_files_limit(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    in_dir.mkdir()
    for index in range(3):
        _make_image(in_dir / f"img{index}.jpg", ["red", "green", "blue"][index])

    summary = BatchProcessor().process_batch(
        in_dir, temp_dir / "out", max_files=2, overwrite=True
    )
    assert summary.total_found == 3
    assert summary.processed_count == 2
    assert len(summary.file_results) == 2


def test_batch_profile_cleaning(jpeg_with_gps_and_date: Path, temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    in_dir.mkdir()
    target = in_dir / "gps.jpg"
    target.write_bytes(jpeg_with_gps_and_date.read_bytes())

    summary = BatchProcessor().process_batch(
        in_dir, out_dir, profile="basic", overwrite=True
    )
    assert summary.failure_count == 0
    cleaned = out_dir / "gps.jpg"
    assert cleaned.exists()

    rescan = MetadataScanner().scan(cleaned)
    assert rescan.categories["gps"].detected is False
    assert rescan.categories["date"].detected is True
    assert summary.file_results[0].verification_outcome in (
        "VERIFIED CLEAN",
        "PARTIALLY CLEANED",
    )


def test_batch_isolates_corrupted_files(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    in_dir.mkdir()
    _make_image(in_dir / "good.jpg")
    (in_dir / "bad.jpg").write_bytes(b"\xff\xd8\xffnot-a-real-jpeg")

    summary = BatchProcessor().process_batch(in_dir, out_dir, overwrite=True)
    assert summary.total_found == 2
    assert summary.success_count == 1
    assert summary.failure_count == 1
    assert (out_dir / "good.jpg").exists()
    assert not (out_dir / "bad.jpg").exists()


# ---------------------------------------------------------------------------
# F-15: accurate batch counters and collision detection
# ---------------------------------------------------------------------------
def test_processed_equals_success_plus_failure(temp_dir: Path) -> None:
    """Every discovered file must land in exactly one of success/failure."""
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    in_dir.mkdir()
    _make_image(in_dir / "good.jpg")
    (in_dir / "bad.jpg").write_bytes(b"\xff\xd8\xffnot-a-real-jpeg")
    summary = BatchProcessor().process_batch(in_dir, out_dir, overwrite=True)
    assert summary.processed_count == summary.success_count + summary.failure_count
    assert summary.processed_count == summary.total_found
    assert summary.failure_count == 1
    assert summary.success_count == 1


def test_collision_free_path_increments(temp_dir: Path) -> None:
    out_dir = temp_dir / "out"
    out_dir.mkdir()
    (out_dir / "a.jpg").write_bytes(b"first")
    first = generate_collision_free_path(out_dir, "a.jpg")
    assert first.name == "a_1.jpg"
    first.write_bytes(b"second")
    second = generate_collision_free_path(out_dir, "a.jpg")
    assert second.name == "a_2.jpg"


def test_max_files_rejects_non_positive(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    in_dir.mkdir()
    _make_image(in_dir / "a.jpg")
    with pytest.raises(ValueError, match="positive integer"):
        BatchProcessor().process_batch(in_dir, temp_dir / "out", max_files=0, overwrite=True)
    with pytest.raises(ValueError, match="positive integer"):
        BatchProcessor().process_batch(in_dir, temp_dir / "out", max_files=-5, overwrite=True)


def test_max_files_rejects_above_ceiling(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    in_dir.mkdir()
    _make_image(in_dir / "a.jpg")
    with pytest.raises(ValueError, match="hard ceiling"):
        BatchProcessor().process_batch(
            in_dir, temp_dir / "out", max_files=config.MAX_BATCH_FILES_CEILING + 1,
            overwrite=True,
        )


def test_max_files_ceiling_is_respected(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    in_dir.mkdir()
    for index in range(5):
        _make_image(in_dir / f"img{index}.jpg", ["red", "green", "blue", "yellow", "black"][index])
    summary = BatchProcessor().process_batch(
        in_dir, temp_dir / "out", max_files=config.MAX_BATCH_FILES_CEILING, overwrite=True
    )
    assert summary.processed_count == 5


def test_scan_only_job_does_not_suppress_later_cleaning(temp_dir: Path) -> None:
    from modules.batch_queue import BatchQueue

    in_dir = temp_dir / "input"
    out_dir = temp_dir / "output"
    in_dir.mkdir()
    _make_image(in_dir / "a.jpg")
    queue_path = temp_dir / "queue.json"

    scan_queue = BatchQueue(queue_path).load()
    BatchProcessor().process_batch(in_dir, scan_only=True, queue=scan_queue)

    clean_queue = BatchQueue(queue_path).load()
    summary = BatchProcessor().process_batch(
        in_dir, out_dir, profile="basic", queue=clean_queue
    )
    assert summary.skipped_queue == 0
    assert summary.processed_count == 1
    assert summary.success_count == 1
    assert (out_dir / "a.jpg").exists()


def test_weaker_profile_does_not_suppress_stronger_profile(temp_dir: Path) -> None:
    from modules.batch_queue import BatchQueue

    in_dir = temp_dir / "input"
    basic_dir = temp_dir / "basic"
    max_dir = temp_dir / "maximum"
    in_dir.mkdir()
    _make_image(in_dir / "a.jpg")
    queue_path = temp_dir / "queue.json"

    first = BatchProcessor().process_batch(
        in_dir, basic_dir, profile="basic", queue=BatchQueue(queue_path).load()
    )
    assert first.skipped_queue == 0
    second = BatchProcessor().process_batch(
        in_dir, max_dir, profile="maximum", queue=BatchQueue(queue_path).load()
    )
    assert second.skipped_queue == 0
    assert second.processed_count == 1
    assert (max_dir / "a.jpg").exists()


def test_queue_skip_is_not_counted_as_processed(temp_dir: Path) -> None:
    from modules.batch_queue import BatchQueue

    in_dir = temp_dir / "input"
    out_dir = temp_dir / "output"
    in_dir.mkdir()
    _make_image(in_dir / "a.jpg")
    queue_path = temp_dir / "queue.json"

    BatchProcessor().process_batch(
        in_dir, out_dir, profile="basic", queue=BatchQueue(queue_path).load()
    )
    repeat = BatchProcessor().process_batch(
        in_dir, out_dir, profile="basic", queue=BatchQueue(queue_path).load()
    )
    assert repeat.total_found == 1
    assert repeat.skipped_queue == 1
    assert repeat.processed_count == 0


# ---------------------------------------------------------------------------
# Issue 3: residual-risk counting, queue semantics, scan-mode propagation
# ---------------------------------------------------------------------------
def test_residual_risk_counts_as_warning_only(
    jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    in_dir.mkdir()
    target = in_dir / "gps_date.jpg"
    target.write_bytes(jpeg_with_gps_and_date.read_bytes())

    summary = BatchProcessor().process_batch(
        in_dir,
        out_dir,
        categories=["gps"],
        overwrite=True,
    )

    assert summary.total_found == 1
    assert summary.processed_count == 1
    assert summary.success_count == 0
    assert summary.warning_count == 1
    assert summary.failure_count == 0
    assert summary.incomplete_count == 0
    assert summary.partially_cleaned_count == 1
    assert summary.processed_count == (
        summary.success_count + summary.warning_count + summary.failure_count
    )

    result = summary.file_results[0]
    assert result.success is False
    assert result.verification_state == "RESIDUAL RISK"
    assert result.verification_outcome == "PARTIALLY CLEANED"
    assert result.removal_status == "COMPLETED"
    assert result.error_message is None


def test_residual_risk_is_recorded_non_completed_for_resume(
    jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    from modules.batch_queue import BatchQueue

    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    in_dir.mkdir()
    target = in_dir / "gps_date.jpg"
    target.write_bytes(jpeg_with_gps_and_date.read_bytes())
    queue_path = temp_dir / "queue.json"
    queue = BatchQueue(queue_path).load()

    summary = BatchProcessor().process_batch(
        in_dir,
        out_dir,
        categories=["gps"],
        overwrite=True,
        queue=queue,
    )

    assert summary.warning_count == 1
    assert summary.file_results[0].success is False
    entry = queue.entries()[0]
    assert entry.status == "failed"
    assert queue.is_completed(target, require_output=True) is False
    assert queue.pending([target]) == [target]

    import json

    document = json.loads(queue_path.read_text(encoding="utf-8"))
    assert document["schema_version"] == 2
    recorded_status = document["jobs"][0]["entries"][0]["status"]
    assert recorded_status == "failed"
    assert recorded_status in {"completed", "failed", "cancelled"}


def test_batch_verification_uses_requested_scan_mode(
    jpeg_with_gps_and_date: Path, temp_dir: Path
) -> None:
    from modules.metadata_verifier import MetadataVerifier

    class RecordingVerifier(MetadataVerifier):
        def __init__(self) -> None:
            super().__init__()
            self.calls: list[dict] = []

        def verify(self, *args, **kwargs):
            self.calls.append(dict(kwargs))
            return super().verify(*args, **kwargs)

    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    in_dir.mkdir()
    target = in_dir / "gps_date.jpg"
    target.write_bytes(jpeg_with_gps_and_date.read_bytes())
    verifier = RecordingVerifier()

    BatchProcessor(verifier=verifier).process_batch(
        in_dir,
        out_dir,
        categories=["all"],
        overwrite=True,
        scan_mode="deep",
    )

    assert verifier.calls, "batch verification was not invoked"
    assert verifier.calls[0].get("scan_mode") == "deep"


# ---------------------------------------------------------------------------
# Issue 4: recursive batch directory layout
# ---------------------------------------------------------------------------
def test_recursive_batch_preserves_relative_directory_layout(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    (in_dir / "nested" / "deeper").mkdir(parents=True)
    _make_image(in_dir / "top.jpg", "red")
    _make_image(in_dir / "nested" / "one.jpg", "green")
    _make_image(in_dir / "nested" / "deeper" / "two.jpg", "blue")

    summary = BatchProcessor().process_batch(
        in_dir, out_dir, recursive=True, overwrite=True
    )

    assert summary.total_found == 3
    assert summary.failure_count == 0
    assert (out_dir / "top.jpg").is_file()
    assert (out_dir / "nested" / "one.jpg").is_file()
    assert (out_dir / "nested" / "deeper" / "two.jpg").is_file()
    assert not (out_dir / "one.jpg").exists()
    assert not (out_dir / "two.jpg").exists()

    layout = {}
    for result in summary.file_results:
        assert result.output_path is not None
        layout[
            result.input_path.resolve().relative_to(in_dir.resolve()).as_posix()
        ] = (
            result.output_path.resolve().relative_to(out_dir.resolve()).as_posix()
        )
    assert layout == {
        "top.jpg": "top.jpg",
        "nested/one.jpg": "nested/one.jpg",
        "nested/deeper/two.jpg": "nested/deeper/two.jpg",
    }


def test_non_recursive_batch_stays_flat(temp_dir: Path) -> None:
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    (in_dir / "nested").mkdir(parents=True)
    _make_image(in_dir / "top.jpg", "red")
    _make_image(in_dir / "nested" / "inner.jpg", "green")

    summary = BatchProcessor().process_batch(in_dir, out_dir, overwrite=True)

    assert summary.total_found == 1
    assert (out_dir / "top.jpg").is_file()
    assert not (out_dir / "nested").exists()
    assert not (out_dir / "inner.jpg").exists()


def test_recursive_collision_suffix_stays_inside_destination_subdirectory(
    temp_dir: Path,
) -> None:
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    (in_dir / "nested").mkdir(parents=True)
    (out_dir / "nested").mkdir(parents=True)
    _make_image(in_dir / "nested" / "photo.jpg", "green")
    existing = out_dir / "nested" / "photo.jpg"
    existing.write_bytes(b"existing-output")

    summary = BatchProcessor().process_batch(
        in_dir, out_dir, recursive=True, overwrite=False
    )

    assert summary.failure_count == 0
    result = summary.file_results[0]
    assert result.output_path.resolve() == (
        out_dir / "nested" / "photo_1.jpg"
    ).resolve()
    assert (out_dir / "nested" / "photo_1.jpg").is_file()
    assert not (out_dir / "photo_1.jpg").exists()
    assert existing.read_bytes() == b"existing-output"


def test_recursive_batch_refuses_input_outside_root(
    temp_dir: Path, monkeypatch
) -> None:
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    outside_dir = temp_dir / "outside"
    in_dir.mkdir()
    outside_dir.mkdir()
    ok = in_dir / "ok.jpg"
    escape = outside_dir / "escape.jpg"
    _make_image(ok, "red")
    _make_image(escape, "blue")

    processor = BatchProcessor()
    monkeypatch.setattr(
        processor,
        "discover_images",
        lambda *args, **kwargs: [ok, escape],
    )

    summary = processor.process_batch(
        in_dir, out_dir, recursive=True, overwrite=True
    )

    assert summary.total_found == 2
    assert summary.failure_count == 1
    assert summary.success_count == 1
    assert (out_dir / "ok.jpg").is_file()
    assert not (out_dir / "escape.jpg").exists()
    failed = [r for r in summary.file_results if not r.success]
    assert len(failed) == 1
    assert failed[0].input_path == escape
    assert failed[0].error_message
    assert "outside" in failed[0].error_message.lower()


def test_recursive_batch_accepts_mixed_path_forms(
    temp_dir: Path, monkeypatch
) -> None:
    """Containment compares canonical paths, not raw path-form strings.

    Simulates the Windows short-path (8.3) versus resolved long-path mismatch
    on every platform by returning relative discovered paths while the batch
    root is resolved to an absolute path.
    """
    in_dir = temp_dir / "input"
    out_dir = temp_dir / "out"
    (in_dir / "nested").mkdir(parents=True)
    _make_image(in_dir / "nested" / "photo.jpg", "green")
    monkeypatch.chdir(temp_dir)
    processor = BatchProcessor()
    monkeypatch.setattr(
        processor,
        "discover_images",
        lambda *args, **kwargs: [Path("input") / "nested" / "photo.jpg"],
    )

    summary = processor.process_batch(
        in_dir, out_dir, recursive=True, overwrite=True
    )

    assert summary.total_found == 1
    assert summary.failure_count == 0
    assert summary.success_count == 1
    assert (out_dir / "nested" / "photo.jpg").is_file()
    assert not (out_dir / "photo.jpg").exists()
