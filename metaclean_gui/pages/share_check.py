"""Share Check page: pre-share metadata assessment and verified safe copy."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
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
from modules.share_check import (
    SAFE_COPY_RESIDUAL_RISK,
    SAFE_COPY_UNVERIFIED,
    SAFE_COPY_VERIFIED_CLEAN,
    SafeCopyResult,
    ShareAssessment,
)
from metaclean_gui import services, settings as settings_mod
from metaclean_gui.labels import SCAN_MODE_LABELS, risk_label
from metaclean_gui.pages.base import BasePage
from metaclean_gui.session import SessionStore
from metaclean_gui.util import (
    clear_layout,
    label,
    scrub_paths,
    themed_button,
)
from metaclean_gui.widgets.cards import (
    Badge,
    Banner,
    Card,
    EmptyState,
    KeyValueGrid,
    PathValue,
    top_aligned,
)
from metaclean_gui.widgets.image_input import ImageInput
from metaclean_gui.workers import OperationController, TaskRunner


def _safe_copy_badge_level(state: str) -> str:
    if state == SAFE_COPY_VERIFIED_CLEAN:
        return "CLEAN"
    if state == SAFE_COPY_RESIDUAL_RISK:
        return "WARNING"
    return "DANGER"


class ShareCheckPage(BasePage):
    title = "Share Check"
    subtitle = "See what metadata could travel with an image before you send it"

    def __init__(
        self,
        session: SessionStore,
        controller: OperationController,
        settings: settings_mod.Settings,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.controller = controller
        self.settings = settings
        self.runner: Optional[TaskRunner] = None
        self._busy = False
        self._operation = ""
        self._has_result = False
        self._result_stale = False
        self._has_safe_copy = False
        self.last_assessment: Optional[ShareAssessment] = None
        self.last_safe_copy: Optional[SafeCopyResult] = None

        # Widgets populated when a result is rendered are referenced by tests
        # and by refresh logic; initialise them so the page never lacks them.
        self.profile_status_badge: Optional[Badge] = None
        self.verdict_label: Optional[QLabel] = None
        self.receiver_exposure_note: Optional[QLabel] = None
        self.safe_copy_state_badge: Optional[Badge] = None
        self.safe_copy_banner: Optional[Banner] = None
        self.safe_copy_path_value: Optional[PathValue] = None

        self.toolbar = self._build_toolbar()
        self.add(self.toolbar)

        self.banner = Banner()
        self.add(self.banner)

        self.stack = QStackedWidget()
        self.empty_state = EmptyState(
            "Check before you share",
            "Choose an image and where you plan to send it. MetaClean checks the "
            "metadata locally and never uploads the file. Platform behavior is "
            "shown only when it has been measured.",
            icon_name="share",
            action_text="Select image",
            action=self.choose_file,
            action_icon="image",
        )
        self.stack.addWidget(top_aligned(self.empty_state))

        self.result_host = QWidget()
        host_layout = QVBoxLayout(self.result_host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(18)
        self.assessment_card = Card(accent=True)
        self.assessment_body = self.assessment_card.body
        host_layout.addWidget(self.assessment_card)
        self.safe_copy_card = Card(tone="soft")
        self.safe_copy_card.setVisible(False)
        self.safe_copy_body = self.safe_copy_card.body
        host_layout.addWidget(self.safe_copy_card)
        host_layout.addStretch(1)
        self.stack.addWidget(top_aligned(self.result_host))
        self.add(self.stack, 1)

        self._set_busy(False)
        self._wire_dialog_dirs()

    # ------------------------------------------------------------------
    # Toolbar and empty state
    # ------------------------------------------------------------------
    def _build_toolbar(self) -> Card:
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(label("SHARE CHECK TARGET", "eyebrow"))
        top.addStretch(1)

        self.platform_combo = QComboBox()
        for key, name in services.share_check_platforms():
            self.platform_combo.addItem(name, key)
        self.platform_combo.setAccessibleName("Sharing platform")
        self.platform_combo.setToolTip("The app or service you plan to send the image through")
        top.addWidget(label("Platform", "muted"))
        top.addWidget(self.platform_combo)

        self.mode_combo = QComboBox()
        self.mode_combo.setAccessibleName("Sharing mode")
        self.mode_combo.setToolTip("How you plan to send the image")
        top.addWidget(label("Mode", "muted"))
        top.addWidget(self.mode_combo)

        self.scan_mode_combo = QComboBox()
        for key in config.SCAN_MODES:
            self.scan_mode_combo.addItem(SCAN_MODE_LABELS.get(key, key.title()), key)
        index = self.scan_mode_combo.findData(self.settings.default_scan_mode())
        if index >= 0:
            self.scan_mode_combo.setCurrentIndex(index)
        self.scan_mode_combo.setAccessibleName("Share Check scan mode")
        top.addWidget(label("Local scan", "muted"))
        top.addWidget(self.scan_mode_combo)
        card.add_layout(top)

        self.selector = ImageInput(
            "Image to share-check",
            multi=False,
            placeholder="Select the image you plan to send",
            hint="Read-only check — the original is never modified",
        )
        self.selector.paths_changed.connect(self._on_paths_changed)
        self.selector.validation_failed.connect(self._on_validation_failed)
        card.add(self.selector)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.check_button = themed_button(
            "Check image",
            "scan",
            role="onPrimary",
            size=16,
            variant="primary",
            tooltip="Scan locally and report sensitive metadata and the profile status",
        )
        self.check_button.setAccessibleName("Check the image for sharing")
        self.check_button.clicked.connect(self.start_check)
        actions.addWidget(self.check_button)

        self.safe_copy_button = themed_button(
            "Prepare safe copy",
            "clean",
            role="primary",
            size=16,
            variant="secondary",
            tooltip=(
                "Create a separate copy cleaned with the maximum profile and verify "
                "it independently. The original is never modified."
            ),
        )
        self.safe_copy_button.setAccessibleName(
            "Prepare a verified safe copy for sharing"
        )
        self.safe_copy_button.clicked.connect(self.start_safe_copy)
        actions.addWidget(self.safe_copy_button)
        actions.addStretch(1)
        card.add_layout(actions)

        card.add(
            label(
                "Cleaning before sending is the protection. Metadata stripped by a "
                "platform cannot be recovered, and platform stripping is never guaranteed.",
                "faint",
                wrap=True,
            )
        )

        self._populate_modes(str(self.platform_combo.currentData() or "whatsapp"), None)
        self.platform_combo.currentIndexChanged.connect(self._on_platform_changed)
        self.mode_combo.currentIndexChanged.connect(self._on_target_changed)
        self.scan_mode_combo.currentIndexChanged.connect(self._on_target_changed)
        return card

    def _populate_modes(self, platform_key: str, preferred: Optional[str]) -> None:
        self.mode_combo.blockSignals(True)
        self.mode_combo.clear()
        for key, name in services.share_check_modes(platform_key):
            self.mode_combo.addItem(name, key)
        if preferred:
            index = self.mode_combo.findData(preferred)
            if index >= 0:
                self.mode_combo.setCurrentIndex(index)
        self.mode_combo.blockSignals(False)

    # ------------------------------------------------------------------
    # Signals and state
    # ------------------------------------------------------------------
    def _on_platform_changed(self) -> None:
        preferred = str(self.mode_combo.currentData() or "")
        platform_key = str(self.platform_combo.currentData() or "whatsapp")
        self._populate_modes(platform_key, preferred)
        self._mark_target_changed()

    def _on_target_changed(self) -> None:
        self._mark_target_changed()

    def _mark_target_changed(self) -> None:
        self._invalidate_result(
            "The sharing target or scan mode changed. Run a new check."
        )
        self._update_buttons()
        self._update_empty_state()

    def _on_paths_changed(self, _paths) -> None:
        self._invalidate_result("The selected image changed. Run a new check.")
        self._update_buttons()
        self._update_empty_state()

    def _on_validation_failed(self, title: str, message: str) -> None:
        self.banner.show_message("warning", title, scrub_paths(message))

    def _invalidate_result(self, reason: str = "") -> None:
        self._result_stale = False
        had_result = self._has_result or self._has_safe_copy
        self._has_result = False
        self._has_safe_copy = False
        if not had_result:
            return
        self.last_assessment = None
        self.last_safe_copy = None
        clear_layout(self.assessment_body)
        clear_layout(self.safe_copy_body)
        self.safe_copy_card.setVisible(False)
        self.assessment_card.setVisible(True)
        self.profile_status_badge = None
        self.verdict_label = None
        self.receiver_exposure_note = None
        self.safe_copy_state_badge = None
        self.safe_copy_banner = None
        self.safe_copy_path_value = None
        self.stack.setCurrentIndex(0)
        self._update_buttons()
        self._update_empty_state()
        if reason:
            self.banner.show_message("info", "Previous Share Check cleared", reason)

    def _update_empty_state(self) -> None:
        if self._busy:
            if self._operation == "safe_copy":
                self.empty_state.set_content(
                    "Preparing safe copy…",
                    "Cleaning a separate copy with the maximum profile and verifying "
                    "it independently. The original is not modified.",
                )
            else:
                self.empty_state.set_content(
                    "Checking image…",
                    "Scanning metadata locally. Nothing is uploaded and the original "
                    "is not modified.",
                )
            self.empty_state.set_action_visible(False)
            return
        if self.selector.path():
            self.empty_state.set_content(
                "Ready to check",
                "Run Share Check to see what metadata is embedded and whether this "
                "platform profile has been measured.",
            )
            self.empty_state.set_action("Check now", self.start_check, "scan")
        else:
            self.empty_state.set_content(
                "Check before you share",
                "Choose an image and where you plan to send it. MetaClean checks the "
                "metadata locally and never uploads the file. Platform behavior is "
                "shown only when it has been measured.",
            )
            self.empty_state.set_action("Select image", self.choose_file, "image")
        self.empty_state.set_action_visible(True)

    def _update_buttons(self) -> None:
        ready = bool(self.selector.path()) and not self._busy
        self.check_button.setEnabled(ready)
        self.safe_copy_button.setEnabled(ready)

    def _set_busy(self, busy: bool, operation: str = "") -> None:
        self._busy = busy
        self._operation = operation if busy else ""
        self.selector.set_enabled(not busy)
        self.platform_combo.setEnabled(not busy)
        self.mode_combo.setEnabled(not busy)
        self.scan_mode_combo.setEnabled(not busy)
        self.check_button.setText(
            "Checking…" if busy and self._operation == "check" else "Check image"
        )
        self.safe_copy_button.setText(
            "Preparing safe copy…"
            if busy and self._operation == "safe_copy"
            else "Prepare safe copy"
        )
        self._update_buttons()
        self._update_empty_state()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def choose_file(self) -> None:
        if not self._busy:
            self.selector.browse()

    def load_path(self, path: str) -> None:
        self.selector.set_path(path)

    def _current_target(self) -> tuple[str, str, str]:
        return (
            str(self.platform_combo.currentData() or ""),
            str(self.mode_combo.currentData() or ""),
            str(self.scan_mode_combo.currentData() or "standard"),
        )

    def start_check(self) -> None:
        if self._busy:
            return
        image_path = self.selector.path()
        if not image_path:
            self.banner.show_message(
                "warning", "No image selected", "Choose an image to check before sharing."
            )
            return
        platform_key, mode_key, scan_mode = self._current_target()
        if services.share_check_profile(platform_key, mode_key) is None:
            self.banner.show_message(
                "warning",
                "Unknown sharing target",
                "Choose a supported platform and mode before checking the image.",
            )
            return
        if not self.controller.begin("Checking image for sharing…"):
            return
        self.banner.setVisible(False)
        self._invalidate_result()
        self._set_busy(True, "check")
        self.stack.setCurrentIndex(0)

        def work(progress, _file_progress):
            progress(1, 2, "Scanning metadata locally…")
            assessment = services.share_check_assess(
                image_path,
                platform_key,
                mode_key,
                scan_mode=scan_mode,
            )
            progress(2, 2, "Share Check complete")
            return assessment

        self.runner = TaskRunner(work, self)
        self.runner.progress.connect(self.controller.update)
        self.runner.finished.connect(self._on_assessed)
        self.runner.failed.connect(self._on_check_failed)
        self.runner.start()

    # Kept as an explicit alias for callers/tests that name the check action.
    start_assessment = start_check

    def _on_assessed(self, assessment: ShareAssessment) -> None:
        self._set_busy(False)
        self._has_result = True
        self._result_stale = False
        self.last_assessment = assessment
        level = "warning" if not assessment.measured_profile else "info"
        self.controller.end("Share Check complete", level)
        self._render_assessment(assessment)

    def _on_check_failed(self, message: str) -> None:
        self._set_busy(False)
        self._has_result = False
        self.controller.end("Share Check failed", "error")
        self.banner.show_message("error", "Share Check failed", scrub_paths(message))
        self.stack.setCurrentIndex(0)
        self._update_empty_state()

    def start_safe_copy(self) -> None:
        if self._busy:
            return
        image_path = self.selector.path()
        if not image_path:
            self.banner.show_message(
                "warning",
                "No image selected",
                "Choose an image before preparing a safe copy.",
            )
            return
        _platform_key, _mode_key, scan_mode = self._current_target()
        if not self.controller.begin("Preparing a verified safe copy…"):
            return
        keep_result = self._has_result
        if not keep_result:
            self.banner.setVisible(False)
            self.stack.setCurrentIndex(0)
        self._set_busy(True, "safe_copy")

        def work(progress, _file_progress):
            progress(
                1,
                2,
                "Cleaning with the maximum profile into a separate file…",
            )
            result = services.prepare_share_safe_copy(
                image_path, output_dir=None, scan_mode=scan_mode
            )
            progress(2, 2, "Independent verification complete")
            return result

        self.runner = TaskRunner(work, self)
        self.runner.progress.connect(self.controller.update)
        self.runner.finished.connect(self._on_safe_copy_finished)
        self.runner.failed.connect(self._on_safe_copy_failed)
        self.runner.start()

    prepare_safe_copy = start_safe_copy

    def _on_safe_copy_finished(self, result: SafeCopyResult) -> None:
        self._set_busy(False)
        self._has_safe_copy = True
        self.last_safe_copy = result
        if result.state == SAFE_COPY_VERIFIED_CLEAN and result.original_unchanged:
            level = "success"
            message = "Safe copy verified clean"
        elif result.state == SAFE_COPY_RESIDUAL_RISK:
            level = "warning"
            message = "Safe copy needs review"
        else:
            level = "error"
            message = "Safe copy unverified"
        self.controller.end(message, level)
        self._render_safe_copy(result)

    def _on_safe_copy_failed(self, message: str) -> None:
        self._set_busy(False)
        self._has_safe_copy = True
        self.controller.end("Safe copy failed", "error")
        self._render_safe_copy_error(scrub_paths(message))

    # ------------------------------------------------------------------
    # Rendering: assessment
    # ------------------------------------------------------------------
    def _render_assessment(self, assessment: ShareAssessment) -> None:
        clear_layout(self.assessment_body)
        clear_layout(self.safe_copy_body)
        self.safe_copy_card.setVisible(False)
        self._has_safe_copy = False
        self.last_safe_copy = None
        self.safe_copy_state_badge = None
        self.safe_copy_banner = None
        self.safe_copy_path_value = None
        self.assessment_card.setVisible(True)
        self.stack.setCurrentIndex(1)

        measured = assessment.measured_profile
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(label("SHARE CHECK VERDICT", "eyebrow"))
        header.addStretch(1)
        self.profile_status_badge = Badge(
            assessment.profile.status, "CLEAN" if measured else "WARNING"
        )
        self.profile_status_badge.setAccessibleName(
            f"Profile status: {assessment.profile.status}"
        )
        header.addWidget(self.profile_status_badge)
        self.assessment_body.addLayout(header)

        if measured:
            self.banner.show_message(
                "info",
                "Measured platform profile",
                assessment.verdict,
            )
        else:
            self.banner.show_message(
                "warning",
                "Platform behavior not measured yet",
                assessment.verdict,
            )

        self.verdict_label = label(assessment.verdict, "sectionTitle", wrap=True)
        self.verdict_label.setAccessibleName("Share Check verdict")
        self.assessment_body.addWidget(self.verdict_label)

        summary = KeyValueGrid("WHAT WAS CHECKED")
        summary.add_row("Target", Path(assessment.image_path).name)
        summary.add_row(
            "Platform / mode",
            f"{assessment.profile.platform} · {assessment.profile.mode}",
        )
        summary.add_row("Profile status", assessment.profile.status)
        summary.add_row(
            "Heuristic privacy score",
            f"{assessment.privacy_score}/100 ({assessment.overall_risk}) — "
            "additive rule-based score, not a probability",
        )
        summary.add_row("Sensitive findings", str(assessment.total_sensitive))
        summary.add_row("Scan depth", assessment.scan_mode)
        summary.add_row("Backend", assessment.scanner_backend)
        summary.add_row("Values shown", "Masked by default ([MASKED])")
        self.assessment_body.addWidget(summary)

        self.assessment_body.addWidget(
            label("SENSITIVE METADATA PRESENT", "statLabel")
        )
        if not assessment.sensitive_categories:
            self.assessment_body.addWidget(
                label(
                    "No sensitive metadata was detected by the local scan.",
                    "muted",
                    wrap=True,
                )
            )
        else:
            for category in assessment.sensitive_categories:
                row = QHBoxLayout()
                row.setSpacing(8)
                row.addWidget(label(category.label, "muted"), 0)
                row.addStretch(1)
                row.addWidget(
                    Badge(
                        f"{category.count} field(s) · {risk_label(category.highest_risk)}",
                        category.highest_risk,
                    )
                )
                self.assessment_body.addLayout(row)
                for finding in category.findings:
                    finding_row = QHBoxLayout()
                    finding_row.setSpacing(9)
                    finding_row.addWidget(
                        Badge(finding.risk_level, finding.risk_level)
                    )
                    finding_row.addWidget(label(finding.tag_name, "muted"), 0)
                    finding_row.addWidget(
                        label(finding.value_preview, "faint"), 1
                    )
                    self.assessment_body.addLayout(finding_row)

        self.assessment_body.addWidget(label("RECEIVER EXPOSURE", "statLabel"))
        if measured and assessment.receiver_exposures:
            for exposure in assessment.receiver_exposures:
                behavior_label = exposure.behavior.replace("_", " ").upper()
                row = QHBoxLayout()
                row.setSpacing(8)
                row.addWidget(label(exposure.label, "muted"), 0)
                row.addWidget(Badge(behavior_label, "NEUTRAL"))
                row.addStretch(1)
                self.assessment_body.addLayout(row)
                self.assessment_body.addWidget(
                    label(exposure.prediction, "muted", wrap=True)
                )
                self.assessment_body.addWidget(
                    label(exposure.basis, "faint", wrap=True)
                )
        else:
            self.receiver_exposure_note = label(
                "Receiver exposure: not measured yet — no prediction is made.",
                "muted",
                wrap=True,
            )
            self.assessment_body.addWidget(self.receiver_exposure_note)

        if assessment.limitations:
            self.assessment_body.addWidget(label("SCAN LIMITATIONS", "statLabel"))
            for limitation in assessment.limitations[:12]:
                self.assessment_body.addWidget(
                    label(f"• {scrub_paths(limitation)}", "faint", wrap=True)
                )

        self.assessment_body.addWidget(label("BEFORE YOU SEND", "statLabel"))
        for rule in assessment.copy_rules:
            self.assessment_body.addWidget(
                label(f"• {rule}", "faint", wrap=True)
            )
        self.assessment_body.addWidget(
            label(
                "Sensitive values are masked by default in this view.",
                "faint",
                wrap=True,
            )
        )

    # ------------------------------------------------------------------
    # Rendering: safe copy
    # ------------------------------------------------------------------
    def _render_safe_copy(self, result: SafeCopyResult) -> None:
        clear_layout(self.safe_copy_body)
        if not self._has_result:
            clear_layout(self.assessment_body)
            self.assessment_card.setVisible(False)
        self.safe_copy_card.setVisible(True)
        self.stack.setCurrentIndex(1)

        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(label("SAFE COPY (MAXIMUM PROFILE)", "eyebrow"))
        header.addStretch(1)
        self.safe_copy_state_badge = Badge(
            result.state, _safe_copy_badge_level(result.state)
        )
        self.safe_copy_state_badge.setAccessibleName(f"Safe copy state: {result.state}")
        header.addWidget(self.safe_copy_state_badge)
        self.safe_copy_body.addLayout(header)

        state = result.state
        reason = scrub_paths(result.reason or "")
        if state == SAFE_COPY_VERIFIED_CLEAN and result.original_unchanged:
            title = "VERIFIED CLEAN"
            message = (
                "The safe copy was independently verified clean. "
                "The original was not modified."
            )
            level = "success"
        elif state == SAFE_COPY_RESIDUAL_RISK:
            title = "RESIDUAL RISK"
            message = (
                reason
                or "Non-structural metadata remains in the safe copy."
            ) + " Review the details before sharing it."
            level = "warning"
        else:
            title = "UNVERIFIED"
            message = (
                reason
                or "The safe copy could not be verified."
            ) + " Do not rely on this copy without re-checking."
            level = "error"
        self.safe_copy_banner = Banner()
        self.safe_copy_banner.show_message(level, title, message)
        self.safe_copy_body.addWidget(self.safe_copy_banner)

        if result.output_path is not None:
            self.safe_copy_body.addWidget(label("Output file", "muted"))
            self.safe_copy_path_value = PathValue(str(result.output_path))
            self.safe_copy_body.addWidget(self.safe_copy_path_value)
        else:
            self.safe_copy_path_value = None
            self.safe_copy_body.addWidget(
                label("Output file: none — no safe copy was created.", "muted", wrap=True)
            )

        summary = KeyValueGrid("SAFE COPY DETAILS")
        summary.add_row("State", result.state)
        summary.add_row("Original unchanged", "yes" if result.original_unchanged else "NO")
        summary.add_row("Profile", result.profile)
        summary.add_row("Verification state", result.verification_state or "—")
        summary.add_row("Method", result.method_used or "—")
        if result.output_created:
            summary.add_row("Bytes saved", f"{result.bytes_saved:,}")
        summary.add_row(
            "Sensitive values",
            "Masked ([MASKED])" if result.remaining_sensitive else "None remaining",
        )
        self.safe_copy_body.addWidget(summary)

        if result.residual_reasons:
            self.safe_copy_body.addWidget(label("RESIDUAL REASONS", "statLabel"))
            for residual in result.residual_reasons[:12]:
                self.safe_copy_body.addWidget(
                    label(f"• {scrub_paths(residual)}", "faint", wrap=True)
                )

        if result.remaining_sensitive:
            self.safe_copy_body.addWidget(
                label("REMAINING SENSITIVE FIELDS (MASKED)", "statLabel")
            )
            for item in result.remaining_sensitive[:20]:
                row = QHBoxLayout()
                row.setSpacing(9)
                row.addWidget(
                    Badge(
                        str(item.get("risk_level", "UNKNOWN")),
                        str(item.get("risk_level", "NEUTRAL")),
                    )
                )
                row.addWidget(label(str(item.get("tag_name", "")), "muted"), 0)
                row.addWidget(
                    label(str(item.get("value_preview", "[MASKED]")), "faint"), 1
                )
                self.safe_copy_body.addLayout(row)

        if result.limitations:
            self.safe_copy_body.addWidget(label("VERIFICATION LIMITATIONS", "statLabel"))
            for limitation in result.limitations[:12]:
                self.safe_copy_body.addWidget(
                    label(f"• {scrub_paths(limitation)}", "faint", wrap=True)
                )

        self.safe_copy_body.addWidget(
            label(
                "A platform can still strip or alter metadata. Cleaning before sending "
                "is the protection; platform stripping is never guaranteed.",
                "faint",
                wrap=True,
            )
        )

    def _render_safe_copy_error(self, message: str) -> None:
        clear_layout(self.safe_copy_body)
        if not self._has_result:
            clear_layout(self.assessment_body)
            self.assessment_card.setVisible(False)
        self.safe_copy_card.setVisible(True)
        self.stack.setCurrentIndex(1)

        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(label("SAFE COPY (MAXIMUM PROFILE)", "eyebrow"))
        header.addStretch(1)
        self.safe_copy_state_badge = Badge(SAFE_COPY_UNVERIFIED, "DANGER")
        self.safe_copy_state_badge.setAccessibleName(
            "Safe copy state: UNVERIFIED"
        )
        header.addWidget(self.safe_copy_state_badge)
        self.safe_copy_body.addLayout(header)

        self.safe_copy_banner = Banner()
        self.safe_copy_banner.show_message(
            "error",
            "UNVERIFIED",
            sanitize_text(message, limit=1200) or "The safe copy could not be verified.",
        )
        self.safe_copy_body.addWidget(self.safe_copy_banner)
        self.safe_copy_path_value = None
        self.safe_copy_body.addWidget(
            label("Output file: not certified.", "muted", wrap=True)
        )
