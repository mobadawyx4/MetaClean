"""Tests for the deterministic cleaning plan (2.0.1).

The plan must be identical in intent whether it is used for a preview or for
execution, must describe preserved/unknown structures, and must never modify
the input file.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from modules.cleaning_plan import build_cleaning_plan, render_plan_text


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_plan_is_deterministic(clean_jpeg: Path) -> None:
    first = build_cleaning_plan(clean_jpeg, categories=["all"])
    second = build_cleaning_plan(clean_jpeg, categories=["all"])

    assert first.plan_fingerprint == second.plan_fingerprint
    assert first.to_dict() == second.to_dict()
    assert first.is_full_clean is True


def test_plan_does_not_modify_the_source(clean_jpeg: Path) -> None:
    before = _sha256(clean_jpeg)
    build_cleaning_plan(clean_jpeg, categories=["all"])
    assert _sha256(clean_jpeg) == before


def test_plan_describes_full_clean(clean_jpeg: Path) -> None:
    plan = build_cleaning_plan(clean_jpeg, categories=["all"])

    assert plan.is_full_clean is True
    assert any("All writable metadata" in action.target for action in plan.removals)
    assert any("Container structure" in action.target for action in plan.preserved)
    assert any("Colour-space" in action.target for action in plan.preserved)
    assert plan.verification_requirements
    assert plan.expected_output["format"] == "JPEG"


def test_selective_plan_warns_about_residual_risk(clean_jpeg: Path) -> None:
    plan = build_cleaning_plan(clean_jpeg, categories=["gps"])

    assert plan.is_full_clean is False
    assert plan.resolved_categories == ["gps"]
    assert any("Selective cleaning" in warning for warning in plan.warnings)
    assert any(
        action.category == "gps" for action in plan.removals
    )


def test_explicit_all_thirteen_categories_stays_selective(clean_jpeg: Path) -> None:
    """A custom selection of all 13 categories is still a selective plan."""
    import config

    resolved_categories = [
        key for key in config.METADATA_CATEGORIES if key != "all"
    ]
    plan = build_cleaning_plan(clean_jpeg, categories=resolved_categories)

    assert plan.is_full_clean is False
    assert sorted(plan.resolved_categories) == sorted(resolved_categories)
    assert not any(action.category == "all" for action in plan.removals)
    assert any(action.category == "gps" for action in plan.removals)
    assert any("Selective cleaning" in warning for warning in plan.warnings)
    assert any("Container structure" in action.target for action in plan.preserved)
    assert "Scope  : SELECTIVE" in render_plan_text(plan)


def test_plan_records_appended_data(temp_dir: Path, clean_jpeg: Path) -> None:
    path = temp_dir / "appended.jpg"
    path.write_bytes(clean_jpeg.read_bytes() + b"\xde\xad\xbe\xef")

    plan = build_cleaning_plan(path, categories=["all"])

    assert plan.container_inventory is not None
    assert plan.container_inventory.trailing_bytes == 4
    assert plan.inspections
    assert any("trailing byte" in action.target for action in plan.inspections)
    assert any("outside the image" in warning for warning in plan.warnings)


def test_plan_records_unknown_png_structure(temp_dir: Path) -> None:
    import struct
    import zlib

    from PIL import Image

    path = temp_dir / "unknown.png"
    Image.new("RGB", (16, 16), "blue").save(path, "PNG")
    data = path.read_bytes()
    iend = data.rfind(b"IEND") - 4
    payload = b"payload"
    chunk_type = b"uNKn"
    chunk = (
        struct.pack(">I", len(payload))
        + chunk_type
        + payload
        + struct.pack(">I", zlib.crc32(chunk_type + payload) & 0xFFFFFFFF)
    )
    path.write_bytes(data[:iend] + chunk + data[iend:])

    plan = build_cleaning_plan(path, categories=["all"])

    assert plan.unknown_structures
    assert any("unknown container structure" in warning.lower() for warning in plan.warnings)
    assert plan.container_inventory is not None
    assert plan.container_inventory.unknown_structures


def test_plan_text_is_human_readable(clean_jpeg: Path) -> None:
    plan = build_cleaning_plan(clean_jpeg, categories=["all"])
    text = render_plan_text(plan)

    assert "Cleaning plan" in text
    assert "Will remove:" in text
    assert "Will preserve:" in text
    assert "Verification requirements:" in text
    assert str(clean_jpeg) in text


def test_plan_for_truncated_container_marks_limitation(temp_dir: Path) -> None:
    from PIL import Image

    path = temp_dir / "truncated.png"
    Image.new("RGB", (16, 16), "blue").save(path, "PNG")
    path.write_bytes(path.read_bytes()[:-20])

    plan = build_cleaning_plan(path, categories=["all"])

    assert plan.container_inventory is not None
    assert plan.container_inventory.inspected_completely is False
    assert any("Container inspection" in limitation
               for limitation in plan.limitations)


def test_saved_plan_roundtrips_strictly(clean_jpeg: Path, temp_dir: Path) -> None:
    import json

    from modules.cleaning_plan import load_plan, save_plan

    plan = build_cleaning_plan(clean_jpeg, categories=["all"])
    path = save_plan(plan, temp_dir / "plan.json")
    reloaded = load_plan(path)

    assert reloaded.plan_fingerprint == plan.plan_fingerprint
    assert reloaded.input_path == plan.input_path
    assert reloaded.resolved_categories == plan.resolved_categories
    assert reloaded.source_identity == plan.source_identity
    assert reloaded.to_dict() == plan.to_dict()
    assert json.loads(path.read_text())["document_type"] == "metaclean_cleaning_plan"


def test_saved_plan_rejects_tampering(clean_jpeg: Path, temp_dir: Path) -> None:
    import json

    from modules.cleaning_plan import PlanError, load_plan, save_plan

    plan = build_cleaning_plan(clean_jpeg, categories=["all"])
    path = save_plan(plan, temp_dir / "plan.json")
    document = json.loads(path.read_text())
    document["plan"]["resolved_categories"] = ["gps"]
    path.write_text(json.dumps(document), encoding="utf-8")

    try:
        load_plan(path)
    except PlanError as exc:
        assert "fingerprint" in str(exc)
    else:
        raise AssertionError("a tampered plan must be rejected")


def test_saved_plan_rejects_unknown_fields(clean_jpeg: Path, temp_dir: Path) -> None:
    import json

    from modules.cleaning_plan import PlanError, load_plan, save_plan

    plan = build_cleaning_plan(clean_jpeg, categories=["all"])
    path = save_plan(plan, temp_dir / "plan.json")
    document = json.loads(path.read_text())
    document["plan"]["execute_this"] = True
    path.write_text(json.dumps(document), encoding="utf-8")

    try:
        load_plan(path)
    except PlanError as exc:
        assert "unsupported" in str(exc).lower()
    else:
        raise AssertionError("unknown plan fields must be rejected")


def test_saved_plan_detects_changed_source(clean_jpeg: Path, temp_dir: Path) -> None:
    from modules.cleaning_plan import load_plan, save_plan

    plan = build_cleaning_plan(clean_jpeg, categories=["all"])
    path = save_plan(plan, temp_dir / "plan.json")
    clean_jpeg.write_bytes(clean_jpeg.read_bytes() + b"\x00")

    reloaded = load_plan(path)
    assert reloaded.is_source_current() is False
