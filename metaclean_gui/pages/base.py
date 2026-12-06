"""Shared page scaffold."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class BasePage(QWidget):
    title = "MetaClean"
    subtitle = ""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pageRoot")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._canvas = QWidget()
        self._canvas.setObjectName("pageRoot")
        self.content = QVBoxLayout(self._canvas)
        self.content.setContentsMargins(40, 8, 40, 28)
        self.content.setSpacing(18)
        self.scroll.setWidget(self._canvas)
        outer.addWidget(self.scroll)

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.content.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout) -> None:
        self.content.addLayout(layout)

    def add_stretch(self, stretch: int = 1) -> None:
        self.content.addStretch(stretch)

    def on_show(self) -> None:
        """Called when the page becomes visible."""

    def _wire_dialog_dirs(self) -> None:
        """Let every path selector reopen in the last-used folder (L6)."""
        settings = getattr(self, "settings", None)
        if settings is None:
            return
        from metaclean_gui.widgets.file_selector import PathSelector

        for selector in self.findChildren(PathSelector):
            selector.settings = settings
        from metaclean_gui.widgets.image_input import ImageInput

        def remember(selected: str) -> str:
            if selected:
                settings.set_last_directory(selected)
                return ""
            return settings.last_directory()

        for image_input in self.findChildren(ImageInput):
            image_input._remember_dir = remember

    def set_content_margins(self, left: int, top: int, right: int, bottom: int) -> None:
        self.content.setContentsMargins(left, top, right, bottom)
