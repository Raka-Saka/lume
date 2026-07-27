from __future__ import annotations

import math
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem


def _smoothstep_distance(rect_radius: float, feather: float) -> float:
    return rect_radius * (1.0 + feather / 100.0)


class RadialMaskItem(QGraphicsItem):
    """Interactive elliptical mask overlay. Coordinates are in scene (pixmap-pixel) space.

    on_change(cx, cy, rx, ry, angle, feather) — called whenever the mask geometry changes.
    """

    HANDLE = 10

    def __init__(
        self,
        image_w: int,
        image_h: int,
        cx_n: float,
        cy_n: float,
        rx_n: float,
        ry_n: float,
        angle: float,
        feather: float,
        on_change: Callable[[float, float, float, float, float, float], None],
    ) -> None:
        super().__init__()
        self.image_w = image_w
        self.image_h = image_h
        self.cx = cx_n * image_w
        self.cy = cy_n * image_h
        self.rx = rx_n * image_w
        self.ry = ry_n * image_w
        self.angle = angle
        self.feather = feather
        self.on_change = on_change
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        self.setZValue(20)
        self._dragging: str | None = None
        self._drag_start = QPointF()
        self._drag_initial: tuple[float, float, float, float, float] = (0, 0, 0, 0, 0)

    def boundingRect(self) -> QRectF:  # noqa: N802
        pad = max(self.rx, self.ry) * 1.4 + 20
        return QRectF(self.cx - pad, self.cy - pad, 2 * pad, 2 * pad)

    def _local_to_scene(self, lx: float, ly: float) -> QPointF:
        ca = math.cos(math.radians(self.angle))
        sa = math.sin(math.radians(self.angle))
        return QPointF(self.cx + lx * ca - ly * sa, self.cy + lx * sa + ly * ca)

    def _scene_to_local(self, sx: float, sy: float) -> tuple[float, float]:
        dx = sx - self.cx
        dy = sy - self.cy
        ca = math.cos(math.radians(self.angle))
        sa = math.sin(math.radians(self.angle))
        return (dx * ca + dy * sa, -dx * sa + dy * ca)

    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.Antialiasing)
        painter.save()
        painter.translate(self.cx, self.cy)
        painter.rotate(self.angle)
        # Outer mask edge (feathered to 0)
        r_outer = 1.0 + self.feather / 100.0
        painter.setPen(QPen(QColor(255, 255, 255, 120), 1, Qt.DashLine))
        painter.drawEllipse(QPointF(0, 0), self.rx * r_outer, self.ry * r_outer)
        # Inner edge (full strength)
        painter.setPen(QPen(QColor(255, 220, 80, 220), 2, Qt.SolidLine))
        painter.drawEllipse(QPointF(0, 0), self.rx, self.ry)
        # Handles at axis tips
        painter.setBrush(QBrush(QColor(255, 220, 80)))
        painter.setPen(QPen(QColor(0, 0, 0, 0)))
        s = self.HANDLE
        for px, py in [(self.rx, 0), (-self.rx, 0), (0, self.ry), (0, -self.ry)]:
            painter.drawRect(QRectF(px - s / 2, py - s / 2, s, s))
        painter.restore()
        # Center handle (in scene space, no rotation)
        painter.setBrush(QBrush(QColor(255, 220, 80, 230)))
        painter.drawEllipse(QPointF(self.cx, self.cy), 6, 6)
        # Rotation handle: slightly outside the +x tip
        rh = self._local_to_scene(self.rx + 22, 0)
        painter.setPen(QPen(QColor(255, 220, 80, 200), 1))
        painter.setBrush(QBrush(QColor(255, 220, 80, 200)))
        painter.drawLine(self._local_to_scene(self.rx, 0), rh)
        painter.drawEllipse(rh, 5, 5)

    def _which_handle(self, sx: float, sy: float) -> str | None:
        # Center
        if (sx - self.cx) ** 2 + (sy - self.cy) ** 2 < 64:
            return "center"
        lx, ly = self._scene_to_local(sx, sy)
        s = self.HANDLE
        for name, hx, hy in [
            ("rx+", self.rx, 0),
            ("rx-", -self.rx, 0),
            ("ry+", 0, self.ry),
            ("ry-", 0, -self.ry),
        ]:
            if (lx - hx) ** 2 + (ly - hy) ** 2 < (s * s):
                return name
        if (lx - (self.rx + 22)) ** 2 + ly ** 2 < 64:
            return "rotate"
        # Inside ellipse → drag whole mask
        if (lx / max(self.rx, 1)) ** 2 + (ly / max(self.ry, 1)) ** 2 < 1.0:
            return "body"
        return None

    def hoverMoveEvent(self, e):  # noqa: N802
        h = self._which_handle(e.scenePos().x(), e.scenePos().y())
        cursor_map = {
            "center": Qt.SizeAllCursor,
            "body": Qt.SizeAllCursor,
            "rx+": Qt.SizeHorCursor,
            "rx-": Qt.SizeHorCursor,
            "ry+": Qt.SizeVerCursor,
            "ry-": Qt.SizeVerCursor,
            "rotate": Qt.CrossCursor,
        }
        self.setCursor(cursor_map.get(h, Qt.ArrowCursor))
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton:
            e.ignore()
            return
        h = self._which_handle(e.scenePos().x(), e.scenePos().y())
        if h is None:
            e.ignore()
            return
        self._dragging = h
        self._drag_start = e.scenePos()
        self._drag_initial = (self.cx, self.cy, self.rx, self.ry, self.angle)
        e.accept()

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._dragging is None:
            return
        dx_s = e.scenePos().x() - self._drag_start.x()
        dy_s = e.scenePos().y() - self._drag_start.y()
        cx0, cy0, rx0, ry0, ang0 = self._drag_initial
        if self._dragging in ("center", "body"):
            self.prepareGeometryChange()
            self.cx = max(0, min(self.image_w, cx0 + dx_s))
            self.cy = max(0, min(self.image_h, cy0 + dy_s))
        elif self._dragging == "rotate":
            sx = e.scenePos().x() - cx0
            sy = e.scenePos().y() - cy0
            self.angle = math.degrees(math.atan2(sy, sx))
            self.prepareGeometryChange()
        else:
            ca = math.cos(math.radians(ang0))
            sa = math.sin(math.radians(ang0))
            lx = dx_s * ca + dy_s * sa
            ly = -dx_s * sa + dy_s * ca
            self.prepareGeometryChange()
            if self._dragging == "rx+":
                self.rx = max(10, rx0 + lx)
            elif self._dragging == "rx-":
                self.rx = max(10, rx0 - lx)
            elif self._dragging == "ry+":
                self.ry = max(10, ry0 + ly)
            elif self._dragging == "ry-":
                self.ry = max(10, ry0 - ly)
        self.update()
        self._emit()
        e.accept()

    def mouseReleaseEvent(self, e):  # noqa: N802
        self._dragging = None
        self._emit()

    def _emit(self) -> None:
        self.on_change(
            self.cx / self.image_w,
            self.cy / self.image_h,
            self.rx / self.image_w,
            self.ry / self.image_w,
            self.angle,
            self.feather,
        )


class GraduatedMaskItem(QGraphicsItem):
    """Two parallel lines representing a linear gradient mask."""

    HANDLE = 12

    def __init__(
        self,
        image_w: int,
        image_h: int,
        x1_n: float,
        y1_n: float,
        x2_n: float,
        y2_n: float,
        on_change: Callable[[float, float, float, float], None],
    ) -> None:
        super().__init__()
        self.image_w = image_w
        self.image_h = image_h
        self.x1 = x1_n * image_w
        self.y1 = y1_n * image_h
        self.x2 = x2_n * image_w
        self.y2 = y2_n * image_h
        self.on_change = on_change
        self.setAcceptHoverEvents(True)
        self.setZValue(20)
        self._dragging: str | None = None
        self._drag_start = QPointF()
        self._drag_initial: tuple[float, float, float, float] = (0, 0, 0, 0)

    def boundingRect(self) -> QRectF:  # noqa: N802
        pad = max(self.image_w, self.image_h) + 100
        return QRectF(
            min(self.x1, self.x2) - pad,
            min(self.y1, self.y2) - pad,
            abs(self.x2 - self.x1) + 2 * pad,
            abs(self.y2 - self.y1) + 2 * pad,
        )

    def _line_points(self) -> tuple[QPointF, QPointF, QPointF, QPointF]:
        # Perp vector
        dx = self.x2 - self.x1
        dy = self.y2 - self.y1
        L = math.hypot(dx, dy) or 1.0
        nx = -dy / L
        ny = dx / L
        # Extend line endpoints far past image to give full-width parallel lines
        span = max(self.image_w, self.image_h) * 2
        l1a = QPointF(self.x1 + nx * span, self.y1 + ny * span)
        l1b = QPointF(self.x1 - nx * span, self.y1 - ny * span)
        l2a = QPointF(self.x2 + nx * span, self.y2 + ny * span)
        l2b = QPointF(self.x2 - nx * span, self.y2 - ny * span)
        return l1a, l1b, l2a, l2b

    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.Antialiasing)
        l1a, l1b, l2a, l2b = self._line_points()
        # Line 1 (mask=0)
        painter.setPen(QPen(QColor(255, 220, 80, 200), 2, Qt.SolidLine))
        painter.drawLine(l1a, l1b)
        # Line 2 (mask=1)
        painter.setPen(QPen(QColor(255, 220, 80, 200), 2, Qt.DashLine))
        painter.drawLine(l2a, l2b)
        # Midline (mask=0.5)
        painter.setPen(QPen(QColor(255, 220, 80, 110), 1, Qt.DotLine))
        mx_a = QPointF((l1a.x() + l2a.x()) / 2, (l1a.y() + l2a.y()) / 2)
        mx_b = QPointF((l1b.x() + l2b.x()) / 2, (l1b.y() + l2b.y()) / 2)
        painter.drawLine(mx_a, mx_b)
        # Endpoint handles
        painter.setBrush(QBrush(QColor(255, 220, 80)))
        painter.setPen(QPen(QColor(0, 0, 0, 0)))
        s = self.HANDLE
        painter.drawEllipse(QPointF(self.x1, self.y1), s / 2, s / 2)
        painter.drawEllipse(QPointF(self.x2, self.y2), s / 2, s / 2)

    def _which(self, sx: float, sy: float) -> str | None:
        if (sx - self.x1) ** 2 + (sy - self.y1) ** 2 < 100:
            return "p1"
        if (sx - self.x2) ** 2 + (sy - self.y2) ** 2 < 100:
            return "p2"
        # Inside the gradient zone → body drag
        dx = self.x2 - self.x1
        dy = self.y2 - self.y1
        L = math.hypot(dx, dy) or 1.0
        t = ((sx - self.x1) * dx + (sy - self.y1) * dy) / (L * L)
        if 0 <= t <= 1:
            return "body"
        return None

    def hoverMoveEvent(self, e):  # noqa: N802
        h = self._which(e.scenePos().x(), e.scenePos().y())
        self.setCursor(Qt.SizeAllCursor if h else Qt.ArrowCursor)
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton:
            e.ignore()
            return
        h = self._which(e.scenePos().x(), e.scenePos().y())
        if h is None:
            e.ignore()
            return
        self._dragging = h
        self._drag_start = e.scenePos()
        self._drag_initial = (self.x1, self.y1, self.x2, self.y2)
        e.accept()

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._dragging is None:
            return
        dx = e.scenePos().x() - self._drag_start.x()
        dy = e.scenePos().y() - self._drag_start.y()
        x1, y1, x2, y2 = self._drag_initial
        self.prepareGeometryChange()
        if self._dragging == "p1":
            self.x1 = x1 + dx
            self.y1 = y1 + dy
        elif self._dragging == "p2":
            self.x2 = x2 + dx
            self.y2 = y2 + dy
        else:
            self.x1 = x1 + dx
            self.y1 = y1 + dy
            self.x2 = x2 + dx
            self.y2 = y2 + dy
        self.update()
        self._emit()
        e.accept()

    def mouseReleaseEvent(self, e):  # noqa: N802
        self._dragging = None
        self._emit()

    def _emit(self) -> None:
        self.on_change(
            self.x1 / self.image_w,
            self.y1 / self.image_h,
            self.x2 / self.image_w,
            self.y2 / self.image_h,
        )
