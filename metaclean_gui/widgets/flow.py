"""Reference-style three-step workflow strip."""

from __future__ import annotations

from typing import Sequence

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from metaclean_gui.util import label, repolish


class FlowSteps(QFrame):
    """A compact, card-like strip showing three workflow steps.

    The strip is informational (not clickable).  It does mark one step as the
    current one and the earlier steps as completed so a reader can place
    themselves at a glance, while later steps stay visually quieter.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("flowStrip")
        self.setToolTip(
            "Workflow overview. These steps describe the current page and are "
            "informational, not clickable."
        )
        self.setAccessibleName("Workflow overview")
        self.setAccessibleDescription(
            "Informational steps for the current page. They are not interactive."
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 10, 18, 10)
        layout.setSpacing(0)

        caption = label("WORKFLOW", "eyebrow")
        caption.setFixedWidth(78)
        layout.addWidget(caption, 0)

        self._steps: list[QWidget] = []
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
            step.setObjectName("flowStep")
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
            self._steps.append(step)
            self._indices.append(number)
            self._labels.append(text)

    def set_steps(self, steps: Sequence[str], current: int = 0) -> None:
        """Populate the strip and mark *current* (0-based) as the active step."""
        for index, text in enumerate(self._labels):
            value = steps[index] if index < len(steps) else ""
            self._labels[index].setText(value)
            visible = bool(value)
            self._indices[index].setVisible(visible)
            self._labels[index].setVisible(visible)
            if index < current:
                state = "done"
            elif index == current:
                state = "current"
            else:
                state = "upcoming"
            for widget in (self._steps[index], self._indices[index], self._labels[index]):
                widget.setProperty("stepState", state)
                repolish(widget)
            self._labels[index].setAccessibleName(
                f"Step {index + 1}: {value}" + (" (current)" if index == current else "")
            )

    def step_states(self) -> list[str]:
        return [widget.property("stepState") for widget in self._steps]
