"""Report generation and preview page."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

import config
from metaclean_gui import services, settings as settings_mod
from metaclean_gui.labels import (
    SCAN_MODE_LABELS,
    human_bytes,
    outcome_badge_level,
    outcome_headline,
)
from metaclean_gui.pages.base import BasePage
from metaclean_gui.session import SessionStore
from metaclean_gui.util import (
    ask_confirm,
    clear_layout,
    label,
    open_in_file_manager,
    safe_error_text,
    scrub_paths,
    themed_button,
)
from metaclean_gui.widgets.cards import (
    Badge,
    Banner,
    Card,
    EmptyState,
    KeyValueGrid,
    RiskSummaryCard,
)
from metaclean_gui.widgets.file_selector import PathSelector
from metaclean_gui.workers import OperationController, TaskRunner

# Qt's rich-text engine does not support CSS custom properties or CSS grid, so
# the exported report's own stylesheet renders as unstyled text.  This
# display-only stylesheet is built from the active theme tokens so the preview is
# legible in both light and dark themes; the exported file is untouched.
def preview_css(theme=None) -> str:
    if theme is None:
        from metaclean_gui import theme as theme_mod

        theme = theme_mod.current_theme()
    return f"""
body {{ background:{theme.surface}; color:{theme.text}; font-size:13px; }}
header {{ padding:4px 0 10px; border-bottom:1px solid {theme.border}; }}
header h1 {{ color:{theme.text}; font-size:22px; }}
header p {{ color:{theme.muted}; }}
h1, h2, h3 {{ color:{theme.text}; }}
.card {{ background:{theme.surface}; border:1px solid {theme.border}; padding:10px 12px; margin:8px 0; }}
.stat {{ background:{theme.surface_alt}; border:1px solid {theme.border}; padding:7px 9px; margin:4px 0; }}
.stat .n {{ color:{theme.text}; font-size:17px; font-weight:700; }}
.stat .l {{ color:{theme.muted}; font-size:10px; }}
table {{ border-collapse:collapse; }}
th {{ background:{theme.surface_alt}; color:{theme.text}; padding:5px; }}
td {{ border-bottom:1px solid {theme.border}; color:{theme.text}; padding:5px; }}
.badge {{ color:{theme.bg}; font-weight:700; padding:2px 6px; }}
.b-crit {{ background:{theme.critical}; }}
.b-high {{ background:{theme.danger}; }}
.b-med {{ background:{theme.warning}; }}
.b-low {{ background:{theme.success}; }}
.b-clean {{ background:{theme.success}; }}
.b-info {{ background:{theme.info}; }}
.b-warn {{ background:{theme.warning}; }}
.b-fail {{ background:{theme.danger}; }}
.muted {{ color:{theme.muted}; }}
.small {{ font-size:11px; }}
.note {{ background:{theme.warning_soft}; border-left:3px solid {theme.warning}; padding:8px 10px; }}
code {{ font-family:monospace; font-size:11px; color:{theme.text}; }}
footer {{ color:{theme.muted}; padding:10px 0; }}
"""


class ReportsPage(BasePage):
    title = "Reports"
    subtitle = "Generate redacted JSON, CSV or HTML audit reports"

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
        self._bundle = None
        self._bundle_options: Optional[tuple] = None
        self._output_manual = False
        self._results_stale = False

        self.toolbar = self._build_toolbar()
        self.add(self.toolbar)
        self.banner = Banner()
        self.add(self.banner)
        self.empty_state = EmptyState(
            "No report preview",
            "Select an image to audit, then generate a preview. Reports are built by the "
            "existing MetaClean backend, redacted by default, and written atomically.",
            icon_name="reports",
            action_text="Select image",
            action=self.choose_file,
            action_icon="image",
        )
        self.add(self.empty_state)

        self.summary_card = Card()
        self.summary_card.setVisible(False)
        self.summary_body = QVBoxLayout()
        self.summary_body.setContentsMargins(0, 0, 0, 0)
        self.summary_body.setSpacing(12)
        self.summary_card.add_layout(self.summary_body)
        self.add(self.summary_card)

        self.preview_card = Card()
        self.preview_card.setVisible(False)
        preview_header = QHBoxLayout()
        preview_header.setSpacing(9)
        preview_header.addWidget(label("REPORT PREVIEW", "eyebrow"), 1)
        self.preview_meta = label("", "faint")
        preview_header.addWidget(self.preview_meta)
        self.preview_card.add_layout(preview_header)
        self.preview_note = label("", "faint", wrap=True)
        self.preview_card.add(self.preview_note)

        self.preview_stack = QStackedWidget()
        self.html_preview = QTextBrowser()
        self.html_preview.setOpenExternalLinks(False)
        self.html_preview.setOpenLinks(False)
        self.html_preview.setMinimumHeight(360)
        self.html_preview.setAccessibleName("HTML report preview")
        self.json_preview = QPlainTextEdit()
        self.json_preview.setReadOnly(True)
        self.json_preview.setMinimumHeight(360)
        self.json_preview.setAccessibleName("JSON report preview")
        # L5: the JSON preview is always monospace and follows the theme.
        self.json_preview.setStyleSheet(
            "QPlainTextEdit { font-family: 'JetBrains Mono', 'Fira Code', "
            "'DejaVu Sans Mono', 'Consolas', monospace; font-size: 9.5pt; }"
        )
        self.preview_stack.addWidget(self.html_preview)
        self.preview_stack.addWidget(self.json_preview)
        self.preview_card.add(self.preview_stack, 1)
        self.add(self.preview_card)

        self.export_card = Card(tone="alt")
        self.export_card.setVisible(False)
        self.export_card.body.addWidget(label("EXPORT REPORT", "eyebrow"))
        self.output_selector = PathSelector(
            "Report file",
            mode="save_file",
            placeholder="Choose where to write the report",
            hint="Staged and written atomically",
            file_filter="HTML (*.html);;JSON (*.json);;CSV (*.csv);;All files (*)",
        )
        self.output_selector.line_edit.textEdited.connect(self._mark_output_manual)
        self.output_selector.user_selected.connect(self._mark_output_manual)
        self.output_selector.paths_changed.connect(self._on_output_paths_changed)
        self.export_card.add(self.output_selector)
        export_row = QHBoxLayout()
        self.export_status = label("", "faint")
        export_row.addWidget(self.export_status, 1)
        self.export_button = themed_button(
            "Export report", "reports", role="onPrimary", size=16, variant="primary"
        )
        self.export_button.clicked.connect(self.start_export)
        export_row.addWidget(self.export_button)
        self.open_button = themed_button(
            "Open folder", "folder", role="muted", size=16, variant="ghost"
        )
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self._open_last)
        export_row.addWidget(self.open_button)
        self.export_card.add_layout(export_row)
        self.add(self.export_card)
        self.add_stretch(1)
        self._last_export: Optional[Path] = None

        self.mode_combo.currentIndexChanged.connect(self._on_options_changed)
        self.profile_combo.currentIndexChanged.connect(self._on_options_changed)
        self._set_busy(False)
        self._wire_dialog_dirs()

    def refresh_theme(self) -> None:
        """Re-render the HTML preview with the active theme's colours (L5)."""
        if self._bundle is not None:
            self._render_preview(self._bundle)

    # ------------------------------------------------------------------
    def _build_toolbar(self) -> Card:
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(label("REPORT SOURCE", "eyebrow"))
        top.addStretch(1)
        self.mode_combo = QComboBox()
        for key in config.SCAN_MODES:
            self.mode_combo.addItem(SCAN_MODE_LABELS.get(key, key.title()), key)
        index = self.mode_combo.findData(self.settings.default_scan_mode())
        if index >= 0:
            self.mode_combo.setCurrentIndex(index)
        top.addWidget(label("Scan mode", "muted"))
        top.addWidget(self.mode_combo)
        self.preview_button = themed_button(
            "Generate preview", "reports", role="onPrimary", size=16, variant="primary"
        )
        self.preview_button.clicked.connect(self.start_preview)
        top.addWidget(self.preview_button)
        card.add_layout(top)

        self.image_selector = PathSelector(
            "Source image",
            mode="open_file",
            placeholder="Select the image to audit",
            hint="Read-only",
        )
        self.image_selector.paths_changed.connect(self._on_source_changed)
        card.add(self.image_selector)

        options = QHBoxLayout()
        options.setSpacing(12)
        options.addWidget(label("Format", "muted"))
        self.format_combo = QComboBox()
        self.format_combo.addItem("HTML", "html")
        self.format_combo.addItem("JSON", "json")
        self.format_combo.addItem("CSV", "csv")
        self.format_combo.setAccessibleName("Report format")
        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        options.addWidget(self.format_combo)
        self.redact_check = QCheckBox("Redact sensitive values and paths")
        self.redact_check.setChecked(True)
        self.redact_check.setAccessibleName("Redact sensitive values and paths")
        self.redact_check.toggled.connect(self._on_redact_changed)
        options.addWidget(self.redact_check)
        options.addStretch(1)
        card.add_layout(options)

        self.redact_note = label(
            "Redacted reports withhold metadata values, filenames, GPS data and absolute paths. "
            "Unredacted export is an explicit opt-in.",
            "faint",
            wrap=True,
        )
        card.add(self.redact_note)

        compare_row = QHBoxLayout()
        compare_row.setSpacing(12)
        self.cleaned_check = QCheckBox("Include verification of a cleaned image")
        self.cleaned_check.toggled.connect(self._on_cleaned_toggled)
        compare_row.addWidget(self.cleaned_check)
        self.profile_combo = QComboBox()
        self.profile_combo.addItem("No profile", "")
        for key, name in services.profile_choices():
            if key == "custom":
                continue  # report verification has no category picker
            self.profile_combo.addItem(name, key)
        compare_row.addWidget(self.profile_combo)
        compare_row.addStretch(1)
        card.add_layout(compare_row)

        self.cleaned_selector = PathSelector(
            "Cleaned image (optional)",
            mode="open_file",
            placeholder="Select the cleaned output to verify against the original",
            hint="Optional",
        )
        self.cleaned_selector.paths_changed.connect(self._invalidate)
        self.cleaned_selector.setVisible(False)
        card.add(self.cleaned_selector)
        return card

    # ------------------------------------------------------------------
    def _on_source_changed(self, paths) -> None:
        if paths and not self._output_manual:
            self._suggest_output()
        self._invalidate("The source image changed. Generate a new report preview.")

    def _on_cleaned_toggled(self, checked: bool) -> None:
        self.cleaned_selector.setVisible(checked)
        self._invalidate("The verification target changed. Generate a new report preview.")

    def _on_options_changed(self) -> None:
        self._mark_stale(
            "Scan mode or verification profile changed. This preview came from the previous options."
        )

    def _on_format_changed(self) -> None:
        if not self._output_manual:
            self._suggest_output()
        if self._bundle is not None:
            self._rebuild_cached_preview()
        self._invalidate_export_only()

    def _on_redact_changed(self, checked: bool) -> None:
        if not checked:
            confirmed = self.confirmer(
                self,
                "Unredacted report preview",
                "This preview and export may contain metadata values, GPS data, filenames and paths.",
                details=(
                    "The desktop application does not log this preview, but the report file is "
                    "intentionally sensitive. Share it only with people you trust."
                ),
                confirm_text="Continue unredacted",
                cancel_text="Keep redacted",
                danger=True,
            )
            if not confirmed:
                self.redact_check.blockSignals(True)
                self.redact_check.setChecked(True)
                self.redact_check.blockSignals(False)
                return
            self.redact_note.setText(
                "UNREDACTED REPORT: metadata values and identifying paths may be present. "
                "Treat the output as sensitive."
            )
        else:
            self.redact_note.setText(
                "Redacted reports withhold metadata values, filenames, GPS data and absolute paths. "
                "Unredacted export is an explicit opt-in."
            )
        if self._bundle is not None:
            self._rebuild_cached_preview()
        self._invalidate_export_only()

    def _mark_output_manual(self, _value) -> None:
        self._output_manual = True

    def _on_output_paths_changed(self, paths) -> None:
        if not paths:
            self._output_manual = False
        self._update_buttons()

    def _suggest_output(self) -> None:
        source = self.image_selector.path()
        fmt = self.format_combo.currentData() or "html"
        if not source:
            return
        self.output_selector.set_path(
            self.settings.suggested_report_path(source, str(fmt))
        )

    def _invalidate(self, reason: str = "") -> None:
        self._results_stale = False
        had_preview = self._bundle is not None
        self._bundle = None
        self._bundle_options = None
        self.summary_card.setVisible(False)
        self.preview_card.setVisible(False)
        self.export_card.setVisible(False)
        self._update_buttons()
        self._update_empty_state()
        if reason and had_preview:
            self.banner.show_message("info", "Report preview cleared", reason)

    def _mark_stale(self, reason: str) -> None:
        """Keep the generated preview visible but mark it as outdated."""
        if self._bundle is None:
            return
        self._results_stale = True
        self.banner.show_message(
            "warning",
            "Results from previous settings",
            reason + " Generate a new preview before exporting.",
            action_text="Generate preview",
            action=self.start_preview,
        )
        self._update_buttons()

    def _update_empty_state(self) -> None:
        if self._bundle is not None:
            self.empty_state.setVisible(False)
            return
        self.empty_state.setVisible(True)
        if self._busy:
            self.empty_state.set_content(
                "Preparing report…",
                "Reading metadata and building a redacted preview. The source image is not modified.",
            )
            self.empty_state.set_action_visible(False)
            return
        source = self.image_selector.path()
        if not source:
            self.empty_state.set_content(
                "No report preview",
                "Select an image to audit, then generate a preview. Reports are built by the "
                "existing MetaClean backend, redacted by default, and written atomically.",
            )
            self.empty_state.set_action("Select image", self.choose_file, "image")
        elif self.cleaned_check.isChecked() and not self.cleaned_selector.path():
            self.empty_state.set_content(
                "Cleaned image required",
                "Choose the cleaned image to include in the verification comparison, then "
                "generate the report preview.",
            )
            self.empty_state.set_action(
                "Select cleaned image", self.cleaned_selector.browse, "image"
            )
        else:
            self.empty_state.set_content(
                "Preview not generated",
                "The selected image is ready. Generate a preview to inspect the report before "
                "exporting. Redaction stays enabled by default.",
            )
            self.empty_state.set_action(
                "Generate preview", self.start_preview, "reports"
            )
        self.empty_state.set_action_visible(True)

    def _invalidate_export_only(self) -> None:
        if self._bundle is None:
            self.export_card.setVisible(False)
        self._update_buttons()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.image_selector.set_enabled(not busy)
        self.cleaned_selector.set_enabled(not busy)
        self.cleaned_check.setEnabled(not busy)
        self.profile_combo.setEnabled(not busy)
        self.mode_combo.setEnabled(not busy)
        self.format_combo.setEnabled(not busy)
        self.redact_check.setEnabled(not busy)
        self.preview_button.setText("Preparing…" if busy else "Generate preview")
        self.export_button.setText(
            "Exporting…" if busy and self._bundle is not None else "Export report"
        )
        self._update_buttons()
        self._update_empty_state()

    def _current_options(self) -> tuple:
        cleaned = self.cleaned_selector.path() if self.cleaned_check.isChecked() else ""
        source = self.image_selector.path()
        return (
            source,
            self._file_signature(source),
            cleaned,
            self._file_signature(cleaned) if cleaned else None,
            str(self.mode_combo.currentData() or "standard"),
            str(self.profile_combo.currentData() or ""),
            str(self.format_combo.currentData() or "html"),
            bool(self.redact_check.isChecked()),
        )

    @staticmethod
    def _file_signature(path: str) -> Optional[tuple]:
        if not path:
            return None
        try:
            stat = Path(path).stat()
            return (stat.st_size, stat.st_mtime_ns)
        except (OSError, ValueError):
            return None

    def _bundle_is_current(self) -> bool:
        return self._bundle is not None and self._bundle_options == self._current_options()

    def _update_buttons(self) -> None:
        source_ok = bool(self.image_selector.path())
        if self.cleaned_check.isChecked():
            source_ok = source_ok and bool(self.cleaned_selector.path())
        self.preview_button.setEnabled(source_ok and not self._busy)
        self.export_button.setEnabled(
            self._bundle_is_current()
            and not self._results_stale
            and bool(self.output_selector.path())
            and not self._busy
        )
        self.open_button.setEnabled(self._last_export is not None and self._last_export.exists())
        if self._results_stale:
            self.export_status.setText(
                "These results came from previous settings. Generate a new preview before exporting."
            )
        else:
            self.export_status.setText(
                "Preview is ready. Exporting uses the current redaction setting."
                if self._bundle_is_current()
                else "Generate a preview before exporting."
            )

    # ------------------------------------------------------------------
    def choose_file(self) -> None:
        if not self._busy:
            self.image_selector.browse()

    def load_file(self, path: str) -> None:
        self.image_selector.set_path(path)

    def load_cleaned(self, original: str, cleaned: str) -> None:
        """Preload a source plus its cleaned output for a verification report."""
        self.image_selector.set_path(original)
        self.cleaned_check.setChecked(True)
        self.cleaned_selector.set_path(cleaned)

    def start_preview(self) -> None:
        if self._busy:
            return
        source = self.image_selector.path()
        if not source:
            self.banner.show_message("warning", "No source image", "Choose an image to audit.")
            return
        cleaned = self.cleaned_selector.path() if self.cleaned_check.isChecked() else None
        if self.cleaned_check.isChecked() and not cleaned:
            self.banner.show_message(
                "warning", "No cleaned image", "Choose the cleaned image to verify."
            )
            return
        if not self.redact_check.isChecked():
            # The redaction toggle already asked; this covers programmatic changes.
            pass
        if not self.controller.begin("Preparing report preview…"):
            return
        self.banner.setVisible(False)
        self._results_stale = False
        self._set_busy(True)
        self.banner.show_message(
            "info",
            "Preparing report preview…",
            "Reading metadata and building the redacted preview. The source image is not modified.",
        )
        redact = self.redact_check.isChecked()
        fmt = self.format_combo.currentData() or "html"
        profile = str(self.profile_combo.currentData() or "") or None
        mode = self.mode_combo.currentData() or "standard"

        def work(progress, _file_progress):
            return services.prepare_report(
                image_path=source,
                scan_mode=mode,
                cleaned_path=cleaned,
                profile=profile,
                redact=redact,
                report_format=fmt,
                progress=progress,
            )

        self.runner = TaskRunner(work, self)
        self.runner.progress.connect(self.controller.update)
        self.runner.finished.connect(self._on_preview_ready)
        self.runner.failed.connect(self._on_preview_failed)
        self.runner.start()

    def _on_preview_ready(self, bundle) -> None:
        self._set_busy(False)
        self._bundle = bundle
        self._bundle_options = self._current_options()
        self._results_stale = False
        self.empty_state.setVisible(False)
        self._render_preview(bundle)
        self._render_summary(bundle)
        self.banner.setVisible(False)
        self.controller.end("Report preview ready", "success")
        self.export_card.setVisible(True)
        if not self.output_selector.path():
            self._suggest_output()
        self._update_buttons()

    def _on_preview_failed(self, message: str) -> None:
        self._set_busy(False)
        self._bundle = None
        self._bundle_options = None
        self.summary_card.setVisible(False)
        self.preview_card.setVisible(False)
        self.export_card.setVisible(False)
        self._update_buttons()
        self._update_empty_state()
        self.controller.end("Report preview failed", "error")
        self.banner.show_message("error", "Report preview failed", message)

    def _rebuild_cached_preview(self) -> None:
        if self._bundle is None:
            return
        fmt = self.format_combo.currentData() or "html"
        redact = self.redact_check.isChecked()
        try:
            bundle = services.build_report_preview(
                self._bundle.scan,
                verification=self._bundle.verification,
                redact=redact,
                report_format=fmt,
            )
        except Exception as exc:
            self._bundle = None
            self._bundle_options = None
            self.summary_card.setVisible(False)
            self.preview_card.setVisible(False)
            self.export_card.setVisible(False)
            self._update_buttons()
            self._update_empty_state()
            self.banner.show_message("error", "Preview could not be rebuilt", safe_error_text(exc))
            return
        self._bundle = bundle
        self._bundle_options = self._current_options()
        self._results_stale = False
        self._render_preview(bundle)
        self._render_summary(bundle)
        self._update_buttons()

    def _render_preview(self, bundle) -> None:
        self.preview_card.setVisible(True)
        fmt = bundle.report_format
        self.preview_meta.setText(f"{fmt.upper()} · {'REDACTED' if bundle.redact else 'UNREDACTED'}")
        if fmt == "json":
            self.json_preview.setPlainText(bundle.preview_json or "{}")
            self.preview_stack.setCurrentWidget(self.json_preview)
            self.preview_note.setText(
                "JSON preview is rendered as plain text. Export writes the same redacted/allowlisted structure."
            )
        else:
            html = bundle.preview_html or ""
            css = preview_css()
            if "</head>" in html:
                html = html.replace("</head>", f"<style>{css}</style></head>", 1)
            else:
                html = f"<style>{css}</style>{html}"
            self.html_preview.setHtml(html)
            self.html_preview.verticalScrollBar().setValue(0)
            self.preview_stack.setCurrentWidget(self.html_preview)
            self.preview_note.setText(
                "HTML preview is generated by the existing MetaClean report renderer "
                "and shown with a local readable stylesheet; the exported file keeps its "
                "original styling. No external assets or scripts are loaded."
                + (" CSV export uses the same report data; the preview shows its HTML rendering."
                   if fmt == "csv" else "")
            )

    def _render_summary(self, bundle) -> None:
        clear_layout(self.summary_body)
        self.summary_card.setVisible(True)
        scan = bundle.scan
        self.summary_body.addWidget(label("REPORT SUMMARY", "eyebrow"))
        top = QHBoxLayout()
        top.setSpacing(14)
        risk = RiskSummaryCard()
        risk.set_report(scan.privacy_report)
        top.addWidget(risk, 1)
        facts = KeyValueGrid("SOURCE FACTS")
        facts.add_row("File", scan.file_path.name)
        facts.add_row("Format", scan.validation.format_name or "Unknown")
        facts.add_row("Dimensions", (
            f"{scan.validation.dimensions[0]} × {scan.validation.dimensions[1]}"
            if scan.validation.dimensions else "—"
        ))
        facts.add_row("File size", human_bytes(scan.validation.file_size))
        facts.add_row("Embedded tags", str(scan.total_embedded_tags))
        facts.add_row("Redaction", "enabled" if bundle.redact else "DISABLED")
        top.addWidget(facts, 0)
        self.summary_body.addLayout(top)
        if bundle.verification:
            outcome = bundle.verification.outcome
            row = QHBoxLayout()
            row.setSpacing(9)
            row.addWidget(label("Included verification", "muted"))
            row.addWidget(Badge(outcome_headline(outcome), outcome_badge_level(outcome)))
            row.addStretch(1)
            self.summary_body.addLayout(row)
            self.summary_body.addWidget(
                label(scrub_paths(bundle.verification.outcome_reason), "faint", wrap=True)
            )

    # ------------------------------------------------------------------
    def start_export(self) -> None:
        if self._busy or self._bundle is None:
            return
        if not self._bundle_is_current() or self._results_stale:
            self.banner.show_message(
                "warning",
                "Preview is out of date",
                "These results came from previous settings. Generate a new preview before exporting.",
                action_text="Generate preview",
                action=self.start_preview,
            )
            return
        output_path = self.output_selector.path()
        if not output_path:
            self.banner.show_message("warning", "No report path", "Choose where to write the report.")
            return
        redact = self.redact_check.isChecked()
        output_exists = Path(output_path).exists()
        if not redact or output_exists:
            details = []
            if not redact:
                details.append("The report may contain sensitive metadata values and paths.")
            if output_exists:
                details.append("An existing report at this path will be replaced atomically.")
            confirmed = self.confirmer(
                self,
                "Confirm report export",
                f"Write the report to “{Path(output_path).name}”?",
                details="\n".join(details),
                confirm_text="Export report",
                cancel_text="Cancel",
                danger=not redact,
            )
            if not confirmed:
                return
        if not self.controller.begin("Exporting report…"):
            return
        bundle = self._bundle
        fmt = bundle.report_format
        source = self.image_selector.path()
        cleaned = self.cleaned_selector.path() if self.cleaned_check.isChecked() else None
        self._set_busy(True)
        self.banner.show_message(
            "info",
            "Writing report…",
            "Re-validating the source image and writing the report atomically.",
        )

        def work(progress, _file_progress):
            progress(1, 2, "Re-validating report sources…")
            services.validate_report_sources(source, cleaned)
            progress(2, 2, "Writing the report…")
            return services.export_single_report(
                output_path=output_path,
                report_format=fmt,
                scan=bundle.scan,
                verification=bundle.verification,
                redact=redact,
            )

        self.export_runner = TaskRunner(work, self)
        self.export_runner.progress.connect(self.controller.update)
        self.export_runner.finished.connect(self._on_export_finished)
        self.export_runner.failed.connect(self._on_export_failed)
        self.export_runner.start()

    def _on_export_finished(self, path) -> None:
        self._set_busy(False)
        self._last_export = Path(path)
        self.session.record_report(self._bundle.report_format if self._bundle else "report")
        self.controller.end("Report exported", "success")
        self.banner.show_message(
            "success",
            "Report written",
            f"Saved {Path(path).name}. "
            + ("Redacted by the backend." if self.redact_check.isChecked() else "UNREDACTED — handle with care."),
        )
        self._update_buttons()

    def _on_export_failed(self, message: str) -> None:
        self._set_busy(False)
        self.controller.end("Report export failed", "error")
        self.banner.show_message("error", "Report export failed", message)

    def _open_last(self) -> None:
        if self._last_export is not None:
            open_in_file_manager(self._last_export)
