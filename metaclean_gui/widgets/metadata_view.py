"""Metadata viewer: sensitive findings, GPS, grouped tags, and detail panel.

The public API keeps backward-compatible attributes used by existing tests:
- ``MetadataPanel.model`` (TagTableModel) with ``total_rows()``
- ``MetadataPanel.set_scan(scan)``
- ``MetadataPanel.table`` (QTableView)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPixmap, QTextOption
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

import config
from modules.metadata_scanner import MetadataTag, ScanResult
from modules.privacy_analyzer import RiskAssessmentItem
from modules.safe_display import sanitize_text

from metaclean_gui import theme
from metaclean_gui.geocoding import GeocodeError, GeocodeResult, reverse_geocode
from metaclean_gui.labels import category_label, risk_label
from metaclean_gui.metadata_sections import Property, Section, build_sections
from metaclean_gui.util import (
    ask_confirm,
    clear_layout,
    label,
    repolish,
    set_property,
    set_themed_icon,
    themed_button,
    themed_icon_label,
)
from metaclean_gui.widgets.cards import Badge, Card
from metaclean_gui.workers import TaskRunner


class ShrinkableLabel(QLabel):
    """A wrapping label whose minimum width never pins the parent layout.

    A ``QLabel`` with ``wordWrap`` still reports its *longest unbreakable token*
    as ``minimumSizeHint`` width.  For values such as a full file path that
    token can be very wide (observed: 744 px on Windows), forcing the whole
    page wider than the window.  This label keeps the wrapped height but
    exposes a tiny minimum width so the layout can shrink and the text wraps
    (or, when it truly cannot wrap, the surrounding scroll area handles it).
    """

    def minimumSizeHint(self):  # type: ignore[override]
        hint = super().minimumSizeHint()
        hint.setWidth(min(hint.width(), 1))
        return hint

    def sizeHint(self):  # type: ignore[override]
        hint = super().sizeHint()
        # Only clamp width; height from the wrapped text is preserved.
        hint.setWidth(min(hint.width(), 320))
        return hint


def shrinkable_label(text: str = "", object_name: str | None = None) -> ShrinkableLabel:
    control = ShrinkableLabel(text)
    if object_name:
        control.setObjectName(object_name)
    control.setTextFormat(Qt.TextFormat.PlainText)
    control.setWordWrap(True)
    return control

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFORMATIONAL": 4, "—": 5}


def _risk_color(level: str) -> str:
    t = theme.current_theme()
    return {
        "CRITICAL": t.critical,
        "HIGH": t.danger,
        "MEDIUM": t.warning,
        "LOW": t.success,
        "INFORMATIONAL": t.info,
    }.get((level or "").upper(), t.faint)


def _risk_soft(level: str) -> str:
    t = theme.current_theme()
    return {
        "CRITICAL": t.critical_soft,
        "HIGH": t.danger_soft,
        "MEDIUM": t.warning_soft,
        "LOW": t.success_soft,
        "INFORMATIONAL": t.info_soft,
    }.get((level or "").upper(), t.surface_alt)


@dataclass
class TagRow:
    tag: MetadataTag
    item: Optional[RiskAssessmentItem]
    risk: str
    sensitive: bool
    value: str


class TagTableModel(QAbstractTableModel):
    HEADERS = ("Tag", "Group", "Category", "Risk", "Value", "Type")

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._all: List[TagRow] = []
        self._rows: List[TagRow] = []
        self._category = "all"
        self._search = ""
        self._sensitive_only = False
        self._mask_sensitive = False
        self._severity = "all"

    def rowCount(self, parent=QModelIndex()) -> int:  # type: ignore[override]
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # type: ignore[override]
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # type: ignore[override]
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):  # type: ignore[override]
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            if column == 0:
                return row.tag.name
            if column == 1:
                return row.tag.group
            if column == 2:
                return category_label(row.tag.category)
            if column == 3:
                return risk_label(row.risk) if row.risk != "—" else "—"
            if column == 4:
                if row.sensitive and self._mask_sensitive:
                    return "•••••• hidden for screen sharing"
                return sanitize_text(row.value, limit=2000)
            if column == 5:
                return row.tag.value_type
        if role == Qt.ItemDataRole.UserRole:
            return row
        if role == Qt.ItemDataRole.TextAlignmentRole and column in (3, 5):
            return int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.ForegroundRole:
            if column == 3 and row.risk != "—":
                return QColor(_risk_color(row.risk))
        if role == Qt.ItemDataRole.BackgroundRole:
            if row.risk in ("CRITICAL", "HIGH"):
                color = QColor(_risk_soft(row.risk))
                color.setAlpha(110 if theme.current_theme().is_dark else 90)
                return color
        if role == Qt.ItemDataRole.FontRole and column == 0 and row.risk in ("CRITICAL", "HIGH"):
            font = QFont()
            font.setBold(True)
            return font
        return None

    def set_rows(self, rows: List[TagRow]) -> None:
        self.beginResetModel()
        self._all = rows
        self._apply()
        self.endResetModel()

    def set_category(self, category: str) -> None:
        self.beginResetModel()
        self._category = category
        self._apply()
        self.endResetModel()

    def set_search(self, text: str) -> None:
        self.beginResetModel()
        self._search = (text or "").casefold()
        self._apply()
        self.endResetModel()

    def set_sensitive_only(self, enabled: bool) -> None:
        self.beginResetModel()
        self._sensitive_only = enabled
        self._apply()
        self.endResetModel()

    def set_severity(self, severity: str) -> None:
        self.beginResetModel()
        self._severity = severity
        self._apply()
        self.endResetModel()

    def set_mask_sensitive(self, enabled: bool) -> None:
        self.beginResetModel()
        self._mask_sensitive = enabled
        self._apply()
        self.endResetModel()

    def _apply(self) -> None:
        rows = []
        for row in self._all:
            if self._category != "all" and row.tag.category != self._category:
                continue
            if self._sensitive_only and not row.sensitive:
                continue
            if self._severity != "all":
                if self._severity == "SENSITIVE":
                    if not row.sensitive:
                        continue
                elif row.risk != self._severity:
                    continue
            if self._search:
                parts = [row.tag.name, row.tag.group, row.tag.category, row.risk]
                if not (row.sensitive and self._mask_sensitive):
                    parts.append(row.value)
                if self._search not in " ".join(parts).casefold():
                    continue
            rows.append(row)
        self._rows = rows

    def row_at(self, row_index: int) -> Optional[TagRow]:
        if 0 <= row_index < len(self._rows):
            return self._rows[row_index]
        return None

    def total_rows(self) -> int:
        return len(self._all)

    def filtered_rows(self) -> int:
        return len(self._rows)

    def visible_rows(self) -> List[TagRow]:
        return list(self._rows)


class RiskDelegate(QStyledItemDelegate):
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        style = option.widget.style() if option.widget is not None else QApplication.style()
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, option.widget)
        value = str(index.data(Qt.ItemDataRole.DisplayRole) or "—")
        if value == "—":
            painter.setPen(QColor(theme.current_theme().faint))
            painter.drawText(option.rect, Qt.AlignmentFlag.AlignCenter, "—")
            return
        color = QColor(_risk_color(value.upper()))
        soft = QColor(_risk_soft(value.upper()))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        metrics = painter.fontMetrics()
        text_width = metrics.horizontalAdvance(value)
        width = min(option.rect.width() - 10, text_width + 18)
        rect = QRect(option.rect.center().x() - width // 2, option.rect.center().y() - 10, width, 20)
        painter.setBrush(soft)
        painter.setPen(color)
        painter.drawRoundedRect(rect, 9, 9)
        font = painter.font()
        font.setBold(True)
        font.setPointSizeF(max(7.5, font.pointSizeF() - 0.7))
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, value)
        painter.restore()


class FindingRow(QFrame):
    """One expandable sensitive finding with masked-aware detail."""

    selected = Signal(int)

    def __init__(
        self,
        index: int,
        item: RiskAssessmentItem,
        *,
        full_value: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.index = index
        self.item = item
        self.full_value = full_value or item.value_preview
        self._expanded = False
        self._masked = False
        self.setProperty("findingRow", True)
        self.setProperty("selected", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 9, 12, 7)
        header_layout.setSpacing(9)
        self.badge = Badge(item.risk_level.value.title(), item.risk_level.value)
        header_layout.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        self.field_label = label(item.tag_name, "findingField")
        # ``Ignored`` lets the label shrink below its content hint so a long,
        # unbreakable tag name cannot pin the whole page's minimum width
        # (observed on Windows: page min-width jumped to ~1238 px).
        self.field_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.field_label.setMinimumWidth(0)
        self.field_label.setToolTip(
            f"Tag: {item.tag_name}\nCategory: {category_label(item.category)}"
        )
        header_layout.addWidget(self.field_label, 1, Qt.AlignmentFlag.AlignTop)
        self.category_label = label(category_label(item.category), "findingCategory")
        header_layout.addWidget(self.category_label, 0, Qt.AlignmentFlag.AlignTop)
        self.toggle_button = QPushButton()
        self.toggle_button.setObjectName("iconButton")
        self.toggle_button.setFixedSize(26, 26)
        self.toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_button.setToolTip("Show finding details")
        self.toggle_button.setAccessibleName(f"Show details for {item.tag_name}")
        set_themed_icon(self.toggle_button, "chevron-right", "muted", 14)
        self.toggle_button.clicked.connect(self._toggle)
        header_layout.addWidget(self.toggle_button, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(header)

        value_row = QHBoxLayout()
        value_row.setContentsMargins(12, 0, 12, 8)
        value_row.setSpacing(8)
        self.value_label = label("", "findingValue", wrap=True)
        self.value_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.value_label.setMinimumWidth(0)
        value_row.addWidget(self.value_label, 1)
        self.copy_value_button = QPushButton()
        self.copy_value_button.setObjectName("iconButton")
        self.copy_value_button.setFixedSize(26, 26)
        self.copy_value_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_value_button.setToolTip("Copy this value")
        self.copy_value_button.setAccessibleName(f"Copy {item.tag_name} value")
        set_themed_icon(self.copy_value_button, "copy", "muted", 14)
        self.copy_value_button.clicked.connect(self._copy_value)
        value_row.addWidget(self.copy_value_button, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(value_row)

        self.details = QWidget()
        details_layout = QVBoxLayout(self.details)
        details_layout.setContentsMargins(12, 2, 12, 12)
        details_layout.setSpacing(7)
        self.detail_grid = QGridLayout()
        self.detail_grid.setHorizontalSpacing(12)
        self.detail_grid.setVerticalSpacing(5)
        self.detail_grid.setColumnStretch(1, 1)
        details_layout.addLayout(self.detail_grid)
        self._detail_values: Dict[str, QLabel] = {}
        self._build_details()
        self.view_button = themed_button(
            "View full value", "eye", role="muted", size=13, variant="ghost"
        )
        self.view_button.clicked.connect(self._show_full)
        details_layout.addWidget(self.view_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.details.setVisible(False)
        layout.addWidget(self.details)

        self._refresh()

    # ------------------------------------------------------------------
    def _build_details(self) -> None:
        cleaner_text = (
            "Targeted by a cleaning category"
            if self.item.category in config.METADATA_CATEGORIES
            else "Not targeted by any cleaning category"
        )
        rows = (
            ("Field", self.item.tag_name),
            ("Category", category_label(self.item.category)),
            ("Detected value", ""),
            ("Why it matters", self.item.explanation),
            ("Recommended action", self.item.recommendation),
            ("Cleaner", cleaner_text),
        )
        for row, (key, value) in enumerate(rows):
            key_label = label(key, "findingDetailKey")
            key_label.setFixedWidth(130)
            key_label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            )
            value_label = shrinkable_label(value, "findingDetailValue")
            value_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            # A wrapping label still reports its longest unbreakable token as
            # its minimum width, which can pin the whole page to a very wide
            # minimum (observed on Windows: 1238 px).  Let the label shrink and
            # give the value column room to expand so long text wraps and the
            # detail grid never forces a horizontal minimum.
            value_label.setWordWrap(True)
            value_label.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            value_label.setMinimumWidth(0)
            self.detail_grid.addWidget(key_label, row, 0, Qt.AlignmentFlag.AlignTop)
            self.detail_grid.addWidget(value_label, row, 1, Qt.AlignmentFlag.AlignTop)
            self._detail_values[key] = value_label

    def _masked_placeholder(self) -> str:
        return "•••••• hidden while Mask values is enabled"

    def _preview_value(self) -> str:
        if self._masked:
            return self._masked_placeholder()
        return sanitize_text(self.item.value_preview, limit=2000) or "(empty)"

    def _full_display_value(self) -> str:
        if self._masked:
            return self._masked_placeholder()
        return sanitize_text(self.full_value, limit=20000) or "(empty)"

    def _refresh(self) -> None:
        self.value_label.setText(self._preview_value())
        # Never put the raw value in a tooltip: tooltips can be captured by
        # screen recorders just like visible text.
        self.value_label.setToolTip(
            "Sensitive value hidden while Mask values is enabled."
            if self._masked
            else "Use the copy button or View full value to inspect this field."
        )
        self.copy_value_button.setEnabled(bool(self.full_value) and not self._masked)
        detail = self._detail_values.get("Detected value")
        if detail is not None:
            detail.setText(self._full_display_value())
        self.view_button.setVisible(
            not self._masked
            and len(self.full_value) > max(80, len(self.item.value_preview))
        )

    def displayed_value(self) -> str:
        return self._full_display_value()

    def set_masked(self, masked: bool) -> None:
        self._masked = bool(masked)
        self._refresh()

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self.details.setVisible(self._expanded)
        self.toggle_button.setToolTip(
            "Hide finding details" if self._expanded else "Show finding details"
        )
        self.toggle_button.setAccessibleName(
            f"{'Hide' if self._expanded else 'Show'} details for {self.item.tag_name}"
        )
        set_themed_icon(
            self.toggle_button,
            "chevron-down" if self._expanded else "chevron-right",
            "muted",
            14,
        )

    def _toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self.index)
        super().mousePressEvent(event)

    def set_selected(self, selected: bool) -> None:
        set_property(self, "selected", bool(selected))

    def _copy_value(self) -> None:
        if self._masked:
            return
        QGuiApplication.clipboard().setText(self.full_value)

    def _show_full(self) -> None:
        if self._masked:
            return
        prop = Property(
            label=self.item.tag_name,
            value=self.full_value,
            category=self.item.category,
            risk=self.item.risk_level.value,
            sensitive=True,
            raw_name=self.item.tag_name,
            group=self.item.group or "",
        )
        MetadataValueDialog(prop, self).exec()


class SensitiveFindingsCard(Card):
    """Compact summary plus expandable sensitive finding rows."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._navigate_cleaner = None
        self._rows: List[RiskAssessmentItem] = []
        self.finding_rows: List[FindingRow] = []
        self._selected_index = -1
        self._masked = False
        self.body.setSpacing(9)

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(label("SENSITIVE DATA ANALYSIS", "eyebrow"))
        self.count_badge = Badge("0 detected", "NEUTRAL")
        header.addWidget(self.count_badge)
        header.addStretch(1)
        self.body.addLayout(header)

        self.summary_label = label("No scan loaded.", "muted", wrap=True)
        self.body.addWidget(self.summary_label)
        self.counts_label = label("", "faint", wrap=True)
        self.body.addWidget(self.counts_label)

        self.counters_row = QHBoxLayout()
        self.counters_row.setSpacing(6)
        self.counter_labels: Dict[str, QLabel] = {}
        for level in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
            pill = QLabel(f"{level.title()} 0")
            pill.setObjectName("severityCounter")
            pill.setProperty("level", level)
            self.counter_labels[level] = pill
            self.counters_row.addWidget(pill)
        self.counters_row.addStretch(1)
        self.body.addLayout(self.counters_row)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.cleaner_button = themed_button(
            "Open in Cleaner", "clean", role="onPrimary", size=15, variant="primary"
        )
        self.cleaner_button.clicked.connect(self._open_cleaner)
        self.cleaner_button.setVisible(False)
        actions.addWidget(self.cleaner_button)
        self.copy_selected_button = themed_button(
            "Copy selected", "copy", role="text", size=14, variant="ghost"
        )
        self.copy_selected_button.setToolTip(
            "Copy the value of the selected sensitive finding"
        )
        self.copy_selected_button.clicked.connect(self._copy_selected)
        self.copy_selected_button.setEnabled(False)
        actions.addWidget(self.copy_selected_button)
        self.copy_button = themed_button(
            "Copy findings", "copy", role="text", size=14, variant="ghost"
        )
        self.copy_button.clicked.connect(self._copy)
        self.copy_button.setEnabled(False)
        actions.addWidget(self.copy_button)
        actions.addStretch(1)
        self.body.addLayout(actions)

        self.findings_scroll = QScrollArea()
        self.findings_scroll.setObjectName("findingsScroll")
        self.findings_scroll.setWidgetResizable(True)
        self.findings_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.findings_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.findings_scroll.setMinimumHeight(120)
        self.findings_scroll.setMaximumHeight(420)
        self.findings_container = QWidget()
        self.findings_layout = QVBoxLayout(self.findings_container)
        self.findings_layout.setContentsMargins(0, 0, 0, 0)
        self.findings_layout.setSpacing(0)
        self.findings_layout.addStretch(1)
        self.findings_scroll.setWidget(self.findings_container)
        self.findings_scroll.setVisible(False)
        self.body.addWidget(self.findings_scroll)

        # M14: the list is collapsed inside a bounded inner scroll by default;
        # "Show all" expands it inline so the user is never fighting two
        # scrollbars.  The alternative is a single page scroll.
        self.show_all_button = themed_button(
            "Show all findings", "chevron-down", role="text", size=14, variant="ghost"
        )
        self.show_all_button.setAccessibleName("Show all sensitive findings")
        self.show_all_button.setVisible(False)
        self.show_all_button.clicked.connect(self._toggle_show_all)
        self._show_all = False
        self.body.addWidget(self.show_all_button, 0, Qt.AlignmentFlag.AlignLeft)

        self.note = label(
            "Risk classification is a documented heuristic indicator. It helps prioritize review; it is not a probability or a scientifically validated security measurement.",
            "faint",
            wrap=True,
        )
        self.body.addWidget(self.note)

    # ------------------------------------------------------------------
    def _set_counter(self, level: str, count: int) -> None:
        pill = self.counter_labels.get(level)
        if pill is not None:
            pill.setText(f"{level.title()} {count}")

    def _clear_findings(self) -> None:
        while self.findings_layout.count():
            item = self.findings_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.finding_rows.clear()
        self._selected_index = -1
        self._show_all = False
        if hasattr(self, "show_all_button"):
            self.show_all_button.setVisible(False)

    def _select_row(self, index: int) -> None:
        self._selected_index = index
        for row in self.finding_rows:
            row.set_selected(row.index == index)
        self.copy_selected_button.setEnabled(
            0 <= index < len(self.finding_rows)
        )

    def _on_row_selected(self, index: int) -> None:
        self._select_row(index)

    def set_report(self, scan: Optional[ScanResult]) -> None:
        self._rows = []
        self._clear_findings()
        if scan is None or scan.privacy_report is None:
            self.summary_label.setText("No scan loaded.")
            self.counts_label.setText("")
            self.count_badge.set_badge("0 detected", "NEUTRAL")
            for level in self.counter_labels:
                self._set_counter(level, 0)
            self.findings_scroll.setVisible(False)
            self.copy_selected_button.setEnabled(False)
            self.copy_button.setEnabled(False)
            return

        report = scan.privacy_report
        # This card is specifically the sensitive-data analysis. Informational
        # technical fields belong in the metadata browser below, not here.
        self._rows = sorted(
            [item for item in report.items if item.is_sensitive],
            key=lambda i: (SEVERITY_ORDER.get(i.risk_level.value, 9), i.tag_name.casefold()),
        )
        embedded = scan.total_embedded_tags
        assessed = len(report.items)
        sensitive = len(self._rows)
        not_sensitive = max(0, assessed - sensitive)

        level = self._rows[0].risk_level.value if self._rows else "NEUTRAL"
        self.count_badge.set_badge(f"{sensitive} detected", level)
        self.summary_label.setText(
            f"{sensitive} sensitive finding(s) detected in {assessed} assessed field(s). "
            "Review Critical and High findings before sharing the image."
        )
        self.counts_label.setText(
            f"{embedded} embedded tags returned · {assessed} assessed for privacy · "
            f"{not_sensitive} assessed field(s) not sensitive. Derived and empty values "
            "are excluded from assessment."
        )
        for level_name in self.counter_labels:
            self._set_counter(
                level_name,
                sum(1 for item in self._rows if item.risk_level.value == level_name),
            )

        if not self._rows:
            self.summary_label.setText(
                f"No sensitive metadata was detected by the backend analysis across "
                f"{assessed} assessed field(s). Low and informational fields remain "
                "visible in the metadata browser."
            )
            self.findings_scroll.setVisible(False)
            self.copy_selected_button.setEnabled(False)
            self.copy_button.setEnabled(False)
            return

        full_values = {
            tag.key: (tag.display_value or "")
            for tag in scan.image_metadata.values()
        }
        for index, item in enumerate(self._rows):
            row = FindingRow(
                index,
                item,
                full_value=full_values.get(item.tag_key, item.value_preview),
            )
            row.selected.connect(self._on_row_selected)
            row.set_masked(self._masked)
            self.findings_layout.addWidget(row)
            self.finding_rows.append(row)
        self.findings_layout.addStretch(1)
        self.findings_scroll.setVisible(True)
        self._apply_findings_height()
        self.copy_button.setEnabled(True)
        self._select_row(0)

    def _apply_findings_height(self) -> None:
        """Bounded scroll when collapsed, full inline height when expanded."""
        content_height = max(120, len(self._rows) * 66)
        if self._show_all:
            self.findings_scroll.setMinimumHeight(content_height)
            self.findings_scroll.setMaximumHeight(content_height + 8)
            self.findings_scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
        else:
            self.findings_scroll.setMinimumHeight(min(420, content_height))
            self.findings_scroll.setMaximumHeight(420)
            self.findings_scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded
            )
        # Only offer the expander when the list actually overflows the bound.
        self.show_all_button.setVisible(len(self._rows) * 66 > 420)
        self.show_all_button.setText(
            "Show fewer findings" if self._show_all else "Show all findings"
        )

    def _toggle_show_all(self) -> None:
        self._show_all = not self._show_all
        self._apply_findings_height()

    def set_navigate_cleaner(self, callback) -> None:
        self._navigate_cleaner = callback
        self.cleaner_button.setVisible(callback is not None)

    def set_masked(self, masked: bool) -> None:
        self._masked = bool(masked)
        for row in self.finding_rows:
            row.set_masked(self._masked)

    def _open_cleaner(self) -> None:
        if self._navigate_cleaner is not None:
            self._navigate_cleaner()

    def _copy_selected(self) -> None:
        if not (0 <= self._selected_index < len(self.finding_rows)):
            return
        QGuiApplication.clipboard().setText(
            self.finding_rows[self._selected_index].displayed_value()
        )

    def _copy(self) -> None:
        if not self._rows:
            return
        lines = ["Sensitive Data Findings"]
        for row in self.finding_rows:
            item = row.item
            lines.append(
                f"- [{item.risk_level.value}] {item.tag_name} "
                f"({category_label(item.category)}): {row.displayed_value()}"
            )
            lines.append(f"  Why: {item.explanation}")
            lines.append(f"  Action: {item.recommendation}")
        QGuiApplication.clipboard().setText("\n".join(lines))


_MASKED_VALUE_TEXT = "•••••• hidden while Mask values is enabled"


class GPSCard(Card):
    def __init__(
        self,
        settings=None,
        parent: QWidget | None = None,
        *,
        confirmer=ask_confirm,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.confirmer = confirmer
        self._geo_runner: Optional[TaskRunner] = None
        self._geo_token = 0
        self.body.setSpacing(9)
        self._details_open = False
        self.has_data = False
        self._masked = False
        self._compact_values: Dict[str, str] = {}
        self._row_values: Dict[str, str] = {}

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(label("LOCATION & GPS", "eyebrow"))
        self.count_badge = Badge("GPS detected", "CRITICAL")
        self.count_badge.setVisible(False)
        header.addWidget(self.count_badge)
        header.addStretch(1)
        self.details_toggle = themed_button(
            "View GPS Details", "chevron-right", role="text", size=14, variant="ghost"
        )
        self.details_toggle.clicked.connect(self._toggle_details)
        self.details_toggle.setVisible(False)
        header.addWidget(self.details_toggle)
        self.body.addLayout(header)

        self.status = label("No GPS data detected in this image.", "muted", wrap=True)
        self.body.addWidget(self.status)

        self.warning = label("", "warning", wrap=True)
        self.warning.setVisible(False)
        self.body.addWidget(self.warning)

        self.summary_container = QWidget()
        summary_layout = QGridLayout(self.summary_container)
        summary_layout.setContentsMargins(0, 2, 0, 0)
        summary_layout.setHorizontalSpacing(18)
        summary_layout.setVerticalSpacing(4)
        self._compact_layout = summary_layout
        summary_layout.setColumnStretch(1, 1)
        self.compact_rows: Dict[str, QLabel] = {}
        self.summary_container.setVisible(False)
        self.body.addWidget(self.summary_container)

        self.details_container = QWidget()
        details_layout = QVBoxLayout(self.details_container)
        details_layout.setContentsMargins(0, 2, 0, 0)
        details_layout.setSpacing(7)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnStretch(1, 1)
        details_layout.addLayout(self.grid)
        self._rows: Dict[str, QLabel] = {}
        self._gps = None

        self.geo_status = label("", "faint", wrap=True)
        self.geo_status.setVisible(False)
        details_layout.addWidget(self.geo_status)
        self.location_label = label("", "muted", wrap=True)
        self.location_label.setVisible(False)
        details_layout.addWidget(self.location_label)
        self.precision_label = label("", "faint", wrap=True)
        self.precision_label.setVisible(False)
        details_layout.addWidget(self.precision_label)
        self._geo_values: Dict[str, tuple[str, bool]] = {
            "status": ("", False),
            "location": ("", False),
            "precision": ("", False),
        }

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.copy_coords_button = themed_button(
            "Copy coordinates", "copy", role="text", size=14, variant="ghost"
        )
        self.copy_coords_button.clicked.connect(self._copy_coords)
        self.copy_coords_button.setEnabled(False)
        actions.addWidget(self.copy_coords_button)
        self.open_map_button = themed_button(
            "Open in map", "open", role="text", size=14, variant="ghost"
        )
        self.open_map_button.clicked.connect(self._open_map)
        self.open_map_button.setEnabled(False)
        actions.addWidget(self.open_map_button)
        self.lookup_button = themed_button(
            "Look up location", "search", role="text", size=14, variant="ghost"
        )
        self.lookup_button.setToolTip(
            "Send only the coordinates to OpenStreetMap Nominatim after an explicit confirmation"
        )
        self.lookup_button.clicked.connect(self._lookup_location)
        self.lookup_button.setEnabled(False)
        actions.addWidget(self.lookup_button)
        actions.addStretch(1)
        details_layout.addLayout(actions)
        self.details_container.setVisible(False)
        self.body.addWidget(self.details_container)

    # ------------------------------------------------------------------
    def _set_compact_row(self, row: int, key: str, value: str) -> None:
        self._compact_values[key] = value
        display = _MASKED_VALUE_TEXT if self._masked else value
        if key not in self.compact_rows:
            key_label = label(key, "muted")
            value_label = shrinkable_label(display, "mono")
            value_label.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            value_label.setMinimumWidth(0)
            value_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            self._compact_layout.addWidget(key_label, row, 0)
            self._compact_layout.addWidget(value_label, row, 1)
            self.compact_rows[key] = value_label
        else:
            self.compact_rows[key].setText(display)

    def _clear_compact(self) -> None:
        while self._compact_layout.count():
            item = self._compact_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.compact_rows.clear()
        self._compact_values.clear()
        self.summary_container.setVisible(False)

    def _set_details_open(self, open_state: bool) -> None:
        self._details_open = bool(open_state)
        self.details_container.setVisible(self._details_open)
        set_themed_icon(
            self.details_toggle,
            "chevron-down" if self._details_open else "chevron-right",
            "muted",
            14,
        )
        self.details_toggle.setText(
            "Hide GPS Details" if self._details_open else "View GPS Details"
        )

    def _toggle_details(self) -> None:
        self._set_details_open(not self._details_open)

    def _set_row(self, row: int, key: str, value: str) -> None:
        self._row_values[key] = value
        display = _MASKED_VALUE_TEXT if self._masked else value
        if key not in self._rows:
            k = label(key, "muted")
            v = shrinkable_label(display, "mono")
            v.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            v.setMinimumWidth(0)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.grid.addWidget(k, row, 0)
            self.grid.addWidget(v, row, 1)
            self._rows[key] = v
        else:
            self._rows[key].setText(display)

    def clear_rows(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._rows.clear()
        self._row_values.clear()

    def _apply_geo_values(self) -> None:
        for key, widget in (
            ("status", self.geo_status),
            ("location", self.location_label),
            ("precision", self.precision_label),
        ):
            text, visible = self._geo_values.get(key, ("", False))
            if self._masked and visible and text:
                widget.setText(_MASKED_VALUE_TEXT)
            else:
                widget.setText(text)
            widget.setVisible(visible)

    def _set_geo_value(self, key: str, text: str, visible: bool = True) -> None:
        self._geo_values[key] = (text, bool(visible))
        self._apply_geo_values()

    def _refresh_masked_values(self) -> None:
        for key, widget in self.compact_rows.items():
            widget.setText(
                _MASKED_VALUE_TEXT
                if self._masked
                else self._compact_values.get(key, "")
            )
        for key, widget in self._rows.items():
            widget.setText(
                _MASKED_VALUE_TEXT
                if self._masked
                else self._row_values.get(key, "")
            )

    def _refresh_action_buttons(self) -> None:
        if self._masked:
            self.copy_coords_button.setEnabled(False)
            self.open_map_button.setEnabled(False)
            self.lookup_button.setEnabled(False)
            self.lookup_button.setToolTip(
                "Coordinates are masked. Disable Mask values to look up a location."
            )
            return
        self.copy_coords_button.setEnabled(self._gps is not None)
        self.open_map_button.setEnabled(
            bool(self._gps is not None and self._gps.google_maps_url)
        )
        self.refresh_geocoding_availability()

    def set_masked(self, masked: bool) -> None:
        self._masked = bool(masked)
        self._refresh_masked_values()
        self._apply_geo_values()
        self._refresh_action_buttons()

    def refresh_geocoding_availability(self) -> None:
        if self._masked:
            self.lookup_button.setEnabled(False)
            self.lookup_button.setToolTip(
                "Coordinates are masked. Disable Mask values to look up a location."
            )
            return
        enabled = bool(self.settings is not None and self.settings.geocoding_enabled())
        self.lookup_button.setEnabled(bool(self._gps) and enabled and self._geo_runner is None)
        if self._gps and not enabled:
            self.lookup_button.setToolTip(
                "Reverse geocoding is disabled. Enable it in Settings > Privacy & Location Lookup."
            )
        elif self._gps:
            self.lookup_button.setToolTip(
                "Send only the coordinates to OpenStreetMap Nominatim after an explicit confirmation"
            )

    def _clear_geocode_result(self) -> None:
        self._geo_values = {
            "status": ("", False),
            "location": ("", False),
            "precision": ("", False),
        }
        self._apply_geo_values()

    def _lookup_location(self) -> None:
        if self._masked or not self._gps or self._geo_runner is not None:
            return
        if self.settings is None or not self.settings.geocoding_enabled():
            self._set_geo_value(
                "status",
                "Reverse geocoding is disabled. Enable it in Settings > Privacy & Location Lookup first.",
                True,
            )
            return
        confirmed = self.confirmer(
            self,
            "Send coordinates to an external service?",
            "MetaClean will send the latitude and longitude below to OpenStreetMap Nominatim "
            "to look up a place name. The image, filename and metadata are not sent.",
            details=(
                f"Coordinates: {self._gps.latitude:.6f}, {self._gps.longitude:.6f}\n"
                "Provider: OpenStreetMap Nominatim (openstreetmap.org)\n"
                "This is the only network request MetaClean makes, and only after this confirmation.\n"
                "The provider may log the request according to its own privacy policy."
            ),
            confirm_text="Send coordinates",
            cancel_text="Cancel",
            danger=False,
        )
        if not confirmed:
            return
        self.lookup_button.setEnabled(False)
        self._clear_geocode_result()
        self._set_geo_value("status", "Looking up location…", True)
        lat, lon = self._gps.latitude, self._gps.longitude
        token = self._geo_token

        def work(_progress, _file_progress):
            return reverse_geocode(lat, lon)

        self._geo_runner = TaskRunner(work, self)
        self._geo_runner.finished.connect(lambda result: self._on_geocoded(result, token))
        self._geo_runner.failed.connect(lambda message: self._on_geocode_failed(message, token))
        self._geo_runner.start()

    def _on_geocoded(self, result, token: int) -> None:
        if token != self._geo_token:
            self._geo_runner = None
            self.refresh_geocoding_availability()
            return
        self._geo_runner = None
        self._refresh_action_buttons()
        if not isinstance(result, GeocodeResult):
            self._on_geocode_failed("The location service returned an unexpected result.", token)
            return
        parts = [part for part in (result.city, result.region, result.country) if part]
        summary = ", ".join(parts) if parts else result.display_name
        self._set_geo_value(
            "status", "Location resolved by OpenStreetMap Nominatim.", True
        )
        self._set_geo_value(
            "location",
            f"Readable location: {summary or result.display_name}",
            True,
        )
        detail = result.precision
        if result.display_name and result.display_name != summary:
            detail += f" · Provider label: {result.display_name}"
        self._set_geo_value(
            "precision",
            f"{detail}. {result.precision_detail}",
            True,
        )
        # Make the resolved location visible without another click.
        self._set_details_open(True)

    def _on_geocode_failed(self, message: str, token: Optional[int] = None) -> None:
        if token is not None and token != self._geo_token:
            self._geo_runner = None
            self.refresh_geocoding_availability()
            return
        self._geo_runner = None
        self.refresh_geocoding_availability()
        self._set_geo_value(
            "status", f"Location lookup failed: {message}", True
        )

    def set_scan(self, scan: Optional[ScanResult]) -> None:
        self._geo_token += 1
        self.clear_rows()
        self._clear_compact()
        self._gps = None
        self.has_data = False
        self._clear_geocode_result()
        self.copy_coords_button.setEnabled(False)
        self.open_map_button.setEnabled(False)
        self.lookup_button.setEnabled(False)
        self.warning.setVisible(False)
        self.count_badge.setVisible(False)
        self.details_toggle.setVisible(False)
        self._set_details_open(False)
        if scan is None:
            self.status.setText("No scan loaded.")
            return
        gps = scan.gps_coordinates
        # Collect GPS-like tags for display even when coordinates cannot be decoded.
        gps_tags = [t for t in scan.image_metadata.values() if t.category == "gps" or t.group == "GPS" or "gps" in t.name.casefold()]
        if not gps_tags and gps is None:
            self.status.setText("No GPS data detected in this image.")
            return
        self.has_data = True

        if gps is not None:
            self._gps = gps
            self.status.setText(
                "GPS metadata detected. Precise location is Critical privacy-sensitive data."
            )
            self.warning.setText(
                "Precise coordinates can reveal private locations such as homes, workplaces, schools, or routines. Remove GPS metadata before sharing if location privacy matters."
            )
            self.warning.setVisible(True)
            self.count_badge.set_badge("GPS detected", "CRITICAL")
            self.count_badge.setVisible(True)
            # L12: one unambiguous default. Decimal degrees with hemisphere
            # (e.g. "37.775  N, 122.416  W"); raw DMS values live in details.
            default_coords = gps.formatted or (
                f"{abs(gps.latitude):.6f}° {'N' if gps.latitude >= 0 else 'S'}, "
                f"{abs(gps.longitude):.6f}° {'E' if gps.longitude >= 0 else 'W'}"
            )
            self._clear_compact()
            self._set_compact_row(0, "Coordinates", default_coords)
            compact_row = 1
            if gps.altitude or getattr(gps, "altitude_raw", ""):
                self._set_compact_row(
                    compact_row, "Altitude", str(gps.altitude or gps.altitude_raw)
                )
            self.summary_container.setVisible(True)
            self.details_toggle.setVisible(True)

            row = 0
            self._set_row(row, "Latitude (decimal)", f"{gps.latitude:.6f}"); row += 1
            self._set_row(row, "Longitude (decimal)", f"{gps.longitude:.6f}"); row += 1
            self._set_row(row, "Formatted coordinates", gps.formatted or "—"); row += 1
            if getattr(gps, "latitude_raw", ""):
                self._set_row(row, "GPS Latitude (raw)", gps.latitude_raw); row += 1
            if getattr(gps, "longitude_raw", ""):
                self._set_row(row, "GPS Longitude (raw)", gps.longitude_raw); row += 1
            if gps.altitude or getattr(gps, "altitude_raw", ""):
                self._set_row(row, "GPS Altitude", gps.altitude or gps.altitude_raw); row += 1
            if getattr(gps, "timestamp", ""):
                self._set_row(row, "GPS Timestamp", gps.timestamp); row += 1
            if getattr(gps, "datestamp", ""):
                self._set_row(row, "GPS Date Stamp", gps.datestamp); row += 1
            if getattr(gps, "direction", ""):
                self._set_row(row, "GPS Direction", gps.direction); row += 1
            if getattr(gps, "speed", ""):
                self._set_row(row, "GPS Speed", gps.speed); row += 1
            if getattr(gps, "processing_method", ""):
                self._set_row(row, "GPS Processing Method", gps.processing_method); row += 1
            if getattr(gps, "area_information", ""):
                self._set_row(row, "GPS Area Information", gps.area_information); row += 1
            self._refresh_action_buttons()
        else:
            self.status.setText(
                "GPS-related tags were detected, but no readable latitude/longitude pair could be decoded. Expand the details to inspect the raw values."
            )
            self.count_badge.set_badge("GPS tags", "CRITICAL")
            self.count_badge.setVisible(True)
            self.details_toggle.setVisible(True)
            row = 0
            for tag in sorted(gps_tags, key=lambda t: t.name.casefold())[:20]:
                self._set_row(row, tag.name, sanitize_text(tag.display_value, limit=2000) or "(empty)")
                row += 1

    def _copy_coords(self) -> None:
        if self._masked or not self._gps:
            return
        text = f"{self._gps.latitude:.6f}, {self._gps.longitude:.6f}"
        QGuiApplication.clipboard().setText(text)

    def _open_map(self) -> None:
        if self._masked or not self._gps or not self._gps.google_maps_url:
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl(self._gps.google_maps_url))


class TagDetail(Card):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, tone="alt")
        self.body.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(8)
        self.name_label = label("Select a tag", "sectionTitle")
        header.addWidget(self.name_label, 1)
        self.copy_button = themed_button("Copy value", "reports", role="text", size=14, variant="ghost")
        self.copy_button.clicked.connect(self._copy_value)
        self.copy_button.setEnabled(False)
        header.addWidget(self.copy_button)
        self.risk_badge = Badge("", "NEUTRAL")
        self.risk_badge.setVisible(False)
        header.addWidget(self.risk_badge)
        self.body.addLayout(header)
        self.meta_label = label("Choose a row to inspect its provenance.", "faint")
        self.body.addWidget(self.meta_label)

        self.value_label = QLabel("Value")
        self.value_label.setObjectName("statLabel")
        self.value_label.setVisible(False)
        self.body.addWidget(self.value_label)
        self.value_edit = QPlainTextEdit()
        self.value_edit.setReadOnly(True)
        self.value_edit.setMaximumHeight(86)
        self.value_edit.setVisible(False)
        self.body.addWidget(self.value_edit)

        self.explanation_label = label("", "muted", wrap=True)
        self.explanation_label.setVisible(False)
        self.body.addWidget(self.explanation_label)
        self.recommendation_label = label("", "faint", wrap=True)
        self.recommendation_label.setVisible(False)
        self.body.addWidget(self.recommendation_label)
        self._current_value = ""

    def set_row(self, row: Optional[TagRow], masked: bool = False) -> None:
        if row is None:
            self.name_label.setText("Select a tag")
            self.meta_label.setText("Choose a row to inspect its provenance.")
            self.risk_badge.setVisible(False)
            self.value_label.setVisible(False)
            self.value_edit.setVisible(False)
            self.explanation_label.setVisible(False)
            self.recommendation_label.setVisible(False)
            self.copy_button.setEnabled(False)
            self._current_value = ""
            return
        tag = row.tag
        self.name_label.setText(tag.name)
        self.meta_label.setText(
            f"{tag.group} · {category_label(tag.category)} · {tag.value_type} · {tag.extraction_status}"
        )
        if row.risk == "—":
            self.risk_badge.setVisible(False)
        else:
            self.risk_badge.set_badge(risk_label(row.risk), row.risk)
            self.risk_badge.setVisible(True)
        self.value_label.setVisible(True)
        self._current_value = row.value or ""
        if row.sensitive and masked:
            self.value_edit.setPlainText("Sensitive value hidden (screen-sharing mask is on).")
            self.copy_button.setEnabled(False)
        else:
            self.value_edit.setPlainText(sanitize_text(row.value, limit=20000) or "(empty)")
            self.copy_button.setEnabled(bool(row.value))
        self.value_edit.setVisible(True)
        item = row.item
        if item is not None and item.explanation:
            self.explanation_label.setText(item.explanation)
            self.explanation_label.setVisible(True)
        else:
            self.explanation_label.setVisible(False)
        if item is not None and item.recommendation:
            self.recommendation_label.setText(f"Recommended action: {item.recommendation}")
            self.recommendation_label.setVisible(True)
        else:
            self.recommendation_label.setVisible(False)

    def _copy_value(self) -> None:
        if self._current_value:
            QGuiApplication.clipboard().setText(self._current_value)


CATEGORY_SHORT = {
    "gps": "Precise location & area data",
    "date": "Capture & modification times",
    "device": "Camera, lens & serials",
    "author": "Names, creator & contact",
    "copyright": "Rights & licensing",
    "comments": "Descriptions & free text",
    "exif": "EXIF metadata block",
    "iptc": "IPTC metadata block",
    "xmp": "XMP metadata block",
    "software": "Editing & software",
    "identifiers": "Document identifiers",
    "thumbnail": "Embedded previews",
    "makernotes": "Manufacturer MakerNotes",
    "informational": "File, format & technical fields",
}

CATEGORY_ICONS = {
    "gps": "shield",
    "date": "clock",
    "device": "image",
    "author": "about",
    "copyright": "lock",
    "comments": "reports",
    "exif": "file",
    "iptc": "file",
    "xmp": "file",
    "software": "settings",
    "identifiers": "lock",
    "thumbnail": "image",
    "makernotes": "scan",
}


class CategoryRailItem(QFrame):
    clicked = Signal(str)

    def __init__(
        self,
        key: str,
        title: str,
        description: str,
        count: int,
        icon_name: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.key = key
        self._icon_name = icon_name
        self._active = False
        self.setProperty("categoryItem", True)
        self.setProperty("active", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 7, 8, 7)
        layout.setSpacing(9)

        self.icon = themed_icon_label(icon_name, 18, "muted")
        self.icon.setFixedSize(20, 20)
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        text.addWidget(label(title, "categoryTitle"))
        if description:
            desc = label(description, "categoryDesc", wrap=True)
            text.addWidget(desc)
        layout.addLayout(text, 1)

        self.count_label = label(str(count), "categoryCount")
        layout.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignTop)

    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        self.setProperty("active", self._active)
        role = "primary" if self._active else "muted"
        set_themed_icon(self.icon, self._icon_name, role, 18)
        repolish(self)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(event)


class CategoryRail(QWidget):
    category_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(3)
        self._items: Dict[str, CategoryRailItem] = {}
        self._current = "all"

    def clear(self) -> None:
        clear_layout(self._layout)
        self._items.clear()

    def populate(
        self,
        scan: ScanResult,
        counts: Dict[str, int] | None = None,
    ) -> None:
        self.clear()
        if counts is not None:
            # Category counts describe the same sections the browser renders,
            # so the sidebar total equals the sum of its categories.
            self._add(
                "all",
                "All categories",
                "Every field in the metadata browser",
                sum(counts.values()),
                "filter",
            )
            order = [key for key in scan.categories if counts.get(key)]
            order += sorted(key for key in counts if key not in order)
            for key in order:
                self._add(
                    key,
                    category_label(key),
                    CATEGORY_SHORT.get(key, ""),
                    counts[key],
                    CATEGORY_ICONS.get(key, "file"),
                )
        else:
            self._add(
                "all",
                "All categories",
                "Every embedded metadata tag",
                scan.total_embedded_tags,
                "filter",
            )
            for key, summary in scan.categories.items():
                if not summary.detected:
                    continue
                self._add(
                    key,
                    category_label(key),
                    CATEGORY_SHORT.get(key, ""),
                    len(summary.tags),
                    CATEGORY_ICONS.get(key, "file"),
                )
        self._layout.addStretch(1)
        self.select("all")
        self.category_changed.emit("all")

    def _add(
        self,
        key: str,
        title: str,
        description: str,
        count: int,
        icon_name: str,
    ) -> None:
        item = CategoryRailItem(key, title, description, count, icon_name)
        item.clicked.connect(self._on_clicked)
        self._items[key] = item
        self._layout.addWidget(item)

    def _on_clicked(self, key: str) -> None:
        self.select(key)
        self.category_changed.emit(key)

    def select(self, key: str) -> None:
        self._current = key if key in self._items else "all"
        for item_key, item in self._items.items():
            item.set_active(item_key == self._current)


class MetadataValueDialog(QDialog):
    """Read-only plain-text view of one full metadata value."""

    def __init__(self, prop: Property, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Metadata value")
        self.setModal(True)
        self.resize(680, 400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        layout.addWidget(label(prop.label, "sectionTitle"))
        provenance = " · ".join(
            part for part in (prop.raw_name, prop.group, category_label(prop.category)) if part
        )
        layout.addWidget(label(provenance, "faint", wrap=True))

        self.value_edit = QPlainTextEdit()
        self.value_edit.setReadOnly(True)
        self.value_edit.setPlainText(prop.value)
        self.value_edit.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.value_edit.setMinimumHeight(220)
        layout.addWidget(self.value_edit, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.copy_button = themed_button(
            "Copy value", "copy", role="text", size=15, variant="ghost"
        )
        self.copy_button.clicked.connect(self._copy)
        actions.addWidget(self.copy_button)
        actions.addStretch(1)
        close_button = themed_button(
            "Close", "close", role="text", size=15, variant="ghost"
        )
        close_button.clicked.connect(self.accept)
        actions.addWidget(close_button)
        layout.addLayout(actions)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.value_edit.toPlainText())
        self.copy_button.setText("Copied")


class PropertyRowWidget(QWidget):
    """One aligned label/value metadata row with copy and optional full view."""

    def __init__(
        self,
        prop: Property,
        *,
        label_width: int = 190,
        preview_chars: int = 90,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.prop = prop
        self._label_width = label_width
        self._preview_chars = preview_chars
        self._masked = False
        self._matched = True
        flat = " ".join(prop.value.split())
        self._long = (
            len(flat) > preview_chars
            or "\n" in prop.value
            or "\r" in prop.value
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(10)

        self.label_label = label(prop.label, "muted", wrap=True)
        self.label_label.setFixedWidth(label_width)
        self.label_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        self.label_label.setToolTip(self._provenance())
        layout.addWidget(self.label_label, 0, Qt.AlignmentFlag.AlignTop)

        self.value_label = shrinkable_label("", "mono")
        self.value_label.setWordWrap(True)
        # ``Ignored`` lets a long unbreakable value (a temp path, a data URI)
        # shrink and wrap instead of pinning the card's minimum width, which
        # would force the scanner page wider than the window on Windows.
        self.value_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.value_label.setMinimumWidth(0)
        self.value_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.value_label.setAccessibleName(f"{prop.label} value")
        layout.addWidget(self.value_label, 1, Qt.AlignmentFlag.AlignTop)

        self.badge = None
        if prop.sensitive:
            level = prop.risk if prop.risk in SEVERITY_ORDER else "HIGH"
            text = prop.risk.title() if prop.risk in SEVERITY_ORDER else "Sensitive"
            self.badge = Badge(text, level)
            self.badge.setToolTip(
                "This field is classified as privacy-sensitive by the backend analysis."
            )
            layout.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)

        self.view_button = themed_button(
            "View", "eye", role="text", size=13, variant="ghost",
            tooltip="Show the complete value",
        )
        self.view_button.clicked.connect(self._show_full)
        self.view_button.setVisible(False)
        layout.addWidget(self.view_button, 0, Qt.AlignmentFlag.AlignTop)

        self.copy_button = QPushButton()
        self.copy_button.setObjectName("iconButton")
        self.copy_button.setFixedSize(26, 26)
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.setToolTip("Copy this value")
        self.copy_button.setAccessibleName(f"Copy {prop.label} value")
        set_themed_icon(self.copy_button, "copy", "text", 14)
        self.copy_button.clicked.connect(self.copy_value)
        layout.addWidget(self.copy_button, 0, Qt.AlignmentFlag.AlignTop)

        self._refresh()

    # ------------------------------------------------------------------
    def _provenance(self) -> str:
        parts = [f"Tag: {self.prop.raw_name or self.prop.label}"]
        if self.prop.group:
            parts.append(f"Group: {self.prop.group}")
        parts.append(f"Category: {category_label(self.prop.category)}")
        if self.prop.value_type:
            parts.append(f"Type: {self.prop.value_type}")
        if self.prop.sensitive:
            parts.append(f"Risk: {self.prop.risk.title()}")
        return "\n".join(parts)

    def _preview(self) -> str:
        flat = " ".join(self.prop.value.split())
        if len(flat) <= self._preview_chars:
            return flat
        return flat[: max(0, self._preview_chars - 1)].rstrip() + "…"

    def _refresh(self) -> None:
        masked = self._masked and self.prop.sensitive
        if masked:
            self.value_label.setText("•••••• hidden while Mask values is enabled")
            self.value_label.setToolTip("Disable Mask values to reveal this sensitive value.")
            self.copy_button.setEnabled(False)
            self.view_button.setVisible(False)
            return
        self.value_label.setText(self._preview())
        self.value_label.setToolTip(
            "Long value — use View to read it or the copy button to copy it."
            if self._long
            else ""
        )
        self.copy_button.setEnabled(bool(self.prop.value))
        self.view_button.setVisible(self._long)

    # ------------------------------------------------------------------
    def set_masked(self, masked: bool) -> None:
        self._masked = bool(masked)
        self._refresh()

    def set_matched(self, matched: bool) -> None:
        self._matched = bool(matched)

    def is_matched(self) -> bool:
        return self._matched

    def displayed_value(self) -> str:
        if self._masked and self.prop.sensitive:
            return "•••••• hidden while Mask values is enabled"
        return self.prop.value

    def copy_value(self) -> None:
        if self._masked and self.prop.sensitive:
            return
        QGuiApplication.clipboard().setText(self.prop.value)

    def _show_full(self) -> None:
        if self._masked and self.prop.sensitive:
            return
        dialog = MetadataValueDialog(self.prop, self)
        dialog.exec()


class PropertySectionCard(Card):
    """Collapsible card containing aligned metadata property rows."""

    def __init__(
        self,
        section: Section,
        *,
        label_width: int = 190,
        preview_chars: int = 90,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, tone="alt")
        self.body.setContentsMargins(16, 12, 16, 12)
        self.body.setSpacing(8)
        self.section = section
        self._label_width = label_width
        self._preview_chars = preview_chars
        self._masked = False
        self._expanded = bool(section.expanded)
        self._last_predicate = lambda _prop: True
        self._rows: List[PropertyRowWidget] = []

        header = QHBoxLayout()
        header.setSpacing(8)
        self.toggle_button = QPushButton()
        self.toggle_button.setObjectName("iconButton")
        self.toggle_button.setFixedSize(24, 24)
        self.toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_button.clicked.connect(self._toggle)
        header.addWidget(self.toggle_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self.title_label = label(section.title, "sectionTitle")
        header.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.count_label = label("", "faint")
        header.addWidget(self.count_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        self.copy_button = themed_button(
            "Copy section", "copy", role="text", size=13, variant="ghost",
            tooltip="Copy the visible rows in this section",
        )
        self.copy_button.clicked.connect(self.copy_section)
        header.addWidget(self.copy_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.body.addLayout(header)

        self.rows_container = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_container)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(0)
        self.body.addWidget(self.rows_container)

        self.empty_label = label("No fields available.", "faint", wrap=True)
        self.empty_label.setVisible(False)
        self.body.addWidget(self.empty_label)

        self._build_rows()
        self.set_expanded(self._expanded)
        self.apply_filter(lambda prop: True)

    # ------------------------------------------------------------------
    @property
    def total_count(self) -> int:
        return len(self.section.properties)

    @property
    def visible_count(self) -> int:
        return sum(1 for row in self._rows if row.is_matched())

    @property
    def matched_rows(self) -> List[PropertyRowWidget]:
        return [row for row in self._rows if row.is_matched()]

    def _clear_rows(self) -> None:
        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._rows.clear()

    def _build_rows(self) -> None:
        self._clear_rows()
        for index, prop in enumerate(self.section.properties):
            if index:
                separator = QFrame()
                separator.setObjectName("separator")
                separator.setFixedHeight(1)
                self.rows_layout.addWidget(separator)
            row = PropertyRowWidget(
                prop,
                label_width=self._label_width,
                preview_chars=self._preview_chars,
            )
            row.set_masked(self._masked)
            self.rows_layout.addWidget(row)
            self._rows.append(row)
        self.empty_label.setVisible(not self._rows)

    def set_section(self, section: Section) -> None:
        """Replace the displayed section while keeping the user's open state."""
        self.section = section
        self.title_label.setText(section.title)
        self._build_rows()
        self.set_expanded(self._expanded)
        self.apply_filter(self._last_predicate)

    def apply_filter(self, predicate) -> int:
        self._last_predicate = predicate
        visible = 0
        for row in self._rows:
            matched = bool(predicate(row.prop))
            row.set_matched(matched)
            row.setVisible(matched)
            if matched:
                visible += 1
        total = self.total_count
        if visible != total:
            self.count_label.setText(f"{visible} of {total} fields")
        else:
            self.count_label.setText(f"{total} field" if total == 1 else f"{total} fields")
        self.copy_button.setEnabled(visible > 0)
        if total == 0:
            self.setVisible(True)
            self.empty_label.setVisible(True)
            return 0
        self.empty_label.setVisible(False)
        self.setVisible(visible > 0)
        return visible

    def set_masked(self, masked: bool) -> None:
        self._masked = bool(masked)
        for row in self._rows:
            row.set_masked(self._masked)

    def _toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self.rows_container.setVisible(self._expanded)
        self.toggle_button.setText("-" if self._expanded else "+")
        self.toggle_button.setToolTip(
            "Collapse this section" if self._expanded else "Expand this section"
        )
        self.toggle_button.setAccessibleName(
            f"{'Collapse' if self._expanded else 'Expand'} {self.section.title}"
        )

    def copy_section(self) -> None:
        rows = self.matched_rows
        if not rows:
            return
        lines = [f"[{self.section.title}]"]
        for row in rows:
            lines.append(f"{row.prop.label}: {row.displayed_value()}")
        QGuiApplication.clipboard().setText("\n".join(lines))


class MetadataPanel(QWidget):
    """Sensitive findings + GPS + grouped, collapsible metadata sections."""

    def __init__(self, parent: QWidget | None = None, *, settings=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        self.sensitive_card = SensitiveFindingsCard()
        self.sensitive_card.setVisible(False)
        root.addWidget(self.sensitive_card)

        self.gps_card = GPSCard(settings=settings)
        self.gps_card.setVisible(False)
        root.addWidget(self.gps_card)

        technical_row = QHBoxLayout()
        technical_row.setSpacing(10)
        self.technical_hint = label(
            "Core results are above. Expand metadata to browse every detected field by section.",
            "faint",
            wrap=True,
        )
        technical_row.addWidget(self.technical_hint, 1)
        self.technical_toggle = themed_button(
            "Show all metadata", "search", role="text", size=15, variant="ghost"
        )
        self.technical_toggle.clicked.connect(self.toggle_technical)
        technical_row.addWidget(self.technical_toggle)
        root.addLayout(technical_row)

        self.technical_section = QWidget()
        body = QHBoxLayout(self.technical_section)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        self.technical_section.setVisible(False)

        left = Card(tone="alt")
        left.setMinimumWidth(210)
        left.setMaximumWidth(250)
        left.body.addWidget(label("CATEGORIES", "eyebrow"))
        self.category_list = CategoryRail()
        left.body.addWidget(self.category_list, 1)
        body.addWidget(left, 0)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(12)

        controls_card = Card()
        controls_card.body.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search metadata name or value…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        controls_card.add(self.search)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        filter_row.addWidget(label("Severity", "faint"))
        self.severity_filter = QComboBox()
        self.severity_filter.addItem("All severities", "all")
        self.severity_filter.addItem("Sensitive only", "SENSITIVE")
        for level in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFORMATIONAL"):
            self.severity_filter.addItem(level.title(), level)
        self.severity_filter.currentIndexChanged.connect(self._on_severity)
        filter_row.addWidget(self.severity_filter)
        self.sensitive_only = QCheckBox("Sensitive only")
        self.sensitive_only.toggled.connect(self._on_sensitive_only)
        filter_row.addWidget(self.sensitive_only)
        self.mask_sensitive = QCheckBox("Mask values")
        self.mask_sensitive.toggled.connect(self._on_mask)
        filter_row.addWidget(self.mask_sensitive)
        filter_row.addStretch(1)
        controls_card.add_layout(filter_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.copy_all_button = themed_button(
            "Copy all metadata", "copy", role="text", size=14, variant="ghost"
        )
        self.copy_all_button.clicked.connect(self._copy_all)
        action_row.addWidget(self.copy_all_button)
        self.expand_all_button = themed_button(
            "Expand all", "chevron-down", role="text", size=14, variant="ghost"
        )
        self.expand_all_button.clicked.connect(self.expand_all)
        action_row.addWidget(self.expand_all_button)
        self.collapse_all_button = themed_button(
            "Collapse all", "chevron-right", role="text", size=14, variant="ghost"
        )
        self.collapse_all_button.clicked.connect(self.collapse_all)
        action_row.addWidget(self.collapse_all_button)
        action_row.addStretch(1)
        controls_card.add_layout(action_row)
        self.count_label = label("No tags loaded.", "faint", wrap=True)
        controls_card.add(self.count_label)
        right.addWidget(controls_card)

        self.sections_container = QWidget()
        self.sections_layout = QVBoxLayout(self.sections_container)
        self.sections_layout.setContentsMargins(0, 0, 0, 0)
        self.sections_layout.setSpacing(10)
        self.sections_layout.addStretch(1)
        right.addWidget(self.sections_container, 1)

        self.empty_label = label(
            "No metadata fields match the current search or filters.",
            "muted",
            wrap=True,
        )
        self.empty_label.setVisible(False)
        right.addWidget(self.empty_label)

        body.addLayout(right, 1)
        root.addWidget(self.technical_section, 1)

        self.category_list.category_changed.connect(self._on_category)

        # Kept for compatibility with existing callers/tests. The visual view
        # is the grouped section list above.
        self.model = TagTableModel(self)
        self.table = QTableView(self)
        self.table.setModel(self.model)
        self.table.setVisible(False)

        self._scan: Optional[ScanResult] = None
        self._category = "all"
        self._section_cards: List[PropertySectionCard] = []
        self._technical_visible = False

    # ------------------------------------------------------------------
    def toggle_technical(self) -> None:
        self.set_technical_visible(not self._technical_visible)

    def set_technical_visible(self, visible: bool) -> None:
        self._technical_visible = bool(visible)
        self.technical_section.setVisible(self._technical_visible)
        self.technical_toggle.setText(
            "Hide all metadata" if self._technical_visible else "Show all metadata"
        )
        self.technical_hint.setText(
            "All detected fields, grouped by section. GPS details are in Location & GPS above."
            if self._technical_visible
            else "Core results are above. Expand metadata to browse every detected field by section."
        )

    def set_scan(self, scan: Optional[ScanResult]) -> None:
        self._scan = scan
        if scan is None:
            self.set_technical_visible(False)
            self.model.set_rows([])
            self.category_list.clear()
            self._clear_sections()
            self.count_label.setText("No tags loaded.")
            self.empty_label.setText("No scan loaded.")
            self.empty_label.setVisible(True)
            self.sensitive_card.setVisible(False)
            self.gps_card.setVisible(False)
            return

        self.sensitive_card.set_report(scan)
        self.sensitive_card.setVisible(True)
        self.gps_card.set_scan(scan)
        self.gps_card.setVisible(self.gps_card.has_data)

        rows = self._build_rows(scan)
        self.model.set_rows(rows)
        self._rebuild_sections(scan, rows)
        self._reset_filters()
        self._apply_masks()
        category_counts: Dict[str, int] = {}
        for card in self._section_cards:
            for prop in card.section.properties:
                category_counts[prop.category] = (
                    category_counts.get(prop.category, 0) + 1
                )
        self.category_list.populate(scan, category_counts)
        self._apply_filters()
        self.set_technical_visible(True)

    def _rebuild_sections(self, scan: ScanResult, rows: Sequence[TagRow]) -> None:
        self._clear_sections()
        sections = build_sections(scan, rows, include_file=True)
        for section in sections:
            card = PropertySectionCard(section)
            self.sections_layout.insertWidget(
                max(0, self.sections_layout.count() - 1), card
            )
            self._section_cards.append(card)

    def _clear_sections(self) -> None:
        clear_layout(self.sections_layout)
        self._section_cards.clear()
        self.sections_layout.addStretch(1)

    def _reset_filters(self) -> None:
        for widget in (self.search, self.severity_filter, self.sensitive_only):
            widget.blockSignals(True)
        self.search.clear()
        self.severity_filter.setCurrentIndex(0)
        self.sensitive_only.setChecked(False)
        for widget in (self.search, self.severity_filter, self.sensitive_only):
            widget.blockSignals(False)
        self._category = "all"
        self.model.set_search("")
        self.model.set_severity("all")
        self.model.set_sensitive_only(False)
        self.model.set_category("all")

    def _apply_masks(self) -> None:
        masked = self.mask_sensitive.isChecked()
        self.model.set_mask_sensitive(masked)
        self.sensitive_card.set_masked(masked)
        self.gps_card.set_masked(masked)
        for card in self._section_cards:
            card.set_masked(masked)

    def _build_rows(self, scan: ScanResult) -> List[TagRow]:
        risk_by_key: Dict[str, RiskAssessmentItem] = {}
        if scan.privacy_report:
            for item in scan.privacy_report.items:
                risk_by_key[item.tag_key] = item
        rows: List[TagRow] = []
        for tag in scan.image_metadata.values():
            item = risk_by_key.get(tag.key)
            if item is not None:
                level = item.risk_level.value
                sensitive = item.is_sensitive
                value = tag.display_value or ""
            else:
                level = "—"
                sensitive = False
                value = tag.display_value or ""
            rows.append(TagRow(tag=tag, item=item, risk=level, sensitive=sensitive, value=value))
        rows.sort(key=lambda r: (SEVERITY_ORDER.get(r.risk, 9), r.tag.category, r.tag.name.casefold()))
        return rows

    def _on_category(self, category: str) -> None:
        self._category = category or "all"
        self.category_list.select(self._category)
        self.model.set_category(self._category)
        self._apply_filters()

    def _on_search(self, text: str) -> None:
        self.model.set_search(text)
        self._apply_filters()

    def _on_sensitive_only(self, enabled: bool) -> None:
        self.model.set_sensitive_only(enabled)
        if enabled:
            self.severity_filter.setCurrentIndex(self.severity_filter.findData("SENSITIVE"))
        elif (self.severity_filter.currentData() or "all") == "SENSITIVE":
            self.severity_filter.setCurrentIndex(self.severity_filter.findData("all"))
        self._apply_filters()

    def _on_severity(self) -> None:
        value = self.severity_filter.currentData() or "all"
        self.model.set_severity(value)
        self.sensitive_only.blockSignals(True)
        self.sensitive_only.setChecked(value == "SENSITIVE")
        self.sensitive_only.blockSignals(False)
        self._apply_filters()

    def _on_mask(self, enabled: bool) -> None:
        self.model.set_mask_sensitive(enabled)
        self.sensitive_card.set_masked(enabled)
        self.gps_card.set_masked(enabled)
        for card in self._section_cards:
            card.set_masked(enabled)
        self._apply_filters()

    def _apply_filters(self) -> None:
        search = self.search.text().strip().casefold()
        category = self._category
        severity = self.severity_filter.currentData() or "all"
        sensitive_only = self.sensitive_only.isChecked()
        masked = self.mask_sensitive.isChecked()

        def matches(prop: Property) -> bool:
            if search and search not in prop.search_text_for(mask_sensitive=masked):
                return False
            if category != "all" and prop.category != category:
                return False
            if severity != "all":
                if severity == "SENSITIVE":
                    if not prop.sensitive:
                        return False
                elif prop.risk != severity:
                    return False
            if sensitive_only and not prop.sensitive:
                return False
            return True

        visible = 0
        total = 0
        for card in self._section_cards:
            visible += card.apply_filter(matches)
            total += card.total_count
        raw_tags = self._scan.total_embedded_tags if self._scan is not None else 0
        report = self._scan.privacy_report if self._scan is not None else None
        assessed = len(report.items) if report is not None else 0
        sensitive = report.sensitive_count if report is not None else 0
        shown = f"{visible} of {total} fields" if visible != total else (
            f"{total} field" if total == 1 else f"{total} fields"
        )
        self.count_label.setText(
            f"{shown} · {raw_tags} raw tag(s) · {assessed} assessed · {sensitive} sensitive"
        )
        if visible == 0:
            if self._scan is None:
                message = "No scan loaded."
            elif not self._section_cards:
                message = (
                    "No additional metadata fields were detected. "
                    "File and GPS details are shown above."
                )
            elif category == "gps" or (
                search
                and any(
                    term in search
                    for term in ("gps", "latitude", "longitude", "coordinate")
                )
            ):
                message = "GPS fields are displayed in the Location & GPS card above."
            else:
                message = "No metadata fields match the current search or filters."
            self.empty_label.setText(message)
        self.empty_label.setVisible(visible == 0)
        self.sections_container.setVisible(visible > 0)

    def expand_all(self) -> None:
        for card in self._section_cards:
            card.set_expanded(True)

    def collapse_all(self) -> None:
        for card in self._section_cards:
            card.set_expanded(False)

    def _copy_all(self) -> None:
        if self._scan is None:
            return
        lines = [f"MetaClean metadata export: {self._scan.file_path.name}"]
        for card in self._section_cards:
            rows = card.matched_rows
            if not rows:
                continue
            lines.append(f"[{card.section.title}]")
            for row in rows:
                lines.append(f"{row.prop.label}: {row.displayed_value()}")
        QGuiApplication.clipboard().setText("\n".join(lines))
