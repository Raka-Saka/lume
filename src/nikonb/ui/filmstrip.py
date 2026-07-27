from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QListView, QSizePolicy


class Filmstrip(QListView):
    """A horizontal thumbnail strip. Shares model + selection with the Library grid."""

    THUMB_SIZE = 96

    def __init__(self) -> None:
        super().__init__()
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(False)
        self.setViewMode(QListView.IconMode)
        self.setIconSize(QSize(self.THUMB_SIZE, self.THUMB_SIZE))
        self.setGridSize(QSize(self.THUMB_SIZE + 12, self.THUMB_SIZE + 32))
        self.setSpacing(2)
        self.setMovement(QListView.Static)
        self.setSelectionMode(QListView.ExtendedSelection)
        self.setUniformItemSizes(True)
        self.setResizeMode(QListView.Adjust)
        self.setHorizontalScrollMode(QListView.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFixedHeight(self.THUMB_SIZE + 44)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setStyleSheet(
            "QListView { background:#161618; border-top:1px solid #2c2c2f; }"
        )
        self.setMouseTracking(True)

    def wheelEvent(self, e: QWheelEvent):  # noqa: N802
        # Vertical wheel scrolls horizontally in the filmstrip (Lightroom convention)
        hbar = self.horizontalScrollBar()
        hbar.setValue(hbar.value() - e.angleDelta().y())
        e.accept()
