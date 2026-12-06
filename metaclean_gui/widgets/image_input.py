"""Unified image input for the desktop workflows.

The Metadata Scanner and Privacy Cleaner accept an image the same way:

* choose from the device with the native file picker;
* paste real image pixels from the clipboard;
* drag and drop one or more supported image files;
* optionally type or paste a path into the same input area.

The widget performs presentation-level checks only (existence, regular file,
readability, supported extension and the configured file-size ceiling).  It
never decodes the image, never resolves symlinks and never modifies the source
file.  Backend validation remains authoritative.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import config
from metaclean_gui.labels import human_bytes
from metaclean_gui.util import (
    button,
    default_dialog_directory,
    label,
    repolish,
    save_clipboard_image,
    set_themed_icon,
    themed_button,
    themed_icon_label,
)
from metaclean_gui.widgets.file_selector import ImagePathEdit, image_filter


class ImageInput(QFrame):
    """One clear image-input area shared by every image workflow.

    Signals:
        paths_changed: Emitted after the selection changes, including
            programmatic changes.  Does not imply a user action.
        user_selected: Emitted only after an explicit choose, paste, drop or
            manual-path action that produced a valid selection.
        validation_failed: Emitted with ``(title, message)`` when a user action
            was rejected.  The selection is left unchanged.
    """

    paths_changed = Signal(list)
    user_selected = Signal(list)
    validation_failed = Signal(str, str)

    def __init__(
        self,
        title: str,
        *,
        multi: bool = False,
        placeholder: str = "No image selected",
        hint: str = "",
        empty_title: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.multi = bool(multi)
        self._paths: List[str] = []
        self.last_error: Optional[tuple[str, str]] = None
        self.last_rejected: List[str] = []
        # Optional callable(selected_path) -> remembered_folder.  Passing an
        # empty string returns the remembered folder without changing it (L6).
        self._remember_dir = None
        self._title = title
        self._hint = hint
        self._empty_title = empty_title or (
            "Drop images here" if self.multi else "Drop an image here"
        )
        self.setProperty("card", True)
        self.setProperty("tone", "alt")
        self.setAccessibleName(title)
        self.setAcceptDrops(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(9)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(label(title, "statLabel"))
        header.addStretch(1)
        if hint:
            hint_label = label(hint, "faint", wrap=True)
            hint_label.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            hint_label.setMinimumWidth(0)
            header.addWidget(hint_label, 0)
        outer.addLayout(header)

        self.drop_zone = QFrame()
        self.drop_zone.setObjectName("imageDropZone")
        self.drop_zone.setProperty("dropActive", False)
        self.drop_zone.setProperty("filled", False)
        self.drop_zone.setAccessibleName(
            "Image drop area" if not self.multi else "Images drop area"
        )
        self.drop_zone.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        zone_layout = QHBoxLayout(self.drop_zone)
        zone_layout.setContentsMargins(14, 12, 14, 12)
        zone_layout.setSpacing(12)

        self.glyph = themed_icon_label("image", 24, "primary")
        self.glyph.setFixedSize(28, 28)
        self.glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        zone_layout.addWidget(self.glyph, 0, Qt.AlignmentFlag.AlignTop)

        text_column = QVBoxLayout()
        text_column.setContentsMargins(0, 0, 0, 0)
        text_column.setSpacing(2)
        self.selection_label = label(self._empty_title, "dropTitle", wrap=True)
        self.meta_label = label(
            "JPEG · PNG · WebP · TIFF · BMP — or choose from device / paste from clipboard.",
            "dropHint",
            wrap=True,
        )
        for shrinkable in (self.selection_label, self.meta_label):
            shrinkable.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            shrinkable.setMinimumWidth(0)
        text_column.addWidget(self.selection_label)
        text_column.addWidget(self.meta_label)
        zone_layout.addLayout(text_column, 1)

        self.count_label = label("", "dropCount")
        self.count_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop
        )
        self.count_label.setVisible(False)
        zone_layout.addWidget(self.count_label, 0)
        outer.addWidget(self.drop_zone)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)
        self.choose_button = themed_button(
            "Choose from device",
            "folder",
            role="primary",
            size=15,
            variant="secondary",
            tooltip="Choose an image with the system file picker (Ctrl+O)",
        )
        self.choose_button.setAccessibleName(
            "Choose an image from your device"
            if not self.multi
            else "Choose images from your device"
        )
        self.choose_button.clicked.connect(self.browse)
        actions.addWidget(self.choose_button)

        self.paste_button = themed_button(
            "Paste image",
            "image",
            role="text",
            size=15,
            variant="ghost",
            tooltip="Paste actual image pixels from the clipboard (Ctrl+V)",
        )
        self.paste_button.setAccessibleName("Paste an image from the clipboard")
        self.paste_button.clicked.connect(self.paste_image)
        actions.addWidget(self.paste_button)

        self.clear_button = themed_button(
            "Remove selection",
            "close",
            role="muted",
            size=15,
            variant="ghost",
            tooltip="Clear the selected image(s)",
        )
        self.clear_button.setAccessibleName("Remove the selected image or images")
        self.clear_button.clicked.connect(self.clear)
        actions.addWidget(self.clear_button)
        actions.addStretch(1)
        outer.addLayout(actions)

        manual = QHBoxLayout()
        manual.setContentsMargins(0, 0, 0, 0)
        manual.setSpacing(8)
        manual.addWidget(label("Or enter a path", "muted"))
        self.line_edit = ImagePathEdit()
        self.line_edit.setPlaceholderText(
            placeholder
            if placeholder != "No image selected"
            else "Type or paste an image path, then press Enter"
        )
        self.line_edit.setClearButtonEnabled(True)
        self.line_edit.setAccessibleName("Image path")
        self.line_edit.setToolTip(
            "Type a path and press Enter. Ctrl+V imports image pixels when the "
            "clipboard contains an image; text paste continues to work."
        )
        self.line_edit.returnPressed.connect(self.load_manual_path)
        self.line_edit.textChanged.connect(self._on_text_changed)
        self.line_edit.image_pasted.connect(self.paste_image)
        manual.addWidget(self.line_edit, 1)
        self.use_path_button = button("Use path", variant="ghost")
        self.use_path_button.setAccessibleName("Use the typed image path")
        self.use_path_button.setToolTip("Validate and use the typed path")
        self.use_path_button.clicked.connect(self.load_manual_path)
        self.use_path_button.setEnabled(False)
        manual.addWidget(self.use_path_button)
        outer.addLayout(manual)

        # Backwards-compatible aliases used by existing pages and tests.
        self.browse_button = self.choose_button
        self.load_path_button = self.use_path_button

        self._refresh_display()

    # ------------------------------------------------------------------
    # Selection API
    # ------------------------------------------------------------------
    def set_paths(self, paths: Iterable[str]) -> None:
        """Sets the selection without validation or a user-action signal."""
        values = [str(Path(p)) for p in paths if str(p).strip()]
        if not self.multi:
            values = values[:1]
        self._paths = values
        self._sync_line_edit()
        self._refresh_display()
        self.paths_changed.emit(list(self._paths))

    def _sync_line_edit(self) -> None:
        """Mirrors a single selected path into the manual-path field."""
        value = self._paths[0] if len(self._paths) == 1 else ""
        if self.line_edit.text() == value:
            return
        self.line_edit.blockSignals(True)
        self.line_edit.setText(value)
        self.line_edit.blockSignals(False)
        self.use_path_button.setEnabled(bool(value) and self.isEnabled())

    def set_path(self, path: str) -> None:
        self.set_paths([path])

    def paths(self) -> List[str]:
        return list(self._paths)

    def path(self) -> str:
        return self._paths[0] if self._paths else ""

    def is_empty(self) -> bool:
        return not self._paths

    def clear(self) -> None:
        self._paths = []
        self.line_edit.blockSignals(True)
        self.line_edit.clear()
        self.line_edit.blockSignals(False)
        self.use_path_button.setEnabled(False)
        self._refresh_display()
        self.paths_changed.emit([])

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self.line_edit.setEnabled(enabled)
        self.choose_button.setEnabled(enabled)
        self.paste_button.setEnabled(enabled)
        self.clear_button.setEnabled(enabled and bool(self._paths))
        self.use_path_button.setEnabled(enabled and bool(self.line_edit.text().strip()))
        self.setAcceptDrops(enabled)

    # ------------------------------------------------------------------
    # User actions
    # ------------------------------------------------------------------
    def browse(self) -> None:
        start = self._dialog_start()
        if self.multi:
            selected, _ = QFileDialog.getOpenFileNames(
                self, "Choose images", start, image_filter()
            )
        else:
            selected, _ = QFileDialog.getOpenFileName(
                self, "Choose an image", start, image_filter()
            )
        if selected:
            if self._remember_dir is not None:
                try:
                    self._remember_dir(selected[0])
                except Exception:
                    pass
            self._accept_paths(selected)

    def paste_image(self) -> Optional[Path]:
        """Imports real clipboard pixels; returns the temporary path or None."""
        path = save_clipboard_image()
        if path is None:
            return None
        if self._accept_paths([str(path)]):
            return path
        return None

    def load_manual_path(self) -> bool:
        text = self.line_edit.text().strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
            text = text[1:-1].strip()
        if not text:
            self.last_error = (
                "Enter an image path",
                "Type or paste a path to an image file, or choose an image from your device.",
            )
            self.validation_failed.emit(*self.last_error)
            return False
        return self._accept_paths([text])

    # ------------------------------------------------------------------
    # Drag and drop
    # ------------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        mime = event.mimeData()
        if mime is not None and (mime.hasUrls() or mime.hasImage()):
            self._set_drop_active(True)
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:  # type: ignore[override]
        self._set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # type: ignore[override]
        accepted = self.handle_drop(event)
        if accepted:
            event.acceptProposedAction()

    def handle_drop(self, event) -> bool:
        """Shared drop handling for the input widget and page-wide drops."""
        self._set_drop_active(False)
        mime = event.mimeData() if hasattr(event, "mimeData") else None
        if mime is None:
            return False
        paths: List[str] = []
        if mime.hasUrls():
            for url in mime.urls():
                local = url.toLocalFile()
                if local:
                    paths.append(local)
        if not paths and mime.hasImage():
            pasted = save_clipboard_image()
            if pasted is not None:
                paths = [str(pasted)]
        if not paths:
            self.last_error = (
                "No image dropped",
                "Drop a JPEG, PNG, WebP, TIFF or BMP file, or an image from the clipboard.",
            )
            self.validation_failed.emit(*self.last_error)
            return False
        return self._accept_paths(paths)

    # ------------------------------------------------------------------
    # Validation and display
    # ------------------------------------------------------------------
    def _accept_paths(self, paths: Iterable[str]) -> bool:
        normalized, error, rejected = self.validate_paths(
            paths, partial=self.multi
        )
        if error is not None:
            self.last_error = error
            self.validation_failed.emit(*error)
            return False
        self.last_error = None
        self.set_paths(normalized)
        if rejected:
            # M6: keep the valid files and report the rejected ones instead of
            # discarding the whole selection.
            names = ", ".join(rejected[:6])
            if len(rejected) > 6:
                names += f", +{len(rejected) - 6} more"
            self.last_rejected = list(rejected)
            self.validation_failed.emit(
                "Some files were skipped",
                f"{len(rejected)} file(s) could not be added and were skipped: {names}. "
                "Choose readable JPEG, PNG, WebP, TIFF or BMP images.",
            )
        else:
            self.last_rejected = []
        self.user_selected.emit(list(self._paths))
        return True

    def validate_paths(
        self, paths: Iterable[str], *, partial: bool = False
    ) -> tuple[List[str], Optional[tuple[str, str]], List[str]]:
        """Validates candidate paths without changing the current selection.

        This is the single presentation-level validation used by every entry
        point (file picker, drop, clipboard and typed path) and by pages that
        set a path programmatically.  Backend validation remains authoritative.

        Returns ``(accepted, error, rejected)``.  With ``partial`` (used for
        multi-image selection), valid files are kept while invalid ones are
        returned in ``rejected`` so one bad file never discards the rest.  A
        single-image flow stays all-or-nothing and reports the first error.
        """
        normalized: List[str] = []
        rejected: List[str] = []
        first_error: Optional[tuple[str, str]] = None
        for raw in paths:
            text = str(raw or "").strip()
            if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
                text = text[1:-1].strip()
            if not text:
                continue
            candidate = Path(text).expanduser()
            error = self._validate(candidate)
            if error is not None:
                if not partial:
                    return ([], error, [])
                rejected.append(candidate.name or str(candidate))
                if first_error is None:
                    first_error = error
                continue
            normalized.append(str(candidate))
        if not normalized:
            return (
                [],
                first_error
                or (
                    "No image selected",
                    "Choose a JPEG, PNG, WebP, TIFF or BMP image before continuing.",
                ),
                rejected,
            )
        if not self.multi:
            normalized = normalized[:1]
        return (normalized, None, rejected)

    def _validate(self, candidate: Path) -> Optional[tuple[str, str]]:
        if not candidate.exists():
            return (
                "Image path not found",
                "That path does not exist. Check the spelling, or choose the image "
                "with the file picker.",
            )
        if not candidate.is_file():
            return (
                "Not a file",
                "The selected path is a folder or another non-file entry. "
                "Choose a JPEG, PNG, WebP, TIFF or BMP image file.",
            )
        supported = ", ".join(sorted(ext.lstrip(".").upper() for ext in config.SUPPORTED_EXTENSIONS))
        if candidate.suffix.lower() not in config.SUPPORTED_EXTENSIONS:
            return (
                "Unsupported image format",
                f"“{candidate.name}” is not a supported image. Choose one of: {supported}.",
            )
        try:
            size = candidate.stat().st_size
        except OSError as exc:
            return (
                "Image cannot be read",
                f"The file could not be read ({exc.strerror or exc}). Check that it still "
                "exists and that you have permission to open it.",
            )
        if size > config.MAX_FILE_SIZE_BYTES:
            return (
                "Image is too large",
                f"This file is {human_bytes(size)}. The configured limit is "
                f"{human_bytes(config.MAX_FILE_SIZE_BYTES)}.",
            )
        if size == 0:
            return ("Image cannot be read", "The file is empty. Choose a different image.")
        if not os.access(candidate, os.R_OK):
            return (
                "Image cannot be read",
                "The file exists but cannot be read with the current permissions. "
                "Check the file permissions or choose another image.",
            )
        return None

    def _dialog_start(self) -> str:
        if self._paths:
            first = Path(self._paths[0])
            return str(first.parent if first.is_file() else first)
        if self._remember_dir is not None:
            try:
                remembered = self._remember_dir("")
            except Exception:
                remembered = ""
            if remembered:
                return remembered
        return default_dialog_directory()

    def _on_text_changed(self, text: str) -> None:
        self.use_path_button.setEnabled(bool(text.strip()) and self.isEnabled())

    def _set_drop_active(self, active: bool) -> None:
        if bool(self.drop_zone.property("dropActive")) == active:
            return
        self.drop_zone.setProperty("dropActive", active)
        repolish(self.drop_zone)

    def set_drop_highlight(self, active: bool) -> None:
        """Highlights the drop target for page-wide drag feedback."""
        self._set_drop_active(active)

    def _refresh_display(self) -> None:
        filled = bool(self._paths)
        self.drop_zone.setProperty("filled", filled)
        self.clear_button.setEnabled(filled and self.isEnabled())
        if not filled:
            self.selection_label.setText(self._empty_title)
            self.meta_label.setText(
                "JPEG · PNG · WebP · TIFF · BMP — or choose from device / paste from clipboard."
            )
            self.count_label.setText("")
            self.count_label.setVisible(False)
            set_themed_icon(self.glyph, "image", "primary", 24)
            repolish(self.drop_zone)
            return

        if len(self._paths) == 1:
            path = Path(self._paths[0])
            self.selection_label.setText(path.name)
            self.meta_label.setText(self._describe_single(path))
            self.count_label.setText("1 image")
        else:
            self.selection_label.setText(f"{len(self._paths)} images selected")
            names = ", ".join(Path(p).name for p in self._paths[:3])
            if len(self._paths) > 3:
                names += f", +{len(self._paths) - 3} more"
            self.meta_label.setText(names)
            self.count_label.setText(f"{len(self._paths)} images")
        self.count_label.setVisible(True)
        set_themed_icon(self.glyph, "check", "primary", 24)
        repolish(self.drop_zone)

    def _describe_single(self, path: Path) -> str:
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        parts = [path.suffix.lstrip(".").upper() or "Unknown format", human_bytes(size)]
        reader = QImageReader(str(path))
        dimensions = reader.size()
        if dimensions.isValid() and dimensions.width() > 0 and dimensions.height() > 0:
            parts.append(f"{dimensions.width()} × {dimensions.height()}")
        return " · ".join(parts)
