from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..develop.interp import pchip


class ToneCurveWidget(QWidget):
    """Interactive tone curve. Click-drag points, click empty area to add, right-click to remove."""

    pointsChanged = Signal(list)
    HIT_RADIUS = 12

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(220, 220)
        self.setMaximumHeight(260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._points: list[list[float]] = [[0.0, 0.0], [1.0, 1.0]]
        self._dragging = -1
        self.setMouseTracking(True)

    def set_points(self, pts: list[list[float]]) -> None:
        if not pts or len(pts) < 2:
            pts = [[0.0, 0.0], [1.0, 1.0]]
        self._points = sorted([[float(p[0]), float(p[1])] for p in pts], key=lambda p: p[0])
        self.update()

    def points(self) -> list[list[float]]:
        return [list(p) for p in self._points]

    def reset(self) -> None:
        self._points = [[0.0, 0.0], [1.0, 1.0]]
        self.update()
        self.pointsChanged.emit(self.points())

    # --- coordinate helpers ---
    def _curve_to_widget(self, x: float, y: float) -> tuple[float, float]:
        return x * (self.width() - 1), (1.0 - y) * (self.height() - 1)

    def _widget_to_curve(self, mx: float, my: float) -> tuple[float, float]:
        return mx / max(self.width() - 1, 1), 1.0 - my / max(self.height() - 1, 1)

    # --- drawing ---
    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1a1a1c"))
        p.setRenderHint(QPainter.Antialiasing)
        # Grid
        grid_pen = QPen(QColor(55, 55, 60), 1)
        p.setPen(grid_pen)
        for i in range(1, 4):
            x = i / 4 * (self.width() - 1)
            p.drawLine(int(x), 0, int(x), self.height())
            y = i / 4 * (self.height() - 1)
            p.drawLine(0, int(y), self.width(), int(y))
        # Identity diagonal
        p.setPen(QPen(QColor(70, 70, 80), 1, Qt.DashLine))
        p.drawLine(0, self.height() - 1, self.width() - 1, 0)
        # Curve — PCHIP for smooth, monotonicity-preserving interpolation
        xs = np.array([pp[0] for pp in self._points], dtype=np.float32)
        ys = np.array([pp[1] for pp in self._points], dtype=np.float32)
        ts = np.linspace(0.0, 1.0, 192, dtype=np.float32)
        ys_smooth = np.clip(pchip(ts, xs, ys), 0.0, 1.0)
        path = QPainterPath()
        for i, t in enumerate(ts):
            wx, wy = self._curve_to_widget(float(t), float(ys_smooth[i]))
            if i == 0:
                path.moveTo(QPointF(wx, wy))
            else:
                path.lineTo(QPointF(wx, wy))
        p.setPen(QPen(QColor(230, 230, 230), 2))
        p.drawPath(path)
        # Points
        for i, pt in enumerate(self._points):
            wx, wy = self._curve_to_widget(*pt)
            p.setBrush(QBrush(QColor(255, 255, 255)))
            p.setPen(QPen(QColor(0, 0, 0), 1))
            p.drawEllipse(QPointF(wx, wy), 5, 5)

    # --- interaction ---
    def _hit_test(self, mx: float, my: float) -> int:
        for i, pt in enumerate(self._points):
            wx, wy = self._curve_to_widget(*pt)
            if (wx - mx) ** 2 + (wy - my) ** 2 < self.HIT_RADIUS ** 2:
                return i
        return -1

    def mousePressEvent(self, e):  # noqa: N802
        idx = self._hit_test(e.position().x(), e.position().y())
        if e.button() == Qt.LeftButton:
            if idx >= 0:
                self._dragging = idx
            else:
                cx, cy = self._widget_to_curve(e.position().x(), e.position().y())
                cx = max(0.01, min(0.99, cx))
                cy = max(0.0, min(1.0, cy))
                self._points.append([cx, cy])
                self._points.sort(key=lambda p: p[0])
                for i, p_ in enumerate(self._points):
                    if abs(p_[0] - cx) < 1e-3 and abs(p_[1] - cy) < 1e-3:
                        self._dragging = i
                        break
                self._emit()
                self.update()
        elif e.button() == Qt.RightButton and 0 < idx < len(self._points) - 1:
            self._points.pop(idx)
            self._emit()
            self.update()

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._dragging < 0:
            return
        cx, cy = self._widget_to_curve(e.position().x(), e.position().y())
        if self._dragging == 0:
            cx = 0.0
        elif self._dragging == len(self._points) - 1:
            cx = 1.0
        else:
            left = self._points[self._dragging - 1][0] + 0.005
            right = self._points[self._dragging + 1][0] - 0.005
            cx = max(left, min(right, cx))
        cy = max(0.0, min(1.0, cy))
        self._points[self._dragging] = [cx, cy]
        self.update()
        self._emit()

    def mouseReleaseEvent(self, e):  # noqa: N802
        self._dragging = -1

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        idx = self._hit_test(e.position().x(), e.position().y())
        if idx < 0:
            self.reset()

    def _emit(self) -> None:
        self.pointsChanged.emit(self.points())
