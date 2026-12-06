"""Global operation status bar and transient toast notifications."""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from metaclean_gui.util import label, set_property, set_themed_icon


class OperationBar(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("operationBar")
        self.setFixedHeight(44)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 6, 18, 6)
        layout.setSpacing(12)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(18, 18)
        layout.addWidget(self.icon_label)

        self.status_label = label("Ready", "muted")
        self.status_label.setMinimumWidth(220)
        layout.addWidget(self.status_label, 0)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(7)
        self.progress.setMinimumWidth(180)
        self.progress.setVisible(False)
        layout.addWidget(self.progress, 1)

        self.detail_label = label("", "faint")
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.detail_label, 0)

        self.local_label = label("Offline by default · opt-in lookup", "faint")
        layout.addWidget(self.local_label, 0)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("linkButton")
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.setAccessibleName("Cancel the current operation")
        self.cancel_button.setToolTip(
            "Stop after the current file completes; finished work is kept"
        )
        self.cancel_button.setVisible(False)
        layout.addWidget(self.cancel_button, 0)
        self.set_idle()

    def set_idle(self, text: str = "Ready") -> None:
        self.status_label.setText(text)
        self.progress.setVisible(False)
        self.detail_label.setText("")
        self.cancel_button.setVisible(False)
        set_themed_icon(self.icon_label, "check", "success", 16)

    def set_cancel_available(self, available: bool) -> None:
        self.cancel_button.setVisible(bool(available))

    def set_busy(self, text: str, current: int | None = None, total: int | None = None) -> None:
        self.status_label.setText(text)
        self.progress.setVisible(True)
        if current is None or total is None or total <= 0:
            self.progress.setRange(0, 0)
            self.detail_label.setText("Working…")
        else:
            self.progress.setRange(0, total)
            self.progress.setValue(max(0, min(current, total)))
            self.detail_label.setText(f"{current} / {total}")
        set_themed_icon(self.icon_label, "clock", "primary", 16)

    def set_message(self, text: str, level: str = "info") -> None:
        self.status_label.setText(text)
        self.progress.setVisible(False)
        self.detail_label.setText("")
        self.cancel_button.setVisible(False)
        role = {
            "success": "success",
            "warning": "warning",
            "error": "danger",
        }.get(level, "info")
        icon_name = {
            "success": "check",
            "warning": "alert",
            "error": "error",
        }.get(level, "about")
        set_themed_icon(self.icon_label, icon_name, role, 16)


class Toast(QFrame):
    """Small transient message anchored to the content area."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("banner")
        self.setProperty("level", "success")
        self.setVisible(False)
        self.setMaximumWidth(460)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(9)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(18, 18)
        layout.addWidget(self.icon_label)
        self.message = label("", "bannerText", wrap=True)
        layout.addWidget(self.message, 1)

        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)
        self._animation = QPropertyAnimation(self._effect, b"opacity", self)
        self._animation.setDuration(160)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)

    def show_toast(self, message: str, level: str = "success", duration: int = 3200) -> None:
        level = level if level in ("info", "success", "warning", "error") else "info"
        set_property(self, "level", level)
        role = {
            "info": "info",
            "success": "success",
            "warning": "warning",
            "error": "danger",
        }[level]
        icon_name = {"info": "about", "success": "check", "warning": "alert", "error": "error"}[level]
        set_themed_icon(self.icon_label, icon_name, role, 17)
        self.message.setText(message)
        self.adjustSize()
        self._position()
        self.setVisible(True)
        self.raise_()
        self._animation.stop()
        self._animation.setStartValue(self._effect.opacity())
        self._animation.setEndValue(1.0)
        self._animation.start()
        self._hide_timer.start(duration)

    def _fade_out(self) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._effect.opacity())
        self._animation.setEndValue(0.0)
        self._animation.start()
        self._hide_timer.stop()
        QTimer.singleShot(180, self.hide)

    def _position(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        margin = 18
        self.move(
            parent.width() - self.width() - margin,
            max(margin, parent.height() - self.height() - margin - 52),
        )
