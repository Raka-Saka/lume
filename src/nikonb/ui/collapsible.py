from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QToolButton, QVBoxLayout, QWidget


class CollapsibleSection(QWidget):
    """A header you can click to fold/unfold a section of widgets."""

    def __init__(self, title: str, *, expanded: bool = True) -> None:
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.header = QToolButton()
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.header.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.header.setStyleSheet(
            "QToolButton {"
            " text-align:left; padding:6px 8px; font-weight:700;"
            " background:#2c2c2f; border:0; border-top:1px solid #1c1c1e;"
            "}"
            "QToolButton:hover { background:#34343a; }"
        )
        self.header.toggled.connect(self._on_toggle)
        outer.addWidget(self.header)

        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(8, 6, 8, 10)
        self.body_layout.setSpacing(2)
        self.body.setVisible(expanded)
        outer.addWidget(self.body)

    def add(self, widget: QWidget) -> None:
        self.body_layout.addWidget(widget)

    def add_layout(self, layout) -> None:
        self.body_layout.addLayout(layout)

    def _on_toggle(self, checked: bool) -> None:
        self.body.setVisible(checked)
        self.header.setArrowType(Qt.DownArrow if checked else Qt.RightArrow)
