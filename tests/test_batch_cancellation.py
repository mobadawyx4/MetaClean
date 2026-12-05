"""Tests for cooperative batch cancellation and queue-based resume."""

from __future__ import annotations

import threading
from pathlib import Path

from PIL import Image

from modules.batch_processor import BatchProcessor
from modules.batch_queue import BatchQueue, QueueJob


def _make_images(directory: Path, count: int) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for index in range(count):
        Image.new("RGB", (16, 16), (index * 20, 40, 80)).save(
            directory / f"img{index}.jpg", "JPEG"
        )


def test_cancel_set_before_start_processes_nothing(temp_dir: Path) -> None:
    in_dir = temp_dir / "in"
    out_dir = temp_dir / "out"
    _make_images(in_dir, 3)
    event = threading.Event()
    event.set()

    summary = BatchProcessor().process_batch(
        input_dir=in_dir,
        output_dir=out_dir,
        categories="all",
        overwrite=True,
        cancel_event=event,
    )

    assert summary.cancelled is True
    assert summary.total_found == 3
    assert summary.success_count == 0
    assert summary.cancelled_count == 3
    assert list(out_dir.glob("*.jpg")) == []


def test_cancel_between_files_keeps_completed(temp_dir: Path) -> None:
    in_dir = temp_dir / "in"
    out_dir = temp_dir / "out"
    _make_images(in_dir, 4)
    event = threading.Event()

    def progress(_item, current, _total) -> None:
        # Set the flag after the first file completes.
        if current == 1:
            event.set()

    summary = BatchProcessor().process_batch(
        input_dir=in_dir,
        output_dir=out_dir,
        categories="all",
        overwrite=True,
        cancel_event=event,
        progress_callback=progress,
    )

    assert summary.cancelled is True
    assert summary.success_count == 1
    assert summary.cancelled_count == 3
    outputs = sorted(out_dir.glob("*.jpg"))
    assert len(outputs) == 1  # only the first file was written


def test_queue_skips_already_completed(temp_dir: Path) -> None:
    in_dir = temp_dir / "in"
    out_dir = temp_dir / "out"
    _make_images(in_dir, 2)
    queue_path = temp_dir / "queue.json"

    first = BatchProcessor().process_batch(
        input_dir=in_dir,
        output_dir=out_dir,
        categories="all",
        overwrite=True,
        queue=BatchQueue(queue_path).load(),
    )
    assert first.skipped_queue == 0
    assert first.success_count == 2

    second = BatchProcessor().process_batch(
        input_dir=in_dir,
        output_dir=out_dir,
        categories="all",
        overwrite=True,
        queue=BatchQueue(queue_path).load(),
    )
    assert second.skipped_queue == 2
    assert second.success_count == 0


def test_queue_does_not_skip_failed(temp_dir: Path) -> None:
    in_dir = temp_dir / "in"
    out_dir = temp_dir / "out"
    _make_images(in_dir, 1)
    queue_path = temp_dir / "queue.json"
    queue = BatchQueue(queue_path).load()
    target = in_dir / "img0.jpg"
    queue.mark_failed(target)
    queue.save()

    summary = BatchProcessor().process_batch(
        input_dir=in_dir,
        output_dir=out_dir,
        categories="all",
        overwrite=True,
        queue=BatchQueue(queue_path).load(),
    )
    assert summary.skipped_queue == 0
    assert summary.success_count == 1


def test_queue_records_after_processing(temp_dir: Path) -> None:
    in_dir = temp_dir / "in"
    out_dir = temp_dir / "out"
    _make_images(in_dir, 2)
    queue_path = temp_dir / "queue.json"

    BatchProcessor().process_batch(
        input_dir=in_dir,
        output_dir=out_dir,
        categories="all",
        overwrite=True,
        queue=BatchQueue(queue_path).load(),
    )
    reloaded = BatchQueue(queue_path).load()
    assert reloaded.summary()["completed"] == 2
    reloaded.set_job(
        QueueJob(
            operation="clean",
            categories=("all",),
            output_dir=str(out_dir),
            overwrite=True,
        )
    )
    assert reloaded.is_completed(in_dir / "img0.jpg", require_output=True)
