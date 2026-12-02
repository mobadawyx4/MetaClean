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
from metaclean_gui.util import clear_layout, label, themed_icon_label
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
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self._quick_scan = quick_scan
        self._quick_clean = quick_clean

        self.add(self._build_summary())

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
        self.add_stretch(1)

        self.session.changed.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------
    def _build_summary(self) -> Card:
        card = Card()
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(24)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(6)
        left.addWidget(label("SESSION TOTALS", "eyebrow"))
        value_row = QHBoxLayout()
        value_row.setSpacing(10)
        self.summary_scanned = label("0", "summaryValue")
        value_row.addWidget(self.summary_scanned, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addWidget(
            label("images inspected", "summaryLabel"), 0, Qt.AlignmentFlag.AlignBottom
        )
        value_row.addStretch(1)
        left.addLayout(value_row)
        left.addWidget(
            label(
                "Current session only — nothing is recorded or sent anywhere.",
                "summaryHint",
            )
        )
        layout.addLayout(left, 1)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(10)
        sensitive_row = QHBoxLayout()
        sensitive_row.setSpacing(18)
        sensitive_row.addWidget(label("Sensitive findings", "summaryLabel"), 1)
        self.summary_sensitive = label("0", "accentValue")
        sensitive_row.addWidget(self.summary_sensitive, 0)
        right.addLayout(sensitive_row)
        verified_row = QHBoxLayout()
        verified_row.setSpacing(18)
        verified_row.addWidget(label("Verified clean", "summaryLabel"), 1)
        self.summary_verified = label("0", "successValue")
        verified_row.addWidget(self.summary_verified, 0)
        right.addLayout(verified_row)
        layout.addLayout(right, 0)
        card.add_layout(layout)
        return card

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        snapshot = self.session.snapshot()
        self.scanned_card.set_value(snapshot["scanned"])
        self.sensitive_card.set_value(snapshot["sensitive_findings"])
        self.cleaned_card.set_value(snapshot["cleaned"])
        self.verified_card.set_value(snapshot["verified_clean"])
        self.summary_scanned.setText(str(snapshot["scanned"]))
        self.summary_sensitive.setText(str(snapshot["sensitive_findings"]))
        self.summary_verified.setText(str(snapshot["verified_clean"]))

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
