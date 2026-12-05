"""Tests for versioned named presets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.presets import (
    PRESET_SCHEMA_VERSION,
    Preset,
    PresetError,
    PresetStore,
    parse_preset,
    validate_categories,
    validate_name,
)


def _store(temp_dir: Path) -> PresetStore:
    return PresetStore(temp_dir / "presets.json").load()


def test_create_and_get(temp_dir: Path) -> None:
    store = _store(temp_dir)
    preset = store.create("Travel", ["gps", "date"], "Trip photos")
    assert preset.name == "Travel"
    assert preset.categories == ["gps", "date"]
    assert store.get("travel") is not None  # case-insensitive lookup


def test_persisted_across_instances(temp_dir: Path) -> None:
    _store(temp_dir).create("Travel", ["gps"])
    reloaded = _store(temp_dir)
    assert reloaded.get("Travel") is not None


def test_builtin_name_rejected() -> None:
    for name in ("maximum", "basic", "Custom"):
        with pytest.raises(PresetError):
            validate_name(name)


def test_control_characters_rejected() -> None:
    with pytest.raises(PresetError):
        validate_name("bad\x00name")


def test_empty_name_rejected() -> None:
    with pytest.raises(PresetError):
        validate_name("   ")


def test_unknown_category_rejected() -> None:
    with pytest.raises(PresetError):
        validate_categories(["gps", "definitely_not_real"])


def test_all_with_other_category_rejected() -> None:
    with pytest.raises(PresetError):
        validate_categories(["all", "gps"])


def test_empty_categories_rejected() -> None:
    with pytest.raises(PresetError):
        validate_categories([])


def test_import_rejects_unknown_fields(temp_dir: Path) -> None:
    source = temp_dir / "p.json"
    source.write_text(
        json.dumps(
            {
                "schema_version": PRESET_SCHEMA_VERSION,
                "presets": [
                    {"name": "X", "categories": ["gps"], "exec": "rm -rf /"}
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(PresetError):
        _store(temp_dir).import_file(source)


def test_import_rejects_bad_schema(temp_dir: Path) -> None:
    source = temp_dir / "p.json"
    source.write_text(json.dumps({"schema_version": 99, "presets": []}), encoding="utf-8")
    with pytest.raises(PresetError):
        _store(temp_dir).import_file(source)


def test_import_all_or_nothing(temp_dir: Path) -> None:
    store = _store(temp_dir)
    source = temp_dir / "p.json"
    source.write_text(
        json.dumps(
            {
                "schema_version": PRESET_SCHEMA_VERSION,
                "presets": [
                    {"name": "Good", "categories": ["gps"]},
                    {"name": "Bad", "categories": ["nope"]},
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(PresetError):
        store.import_file(source)
    assert store.get("Good") is None


def test_import_collision_requires_overwrite(temp_dir: Path) -> None:
    store = _store(temp_dir)
    store.create("Travel", ["gps"])
    source = temp_dir / "p.json"
    source.write_text(
        json.dumps(
            {
                "schema_version": PRESET_SCHEMA_VERSION,
                "presets": [{"name": "Travel", "categories": ["date"]}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(PresetError):
        store.import_file(source)
    imported = store.import_file(source, overwrite=True)
    assert imported[0].categories == ["date"]


def test_export_and_reimport(temp_dir: Path) -> None:
    store = _store(temp_dir)
    store.create("Travel", ["gps"])
    store.create("Work", ["author"])
    exported = store.export("*", temp_dir / "out.json")
    assert exported.exists()

    other = PresetStore(temp_dir / "other.json").load()
    imported = other.import_file(exported)
    assert {p.name for p in imported} == {"Travel", "Work"}


def test_export_single_missing_raises(temp_dir: Path) -> None:
    with pytest.raises(PresetError):
        _store(temp_dir).export("Nope", temp_dir / "x.json")


def test_delete(temp_dir: Path) -> None:
    store = _store(temp_dir)
    store.create("Travel", ["gps"])
    assert store.delete("travel") is True
    assert store.get("Travel") is None


def test_load_error_reported_for_bad_document(temp_dir: Path) -> None:
    path = temp_dir / "presets.json"
    path.write_text("{bad", encoding="utf-8")
    store = PresetStore(path).load()
    assert store.load_error is not None
    assert store.list() == []


def test_parse_preset_accepts_all() -> None:
    preset = parse_preset({"name": "Full", "categories": ["all"]})
    assert preset.categories == ["all"]


def test_save_does_not_allow_builtin_shadow(temp_dir: Path) -> None:
    with pytest.raises(PresetError):
        _store(temp_dir).save(Preset(name="maximum", categories=["gps"]))


def test_import_rejects_oversized_file(temp_dir: Path) -> None:
    from modules.presets import MAX_PRESET_FILE_BYTES
    from modules.presets import PresetError

    source = temp_dir / "huge.json"
    source.write_bytes(b"{" + b" " * (MAX_PRESET_FILE_BYTES + 1) + b"}")

    with pytest.raises(PresetError) as excinfo:
        _store(temp_dir).import_file(source)
    assert "too large" in str(excinfo.value)


def test_import_rejects_too_many_presets(temp_dir: Path) -> None:
    import json

    from modules.presets import MAX_IMPORTED_PRESETS
    from modules.presets import PresetError

    source = temp_dir / "many.json"
    source.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "presets": [
                    {"name": f"p{i}", "categories": ["gps"]}
                    for i in range(MAX_IMPORTED_PRESETS + 1)
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(PresetError) as excinfo:
        _store(temp_dir).import_file(source)
    assert "limit" in str(excinfo.value)
