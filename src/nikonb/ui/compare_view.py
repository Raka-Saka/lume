from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..catalog import previews_dir
from .viewer import ZoomableViewer


def _meta_text(asset: dict | None) -> str:
    if asset is None:
        return "<i>(none)</i>"
    rating = "★" * (asset.get("rating") or 0) or "—"
    pick = asset.get("pick_flag") or "—"
    return (
        f"<b>{asset['filename']}</b><br>"
        f"Rating: {rating} &middot; Pick: {pick}<br>"
        f"<small>{asset.get('camera_model') or '?'} · ISO {asset.get('iso') or '?'} · "
        f"{asset.get('shutter') or '?'}</small>"
    )


class CompareView(QWidget):
    """Two-up comparison view for culling between near-duplicates."""

    closeRequested = Signal()
    pickRequested = Signal(int, str)  # side index, flag ('pick' | 'reject' | None)

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top bar
        top = QWidget()
        top.setStyleSheet("background:#2c2c2f; padding:6px;")
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(10, 6, 10, 6)
        top_layout.addWidget(QLabel("<b>Compare</b> — A / B"))
        top_layout.addStretch(1)
        close = QPushButton("Close (Esc)")
        close.clicked.connect(self.closeRequested.emit)
        top_layout.addWidget(close)
        layout.addWidget(top)

        # Two viewers
        split = QSplitter()
        self.left_view = ZoomableViewer()
        self.right_view = ZoomableViewer()
        split.addWidget(self.left_view)
        split.addWidget(self.right_view)
        split.setSizes([1, 1])
        layout.addWidget(split, 1)

        # Captions
        caption_row = QWidget()
        caption_row.setStyleSheet("background:#1c1c1e; padding:6px;")
        c_layout = QHBoxLayout(caption_row)
        self.left_caption = QLabel("")
        self.left_caption.setTextFormat(Qt.RichText)
        self.right_caption = QLabel("")
        self.right_caption.setTextFormat(Qt.RichText)
        c_layout.addWidget(self.left_caption, 1)
        c_layout.addWidget(self.right_caption, 1)
        layout.addWidget(caption_row)

        # Action buttons
        actions = QWidget()
        actions.setStyleSheet("background:#2c2c2f; padding:6px;")
        a_layout = QHBoxLayout(actions)
        pick_a = QPushButton("Pick A — keep, reject B")
        pick_a.clicked.connect(lambda: self._pick_side(0))
        pick_b = QPushButton("Pick B — keep, reject A")
        pick_b.clicked.connect(lambda: self._pick_side(1))
        unflag_both = QPushButton("Unflag both")
        unflag_both.clicked.connect(self._unflag_both)
        a_layout.addWidget(pick_a)
        a_layout.addWidget(pick_b)
        a_layout.addWidget(unflag_both)
        a_layout.addStretch(1)
        layout.addWidget(actions)

        self._left_asset: dict | None = None
        self._right_asset: dict | None = None

    def set_photos(self, catalog_root: Path, left: dict | None, right: dict | None) -> None:
        self._left_asset = left
        self._right_asset = right
        if left is not None:
            self.left_view.show_jpeg(catalog_root, left)
        else:
            self.left_view.clear()
        if right is not None:
            self.right_view.show_jpeg(catalog_root, right)
        else:
            self.right_view.clear()
        self.left_caption.setText(_meta_text(left))
        self.right_caption.setText(_meta_text(right))

    def refresh_captions(self) -> None:
        self.left_caption.setText(_meta_text(self._left_asset))
        self.right_caption.setText(_meta_text(self._right_asset))

    def _pick_side(self, side: int) -> None:
        # Pick selected side, reject the other.
        self.pickRequested.emit(side, "pick")
        self.pickRequested.emit(1 - side, "reject")

    def _unflag_both(self) -> None:
        self.pickRequested.emit(0, "")
        self.pickRequested.emit(1, "")
