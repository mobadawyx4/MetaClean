"""Reference-style three-step workflow strip."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from metaclean_gui.util import label


class FlowSteps(QFrame):
    """A compact, card-like strip showing three workflow steps."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("flowStrip")
        self.setFixedHeight(64)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 10, 18, 10)
        layout.setSpacing(0)

        self._indices: list[QLabel] = []
        self._labels: list[QLabel] = []
        for index in range(3):
            if index:
                divider = QFrame()
                divider.setObjectName("flowDivider")
                divider.setFixedWidth(1)
                divider.setFixedHeight(26)
                layout.addWidget(divider, 0)
            step = QWidget()
            step_layout = QHBoxLayout(step)
            step_layout.setContentsMargins(18 if index else 0, 0, 18, 0)
            step_layout.setSpacing(10)
            number = label(f"{index + 1:02d}", "stepIndex")
            number.setFixedWidth(20)
            text = label("", "stepLabel")
            text.setWordWrap(True)
            step_layout.addWidget(number, 0)
            step_layout.addWidget(text, 1)
            layout.addWidget(step, 1)
            self._indices.append(number)
            self._labels.append(text)

    def set_steps(self, steps: Sequence[str]) -> None:
        for index, text in enumerate(self._labels):
            self._labels[index].setText(steps[index] if index < len(steps) else "")
            self._indices[index].setVisible(index < len(steps))
            self._labels[index].setVisible(index < len(steps))
