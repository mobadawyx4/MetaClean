"""MetaClean desktop interface.

The GUI is a presentation layer over the existing MetaClean backend.  It never
re-implements scanning, cleaning, verification, redaction, or report writing;
those operations are delegated to :mod:`config` and :mod:`modules`.
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "2.0.4"
