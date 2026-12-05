"""Display-sanitisation regression tests (2.0.2)."""

from __future__ import annotations

from modules.safe_display import contains_unsafe_controls, sanitize_text


def test_ansi_escape_sequence_is_neutralised() -> None:
    rendered = sanitize_text("safe\x1b]0;pwned\x07text")
    assert "\x1b" not in rendered
    assert "\x07" not in rendered
    assert "pwned" in rendered


def test_newlines_are_escaped_by_default() -> None:
    rendered = sanitize_text("first\nsecond\tthird")
    assert "\n" not in rendered
    assert "\t" not in rendered
    assert "\\n" in rendered and "\\t" in rendered


def test_newlines_can_be_preserved_for_multiline_fields() -> None:
    rendered = sanitize_text("first\nsecond", preserve_newlines=True)
    assert rendered == "first\nsecond"


def test_bidirectional_override_is_visible() -> None:
    rendered = sanitize_text("a\u202eb")
    assert "\u202e" not in rendered
    assert "<U+202E>" in rendered


def test_limit_bounds_the_rendered_text() -> None:
    rendered = sanitize_text("x" * 50, limit=10)
    assert len(rendered) == 10
    assert rendered.endswith("…")


def test_detection_helper() -> None:
    assert contains_unsafe_controls("\x1b[31m")
    assert not contains_unsafe_controls("ordinary text")
