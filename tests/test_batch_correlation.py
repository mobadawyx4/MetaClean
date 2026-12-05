"""Tests for opt-in local-only batch correlation."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from modules.batch_correlation import REDACTED, correlate, render_correlation_text


@dataclass
class FakeTag:
    name: str
    value: str

    @property
    def display_value(self) -> str:
        return self.value


def _scan(tags: List[FakeTag], gps: Optional[Any] = None) -> SimpleNamespace:
    return SimpleNamespace(
        image_metadata={f"{tag.name}-{i}": tag for i, tag in enumerate(tags)},
        gps_coordinates=gps,
    )


def test_shared_device_groups_files() -> None:
    a = _scan([FakeTag("Make", "Nikon"), FakeTag("Model", "Z6")])
    b = _scan([FakeTag("Make", "Nikon"), FakeTag("Model", "Z6")])
    report = correlate([("a.jpg", a), ("b.jpg", b)])
    kinds = {group.kind for group in report.groups}
    assert "device" in kinds


def test_single_file_is_not_correlated() -> None:
    a = _scan([FakeTag("Make", "Nikon"), FakeTag("Model", "Z6")])
    report = correlate([("a.jpg", a)])
    assert report.groups == []


def test_redacted_by_default() -> None:
    a = _scan([FakeTag("SerialNumber", "SN-123456")])
    b = _scan([FakeTag("SerialNumber", "SN-123456")])
    report = correlate([("a.jpg", a), ("b.jpg", b)])
    serial_groups = [g for g in report.groups if g.kind == "serial"]
    assert serial_groups
    group = serial_groups[0]
    assert group.value_preview != "SN-123456"
    assert "SN-123456" not in group.value_preview
    assert all("a.jpg" not in member for member in group.members)
    assert any(member.startswith("image #") for member in group.members)


def test_non_redacted_reveals_values() -> None:
    a = _scan([FakeTag("SerialNumber", "SN-123456")])
    b = _scan([FakeTag("SerialNumber", "SN-123456")])
    report = correlate([("a.jpg", a), ("b.jpg", b)], redact=False)
    serial = [g for g in report.groups if g.kind == "serial"][0]
    assert serial.value_preview == "SN-123456"
    assert set(serial.members) == {"a.jpg", "b.jpg"}


def test_gps_rounded() -> None:
    gps = SimpleNamespace(latitude=10.123456, longitude=20.654321)
    a = _scan([], gps=gps)
    b = _scan([], gps=gps)
    report = correlate([("a.jpg", a), ("b.jpg", b)], redact=False)
    gps_groups = [g for g in report.groups if g.kind == "gps"]
    assert gps_groups
    assert gps_groups[0].value_preview == "10.12,20.65"


def test_disclaimer_present() -> None:
    report = correlate([])
    text = render_correlation_text(report)
    assert "correlation" in text.lower()
    assert "not attribution" in text.lower() or "not establish" in text.lower()


def test_render_lists_groups() -> None:
    a = _scan([FakeTag("Software", "Adobe Photoshop")])
    b = _scan([FakeTag("Software", "Adobe Photoshop")])
    report = correlate([("a.jpg", a), ("b.jpg", b)])
    text = render_correlation_text(report)
    assert "software group" in text


def test_min_members_respected() -> None:
    a = _scan([FakeTag("Software", "Tool")])
    b = _scan([FakeTag("Software", "Tool")])
    report = correlate([("a.jpg", a), ("b.jpg", b)], min_members=3)
    assert report.groups == []
