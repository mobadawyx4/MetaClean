"""Metadata viewer: sensitive findings, GPS, grouped tags, and detail panel.

The public API keeps backward-compatible attributes used by existing tests:
- ``MetadataPanel.model`` (TagTableModel) with ``total_rows()``
- ``MetadataPanel.set_scan(scan)``
- ``MetadataPanel.table`` (QTableView)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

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

from metaclean_gui import theme
from metaclean_gui.geocoding import GeocodeError, GeocodeResult, reverse_geocode
from metaclean_gui.labels import category_label, risk_label
from metaclean_gui.metadata_sections import Property, Section, build_sections
from metaclean_gui.util import (
    ask_confirm,
    clear_layout,
    label,
    repolish,
    set_themed_icon,
    themed_button,
    themed_icon_label,
)
from metaclean_gui.widgets.cards import Badge, Card
from metaclean_gui.workers import TaskRunner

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
                return row.value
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
                haystack = " ".join(
                    (row.tag.name, row.tag.group, row.tag.category, row.risk, row.value)
                ).casefold()
                if self._search not in haystack:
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


class SensitiveFindingsCard(Card):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._navigate_cleaner = None
        self.body.setSpacing(10)
        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(label("SENSITIVE DATA ANALYSIS", "eyebrow"))
        header.addStretch(1)
        self.cleaner_button = themed_button("Open in Cleaner", "clean", role="text", size=14, variant="ghost")
        self.cleaner_button.clicked.connect(self._open_cleaner)
        self.cleaner_button.setVisible(False)
        header.addWidget(self.cleaner_button)
        self.copy_selected_button = themed_button(
            "Copy selected", "reports", role="text", size=14, variant="ghost"
        )
        self.copy_selected_button.setToolTip("Copy the value of the selected sensitive finding")
        self.copy_selected_button.clicked.connect(self._copy_selected)
        self.copy_selected_button.setEnabled(False)
        header.addWidget(self.copy_selected_button)
        self.copy_button = themed_button("Copy findings", "reports", role="text", size=14, variant="ghost")
        self.copy_button.clicked.connect(self._copy)
        header.addWidget(self.copy_button)
        self.body.addLayout(header)
        self.summary_label = label("No scan loaded.", "muted", wrap=True)
        self.body.addWidget(self.summary_label)
        self.counts_label = label("", "faint", wrap=True)
        self.body.addWidget(self.counts_label)
        self.table = QTableView()
        self.table.setMinimumHeight(180)
        self.table.setMaximumHeight(320)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.body.addWidget(self.table)
        self.note = label(
            "Risk classification is a documented heuristic indicator. It helps prioritize review; it is not a probability or a scientifically validated security measurement.",
            "faint",
            wrap=True,
        )
        self.body.addWidget(self.note)
        self._rows: List[RiskAssessmentItem] = []

    def set_report(self, scan: Optional[ScanResult]) -> None:
        self._rows = []
        if scan is None or scan.privacy_report is None:
            self.summary_label.setText("No scan loaded.")
            self.counts_label.setText("")
            self.table.setModel(None)
            self.table.setVisible(False)
            self.copy_selected_button.setEnabled(False)
            self.copy_button.setEnabled(False)
            return
        report = scan.privacy_report
        # This card is specifically the sensitive-data analysis.  Informational
        # technical fields belong in the metadata table below, not here.
        self._rows = sorted(
            [item for item in report.items if item.is_sensitive],
            key=lambda i: (SEVERITY_ORDER.get(i.risk_level.value, 9), i.tag_name.casefold()),
        )
        total = scan.total_embedded_tags
        critical = report.critical_count
        high = report.high_risk_count
        medium = report.medium_risk_count
        low = report.low_risk_count
        detected_categories = len([c for c in scan.categories.values() if c.detected])
        self.counts_label.setText(
            f"Critical: {critical} · High: {high} · Medium: {medium} · Low: {low} · Categories detected: {detected_categories}"
        )
        if not self._rows:
            self.summary_label.setText(
                f"No sensitive metadata was detected by the backend analysis across {total} technical field(s). "
                "Low and informational fields remain visible in the metadata table."
            )
            self.table.setModel(None)
            self.table.setVisible(False)
            self.copy_selected_button.setEnabled(False)
            self.copy_button.setEnabled(False)
            return
        self.summary_label.setText(
            f"{report.sensitive_count} sensitive field(s) detected out of {total} metadata field(s). "
            "Review Critical and High findings before sharing the image."
        )
        self.copy_button.setEnabled(True)

        class _Model(QAbstractTableModel):
            HEADERS = (
                "Severity",
                "Field",
                "Category",
                "Value",
                "Why it matters",
                "Recommended action",
                "Cleaner",
            )

            def __init__(self, rows, parent=None):
                super().__init__(parent)
                self.rows = rows

            def rowCount(self, parent=QModelIndex()):
                return 0 if parent.isValid() else len(self.rows)

            def columnCount(self, parent=QModelIndex()):
                return 0 if parent.isValid() else len(self.HEADERS)

            def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
                if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
                    return self.HEADERS[section]
                return None

            def data(self, index, role=Qt.ItemDataRole.DisplayRole):
                if not index.isValid():
                    return None
                item = self.rows[index.row()]
                col = index.column()
                if role == Qt.ItemDataRole.DisplayRole:
                    return [
                        item.risk_level.value.title(),
                        item.tag_name,
                        category_label(item.category),
                        item.value_preview,
                        item.explanation,
                        item.recommendation,
                        "Yes" if item.category in config.METADATA_CATEGORIES else "Not targeted",
                    ][col]
                if role == Qt.ItemDataRole.ToolTipRole:
                    if col == 3:
                        return item.value_preview
                    if col == 4:
                        return item.explanation
                    if col == 5:
                        return item.recommendation
                    if col == 6:
                        if item.category in config.METADATA_CATEGORIES:
                            return (
                                f"The Cleaner's category selection includes “{category_label(item.category)}”, "
                                "so this field can be targeted for removal."
                            )
                        return "No cleaning category targets this field; it may be structural."
                if role == Qt.ItemDataRole.ForegroundRole and col == 0:
                    return QColor(_risk_color(item.risk_level.value))
                return None

        model = _Model(self._rows, self.table)
        self.table.setModel(model)
        self.table.setVisible(True)
        self.table.selectRow(0)
        self.copy_selected_button.setEnabled(True)
        header = self.table.horizontalHeader()
        for i, mode in enumerate([
            QHeaderView.ResizeMode.ResizeToContents,
            QHeaderView.ResizeMode.ResizeToContents,
            QHeaderView.ResizeMode.ResizeToContents,
            QHeaderView.ResizeMode.Stretch,
            QHeaderView.ResizeMode.Stretch,
            QHeaderView.ResizeMode.Stretch,
            QHeaderView.ResizeMode.ResizeToContents,
        ]):
            header.setSectionResizeMode(i, mode)

    def set_navigate_cleaner(self, callback) -> None:
        self._navigate_cleaner = callback
        self.cleaner_button.setVisible(callback is not None)

    def _open_cleaner(self) -> None:
        if self._navigate_cleaner is not None:
            self._navigate_cleaner()

    def _copy_selected(self) -> None:
        index = self.table.currentIndex()
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return
        QGuiApplication.clipboard().setText(self._rows[index.row()].value_preview)

    def _copy(self) -> None:
        if not self._rows:
            return
        lines = ["Sensitive Data Findings"]
        for item in self._rows:
            lines.append(
                f"- [{item.risk_level.value}] {item.tag_name} ({category_label(item.category)}): {item.value_preview}"
            )
            lines.append(f"  Why: {item.explanation}")
            lines.append(f"  Action: {item.recommendation}")
        QGuiApplication.clipboard().setText("\n".join(lines))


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
        self.body.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(label("LOCATION & GPS", "eyebrow"))
        header.addStretch(1)
        self.copy_coords_button = themed_button("Copy coordinates", "reports", role="text", size=14, variant="ghost")
        self.copy_coords_button.clicked.connect(self._copy_coords)
        self.copy_coords_button.setEnabled(False)
        header.addWidget(self.copy_coords_button)
        self.open_map_button = themed_button("Open in map", "open", role="text", size=14, variant="ghost")
        self.open_map_button.clicked.connect(self._open_map)
        self.open_map_button.setEnabled(False)
        header.addWidget(self.open_map_button)
        self.lookup_button = themed_button(
            "Look up location", "search", role="text", size=14, variant="ghost"
        )
        self.lookup_button.setToolTip(
            "Send only the coordinates to OpenStreetMap Nominatim after an explicit confirmation"
        )
        self.lookup_button.clicked.connect(self._lookup_location)
        self.lookup_button.setEnabled(False)
        header.addWidget(self.lookup_button)
        self.body.addLayout(header)

        self.status = label("No GPS data detected in this image.", "muted", wrap=True)
        self.body.addWidget(self.status)

        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(6)
        self.body.addLayout(self.grid)
        self._rows: Dict[str, QLabel] = {}
        self._gps = None

        self.warning = label("", "warning", wrap=True)
        self.warning.setVisible(False)
        self.body.addWidget(self.warning)

        self.geo_status = label("", "faint", wrap=True)
        self.geo_status.setVisible(False)
        self.body.addWidget(self.geo_status)
        self.location_label = label("", "muted", wrap=True)
        self.location_label.setVisible(False)
        self.body.addWidget(self.location_label)
        self.precision_label = label("", "faint", wrap=True)
        self.precision_label.setVisible(False)
        self.body.addWidget(self.precision_label)

    def _set_row(self, row: int, key: str, value: str) -> None:
        if key not in self._rows:
            k = label(key, "muted")
            v = label(value, "mono", wrap=True)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.grid.addWidget(k, row, 0)
            self.grid.addWidget(v, row, 1)
            self._rows[key] = v
        else:
            self._rows[key].setText(value)

    def clear_rows(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._rows.clear()

    def refresh_geocoding_availability(self) -> None:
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
        self.geo_status.setVisible(False)
        self.geo_status.setText("")
        self.location_label.setVisible(False)
        self.location_label.setText("")
        self.precision_label.setVisible(False)
        self.precision_label.setText("")

    def _lookup_location(self) -> None:
        if not self._gps or self._geo_runner is not None:
            return
        if self.settings is None or not self.settings.geocoding_enabled():
            self.geo_status.setText(
                "Reverse geocoding is disabled. Enable it in Settings > Privacy & Location Lookup first."
            )
            self.geo_status.setVisible(True)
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
        self.geo_status.setText("Looking up location…")
        self.geo_status.setVisible(True)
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
        self.lookup_button.setEnabled(True)
        if not isinstance(result, GeocodeResult):
            self._on_geocode_failed("The location service returned an unexpected result.", token)
            return
        parts = [part for part in (result.city, result.region, result.country) if part]
        summary = ", ".join(parts) if parts else result.display_name
        self.geo_status.setText("Location resolved by OpenStreetMap Nominatim.")
        self.geo_status.setVisible(True)
        self.location_label.setText(f"Readable location: {summary or result.display_name}")
        self.location_label.setVisible(True)
        detail = result.precision
        if result.display_name and result.display_name != summary:
            detail += f" · Provider label: {result.display_name}"
        self.precision_label.setText(f"{detail}. {result.precision_detail}")
        self.precision_label.setVisible(True)

    def _on_geocode_failed(self, message: str, token: Optional[int] = None) -> None:
        if token is not None and token != self._geo_token:
            self._geo_runner = None
            self.refresh_geocoding_availability()
            return
        self._geo_runner = None
        self.refresh_geocoding_availability()
        self.geo_status.setText(f"Location lookup failed: {message}")
        self.geo_status.setVisible(True)

    def set_scan(self, scan: Optional[ScanResult]) -> None:
        self._geo_token += 1
        self.clear_rows()
        self._gps = None
        self._clear_geocode_result()
        self.copy_coords_button.setEnabled(False)
        self.open_map_button.setEnabled(False)
        self.lookup_button.setEnabled(False)
        self.warning.setVisible(False)
        if scan is None:
            self.status.setText("No scan loaded.")
            return
        gps = scan.gps_coordinates
        # Collect GPS-like tags for display even when coordinates cannot be decoded.
        gps_tags = [t for t in scan.image_metadata.values() if t.category == "gps" or t.group == "GPS" or "gps" in t.name.casefold()]
        if not gps_tags and gps is None:
            self.status.setText("No GPS data detected in this image.")
            return

        if gps is not None:
            self._gps = gps
            self.status.setText("GPS metadata detected. Precise location is Critical privacy-sensitive data.")
            self.warning.setText(
                "Precise coordinates can reveal private locations such as homes, workplaces, schools, or routines. Remove GPS metadata before sharing if location privacy matters."
            )
            self.warning.setVisible(True)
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
            self.copy_coords_button.setEnabled(True)
            self.open_map_button.setEnabled(bool(gps.google_maps_url))
            self.refresh_geocoding_availability()
        else:
            self.status.setText(
                "GPS-related tags were detected, but no readable latitude/longitude pair could be decoded. Raw values are shown below when available."
            )
            row = 0
            for tag in sorted(gps_tags, key=lambda t: t.name.casefold())[:20]:
                self._set_row(row, tag.name, tag.display_value or "(empty)")
                row += 1

    def _copy_coords(self) -> None:
        if not self._gps:
            return
        text = f"{self._gps.latitude:.6f}, {self._gps.longitude:.6f}"
        QGuiApplication.clipboard().setText(text)

    def _open_map(self) -> None:
        if not self._gps or not self._gps.google_maps_url:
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
            self.value_edit.setPlainText(row.value or "(empty)")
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

    def populate(self, scan: ScanResult) -> None:
        self.clear()
        self._add(
            "all",
            "All categories",
            "Every detected metadata field",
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

        self.value_label = label("", "mono", wrap=True)
        self.value_label.setWordWrap(True)
        self.value_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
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
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search metadata name or value…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        controls.addWidget(self.search, 1)
        self.severity_filter = QComboBox()
        self.severity_filter.addItem("All severities", "all")
        self.severity_filter.addItem("Sensitive only", "SENSITIVE")
        for level in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFORMATIONAL"):
            self.severity_filter.addItem(level.title(), level)
        self.severity_filter.currentIndexChanged.connect(self._on_severity)
        controls.addWidget(self.severity_filter)
        self.sensitive_only = QCheckBox("Sensitive only")
        self.sensitive_only.toggled.connect(self._on_sensitive_only)
        controls.addWidget(self.sensitive_only)
        self.mask_sensitive = QCheckBox("Mask values")
        self.mask_sensitive.toggled.connect(self._on_mask)
        controls.addWidget(self.mask_sensitive)
        controls_card.add_layout(controls)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.copy_all_button = themed_button(
            "Copy all metadata", "copy", role="text", size=14, variant="ghost"
        )
        self.copy_all_button.clicked.connect(self._copy_all)
        action_row.addWidget(self.copy_all_button)
        self.expand_all_button = themed_button(
            "Expand all", "arrow-right", role="text", size=14, variant="ghost"
        )
        self.expand_all_button.clicked.connect(self.expand_all)
        action_row.addWidget(self.expand_all_button)
        self.collapse_all_button = themed_button(
            "Collapse all", "arrow-right", role="text", size=14, variant="ghost"
        )
        self.collapse_all_button.clicked.connect(self.collapse_all)
        action_row.addWidget(self.collapse_all_button)
        action_row.addStretch(1)
        self.count_label = label("No tags loaded.", "faint")
        action_row.addWidget(self.count_label)
        controls_card.add_layout(action_row)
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
        self.gps_card.setVisible(True)

        rows = self._build_rows(scan)
        self.model.set_rows(rows)
        self._rebuild_sections(scan, rows)
        self._reset_filters()
        self._apply_masks()
        self.category_list.populate(scan)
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
        for card in self._section_cards:
            card.set_masked(enabled)

    def _apply_filters(self) -> None:
        search = self.search.text().strip().casefold()
        category = self._category
        severity = self.severity_filter.currentData() or "all"
        sensitive_only = self.sensitive_only.isChecked()

        def matches(prop: Property) -> bool:
            if search and search not in prop.search_text:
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
        if visible != total:
            self.count_label.setText(f"{visible} of {total} fields")
        else:
            self.count_label.setText(f"{total} field" if total == 1 else f"{total} fields")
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
