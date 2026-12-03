"""Metadata Scanner page."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
from metaclean_gui import services
from metaclean_gui.labels import SCAN_MODE_LABELS, human_bytes
from metaclean_gui.pages.base import BasePage
from metaclean_gui.session import SessionStore
from metaclean_gui.util import clear_layout, label, save_clipboard_image, scrub_paths, themed_button
from metaclean_gui.widgets.cards import (
    Badge,
    Banner,
    Card,
    EmptyState,
    KeyValueGrid,
    ScannerRiskSummaryCard,
    SectionHeader,
    top_aligned,
)
from metaclean_gui.widgets.file_selector import ImagePathEdit, PathSelector
from metaclean_gui.widgets.metadata_view import MetadataPanel
from metaclean_gui.workers import OperationController, TaskRunner


class ScannerPage(BasePage):
    title = "Metadata Scanner"
    subtitle = "Inspect embedded metadata and explain its privacy impact"

    def __init__(
        self,
        session: SessionStore,
        controller: OperationController,
        settings=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.controller = controller
        self.settings = settings
        self.runner: Optional[TaskRunner] = None
        self.results = []
        self._current_index = -1
        self._busy = False
        self._preview_path: str | None = None
        self.setAcceptDrops(True)

        self.toolbar = self._build_toolbar()
        self.add(self.toolbar)

        self.banner = Banner()
        self.add(self.banner)

        self.stack = QStackedWidget()
        self.empty_state = EmptyState(
            "No scan yet",
            "Open an image, paste from clipboard (Ctrl+V), or drag and drop files here. "
            "Metadata is read only; the original file is never modified.",
            icon_name="scan",
            action_text="Open image",
            action=lambda: self.choose_file(auto_scan=True),
            action_icon="folder",
        )
        self.stack.addWidget(top_aligned(self.empty_state))
        self.stack.addWidget(self._build_results())
        self.add(self.stack, 1)

        self._set_busy(False)

    # ------------------------------------------------------------------
    def _build_toolbar(self) -> Card:
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label("INPUT IMAGES", "eyebrow"))
        top.addStretch(1)
        self.mode_combo = QComboBox()
        for key in config.SCAN_MODES:
            self.mode_combo.addItem(SCAN_MODE_LABELS.get(key, key.title()), key)
        self.mode_combo.setCurrentIndex(0)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        top.addWidget(label("Scan mode", "muted"))
        top.addWidget(self.mode_combo)

        self.open_button = themed_button(
            "Open image", "folder", role="text", size=16, variant="ghost", tooltip="Open image (Ctrl+O)"
        )
        self.open_button.clicked.connect(lambda: self.choose_file(auto_scan=True))
        top.addWidget(self.open_button)

        self.paste_button = themed_button(
            "Paste image", "image", role="text", size=16, variant="ghost", tooltip="Paste image from clipboard (Ctrl+V)"
        )
        self.paste_button.clicked.connect(self.paste_image)
        top.addWidget(self.paste_button)

        self.scan_button = themed_button(
            "Scan", "scan", role="onPrimary", size=16, variant="primary", tooltip="Scan selected image (Ctrl+R)"
        )
        self.scan_button.clicked.connect(self.start_scan)
        top.addWidget(self.scan_button)
        card.add_layout(top)

        self.selector = PathSelector(
            "Image selection",
            mode="open_files",
            placeholder="Select images, paste from clipboard, or drag and drop here",
            hint="JPEG · PNG · WebP · TIFF · BMP",
        )
        self.selector.paths_changed.connect(self._on_paths_changed)
        card.add(self.selector)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        path_row.addWidget(label("Image path", "muted"))
        self.path_edit = ImagePathEdit()
        self.path_edit.setPlaceholderText("Type or paste an image path, then press Enter (e.g. /home/user/Pictures/photo.jpg)")
        self.path_edit.setClearButtonEnabled(True)
        self.path_edit.returnPressed.connect(self.load_manual_path)
        self.path_edit.image_pasted.connect(self.paste_image)
        path_row.addWidget(self.path_edit, 1)
        self.load_path_button = themed_button(
            "Load & scan", "scan", role="onPrimary", size=15, variant="primary"
        )
        self.load_path_button.clicked.connect(self.load_manual_path)
        path_row.addWidget(self.load_path_button)
        card.add_layout(path_row)

        self.import_hint = label(
            "Tip: you can also drag and drop images anywhere on this page, or press Ctrl+V to paste a screenshot/image from the clipboard.",
            "faint",
            wrap=True,
        )
        card.add(self.import_hint)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.mode_hint = label("", "faint", wrap=True)
        bottom.addWidget(self.mode_hint, 1)
        card.add_layout(bottom)

        result_row = QHBoxLayout()
        result_row.setSpacing(8)
        result_row.addStretch(1)
        self.showing_label = label("Showing", "muted")
        self.showing_label.setVisible(False)
        result_row.addWidget(self.showing_label)
        self.result_combo = QComboBox()
        self.result_combo.setMinimumWidth(260)
        self.result_combo.setVisible(False)
        self.result_combo.currentIndexChanged.connect(self._on_result_combo)
        result_row.addWidget(self.result_combo)
        card.add_layout(result_row)
        self._update_mode_hint()
        return card

    def _build_results(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        self.risk_card = ScannerRiskSummaryCard()
        layout.addWidget(self.risk_card)

        self.metadata_panel = MetadataPanel(settings=self.settings)
        layout.addWidget(self.metadata_panel, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        self.file_card = KeyValueGrid("FILE OVERVIEW")
        for key in (
            "Filename",
            "Format",
            "Dimensions",
            "File size",
            "Backend",
            "Scan mode",
            "Embedded tags (raw)",
        ):
            self.file_card.add_row(key)
        bottom.addWidget(self.file_card, 1)

        self.preview_card = Card()
        self.preview_card.body.setSpacing(8)
        self.preview_card.body.addWidget(label("IMAGE PREVIEW", "eyebrow"))
        self.preview_label = QLabel("No image selected")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumHeight(150)
        self.preview_label.setMaximumHeight(210)
        self.preview_label.setStyleSheet("color: palette(mid);")
        self.preview_label.setScaledContents(False)
        self.preview_card.body.addWidget(self.preview_label)
        self.preview_card.setMinimumWidth(280)
        self.preview_card.setMaximumWidth(380)
        bottom.addWidget(self.preview_card, 0)
        layout.addLayout(bottom)

        self.analysis_card = Card()
        self.analysis_card.body.addWidget(label("CONTAINER ANALYSIS", "eyebrow"))
        self.analysis_body = QVBoxLayout()
        self.analysis_body.setContentsMargins(0, 0, 0, 0)
        self.analysis_body.setSpacing(7)
        self.analysis_card.add_layout(self.analysis_body)
        self.analysis_card.setVisible(False)
        layout.addWidget(self.analysis_card)
        return widget

    # ------------------------------------------------------------------
    def _update_mode_hint(self) -> None:
        mode = self.mode_combo.currentData() or "standard"
        self.mode_hint.setText(config.SCAN_MODE_DESCRIPTIONS.get(mode, ""))

    def _on_mode_changed(self) -> None:
        self._update_mode_hint()
        self._invalidate_results("Scan mode changed. Run a new scan to refresh the results.")

    def _on_paths_changed(self, paths: List[str]) -> None:
        if hasattr(self, "path_edit"):
            value = paths[0] if len(paths) == 1 else ""
            if self.path_edit.text() != value:
                self.path_edit.blockSignals(True)
                self.path_edit.setText(value)
                self.path_edit.blockSignals(False)
        # Always clear results from a previous image before showing a new one.
        self._invalidate_results()
        if paths:
            self.banner.setVisible(False)
        self.scan_button.setEnabled(bool(paths) and not self._busy)
        self._update_empty_state()

    def _invalidate_results(self, reason: str = "") -> None:
        had_results = bool(self.results) or self.stack.currentIndex() == 1
        if not had_results:
            return
        self.results = []
        self._current_index = -1
        self.result_combo.blockSignals(True)
        self.result_combo.clear()
        self.result_combo.blockSignals(False)
        self.result_combo.setVisible(False)
        self.showing_label.setVisible(False)
        self.stack.setCurrentIndex(0)
        self.risk_card.set_report(None)
        self.metadata_panel.set_scan(None)
        self.analysis_card.setVisible(False)
        self._set_preview(None)
        for key in (
            "Filename",
            "Format",
            "Dimensions",
            "File size",
            "Backend",
            "Scan mode",
            "Embedded tags (raw)",
        ):
            self.file_card.set_value(key, "—")
        if reason:
            self.banner.show_message("info", "Previous scan results cleared", reason)

    def _update_empty_state(self) -> None:
        if self._busy:
            self.empty_state.set_content(
                "Scanning images…",
                "Reading embedded metadata. The original files are not modified.",
            )
            self.empty_state.set_action_visible(False)
            return
        paths = self.selector.paths()
        if paths:
            count = len(paths)
            self.empty_state.set_content(
                "Ready to scan" if count == 1 else f"{count} images ready",
                "Run the scan to inspect embedded metadata and privacy exposure. Files are read only.",
            )
            self.empty_state.set_action("Scan now", self.start_scan, "scan")
        else:
            self.empty_state.set_content(
                "No scan yet",
                "Open an image, paste from clipboard (Ctrl+V), or drag and drop files here. "
                "Metadata is read only; the original file is never modified.",
            )
            self.empty_state.set_action(
                "Open image", lambda: self.choose_file(auto_scan=True), "folder"
            )
        self.empty_state.set_action_visible(True)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.selector.set_enabled(not busy)
        self.mode_combo.setEnabled(not busy)
        self.result_combo.setEnabled(not busy)
        if hasattr(self, "open_button"):
            self.open_button.setEnabled(not busy)
        if hasattr(self, "paste_button"):
            self.paste_button.setEnabled(not busy)
        if hasattr(self, "path_edit"):
            self.path_edit.setEnabled(not busy)
        if hasattr(self, "load_path_button"):
            self.load_path_button.setEnabled(not busy)
        self.scan_button.setEnabled(not busy and bool(self.selector.paths()))
        self.scan_button.setText("Scanning…" if busy else "Scan")
        self._update_empty_state()

    def _apply_paths(self, paths: List[str], auto_scan: bool = True) -> bool:
        """Single validated entry point for Open, Paste, drag-and-drop and manual paths."""
        if not paths:
            self.selector.clear()
            self.banner.show_message(
                "warning", "No image selected", "Choose an image before scanning."
            )
            return False
        normalized: List[str] = []
        for raw in paths:
            text = str(raw or "").strip()
            if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
                text = text[1:-1].strip()
            if not text:
                continue
            candidate = Path(text).expanduser()
            if not candidate.exists():
                self.banner.show_message(
                    "error",
                    "Image path not found",
                    f"The path does not exist: {scrub_paths(text)}",
                )
                return False
            if not candidate.is_file():
                self.banner.show_message(
                    "error",
                    "Not a file",
                    "The selected path is a directory or another non-file entry. Choose an image file.",
                )
                return False
            if candidate.suffix.lower() not in config.SUPPORTED_EXTENSIONS:
                supported = ", ".join(sorted(config.SUPPORTED_EXTENSIONS))
                self.banner.show_message(
                    "error",
                    "Unsupported image format",
                    f"Supported extensions are: {supported}.",
                )
                return False
            normalized.append(str(candidate))
        if not normalized:
            self.banner.show_message(
                "warning", "No image selected", "Enter or choose a valid image path."
            )
            return False

        self.banner.setVisible(False)
        # Clear the previous image's results before the new selection appears.
        self._invalidate_results()
        self.selector.set_paths(normalized)
        self._set_preview(normalized[0] if len(normalized) == 1 else None)
        self.scan_button.setEnabled(not self._busy)
        self._update_empty_state()
        if auto_scan:
            self.start_scan()
        return True

    def choose_file(self, auto_scan: bool = True) -> None:
        if self._busy:
            return
        self.selector.browse()
        if self.selector.paths():
            self._apply_paths(self.selector.paths(), auto_scan=auto_scan)

    def load_paths(self, paths: List[str], auto_scan: bool = False) -> None:
        """Programmatic selection used by tests and quick actions."""
        self._apply_paths(paths, auto_scan=auto_scan)

    def load_manual_path(self) -> None:
        if self._busy:
            return
        text = self.path_edit.text().strip()
        if not text:
            self.banner.show_message(
                "warning",
                "Enter an image path",
                "Type or paste a path such as /home/user/Pictures/photo.jpg.",
            )
            return
        self._apply_paths([text], auto_scan=True)

    def open_image(self, auto_scan: bool = True) -> None:
        self.choose_file(auto_scan=auto_scan)

    def paste_image(self) -> None:
        if self._busy:
            self.banner.show_message("warning", "Scan in progress", "Wait for the current scan to finish before pasting another image.")
            return
        path = save_clipboard_image()
        if path is None:
            self.banner.show_message(
                "warning",
                "No image in clipboard",
                "Copy an image or take a screenshot first, then press Ctrl+V or click Paste image.",
            )
            return
        if self._apply_paths([str(path)], auto_scan=True):
            self.banner.show_message(
                "success",
                "Image pasted from clipboard",
                f"Saved a private temporary copy as {path.name}. The clipboard image is never modified.",
            )

    # ------------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        mime = event.mimeData()
        if mime is not None and (mime.hasUrls() or mime.hasImage()):
            event.acceptProposedAction()
            self.toolbar.setProperty("dropActive", True)
            self.toolbar.style().unpolish(self.toolbar)
            self.toolbar.style().polish(self.toolbar)
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:  # type: ignore[override]
        self.toolbar.setProperty("dropActive", False)
        self.toolbar.style().unpolish(self.toolbar)
        self.toolbar.style().polish(self.toolbar)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # type: ignore[override]
        self.toolbar.setProperty("dropActive", False)
        self.toolbar.style().unpolish(self.toolbar)
        self.toolbar.style().polish(self.toolbar)
        mime = event.mimeData()
        if mime is None:
            return
        paths: List[str] = []
        if mime.hasUrls():
            for url in mime.urls():
                local = url.toLocalFile()
                if local:
                    p = Path(local)
                    if p.is_file():
                        paths.append(str(p))
        if not paths and mime.hasImage():
            path = save_clipboard_image()
            if path is not None:
                paths = [str(path)]
        if paths:
            if self._apply_paths(paths, auto_scan=True):
                event.acceptProposedAction()

    # ------------------------------------------------------------------
    def start_scan(self) -> None:
        if self._busy:
            return
        paths = self.selector.paths()
        if not paths:
            self.banner.show_message("warning", "No images selected", "Choose at least one image to scan.")
            return
        if not self.controller.begin("Scanning images…"):
            return
        mode = self.mode_combo.currentData() or "standard"
        self.banner.setVisible(False)
        self._invalidate_results()
        self._set_busy(True)
        self.runner = TaskRunner(
            lambda progress, _file_progress: services.scan_many(paths, mode, progress),
            self,
        )
        self.runner.progress.connect(self.controller.update)
        self.runner.finished.connect(self._on_scan_finished)
        self.runner.failed.connect(self._on_scan_failed)
        self.runner.start()

    def _on_scan_finished(self, results) -> None:
        self._set_busy(False)
        self.results = list(results or [])
        for result in self.results:
            self.session.record_scan(result)
        valid = sum(1 for r in self.results if r.validation.is_valid)
        self.controller.end(f"Scanned {len(self.results)} image(s)", "success")
        if not self.results:
            self.banner.show_message("warning", "No results", "The scan returned no results.")
            return
        self.result_combo.blockSignals(True)
        self.result_combo.clear()
        for index, result in enumerate(self.results):
            name = Path(result.file_path).name
            status = "invalid" if not result.validation.is_valid else (
                f"{result.privacy_report.overall_risk.value.lower()} risk"
                if result.privacy_report else "scanned"
            )
            self.result_combo.addItem(f"{name} — {status}", index)
        self.result_combo.blockSignals(False)
        self.result_combo.setVisible(len(self.results) > 1)
        self.showing_label.setVisible(len(self.results) > 1)
        self.result_combo.setCurrentIndex(0)
        self.stack.setCurrentIndex(1)
        self._select_result(0)
        if len(self.results) == 1:
            if valid:
                self.banner.show_message(
                    "success",
                    "Scan complete",
                    "Metadata was read without modifying the original file.",
                )
            else:
                result = self.results[0]
                self.banner.show_message(
                    "error",
                    "Image validation failed",
                    scrub_paths("; ".join(result.validation.errors))
                    or "The file is not a readable supported image.",
                )

    def _on_scan_failed(self, message: str) -> None:
        self._set_busy(False)
        self.controller.end("Scan failed", "error")
        self.banner.show_message("error", "Scan failed", message)

    # ------------------------------------------------------------------
    def _on_result_combo(self, index: int) -> None:
        self._select_result(index)

    def _select_result(self, index: int) -> None:
        if not (0 <= index < len(self.results)):
            return
        self._current_index = index
        result = self.results[index]
        validation = result.validation
        self._set_preview(result.file_path if validation.is_valid else None)
        self.risk_card.set_report(result.privacy_report)
        self.file_card.set_value("Filename", result.file_path.name)
        self.file_card.set_value("Format", validation.format_name or "Unknown")
        dims = (
            f"{validation.dimensions[0]} × {validation.dimensions[1]}"
            if validation.dimensions else "—"
        )
        self.file_card.set_value("Dimensions", dims)
        self.file_card.set_value("File size", human_bytes(validation.file_size))
        self.file_card.set_value(
            "Backend",
            f"{result.scanner_backend} {result.backend_version or ''}".strip(),
        )
        self.file_card.set_value("Scan mode", result.mode)
        self.file_card.set_value("Embedded tags (raw)", str(result.total_embedded_tags))
        self.metadata_panel.set_scan(result if validation.is_valid else None)
        try:
            self.metadata_panel.sensitive_card.set_navigate_cleaner(
                lambda p=str(result.file_path): self._open_in_cleaner(p)
            )
        except Exception:
            pass
        self._render_analysis(result)
        self._render_banner(result)

    def _render_banner(self, result) -> None:
        if not result.validation.is_valid:
            self.banner.show_message(
                "error",
                "Image validation failed",
                scrub_paths("; ".join(result.validation.errors))
                or "The file is not a readable supported image.",
            )
            return
        if result.warnings:
            self.banner.show_message(
                "warning",
                "Scanner warnings",
                "\n".join(scrub_paths(w) for w in result.warnings[:6]),
            )
            return
        if result.limitations:
            self.banner.show_message(
                "info",
                "Inspection limitations",
                "\n".join(scrub_paths(lim) for lim in result.limitations[:6]),
            )
            return
        self.banner.setVisible(False)

    def _render_analysis(self, result) -> None:
        clear_layout(self.analysis_body)
        analysis = result.file_analysis
        if analysis is None:
            self.analysis_card.setVisible(False)
            return
        self.analysis_card.setVisible(True)
        self.analysis_body.addWidget(
            label(
                f"{analysis.detected_format or 'Unknown'} · {analysis.mime_type or 'unknown MIME'} · "
                f"extension {'matches' if analysis.extension_matches else 'does not match'}",
                "muted",
                wrap=True,
            )
        )
        facts = []
        if analysis.bit_depth is not None:
            facts.append(f"bit depth {analysis.bit_depth}")
        if analysis.color_model or analysis.color_mode:
            facts.append(f"colour {analysis.color_model or analysis.color_mode}")
        facts.append(f"{analysis.n_frames} frame(s)")
        facts.append("ICC profile present" if analysis.has_icc_profile else "no ICC profile")
        facts.append(f"trailing bytes {analysis.trailing_data_bytes}")
        self.analysis_body.addWidget(label(" · ".join(facts), "faint", wrap=True))
        if analysis.structure_notes:
            for note in analysis.structure_notes[:6]:
                self.analysis_body.addWidget(label(f"• {scrub_paths(note)}", "muted", wrap=True))
        if analysis.findings:
            for finding in analysis.findings[:10]:
                row = QHBoxLayout()
                row.setSpacing(8)
                level = {
                    "CONFIRMED": "HIGH",
                    "SUSPICIOUS": "MEDIUM",
                    "INFORMATIONAL": "INFORMATIONAL",
                }.get(finding.kind.value, "INFORMATIONAL")
                row.addWidget(Badge(finding.kind.value.title(), level))
                row.addWidget(label(f"{finding.title}: {scrub_paths(finding.detail)}", "muted", wrap=True), 1)
                self.analysis_body.addLayout(row)
        else:
            self.analysis_body.addWidget(
                label("No structural inconsistencies were detected.", "faint")
            )

    def on_show(self) -> None:
        if hasattr(self, "metadata_panel"):
            self.metadata_panel.gps_card.refresh_geocoding_availability()

    def _open_in_cleaner(self, path: str) -> None:
        win = self.window()
        if win is None or not hasattr(win, "navigate"):
            return
        win.navigate("cleaner")
        cleaner = getattr(win, "pages", {}).get("cleaner")
        if cleaner is None:
            return
        if hasattr(cleaner, "load_file"):
            cleaner.load_file(path)
        # Carry the sensitive categories from this scan into a Custom plan.
        categories = []
        if 0 <= self._current_index < len(self.results):
            report = self.results[self._current_index].privacy_report
            if report is not None:
                categories = sorted(
                    {
                        item.category
                        for item in report.items
                        if item.is_sensitive and item.category in config.METADATA_CATEGORIES
                    }
                )
        if categories and hasattr(cleaner, "apply_categories"):
            cleaner.apply_categories(categories)

    def _set_preview(self, path: Path | str | None) -> None:
        self._preview_path = str(path) if path else None
        if not path:
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText("No preview available")
            return
        try:
            pixmap = QPixmap(str(path))
        except Exception:
            pixmap = QPixmap()
        if pixmap.isNull():
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText("Preview unavailable for this file")
            return
        target_w = max(120, self.preview_label.width() - 8)
        target_h = max(120, self.preview_label.height() - 8)
        scaled = pixmap.scaled(
            target_w,
            target_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setText("")
        self.preview_label.setPixmap(scaled)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        # Keep the results readable near the window's minimum width by trimming
        # the page gutter instead of letting the content clip.
        side = 22 if self.width() < 920 else 40
        margins = self.content.contentsMargins()
        if margins.left() != side:
            self.set_content_margins(side, 8, side, 28)
        if self._preview_path:
            self._set_preview(self._preview_path)
