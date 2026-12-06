"""Settings and About pages."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

import config
from modules.presets import Preset, PresetError, PresetStore
from metaclean_gui import services, settings as settings_mod, theme
from metaclean_gui.labels import SCAN_MODE_LABELS, category_label
from metaclean_gui.pages.base import BasePage
from metaclean_gui.util import ask_confirm, label, themed_button, themed_icon_label
from metaclean_gui.widgets.cards import (
    Banner,
    Card,
    KeyValueGrid,
    SectionHeader,
    StatusPill,
)
from metaclean_gui.widgets.file_selector import PathSelector
from metaclean_gui.workers import OperationController, TaskRunner


class SettingsPage(BasePage):
    title = "Settings"
    subtitle = "Appearance, defaults and local runtime information"

    theme_changed = Signal(str)
    presets_changed = Signal()

    def __init__(
        self,
        settings: settings_mod.Settings,
        controller: OperationController,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.controller = controller
        self._runner: Optional[TaskRunner] = None
        self._busy = False

        appearance = Card()
        appearance.body.addWidget(label("APPEARANCE", "eyebrow"))
        theme_row = QHBoxLayout()
        theme_row.setSpacing(10)
        theme_row.addWidget(label("Theme", "muted"))
        self.theme_combo = QComboBox()
        for key, name in theme.theme_choices():
            self.theme_combo.addItem(name, key)
        index = self.theme_combo.findData(settings.theme())
        if index >= 0:
            self.theme_combo.setCurrentIndex(index)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        theme_row.addWidget(self.theme_combo)
        theme_row.addStretch(1)
        theme_row.addWidget(label("Dark is the default", "faint"))
        appearance.add_layout(theme_row)
        appearance.body.addWidget(
            label(
                "Themes apply immediately. The application uses only local Qt styles and embedded icons.",
                "faint",
                wrap=True,
            )
        )
        self.add(appearance)

        defaults = Card()
        defaults.body.addWidget(label("DEFAULTS", "eyebrow"))
        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        mode_row.addWidget(label("Default scan mode", "muted"))
        self.mode_combo = QComboBox()
        for key in config.SCAN_MODES:
            self.mode_combo.addItem(SCAN_MODE_LABELS.get(key, key.title()), key)
        index = self.mode_combo.findData(settings.default_scan_mode())
        if index >= 0:
            self.mode_combo.setCurrentIndex(index)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_row.addWidget(self.mode_combo)
        mode_row.addStretch(1)
        defaults.add_layout(mode_row)
        self.output_selector = PathSelector(
            "Default output directory",
            mode="directory",
            placeholder="No default — use the source folder",
            hint="Used to pre-fill cleaner, batch and report paths",
        )
        if settings.default_output_dir():
            self.output_selector.set_path(settings.default_output_dir())
        self.output_selector.paths_changed.connect(self._on_output_changed)
        defaults.add(self.output_selector)
        defaults.body.addWidget(
            label(
                "Only these preferences are stored locally. No scan history, filenames or metadata are saved.",
                "faint",
                wrap=True,
            )
        )
        self.add(defaults)

        location = Card(tone="alt")
        location.body.addWidget(label("PRIVACY & LOCATION LOOKUP", "eyebrow"))
        self.geocoding_check = QCheckBox(
            "Allow optional reverse geocoding (OpenStreetMap Nominatim)"
        )
        self.geocoding_check.setChecked(settings.geocoding_enabled())
        self.geocoding_check.toggled.connect(self._on_geocoding_toggled)
        location.body.addWidget(self.geocoding_check)
        location.body.addWidget(
            label(
                "Disabled by default. When enabled, the Scanner shows a Look up location button, "
                "but coordinates are never sent automatically: each lookup requires a separate "
                "confirmation that explains the external request. Only latitude/longitude are sent; "
                "the image, filename and metadata are not uploaded.",
                "faint",
                wrap=True,
            )
        )
        location.body.addWidget(
            label(
                "MetaClean does not control the third-party provider's retention or privacy policy. "
                "Without internet access the lookup fails gracefully and the rest of the application continues offline.",
                "faint",
                wrap=True,
            )
        )
        self.add(location)

        presets = Card(tone="alt")
        presets.body.addWidget(label("NAMED CLEANING PRESETS", "eyebrow"))
        presets.body.addWidget(
            label(
                "Presets are local, versioned JSON. Imported files are validated and can "
                "never execute code or replace a built-in profile.",
                "faint",
                wrap=True,
            )
        )
        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        preset_row.addWidget(label("Saved preset", "muted"))
        self.preset_combo = QComboBox()
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        preset_row.addWidget(self.preset_combo, 1)
        self.preset_delete_button = themed_button(
            "Delete", "trash", role="muted", size=14, variant="ghost"
        )
        self.preset_delete_button.clicked.connect(self._delete_preset)
        preset_row.addWidget(self.preset_delete_button)
        presets.add_layout(preset_row)

        self.preset_name_edit = QLineEdit()
        self.preset_name_edit.setPlaceholderText("Preset name (required)")
        presets.add(self.preset_name_edit)
        self.preset_description_edit = QLineEdit()
        self.preset_description_edit.setPlaceholderText("Description (optional)")
        presets.add(self.preset_description_edit)

        preset_grid = QGridLayout()
        preset_grid.setContentsMargins(0, 0, 0, 0)
        preset_grid.setHorizontalSpacing(14)
        preset_grid.setVerticalSpacing(5)
        self._preset_boxes = {}
        for index, key in enumerate(services.categories_for_display()):
            box = QCheckBox(category_label(key))
            box.setToolTip(str(config.METADATA_CATEGORIES.get(key, {}).get("description", "")))
            self._preset_boxes[key] = box
            preset_grid.addWidget(box, index // 2, index % 2)
        presets.add_layout(preset_grid)

        preset_actions = QHBoxLayout()
        preset_actions.setSpacing(8)
        self.preset_save_button = themed_button(
            "Save preset", "check", role="text", size=14
        )
        self.preset_save_button.clicked.connect(self._save_preset)
        preset_actions.addWidget(self.preset_save_button)
        self.preset_import_button = themed_button(
            "Import…", "folder", role="text", size=14, variant="ghost"
        )
        self.preset_import_button.clicked.connect(self._import_presets)
        preset_actions.addWidget(self.preset_import_button)
        self.preset_export_button = themed_button(
            "Export…", "download", role="text", size=14, variant="ghost"
        )
        self.preset_export_button.clicked.connect(self._export_presets)
        preset_actions.addWidget(self.preset_export_button)
        preset_actions.addStretch(1)
        presets.add_layout(preset_actions)
        self.preset_status = label("", "faint", wrap=True)
        presets.add(self.preset_status)
        self.add(presets)
        self._refresh_presets()

        report_privacy = Card()
        report_privacy.body.addWidget(label("REPORT PRIVACY", "eyebrow"))
        report_privacy.body.addWidget(
            label(
                "Reports are redacted by default: paths, filenames and metadata values are withheld. "
                "Unredacted export is never the default and always requires a separate confirmation in Reports.",
                "muted",
                wrap=True,
            )
        )
        self.add(report_privacy)

        runtime = Card()
        runtime_header = SectionHeader("Runtime information", "Read-only environment details")
        self.recheck_button = themed_button(
            "Recheck ExifTool", "refresh", role="muted", size=16, variant="ghost"
        )
        self.recheck_button.clicked.connect(self.recheck_exiftool)
        runtime_header.add_action(self.recheck_button)
        runtime.add(runtime_header)
        self.runtime_grid = KeyValueGrid()
        info = services.environment_info()
        status = services.exiftool_status()
        self.runtime_grid.add_row("Application", info["app"])
        self.runtime_grid.add_row(
            "ExifTool",
            f"{status['version']} · {status['path']}" if status["available"] else "not available (Pillow fallback)",
        )
        self.runtime_grid.add_row("Python", info["python"])
        self.runtime_grid.add_row("PySide6 / Qt", info["qt"])
        self.runtime_grid.add_row("Platform", info["platform"])
        self.runtime_grid.add_row("Supported formats", info["supported_formats"])
        self.runtime_grid.add_row("Max file size", info["max_file_size"])
        self.runtime_grid.add_row("Max image pixels", info["max_pixels"])
        self.runtime_grid.add_row("ExifTool timeout", info["timeout"])
        self.runtime_grid.add_row("Batch default limit", info["batch_limit"])
        self.runtime_grid.add_row("Batch hard ceiling", info["batch_ceiling"])
        runtime.add(self.runtime_grid)
        self.banner = Banner()
        runtime.add(self.banner)
        self.add(runtime)

        privacy = Card(tone="alt")
        privacy.body.addWidget(label("LOCAL PRIVACY", "eyebrow"))
        for icon_name, text in (
            ("lock", "No telemetry, analytics, update checks or automatic network requests."),
            ("shield", "Originals are never modified; cleaning writes a validated copy."),
            ("file", "Reports are created locally and redact sensitive values by default."),
            ("about", "Optional reverse geocoding is off by default and always requires explicit confirmation."),
        ):
            row = QHBoxLayout()
            row.setSpacing(9)
            glyph = themed_icon_label(icon_name, 17, "primary")
            glyph.setFixedSize(19, 19)
            row.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(label(text, "muted", wrap=True), 1)
            privacy.add_layout(row)
        self.add(privacy)
        self.add_stretch(1)
        self._set_busy(False)
        self._wire_dialog_dirs()

    # ------------------------------------------------------------------
    # Named presets
    # ------------------------------------------------------------------
    def _store(self) -> PresetStore:
        store = PresetStore()
        store.load()
        return store

    def _refresh_presets(self) -> None:
        if not hasattr(self, "preset_combo"):
            return
        current = self.preset_combo.currentData()
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self.preset_combo.addItem("New preset…", None)
        try:
            store = self._store()
            if store.load_error:
                self.preset_status.setText(store.load_error)
            for preset in store.list():
                self.preset_combo.addItem(preset.name, preset.name)
        except Exception as exc:
            self.preset_status.setText(f"Could not load presets: {exc}")
        index = self.preset_combo.findData(current)
        self.preset_combo.setCurrentIndex(index if index >= 0 else 0)
        self.preset_combo.blockSignals(False)
        self._on_preset_selected()

    def _on_preset_selected(self) -> None:
        name = self.preset_combo.currentData()
        if not name:
            for box in getattr(self, "_preset_boxes", {}).values():
                box.setChecked(False)
            self.preset_name_edit.clear()
            self.preset_description_edit.clear()
            self.preset_delete_button.setEnabled(False)
            return
        try:
            preset = self._store().get(str(name))
        except Exception as exc:
            self.preset_status.setText(str(exc))
            return
        if preset is None:
            self.preset_delete_button.setEnabled(False)
            return
        self.preset_name_edit.setText(preset.name)
        self.preset_description_edit.setText(preset.description)
        for key, box in self._preset_boxes.items():
            box.setChecked(key in preset.categories)
        self.preset_delete_button.setEnabled(True)

    def _selected_preset_categories(self) -> list[str]:
        categories = [key for key, box in self._preset_boxes.items() if box.isChecked()]
        if len(categories) == len(self._preset_boxes):
            return ["all"]
        return categories

    def _save_preset(self) -> None:
        name = self.preset_name_edit.text().strip()
        categories = self._selected_preset_categories()
        try:
            store = self._store()
            store.save(
                Preset(
                    name=name,
                    categories=categories,
                    description=self.preset_description_edit.text().strip(),
                )
            )
        except PresetError as exc:
            self.preset_status.setText(f"Preset not saved: {exc}")
            return
        except Exception as exc:
            self.preset_status.setText(f"Preset not saved: {exc}")
            return
        self.preset_status.setText(
            f"Saved preset '{name}' ({', '.join(categories)})."
        )
        self._refresh_presets()
        self.presets_changed.emit()

    def _delete_preset(self) -> None:
        name = self.preset_combo.currentData()
        if not name:
            return
        if not ask_confirm(
            self,
            "Delete preset",
            f"Delete the local preset “{name}”?",
            confirm_text="Delete",
            danger=True,
        ):
            return
        try:
            self._store().delete(str(name))
        except Exception as exc:
            self.preset_status.setText(f"Preset not deleted: {exc}")
            return
        self.preset_status.setText(f"Deleted preset '{name}'.")
        self._refresh_presets()
        self.presets_changed.emit()

    def _import_presets(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import presets", "", "JSON files (*.json);;All files (*)"
        )
        if not path:
            return
        try:
            imported = self._store().import_file(Path(path), overwrite=True)
        except PresetError as exc:
            self.preset_status.setText(f"Import rejected: {exc}")
            return
        except Exception as exc:
            self.preset_status.setText(f"Import failed: {exc}")
            return
        self.preset_status.setText(
            "Imported: " + ", ".join(preset.name for preset in imported)
        )
        self._refresh_presets()
        self.presets_changed.emit()

    def _export_presets(self) -> None:
        name = self.preset_combo.currentData()
        target = name if name else "*"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export presets", "metaclean-presets.json", "JSON files (*.json)"
        )
        if not path:
            return
        try:
            saved = self._store().export(str(target), Path(path))
        except PresetError as exc:
            self.preset_status.setText(f"Export failed: {exc}")
            return
        except Exception as exc:
            self.preset_status.setText(f"Export failed: {exc}")
            return
        self.preset_status.setText(f"Presets exported to {saved}.")

    # ------------------------------------------------------------------
    def _on_theme_changed(self) -> None:
        key = str(self.theme_combo.currentData() or "dark")
        self.settings.set_theme(key)
        self.theme_changed.emit(key)

    def set_theme_value(self, key: str) -> None:
        index = self.theme_combo.findData(key)
        if index >= 0 and index != self.theme_combo.currentIndex():
            self.theme_combo.blockSignals(True)
            self.theme_combo.setCurrentIndex(index)
            self.theme_combo.blockSignals(False)

    def _on_mode_changed(self) -> None:
        self.settings.set_default_scan_mode(str(self.mode_combo.currentData() or "standard"))

    def _on_output_changed(self, paths) -> None:
        self.settings.set_default_output_dir(paths[0] if paths else "")

    def _on_geocoding_toggled(self, enabled: bool) -> None:
        self.settings.set_geocoding_enabled(bool(enabled))

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.recheck_button.setEnabled(not busy)
        self.recheck_button.setText("Checking…" if busy else "Recheck ExifTool")

    def recheck_exiftool(self) -> None:
        if self._busy:
            return
        if not self.controller.begin("Checking ExifTool…"):
            return
        self._set_busy(True)

        def work(progress, _file_progress):
            progress(1, 1, "Running exiftool -ver…")
            return config.find_exiftool()

        self._runner = TaskRunner(work, self)
        self._runner.progress.connect(self.controller.update)
        self._runner.finished.connect(self._on_rechecked)
        self._runner.failed.connect(self._on_recheck_failed)
        self._runner.start()

    def _on_rechecked(self, result) -> None:
        self._set_busy(False)
        self.controller.end("ExifTool check complete", "success")
        path, version = result if isinstance(result, tuple) else (None, None)
        if path:
            self.banner.show_message(
                "success",
                f"ExifTool {version or ''} found".strip(),
                "The running application resolved ExifTool at startup. Restart MetaClean "
                "if you installed or moved it after launch.",
            )
        else:
            self.banner.show_message(
                "warning",
                "ExifTool not found",
                "The Pillow fallback can scan basic EXIF, but verification will report "
                "VERIFICATION FAILED rather than claim a clean result.",
            )

    def _on_recheck_failed(self, message: str) -> None:
        self._set_busy(False)
        self.controller.end("ExifTool check failed", "error")
        self.banner.show_message("error", "ExifTool check failed", message)
