"""Versioned named cleaning presets (2.0.1).

A preset is a user-authored name plus an explicit list of removal categories.
Presets are *data*, never executable content: import never evaluates code and
unknown fields are rejected.  Built-in profiles cannot be replaced or deleted
because presets live in a separate store with a separate namespace.

Storage is a single local JSON document (override with
``METACLEAN_PRESETS_PATH``/``METACLEAN_CONFIG_DIR``).  Writes are atomic.  The
schema is versioned and validated on read.  No metadata, file paths, or user
identity are stored.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import config

PRESET_SCHEMA_VERSION = 1
# Presets are small data documents.  A hard byte cap prevents a hostile or
# accidental multi-gigabyte file from being read into memory during import.
MAX_PRESET_FILE_BYTES = 1 * 1024 * 1024
MAX_IMPORTED_PRESETS = 1_000
_MAX_NAME = 64
_MAX_DESCRIPTION = 500
_NAME_RE = re.compile(r"^[^\x00-\x1f\x7f]+$")

_DOCUMENT_KEYS = frozenset({"schema_version", "presets"})
_PRESET_KEYS = frozenset({"name", "description", "categories"})
_BUILTIN_KEYS = frozenset(config.PROFILE_KEYS) if hasattr(config, "PROFILE_KEYS") else frozenset(
    {"basic", "location", "personal", "maximum", "custom"}
)


class PresetError(ValueError):
    """Raised when preset data is invalid or unsafe."""


@dataclass
class Preset:
    """A validated named cleaning preset."""

    name: str
    categories: List[str] = field(default_factory=list)
    description: str = ""

    def to_dict(self) -> Dict[str, object]:
        return {
            "name": self.name,
            "description": self.description,
            "categories": list(self.categories),
        }


def _valid_category(value: object) -> bool:
    return isinstance(value, str) and value in config.METADATA_CATEGORIES


def validate_name(name: object) -> str:
    if not isinstance(name, str):
        raise PresetError("Preset name must be a string.")
    cleaned = name.strip()
    if not cleaned:
        raise PresetError("Preset name cannot be empty.")
    if len(cleaned) > _MAX_NAME:
        raise PresetError(f"Preset name must be at most {_MAX_NAME} characters.")
    if not _NAME_RE.match(cleaned):
        raise PresetError("Preset name contains control characters.")
    if cleaned.lower() in _BUILTIN_KEYS or cleaned.lower() == "custom":
        raise PresetError(
            f"'{cleaned}' is a built-in profile name and cannot be used for a preset."
        )
    return cleaned


def validate_categories(categories: object) -> List[str]:
    if not isinstance(categories, (list, tuple)):
        raise PresetError("Preset categories must be a list.")
    cleaned: List[str] = []
    for item in categories:
        if not _valid_category(item):
            raise PresetError(f"Unknown or unsupported category: {item!r}.")
        if item not in cleaned:
            cleaned.append(item)
    if not cleaned:
        raise PresetError("A preset must contain at least one category.")
    if "all" in cleaned and len(cleaned) > 1:
        raise PresetError("The 'all' category cannot be combined with other categories.")
    return cleaned


def parse_preset(raw: object) -> Preset:
    """Validates one preset object, rejecting unknown or dangerous fields."""
    if not isinstance(raw, dict):
        raise PresetError("Each preset must be a JSON object.")
    unknown = set(raw) - _PRESET_KEYS
    if unknown:
        raise PresetError(
            "Preset contains unsupported fields: " + ", ".join(sorted(unknown))
        )
    name = validate_name(raw.get("name"))
    description = raw.get("description", "") or ""
    if not isinstance(description, str):
        raise PresetError("Preset description must be a string.")
    description = description.strip()
    if len(description) > _MAX_DESCRIPTION:
        raise PresetError(
            f"Preset description must be at most {_MAX_DESCRIPTION} characters."
        )
    categories = validate_categories(raw.get("categories"))
    return Preset(name=name, categories=categories, description=description)


def default_presets_path() -> Path:
    override = os.environ.get("METACLEAN_PRESETS_PATH")
    if override:
        return Path(override)
    base = os.environ.get("METACLEAN_CONFIG_DIR")
    if base:
        root = Path(base)
    elif os.name == "nt":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "MetaClean"
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "metaclean"
    return root / "presets.json"


class PresetStore:
    """Loads, validates, mutates and atomically saves named presets."""

    def __init__(self, path: Optional[Path | str] = None) -> None:
        self.path = Path(path) if path is not None else default_presets_path()
        self._presets: Dict[str, Preset] = {}
        self._loaded = False
        self._load_error: Optional[str] = None

    # ------------------------------------------------------------------
    def load(self) -> "PresetStore":
        self._loaded = True
        self._presets = {}
        self._load_error = None
        if not self.path.exists():
            return self
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self._load_error = f"Could not read presets: {exc}"
            return self
        try:
            raw_presets = self._parse_document(data)
            for raw in raw_presets:
                preset = parse_preset(raw)
                self._presets[preset.name.casefold()] = preset
        except PresetError as exc:
            self._load_error = str(exc)
            self._presets = {}
        return self

    @staticmethod
    def _parse_document(data: object) -> List[object]:
        if not isinstance(data, dict):
            raise PresetError("Preset document must be a JSON object.")
        unknown = set(data) - _DOCUMENT_KEYS
        if unknown:
            raise PresetError(
                "Preset document contains unsupported fields: "
                + ", ".join(sorted(unknown))
            )
        if data.get("schema_version") != PRESET_SCHEMA_VERSION:
            raise PresetError(
                f"Unsupported preset schema version: {data.get('schema_version')!r}."
            )
        presets = data.get("presets", [])
        if not isinstance(presets, list):
            raise PresetError("'presets' must be a list.")
        return presets

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self.load()

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    # ------------------------------------------------------------------
    def list(self) -> List[Preset]:
        self._ensure_loaded()
        return [self._presets[key] for key in sorted(self._presets)]

    def get(self, name: str) -> Optional[Preset]:
        self._ensure_loaded()
        return self._presets.get(str(name).strip().casefold())

    def save(self, preset: Preset) -> Preset:
        """Creates or replaces a preset with an already-validated name."""
        self._ensure_loaded()
        validated = parse_preset(preset.to_dict())
        self._presets[validated.name.casefold()] = validated
        self._write()
        return validated

    def create(self, name: str, categories: Iterable[str], description: str = "") -> Preset:
        return self.save(Preset(name=name, categories=list(categories), description=description))

    def delete(self, name: str) -> bool:
        self._ensure_loaded()
        removed = self._presets.pop(str(name).strip().casefold(), None)
        if removed is not None:
            self._write()
        return removed is not None

    # ------------------------------------------------------------------
    def _write(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": PRESET_SCHEMA_VERSION,
            "presets": [self._presets[key].to_dict() for key in sorted(self._presets)],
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
            os.replace(temp_name, self.path)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
        return self.path

    # ------------------------------------------------------------------
    def export(self, name: str, destination: Path | str) -> Path:
        """Writes one preset (or all presets when ``name == '*'``) to a file."""
        self._ensure_loaded()
        destination = Path(destination)
        if name == "*":
            presets = self.list()
        else:
            preset = self.get(name)
            if preset is None:
                raise PresetError(f"No preset named '{name}'.")
            presets = [preset]
        if not presets:
            raise PresetError("There are no presets to export.")
        payload = {
            "schema_version": PRESET_SCHEMA_VERSION,
            "presets": [preset.to_dict() for preset in presets],
        }
        destination.parent.mkdir(parents=True, exist_ok=True)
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

    def import_file(self, source: Path | str, *, overwrite: bool = False) -> List[Preset]:
        """Validates and imports presets from a JSON document.

        Any invalid preset rejects the whole import before anything is written,
        so a partially-valid file cannot silently install a subset.
        """
        self._ensure_loaded()
        source = Path(source)
        try:
            if source.is_symlink():
                raise PresetError("Refusing to import presets through a symbolic link.")
            size = source.stat().st_size
            if size > MAX_PRESET_FILE_BYTES:
                raise PresetError(
                    f"Preset file is too large ({size} bytes; limit "
                    f"{MAX_PRESET_FILE_BYTES})."
                )
            data = json.loads(source.read_text(encoding="utf-8"))
        except PresetError:
            raise
        except (OSError, json.JSONDecodeError) as exc:
            raise PresetError(f"Could not read preset file: {exc}") from exc
        raw_presets = self._parse_document(data)
        if len(raw_presets) > MAX_IMPORTED_PRESETS:
            raise PresetError(
                f"The preset file contains {len(raw_presets)} presets; the limit is "
                f"{MAX_IMPORTED_PRESETS}."
            )
        parsed = [parse_preset(raw) for raw in raw_presets]
        if not parsed:
            raise PresetError("The preset file contains no presets.")
        if not overwrite:
            for preset in parsed:
                if preset.name.casefold() in self._presets:
                    raise PresetError(
                        f"A preset named '{preset.name}' already exists. "
                        "Use overwrite to replace it."
                    )
        for preset in parsed:
            self._presets[preset.name.casefold()] = preset
        self._write()
        return parsed
