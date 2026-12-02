#!/usr/bin/env bash
# Launch the MetaClean desktop interface.
set -euo pipefail

cd "$(dirname "$0")"

if [[ -x "venv/bin/python" ]]; then
    PYTHON="venv/bin/python"
elif [[ -x ".venv/bin/python" ]]; then
    PYTHON=".venv/bin/python"
else
    echo "MetaClean is not installed yet. Run ./install.sh first."
    exit 1
fi

if ! "$PYTHON" -c "import PySide6" >/dev/null 2>&1; then
    echo "The desktop GUI dependency is missing."
    echo "Install it with: $PYTHON -m pip install -r requirements-gui.txt"
    exit 1
fi

exec "$PYTHON" gui_main.py "$@"
