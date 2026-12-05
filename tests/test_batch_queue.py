"""Tests for the local persistent batch queue."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.batch_queue import (
    QUEUE_SCHEMA_VERSION,
    BatchQueue,
    BatchQueueError,
    QueueEntry,
)


def _make_file(path: Path, content: bytes = b"data") -> Path:
    path.write_bytes(content)
    return path


def test_missing_queue_is_empty(temp_dir: Path) -> None:
    queue = BatchQueue(temp_dir / "queue.json").load()
    assert len(queue) == 0
    assert queue.pending([]) == []


def test_roundtrip_save_and_load(temp_dir: Path) -> None:
    target = _make_file(temp_dir / "a.jpg")
    queue = BatchQueue(temp_dir / "queue.json")
    queue.load()
    queue.mark_completed(target)
    path = queue.save()
    assert path.exists()

    reloaded = BatchQueue(path).load()
    assert reloaded.is_completed(target)
    assert reloaded.summary()["completed"] == 1
    assert reloaded.summary()["total"] == 1


def test_modified_file_is_not_completed(temp_dir: Path) -> None:
    target = _make_file(temp_dir / "a.jpg", b"one")
    queue = BatchQueue(temp_dir / "queue.json").load()
    queue.mark_completed(target)
    # Touch the file so size+mtime no longer match the recorded identity.
    target.write_bytes(b"two-longer-content")
    assert not queue.is_completed(target)


def test_missing_file_is_not_completed(temp_dir: Path) -> None:
    target = _make_file(temp_dir / "a.jpg")
    queue = BatchQueue(temp_dir / "queue.json").load()
    queue.mark_completed(target)
    target.unlink()
    assert not queue.is_completed(target)


def test_status_transitions(temp_dir: Path) -> None:
    target = _make_file(temp_dir / "a.jpg")
    queue = BatchQueue(temp_dir / "queue.json").load()
    queue.mark_failed(target)
    assert not queue.is_completed(target)
    assert queue.summary()["failed"] == 1
    queue.mark_completed(target)
    assert queue.is_completed(target)
    assert queue.summary()["completed"] == 1
    assert queue.summary()["failed"] == 0


def test_atomic_save_leaves_no_temp_files(temp_dir: Path) -> None:
    target = _make_file(temp_dir / "a.jpg")
    queue_path = temp_dir / "queue.json"
    queue = BatchQueue(queue_path).load()
    queue.mark_completed(target)
    queue.save()
    leftovers = [p.name for p in temp_dir.iterdir() if p.name.startswith(".")]
    assert leftovers == []


def test_rejects_unknown_schema_version(temp_dir: Path) -> None:
    path = temp_dir / "queue.json"
    path.write_text(json.dumps({"schema_version": 999, "entries": []}), encoding="utf-8")
    with pytest.raises(BatchQueueError):
        BatchQueue(path).load()


def test_rejects_unknown_top_level_field(temp_dir: Path) -> None:
    path = temp_dir / "queue.json"
    path.write_text(
        json.dumps(
            {"schema_version": QUEUE_SCHEMA_VERSION, "entries": [], "extra": 1}
        ),
        encoding="utf-8",
    )
    with pytest.raises(BatchQueueError):
        BatchQueue(path).load()


def test_rejects_malformed_json(temp_dir: Path) -> None:
    path = temp_dir / "queue.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(BatchQueueError):
        BatchQueue(path).load()


def test_rejects_bad_entry_status(temp_dir: Path) -> None:
    path = temp_dir / "queue.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": QUEUE_SCHEMA_VERSION,
                "entries": [
                    {"path": "/x", "size": 1, "mtime_ns": 1, "status": "weird"}
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(BatchQueueError):
        BatchQueue(path).load()


def test_pending_filters_completed(temp_dir: Path) -> None:
    a = _make_file(temp_dir / "a.jpg", b"a")
    b = _make_file(temp_dir / "b.jpg", b"b")
    queue = BatchQueue(temp_dir / "queue.json").load()
    queue.mark_completed(a)
    assert queue.pending([a, b]) == [b]


def test_clear_removes_entries(temp_dir: Path) -> None:
    target = _make_file(temp_dir / "a.jpg")
    queue = BatchQueue(temp_dir / "queue.json").load()
    queue.mark_completed(target)
    queue.clear()
    queue.save()
    assert len(BatchQueue(temp_dir / "queue.json").load()) == 0


def test_entry_matches_requires_same_path() -> None:
    entry = QueueEntry(path="/a.jpg", path_key="/a.jpg", size=1, mtime_ns=1)
    assert not entry.matches(Path("/b.jpg"))


def test_completion_is_job_scoped(temp_dir: Path) -> None:
    """A scan-only completion must never suppress a real cleaning job."""
    from modules.batch_queue import QueueJob

    target = _make_file(temp_dir / "a.jpg")
    queue_path = temp_dir / "queue.json"
    queue = BatchQueue(queue_path).load()
    queue.set_job(QueueJob(operation="scan", scan_mode="standard"))
    queue.mark_completed(target)
    queue.save()

    reloaded = BatchQueue(queue_path).load()
    reloaded.set_job(QueueJob(operation="scan", scan_mode="standard"))
    assert reloaded.is_completed(target)
    reloaded.set_job(QueueJob(operation="clean", profile="basic"))
    assert not reloaded.is_completed(target)


def test_job_fingerprint_covers_profile_and_categories(temp_dir: Path) -> None:
    from modules.batch_queue import QueueJob

    basic = QueueJob(operation="clean", profile="basic")
    maximum = QueueJob(operation="clean", profile="maximum")
    selective = QueueJob(operation="clean", categories=("exif",))
    assert basic.job_id != maximum.job_id
    assert basic.job_id != selective.job_id


def test_clean_completion_requires_existing_output(temp_dir: Path) -> None:
    target = _make_file(temp_dir / "a.jpg")
    output = _make_file(temp_dir / "a_clean.jpg", b"cleaned")
    queue = BatchQueue(temp_dir / "queue.json").load()
    queue.mark_completed(target, output_path=output)
    assert queue.is_completed(target, require_output=True)
    output.unlink()
    assert not queue.is_completed(target, require_output=True)


def test_legacy_queue_is_discarded_not_reused(temp_dir: Path) -> None:
    path = temp_dir / "queue.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "entries": [
                    {"path": "/x.jpg", "size": 1, "mtime_ns": 1, "status": "completed"}
                ],
            }
        ),
        encoding="utf-8",
    )
    queue = BatchQueue(path).load()
    assert len(queue) == 0
    assert "not reused" in (queue.load_warning or "")


def test_two_processes_merge_without_losing_updates(temp_dir: Path) -> None:
    from modules.batch_queue import QueueJob

    queue_path = temp_dir / "queue.json"
    a = _make_file(temp_dir / "a.jpg", b"a")
    b = _make_file(temp_dir / "b.jpg", b"b")

    first = BatchQueue(queue_path).load()
    first.set_job(QueueJob(operation="scan"))
    first.mark_completed(a)
    first.save()

    second = BatchQueue(queue_path).load()
    second.set_job(QueueJob(operation="clean", profile="basic"))
    second.mark_completed(b)
    second.save()

    reloaded = BatchQueue(queue_path).load()
    reloaded.set_job(QueueJob(operation="scan"))
    assert reloaded.is_completed(a)
    reloaded.set_job(QueueJob(operation="clean", profile="basic"))
    assert reloaded.is_completed(b)


def test_rejects_mismatched_job_id(temp_dir: Path) -> None:
    path = temp_dir / "queue.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": QUEUE_SCHEMA_VERSION,
                "jobs": [
                    {
                        "job_id": "wrong",
                        "fingerprint": {"operation": "scan"},
                        "entries": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(BatchQueueError):
        BatchQueue(path).load()
