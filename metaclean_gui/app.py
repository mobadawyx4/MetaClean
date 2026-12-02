"""Application bootstrap for the MetaClean desktop interface."""

from __future__ import annotations

import sys
from typing import Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

import config
from metaclean_gui import icons, theme
from metaclean_gui.main_window import MainWindow
from metaclean_gui.settings import Settings
from metaclean_gui.util import cleanup_clipboard_temp_files, safe_error_text


_FONT_CANDIDATES = (
    "Inter",
    "Segoe UI",
    "Ubuntu",
    "Noto Sans",
    "DejaVu Sans",
    "Liberation Sans",
)


def _choose_font() -> QFont:
    families = set(QFontDatabase.families())
    family = next((name for name in _FONT_CANDIDATES if name in families), "Sans Serif")
    font = QFont(family)
    font.setPointSizeF(10.5)
    return font


def create_application(argv: Optional[Sequence[str]] = None) -> QApplication:
    """Create (or reuse) the QApplication and apply MetaClean branding."""
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        app = existing
    else:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
        app = QApplication(list(argv or []))
    app.setApplicationName(config.APP_NAME)
    app.setApplicationDisplayName(f"{config.APP_NAME} Desktop")
    app.setApplicationVersion(config.APP_VERSION)
    app.setOrganizationName("MetaClean")
    app.setOrganizationDomain("metaclean.local")
    app.setDesktopFileName("metaclean")
    app.setFont(_choose_font())
    app.setWindowIcon(icons.app_icon())
    # Best-effort cleanup of clipboard imports older than 24 hours.  The
    # cleanup never touches recent files that a running scan may still use.
    cleanup_clipboard_temp_files()
    return app


def _install_exception_hook() -> None:
    """Show unexpected failures without writing a log or dumping paths."""

    def hook(exc_type, exc, tb) -> None:  # type: ignore[override]
        message = safe_error_text(exc)
        box = QMessageBox()
        box.setWindowTitle("MetaClean — unexpected error")
        box.setIcon(QMessageBox.Icon.Critical)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(
            "MetaClean encountered an unexpected error. No file was intentionally modified "
            "outside the validated backend workflow."
        )
        # detailedText is always displayed as plain text by Qt.
        box.setDetailedText(message)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()

    sys.excepthook = hook


def main(argv: Optional[Sequence[str]] = None) -> int:
    app = create_application(argv if argv is not None else sys.argv)
    settings = Settings()
    theme.apply_theme(app, settings.theme())
    _install_exception_hook()
    window = MainWindow(settings)
    window.show()
    return app.exec()
