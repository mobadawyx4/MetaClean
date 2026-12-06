"""Local application preferences (theme and default output location)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSettings, QStandardPaths

import config

ORGANIZATION = "MetaClean"
APPLICATION = "MetaClean Desktop"


def _first_writable_standard_location() -> Optional[Path]:
    """Return Pictures, then Downloads, then Documents, then the home folder."""
    for location in (
        QStandardPaths.StandardLocation.PicturesLocation,
        QStandardPaths.StandardLocation.DownloadLocation,
        QStandardPaths.StandardLocation.DocumentsLocation,
    ):
        value = QStandardPaths.writableLocation(location)
        if value:
            candidate = Path(value)
            if candidate.is_dir() or candidate.parent.is_dir():
                return candidate
    home = Path.home()
    return home if home.is_dir() else None


class Settings:
    """Minimal QSettings wrapper.

    Only UI preferences are stored.  No scan history, metadata, filenames or
    reports are persisted by the desktop application.
    """

    def __init__(self, qsettings: Optional[QSettings] = None) -> None:
        self._settings = qsettings or QSettings(ORGANIZATION, APPLICATION)

    # ------------------------------------------------------------------
    def theme(self) -> str:
        value = str(self._settings.value("appearance/theme", "dark") or "dark").lower()
        return value if value in ("dark", "light") else "dark"

    def set_theme(self, theme_name: str) -> None:
        self._settings.setValue("appearance/theme", theme_name if theme_name in ("dark", "light") else "dark")
        self._settings.sync()

    def default_output_dir(self) -> str:
        return str(self._settings.value("paths/default_output_dir", "") or "")

    def set_default_output_dir(self, path: str) -> None:
        self._settings.setValue("paths/default_output_dir", path or "")
        self._settings.sync()

    def default_scan_mode(self) -> str:
        value = str(self._settings.value("scan/default_mode", "standard") or "standard").lower()
        return value if value in config.SCAN_MODES else "standard"

    def set_default_scan_mode(self, mode: str) -> None:
        self._settings.setValue(
            "scan/default_mode", mode if mode in config.SCAN_MODES else "standard"
        )
        self._settings.sync()

    def geocoding_enabled(self) -> bool:
        """Whether the user has opted in to optional reverse geocoding.

        Disabled by default.  Even when enabled, a location lookup still
        requires an explicit per-request confirmation in the Scanner page.
        """
        value = self._settings.value("privacy/reverse_geocoding", False)
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

    def set_geocoding_enabled(self, enabled: bool) -> None:
        self._settings.setValue("privacy/reverse_geocoding", bool(enabled))
        self._settings.sync()

    # ------------------------------------------------------------------
    def last_directory(self) -> str:
        """Last folder used in a file dialog (L6).

        Only the folder path is stored — never a selected filename — and it is
        validated before use so a deleted folder falls back to a standard
        location safely.
        """
        value = str(self._settings.value("paths/last_directory", "") or "")
        if value:
            try:
                if Path(value).is_dir():
                    return value
            except (OSError, ValueError):
                pass
        return ""

    def set_last_directory(self, path: str) -> None:
        if not path:
            return
        try:
            candidate = Path(path)
            folder = str(candidate if candidate.is_dir() else candidate.parent)
        except (OSError, ValueError):
            return
        if folder and Path(folder).is_dir():
            self._settings.setValue("paths/last_directory", folder)
            self._settings.sync()

    # ------------------------------------------------------------------
    def suggested_output(self, input_path: str) -> str:
        """Suggest <stem>_clean<suffix> without resolving or touching the input.

        A clipboard copy lives in MetaClean's disposable cache directory, so a
        cleaned output is never suggested there.  Without an explicit output
        folder the user's Pictures/Downloads/Documents location is used.
        """
        if not input_path:
            return ""
        source = Path(input_path)
        directory = self.default_output_dir()
        if directory:
            parent = Path(directory)
        else:
            try:
                from metaclean_gui.util import is_clipboard_temp_path

                clipboard_source = is_clipboard_temp_path(source)
            except Exception:
                clipboard_source = False
            parent = (
                _first_writable_standard_location()
                if clipboard_source
                else source.parent
            ) or source.parent
        try:
            return str(parent / f"{source.stem}_clean{source.suffix}")
        except (OSError, ValueError):
            return ""

    def suggested_report_path(self, input_path: str, extension: str) -> str:
        """Suggest a report path, avoiding the disposable clipboard folder."""
        if not input_path:
            return ""
        source = Path(input_path)
        directory = self.default_output_dir()
        if directory:
            parent = Path(directory)
        else:
            try:
                from metaclean_gui.util import is_clipboard_temp_path

                clipboard_source = is_clipboard_temp_path(source)
            except Exception:
                clipboard_source = False
            parent = (
                _first_writable_standard_location()
                if clipboard_source
                else source.parent
            ) or source.parent
        suffix = extension if str(extension).startswith(".") else f".{extension}"
        try:
            return str(parent / f"{source.stem}_report{suffix}")
        except (OSError, ValueError):
            return ""
