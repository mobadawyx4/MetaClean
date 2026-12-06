"""Independent verification page."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
from metaclean_gui import services, settings as settings_mod
from metaclean_gui.labels import (
    SCAN_MODE_LABELS,
    category_label,
    outcome_badge_level,
    outcome_headline,
    outcome_is_verified_clean,
    verification_status_level,
)
from metaclean_gui.pages.base import BasePage
from metaclean_gui.session import SessionStore
from metaclean_gui.util import clear_layout, label, scrub_paths, themed_button
from metaclean_gui.widgets.cards import (
    Badge,
    Banner,
    Card,
    EmptyState,
    KeyValueGrid,
    top_aligned,
)
from metaclean_gui.widgets.file_selector import PathSelector
from metaclean_gui.workers import OperationController, TaskRunner


class VerificationPage(BasePage):
    title = "Verification"
    subtitle = "Re-open and independently re-scan an output before you publish it"

    def __init__(
        self,
        session: SessionStore,
        controller: OperationController,
        settings: settings_mod.Settings,
        *,
        confirmer=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.controller = controller
        self.settings = settings
        self.runner: Optional[TaskRunner] = None
        self._busy = False
        self._has_result = False
        self._result_stale = False
        self._custom_boxes: Dict[str, QCheckBox] = {}

        self.toolbar = self._build_toolbar()
        self.add(self.toolbar)

        self.banner = Banner()
        self.add(self.banner)

        self.stack = QStackedWidget()
        self.empty_state = EmptyState(
            "Nothing verified yet",
            "Choose a cleaned image to re-scan. Verification is independent: it re-opens "
            "the file instead of trusting a previous cleaning result.",
            icon_name="verify",
            action_text="Select image",
            action=self.choose_file,
            action_icon="image",
        )
        self.stack.addWidget(top_aligned(self.empty_state))
        self.result_card = Card()
        self.result_body = QVBoxLayout()
        self.result_body.setContentsMargins(0, 0, 0, 0)
        self.result_body.setSpacing(10)
        self.result_card.add_layout(self.result_body)
        self.stack.addWidget(top_aligned(self.result_card))
        self.add(self.stack, 1)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self._set_busy(False)
        self._wire_dialog_dirs()

    # ------------------------------------------------------------------
    def _build_toolbar(self) -> Card:
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(label("VERIFICATION TARGET", "eyebrow"))
        top.addStretch(1)
        self.mode_combo = QComboBox()
        for key in config.SCAN_MODES:
            self.mode_combo.addItem(SCAN_MODE_LABELS.get(key, key.title()), key)
        index = self.mode_combo.findData(self.settings.default_scan_mode())
        if index >= 0:
            self.mode_combo.setCurrentIndex(index)
        self.mode_combo.setAccessibleName("Verification scan mode")
        top.addWidget(label("Scan mode", "muted"))
        top.addWidget(self.mode_combo)
        self.verify_button = themed_button(
            "Verify", "verify", role="onPrimary", size=16, variant="primary",
            tooltip="Re-open and re-scan the image independently; nothing prior is trusted.",
        )
        self.verify_button.setAccessibleName("Verify image independently")
        self.verify_button.clicked.connect(self.start_verify)
        top.addWidget(self.verify_button)
        card.add_layout(top)

        self.selector = PathSelector(
            "Image to verify",
            mode="open_file",
            placeholder="Select the image to re-scan",
            hint="Read-only",
        )
        self.selector.paths_changed.connect(self._on_input_paths_changed)
        card.add(self.selector)

        profile_row = QHBoxLayout()
        profile_row.setSpacing(10)
        profile_row.addWidget(label("Expectation", "muted"))
        self.profile_combo = QComboBox()
        self.profile_combo.addItem("All categories (no profile)", "")
        for key, name in services.profile_choices():
            self.profile_combo.addItem(name, key)
        self.profile_combo.setAccessibleName("Verification expectation profile")
        self.profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        profile_row.addWidget(self.profile_combo, 1)
        card.add_layout(profile_row)

        comparison_row = QHBoxLayout()
        comparison_row.setSpacing(10)
        self.compare_check = QCheckBox("Compare with the original image")
        self.compare_check.toggled.connect(self._on_compare_toggled)
        comparison_row.addWidget(self.compare_check)
        comparison_row.addStretch(1)
        card.add_layout(comparison_row)

        self.original_selector = PathSelector(
            "Original image (optional)",
            mode="open_file",
            placeholder="Select the original for a before/after comparison",
            hint="Optional",
        )
        self.original_selector.paths_changed.connect(self._on_original_paths_changed)
        self.original_selector.setVisible(False)
        card.add(self.original_selector)

        self.custom_card = QFrame()
        self.custom_card.setProperty("card", True)
        self.custom_card.setProperty("tone", "soft")
        custom_layout = QVBoxLayout(self.custom_card)
        custom_layout.setContentsMargins(12, 10, 12, 10)
        custom_layout.setSpacing(7)
        custom_layout.addWidget(label("Custom categories to verify", "statLabel"))
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(5)
        for index, key in enumerate(services.categories_for_display()):
            box = QCheckBox(category_label(key))
            box.setToolTip(
                str(config.METADATA_CATEGORIES.get(key, {}).get("description", ""))
            )
            box.toggled.connect(
                lambda _checked: self._mark_result_stale(
                    "Verification targets changed. These results came from the previous selection."
                )
            )
            self._custom_boxes[key] = box
            grid.addWidget(box, index // 2, index % 2)
        custom_layout.addLayout(grid)
        self.custom_card.setVisible(False)
        card.add(self.custom_card)

        note = label(
            "Verification is read-only. It never trusts the cleaning step’s exit code.",
            "faint",
            wrap=True,
        )
        card.add(note)
        return card

    def _on_profile_changed(self) -> None:
        self.custom_card.setVisible(self.profile_combo.currentData() == "custom")
        self._update_buttons()
        self._mark_result_stale(
            "Verification options changed. These results came from the previous profile."
        )

    def _on_compare_toggled(self, checked: bool) -> None:
        self.original_selector.setVisible(checked)
        self._mark_result_stale(
            "Comparison options changed. These results came from the previous comparison."
        )

    def _on_input_paths_changed(self, _paths) -> None:
        self._update_buttons()
        self._invalidate_result("The verification target changed. Run a new verification.")
        self._update_empty_state()

    def _on_original_paths_changed(self, _paths) -> None:
        self._invalidate_result("The original image changed. Run a new verification.")

    def _on_mode_changed(self) -> None:
        self._mark_result_stale(
            "Scan mode changed. These results came from the previous scan mode."
        )

    def _invalidate_result(self, reason: str = "") -> None:
        self._result_stale = False
        if not self._has_result:
            return
        self._has_result = False
        clear_layout(self.result_body)
        self.stack.setCurrentIndex(0)
        self._update_buttons()
        self._update_empty_state()
        if reason:
            self.banner.show_message("info", "Previous verification cleared", reason)

    def _mark_result_stale(self, reason: str) -> None:
        """Keep the previous verification visible but label it as old."""
        if not self._has_result:
            return
        self._result_stale = True
        self.banner.show_message(
            "warning",
            "Results from previous settings",
            reason + " Run a new verification to refresh them.",
            action_text="Re-run verification",
            action=self.start_verify,
        )

    def _update_empty_state(self) -> None:
        if self._busy:
            self.empty_state.set_content(
                "Verifying image…",
                "Re-opening and re-scanning the file. The original is not modified.",
            )
            self.empty_state.set_action_visible(False)
            return
        if self.selector.path():
            self.empty_state.set_content(
                "Ready to verify",
                "Run verification to re-open and re-scan the selected file. Nothing is trusted "
                "from a previous cleaning step.",
            )
            self.empty_state.set_action("Verify now", self.start_verify, "verify")
        else:
            self.empty_state.set_content(
                "Nothing verified yet",
                "Choose a cleaned image to re-scan. Verification is independent: it re-opens "
                "the file instead of trusting a previous cleaning result.",
            )
            self.empty_state.set_action("Select image", self.choose_file, "image")
        self.empty_state.set_action_visible(True)

    def choose_file(self) -> None:
        if not self._busy:
            self.selector.browse()

    def load_file(self, path: str, original: str | None = None) -> None:
        self.selector.set_path(path)
        if original:
            self.compare_check.setChecked(True)
            self.original_selector.set_path(original)

    def _update_buttons(self) -> None:
        ok = bool(self.selector.path()) and not self._busy
        if self.profile_combo.currentData() == "custom":
            ok = ok and any(box.isChecked() for box in self._custom_boxes.values())
        self.verify_button.setEnabled(ok)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.selector.set_enabled(not busy)
        self.original_selector.set_enabled(not busy)
        self.profile_combo.setEnabled(not busy)
        self.compare_check.setEnabled(not busy)
        self.mode_combo.setEnabled(not busy)
        for box in self._custom_boxes.values():
            box.setEnabled(not busy)
        self.verify_button.setText("Verifying…" if busy else "Verify")
        self._update_buttons()
        self._update_empty_state()

    # ------------------------------------------------------------------
    def start_verify(self) -> None:
        if self._busy:
            return
        image_path = self.selector.path()
        if not image_path:
            self.banner.show_message("warning", "No image selected", "Choose a file to verify.")
            return
        profile_key = str(self.profile_combo.currentData() or "")
        custom = [key for key, box in self._custom_boxes.items() if box.isChecked()]
        if profile_key == "custom" and not custom:
            self.banner.show_message(
                "warning", "No targets selected", "Choose at least one custom category."
            )
            return
        original = self.original_selector.path() if self.compare_check.isChecked() else None
        targets = custom if profile_key == "custom" else "all"
        scan_mode = self.mode_combo.currentData() or "standard"

        if not self.controller.begin("Verifying metadata…"):
            return
        self.banner.setVisible(False)
        self.stack.setCurrentIndex(1)
        self._has_result = False
        self._result_stale = False
        clear_layout(self.result_body)
        progress_card = Card(tone="soft")
        progress_card.body.addWidget(label("Verification in progress…", "sectionTitle"))
        progress_card.body.addWidget(
            label(
                "Re-opening and re-scanning the file. The original is not modified.",
                "muted",
                wrap=True,
            )
        )
        progress_bar = QProgressBar()
        progress_bar.setRange(0, 0)
        progress_bar.setTextVisible(False)
        progress_card.body.addWidget(progress_bar)
        self.result_body.addWidget(top_aligned(progress_card))
        self._set_busy(True)

        def work(progress, _file_progress):
            progress(1, 2, "Re-opening and scanning the image…")
            report = services.verify_image(
                image_path=image_path,
                targets=targets,
                original_image_path=original,
                profile=profile_key or None,
                scan_mode=scan_mode,
            )
            progress(2, 2, "Verification complete")
            return report

        self.runner = TaskRunner(work, self)
        self.runner.progress.connect(self.controller.update)
        self.runner.finished.connect(self._on_verified)
        self.runner.failed.connect(self._on_failed)
        self.runner.start()

    def _on_verified(self, report) -> None:
        self._set_busy(False)
        self._has_result = True
        self.session.record_verification(report)
        level = "success" if outcome_is_verified_clean(report.outcome) else "warning"
        self.controller.end("Verification complete", level)
        self._render_report(report)

    def _on_failed(self, message: str) -> None:
        self._set_busy(False)
        self._has_result = False
        self.controller.end("Verification failed", "error")
        self.banner.show_message("error", "Verification failed", message)
        self.stack.setCurrentIndex(0)
        self._update_empty_state()

    # ------------------------------------------------------------------
    def _render_report(self, report) -> None:
        clear_layout(self.result_body)
        self.stack.setCurrentIndex(1)
        clean = outcome_is_verified_clean(report.outcome)
        level = outcome_badge_level(report.outcome)

        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(label("VERIFICATION OUTCOME", "eyebrow"))
        header.addStretch(1)
        header.addWidget(Badge(outcome_headline(report.outcome), level))
        self.result_body.addLayout(header)

        banner_level = "success" if clean else (
            "warning" if report.outcome.value == "PARTIALLY CLEANED" else "error"
        )
        self.banner.show_message(
            banner_level,
            "VERIFIED CLEAN" if clean else "NOT VERIFIED CLEAN",
            scrub_paths(report.outcome_reason),
        )

        summary = KeyValueGrid("WHAT WAS CHECKED")
        summary.add_row("Target", Path(report.target_image).name)
        summary.add_row("Backend", (report.scan_result.scanner_backend if report.scan_result else "unknown"))
        summary.add_row("Scan mode", (report.scan_result.mode if report.scan_result else "—"))
        summary.add_row("Profile", report.profile or "all categories")
        summary.add_row("Targeted categories", ", ".join(category_label(c) for c in report.targeted_categories))
        summary.add_row("Embedded tags found", str(report.scanned_tags_count))
        if report.scan_result and report.scan_result.gps_coordinates:
            gps = report.scan_result.gps_coordinates
            summary.add_row("Remaining GPS", f"{gps.latitude:.6f}, {gps.longitude:.6f}")
        else:
            summary.add_row("Remaining GPS", "No readable coordinates detected")
        detected = [
            category_label(name)
            for name, summary_item in (report.scan_result.categories.items() if report.scan_result else [])
            if summary_item.detected
        ]
        summary.add_row("Remaining categories", ", ".join(detected) if detected else "None detected")
        legacy = {
            "PASS": "Passed",
            "FAIL": "Failed",
            "WARNING": "Needs review",
            "INCOMPLETE": "Incomplete",
        }.get(str(report.status.value).upper(), str(report.status.value).replace("_", " ").title())
        summary.add_row("Overall check", legacy)
        self.result_body.addWidget(summary)

        if report.summary_message:
            self.result_body.addWidget(label(scrub_paths(report.summary_message), "muted", wrap=True))

        checks = Card(tone="soft")
        checks.body.addWidget(label("Category checks", "statLabel"))
        for check in report.category_checks:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(label(category_label(check.category), "muted"), 1)
            row.addWidget(
                Badge(
                    "Clean" if check.status.value == "PASS" else f"{len(check.found_tags)} remaining",
                    verification_status_level(check.status.value),
                )
            )
            checks.add_layout(row)
            if check.found_tags:
                checks.body.addWidget(
                    label("Found: " + ", ".join(check.found_tags[:8]), "faint", wrap=True)
                )
        self.result_body.addWidget(checks)

        if report.remaining_sensitive_tags:
            sensitive = Card()
            sensitive.body.addWidget(label("Remaining sensitive metadata", "statLabel"))
            for item in report.remaining_sensitive_tags[:20]:
                row = QHBoxLayout()
                row.setSpacing(9)
                row.addWidget(Badge(item.risk_level.value, item.risk_level.value))
                row.addWidget(label(item.tag_name, "muted"), 0)
                row.addWidget(label(item.value_preview, "faint", wrap=True), 1)
                sensitive.add_layout(row)
            self.result_body.addWidget(sensitive)

        if report.residual_metadata_tags:
            residual = Card(tone="soft")
            residual.body.addWidget(label("Residual non-structural tags", "statLabel"))
            residual.body.addWidget(
                label(", ".join(report.residual_metadata_tags[:30]), "faint", wrap=True)
            )
            self.result_body.addWidget(residual)

        if report.comparison:
            comparison = report.comparison
            comp_card = Card(tone="soft")
            comp_card.body.addWidget(label("Before / after comparison", "statLabel"))
            comp_card.body.addWidget(
                label(
                    f"Tags: {comparison.before_total} → {comparison.after_total} "
                    f"(removed {comparison.removed_count}, remaining {comparison.remaining_count}, "
                    f"introduced {comparison.introduced_count})",
                    "muted",
                    wrap=True,
                )
            )
            comp_card.body.addWidget(
                label(
                    f"Risk score: {comparison.before_risk_score}/100 → "
                    f"{comparison.after_risk_score}/100; sensitive removed "
                    f"{comparison.sensitive_removed_count}, remaining "
                    f"{comparison.sensitive_remaining_count}.",
                    "muted",
                    wrap=True,
                )
            )
            self.result_body.addWidget(comp_card)

        if report.limitations:
            limits = Card(tone="soft")
            limits.body.addWidget(label("Limitations", "statLabel"))
            for limitation in report.limitations[:12]:
                limits.body.addWidget(label(f"• {scrub_paths(limitation)}", "faint", wrap=True))
            self.result_body.addWidget(limits)

        self.result_body.addWidget(
            label(
                "VERIFIED CLEAN covers the inspected metadata structures for the selected profile. "
                "It does not attest to visible content, steganography, or metadata outside those structures.",
                "faint",
                wrap=True,
            )
        )
