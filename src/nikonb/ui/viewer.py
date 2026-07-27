from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QSizePolicy,
)

from ..catalog import previews_dir
from ..develop.local import LocalAdjustment
from ..develop.render import to_qimage
from .mask_overlay import GraduatedMaskItem, RadialMaskItem


class _CropRect(QGraphicsRectItem):
    """Draggable crop rectangle constrained to the image rect, with 8 handles."""

    HANDLE_SIZE = 12
    OVERLAY_THIRDS = "thirds"
    OVERLAY_DIAGONALS = "diagonals"
    OVERLAY_GOLDEN = "golden"
    OVERLAY_NONE = "none"

    def __init__(self, image_rect: QRectF, on_change: Callable[[], None]) -> None:
        super().__init__()
        self.image_rect = image_rect
        self.on_change = on_change
        self.aspect_ratio: float | None = None  # w/h, or None for free
        self.overlay = self.OVERLAY_THIRDS
        self.setRect(image_rect)
        self.setPen(QPen(QColor(255, 255, 255, 220), 2, Qt.SolidLine))
        self.setBrush(QBrush(QColor(0, 0, 0, 0)))
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self._dragging_handle: str | None = None
        self._drag_anchor = QPointF()
        self._drag_orig_rect = QRectF()
        self.setAcceptHoverEvents(True)
        self.setZValue(10)

    def set_aspect(self, ratio: float | None) -> None:
        self.aspect_ratio = ratio
        if ratio is not None:
            r = self.rect()
            cx, cy = r.center().x(), r.center().y()
            cur_w, cur_h = r.width(), r.height()
            if cur_w / max(cur_h, 1) > ratio:
                cur_w = cur_h * ratio
            else:
                cur_h = cur_w / ratio
            new = QRectF(cx - cur_w / 2, cy - cur_h / 2, cur_w, cur_h)
            self.setRect(self._clamp(new))
            self.on_change()

    def normalized(self) -> list[float]:
        r = self.rect()
        ir = self.image_rect
        x1 = (r.x() - ir.x()) / max(ir.width(), 1)
        y1 = (r.y() - ir.y()) / max(ir.height(), 1)
        x2 = (r.x() + r.width() - ir.x()) / max(ir.width(), 1)
        y2 = (r.y() + r.height() - ir.y()) / max(ir.height(), 1)
        return [
            float(max(0.0, min(1.0, x1))),
            float(max(0.0, min(1.0, y1))),
            float(max(0.0, min(1.0, x2))),
            float(max(0.0, min(1.0, y2))),
        ]

    def set_normalized(self, crop: list[float]) -> None:
        ir = self.image_rect
        x1 = ir.x() + crop[0] * ir.width()
        y1 = ir.y() + crop[1] * ir.height()
        x2 = ir.x() + crop[2] * ir.width()
        y2 = ir.y() + crop[3] * ir.height()
        self.setRect(QRectF(x1, y1, x2 - x1, y2 - y1))
        self.on_change()

    def reset(self) -> None:
        self.setRect(self.image_rect)
        self.on_change()

    def _clamp(self, r: QRectF) -> QRectF:
        ir = self.image_rect
        x = max(ir.x(), min(r.x(), ir.x() + ir.width() - r.width()))
        y = max(ir.y(), min(r.y(), ir.y() + ir.height() - r.height()))
        w = min(r.width(), ir.width())
        h = min(r.height(), ir.height())
        if x + w > ir.x() + ir.width():
            w = ir.x() + ir.width() - x
        if y + h > ir.y() + ir.height():
            h = ir.y() + ir.height() - y
        return QRectF(x, y, max(20, w), max(20, h))

    def _handle_at(self, pos: QPointF) -> str | None:
        r = self.rect()
        s = self.HANDLE_SIZE
        zones = {
            "tl": QRectF(r.x() - s / 2, r.y() - s / 2, s, s),
            "tr": QRectF(r.right() - s / 2, r.y() - s / 2, s, s),
            "bl": QRectF(r.x() - s / 2, r.bottom() - s / 2, s, s),
            "br": QRectF(r.right() - s / 2, r.bottom() - s / 2, s, s),
            "t": QRectF(r.center().x() - s / 2, r.y() - s / 2, s, s),
            "b": QRectF(r.center().x() - s / 2, r.bottom() - s / 2, s, s),
            "l": QRectF(r.x() - s / 2, r.center().y() - s / 2, s, s),
            "r": QRectF(r.right() - s / 2, r.center().y() - s / 2, s, s),
        }
        for name, z in zones.items():
            if z.contains(pos):
                return name
        return None

    def hoverMoveEvent(self, e):  # noqa: N802
        h = self._handle_at(e.pos())
        cur_map = {
            "tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor,
            "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
            "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
            "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
        }
        self.setCursor(cur_map.get(h, Qt.SizeAllCursor))
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton:
            e.ignore()
            return
        h = self._handle_at(e.pos())
        if h is not None:
            self._dragging_handle = h
            self._drag_anchor = e.scenePos()
            self._drag_orig_rect = QRectF(self.rect())
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._dragging_handle is None:
            super().mouseMoveEvent(e)
            return
        delta = e.scenePos() - self._drag_anchor
        r = QRectF(self._drag_orig_rect)
        h = self._dragging_handle
        if "l" in h:
            r.setLeft(r.left() + delta.x())
        if "r" in h:
            r.setRight(r.right() + delta.x())
        if "t" in h:
            r.setTop(r.top() + delta.y())
        if "b" in h:
            r.setBottom(r.bottom() + delta.y())
        if r.width() < 30:
            r.setWidth(30)
        if r.height() < 30:
            r.setHeight(30)
        if self.aspect_ratio is not None:
            cur_w, cur_h = r.width(), r.height()
            if cur_w / max(cur_h, 1) > self.aspect_ratio:
                cur_w = cur_h * self.aspect_ratio
                if "l" in h:
                    r.setLeft(r.right() - cur_w)
                else:
                    r.setRight(r.left() + cur_w)
            else:
                cur_h = cur_w / self.aspect_ratio
                if "t" in h:
                    r.setTop(r.bottom() - cur_h)
                else:
                    r.setBottom(r.top() + cur_h)
        self.setRect(self._clamp(r))
        self.on_change()
        e.accept()

    def mouseReleaseEvent(self, e):  # noqa: N802
        self._dragging_handle = None
        self.on_change()
        super().mouseReleaseEvent(e)

    def itemChange(self, change, value):  # noqa: N802
        if change == QGraphicsItem.ItemPositionChange:
            r = self.rect().translated(value.toPointF())
            clamped = self._clamp(r)
            self.on_change()
            return clamped.topLeft() - self.rect().topLeft()
        return super().itemChange(change, value)

    def paint(self, painter: QPainter, option, widget=None):
        super().paint(painter, option, widget)
        r = self.rect()
        pen = QPen(QColor(255, 255, 255, 90), 1, Qt.SolidLine)
        painter.setPen(pen)
        if self.overlay == self.OVERLAY_THIRDS:
            for i in (1, 2):
                x = r.left() + r.width() * i / 3
                painter.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                y = r.top() + r.height() * i / 3
                painter.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        elif self.overlay == self.OVERLAY_DIAGONALS:
            painter.drawLine(r.topLeft(), r.bottomRight())
            painter.drawLine(r.topRight(), r.bottomLeft())
        elif self.overlay == self.OVERLAY_GOLDEN:
            phi = 0.382  # 1/φ²
            for f in (phi, 1 - phi):
                x = r.left() + r.width() * f
                painter.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                y = r.top() + r.height() * f
                painter.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        # handles
        painter.setPen(QPen(QColor(255, 255, 255, 230), 0))
        painter.setBrush(QBrush(QColor(255, 255, 255, 230)))
        s = self.HANDLE_SIZE
        for x, y in [
            (r.x(), r.y()), (r.right(), r.y()),
            (r.x(), r.bottom()), (r.right(), r.bottom()),
            (r.center().x(), r.y()), (r.center().x(), r.bottom()),
            (r.x(), r.center().y()), (r.right(), r.center().y()),
        ]:
            painter.drawRect(QRectF(x - s / 2, y - s / 2, s, s))


class ZoomableViewer(QGraphicsView):
    cropChanged = Signal(object)  # list[float] | None
    zoomChanged = Signal(float)
    brushStrokeCompleted = Signal(list, bool)  # list of [x_norm, y_norm], erase flag

    def __init__(self) -> None:
        super().__init__()
        self.setBackgroundBrush(QBrush(QColor("#101010")))
        self.setRenderHint(QPainter.SmoothPixmapTransform, True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setMinimumSize(400, 300)

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item = QGraphicsPixmapItem()
        self._pixmap_item.setTransformationMode(Qt.SmoothTransformation)
        self._scene.addItem(self._pixmap_item)

        self._fit_mode = True
        self._crop_item: _CropRect | None = None
        self._mask_items: dict[int, object] = {}
        self._brush_mode = False
        self._brush_radius_norm = 0.05
        self._brush_active: list[tuple[float, float]] = []
        self._brush_erase = False
        self._brush_cursor: QGraphicsEllipseItem | None = None

    def set_pixmap(self, pix: QPixmap) -> None:
        self._pixmap_item.setPixmap(pix)
        self._scene.setSceneRect(QRectF(pix.rect()))
        if self._fit_mode:
            self.fit()
        if self._crop_item is not None:
            self._crop_item.image_rect = QRectF(pix.rect())

    def set_array(self, rgb_uint8) -> None:
        self.set_pixmap(QPixmap.fromImage(to_qimage(rgb_uint8)))

    def show_jpeg(self, root: Path, asset: dict, orientation_quarters: int = 0) -> bool:
        prev = previews_dir(root) / f"{asset['content_hash']}.jpg"
        if prev.exists():
            pix = QPixmap(str(prev))
            if orientation_quarters % 4:
                from PySide6.QtGui import QTransform
                t = QTransform()
                t.rotate(90 * (orientation_quarters % 4))
                pix = pix.transformed(t, Qt.SmoothTransformation)
            self.set_pixmap(pix)
            return True
        self._pixmap_item.setPixmap(QPixmap())
        return False

    def fit(self) -> None:
        self._fit_mode = True
        if not self._pixmap_item.pixmap().isNull():
            self.fitInView(self._pixmap_item, Qt.KeepAspectRatio)
            self.zoomChanged.emit(self.transform().m11())

    def zoom_to(self, factor: float) -> None:
        self._fit_mode = False
        self.resetTransform()
        self.scale(factor, factor)
        self.zoomChanged.emit(factor)

    def zoom_in(self) -> None:
        self._fit_mode = False
        self.scale(1.25, 1.25)
        self.zoomChanged.emit(self.transform().m11())

    def zoom_out(self) -> None:
        self._fit_mode = False
        self.scale(1 / 1.25, 1 / 1.25)
        self.zoomChanged.emit(self.transform().m11())

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if self._fit_mode:
            self.fit()

    def wheelEvent(self, e):  # noqa: N802
        if e.modifiers() & Qt.ControlModifier or self._fit_mode is False:
            self._fit_mode = False
            factor = 1.2 if e.angleDelta().y() > 0 else 1 / 1.2
            self.scale(factor, factor)
            self.zoomChanged.emit(self.transform().m11())
            e.accept()
        else:
            super().wheelEvent(e)

    def mousePressEvent(self, e):  # noqa: N802
        if self._brush_mode and e.button() == Qt.LeftButton:
            pix = self._pixmap_item.pixmap()
            if not pix.isNull():
                sp = self.mapToScene(e.position().toPoint())
                xn = sp.x() / pix.width()
                yn = sp.y() / pix.height()
                if 0 <= xn <= 1 and 0 <= yn <= 1:
                    self._brush_erase = bool(e.modifiers() & Qt.AltModifier)
                    self._brush_active = [(xn, yn)]
                    self._update_brush_cursor(sp)
                    e.accept()
                    return
        if e.button() == Qt.MiddleButton or (
            e.button() == Qt.LeftButton and self._crop_item is None
            and not self._fit_mode and not self._brush_mode
        ):
            self.setDragMode(QGraphicsView.ScrollHandDrag)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._brush_mode:
            sp = self.mapToScene(e.position().toPoint())
            self._update_brush_cursor(sp)
            if self._brush_active:
                pix = self._pixmap_item.pixmap()
                if not pix.isNull():
                    xn = sp.x() / pix.width()
                    yn = sp.y() / pix.height()
                    if 0 <= xn <= 1 and 0 <= yn <= 1:
                        self._brush_active.append((xn, yn))
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if self._brush_mode and e.button() == Qt.LeftButton and self._brush_active:
            stroke = [[x, y] for x, y in self._brush_active]
            self._brush_active = []
            self.brushStrokeCompleted.emit(stroke, self._brush_erase)
            e.accept()
            return
        super().mouseReleaseEvent(e)
        self.setDragMode(QGraphicsView.NoDrag)

    def leaveEvent(self, e):  # noqa: N802
        if self._brush_mode:
            self._remove_brush_cursor()
        super().leaveEvent(e)

    # --- crop ---
    def begin_crop(self, current: list[float] | None, aspect: float | None) -> None:
        if self._pixmap_item.pixmap().isNull():
            return
        if self._crop_item is not None:
            return
        rect = QRectF(self._pixmap_item.pixmap().rect())
        self._crop_item = _CropRect(rect, lambda: self.cropChanged.emit(self._crop_item.normalized() if self._crop_item else None))
        self._crop_item.aspect_ratio = aspect
        self._scene.addItem(self._crop_item)
        if current is not None:
            self._crop_item.set_normalized(current)

    def set_crop_aspect(self, aspect: float | None) -> None:
        if self._crop_item is not None:
            self._crop_item.set_aspect(aspect)

    def set_crop_overlay(self, overlay: str) -> None:
        if self._crop_item is not None:
            self._crop_item.overlay = overlay
            self._crop_item.update()

    def reset_crop(self) -> None:
        if self._crop_item is not None:
            self._crop_item.reset()

    def end_crop(self) -> list[float] | None:
        if self._crop_item is None:
            return None
        norm = self._crop_item.normalized()
        self._scene.removeItem(self._crop_item)
        self._crop_item = None
        if norm == [0.0, 0.0, 1.0, 1.0]:
            return None
        return norm

    def is_cropping(self) -> bool:
        return self._crop_item is not None

    # --- mask overlays (local adjustments) ---
    def clear_mask_overlays(self) -> None:
        for item in list(self._mask_items.values()):
            self._scene.removeItem(item)
        self._mask_items.clear()

    def add_radial_overlay(self, idx: int, la: LocalAdjustment, on_change) -> None:
        if la.radial is None:
            return
        pix = self._pixmap_item.pixmap()
        if pix.isNull():
            return
        item = RadialMaskItem(
            pix.width(), pix.height(),
            la.radial.cx, la.radial.cy, la.radial.rx, la.radial.ry,
            la.radial.angle, la.radial.feather,
            on_change,
        )
        self._scene.addItem(item)
        self._mask_items[idx] = item

    def add_graduated_overlay(self, idx: int, la: LocalAdjustment, on_change) -> None:
        if la.graduated is None:
            return
        pix = self._pixmap_item.pixmap()
        if pix.isNull():
            return
        item = GraduatedMaskItem(
            pix.width(), pix.height(),
            la.graduated.x1, la.graduated.y1, la.graduated.x2, la.graduated.y2,
            on_change,
        )
        self._scene.addItem(item)
        self._mask_items[idx] = item

    def remove_mask_overlay(self, idx: int) -> None:
        item = self._mask_items.pop(idx, None)
        if item is not None:
            self._scene.removeItem(item)

    def set_mask_overlays_visible(self, visible: bool) -> None:
        for item in self._mask_items.values():
            item.setVisible(visible)

    # --- brush painting ---
    def set_brush_mode(self, on: bool, radius_norm: float | None = None) -> None:
        self._brush_mode = on
        if radius_norm is not None:
            self._brush_radius_norm = max(0.005, min(0.5, radius_norm))
        self._brush_active = []
        if on:
            self.viewport().setCursor(Qt.CrossCursor)
        else:
            self.viewport().setCursor(Qt.ArrowCursor)
            self._remove_brush_cursor()

    def set_brush_radius(self, radius_norm: float) -> None:
        self._brush_radius_norm = max(0.005, min(0.5, radius_norm))
        # Update cursor if visible
        if self._brush_cursor is not None and not self._pixmap_item.pixmap().isNull():
            r_px = self._brush_radius_norm * self._pixmap_item.pixmap().width()
            rect = self._brush_cursor.rect()
            cx = rect.x() + rect.width() / 2
            cy = rect.y() + rect.height() / 2
            self._brush_cursor.setRect(cx - r_px, cy - r_px, r_px * 2, r_px * 2)

    def _remove_brush_cursor(self) -> None:
        if self._brush_cursor is not None:
            self._scene.removeItem(self._brush_cursor)
            self._brush_cursor = None

    def _update_brush_cursor(self, scene_pos: QPointF) -> None:
        pix = self._pixmap_item.pixmap()
        if pix.isNull():
            return
        r_px = self._brush_radius_norm * pix.width()
        if self._brush_cursor is None:
            pen = QPen(QColor(255, 220, 80, 220), 1.5)
            br = QBrush(QColor(255, 220, 80, 40))
            self._brush_cursor = self._scene.addEllipse(0, 0, r_px * 2, r_px * 2, pen, br)
            self._brush_cursor.setZValue(50)
        self._brush_cursor.setRect(
            scene_pos.x() - r_px, scene_pos.y() - r_px, r_px * 2, r_px * 2
        )
