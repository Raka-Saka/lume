from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


TOOLS = [
    # (id, label/glyph, shortcut, tooltip)
    ("move",    "↖",  "V", "Move tool — click a layer to select, drag to move (V)"),
    ("text",    "T",  "T", "Type tool — click on canvas to add text (T)"),
    ("rect",    "▭",  "R", "Rectangle — drag on canvas to draw (R)"),
    ("ellipse", "◯",  "E", "Ellipse — drag on canvas to draw (E)"),
    ("line",    "╲",  "Y", "Line — drag on canvas to draw (Y)"),
    ("hand",    "✋", "H", "Hand — drag to pan (H)"),
    ("zoom",    "🔍", "Z", "Zoom — click to zoom in, Alt-click out (Z)"),
]


class Toolbox(QWidget):
    """Vertical strip of tool buttons. Photoshop-style left-side toolbox."""

    toolChanged = Signal(str)

    BUTTON_SIZE = 36

    def __init__(self) -> None:
        super().__init__()
        self.setFixedWidth(self.BUTTON_SIZE + 8)
        self.setStyleSheet(
            "QWidget { background:#1a1a1c; }"
            "QToolButton { background:#2a2a2c; border:1px solid #1a1a1c; "
            "color:#dcdcdc; padding:0; }"
            "QToolButton:hover { background:#3c3c40; }"
            "QToolButton:checked { background:#5577aa; border:1px solid #88aadd; color:white; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 6, 4, 6)
        layout.setSpacing(4)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QToolButton] = {}
        for tool_id, glyph, shortcut, tooltip in TOOLS:
            btn = QToolButton()
            btn.setText(glyph)
            btn.setCheckable(True)
            btn.setFixedSize(QSize(self.BUTTON_SIZE, self.BUTTON_SIZE))
            f = QFont()
            f.setPointSize(14)
            btn.setFont(f)
            btn.setToolTip(tooltip)
            btn.setShortcut(shortcut)
            btn.clicked.connect(lambda _checked=False, tid=tool_id: self._on_clicked(tid))
            layout.addWidget(btn)
            self._group.addButton(btn)
            self._buttons[tool_id] = btn
        layout.addStretch(1)
        # Default tool
        self._buttons["move"].setChecked(True)

    def _on_clicked(self, tool_id: str) -> None:
        self.toolChanged.emit(tool_id)

    def set_tool(self, tool_id: str) -> None:
        btn = self._buttons.get(tool_id)
        if btn is not None:
            btn.setChecked(True)
            self.toolChanged.emit(tool_id)

    def current(self) -> str:
        for tid, btn in self._buttons.items():
            if btn.isChecked():
                return tid
        return "move"
