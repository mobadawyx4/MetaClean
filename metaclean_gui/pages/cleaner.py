"""Privacy Cleaner page."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

import config
from modules.cleaning_plan import build_cleaning_plan
from modules.metadata_verifier import VerificationOutcome
from modules.safe_display import sanitize_text
from metaclean_gui import services, settings as settings_mod
from metaclean_gui.labels import (
    category_label,
    human_bytes,
    outcome_badge_level,
    outcome_headline,
    outcome_is_verified_clean,
)
from metaclean_gui.pages.base import BasePage
from metaclean_gui.session import SessionStore
from metaclean_gui.util import (
    ask_confirm,
    basename,
    button,
    clear_layout,
    is_clipboard_temp_path,
    label,
    open_in_file_manager,
    safe_error_text,
    scaled_preview_pixmap,
    scrub_paths,
    themed_button,
)
from metaclean_gui.widgets.cards import (
    Badge,
    Banner,
    Card,
    EmptyState,
    PathValue,
)
from metaclean_gui.widgets.file_selector import PathSelector
from metaclean_gui.widgets.image_input import ImageInput
from metaclean_gui.workers import OperationController, TaskRunner


class CleanerPage(BasePage):
    title = "Privacy Cleaner"
    subtitle = "Remove selected metadata into a new, independently verified copy"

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
        self._busy = False
        self._output_manual = False
        self._custom_boxes: Dict[str, QCheckBox] = {}
        self._source_scan_runner: Optional[TaskRunner] = None
        self._source_scan_token = 0
        self._source_scan = None
        self._plan = None
        self._plan_scanning = False
        self._result_stale = False
        self.setAcceptDrops(True)

        self.toolbar = self._build_toolbar()
        self.add(self.toolbar)
        self.banner = Banner()
        self.add(self.banner)
        self.empty_state = EmptyState(
            "No image selected",
            "Choose an image to sanitize. MetaClean writes a new copy, validates it, "
            "and then independently verifies the result. The original is never modified.",
            icon_name="clean",
            action_text="Select image",
            action=self.choose_file,
            action_icon="image",
        )
        # Selection lives in the single input area above; avoid a second CTA.
        self.empty_state.set_action_visible(False)
        self.add(self.empty_state)
        self.preview = Card(tone="alt")
        self.preview.body.addWidget(label("CLEANING PREVIEW", "eyebrow"))
        self.preview_body = QVBoxLayout()
        self.preview_body.setContentsMargins(0, 0, 0, 0)
        self.preview_body.setSpacing(7)
        self.preview.add_layout(self.preview_body)
        self.source_scan_label = label("", "faint", wrap=True)
        self.source_scan_label.setVisible(False)
        self.preview.add(self.source_scan_label)
        self.source_scan_button = themed_button(
            "Re-scan source",
            "scan",
            role="text",
            size=14,
            variant="ghost",
            tooltip="Re-run the source analysis and rebuild the cleaning plan",
        )
        self.source_scan_button.setAccessibleName("Re-scan the source image")
        self.source_scan_button.clicked.connect(
            lambda: self._start_source_scan(self.selector.path())
        )
        self.source_scan_button.setEnabled(False)
        self.preview.add(self.source_scan_button)
        self.add(self.preview)
        self.result_card = Card()
        self.result_card.setVisible(False)
        self.result_body = QVBoxLayout()
        self.result_body.setContentsMargins(0, 0, 0, 0)
        self.result_body.setSpacing(10)
        self.result_card.add_layout(self.result_body)
        self.add(self.result_card)
        self.add_stretch(1)

        self._refresh_profile()
        self._refresh_preview()
        self._set_busy(False)
        self._wire_dialog_dirs()

    # ------------------------------------------------------------------
    def _scan_mode(self) -> str:
        """Use the saved default scan mode consistently with the other pages."""
        try:
            return self.settings.default_scan_mode()
        except Exception:
            return "standard"

    def _build_toolbar(self) -> Card:
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(label("CLEANING PLAN", "eyebrow"))
        top.addStretch(1)
        self.exiftool_label = label("", "faint")
        top.addWidget(self.exiftool_label)
        card.add_layout(top)

        self.selector = ImageInput(
            "Source image",
            multi=False,
            placeholder="Type or paste an image path, then press Enter",
            hint="The original is never modified",
            empty_title="Drop an image here",
        )
        self.selector.paths_changed.connect(self._on_input_changed)
        self.selector.validation_failed.connect(self._on_validation_failed)
        card.add(self.selector)

        # Backward-compatible attributes retained for existing callers.
        self.path_edit = self.selector.line_edit
        self.load_path_button = self.selector.use_path_button
        self.open_button = self.selector.choose_button
        self.paste_button = self.selector.paste_button

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(label("Cleaning profile", "muted"))
        self.profile_combo = QComboBox()
        for key, name in services.profile_choices():
            self.profile_combo.addItem(name, key)
        maximum_index = self.profile_combo.findData("maximum")
        if maximum_index >= 0:
            self.profile_combo.setCurrentIndex(maximum_index)
        self.profile_combo.currentIndexChanged.connect(self._refresh_profile)
        row.addWidget(self.profile_combo, 1)
        card.add_layout(row)

        self.profile_desc = label("", "muted", wrap=True)
        card.add(self.profile_desc)
        self.profile_note = label("", "faint", wrap=True)
        card.add(self.profile_note)
        self.profile_categories = label("", "mono", wrap=True)
        card.add(self.profile_categories)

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
            box.toggled.connect(self._on_custom_changed)
            self._custom_boxes[key] = box
            grid.addWidget(box, index // 2, index % 2)
        custom_layout.addLayout(grid)
        self.custom_card.setVisible(False)
        card.add(self.custom_card)

        self.output_selector = PathSelector(
            "Output file",
            mode="save_file",
            placeholder="Choose where to write the cleaned copy",
            hint="Refuses symbolic links and the original path",
        )
        self.output_selector.paths_changed.connect(self._on_output_changed)
        self.output_selector.user_selected.connect(self._mark_output_manual)
        self.output_selector.line_edit.textEdited.connect(self._mark_output_manual)
        card.add(self.output_selector)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.clean_button = themed_button(
            "Clean image", "clean", role="onPrimary", size=17, variant="primary",
            tooltip="Write a cleaned copy and verify it. The original is never modified.",
        )
        self.clean_button.setAccessibleName("Clean image metadata")
        self.clean_button.clicked.connect(self.start_clean)
        actions.addWidget(self.clean_button)
        self.reset_button = button("Reset", variant="ghost")
        self.reset_button.clicked.connect(self.reset)
        actions.addWidget(self.reset_button)
        actions.addStretch(1)
        card.add_layout(actions)
        self.plan_status = label("", "faint", wrap=True)
        self.plan_status.setAccessibleName("Cleaning plan status")
        card.add(self.plan_status)
        return card

    # ------------------------------------------------------------------
    def _mark_output_manual(self, _value) -> None:
        self._output_manual = True

    def _on_input_changed(self, paths: List[str]) -> None:
        if paths and not self._output_manual:
            self.output_selector.set_path(self.settings.suggested_output(paths[0]))
        self._invalidate_result(
            "The source image changed. Clean the new image to refresh the result."
            if paths else ""
        )
        self._source_scan_token += 1
        self._source_scan = None
        self._plan = None
        if paths:
            self.source_scan_label.setText(
                "Analyzing the source automatically to build the cleaning plan…"
            )
            self.source_scan_label.setVisible(True)
            self.source_scan_button.setEnabled(not self._busy)
            self.source_scan_button.setText("Re-scan source")
            self._start_source_scan(paths[0], automatic=True)
        else:
            self._plan_scanning = False
            self.source_scan_label.setText("")
            self.source_scan_label.setVisible(False)
            self.source_scan_button.setEnabled(False)
        self._refresh_preview()
        self._update_buttons()

    def _on_validation_failed(self, title: str, message: str) -> None:
        level = (
            "warning"
            if title in ("No image selected", "Enter an image path", "No image dropped")
            else "error"
        )
        self.banner.show_message(level, title, scrub_paths(message))

    def _start_source_scan(self, path: Optional[str], *, automatic: bool = False) -> None:
        self._source_scan_token += 1
        self._source_scan = None
        self._plan = None
        self._plan_scanning = False
        token = self._source_scan_token
        if not path:
            self.source_scan_label.setText("")
            self.source_scan_label.setVisible(False)
            self.source_scan_button.setEnabled(False)
            self._update_buttons()
            return
        self._plan_scanning = True
        self.source_scan_label.setText(
            "Analyzing the source automatically to build the cleaning plan…"
            if automatic
            else "Analyzing the source and rebuilding the cleaning plan…"
        )
        self.source_scan_label.setVisible(True)
        self.source_scan_button.setEnabled(False)
        self.source_scan_button.setText("Analyzing…")

        def work(_progress, _file_progress):
            return services.scan_single(path, self._scan_mode())

        self._source_scan_runner = TaskRunner(work, self)
        self._source_scan_runner.finished.connect(
            lambda result: self._on_source_scan_finished(result, token)
        )
        self._source_scan_runner.failed.connect(
            lambda message: self._on_source_scan_failed(message, token)
        )
        self._source_scan_runner.start()
        self._update_buttons()

    def _on_source_scan_finished(self, scan, token: int) -> None:
        if token != self._source_scan_token:
            return
        self._source_scan_runner = None
        self._source_scan = scan
        self._plan_scanning = False
        self.source_scan_button.setEnabled(bool(self.selector.path()) and not self._busy)
        self.source_scan_button.setText("Re-scan source")
        report = getattr(scan, "privacy_report", None)
        if report is None:
            self.source_scan_label.setText(
                "The source was analyzed, but no privacy summary is available. "
                "The cleaning plan below is still based on the backend scan."
            )
        elif report.sensitive_count:
            categories = sorted(
                {
                    category_label(item.category)
                    for item in report.items
                    if getattr(item, "is_sensitive", False)
                }
            )
            self.source_scan_label.setText(
                f"Source analysis complete. Detected {report.sensitive_count} sensitive field(s)"
                + (": " + ", ".join(categories) if categories else "")
                + ". The cleaning plan below shows what will be removed; verification reports what remains."
            )
        else:
            self.source_scan_label.setText(
                "Source analysis complete. No sensitive metadata was detected by the backend scan."
            )
        self._refresh_preview()
        self._update_buttons()

    def _on_source_scan_failed(self, _message: str, token: int) -> None:
        if token != self._source_scan_token:
            return
        self._source_scan_runner = None
        self._source_scan = None
        self._plan = None
        self._plan_scanning = False
        self.source_scan_button.setEnabled(bool(self.selector.path()) and not self._busy)
        self.source_scan_button.setText("Re-scan source")
        self.source_scan_label.setText(
            "Source analysis failed, so the cleaning plan is unavailable. "
            "Select a valid image or choose Re-scan source to try again."
        )
        self._refresh_preview()
        self._update_buttons()

    def _on_output_changed(self, paths: List[str]) -> None:
        if not paths:
            self._output_manual = False
        self._plan = None
        self._mark_result_stale(
            "The output path changed. These results came from the previous output."
            if paths else ""
        )
        self._refresh_preview()
        self._update_buttons()

    def _on_custom_changed(self, _checked: bool) -> None:
        self._plan = None
        self._mark_result_stale(
            "Custom categories changed. These results came from the previous selection."
        )
        self._refresh_preview()
        self._update_buttons()

    def _profile_choices(self) -> List[tuple[str, str]]:
        return services.profile_choices()

    def refresh_profiles(self) -> None:
        """Rebuilds the profile list after presets were added or removed."""
        current = self.profile_combo.currentData()
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for key, name in self._profile_choices():
            self.profile_combo.addItem(name, key)
        index = self.profile_combo.findData(current)
        if index < 0:
            index = self.profile_combo.findData("maximum")
        self.profile_combo.setCurrentIndex(index if index >= 0 else 0)
        self.profile_combo.blockSignals(False)
        self._refresh_profile()

    def _current_profile(self) -> str:
        return str(self.profile_combo.currentData() or "maximum")

    def _refresh_profile(self) -> None:
        profile_key = self._current_profile()
        profile = services.profile_details(profile_key)
        custom = profile_key == "custom"
        self._plan = None
        self._mark_result_stale(
            "The cleaning profile changed. These results came from the previous profile."
        )
        self.custom_card.setVisible(custom)
        if profile is None:
            self.profile_desc.setText("")
            self.profile_note.setText("")
            self.profile_categories.setText("")
        else:
            self.profile_desc.setText(profile.description)
            self.profile_note.setText(profile.note)
            if profile.categories:
                self.profile_categories.setText(
                    "Categories: " + ", ".join(category_label(c) for c in profile.categories)
                )
            else:
                self.profile_categories.setText("Categories: choose below")
        self._refresh_preview()
        self._update_buttons()

    def _selected_categories(self) -> List[str]:
        profile_key = self._current_profile()
        if profile_key == "custom":
            return [key for key, box in self._custom_boxes.items() if box.isChecked()]
        profile = services.profile_details(profile_key)
        return list(profile.categories) if profile is not None else []

    def apply_categories(self, categories: List[str]) -> None:
        """Select the supplied categories under the Custom cleaning profile.

        Used when navigating from a sensitive finding so the cleaning plan
        starts on the categories that were actually detected.  Unsupported
        category names are ignored; the user can still change the selection.
        """
        known = [c for c in categories if c in self._custom_boxes and c != "all"]
        if not known:
            return
        index = self.profile_combo.findData("custom")
        if index >= 0 and self.profile_combo.currentIndex() != index:
            self.profile_combo.blockSignals(True)
            self.profile_combo.setCurrentIndex(index)
            self.profile_combo.blockSignals(False)
        for key, box in self._custom_boxes.items():
            box.blockSignals(True)
            box.setChecked(key in known)
            box.blockSignals(False)
        self._refresh_profile()

    def _refresh_preview(self) -> None:
        clear_layout(self.preview_body)
        self._plan = None
        if not config.EXIFTOOL_AVAILABLE:
            self.exiftool_label.setText("Pillow fallback · ExifTool not found")
        else:
            self.exiftool_label.setText(f"ExifTool {config.EXIFTOOL_VERSION}")

        input_path = self.selector.path()
        output_path = self.output_selector.path()
        profile_key = self._current_profile()
        profile = services.profile_details(profile_key)
        categories = self._selected_categories()
        if input_path:
            preview_label = QLabel()
            preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            preview_label.setMaximumHeight(180)
            pixmap = scaled_preview_pixmap(input_path, 420, 170)
            if not pixmap.isNull():
                preview_label.setPixmap(pixmap)
            else:
                preview_label.setText("Preview unavailable for this file")
            self.preview_body.addWidget(preview_label)
            try:
                stat = Path(input_path).stat()
                size_text = human_bytes(stat.st_size)
            except (OSError, ValueError):
                size_text = "unknown size"
            try:
                source_size = QImageReader(input_path).size()
            except Exception:
                source_size = None
            dims = (
                f"{source_size.width()} × {source_size.height()}"
                if source_size is not None and source_size.isValid()
                else "unknown dimensions"
            )
            fmt = Path(input_path).suffix.lstrip(".").upper() or "unknown format"
            self.preview_body.addWidget(
                label(f"Source: {basename(input_path)} · {fmt} · {dims} · {size_text}", "mono", wrap=True)
            )
            if is_clipboard_temp_path(input_path):
                self.preview_body.addWidget(
                    label(
                        "Clipboard image: only the visible pixels were imported. Any hidden "
                        "metadata that existed in the original file is not present here. "
                        "Clean the original file instead if you need to sanitize that metadata.",
                        "warning",
                        wrap=True,
                    )
                )
        else:
            self.preview_body.addWidget(label("Select a source image to begin.", "muted"))
        if profile:
            self.preview_body.addWidget(
                label(f"Profile: {profile.name}", "sectionTitle")
            )
        if categories:
            self.preview_body.addWidget(
                label(
                    "Will remove: " + ", ".join(category_label(c) for c in categories),
                    "muted",
                    wrap=True,
                )
            )
        elif profile_key == "custom":
            self.preview_body.addWidget(
                label("Select at least one custom category.", "faint")
            )
        if output_path:
            output_row = QHBoxLayout()
            output_row.setContentsMargins(0, 0, 0, 0)
            output_row.setSpacing(8)
            output_row.addWidget(label("Output", "muted"), 0)
            output_row.addWidget(PathValue(output_path), 1)
            self.preview_body.addLayout(output_row)
            exists = Path(output_path).exists()
            if exists:
                self.preview_body.addWidget(
                    label(
                        "This output already exists. It will only be replaced after confirmation "
                        "and successful validation.",
                        "muted",
                        wrap=True,
                    )
                )
        else:
            self.preview_body.addWidget(label("Choose an output file.", "faint"))

        if "all" not in categories and profile_key != "maximum":
            self.preview_body.addWidget(
                label(
                    "Selective cleaning: unselected categories may retain identifying information. "
                    "Verification can return PARTIALLY CLEANED or SENSITIVE DATA REMAINS.",
                    "faint",
                    wrap=True,
                )
            )

        # Deterministic plan preview: what will be removed, what is preserved,
        # and which structures are recorded as unknown/inspected.  This is the
        # same plan object the execution path uses, so preview and execution
        # cannot disagree about the requested scope.
        if input_path and categories and self._source_scan:
            try:
                plan = build_cleaning_plan(
                    input_path,
                    categories=categories,
                    output_path=output_path,
                    scan=self._source_scan,
                    scan_mode=self._scan_mode(),
                )
            except Exception:
                plan = None
            if plan is not None:
                self._plan = plan
                self.preview_body.addWidget(
                    label("CLEANING PLAN", "eyebrow")
                )
                if plan.is_full_clean:
                    scope = "Full clean: all writable metadata blocks will be removed."
                else:
                    scope = "Selective clean: only the selected categories are removed."
                self.preview_body.addWidget(label(scope, "muted", wrap=True))
                for action in plan.removals[:8]:
                    self.preview_body.addWidget(
                        label(f"Remove: {action.target}", "mono", wrap=True)
                    )
                for action in plan.preserved[:4]:
                    self.preview_body.addWidget(
                        label(f"Preserve: {action.target}", "faint", wrap=True)
                    )
                if plan.inspections:
                    self.preview_body.addWidget(
                        label(
                            f"{len(plan.inspections)} unknown/trailing structure(s) will be "
                            "recorded, not assumed private or removed.",
                            "muted",
                            wrap=True,
                        )
                    )
                if plan.unknown_structures:
                    self.preview_body.addWidget(
                        label(
                            "Unknown structures: " + ", ".join(plan.unknown_structures[:5]),
                            "mono",
                            wrap=True,
                        )
                    )
                for warning in plan.warnings[:3]:
                    self.preview_body.addWidget(label(f"! {warning}", "muted", wrap=True))
        elif input_path and not self._source_scan:
            self.preview_body.addWidget(
                label(
                    "Analyzing the source to build the deterministic cleaning plan…"
                    if self._plan_scanning
                    else "No current cleaning plan. Choose Re-scan source to analyze this image again.",
                    "faint",
                    wrap=True,
                )
            )

        self.preview_body.addWidget(
            label(
                "The original file is preserved. Cleaning writes a private temporary copy, "
                "validates it, and only then replaces the output atomically.",
                "faint",
                wrap=True,
            )
        )
        if not config.EXIFTOOL_AVAILABLE:
            self.preview_body.addWidget(
                label(
                    "Without ExifTool, selective cleaning is refused and verification is reported "
                    "as VERIFICATION FAILED rather than clean.",
                    "muted",
                    wrap=True,
                )
            )
        self._sync_view()

    def _sync_view(self) -> None:
        has_input = bool(self.selector.path())
        self.empty_state.setVisible(not has_input)
        self.preview.setVisible(has_input and not self.result_card.isVisible())

    def _invalidate_result(self, reason: str = "") -> None:
        self._result_stale = False
        if not self.result_card.isVisible():
            return
        self.result_card.setVisible(False)
        clear_layout(self.result_body)
        self._sync_view()
        if reason:
            self.banner.show_message("info", "Previous cleaning result cleared", reason)

    def _mark_result_stale(self, reason: str = "") -> None:
        """Keep the last cleaning result visible but mark it as old."""
        if not self.result_card.isVisible() or not reason:
            return
        self._result_stale = True
        self.banner.show_message(
            "warning",
            "Results from previous settings",
            reason + " Clean again to refresh the result.",
            action_text="Clean again",
            action=self.start_clean,
        )

    def _update_buttons(self) -> None:
        has_input = bool(self.selector.path())
        has_output = bool(self.output_selector.path())
        categories = self._selected_categories()
        valid = has_input and has_output and self._plan is not None
        if self._current_profile() == "custom":
            valid = valid and bool(categories)
        self.clean_button.setEnabled(valid and not self._busy)

        if self._busy:
            reason = "Cleaning is in progress. Wait for it to finish."
        elif not has_input:
            reason = "Select a source image to analyze and build a cleaning plan."
        elif not categories:
            reason = "Select at least one custom category to build a cleaning plan."
        elif not has_output:
            reason = "Choose an output file before cleaning."
        elif self._plan is None and self._plan_scanning:
            reason = "Analyzing the source and building the cleaning plan…"
        elif self._plan is None:
            reason = (
                "The cleaning plan is not current. Choose Re-scan source to "
                "analyze the image again."
            )
        else:
            reason = "Cleaning plan ready. Review the preview, then clean the image."
        self.plan_status.setText(reason)
        self.clean_button.setToolTip(reason)
        self.clean_button.setAccessibleDescription(reason)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.selector.set_enabled(not busy)
        if hasattr(self, "source_scan_button"):
            self.source_scan_button.setEnabled(not busy and bool(self.selector.path()))
        self.output_selector.set_enabled(not busy)
        self.profile_combo.setEnabled(not busy)
        self.empty_state.setEnabled(not busy)
        for box in self._custom_boxes.values():
            box.setEnabled(not busy)
        self.clean_button.setText("Cleaning…" if busy else "Clean image")
        self.reset_button.setEnabled(not busy)
        if not busy:
            self._update_buttons()
        else:
            self.clean_button.setEnabled(False)

    # ------------------------------------------------------------------
    def load_file(self, path: str) -> None:
        self.selector.set_path(path)

    def load_manual_path(self) -> None:
        if self._busy:
            return
        self.selector.load_manual_path()

    def reset(self) -> None:
        if self._busy:
            return
        self.selector.clear()
        self.output_selector.clear()
        self._output_manual = False
        self.result_card.setVisible(False)
        self.banner.setVisible(False)
        self._source_scan_token += 1
        self._source_scan = None
        self._plan = None
        self._plan_scanning = False
        self.source_scan_label.setText("")
        self.source_scan_label.setVisible(False)
        self.source_scan_button.setText("Re-scan source")
        self._refresh_preview()
        self._update_buttons()

    def choose_file(self) -> None:
        if not self._busy:
            self.selector.browse()

    def paste_image(self) -> None:
        if self._busy:
            return
        path = self.selector.paste_image()
        if path is None:
            if getattr(self.selector, "last_error", None) is None:
                self.banner.show_message(
                    "warning",
                    "No image in clipboard",
                    "Copy an image or screenshot first, then press Ctrl+V.",
                )
            return
        self.banner.show_message(
            "success",
            "Image pasted from clipboard",
            f"Temporary copy saved as {sanitize_text(path.name, limit=200)}.",
        )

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
    def _ensure_plan_for_execution(self) -> bool:
        """Builds or revalidates the plan before execution.

        The button is disabled while no current plan exists, but this guard also
        protects programmatic callers.  It never bypasses the backend's own
        source identity checks; a stale plan is discarded instead.
        """
        input_path = self.selector.path()
        output_path = self.output_selector.path()
        categories = self._selected_categories()
        if not input_path or not output_path or not categories:
            return False
        plan = self._plan
        if plan is None:
            try:
                scan = self._source_scan or services.scan_single(input_path, self._scan_mode())
                plan = build_cleaning_plan(
                    input_path,
                    categories=categories,
                    output_path=output_path,
                    scan=scan,
                    scan_mode=self._scan_mode(),
                )
            except Exception as exc:
                self.banner.show_message(
                    "error",
                    "Cleaning plan unavailable",
                    scrub_paths(
                        "The source could not be analyzed, so cleaning was not started. "
                        f"{safe_error_text(exc)}"
                    ),
                )
                self._plan = None
                self._update_buttons()
                return False
            self._source_scan = scan
            self._plan = plan
            self._refresh_preview()
            self._update_buttons()
        if not plan.is_source_current():
            self._plan = None
            self.banner.show_message(
                "warning",
                "Source changed since the plan was built",
                "The image or its timestamp changed after the cleaning plan was created. "
                "MetaClean is re-analyzing the source; review the refreshed plan before cleaning.",
            )
            self._start_source_scan(input_path, automatic=True)
            self._refresh_preview()
            self._update_buttons()
            return False
        return True

    def start_clean(self) -> None:
        if self._busy:
            return
        input_path = self.selector.path()
        output_path = self.output_selector.path()
        profile_key = self._current_profile()
        categories = self._selected_categories()
        if not input_path:
            self.banner.show_message("warning", "No source image", "Select an image to clean.")
            return
        if not output_path:
            self.banner.show_message("warning", "No output file", "Choose where to write the cleaned copy.")
            return
        if not categories:
            self.banner.show_message(
                "warning", "No categories selected", "Choose at least one custom category."
            )
            return
        if input_path == output_path:
            self.banner.show_message(
                "error",
                "Invalid output",
                "The output must differ from the original. The original is never modified.",
            )
            return
        if not self._ensure_plan_for_execution():
            return

        profile = services.profile_details(profile_key)
        profile_name = profile.name if profile else profile_key
        output_exists = Path(output_path).exists()
        details = [
            f"Profile: {profile_name}",
            "Categories: " + ", ".join(category_label(c) for c in categories),
            f"Output: {output_path}",
            "The original file will not be modified.",
        ]
        if output_exists:
            details.append("The existing output will be replaced only after the new copy passes validation.")
        if "all" not in categories:
            details.append("Selective cleaning may leave unselected identifying metadata in place.")
        confirmed = self.confirmer(
            self,
            "Confirm metadata removal",
            f"Clean metadata from “{basename(input_path)}”?",
            details="\n".join(details),
            confirm_text="Clean image",
            cancel_text="Cancel",
            danger=output_exists,
        )
        if not confirmed:
            return

        if not self.controller.begin("Cleaning image metadata…"):
            return
        self.banner.setVisible(False)
        self._result_stale = False
        self.result_card.setVisible(False)
        self._set_busy(True)
        self.banner.show_message(
            "info",
            "Cleaning image…",
            "Writing a private temporary copy and validating it before replacing the output. "
            "A single clean is one atomic write, so it cannot be cancelled part-way; the "
            "original is never touched and the window stays responsive.",
        )

        def work(progress, _file_progress):
            return services.clean_and_verify(
                input_path=input_path,
                output_path=output_path,
                categories=categories,
                overwrite=True,
                profile=profile_key,
                scan_mode=self._scan_mode(),
                progress=progress,
            )

        self.runner = TaskRunner(work, self)
        self.runner.progress.connect(self.controller.update)
        self.runner.finished.connect(self._on_clean_finished)
        self.runner.failed.connect(self._on_clean_failed)
        self.runner.start()

    def _on_clean_finished(self, outcome) -> None:
        self._set_busy(False)
        self.session.record_clean(outcome.removal, outcome.verification)
        if outcome.removal.success:
            verification = outcome.verification
            if verification is not None and outcome_is_verified_clean(verification.outcome):
                self.controller.end("Cleaning finished", "success")
                self.banner.show_message(
                    "success",
                    "Metadata removal completed and verified clean",
                    "The cleaned copy was validated and independent verification found no remaining targeted data.",
                )
            elif verification is not None:
                self.controller.end("Cleaning finished", "warning")
                self.banner.show_message(
                    "warning",
                    "Cleaning completed — not verified clean",
                    "The output was written and validated, but independent verification found "
                    f"remaining data ({outcome_headline(verification.outcome)}). Review the result below.",
                )
            else:
                self.controller.end("Cleaning finished", "warning")
                self.banner.show_message(
                    "warning",
                    "Cleaning completed — not verified",
                    "The output was written and validated, but no independent verification result was produced.",
                )
        else:
            self.controller.end("Cleaning failed", "error")
            self.banner.show_message(
                "error",
                "Metadata removal failed",
                scrub_paths("; ".join(outcome.removal.errors))
                or "The backend did not produce a validated output.",
            )
        self._render_result(outcome)

    def _on_clean_failed(self, message: str) -> None:
        self._set_busy(False)
        self.controller.end("Cleaning failed", "error")
        self.banner.show_message("error", "Cleaning failed", message)

    # ------------------------------------------------------------------
    def _render_result(self, outcome) -> None:
        clear_layout(self.result_body)
        self._result_stale = False
        self.result_card.setVisible(True)
        self._sync_view()
        removal = outcome.removal
        verification = outcome.verification
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(label("CLEANING RESULT", "eyebrow"), 1)
        execution_badge = Badge(
            "CLEANING SUCCEEDED" if removal.success else "CLEANING FAILED",
            "NEUTRAL" if removal.success else "DANGER",
        )
        execution_badge.setToolTip(
            "Cleaning execution status only. It does not mean the output is "
            "verified clean; that is shown separately under independent verification."
        )
        header.addWidget(execution_badge)
        self.result_body.addLayout(header)
        self.result_body.addWidget(
            label(
                "This shows whether the cleaning run itself completed. Verification "
                "is a separate, independent result reported below.",
                "faint",
                wrap=True,
            )
        )

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(7)
        rows = [
            ("Engine", removal.method_used or "—"),
            ("Output validated", "yes" if removal.output_validated else "no"),
            ("Original size", human_bytes(removal.original_size)),
            ("Cleaned size", human_bytes(removal.cleaned_size)),
            ("Bytes stripped", human_bytes(removal.bytes_saved)),
            ("Tags updated", str(removal.tags_updated_count) if removal.tags_updated_count is not None else "not reported"),
            ("Output", str(removal.output_path)),
        ]
        for row_index, (key, value) in enumerate(rows):
            grid.addWidget(label(key, "muted"), row_index, 0)
            if key == "Output":
                grid.addWidget(PathValue(value), row_index, 1)
            else:
                grid.addWidget(label(value, "mono", wrap=True), row_index, 1)
        grid.setColumnStretch(1, 1)
        self.result_body.addLayout(grid)

        for error in removal.errors:
            self.result_body.addWidget(label(f"Error: {safe_error_text(error)}", "muted", wrap=True))
        for warning in removal.warnings[:8]:
            self.result_body.addWidget(label(f"Warning: {safe_error_text(warning)}", "faint", wrap=True))

        if verification is None:
            if removal.success:
                self.result_body.addWidget(
                    label(
                        "No verification result was produced. Treat the output as unverified.",
                        "muted",
                        wrap=True,
                    )
                )
            return

        self.result_body.addWidget(label("INDEPENDENT VERIFICATION", "eyebrow"))
        outcome_row = QHBoxLayout()
        outcome_row.setSpacing(9)
        outcome_row.addWidget(
            Badge(outcome_headline(verification.outcome),
                  outcome_badge_level(verification.outcome))
        )
        outcome_row.addStretch(1)
        self.result_body.addLayout(outcome_row)
        self.result_body.addWidget(
            label(scrub_paths(verification.outcome_reason), "muted", wrap=True)
        )
        if not outcome_is_verified_clean(verification.outcome):
            self.result_body.addWidget(
                label(
                    "This output is not verified clean. Review the remaining findings before publishing.",
                    "faint",
                    wrap=True,
                )
            )

        checks_card = Card(tone="soft")
        checks_card.body.addWidget(label("Category checks", "statLabel"))
        for check in verification.category_checks:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(label(category_label(check.category), "muted"), 1)
            row.addWidget(
                Badge(
                    "Clean" if check.status.value == "PASS" else f"{len(check.found_tags)} remaining",
                    "CLEAN" if check.status.value == "PASS" else "WARNING",
                )
            )
            checks_card.add_layout(row)
        self.result_body.addWidget(checks_card)

        if verification.remaining_sensitive_tags:
            self.result_body.addWidget(label("Remaining sensitive tags", "statLabel"))
            for item in verification.remaining_sensitive_tags[:12]:
                self.result_body.addWidget(
                    label(
                        f"• [{item.risk_level.value}] {sanitize_text(item.tag_name, limit=120)}: "
                        f"{sanitize_text(item.value_preview, limit=300)}",
                        "muted",
                        wrap=True,
                    )
                )
        if verification.comparison:
            comp = verification.comparison
            self.result_body.addWidget(
                label(
                    f"Before/after: {comp.before_total} tags → {comp.after_total} tags; "
                    f"risk {comp.before_risk_score}/100 → {comp.after_risk_score}/100; "
                    f"sensitive removed {comp.sensitive_removed_count}, remaining {comp.sensitive_remaining_count}.",
                    "muted",
                    wrap=True,
                )
            )
        if verification.limitations:
            for limitation in verification.limitations[:8]:
                self.result_body.addWidget(
                    label(f"Limitation: {scrub_paths(limitation)}", "faint", wrap=True)
                )

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        action_row.addWidget(label("Next", "muted"), 0)
        verify_button = themed_button(
            "Verify output", "verify", role="onPrimary", size=15, variant="primary",
            tooltip="Open Verification with this output and compare it to the original",
        )
        verify_button.setAccessibleName("Verify output against the original")
        verify_button.clicked.connect(
            lambda: self._next_verify(str(removal.output_path), str(removal.input_path))
        )
        report_button = themed_button(
            "Create report", "reports", role="text", size=15, variant="secondary",
            tooltip="Open Reports with this source and cleaned output",
        )
        report_button.setAccessibleName("Create a report for this output")
        report_button.clicked.connect(
            lambda: self._next_report(str(removal.input_path), str(removal.output_path))
        )
        another_button = themed_button(
            "Clean another image", "image", role="muted", size=15, variant="ghost"
        )
        another_button.setAccessibleName("Clean another image")
        another_button.clicked.connect(self._next_clean_another)
        open_button = themed_button(
            "Open output folder", "folder", role="muted", size=15, variant="ghost"
        )
        open_button.setEnabled(Path(removal.output_path).exists())
        open_button.clicked.connect(
            lambda: open_in_file_manager(removal.output_path)
        )
        for widget in (verify_button, report_button, another_button, open_button):
            action_row.addWidget(widget)
        action_row.addStretch(1)
        self.result_body.addLayout(action_row)

    # ------------------------------------------------------------------
    def _navigate_to(self, key: str):
        win = self.window()
        if win is None or not hasattr(win, "navigate"):
            return None
        win.navigate(key)
        return getattr(win, "pages", {}).get(key)

    def _next_verify(self, cleaned: str, original: str) -> None:
        page = self._navigate_to("verification")
        if page is not None and hasattr(page, "load_file"):
            page.load_file(cleaned, original)

    def _next_report(self, original: str, cleaned: str) -> None:
        page = self._navigate_to("reports")
        if page is not None and hasattr(page, "load_cleaned"):
            page.load_cleaned(original, cleaned)

    def _next_clean_another(self) -> None:
        # Clear the previous source/plan/results so the next image starts fresh;
        # `_on_source_paths_changed` handles the empty-list reset path.
        self._invalidate_result()
        self.selector.clear()
        self.banner.setVisible(False)
        self._update_buttons()
