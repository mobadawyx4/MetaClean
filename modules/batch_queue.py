"""Local-only, job-scoped persistent batch queue (2.0.2).

The queue exists so a long batch can be interrupted (Ctrl+C, a crash, or a
closed window) and resumed without re-processing files that already completed.

Design constraints:

* **Local only.** The queue is a single JSON file on the user's machine.  There
  is no network access, no background service, and no telemetry.
* **No extracted metadata.** Only file identity (path, size, mtime, optional
  platform identity), the output path for completed cleaning work, a coarse
  status and a job fingerprint are stored.  No metadata values and no user
  identity are stored.
* **Job-scoped.** A completion only applies to the exact job that produced it:
  operation, resolved profile/categories, scan mode, output directory and the
  remaining processing options.  A scan-only run or a weaker clean can never
  suppress a different cleaning job.
* **Atomic writes.** The queue is written to a temporary file in the same
  directory and moved into place with :func:`os.replace`.
* **Inter-process safe.** A short-lived lock file serialises save operations;
  each save re-reads and merges the on-disk queue so two batch processes do not
  lose each other's updates.
* **Versioned.** Unknown schemas and malformed documents are rejected.  A
  2.0.1 queue is known to be unscoped and is deliberately not reused; its
  entries are discarded so files are reprocessed safely.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

QUEUE_SCHEMA_VERSION = 2
LEGACY_QUEUE_SCHEMA_VERSION = 1
MAX_QUEUE_DOCUMENT_BYTES = 16 * 1024 * 1024
LOCK_TIMEOUT_SECONDS = 10.0
LOCK_STALE_SECONDS = 120.0

_ALLOWED_STATUSES = frozenset({"completed", "failed", "cancelled"})
_ALLOWED_KEYS = frozenset({"schema_version", "jobs"})
_JOB_KEYS = frozenset({"job_id", "fingerprint", "entries"})
_ENTRY_KEYS = frozenset(
    {
        "path",
        "path_key",
        "size",
        "mtime_ns",
        "ctime_ns",
        "inode",
        "device",
        "status",
        "output_path",
    }
)
_FINGERPRINT_KEYS = frozenset(
    {
        "operation",
        "profile",
        "categories",
        "scan_mode",
        "output_dir",
        "overwrite",
        "recursive",
        "follow_symlinks",
        "skip_duplicates",
        "max_files",
    }
)


class BatchQueueError(ValueError):
    """Raised when a queue document cannot be trusted."""


def normalize_path(path: Path | str) -> str:
    """Return a comparison key that is absolute, resolved and case-normalised.

    ``realpath`` follows symlinks so the same target cannot appear under two
    spellings.  ``normcase`` makes Windows comparisons case-insensitive while
    preserving POSIX case sensitivity.
    """
    raw = os.path.realpath(os.path.abspath(os.fspath(path)))
    return os.path.normcase(raw)


def _validate_optional_int(raw: object, name: str, index: int) -> Optional[int]:
    if raw is None:
        return None
    if not isinstance(raw, int) or isinstance(raw, bool) or raw < 0:
        raise BatchQueueError(f"Queue entry {index} has an invalid {name}.")
    return raw


@dataclass(frozen=True)
class QueueJob:
    """The scope of one resumable operation."""

    operation: str
    profile: Optional[str] = None
    categories: Tuple[str, ...] = ()
    scan_mode: str = "standard"
    output_dir: Optional[str] = None
    overwrite: bool = False
    recursive: bool = False
    follow_symlinks: bool = False
    skip_duplicates: bool = False
    max_files: Optional[int] = None

    def __post_init__(self) -> None:
        if self.operation not in {"scan", "clean", "default"}:
            raise BatchQueueError(
                f"Unsupported queue operation '{self.operation}'."
            )
        object.__setattr__(
            self, "categories", tuple(sorted({str(c).strip().lower() for c in self.categories if str(c).strip()}))
        )
        if self.output_dir:
            object.__setattr__(self, "output_dir", normalize_path(self.output_dir))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "operation": self.operation,
            "profile": self.profile,
            "categories": list(self.categories),
            "scan_mode": self.scan_mode,
            "output_dir": self.output_dir,
            "overwrite": bool(self.overwrite),
            "recursive": bool(self.recursive),
            "follow_symlinks": bool(self.follow_symlinks),
            "skip_duplicates": bool(self.skip_duplicates),
            "max_files": self.max_files,
        }

    @property
    def job_id(self) -> str:
        material = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]

    @property
    def label(self) -> str:
        parts = [self.operation]
        if self.profile:
            parts.append(f"profile={self.profile}")
        if self.categories:
            parts.append("categories=" + ",".join(self.categories))
        parts.append(f"scan={self.scan_mode}")
        if self.output_dir:
            parts.append(f"output={self.output_dir}")
        return " ".join(parts)

    @classmethod
    def from_dict(cls, raw: object) -> "QueueJob":
        if not isinstance(raw, dict):
            raise BatchQueueError("Queue job fingerprint must be an object.")
        unknown = set(raw) - _FINGERPRINT_KEYS
        if unknown:
            raise BatchQueueError(
                "Queue job fingerprint contains unsupported fields: "
                + ", ".join(sorted(unknown))
            )
        operation = raw.get("operation")
        if not isinstance(operation, str):
            raise BatchQueueError("Queue job has no valid operation.")
        profile = raw.get("profile")
        if profile is not None and not isinstance(profile, str):
            raise BatchQueueError("Queue job has an invalid profile.")
        categories = raw.get("categories", [])
        if not isinstance(categories, list) or not all(isinstance(c, str) for c in categories):
            raise BatchQueueError("Queue job has invalid categories.")
        scan_mode = raw.get("scan_mode", "standard")
        if not isinstance(scan_mode, str):
            raise BatchQueueError("Queue job has an invalid scan mode.")
        output_dir = raw.get("output_dir")
        if output_dir is not None and not isinstance(output_dir, str):
            raise BatchQueueError("Queue job has an invalid output directory.")
        bools: Dict[str, bool] = {}
        for name in ("overwrite", "recursive", "follow_symlinks", "skip_duplicates"):
            value = raw.get(name, False)
            if not isinstance(value, bool):
                raise BatchQueueError(f"Queue job has an invalid {name} flag.")
            bools[name] = value
        max_files = raw.get("max_files")
        if max_files is not None and (
            not isinstance(max_files, int) or isinstance(max_files, bool) or max_files <= 0
        ):
            raise BatchQueueError("Queue job has an invalid max_files value.")
        return cls(
            operation=operation,
            profile=profile,
            categories=tuple(categories),
            scan_mode=scan_mode,
            output_dir=output_dir,
            overwrite=bools["overwrite"],
            recursive=bools["recursive"],
            follow_symlinks=bools["follow_symlinks"],
            skip_duplicates=bools["skip_duplicates"],
            max_files=max_files,
        )


DEFAULT_JOB = QueueJob(operation="default")


@dataclass
class QueueEntry:
    """One file recorded in a batch queue."""

    path: str
    path_key: str
    size: int
    mtime_ns: int
    status: str = "completed"
    output_path: Optional[str] = None
    ctime_ns: Optional[int] = None
    inode: Optional[int] = None
    device: Optional[int] = None

    def matches(self, other: Path | str, *, require_output: bool = False) -> bool:
        """True when ``other`` currently points at the same file version."""
        target = Path(other)
        if self.path_key != normalize_path(target):
            return False
        try:
            stat = target.stat()
        except OSError:
            return False
        if self.size != stat.st_size or self.mtime_ns != stat.st_mtime_ns:
            return False
        if self.ctime_ns is not None and self.ctime_ns != stat.st_ctime_ns:
            return False
        if self.inode is not None and getattr(stat, "st_ino", None) not in (None, self.inode):
            return False
        if self.device is not None and getattr(stat, "st_dev", None) not in (None, self.device):
            return False
        if require_output:
            if not self.output_path:
                return False
            output = Path(self.output_path)
            try:
                if output.is_symlink() or not output.is_file():
                    return False
            except OSError:
                return False
        return True

    def to_dict(self) -> Dict[str, object]:
        return {
            "path": self.path,
            "path_key": self.path_key,
            "size": self.size,
            "mtime_ns": self.mtime_ns,
            "ctime_ns": self.ctime_ns,
            "inode": self.inode,
            "device": self.device,
            "status": self.status,
            "output_path": self.output_path,
        }


def _validate_entry(raw: object, index: int) -> QueueEntry:
    if not isinstance(raw, dict):
        raise BatchQueueError(f"Queue entry {index} is not an object.")
    unknown = set(raw) - _ENTRY_KEYS
    if unknown:
        raise BatchQueueError(
            f"Queue entry {index} contains unsupported fields: {', '.join(sorted(unknown))}."
        )
    path = raw.get("path")
    path_key = raw.get("path_key")
    size = raw.get("size")
    mtime_ns = raw.get("mtime_ns")
    status = raw.get("status", "completed")
    output_path = raw.get("output_path")
    if not isinstance(path, str) or not path:
        raise BatchQueueError(f"Queue entry {index} has no valid path.")
    if not isinstance(path_key, str) or not path_key:
        raise BatchQueueError(f"Queue entry {index} has no valid path key.")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise BatchQueueError(f"Queue entry {index} has an invalid size.")
    if not isinstance(mtime_ns, int) or isinstance(mtime_ns, bool) or mtime_ns < 0:
        raise BatchQueueError(f"Queue entry {index} has an invalid mtime.")
    if not isinstance(status, str) or status not in _ALLOWED_STATUSES:
        raise BatchQueueError(f"Queue entry {index} has an unsupported status '{status}'.")
    if output_path is not None and not isinstance(output_path, str):
        raise BatchQueueError(f"Queue entry {index} has an invalid output path.")
    return QueueEntry(
        path=path,
        path_key=path_key,
        size=size,
        mtime_ns=mtime_ns,
        status=status,
        output_path=output_path,
        ctime_ns=_validate_optional_int(raw.get("ctime_ns"), "ctime", index),
        inode=_validate_optional_int(raw.get("inode"), "inode", index),
        device=_validate_optional_int(raw.get("device"), "device", index),
    )


def default_queue_path() -> Path:
    """Returns the per-user queue location (overridable for tests)."""
    override = os.environ.get("METACLEAN_QUEUE_PATH")
    if override:
        return Path(override)
    base = os.environ.get("METACLEAN_CONFIG_DIR")
    if base:
        root = Path(base)
    elif os.name == "nt":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "MetaClean"
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "metaclean"
    return root / "batch_queue.json"


class BatchQueue:
    """A small, safe, versioned, job-scoped queue of file identities."""

    def __init__(self, path: Optional[Path | str] = None) -> None:
        self.path = Path(path) if path is not None else default_queue_path()
        self._jobs: Dict[str, Dict[str, QueueEntry]] = {}
        self._fingerprints: Dict[str, Dict[str, Any]] = {}
        self._active_job_id: Optional[str] = None
        self._dirty = False
        self._cleared = False
        self._removed: set[Tuple[str, str]] = set()
        self._load_warning: Optional[str] = None

    # ------------------------------------------------------------------
    @contextmanager
    def _lock(self) -> Iterator[None]:
        """A best-effort inter-process lock around save operations."""
        lock_path = self.path.with_name(self.path.name + ".lock")
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        fd: Optional[int] = None
        while fd is None:
            try:
                fd = os.open(
                    lock_path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                    0o600,
                )
            except FileExistsError:
                try:
                    age = time.time() - os.lstat(lock_path).st_mtime
                except OSError:
                    age = None
                if age is not None and age > LOCK_STALE_SECONDS:
                    try:
                        os.unlink(lock_path)
                    except OSError:
                        pass
                    continue
                if time.monotonic() >= deadline:
                    raise BatchQueueError(
                        "Timed out waiting for the batch queue lock; another "
                        "process may be using it."
                    )
                time.sleep(0.05)
            except OSError as exc:
                raise BatchQueueError(f"Could not create the batch queue lock: {exc}") from exc
        try:
            yield
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.unlink(lock_path)
            except OSError:
                pass

    # ------------------------------------------------------------------
    def _read_document(self, path: Path) -> Tuple[Dict[str, Dict[str, QueueEntry]], Dict[str, Dict[str, Any]]]:
        if path.is_symlink():
            raise BatchQueueError(
                f"Refusing to read a batch queue through a symbolic link: {path}"
            )
        try:
            size = path.stat().st_size
            if size > MAX_QUEUE_DOCUMENT_BYTES:
                raise BatchQueueError(
                    f"Batch queue is too large ({size} bytes; limit "
                    f"{MAX_QUEUE_DOCUMENT_BYTES})."
                )
            text = path.read_text(encoding="utf-8")
            data = json.loads(text)
        except BatchQueueError:
            raise
        except (OSError, json.JSONDecodeError) as exc:
            raise BatchQueueError(f"Could not read batch queue: {exc}") from exc
        if not isinstance(data, dict):
            raise BatchQueueError("Batch queue document must be a JSON object.")

        schema = data.get("schema_version")
        if schema == LEGACY_QUEUE_SCHEMA_VERSION:
            # 2.0.1 entries were global rather than job-scoped.  Reusing them
            # would reintroduce the cross-job skip bug, so they are discarded.
            return {}, {}
        if schema != QUEUE_SCHEMA_VERSION:
            raise BatchQueueError(
                f"Unsupported batch queue schema version: {schema!r}."
            )
        unknown = set(data) - _ALLOWED_KEYS
        if unknown:
            raise BatchQueueError(
                "Batch queue contains unsupported fields: " + ", ".join(sorted(unknown))
            )
        raw_jobs = data.get("jobs", [])
        if not isinstance(raw_jobs, list):
            raise BatchQueueError("Batch queue 'jobs' must be a list.")
        jobs: Dict[str, Dict[str, QueueEntry]] = {}
        fingerprints: Dict[str, Dict[str, Any]] = {}
        for job_index, raw_job in enumerate(raw_jobs):
            if not isinstance(raw_job, dict):
                raise BatchQueueError(f"Queue job {job_index} is not an object.")
            unknown = set(raw_job) - _JOB_KEYS
            if unknown:
                raise BatchQueueError(
                    f"Queue job {job_index} contains unsupported fields: "
                    + ", ".join(sorted(unknown))
                )
            fingerprint = raw_job.get("fingerprint")
            job = QueueJob.from_dict(fingerprint)
            job_id = raw_job.get("job_id")
            if job_id != job.job_id:
                raise BatchQueueError(
                    f"Queue job {job_index} has a mismatched job_id."
                )
            raw_entries = raw_job.get("entries", [])
            if not isinstance(raw_entries, list):
                raise BatchQueueError(f"Queue job {job_index} entries must be a list.")
            entries: Dict[str, QueueEntry] = {}
            for index, raw in enumerate(raw_entries):
                entry = _validate_entry(raw, index)
                entries[entry.path_key] = entry
            jobs[job_id] = entries
            fingerprints[job_id] = job.to_dict()
        return jobs, fingerprints

    def load(self) -> "BatchQueue":
        """Loads and validates the queue; a missing file is an empty queue."""
        self._load_warning = None
        self._cleared = False
        self._removed.clear()
        self._dirty = False
        self._active_job_id = None
        if not self.path.exists():
            self._jobs = {}
            self._fingerprints = {}
            self._dirty = False
            return self
        if self.path.is_symlink():
            raise BatchQueueError(
                f"Refusing to read a batch queue through a symbolic link: {self.path}"
            )
        try:
            schema = json.loads(self.path.read_text(encoding="utf-8")).get("schema_version")
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            raise BatchQueueError(f"Could not read batch queue: {exc}") from exc
        jobs, fingerprints = self._read_document(self.path)
        if schema == LEGACY_QUEUE_SCHEMA_VERSION:
            self._load_warning = (
                "A 2.0.1 batch queue was found. Its entries were not job-scoped, "
                "so they were not reused; files will be reprocessed."
            )
            self._dirty = True
        self._jobs = jobs
        self._fingerprints = fingerprints
        self._dirty = self._dirty or False
        return self

    @property
    def load_warning(self) -> Optional[str]:
        return self._load_warning

    # ------------------------------------------------------------------
    def set_job(self, job: QueueJob | Dict[str, Any]) -> QueueJob:
        """Select the job whose completion records will be read or written."""
        validated = job if isinstance(job, QueueJob) else QueueJob.from_dict(job)
        self._active_job_id = validated.job_id
        self._jobs.setdefault(validated.job_id, {})
        self._fingerprints[validated.job_id] = validated.to_dict()
        return validated

    @property
    def active_job(self) -> Optional[QueueJob]:
        if self._active_job_id is None:
            return None
        fingerprint = self._fingerprints.get(self._active_job_id)
        return QueueJob.from_dict(fingerprint) if fingerprint is not None else None

    def _job_id(self) -> str:
        if self._active_job_id is None:
            self.set_job(DEFAULT_JOB)
        assert self._active_job_id is not None
        return self._active_job_id

    def _entries(self) -> Dict[str, QueueEntry]:
        return self._jobs.setdefault(self._job_id(), {})

    # ------------------------------------------------------------------
    def save(self) -> Path:
        """Atomically writes the queue, merging concurrent updates."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise OSError(
                f"Refusing to write a batch queue through a symbolic link: {self.path}"
            )
        with self._lock():
            disk_jobs: Dict[str, Dict[str, QueueEntry]] = {}
            disk_fingerprints: Dict[str, Dict[str, Any]] = {}
            if self.path.exists():
                disk_jobs, disk_fingerprints = self._read_document(self.path)

            if self._cleared:
                merged_jobs: Dict[str, Dict[str, QueueEntry]] = {}
                merged_fingerprints: Dict[str, Dict[str, Any]] = {}
            else:
                merged_jobs = {
                    job_id: dict(entries) for job_id, entries in disk_jobs.items()
                }
                merged_fingerprints = dict(disk_fingerprints)

            for job_id, entries in self._jobs.items():
                merged_jobs.setdefault(job_id, {}).update(entries)
                if job_id in self._fingerprints:
                    merged_fingerprints[job_id] = self._fingerprints[job_id]

            for job_id, path_key in self._removed:
                if job_id in merged_jobs:
                    merged_jobs[job_id].pop(path_key, None)

            payload = {
                "schema_version": QUEUE_SCHEMA_VERSION,
                "jobs": [
                    {
                        "job_id": job_id,
                        "fingerprint": merged_fingerprints.get(job_id, {}),
                        "entries": [
                            entry.to_dict()
                            for entry in sorted(
                                merged_jobs.get(job_id, {}).values(),
                                key=lambda item: item.path_key,
                            )
                        ],
                    }
                    for job_id in sorted(merged_jobs)
                ],
            }
            fd, temp_name = tempfile.mkstemp(
                prefix=f".{self.path.name}.", suffix=".tmp", dir=str(self.path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
                    handle.write("\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                if self.path.is_symlink():
                    raise OSError(
                        f"Refusing to replace a symbolic link with a batch queue: {self.path}"
                    )
                os.replace(temp_name, self.path)
            except Exception:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise

            self._jobs = merged_jobs
            self._fingerprints = merged_fingerprints
            self._dirty = False
            self._cleared = False
            self._removed.clear()
        return self.path

    # ------------------------------------------------------------------
    def _sorted_entries(self) -> List[QueueEntry]:
        return [self._entries()[key] for key in sorted(self._entries())]

    def __len__(self) -> int:
        if self._active_job_id is None:
            return sum(len(entries) for entries in self._jobs.values())
        return len(self._entries())

    def entries(self) -> List[QueueEntry]:
        return self._sorted_entries()

    def is_completed(self, path: Path | str, *, require_output: bool = False) -> bool:
        """True only when the exact current file version completed this job."""
        target = Path(path)
        entry = self._entries().get(normalize_path(target))
        return bool(
            entry
            and entry.status == "completed"
            and entry.matches(target, require_output=require_output)
        )

    def completed_entry(self, path: Path | str) -> Optional[QueueEntry]:
        entry = self._entries().get(normalize_path(path))
        return entry if entry is not None and entry.status == "completed" else None

    # ------------------------------------------------------------------
    def _record(
        self,
        path: Path | str,
        status: str,
        *,
        output_path: Optional[Path | str] = None,
    ) -> None:
        if status not in _ALLOWED_STATUSES:
            raise ValueError(f"Unsupported queue status '{status}'.")
        target = Path(path)
        key = normalize_path(target)
        try:
            stat = target.stat()
        except OSError:
            # A file that vanished has no stable identity; drop any stale entry.
            self._entries().pop(key, None)
            self._removed.add((self._job_id(), key))
            self._dirty = True
            return
        output_value: Optional[str] = None
        if output_path is not None:
            output_value = os.path.realpath(os.path.abspath(os.fspath(output_path)))
        self._entries()[key] = QueueEntry(
            path=str(target.absolute()),
            path_key=key,
            size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
            status=status,
            output_path=output_value,
            ctime_ns=getattr(stat, "st_ctime_ns", None),
            inode=getattr(stat, "st_ino", None),
            device=getattr(stat, "st_dev", None),
        )
        self._dirty = True

    def mark_completed(
        self, path: Path | str, *, output_path: Optional[Path | str] = None
    ) -> None:
        self._record(path, "completed", output_path=output_path)

    def mark_failed(self, path: Path | str) -> None:
        self._record(path, "failed")

    def mark_cancelled(self, path: Path | str) -> None:
        self._record(path, "cancelled")

    def remove(self, path: Path | str) -> None:
        key = normalize_path(path)
        if self._entries().pop(key, None) is not None:
            self._removed.add((self._job_id(), key))
            self._dirty = True

    def clear(self) -> None:
        """Clears every job in the queue when saved."""
        self._jobs = {}
        self._fingerprints = {}
        self._removed.clear()
        self._cleared = True
        self._dirty = True

    @property
    def dirty(self) -> bool:
        return self._dirty

    # ------------------------------------------------------------------
    def pending(self, paths: List[Path]) -> List[Path]:
        """Returns the subset of ``paths`` not already completed by identity."""
        return [path for path in paths if not self.is_completed(path)]

    def summary(self) -> Dict[str, int]:
        """Counts entries for the active job, or every job when none is selected.

        Batch callers select a job before inspecting completions; a fresh
        caller that merely loaded the file gets an aggregate view instead of
        silently creating an empty ``default`` job.
        """
        counts = {status: 0 for status in sorted(_ALLOWED_STATUSES)}
        if self._active_job_id is None:
            entries = [
                entry
                for job_entries in self._jobs.values()
                for entry in job_entries.values()
            ]
        else:
            entries = list(self._entries().values())
        for entry in entries:
            counts[entry.status] = counts.get(entry.status, 0) + 1
        counts["total"] = len(entries)
        return counts

    def job_summary(self) -> str:
        job = self.active_job
        return job.label if job is not None else "no active job"
