"""File, directory and save-path selector with drag-and-drop support."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Optional
from html import escape as html_escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import config
from metaclean_gui.util import button, label, set_themed_icon


def image_filter() -> str:
    extensions = " ".join(f"*{ext}" for ext in sorted(config.SUPPORTED_EXTENSIONS))
    return f"Supported images ({extensions});;All files (*)"


class ImagePathEdit(QLineEdit):
    """Path input that understands an image on the clipboard.

    Pressing Ctrl+V with image pixel data imports the image instead of doing
    nothing (a line edit cannot paste pixels as text).  Normal text pasting is
    unchanged when the clipboard contains text.
    """

    image_pasted = Signal()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.matches(QKeySequence.StandardKey.Paste):
            clipboard = QGuiApplication.clipboard()
            if clipboard is not None:
                image = clipboard.image()
                if image is not None and not image.isNull():
                    self.image_pasted.emit()
                    event.accept()
                    return
        super().keyPressEvent(event)


class PathSelector(QFrame):
    """A compact path picker.

    Mode:
      * ``open_file`` — one existing image
      * ``open_files`` — multiple existing images
      * ``directory`` — one existing directory
      * ``save_file`` — a destination file (editable)
    """

    paths_changed = Signal(list)
    user_selected = Signal(list)

    def __init__(
        self,
        title: str,
        *,
        mode: str = "open_file",
        placeholder: str = "No file selected",
        hint: str = "",
        file_filter: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.mode = mode
        self.file_filter = file_filter
        self._paths: List[str] = []
        # Optional `settings` object implementing last_directory() and
        # set_last_directory(); when set, dialogs reopen where the user last
        # browsed (L6).
        self.settings = None
        self.setProperty("card", True)
        self.setProperty("tone", "alt")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        title_label = label(title, "statLabel")
        header.addWidget(title_label)
        header.addStretch(1)
        if hint:
            hint_label = label(hint, "faint")
            header.addWidget(hint_label)
        outer.addLayout(header)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.line_edit = QLineEdit()
        self.line_edit.setPlaceholderText(placeholder)
        self.line_edit.setReadOnly(mode != "save_file")
        self.line_edit.setClearButtonEnabled(mode == "save_file")
        self.line_edit.textChanged.connect(self._on_text_changed)
        row.addWidget(self.line_edit, 1)

        self.browse_button = button("Browse", variant="ghost")
        set_themed_icon(self.browse_button, "folder", "muted", 16)
        self.browse_button.setToolTip("Choose a path")
        self.browse_button.clicked.connect(self.browse)
        row.addWidget(self.browse_button)

        self.clear_button = QPushButton("×")
        self.clear_button.setObjectName("iconButton")
        self.clear_button.setFixedSize(32, 32)
        self.clear_button.setToolTip("Clear selection")
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self.clear)
        self.clear_button.setVisible(mode != "save_file")
        row.addWidget(self.clear_button)
        outer.addLayout(row)

        if mode == "open_files":
            self.count_label = label("", "faint")
            self.count_label.setVisible(False)
            outer.addWidget(self.count_label)
        else:
            self.count_label = None

        self.setAcceptDrops(mode in ("open_file", "open_files", "directory"))

    # ------------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # type: ignore[override]
        paths = []
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if not local:
                continue
            path = Path(local)
            if self.mode == "directory":
                if path.is_dir():
                    paths = [local]
                    break
            elif path.is_file():
                paths.append(local)
        if paths:
            self.set_paths(paths[:1] if self.mode == "open_file" else paths)
            self.user_selected.emit(list(self._paths))
            event.acceptProposedAction()

    # ------------------------------------------------------------------
    def browse(self) -> None:
        start = self._dialog_start()
        if self.mode == "directory":
            selected = QFileDialog.getExistingDirectory(self, "Select directory", start)
            if selected:
                self._remember_dir(selected)
                self.set_paths([selected])
                self.user_selected.emit(list(self._paths))
            return
        if self.mode == "save_file":
            selected, _ = QFileDialog.getSaveFileName(
                self, "Choose output file", self.line_edit.text() or start,
                self._file_filter(),
            )
            if selected:
                self._remember_dir(selected)
                self.set_paths([selected])
                self.user_selected.emit(list(self._paths))
            return
        if self.mode == "open_files":
            selected, _ = QFileDialog.getOpenFileNames(
                self, "Select images", start, self._file_filter()
            )
            if selected:
                self._remember_dir(selected[0])
                self.set_paths(selected)
                self.user_selected.emit(list(self._paths))
            return
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select image", start, self._file_filter()
        )
        if selected:
            self._remember_dir(selected)
            self.set_paths([selected])
            self.user_selected.emit(list(self._paths))

    def _dialog_start(self) -> str:
        if self._paths:
            first = Path(self._paths[0])
            return str(first if first.is_dir() else first.parent)
        if self.settings is not None:
            try:
                remembered = self.settings.last_directory()
            except Exception:
                remembered = ""
            if remembered:
                return remembered
        from metaclean_gui.util import default_dialog_directory

        return default_dialog_directory()

    def _remember_dir(self, selected: str) -> None:
        if self.settings is None or not selected:
            return
        try:
            self.settings.set_last_directory(selected)
        except Exception:
            pass

    def _file_filter(self) -> str:
        return self.file_filter or image_filter()

    # ------------------------------------------------------------------
    def _on_text_changed(self, text: str) -> None:
        if self.mode == "save_file":
            text = text.strip()
            self._paths = [text] if text else []
            self.paths_changed.emit(list(self._paths))

    def set_paths(self, paths: Iterable[str]) -> None:
        values = [str(Path(p)) for p in paths if str(p).strip()]
        if self.mode in ("open_file", "directory", "save_file"):
            values = values[:1]
        self._paths = values
        if self.mode == "open_files":
            if not values:
                self.line_edit.clear()
                self.line_edit.setPlaceholderText("No files selected")
            else:
                self.line_edit.setText(f"{len(values)} image(s) selected")
                names = ", ".join(Path(p).name for p in values[:3])
                if len(values) > 3:
                    names += f", +{len(values) - 3} more"
                self.line_edit.setToolTip(html_escape(names))
                if self.count_label is not None:
                    self.count_label.setText(names)
                    self.count_label.setVisible(True)
        else:
            self.line_edit.setText(values[0] if values else "")
        if self.count_label is not None and not values:
            self.count_label.setVisible(False)
        self.paths_changed.emit(list(self._paths))

    def set_path(self, path: str) -> None:
        self.set_paths([path])

    def paths(self) -> List[str]:
        return list(self._paths)

    def path(self) -> str:
        return self._paths[0] if self._paths else ""

    def clear(self) -> None:
        self._paths = []
        self.line_edit.clear()
        if self.count_label is not None:
            self.count_label.clear()
            self.count_label.setVisible(False)
        self.paths_changed.emit([])

    def is_empty(self) -> bool:
        return not self._paths

    def set_enabled(self, enabled: bool) -> None:
        self.line_edit.setEnabled(enabled)
        self.browse_button.setEnabled(enabled)
        self.clear_button.setEnabled(enabled)
