"""Reusable cards, badges, banners and empty states."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from metaclean_gui.util import (
    button,
    label,
    repolish,
    set_property,
    set_themed_icon,
    themed_button,
    themed_icon_label,
)


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None, *, tone: str | None = None,
                 accent: bool = False) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        if tone:
            self.setProperty("tone", tone)
        if accent:
            self.setProperty("accent", True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(20, 18, 20, 18)
        self.body.setSpacing(12)

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout) -> None:
        self.body.addLayout(layout)


class StatCard(Card):
    def __init__(self, title: str, value: str = "0", hint: str = "",
                 icon_name: str = "dashboard", parent: QWidget | None = None) -> None:
        super().__init__(parent, tone="alt")
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(10)
        tile = QFrame()
        tile.setObjectName("iconTile")
        tile.setFixedSize(38, 38)
        tile_layout = QHBoxLayout(tile)
        tile_layout.setContentsMargins(0, 0, 0, 0)
        glyph = themed_icon_label(icon_name, 19, "primary")
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile_layout.addWidget(glyph)
        top.addWidget(tile)
        self.title_label = label(title.upper(), "statLabel")
        top.addWidget(self.title_label, 1)
        self.body.addLayout(top)

        self.value_label = label(value, "statValue")
        self.body.addWidget(self.value_label)
        self.hint_label = label(hint, "statHint", wrap=True)
        self.hint_label.setVisible(bool(hint))
        self.body.addWidget(self.hint_label)

    def set_value(self, value: str | int, hint: str | None = None) -> None:
        self.value_label.setText(str(value))
        if hint is not None:
            self.hint_label.setText(hint)
            self.hint_label.setVisible(bool(hint))


class Badge(QLabel):
    def __init__(self, text: str = "", level: str = "NEUTRAL",
                 parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("badge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.set_level(level)

    def set_level(self, level: str) -> None:
        set_property(self, "level", level)
        # Status is never carried by colour alone; expose text to assistive tech.
        if self.text():
            self.setAccessibleName(f"Status: {self.text()}")

    def set_badge(self, text: str, level: str) -> None:
        self.setText(text)
        self.set_level(level)
        self.setAccessibleName(f"Status: {text}" if text else "")


class StatusPill(QLabel):
    def __init__(self, text: str = "", level: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("statusPill")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        if level:
            self.setProperty("level", level)

    def set_status(self, text: str, level: str = "") -> None:
        self.setText(text)
        set_property(self, "level", level)


class SectionHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        column.addWidget(label(title, "sectionTitle"))
        if subtitle:
            column.addWidget(label(subtitle, "muted", wrap=True))
        layout.addLayout(column, 1)
        self.actions = QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(8)
        layout.addLayout(self.actions)

    def add_action(self, widget: QWidget) -> QWidget:
        self.actions.addWidget(widget)
        return widget


class ElidedPathLabel(QLabel):
    """A path label that elides in the middle while keeping the full value.

    The complete path is always available as the tooltip and through the
    accompanying :class:`PathValue` copy button.  Only the on-screen text is
    shortened; the underlying path passed to file operations is untouched.
    """

    def __init__(self, object_name: str = "mono", parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.setObjectName(object_name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(60)
        self._full = ""

    def set_full_path(self, path: str | None) -> None:
        self._full = str(path or "")
        self.setToolTip(self._full)
        self.setAccessibleName(f"Path: {self._full}")
        self._update_text()

    def full_path(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._update_text()

    def _update_text(self) -> None:
        if not self._full:
            self.setText("—")
            return
        available = max(40, self.width() - 2)
        self.setText(self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideMiddle, available))


class PathValue(QWidget):
    """Elided path display with a copy action for the complete value."""

    def __init__(self, path: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.label = ElidedPathLabel(parent=self)
        self.label.set_full_path(path)
        layout.addWidget(self.label, 1)
        self.copy_button = themed_button(
            "",
            "copy",
            role="muted",
            size=14,
            variant="ghost",
            tooltip="Copy the complete path",
        )
        self.copy_button.setAccessibleName("Copy the complete path")
        self.copy_button.setFixedSize(28, 28)
        self.copy_button.clicked.connect(self._copy)
        layout.addWidget(self.copy_button, 0)

    def set_path(self, path: str | None) -> None:
        self.label.set_full_path(path)

    def path(self) -> str:
        return self.label.full_path()

    def _copy(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.label.full_path())


class Banner(QFrame):
    """Inline information, success, warning or error banner."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("banner")
        self.setProperty("level", "info")
        self.setVisible(False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(13, 11, 13, 11)
        layout.setSpacing(10)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(20, 20)
        self.icon_label.setAccessibleName("")
        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        self.title_label = label("", "bannerTitle")
        self.text_label = label("", "bannerText", wrap=True)
        column.addWidget(self.title_label)
        column.addWidget(self.text_label)
        layout.addLayout(column, 1)
        self.action_button = QPushButton("")
        self.action_button.setObjectName("linkButton")
        self.action_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_button.setVisible(False)
        self.action_button.clicked.connect(self._run_action)
        layout.addWidget(self.action_button, 0, Qt.AlignmentFlag.AlignTop)
        self.close_button = QPushButton("×")
        self.close_button.setObjectName("iconButton")
        self.close_button.setFixedSize(26, 26)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setAccessibleName("Dismiss message")
        self.close_button.setToolTip("Dismiss this message")
        self.close_button.clicked.connect(self.hide)
        layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)

    def _run_action(self) -> None:
        callback = getattr(self, "_action_callback", None)
        if callable(callback):
            callback()

    def show_message(
        self,
        level: str,
        title: str,
        text: str = "",
        *,
        action_text: str = "",
        action: Optional[Callable[[], None]] = None,
    ) -> None:
        level = level if level in ("info", "success", "warning", "error") else "info"
        set_property(self, "level", level)
        names = {
            "info": "about",
            "success": "check",
            "warning": "alert",
            "error": "error",
        }
        roles = {
            "info": "info",
            "success": "success",
            "warning": "warning",
            "error": "danger",
        }
        set_themed_icon(self.icon_label, names[level], roles[level], 18)
        self.title_label.setText(title)
        self.text_label.setText(text)
        self.text_label.setVisible(bool(text))
        level_word = {
            "info": "Information",
            "success": "Success",
            "warning": "Warning",
            "error": "Error",
        }[level]
        self.setAccessibleName(f"{level_word}: {title}")
        self.setAccessibleDescription(text)
        self._action_callback = action
        if action_text and action is not None:
            self.action_button.setText(action_text)
            self.action_button.setAccessibleName(action_text)
            self.action_button.setVisible(True)
        else:
            self.action_button.setVisible(False)
            self.action_button.setText("")
        self.setVisible(True)


def top_aligned(widget: QWidget) -> QWidget:
    """Wrap a widget so a stretching parent keeps it at its natural height."""
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(widget)
    layout.addStretch(1)
    return holder


class EmptyState(Card):
    """Centred guidance shown before a page has anything to display.

    The content can be updated in place so a page can move from "nothing
    selected" to "ready to run" without replacing widgets or changing layout.
    """

    def __init__(self, title: str, message: str, icon_name: str = "search",
                 action_text: str = "", action: Optional[Callable[[], None]] = None,
                 parent: QWidget | None = None, *, action_icon: str = "",
                 compact: bool = False) -> None:
        super().__init__(parent, tone="soft")
        self._action = action
        self._compact = compact
        if compact:
            self.body.setContentsMargins(20, 22, 20, 22)
            self.body.setSpacing(6)
        else:
            self.body.setContentsMargins(28, 32, 28, 32)
            self.body.setSpacing(10)
        self.body.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.glyph = themed_icon_label(icon_name, 28 if compact else 38, "primary")
        self.glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body.addWidget(self.glyph, 0, Qt.AlignmentFlag.AlignHCenter)

        self.title_label = label(title, "emptyTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setWordWrap(True)
        self.body.addWidget(self.title_label)

        self._text_width = 440 if compact else 560
        self.text_label = label(message, "emptyText", wrap=True)
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Use the fixed width as a maximum, not a hard width, so a narrow window
        # can shrink the centred guidance instead of forcing horizontal overflow.
        self.text_label.setMaximumWidth(self._text_width)
        self.text_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.text_label.setMinimumWidth(0)
        self._fit_text()
        self.body.addWidget(self.text_label, 0, Qt.AlignmentFlag.AlignHCenter)

        self.action_button: Optional[QPushButton] = None
        if action_text and action is not None:
            if action_icon:
                self.action_button = themed_button(
                    action_text, action_icon, role="onPrimary", size=16, variant="primary"
                )
            else:
                self.action_button = button(action_text, variant="primary")
            self.action_button.clicked.connect(self._invoke_action)
            self.body.addWidget(self.action_button, 0, Qt.AlignmentFlag.AlignHCenter)

    def _invoke_action(self) -> None:
        if self._action is not None:
            self._action()

    def _fit_text(self) -> None:
        """Size the wrapped message to its current (capped) width.

        A centred wrapped label inside a vertical layout keeps its one-line
        height, which clips longer guidance, so the height is derived from the
        width explicitly instead.  The width is capped, not fixed, so a narrow
        window shrinks the label and the height is recomputed for that width.
        """
        width = self.text_label.width()
        if width <= 0 or width > self._text_width:
            width = self._text_width
        height = self.text_label.heightForWidth(width)
        if height > 0:
            self.text_label.setFixedHeight(height)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._fit_text()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._fit_text()

    def set_content(self, title: str, message: str) -> None:
        self.title_label.setText(title)
        self.text_label.setText(message)
        self._fit_text()

    def set_action(self, text: str, action: Callable[[], None],
                   icon_name: str = "") -> None:
        self._action = action
        if self.action_button is None:
            return
        self.action_button.setText(text)
        if icon_name:
            set_themed_icon(self.action_button, icon_name, "white", 16)

    def set_action_visible(self, visible: bool) -> None:
        if self.action_button is not None:
            self.action_button.setVisible(visible)

    def set_icon(self, name: str) -> None:
        set_themed_icon(self.glyph, name, "primary", 28 if self._compact else 38)


def _short_risk_explanation(report) -> str:
    """One plain-language sentence derived from real report flags."""

    if report.gps_detected:
        return "This image can reveal the precise location where it was captured."
    if report.personal_information_detected:
        return "This image contains information that can identify its author or owner."
    if report.device_identifiers_detected:
        return "This image contains device identifiers that can link it to a specific camera."
    if report.timestamps_detected:
        return "This image contains capture times that can reveal activity patterns."
    if report.thumbnails_detected:
        return "This image contains an embedded preview that may retain removed content."
    if report.overall_risk.value in ("CRITICAL", "HIGH", "MEDIUM"):
        return "This image contains metadata that may expose private details."
    return "No significant privacy exposure was detected in the assessed metadata."


def _main_concerns(report) -> list[str]:
    """Concise, factual concerns for the compact summary."""

    concerns: list[str] = []
    if report.gps_detected:
        concerns.append("Precise GPS location detected.")
    if report.personal_information_detected:
        concerns.append("Author, owner, or contact information detected.")
    if report.device_identifiers_detected:
        concerns.append("Camera or device identifiers detected.")
    if report.timestamps_detected:
        concerns.append("Capture timestamps detected.")
    if report.thumbnails_detected:
        concerns.append("Embedded thumbnail detected.")

    sensitive_categories = {
        item.category for item in report.items if item.is_sensitive
    }
    for category, text in (
        ("identifiers", "Unique document identifiers detected."),
        ("comments", "Free-text comments or descriptions detected."),
        ("copyright", "Copyright or rights information detected."),
        ("software", "Software or editing environment detected."),
    ):
        if category in sensitive_categories and text not in concerns:
            concerns.append(text)
    return concerns[:5]


class RiskSummaryCard(Card):
    """Compact display of the backend's real risk score and level."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, accent=True)
        self.body.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(12)
        text_column = QVBoxLayout()
        text_column.setContentsMargins(0, 0, 0, 0)
        text_column.setSpacing(2)
        text_column.addWidget(label("PRIVACY RISK", "eyebrow"))
        self.badge = Badge("—", "NEUTRAL")
        text_column.addWidget(self.badge)
        top.addLayout(text_column, 1)
        score_row = QHBoxLayout()
        score_row.setSpacing(2)
        score_row.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.score_label = label("—", "bigScore")
        self.score_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        score_row.addWidget(self.score_label)
        suffix = label("/ 100", "scoreSuffix")
        suffix.setAlignment(Qt.AlignmentFlag.AlignBottom)
        score_row.addWidget(suffix)
        top.addLayout(score_row)
        self.body.addLayout(top)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.body.addWidget(self.bar)

        self.narrative = label("No scan has been run yet.", "muted", wrap=True)
        self.body.addWidget(self.narrative)

        self.detail = label("", "faint", wrap=True)
        self.detail.setVisible(False)
        self.body.addWidget(self.detail)

    def set_report(self, report) -> None:
        if report is None:
            self.badge.set_badge("—", "NEUTRAL")
            self.score_label.setText("—")
            self.bar.setValue(0)
            set_property(self.bar, "risk", "")
            repolish(self.bar)
            self.narrative.setText("No privacy report was produced.")
            self.detail.setVisible(False)
            return
        level = report.overall_risk.value
        self.badge.set_badge(level, level)
        self.score_label.setText(str(report.risk_score))
        self.bar.setValue(int(report.risk_score))
        set_property(self.bar, "risk", level)
        repolish(self.bar)
        self.narrative.setText(report.summary_narrative or "")
        if report.score_explanation:
            self.detail.setText(report.score_explanation)
            self.detail.setVisible(True)
        else:
            self.detail.setVisible(False)


class ScannerRiskSummaryCard(Card):
    """Scanner-specific compact risk summary with score details."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, accent=True)
        self.body.setContentsMargins(20, 16, 20, 16)
        self.body.setSpacing(9)

        top = QHBoxLayout()
        top.setSpacing(12)
        text_column = QVBoxLayout()
        text_column.setContentsMargins(0, 0, 0, 0)
        text_column.setSpacing(5)
        text_column.addWidget(label("PRIVACY RISK", "eyebrow"))
        self.badge = Badge("—", "NEUTRAL")
        text_column.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignLeft)
        top.addLayout(text_column, 1)
        score_row = QHBoxLayout()
        score_row.setSpacing(2)
        score_row.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        self.score_label = label("—", "riskScore")
        self.score_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        score_row.addWidget(self.score_label)
        suffix = label("/ 100", "scoreSuffix")
        suffix.setAlignment(Qt.AlignmentFlag.AlignBottom)
        score_row.addWidget(suffix)
        top.addLayout(score_row)
        self.body.addLayout(top)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.body.addWidget(self.bar)

        self.narrative = label("No scan has been run yet.", "muted", wrap=True)
        self.body.addWidget(self.narrative)

        self.concerns_title = label("Main concerns", "riskConcernTitle")
        self.concerns_title.setVisible(False)
        self.body.addWidget(self.concerns_title)
        self.concerns_container = QWidget()
        self.concerns_layout = QVBoxLayout(self.concerns_container)
        self.concerns_layout.setContentsMargins(0, 0, 0, 0)
        self.concerns_layout.setSpacing(2)
        self.body.addWidget(self.concerns_container)

        self.details_toggle = themed_button(
            "How is this score calculated?",
            "chevron-right",
            role="muted",
            size=14,
            variant="ghost",
        )
        self.details_toggle.clicked.connect(self._toggle_details)
        self.body.addWidget(self.details_toggle, 0, Qt.AlignmentFlag.AlignLeft)

        self.details_container = QWidget()
        details_layout = QVBoxLayout(self.details_container)
        details_layout.setContentsMargins(0, 2, 0, 0)
        details_layout.setSpacing(5)
        self.detail = label("", "faint", wrap=True)
        details_layout.addWidget(self.detail)
        self.components_container = QWidget()
        self.components_layout = QVBoxLayout(self.components_container)
        self.components_layout.setContentsMargins(0, 0, 0, 0)
        self.components_layout.setSpacing(2)
        details_layout.addWidget(self.components_container)
        self.cap_label = label("", "faint", wrap=True)
        details_layout.addWidget(self.cap_label)
        details_layout.addWidget(
            label(
                "The score is an explanatory heuristic, not a probability or a "
                "scientifically validated security metric.",
                "faint",
                wrap=True,
            )
        )
        self.details_container.setVisible(False)
        self.body.addWidget(self.details_container)
        self._details_open = False

    # ------------------------------------------------------------------
    def _toggle_details(self) -> None:
        self._details_open = not self._details_open
        self.details_container.setVisible(self._details_open)
        set_themed_icon(
            self.details_toggle,
            "chevron-down" if self._details_open else "chevron-right",
            "muted",
            14,
        )

    def _clear_concerns(self) -> None:
        while self.concerns_layout.count():
            item = self.concerns_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _clear_components(self) -> None:
        while self.components_layout.count():
            item = self.components_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def set_report(self, report) -> None:
        self._clear_concerns()
        self._clear_components()
        self.cap_label.setText("")
        if report is None:
            self.badge.set_badge("—", "NEUTRAL")
            self.score_label.setText("—")
            self.bar.setValue(0)
            set_property(self.bar, "risk", "")
            repolish(self.bar)
            self.narrative.setText("No privacy report was produced.")
            self.concerns_title.setVisible(False)
            self.details_toggle.setVisible(False)
            self.details_container.setVisible(False)
            self._details_open = False
            return
        level = report.overall_risk.value
        self.badge.set_badge(level, level)
        self.score_label.setText(str(report.risk_score))
        self.bar.setValue(int(report.risk_score))
        set_property(self.bar, "risk", level)
        repolish(self.bar)
        self.narrative.setText(_short_risk_explanation(report))

        concerns = _main_concerns(report)
        for concern in concerns:
            self.concerns_layout.addWidget(label(f"• {concern}", "riskConcern", wrap=True))
        self.concerns_title.setVisible(bool(concerns))

        self.detail.setText(report.score_explanation or "")
        for comp in report.score_components:
            if not comp.count:
                continue
            self.components_layout.addWidget(
                label(
                    f"{comp.level}: {comp.count} × {comp.weight_per_tag} = "
                    f"{comp.raw_contribution} (capped at {comp.capped_contribution})",
                    "riskComponent",
                    wrap=True,
                )
            )
        self.cap_label.setText(
            f"Final score = min(100, total) = {report.risk_score}."
        )
        self.details_toggle.setVisible(bool(report.score_explanation or report.score_components))
        self.details_container.setVisible(self._details_open)
        set_themed_icon(
            self.details_toggle,
            "chevron-down" if self._details_open else "chevron-right",
            "muted",
            14,
        )


class KeyValueGrid(Card):
    """Two-column key/value summary card."""

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent, tone="alt")
        self.body.setSpacing(8)
        if title:
            self.body.addWidget(label(title, "sectionTitle"))
        self._grid = QVBoxLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(7)
        self.body.addLayout(self._grid)
        self._rows: list[tuple[QLabel, QLabel]] = []

    def add_row(self, key: str, value: str = "—") -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        key_label = label(key, "muted")
        key_label.setMinimumWidth(150)
        value_label = label(value, "mono", wrap=True)
        # Long filenames/paths must not pin the card's minimum width; let the
        # value shrink and wrap instead of forcing horizontal overflow.
        value_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        value_label.setMinimumWidth(0)
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(key_label, 0)
        row.addWidget(value_label, 1)
        self._grid.addLayout(row)
        self._rows.append((key_label, value_label))

    def set_value(self, key: str, value: str) -> None:
        for key_label, value_label in self._rows:
            if key_label.text() == key:
                value_label.setText(value)
                return
