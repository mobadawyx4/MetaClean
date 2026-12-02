#!/usr/bin/env python3
"""MetaClean Desktop entry point.

Launch from the project root with::

    ./venv/bin/python gui_main.py

The CLI entry point (``main.py``) is intentionally untouched and remains the
authoritative command-line interface.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow ``python gui_main.py`` from any working directory.
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metaclean_gui.app import main  # noqa: E402  (path setup must run first)


if __name__ == "__main__":
    raise SystemExit(main())
