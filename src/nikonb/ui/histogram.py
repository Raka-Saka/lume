from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..develop.render import compute_histogram


class HistogramWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(110)
        self.setMaximumHeight(140)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._hist: dict[str, np.ndarray] | None = None
        self._clip_lo = 0.0
        self._clip_hi = 0.0
        self.setStyleSheet("background:#181818;")
        self.setToolTip("Histogram (R/G/B + luminance). Red dot = clipped highlights, blue dot = clipped shadows.")

    def set_image(self, rgb_uint8) -> None:
        self._hist = compute_histogram(rgb_uint8, bins=256)
        total = max(rgb_uint8.shape[0] * rgb_uint8.shape[1] * 3, 1)
        clipped_hi = int(
            sum(int(self._hist[c][-1]) + int(self._hist[c][-2]) for c in ("r", "g", "b"))
        )
        clipped_lo = int(
            sum(int(self._hist[c][0]) + int(self._hist[c][1]) for c in ("r", "g", "b"))
        )
        self._clip_hi = clipped_hi / total
        self._clip_lo = clipped_lo / total
        self.update()

    def clear(self) -> None:
        self._hist = None
        self._clip_lo = 0.0
        self._clip_hi = 0.0
        self.update()

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#181818"))
        if self._hist is None:
            return
        margin = 6
        w = self.width() - 2 * margin
        h = self.height() - 2 * margin
        p.translate(margin, margin)
        p.setRenderHint(QPainter.Antialiasing)
        max_v = max(int(np.max(arr)) for arr in self._hist.values()) or 1
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        for ch, color in (
            ("r", QColor(220, 60, 60, 200)),
            ("g", QColor(60, 220, 80, 200)),
            ("b", QColor(70, 110, 230, 200)),
        ):
            self._draw_curve(p, self._hist[ch], max_v, w, h, color, filled=True)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        self._draw_curve(
            p, self._hist["lum"], max_v, w, h,
            QColor(220, 220, 220, 110), filled=False,
        )
        # Clipping indicators
        threshold = 0.001
        if self._clip_lo > threshold:
            self._draw_clip_indicator(p, x=4, color=QColor(80, 130, 240), pct=self._clip_lo)
        if self._clip_hi > threshold:
            self._draw_clip_indicator(p, x=w - 14, color=QColor(240, 80, 80), pct=self._clip_hi)

    @staticmethod
    def _draw_curve(p, arr, max_v, w, h, color, *, filled: bool):
        path = QPainterPath()
        bins = len(arr)
        path.moveTo(QPointF(0, h))
        for i, v in enumerate(arr):
            x = i / (bins - 1) * w
            y = h - (v / max_v) * h * 0.95
            path.lineTo(QPointF(x, y))
        path.lineTo(QPointF(w, h))
        path.closeSubpath()
        if filled:
            p.fillPath(path, color)
        else:
            p.setPen(QPen(color, 1))
            p.drawPath(path)

    @staticmethod
    def _draw_clip_indicator(p, *, x: float, color: QColor, pct: float):
        p.setPen(QPen(QColor(0, 0, 0, 0), 0))
        p.setBrush(QBrush(color))
        p.drawEllipse(QPointF(x + 5, 6), 5, 5)
