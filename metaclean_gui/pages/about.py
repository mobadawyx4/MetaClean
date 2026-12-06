"""About MetaClean page."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

import config
from metaclean_gui import icons
from metaclean_gui.pages.base import BasePage
from metaclean_gui.util import label, open_in_file_manager, themed_button
from metaclean_gui.widgets.cards import Card, StatusPill


class AboutPage(BasePage):
    title = "About MetaClean"
    subtitle = "Project information, scope and limitations"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        hero = Card(accent=True)
        row = QHBoxLayout()
        row.setSpacing(18)
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(72))
        logo.setFixedSize(74, 74)
        row.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addWidget(label("METADATA PRIVACY SUITE", "eyebrow"))
        column.addWidget(label(f"{config.APP_NAME} {config.APP_VERSION}", "pageTitle"))
        column.addWidget(
            label(
                "Image metadata intelligence, privacy analysis, sanitization and "
                "independent verification — local and offline.",
                "pageSubtitle",
                wrap=True,
            )
        )
        pills = QHBoxLayout()
        pills.setSpacing(7)
        pills.addWidget(StatusPill("Cybersecurity graduation project", ""))
        pills.addWidget(StatusPill("MIT License", ""))
        pills.addStretch(1)
        column.addLayout(pills)
        row.addLayout(column, 1)
        hero.add_layout(row)
        self.add(hero)

        scope = Card()
        scope.body.addWidget(label("WHAT METACLEAN DOES", "eyebrow"))
        for text in (
            "Scans EXIF, GPS, IPTC, XMP, MakerNotes, ICC profiles, thumbnails and container structure.",
            "Shows dedicated Sensitive Data and Location/GPS analysis, with copy/open-map actions on explicit user request.",
            "Explains privacy exposure with a documented five-level heuristic score.",
            "Sanitizes a private temporary copy, validates it, then replaces only the output atomically.",
            "Re-opens and independently re-scans the output instead of trusting an exit code.",
            "Exports redacted JSON, CSV and HTML reports using the same engine as the command-line tool.",
        ):
            scope.body.addWidget(label(f"• {text}", "muted", wrap=True))
        self.add(scope)

        security = Card(tone="alt")
        security.body.addWidget(label("SECURITY MODEL", "eyebrow"))
        for text in (
            "No automatic network access, no telemetry and no execution of metadata values. Optional reverse geocoding is off by default and always requires explicit confirmation.",
            "Symbolic links and same-file aliases are refused; outputs use argument-list ExifTool calls.",
            "Reports are redacted by default, keeping only a safe set of fields, and are protected against CSV and HTML injection.",
            "The desktop app uses the same proven security engine as the command-line tool rather than a separate implementation.",
        ):
            security.body.addWidget(label(f"• {text}", "muted", wrap=True))
        self.add(security)

        limits = Card()
        limits.body.addWidget(label("LIMITATIONS", "eyebrow"))
        for text in (
            "Metadata on supported image structures only. Steganography and visible pixel content are out of scope.",
            "Privacy scores are explanatory heuristics, not a validated scientific risk metric.",
            "Without ExifTool, some IPTC, XMP and MakerNotes fields cannot be inspected; MetaClean then reports the output as not verified rather than assuming it is clean.",
            "VERIFIED CLEAN does not mean the visible image is safe to publish.",
            "ExifTool support for exotic vendor MakerNotes varies by camera model.",
        ):
            limits.body.addWidget(label(f"• {text}", "muted", wrap=True))
        self.add(limits)

        shortcuts = Card(tone="soft")
        shortcuts.body.addWidget(label("KEYBOARD SHORTCUTS", "eyebrow"))
        for text in (
            "Ctrl+O — Open image in the current workflow (or Scanner).",
            "Ctrl+V — Paste image from clipboard (actual image data only).",
            "Ctrl+R — Scan or verify, depending on the active page.",
            "Ctrl+Shift+S — Export/save report from the Reports page.",
            "Ctrl+1 … Ctrl+8 — Navigate between application pages.",
        ):
            shortcuts.body.addWidget(label(f"• {text}", "muted", wrap=True))
        self.add(shortcuts)

        docs = Card(tone="soft")
        docs.body.addWidget(label("DOCUMENTATION & DEPENDENCIES", "eyebrow"))
        docs.body.addWidget(
            label(
                f"Version: {config.APP_VERSION} · Python {'.'.join(map(str, __import__('sys').version_info[:3]))} · "
                f"ExifTool: {config.EXIFTOOL_VERSION if config.EXIFTOOL_AVAILABLE else 'not available'} · "
                f"PySide6: {__import__('PySide6').__version__}",
                "muted",
                wrap=True,
            )
        )
        docs.body.addWidget(
            label(
                "The CLI keeps its original commands, exit codes and security behaviour. "
                "See README.md and docs/GUI.md for installation and usage.",
                "muted",
                wrap=True,
            )
        )
        open_docs = themed_button(
            "Open project folder", "folder", role="muted", size=16, variant="ghost"
        )
        open_docs.clicked.connect(lambda: open_in_file_manager(config.__file__))
        docs.body.addWidget(open_docs, 0, Qt.AlignmentFlag.AlignLeft)
        self.add(docs)
        self.add_stretch(1)
