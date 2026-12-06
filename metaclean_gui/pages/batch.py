"""Batch processing page."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from modules.batch_queue import BatchQueue, BatchQueueError, default_queue_path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QSpinBox,
    QTableView,
    QVBoxLayout,
    QWidget,
)

import config
from modules.metadata_verifier import VerificationOutcome
from metaclean_gui import services, settings as settings_mod, theme
from metaclean_gui.labels import category_label, human_bytes, risk_label
from metaclean_gui.pages.base import BasePage
from metaclean_gui.session import SessionStore
from metaclean_gui.util import (
    ask_confirm,
    clear_layout,
    label,
    themed_button,
)
from metaclean_gui.widgets.cards import (
    Badge,
    Banner,
    Card,
    EmptyState,
    SectionHeader,
    StatCard,
)
from metaclean_gui.widgets.file_selector import PathSelector
from metaclean_gui.workers import OperationController, TaskRunner


class BatchTableModel(QAbstractTableModel):
    HEADERS = ("File", "Status", "Risk", "Score", "Outcome", "Original", "Cleaned", "Notes")

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: List[Dict[str, Any]] = []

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
            return {
                0: row.get("file", "—"),
                1: row.get("status", "—"),
                2: risk_label(row.get("risk", "—")),
                3: str(row.get("score", 0)),
                4: row.get("outcome", "—"),
                5: human_bytes(row.get("original_size", 0)),
                6: human_bytes(row.get("cleaned_size", 0)),
                7: row.get("error") or ("Duplicate" if row.get("duplicate") else "—"),
            }.get(column, "")
        if role == Qt.ItemDataRole.TextAlignmentRole and column in (2, 3, 5, 6):
            return int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.ForegroundRole and column == 1:
            status = str(row.get("status", ""))
            if status in ("Verified clean", "Scanned"):
                return QColor(theme.current_theme().success)
            if status == "Failed":
                return QColor(theme.current_theme().danger)
            if status == "Needs review":
                return QColor(theme.current_theme().warning)
            if status == "Skipped":
                return QColor(theme.current_theme().faint)
            return QColor(theme.current_theme().warning)
        if role == Qt.ItemDataRole.FontRole and column == 1:
            font = QFont()
            font.setBold(True)
            return font
        if role == Qt.ItemDataRole.ToolTipRole:
            return None
        return None

    def append(self, row: Dict[str, Any]) -> None:
        self.beginInsertRows(QModelIndex(), len(self._rows), len(self._rows))
        self._rows.append(dict(row))
        self.endInsertRows()

    def clear(self) -> None:
        self.beginResetModel()
        self._rows.clear()
        self.endResetModel()

    def rows(self) -> List[Dict[str, Any]]:
        return list(self._rows)

    def sort_needing_review_first(self) -> None:
        """Put failed and needs-review files at the top of the table."""
        priority = {
            "Failed": 0,
            "Incomplete": 1,
            "Needs review": 2,
            "Processed": 3,
            "Scanned": 3,
            "Verified clean": 4,
            "Skipped": 5,
        }
        if not self._rows:
            return
        ordered = sorted(
            enumerate(self._rows),
            key=lambda pair: (priority.get(str(pair[1].get("status", "")), 3), pair[0]),
        )
        self.beginResetModel()
        self._rows = [row for _index, row in ordered]
        self.endResetModel()


class BatchPage(BasePage):
    title = "Batch Processing"
    subtitle = "Scan or sanitize a directory with per-file isolation and progress"

    def __init__(
        self,
        session: SessionStore,
        controller: OperationController,
        settings: settings_mod.Settings,
        *,
        confirmer=ask_confirm,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.controller = controller
        self.settings = settings
        self.confirmer = confirmer
        self.runner: Optional[TaskRunner] = None
        self.export_runner: Optional[TaskRunner] = None
        self._busy = False
        self._summary = None
        self._custom_boxes: Dict[str, QCheckBox] = {}
        self._report_manual = False
        self._ready = False
        self._cancel_event: Optional[threading.Event] = None
        self._queue: Optional[BatchQueue] = None
        self._results_stale = False

        self.toolbar = self._build_toolbar()
        self.add(self.toolbar)
        self.banner = Banner()
        self.add(self.banner)

        self.empty_state = EmptyState(
            "No batch started",
            "Choose an input directory. Scan-only is the default: it writes no cleaned files. "
            "Cleaning requires a separate output directory.",
            icon_name="batch",
            action_text="Choose input directory",
            action=lambda: self.input_selector.browse(),
            action_icon="folder",
        )
        self.add(self.empty_state)

        self.progress_card = Card(tone="alt")
        self.progress_card.setVisible(False)
        progress_top = QHBoxLayout()
        progress_top.setSpacing(10)
        progress_top.addWidget(label("BATCH PROGRESS", "eyebrow"))
        progress_top.addStretch(1)
        self.progress_detail = label("", "faint")
        progress_top.addWidget(self.progress_detail)
        self.progress_card.add_layout(progress_top)
        self.progress_label = label("Waiting to start…", "muted")
        self.progress_card.add(self.progress_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_card.add(self.progress_bar)
        self.add(self.progress_card)

        self.summary_card = Card()
        self.summary_card.setVisible(False)
        self.summary_body = QVBoxLayout()
        self.summary_body.setContentsMargins(0, 0, 0, 0)
        self.summary_body.setSpacing(12)
        self.summary_card.add_layout(self.summary_body)
        self.add(self.summary_card)

        self.table_card = Card()
        self.table_card.setVisible(False)
        table_header = QHBoxLayout()
        table_header.addWidget(label("PER-FILE RESULTS", "eyebrow"), 1)
        self.table_count = label("", "faint")
        table_header.addWidget(self.table_count)
        self.table_card.add_layout(table_header)
        self.table = QTableView()
        self.table_model = BatchTableModel(self)
        self.table.setModel(self.table_model)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(240)
        self.table_card.add(self.table, 1)
        self.add(self.table_card)

        self.report_card = Card(tone="alt")
        self.report_card.setVisible(False)
        self.report_card.body.addWidget(label("EXPORT BATCH SUMMARY", "eyebrow"))
        report_row = QHBoxLayout()
        report_row.setSpacing(8)
        report_row.addWidget(label("Format", "muted"))
        self.format_combo = QComboBox()
        self.format_combo.addItem("CSV", "csv")
        self.format_combo.addItem("JSON", "json")
        self.format_combo.addItem("HTML", "html")
        self.format_combo.currentIndexChanged.connect(self._on_report_format_changed)
        report_row.addWidget(self.format_combo)
        self.redact_check = QCheckBox("Redact values and paths")
        self.redact_check.setChecked(True)
        report_row.addWidget(self.redact_check)
        report_row.addStretch(1)
        self.report_card.add_layout(report_row)
        self.report_selector = PathSelector(
            "Summary file",
            mode="save_file",
            placeholder="Choose where to write the batch summary",
            hint="Redacted by default",
            file_filter="CSV (*.csv);;JSON (*.json);;HTML (*.html);;All files (*)",
        )
        self.report_selector.line_edit.textEdited.connect(self._mark_report_manual)
        self.report_selector.user_selected.connect(self._mark_report_manual)
        self.report_selector.paths_changed.connect(self._on_report_paths_changed)
        self.report_card.add(self.report_selector)
        export_row = QHBoxLayout()
        export_row.addStretch(1)
        self.export_button = themed_button(
            "Export summary", "reports", role="text", size=16
        )
        self.export_button.clicked.connect(self.start_export)
        export_row.addWidget(self.export_button)
        self.report_card.add_layout(export_row)
        self.add(self.report_card)
        self.add_stretch(1)

        self._on_scan_only_toggled(True)
        self._refresh_profile()
        self._set_busy(False)
        self.recursive_check.toggled.connect(self._on_job_option_changed)
        self.skip_duplicates_check.toggled.connect(self._on_job_option_changed)
        self.follow_symlinks_check.toggled.connect(self._on_job_option_changed)
        self.resume_check.toggled.connect(self._on_job_option_changed)
        self.max_files_spin.valueChanged.connect(self._on_job_option_changed)
        self._wire_dialog_dirs()
        self._ready = True

    # ------------------------------------------------------------------
    def _build_toolbar(self) -> Card:
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(label("BATCH JOB", "eyebrow"))
        top.addStretch(1)
        self.cancel_button = themed_button(
            "Cancel batch", "close", role="muted", size=15, variant="ghost"
        )
        self.cancel_button.setEnabled(False)
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(self.cancel_batch)
        top.addWidget(self.cancel_button)
        self.start_button = themed_button(
            "Start batch", "batch", role="onPrimary", size=16, variant="primary"
        )
        self.start_button.clicked.connect(self.start_batch)
        top.addWidget(self.start_button)
        card.add_layout(top)

        self.input_selector = PathSelector(
            "Input directory",
            mode="directory",
            placeholder="Select a directory containing images",
        )
        self.input_selector.paths_changed.connect(self._on_input_paths_changed)
        card.add(self.input_selector)

        self.output_selector = PathSelector(
            "Output directory",
            mode="directory",
            placeholder="Required when cleaning",
            hint="Must differ from input",
        )
        self.output_selector.paths_changed.connect(self._on_output_paths_changed)
        card.add(self.output_selector)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(14)
        self.scan_only_check = QCheckBox("Scan only — write no files")
        self.scan_only_check.setChecked(True)
        self.scan_only_check.toggled.connect(self._on_scan_only_toggled)
        mode_row.addWidget(self.scan_only_check)
        self.recursive_check = QCheckBox("Recursive")
        mode_row.addWidget(self.recursive_check)
        self.skip_duplicates_check = QCheckBox("Skip SHA-256 duplicates")
        mode_row.addWidget(self.skip_duplicates_check)
        self.follow_symlinks_check = QCheckBox("Follow symlinks")
        self.follow_symlinks_check.setToolTip(
            "Symlinks are skipped by default. Following them can pull files from outside the selected directory."
        )
        mode_row.addWidget(self.follow_symlinks_check)
        mode_row.addStretch(1)
        card.add_layout(mode_row)

        self.resume_check = QCheckBox("Resume completed files (local queue)")
        self.resume_check.setToolTip(
            "Skips files whose current path, size and modification time already completed. "
            f"The local queue is stored at {default_queue_path()}. No metadata is stored."
        )
        card.add(self.resume_check)

        options_row = QHBoxLayout()
        options_row.setSpacing(10)
        options_row.addWidget(label("Profile", "muted"))
        self.profile_combo = QComboBox()
        for key, name in services.profile_choices():
            self.profile_combo.addItem(name, key)
        maximum_index = self.profile_combo.findData("maximum")
        if maximum_index >= 0:
            self.profile_combo.setCurrentIndex(maximum_index)
        self.profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        options_row.addWidget(self.profile_combo, 1)
        options_row.addWidget(label("Max files", "muted"))
        self.max_files_spin = QSpinBox()
        self.max_files_spin.setRange(0, config.MAX_BATCH_FILES_CEILING)
        self.max_files_spin.setSpecialValueText(f"Default ({config.MAX_BATCH_FILES:,})")
        self.max_files_spin.setValue(0)
        self.max_files_spin.setToolTip(
            f"0 uses the configured default. The hard ceiling is {config.MAX_BATCH_FILES_CEILING:,}."
        )
        options_row.addWidget(self.max_files_spin)
        card.add_layout(options_row)

        self.custom_card = QFrame()
        self.custom_card.setProperty("card", True)
        self.custom_card.setProperty("tone", "soft")
        custom_layout = QVBoxLayout(self.custom_card)
        custom_layout.setContentsMargins(12, 10, 12, 10)
        custom_layout.setSpacing(7)
        custom_layout.addWidget(label("Custom categories to remove", "statLabel"))
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(5)
        for index, key in enumerate(services.categories_for_display()):
            box = QCheckBox(category_label(key))
            box.setToolTip(
                str(config.METADATA_CATEGORIES.get(key, {}).get("description", ""))
            )
            box.toggled.connect(self._on_job_option_changed)
            self._custom_boxes[key] = box
            grid.addWidget(box, index // 2, index % 2)
        custom_layout.addLayout(grid)
        self.custom_card.setVisible(False)
        card.add(self.custom_card)

        self.symlink_note = label(
            "Symlinks are skipped by default. The output directory is excluded from discovery. "
            "One corrupt file never aborts the batch.",
            "faint",
            wrap=True,
        )
        card.add(self.symlink_note)
        card.add(
            label(
                "Cancel stops the batch after the current file finishes its atomic write, so "
                "no output is ever left half-written. The window stays responsive and closing "
                "waits for the active worker instead of terminating it unsafely.",
                "faint",
                wrap=True,
            )
        )
        return card

    # ------------------------------------------------------------------
    def _on_scan_only_toggled(self, checked: bool) -> None:
        self.output_selector.setEnabled(not checked)
        self.profile_combo.setEnabled(not checked)
        self._refresh_profile()
        self._update_buttons()
        self._update_empty_state()
        self._mark_results_stale(
            "Batch settings changed. These results came from the previous options."
        )

    def _on_input_paths_changed(self, _paths) -> None:
        self._update_buttons()
        self._invalidate_results("The input directory changed. Run a new batch to refresh results.")
        self._update_empty_state()

    def _on_output_paths_changed(self, _paths) -> None:
        self._update_buttons()
        self._invalidate_results("The output directory changed. Run a new batch to refresh results.")
        self._update_empty_state()

    def _on_profile_changed(self) -> None:
        self._refresh_profile()
        self._mark_results_stale(
            "The cleaning profile changed. These results came from the previous profile."
        )

    def _on_job_option_changed(self, *_args) -> None:
        self._mark_results_stale(
            "Batch options changed. These results came from the previous settings."
        )

    def refresh_profiles(self) -> None:
        """Rebuilds the profile list after presets were added or removed."""
        current = self.profile_combo.currentData()
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for key, name in services.profile_choices():
            self.profile_combo.addItem(name, key)
        index = self.profile_combo.findData(current)
        if index < 0:
            index = self.profile_combo.findData("maximum")
        self.profile_combo.setCurrentIndex(index if index >= 0 else 0)
        self.profile_combo.blockSignals(False)
        self._refresh_profile()

    def _refresh_profile(self) -> None:
        scan_only = self.scan_only_check.isChecked()
        self.custom_card.setVisible(
            not scan_only and self.profile_combo.currentData() == "custom"
        )
        self._update_buttons()

    def _selected_categories(self) -> List[str]:
        profile_key = str(self.profile_combo.currentData() or "maximum")
        if profile_key == "custom":
            return [key for key, box in self._custom_boxes.items() if box.isChecked()]
        profile = services.profile_details(profile_key)
        return list(profile.categories) if profile is not None else []

    def _update_buttons(self) -> None:
        ok = bool(self.input_selector.path())
        if not self.scan_only_check.isChecked():
            ok = ok and bool(self.output_selector.path())
            if self.profile_combo.currentData() == "custom":
                ok = ok and bool(self._selected_categories())
        self.start_button.setEnabled(ok and not self._busy)
        self._update_export_button()

    def _update_export_button(self) -> None:
        self.export_button.setEnabled(
            self._summary is not None
            and bool(self.report_selector.path())
            and not self._busy
            and not (self.export_runner is not None and self.export_runner.is_running)
        )

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.input_selector.set_enabled(not busy)
        self.output_selector.set_enabled(not busy and not self.scan_only_check.isChecked())
        self.scan_only_check.setEnabled(not busy)
        self.recursive_check.setEnabled(not busy)
        self.skip_duplicates_check.setEnabled(not busy)
        self.follow_symlinks_check.setEnabled(not busy)
        self.resume_check.setEnabled(not busy)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        self.cancel_button.setText("Cancel batch")
        self.profile_combo.setEnabled(not busy and not self.scan_only_check.isChecked())
        self.max_files_spin.setEnabled(not busy)
        for box in self._custom_boxes.values():
            box.setEnabled(not busy)
        self.start_button.setText("Processing…" if busy else "Start batch")
        self.start_button.setEnabled(not busy and bool(self.input_selector.path()))
        if not busy and not self.scan_only_check.isChecked():
            self._update_buttons()
        self._update_export_button()
        self._update_empty_state()

    def _invalidate_results(self, reason: str = "") -> None:
        self._results_stale = False
        if not self._ready:
            return
        had_results = self._summary is not None or self.table_model.rowCount() > 0
        if not had_results:
            return
        self._summary = None
        clear_layout(self.summary_body)
        self.summary_card.setVisible(False)
        self.table_model.clear()
        self.table_card.setVisible(False)
        self.report_card.setVisible(False)
        self.progress_card.setVisible(False)
        self.empty_state.setVisible(True)
        self._update_export_button()
        self._update_empty_state()
        if reason:
            self.banner.show_message("info", "Previous batch results cleared", reason)

    def _mark_results_stale(self, reason: str) -> None:
        """Keep the last batch summary visible but label it as old."""
        if not self._ready:
            return
        if self._summary is None and self.table_model.rowCount() == 0:
            return
        self._results_stale = True
        self.banner.show_message(
            "warning",
            "Results from previous settings",
            reason + " Run a new batch to refresh the results.",
            action_text="Re-run batch",
            action=self.start_batch,
        )

    def _update_empty_state(self) -> None:
        if self._summary is not None or self.table_model.rowCount() > 0:
            self.empty_state.setVisible(False)
            return
        if self._busy:
            # The dedicated progress card carries the running state here.
            self.empty_state.setVisible(False)
            return
        self.empty_state.setVisible(True)
        if self.input_selector.path():
            if self.scan_only_check.isChecked():
                self.empty_state.set_content(
                    "Ready to scan",
                    "Scan-only is enabled, so no files will be written. Run the batch to inspect "
                    "the selected directory.",
                )
            else:
                self.empty_state.set_content(
                    "Ready to clean",
                    "Cleaning writes sanitized copies to the output directory. The input "
                    "directory is never modified.",
                )
            self.empty_state.set_action("Start batch", self.start_batch, "batch")
        else:
            self.empty_state.set_content(
                "No batch started",
                "Choose an input directory. Scan-only is the default: it writes no cleaned "
                "files. Cleaning requires a separate output directory.",
            )
            self.empty_state.set_action(
                "Choose input directory", self.input_selector.browse, "folder"
            )
        self.empty_state.set_action_visible(True)

    # ------------------------------------------------------------------
    def load_input(self, path: str) -> None:
        self.input_selector.set_path(path)

    def choose_input(self) -> None:
        if not self._busy:
            self.input_selector.browse()

    def start_batch(self) -> None:
        if self._busy:
            return
        input_dir = self.input_selector.path()
        scan_only = self.scan_only_check.isChecked()
        output_dir = self.output_selector.path()
        if not input_dir:
            self.banner.show_message("warning", "No input directory", "Choose a directory to process.")
            return
        if not scan_only and not output_dir:
            self.banner.show_message("warning", "No output directory", "Cleaning requires a separate output directory.")
            return
        if not scan_only and input_dir == output_dir:
            self.banner.show_message(
                "error",
                "Invalid directories",
                "The output directory must differ from the input directory.",
            )
            return
        profile_key = str(self.profile_combo.currentData() or "maximum")
        categories = self._selected_categories() if not scan_only else "all"
        if not scan_only and profile_key == "custom" and not categories:
            self.banner.show_message(
                "warning", "No categories selected", "Choose at least one custom category."
            )
            return
        max_files = self.max_files_spin.value() or None
        if max_files is not None and max_files > config.MAX_BATCH_FILES_CEILING:
            self.banner.show_message(
                "error",
                "Limit too large",
                f"The hard ceiling is {config.MAX_BATCH_FILES_CEILING:,} files.",
            )
            return

        recursive = self.recursive_check.isChecked()
        skip_duplicates = self.skip_duplicates_check.isChecked()
        follow_symlinks = self.follow_symlinks_check.isChecked()

        if not scan_only:
            profile = services.profile_details(profile_key)
            details = [
                f"Profile: {profile.name if profile else profile_key}",
                f"Input: {input_dir}",
                f"Output: {output_dir}",
                "The input directory is never modified.",
                "Existing files in the output directory may be replaced only after validation.",
            ]
            if not self.recursive_check.isChecked():
                details.append("Only the top level of the input directory will be processed.")
            if follow_symlinks:
                details.append("Symlinks will be followed (advanced, explicit opt-in).")
            confirmed = self.confirmer(
                self,
                "Confirm batch cleaning",
                f"Sanitize images in “{Path(input_dir).name}”?",
                details="\n".join(details),
                confirm_text="Start batch",
                cancel_text="Cancel",
                danger=True,
            )
            if not confirmed:
                return

        queue = None
        if self.resume_check.isChecked():
            try:
                queue = BatchQueue().load()
            except BatchQueueError as exc:
                self.banner.show_message(
                    "error",
                    "Queue cannot be read",
                    f"{exc} Delete the queue file or disable resume to start a new batch.",
                )
                return
        self._queue = queue
        self._cancel_event = threading.Event()

        if not self.controller.begin("Starting batch…"):
            return
        self.banner.setVisible(False)
        self.empty_state.setVisible(False)
        self.summary_card.setVisible(False)
        self.report_card.setVisible(False)
        self._summary = None
        self._results_stale = False
        self.table_model.clear()
        self.table_card.setVisible(True)
        self.progress_card.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.progress_label.setText("Discovering images…")
        self.progress_detail.setText("")
        self._set_busy(True)

        scan_mode = self.settings.default_scan_mode()

        def work(progress, file_progress):
            return services.run_batch(
                input_dir=input_dir,
                output_dir=output_dir if not scan_only else None,
                categories=categories,
                overwrite=True,
                recursive=recursive,
                scan_only=scan_only,
                skip_duplicates=skip_duplicates,
                follow_symlinks=follow_symlinks,
                scan_mode=scan_mode,
                profile=profile_key if not scan_only else None,
                max_files=max_files,
                progress=progress,
                file_progress=file_progress,
                cancel_event=self._cancel_event,
                queue=self._queue,
            )

        self.runner = TaskRunner(work, self)
        # Share the batch's cancel event so both the in-page Cancel button and
        # the global status-bar Cancel stop at the same safe checkpoint.
        self.runner.share_cancel_event(self._cancel_event)
        self.runner.progress.connect(self._on_progress)
        self.runner.file_progress.connect(self._on_file_progress)
        self.runner.finished.connect(self._on_finished)
        self.runner.failed.connect(self._on_failed)
        self.runner.start()
        if hasattr(self.window(), "set_cancel_runner"):
            self.window().set_cancel_runner(self.runner)

    def cancel_batch(self) -> None:
        """Requests cooperative cancellation at the next safe checkpoint."""
        if not self._busy or self._cancel_event is None:
            return
        self._cancel_event.set()
        self.cancel_button.setEnabled(False)
        self.cancel_button.setText("Cancelling after current file…")
        self.progress_label.setText("Cancellation requested. Finishing the current file safely…")

    def _on_progress(self, current: int, total: int, message: str) -> None:
        self.controller.update(current, total, message)
        self.progress_bar.setRange(0, max(1, total))
        self.progress_bar.setValue(min(current, total))
        self.progress_label.setText(message)
        self.progress_detail.setText(f"{current} / {total}")

    def _on_file_progress(self, payload: dict) -> None:
        self.table_model.append(payload)
        self.table_count.setText(f"{len(self.table_model.rows())} file(s)")

    def _on_finished(self, summary) -> None:
        self._summary = summary
        self._results_stale = False
        action = "Batch scan" if summary.scan_only else "Batch clean"
        self.session.record_batch(summary, action)
        self._set_busy(False)
        self.progress_card.setVisible(False)
        self.table_model.sort_needing_review_first()
        self._render_summary(summary)
        skipped = (
            summary.skipped_duplicates
            + summary.skipped_symlinks
            + summary.skipped_queue
        )
        needs_review = services.batch_needs_review_count(summary)
        applicable = sum(
            1
            for item in summary.file_results
            if not item.skipped and item.removal_status == "COMPLETED"
        )
        if summary.cancelled:
            self.controller.end("Batch cancelled", "warning")
            self.banner.show_message(
                "warning",
                "Batch cancelled safely",
                f"Verified clean: {summary.verified_clean_count}. "
                f"Needs review: {needs_review}. "
                f"Failed: {summary.failure_count}. "
                f"Skipped: {skipped} (duplicates {summary.skipped_duplicates}, "
                f"symlinks {summary.skipped_symlinks}, already completed {summary.skipped_queue}). "
                f"Not started because of the cancellation: {summary.cancelled_count}. "
                "Cancellation happens between files, so no output was left half-written; "
                "completed results were kept.",
            )
        elif summary.failure_count:
            self.controller.end(f"Batch finished with {summary.failure_count} failure(s)", "warning")
            self.banner.show_message(
                "warning",
                "Batch finished with failures",
                f"Verified clean: {summary.verified_clean_count}. "
                f"Needs review: {needs_review}. Failed: {summary.failure_count}. "
                f"Skipped: {skipped}. Review the per-file table; failed and "
                "needs-review files are listed first.",
            )
        elif not summary.scan_only and needs_review:
            self.controller.end("Batch finished — review required", "warning")
            self.banner.show_message(
                "warning",
                "Batch complete — review required",
                f"Verified clean: {summary.verified_clean_count} of {applicable} "
                f"cleaned file(s). Needs review: {needs_review}. "
                "These files were processed, but independent verification did not "
                "confirm them as clean. Review the table before sharing the output.",
            )
        elif not summary.scan_only and applicable == 0:
            self.controller.end("Batch finished — nothing verified", "warning")
            self.banner.show_message(
                "warning",
                "No cleaned files were verified",
                "No applicable cleaned output was produced, so the batch cannot be "
                f"reported as verified clean. Failed: {summary.failure_count}. "
                f"Skipped: {skipped}.",
            )
        elif not summary.scan_only and summary.verified_clean_count < applicable:
            self.controller.end("Batch finished — verification incomplete", "warning")
            self.banner.show_message(
                "warning",
                "Batch complete — verification incomplete",
                f"Verified clean: {summary.verified_clean_count} of {applicable} "
                f"cleaned file(s). Needs review: {needs_review}. "
                "Only files confirmed by the backend are labelled verified clean.",
            )
        else:
            self.controller.end("Batch finished", "success")
            suffix = f" · {skipped} skipped" if skipped else ""
            if summary.scan_only:
                self.banner.show_message(
                    "success",
                    "Batch scan complete",
                    f"Scanned {summary.success_count} of {summary.total_found} "
                    f"discovered file(s){suffix}. No files were written.",
                )
            else:
                self.banner.show_message(
                    "success",
                    "Batch complete and verified clean",
                    f"Verified clean: {summary.verified_clean_count} of {applicable} "
                    f"cleaned file(s){suffix}. Every applicable output passed "
                    "independent verification.",
                )
        self._suggest_report_path()
        self.report_card.setVisible(self._summary is not None)

    def _on_failed(self, message: str) -> None:
        self._set_busy(False)
        self.progress_card.setVisible(False)
        self.controller.end("Batch failed", "error")
        self.banner.show_message("error", "Batch failed", message)
        if self.table_model.rowCount() == 0:
            self.empty_state.setVisible(True)
        self._update_empty_state()

    # ------------------------------------------------------------------
    def _render_summary(self, summary) -> None:
        clear_layout(self.summary_body)
        self.summary_card.setVisible(True)
        self.summary_body.addWidget(label("BATCH SUMMARY", "eyebrow"))
        needs_review = services.batch_needs_review_count(summary)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        cards = [
            ("Discovered", str(summary.total_found), "images found (symlinks excluded)", "batch"),
            ("Processed", str(summary.processed_count), "attempted: succeeded + failed", "check"),
            ("Verified clean", str(summary.verified_clean_count), "backend-confirmed only", "shield"),
            ("Needs review", str(needs_review), "processed but not verified clean", "alert"),
            ("Failed", str(summary.failure_count), "isolated failures", "error"),
            (
                "Skipped",
                str(summary.skipped_duplicates + summary.skipped_symlinks + summary.skipped_queue),
                f"duplicates {summary.skipped_duplicates} · symlinks {summary.skipped_symlinks}"
                + (f" · queue {summary.skipped_queue}" if summary.skipped_queue else ""),
                "filter",
            ),
            ("Sensitive remains", str(summary.sensitive_remaining_count), "needs review", "alert"),
            ("Partially cleaned", str(summary.partially_cleaned_count), "review required", "clean"),
            ("Bytes stripped", human_bytes(summary.total_bytes_saved), "total", "clean"),
        ]
        if summary.cancelled:
            cards.append(
                (
                    "Not started",
                    str(summary.cancelled_count),
                    "cancelled between files",
                    "alert",
                )
            )
        for index, (title, value, hint, icon_name) in enumerate(cards):
            card = StatCard(title, value, hint, icon_name)
            grid.addWidget(card, index // 3, index % 3)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        self.summary_body.addLayout(grid)
        self.summary_body.addWidget(
            label(
                f"Verification failed: {summary.verification_failed_count} · "
                f"Scanned tags: {summary.total_tags} "
                f"(sensitive: {summary.total_sensitive_tags}) · "
                f"Skipped symlinks: {summary.skipped_symlinks} · "
                f"Skipped duplicates: {summary.skipped_duplicates} · "
                f"Skipped by queue: {summary.skipped_queue} · "
                f"Not started (cancelled): {summary.cancelled_count}",
                "muted",
                wrap=True,
            )
        )
        self.table_card.setVisible(self.table_model.rowCount() > 0)

    def _suggest_report_path(self) -> None:
        if not self._summary or self._report_manual:
            return
        fmt = self.format_combo.currentData() or "csv"
        base = self.settings.default_output_dir()
        if not base and self.output_selector.path():
            base = self.output_selector.path()
        directory = Path(base) if base else Path.cwd()
        self.report_selector.set_path(str(directory / f"batch_summary.{fmt}"))

    def _mark_report_manual(self, _value) -> None:
        self._report_manual = True

    def _on_report_paths_changed(self, paths) -> None:
        if not paths:
            self._report_manual = False
        self._update_export_button()

    def _on_report_format_changed(self) -> None:
        if not self._report_manual and self._summary is not None:
            self.report_selector.clear()
            self._suggest_report_path()

    # ------------------------------------------------------------------
    def start_export(self) -> None:
        if self._summary is None or self._busy:
            return
        output_path = self.report_selector.path()
        if not output_path:
            self.banner.show_message("warning", "No summary path", "Choose where to write the report.")
            return
        report_format = self.format_combo.currentData() or "csv"
        redact = self.redact_check.isChecked()
        if not redact:
            confirmed = self.confirmer(
                self,
                "Export unredacted batch summary",
                "This report will contain file names, output paths and per-file notes.",
                details="Metadata values are still subject to the report’s own redaction policy. Share it only with people you trust.",
                confirm_text="Export unredacted",
                cancel_text="Cancel",
                danger=True,
            )
            if not confirmed:
                return
        if not self.controller.begin("Exporting batch summary…"):
            return
        self._set_busy(True)
        summary = self._summary

        def work(progress, _file_progress):
            progress(1, 1, "Writing the batch summary…")
            return services.export_batch_summary(
                summary, output_path, report_format, redact=redact
            )

        self.export_runner = TaskRunner(work, self)
        self.export_runner.progress.connect(self.controller.update)
        self.export_runner.finished.connect(self._on_export_finished)
        self.export_runner.failed.connect(self._on_export_failed)
        self.export_runner.start()

    def _on_export_finished(self, path) -> None:
        self._set_busy(False)
        self.session.record_report(self.format_combo.currentData() or "csv")
        self.controller.end("Batch summary exported", "success")
        self.banner.show_message(
            "success", "Batch summary written", f"Saved {Path(path).name}."
        )

    def _on_export_failed(self, message: str) -> None:
        self._set_busy(False)
        self.controller.end("Export failed", "error")
        self.banner.show_message("error", "Export failed", message)
