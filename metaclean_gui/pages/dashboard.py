"""Dashboard page — real session statistics only."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from metaclean_gui import icons, theme
from metaclean_gui.pages.base import BasePage
from metaclean_gui.session import RecentOperation, SessionStore
from metaclean_gui.util import clear_layout, label, repolish, themed_icon_label
from metaclean_gui.widgets.cards import Card, EmptyState, SectionHeader, StatCard


class DashboardPage(BasePage):
    title = "Dashboard"
    subtitle = "Session overview and quick actions"

    def __init__(
        self,
        session: SessionStore,
        *,
        quick_scan: Callable[[], None],
        quick_clean: Callable[[], None],
        drop_handler: Callable[[object], bool] | None = None,
        drop_enabled: Callable[[], bool] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self._quick_scan = quick_scan
        self._quick_clean = quick_clean
        self._drop_handler = drop_handler
        self._drop_enabled = drop_enabled
        self.setAcceptDrops(drop_handler is not None)

        stats = QGridLayout()
        stats.setContentsMargins(0, 0, 0, 0)
        stats.setHorizontalSpacing(14)
        stats.setVerticalSpacing(14)
        self.scanned_card = StatCard(
            "Files scanned", "0", "Unique images inspected in this session", "scan"
        )
        self.cleaned_card = StatCard(
            "Files cleaned", "0", "Successful sanitized copies", "clean"
        )
        self.verified_card = StatCard(
            "Verified clean", "0", "Exact VERIFIED CLEAN outcomes", "verify"
        )
        self.sensitive_card = StatCard(
            "Sensitive findings", "0", "Sensitive fields in scanned images", "alert"
        )
        for index, card in enumerate(
            (self.scanned_card, self.sensitive_card, self.cleaned_card, self.verified_card)
        ):
            stats.addWidget(card, 0, index)
        for index in range(4):
            stats.setColumnStretch(index, 1)
        self.add_layout(stats)

        # Backward-compatible aliases used by existing callers and tests.  The
        # stat cards above are the single source of truth, so the same labels
        # are reused instead of duplicating the numbers in a second summary.
        self.summary_scanned = self.scanned_card.value_label
        self.summary_sensitive = self.sensitive_card.value_label
        self.summary_verified = self.verified_card.value_label

        lower = QHBoxLayout()
        lower.setContentsMargins(0, 0, 0, 0)
        lower.setSpacing(16)

        recent_card = Card()
        header = SectionHeader("Recent operations", "Current session only — nothing is saved")
        recent_card.add(header)
        self.recent_container = QVBoxLayout()
        self.recent_container.setContentsMargins(0, 0, 0, 0)
        self.recent_container.setSpacing(6)
        recent_card.add_layout(self.recent_container)
        recent_card.body.addStretch(1)
        lower.addWidget(recent_card, 2)

        guarantees = Card(tone="alt")
        guarantees.body.addWidget(label("SECURITY GUARANTEES", "eyebrow"))
        for icon_name, title, text in (
            ("shield", "Originals stay untouched", "Cleaning writes a validated copy and replaces only the destination."),
            ("lock", "Local by default", "No automatic network access, no telemetry, no cloud upload. Optional location lookup is opt-in and confirm-only."),
            ("verify", "Independent verification", "The output is re-opened and re-scanned instead of trusting an exit code."),
        ):
            row = QHBoxLayout()
            row.setSpacing(10)
            glyph = themed_icon_label(icon_name, 18, "primary")
            glyph.setFixedSize(20, 20)
            row.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)
            column = QVBoxLayout()
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(1)
            column.addWidget(label(title, "sectionTitle"))
            column.addWidget(label(text, "muted", wrap=True))
            row.addLayout(column, 1)
            guarantees.body.addLayout(row)
        lower.addWidget(guarantees, 1)
        self.add_layout(lower)

        self.drop_card = QFrame()
        self.drop_card.setObjectName("imageDropZone")
        self.drop_card.setProperty("dropActive", False)
        self.drop_card.setAccessibleName("Image drop area")
        self.drop_card.setAccessibleDescription(
            "Drop JPEG, PNG, WebP, TIFF or BMP images to open them in Metadata Scanner."
        )
        drop_layout = QHBoxLayout(self.drop_card)
        drop_layout.setContentsMargins(14, 10, 14, 10)
        drop_layout.setSpacing(12)
        drop_glyph = themed_icon_label("image", 22, "primary")
        drop_glyph.setFixedSize(26, 26)
        drop_glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(drop_glyph, 0, Qt.AlignmentFlag.AlignVCenter)
        drop_text = QVBoxLayout()
        drop_text.setContentsMargins(0, 0, 0, 0)
        drop_text.setSpacing(2)
        drop_text.addWidget(label("Drop images here to scan", "dropTitle"))
        drop_text.addWidget(
            label(
                "JPEG · PNG · WebP · TIFF · BMP — uses the same validation as the "
                "Metadata Scanner and opens accepted images there.",
                "dropHint",
                wrap=True,
            )
        )
        drop_layout.addLayout(drop_text, 1)
        self.add(self.drop_card)

        self.session.changed.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------
    def _set_drop_active(self, active: bool) -> None:
        if bool(self.drop_card.property("dropActive")) == active:
            return
        self.drop_card.setProperty("dropActive", active)
        repolish(self.drop_card)

    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        if self._drop_handler is None or (
            self._drop_enabled is not None and not self._drop_enabled()
        ):
            return
        mime = event.mimeData()
        if mime is not None and (mime.hasUrls() or mime.hasImage()):
            self._set_drop_active(True)
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:  # type: ignore[override]
        self._set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # type: ignore[override]
        self._set_drop_active(False)
        handler = self._drop_handler
        if handler is None:
            return
        if handler(event):
            event.acceptProposedAction()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        snapshot = self.session.snapshot()
        self.scanned_card.set_value(snapshot["scanned"])
        self.sensitive_card.set_value(snapshot["sensitive_findings"])
        self.cleaned_card.set_value(snapshot["cleaned"])
        self.verified_card.set_value(snapshot["verified_clean"])

        clear_layout(self.recent_container)
        recent = self.session.recent
        if not recent:
            empty = EmptyState(
                "No operations yet",
                "Scan an image to see real results appear here. "
                "Nothing is recorded outside this session.",
                icon_name="clock",
                compact=True,
            )
            self.recent_container.addWidget(empty)
            return

        for entry in recent:
            self.recent_container.addWidget(self._recent_row(entry))

    def _recent_row(self, entry: RecentOperation) -> QFrame:
        row = QFrame()
        row.setProperty("card", True)
        row.setProperty("tone", "soft")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(12)
        time_label = label(entry.time, "mono")
        time_label.setFixedWidth(44)
        layout.addWidget(time_label)
        dot = QLabel()
        color = {
            "success": theme.current_theme().success,
            "warning": theme.current_theme().warning,
            "danger": theme.current_theme().danger,
        }.get(entry.level, theme.current_theme().faint)
        dot.setPixmap(icons.icon("check" if entry.level == "success" else "alert", color, 14).pixmap(14, 14))
        dot.setFixedSize(16, 16)
        layout.addWidget(dot)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(entry.action, "sectionTitle"))
        top.addWidget(label(entry.target, "muted"), 1)
        column.addLayout(top)
        column.addWidget(label(entry.detail, "faint", wrap=True))
        layout.addLayout(column, 1)
        return row
