"""Presentation-only sanitisation for untrusted text (2.0.2).

Image metadata, filenames and backend diagnostics are attacker-controlled in
the sense that a crafted file can contain arbitrary bytes.  Those bytes must
never be written verbatim to a terminal or a rich-text widget: ANSI escape
sequences, OSC hyperlinks, C0/C1 controls and Unicode bidirectional overrides
can manipulate what the user sees.

This module is deliberately presentation-only.  It never changes the values
used for scanning, cleaning, hashing or report serialisation; callers pass
untrusted text through :func:`sanitize_text` only when displaying it.
"""

from __future__ import annotations

import unicodedata
from typing import Any, Optional

# Characters that are invisible or can reorder/obscure the surrounding text.
_BIDI_AND_INVISIBLE = frozenset(
    {
        0x061C,  # Arabic letter mark
        0x200B,  # zero width space
        0x200C,  # zero width non-joiner
        0x200D,  # zero width joiner
        0x200E,  # left-to-right mark
        0x200F,  # right-to-left mark
        0x2028,  # line separator
        0x2029,  # paragraph separator
        0x202A,  # LRE
        0x202B,  # RLE
        0x202C,  # PDF
        0x202D,  # LRO
        0x202E,  # RLO
        0x2060,  # word joiner
        0x2061,
        0x2062,
        0x2063,
        0x2064,
        0x2066,  # LRI
        0x2067,  # RLI
        0x2068,  # FSI
        0x2069,  # PDI
        0xFEFF,  # zero width no-break space / BOM
        0x00AD,  # soft hyphen
    }
)

_C0_NAMES = {
    0x07: "\\a",
    0x08: "\\b",
    0x09: "\\t",
    0x0A: "\\n",
    0x0B: "\\v",
    0x0C: "\\f",
    0x0D: "\\r",
    0x1B: "\\e",
}


def _escape_codepoint(ch: str) -> str:
    codepoint = ord(ch)
    if codepoint < 0x20 or codepoint == 0x7F:
        return _C0_NAMES.get(codepoint, f"\\x{codepoint:02x}")
    if 0x80 <= codepoint <= 0x9F:
        return f"\\x{codepoint:02x}"
    if codepoint in _BIDI_AND_INVISIBLE:
        return f"<U+{codepoint:04X}>"
    category = unicodedata.category(ch)
    if category in {"Cc", "Cf", "Cs"}:
        return f"<U+{codepoint:04X}>"
    return ch


def sanitize_text(
    value: Any,
    *,
    limit: Optional[int] = None,
    preserve_newlines: bool = False,
) -> str:
    """Return a display-safe representation of ``value``.

    * C0/C1 controls (including ESC) become visible ``\\xNN`` escapes.
    * Newlines/tabs are escaped unless ``preserve_newlines`` is true.
    * Bidirectional controls, zero-width characters and other Unicode format
      characters become ``<U+XXXX>`` markers.
    * The original object is never modified.
    """
    if value is None:
        return ""
    text = str(value)
    out: list[str] = []
    for ch in text:
        if ch in ("\n", "\t") and preserve_newlines:
            out.append(ch)
            continue
        out.append(_escape_codepoint(ch))
    rendered = "".join(out)
    if limit is not None and len(rendered) > limit:
        if limit <= 0:
            return ""
        rendered = rendered[: max(0, limit - 1)] + "…"
    return rendered


def sanitize_path(value: Any, *, limit: Optional[int] = None) -> str:
    """Sanitise a filesystem path for display."""
    return sanitize_text(value, limit=limit)


def contains_unsafe_controls(value: Any) -> bool:
    """True when a string contains controls that :func:`sanitize_text` changes."""
    if value is None:
        return False
    text = str(value)
    return sanitize_text(text) != text
