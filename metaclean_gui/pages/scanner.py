"""Metadata Scanner page."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
from modules.safe_display import sanitize_text
from metaclean_gui import services
from metaclean_gui.labels import SCAN_MODE_LABELS, human_bytes
from metaclean_gui.pages.base import BasePage
from metaclean_gui.session import SessionStore
from metaclean_gui.util import (
    clear_layout,
    is_clipboard_temp_path,
    label,
    scaled_preview_pixmap,
    scrub_paths,
    themed_button,
    themed_icon_label,
)
from metaclean_gui.widgets.cards import (
    Badge,
    Banner,
    Card,
    EmptyState,
    KeyValueGrid,
    ScannerRiskSummaryCard,
    top_aligned,
)
from metaclean_gui.widgets.image_input import ImageInput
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
        self._auto_scan_user_selection = True
        self._results_stale = False
        self._aggregate_banner = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._refresh_preview_after_resize)
        self.setAcceptDrops(True)

        self.toolbar = self._build_toolbar()
        self.add(self.toolbar)

        self.banner = Banner()
        self.add(self.banner)

        self.clipboard_notice = self._build_clipboard_notice()
        self.add(self.clipboard_notice)

        self.stack = QStackedWidget()
        self.empty_state = EmptyState(
            "No scan yet",
            "Choose an image from your device, paste from the clipboard (Ctrl+V), or drag "
            "and drop files onto the image input above. Metadata is read only; the original "
            "file is never modified.",
            icon_name="scan",
            action_text="Choose image",
            action=lambda: self.choose_file(auto_scan=True),
            action_icon="folder",
        )
        self.stack.addWidget(top_aligned(self.empty_state))
        self.stack.addWidget(self._build_results())
        self.add(self.stack, 1)

        self._set_busy(False)
        self._wire_dialog_dirs()

    # ------------------------------------------------------------------
    def _build_toolbar(self) -> Card:
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label("SCAN SETUP", "eyebrow"))
        top.addStretch(1)
        self.mode_combo = QComboBox()
        for key in config.SCAN_MODES:
            self.mode_combo.addItem(SCAN_MODE_LABELS.get(key, key.title()), key)
            self.mode_combo.setItemData(
                self.mode_combo.count() - 1,
                config.SCAN_MODE_DESCRIPTIONS.get(key, ""),
                Qt.ItemDataRole.ToolTipRole,
            )
        default_mode = (
            self.settings.default_scan_mode() if self.settings is not None else "standard"
        )
        default_index = self.mode_combo.findData(default_mode)
        self.mode_combo.setCurrentIndex(default_index if default_index >= 0 else 0)
        self.mode_combo.setAccessibleName("Scan mode")
        self.mode_combo.setToolTip(
            "Choose how deeply ExifTool reads the image. Hover a mode for details."
        )
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        top.addWidget(label("Scan mode", "muted"))
        top.addWidget(self.mode_combo)

        self.scan_button = themed_button(
            "Scan", "scan", role="onPrimary", size=16, variant="primary", tooltip="Scan selected image (Ctrl+R)"
        )
        self.scan_button.clicked.connect(self.start_scan)
        top.addWidget(self.scan_button)
        card.add_layout(top)

        self.selector = ImageInput(
            "Input images",
            multi=True,
            placeholder="Type or paste an image path, then press Enter",
            hint="One or more images, scanned together",
            empty_title="Drop images here",
        )
        self.selector.paths_changed.connect(self._on_paths_changed)
        self.selector.user_selected.connect(self._on_user_selection)
        self.selector.validation_failed.connect(self._on_validation_failed)
        card.add(self.selector)

        # Backward-compatible attributes retained for existing callers.
        self.path_edit = self.selector.line_edit
        self.load_path_button = self.selector.use_path_button
        self.open_button = self.selector.choose_button
        self.paste_button = self.selector.paste_button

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

    def _build_clipboard_notice(self) -> Card:
        notice = Card(tone="alt")
        notice.setVisible(False)
        row = QHBoxLayout()
        row.setSpacing(10)
        icon = themed_icon_label("alert", 20, "warning")
        icon.setFixedSize(22, 22)
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(3)
        self._clipboard_notice_title = label(
            "Clipboard image — the original file's metadata cannot be checked",
            "sectionTitle",
            wrap=True,
        )
        self._clipboard_notice_text = label(
            "A pasted image usually contains only the visible pixels. It cannot show "
            "whether the original file still has GPS, camera, author or other hidden "
            "metadata. Choose the original image file for a complete privacy scan.",
            "muted",
            wrap=True,
        )
        self._clipboard_notice_button = themed_button(
            "Choose original file",
            "folder",
            role="muted",
            size=15,
            variant="secondary",
            tooltip="Scan the original image file stored on this device",
        )
        self._clipboard_notice_button.clicked.connect(
            lambda: self.choose_file(auto_scan=True)
        )
        column.addWidget(self._clipboard_notice_title)
        column.addWidget(self._clipboard_notice_text)
        row.addLayout(column, 1)
        row.addWidget(self._clipboard_notice_button, 0, Qt.AlignmentFlag.AlignTop)
        notice.add_layout(row)
        return notice

    def _update_clipboard_notice(self, paths: List[str]) -> None:
        clipboard_count = sum(1 for path in paths if is_clipboard_temp_path(path))
        if clipboard_count:
            self._clipboard_notice_title.setText(
                "Clipboard image — the original file's metadata cannot be checked"
            )
            self._clipboard_notice_text.setText(
                "A pasted image usually contains only the visible pixels. It cannot show "
                "whether the original file still has GPS, camera, author or other hidden "
                "metadata. Choose the original image file for a complete privacy scan."
                if clipboard_count == 1
                else "One or more selected images came from the clipboard. A pasted copy "
                "contains only pixels, so its scan cannot tell you whether the original "
                "file still has hidden metadata. Choose the original files for a complete scan."
            )
            self.clipboard_notice.setVisible(True)
        else:
            self.clipboard_notice.setVisible(False)

    def _is_clipboard_result(self, result) -> bool:
        return is_clipboard_temp_path(getattr(result, "file_path", None))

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
            "Source",
            "Format",
            "Dimensions",
            "File size",
            "Metadata engine",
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
        summary = config.SCAN_MODE_SUMMARIES.get(mode, "")
        self.mode_hint.setText(summary)
        detailed = config.SCAN_MODE_DESCRIPTIONS.get(mode, "")
        self.mode_hint.setToolTip(detailed)
        self.mode_combo.setToolTip(detailed)

    def _on_mode_changed(self) -> None:
        self._update_mode_hint()
        mode = self.mode_combo.currentData()
        if self.settings is not None and mode:
            self.settings.set_default_scan_mode(mode)
        self._mark_results_stale(
            "Scan mode changed. These results came from the previous setting."
        )

    def _on_paths_changed(self, paths: List[str]) -> None:
        # A different image is a different subject: clear the previous result.
        self._invalidate_results()
        self._update_clipboard_notice(list(paths))
        if paths:
            self.banner.setVisible(False)
        self._set_preview(paths[0] if len(paths) == 1 else None)
        self.scan_button.setEnabled(bool(paths) and not self._busy)
        self._update_empty_state()

    def _on_user_selection(self, paths: List[str]) -> None:
        if not paths or self._busy:
            return
        if self._auto_scan_user_selection:
            self.start_scan()

    def _on_validation_failed(self, title: str, message: str) -> None:
        level = (
            "warning"
            if title in ("No image selected", "Enter an image path", "No image dropped")
            else "error"
        )
        self.banner.show_message(level, title, scrub_paths(message))

    def _invalidate_results(self, reason: str = "") -> None:
        self._results_stale = False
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
            "Source",
            "Format",
            "Dimensions",
            "File size",
            "Metadata engine",
            "Scan mode",
            "Embedded tags (raw)",
        ):
            self.file_card.set_value(key, "—")
        if reason:
            self.banner.show_message("info", "Previous scan results cleared", reason)

    def _mark_results_stale(self, reason: str) -> None:
        """Keep results visible but label them as belonging to old settings."""
        if not self.results:
            return
        self._results_stale = True
        self.banner.show_message(
            "warning",
            "Results from previous settings",
            reason + " Re-run the scan to refresh them.",
            action_text="Re-run scan",
            action=self.start_scan,
        )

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
                "Choose an image, paste from the clipboard (Ctrl+V), or drag and drop files "
                "onto the image input. Metadata is read only; the original file is never modified.",
            )
            self.empty_state.set_action(
                "Choose image", lambda: self.choose_file(auto_scan=True), "folder"
            )
        # The input area above already provides the same actions, so the empty
        # state stays informational instead of presenting a second CTA.
        self.empty_state.set_action_visible(False)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.selector.set_enabled(not busy)
        self.mode_combo.setEnabled(not busy)
        self.result_combo.setEnabled(not busy)
        self.scan_button.setEnabled(not busy and bool(self.selector.paths()))
        self.scan_button.setText("Scanning…" if busy else "Scan")
        self._update_empty_state()

    def _apply_paths(self, paths: List[str], auto_scan: bool = True) -> bool:
        """Single validated entry point for Open, Paste, drag-and-drop and manual paths.

        Presentation-level validation lives in :class:`ImageInput`; this method
        reuses it instead of keeping a second copy of the rules.  The backend
        still performs its own authoritative file validation during the scan.
        """
        normalized, error, rejected = self.selector.validate_paths(
            paths, partial=self.selector.multi
        )
        if error is not None:
            title, message = error
            level = (
                "warning"
                if title in ("No image selected", "Enter an image path", "No image dropped")
                else "error"
            )
            self.banner.show_message(level, title, scrub_paths(message))
            return False

        self.banner.setVisible(False)
        # Clear the previous image's results before the new selection appears.
        self._invalidate_results()
        self.selector.set_paths(normalized)
        names = ""
        if rejected:
            names = ", ".join(sanitize_text(n, limit=120) for n in rejected[:6])
            if len(rejected) > 6:
                names += f", +{len(rejected) - 6} more"
        if auto_scan:
            self.start_scan()
        # Show the "skipped" notice after start_scan so the scan banner does
        # not hide it, and never let a scan overwrite it mid-run.
        if rejected and not self._busy:
            self.banner.show_message(
                "warning",
                "Some files were skipped",
                f"Added {len(normalized)} image(s). {len(rejected)} file(s) could not be "
                f"added and were skipped: {scrub_paths(names)}.",
            )
        return True

    def choose_file(self, auto_scan: bool = True) -> None:
        if self._busy:
            return
        previous = self._auto_scan_user_selection
        self._auto_scan_user_selection = auto_scan
        try:
            self.selector.browse()
        finally:
            self._auto_scan_user_selection = previous

    def load_paths(self, paths: List[str], auto_scan: bool = False) -> None:
        """Programmatic selection used by tests and quick actions."""
        self._apply_paths(paths, auto_scan=auto_scan)

    def load_manual_path(self) -> None:
        if self._busy:
            return
        previous = self._auto_scan_user_selection
        self._auto_scan_user_selection = True
        try:
            self.selector.load_manual_path()
        finally:
            self._auto_scan_user_selection = previous

    def open_image(self, auto_scan: bool = True) -> None:
        self.choose_file(auto_scan=auto_scan)

    def paste_image(self) -> None:
        if self._busy:
            self.banner.show_message("warning", "Scan in progress", "Wait for the current scan to finish before pasting another image.")
            return
        path = self.selector.paste_image()
        if path is None:
            if getattr(self.selector, "last_error", None) is None:
                self.banner.show_message(
                    "warning",
                    "No image in clipboard",
                    "Copy an image or take a screenshot first, then press Ctrl+V or click Paste image.",
                )
            return
        self.banner.show_message(
            "success",
            "Clipboard image imported",
            f"Saved a private temporary copy as {sanitize_text(path.name, limit=200)}. "
            "Only the visible pixels were imported: this scan cannot reveal hidden "
            "metadata from the original file. Choose the original file for a complete check.",
        )

    # ------------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        if self._busy:
            return
        mime = event.mimeData()
        if mime is not None and (mime.hasUrls() or mime.hasImage()):
            self.selector.set_drop_highlight(True)
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:  # type: ignore[override]
        self.selector.set_drop_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # type: ignore[override]
        self.selector.set_drop_highlight(False)
        if self._busy:
            return
        if self.selector.handle_drop(event):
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
        self._results_stale = False
        self._aggregate_banner = False
        self._invalidate_results()
        self._set_busy(True)
        runner = TaskRunner(
            lambda progress, _file_progress: services.scan_many(
                paths, mode, progress, cancel_event=runner.cancel_event
            ),
            self,
        )
        self.runner = runner
        self.runner.progress.connect(self.controller.update)
        self.runner.finished.connect(self._on_scan_finished)
        self.runner.failed.connect(self._on_scan_failed)
        self.runner.start()
        if hasattr(self.window(), "set_cancel_runner"):
            self.window().set_cancel_runner(runner)

    def _on_scan_finished(self, results) -> None:
        self._set_busy(False)
        self.results = list(results or [])
        self._results_stale = False
        self._aggregate_banner = True
        for result in self.results:
            self.session.record_scan(result)
        if not self.results:
            self.controller.end("Scan returned no results", "warning")
            self.banner.show_message("warning", "No results", "The scan returned no results.")
            return

        # M1: count what actually happened.  A scan that rejected every file is
        # not a success, even if the backend returned result objects for them.
        scanned = [r for r in self.results if r.validation.is_valid and r.privacy_report]
        rejected = [r for r in self.results if not r.validation.is_valid]
        unreadable = [
            r for r in self.results if r.validation.is_valid and not r.privacy_report
        ]
        failed_count = len(rejected) + len(unreadable)
        total = len(self.results)

        if not scanned:
            self.controller.end(
                f"Scan failed — 0 of {total} image(s) could be read", "error"
            )
            self.banner.show_message(
                "error",
                "No image could be scanned",
                f"All {total} rejected or unreadable image(s) were skipped. "
                "Choose readable JPEG, PNG, WebP, TIFF or BMP files and try again.",
            )
            self._populate_results()
            return

        if failed_count:
            self.controller.end(
                f"Scanned {len(scanned)} of {total} image(s) — {failed_count} rejected",
                "warning",
            )
            self.banner.show_message(
                "warning",
                "Scanned with rejected files",
                f"Scanned {len(scanned)} of {total} image(s). "
                f"Rejected {len(rejected)} and unreadable {len(unreadable)} "
                "file(s) are listed with their reason. "
                "Metadata was read without modifying any original file.",
            )
        else:
            self.controller.end(f"Scanned {len(scanned)} image(s)", "success")
            self.banner.show_message(
                "success",
                "Scan complete",
                "Metadata was read without modifying any original file."
                if len(scanned) > 1
                else "Metadata was read without modifying the original file.",
            )
        self._populate_results()

    def _populate_results(self) -> None:
        self.result_combo.blockSignals(True)
        self.result_combo.clear()
        for index, result in enumerate(self.results):
            name = sanitize_text(Path(result.file_path).name, limit=200)
            if not result.validation.is_valid:
                status = "rejected"
            elif not result.privacy_report:
                status = "unreadable"
            else:
                status = f"{result.privacy_report.overall_risk.value.lower()} risk"
            self.result_combo.addItem(f"{name} — {status}", index)
        self.result_combo.blockSignals(False)
        # Show valid results before rejected/unreadable ones.
        first_valid = next(
            (
                i
                for i, r in enumerate(self.results)
                if r.validation.is_valid and r.privacy_report
            ),
            0,
        )
        self.result_combo.setVisible(len(self.results) > 1)
        self.showing_label.setVisible(len(self.results) > 1)
        self.result_combo.setCurrentIndex(first_valid)
        self.stack.setCurrentIndex(1)
        self._select_result(first_valid)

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
        self.file_card.set_value("Filename", sanitize_text(result.file_path.name, limit=300))
        self.file_card.set_value(
            "Source",
            "Clipboard image — pixels only"
            if self._is_clipboard_result(result)
            else "Image file",
        )
        self.file_card.set_value("Format", sanitize_text(validation.format_name or "Unknown", limit=120))
        dims = (
            f"{validation.dimensions[0]} × {validation.dimensions[1]}"
            if validation.dimensions else "—"
        )
        self.file_card.set_value("Dimensions", dims)
        self.file_card.set_value("File size", human_bytes(validation.file_size))
        self.file_card.set_value(
            "Metadata engine",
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
        # Never let a per-result banner replace the aggregate outcome banner
        # produced at the end of the whole scan (see `_on_scan_finished`).
        if self._aggregate_banner:
            return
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
            target_w = max(120, self.preview_label.width() - 8)
            target_h = max(120, self.preview_label.height() - 8)
            pixmap = scaled_preview_pixmap(path, target_w, target_h)
        except Exception:
            pixmap = QPixmap()
        if pixmap.isNull():
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText("Preview unavailable for this file")
            return
        self.preview_label.setText("")
        self.preview_label.setPixmap(pixmap)

    def _refresh_preview_after_resize(self) -> None:
        if self._preview_path:
            self._set_preview(self._preview_path)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        # Keep the results readable near the window's minimum width by trimming
        # the page gutter instead of letting the content clip.
        side = 22 if self.width() < 920 else 40
        margins = self.content.contentsMargins()
        if margins.left() != side:
            self.set_content_margins(side, 8, side, 28)
        # H8: debounce preview re-decoding during a resize drag so a resize
        # never queues a decode per pixel.  The cached thumbnail is reused.
        if self._preview_path:
            self._preview_timer.start(90)
