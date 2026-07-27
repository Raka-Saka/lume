from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import QGraphicsItem, QGraphicsView

from ..compose.layers import Layer
from .viewer import ZoomableViewer


class _TransformOverlay(QGraphicsItem):
    """Bounding box + 8 resize handles for the selected compose layer.

    Drag inside body → on_move(dx_norm, dy_norm).
    Drag any handle → on_bbox(cx, cy, w, h) normalized.
    """

    HANDLE = 10
    ROTATE_OFFSET = 28

    def __init__(
        self,
        layer: Layer,
        image_w: int,
        image_h: int,
        on_move: Callable[[float, float], None],
        on_bbox: Callable[[float, float, float, float], None],
        on_rotate: Callable[[float], None] | None = None,
    ) -> None:
        super().__init__()
        self.layer = layer
        self.image_w = image_w
        self.image_h = image_h
        self.on_move = on_move
        self.on_bbox = on_bbox
        self.on_rotate = on_rotate or (lambda _deg: None)
        self._dragging: str | None = None
        self._drag_start = QPointF()
        self._drag_initial: tuple[float, float, float, float] = (0, 0, 0, 0)
        self._drag_rot_initial: float = 0.0
        self.setAcceptHoverEvents(True)
        self.setZValue(30)

    def update_for_layer(self, layer: Layer) -> None:
        self.prepareGeometryChange()
        self.layer = layer
        self.update()

    def _bbox_pixels(self) -> tuple[float, float, float, float]:
        """Return (cx, cy, w, h) in scene pixels for the layer's bounding box."""
        l = self.layer
        if l.kind == "rect" and l.rect:
            r = l.rect
            return (r.x * self.image_w, r.y * self.image_h,
                    max(20.0, r.w * self.image_w), max(20.0, r.h * self.image_h))
        if l.kind == "ellipse" and l.ellipse:
            e = l.ellipse
            return (e.x * self.image_w, e.y * self.image_h,
                    max(20.0, e.w * self.image_w), max(20.0, e.h * self.image_h))
        if l.kind == "image" and l.image:
            im = l.image
            return (im.x * self.image_w, im.y * self.image_h,
                    max(20.0, im.w * self.image_w), max(20.0, im.h * self.image_h))
        if l.kind == "text" and l.text:
            t = l.text
            short = min(self.image_w, self.image_h)
            tw = max(short * 0.10, t.font_size * short * max(1, len(t.text)) * 0.3)
            th = max(short * 0.05, t.font_size * short * 1.2)
            return t.x * self.image_w, t.y * self.image_h, tw, th
        if l.kind == "line" and l.line:
            ln = l.line
            cx = (ln.x1 + ln.x2) / 2 * self.image_w
            cy = (ln.y1 + ln.y2) / 2 * self.image_h
            w = max(abs(ln.x2 - ln.x1) * self.image_w, 20.0)
            h = max(abs(ln.y2 - ln.y1) * self.image_h, 20.0)
            return cx, cy, w, h
        return self.image_w / 2, self.image_h / 2, 100, 100

    def boundingRect(self) -> QRectF:  # noqa: N802
        cx, cy, w, h = self._bbox_pixels()
        pad = self.HANDLE + 4
        # Include rotation handle protrusion above the top
        top_pad = pad + self.ROTATE_OFFSET
        return QRectF(cx - w / 2 - pad, cy - h / 2 - top_pad, w + 2 * pad, h + top_pad + pad)

    def _rotation_handle_pos(self) -> tuple[float, float]:
        cx, cy, w, h = self._bbox_pixels()
        return cx, cy - h / 2 - self.ROTATE_OFFSET

    def _layer_rotation(self) -> float:
        l = self.layer
        if l.kind == "rect" and l.rect: return l.rect.rotation
        if l.kind == "ellipse" and l.ellipse: return l.ellipse.rotation
        if l.kind == "text" and l.text: return l.text.rotation
        if l.kind == "image" and l.image: return l.image.rotation
        return 0.0

    def _handle_positions(self) -> dict[str, tuple[float, float]]:
        cx, cy, w, h = self._bbox_pixels()
        x1, y1 = cx - w / 2, cy - h / 2
        x2, y2 = cx + w / 2, cy + h / 2
        return {
            "tl": (x1, y1), "t": (cx, y1), "tr": (x2, y1),
            "l":  (x1, cy),                "r":  (x2, cy),
            "bl": (x1, y2), "b": (cx, y2), "br": (x2, y2),
        }

    def _hit_test(self, sp_x: float, sp_y: float) -> str | None:
        slack = self.HANDLE
        rx, ry = self._rotation_handle_pos()
        if (sp_x - rx) ** 2 + (sp_y - ry) ** 2 <= (slack * 1.2) ** 2:
            return "rotate"
        for name, (hx, hy) in self._handle_positions().items():
            if abs(sp_x - hx) <= slack and abs(sp_y - hy) <= slack:
                return name
        cx, cy, w, h = self._bbox_pixels()
        if abs(sp_x - cx) <= w / 2 and abs(sp_y - cy) <= h / 2:
            return "body"
        return None

    def paint(self, painter, option, widget=None):
        cx, cy, w, h = self._bbox_pixels()
        # Bounding box
        painter.setPen(QPen(QColor(110, 180, 255, 230), 1.5, Qt.DashLine))
        painter.setBrush(QBrush(Qt.NoBrush))
        painter.drawRect(QRectF(cx - w / 2, cy - h / 2, w, h))
        # Handles
        painter.setPen(QPen(QColor(0, 0, 0, 200), 1))
        painter.setBrush(QBrush(QColor(120, 190, 255, 250)))
        s = self.HANDLE
        for hx, hy in self._handle_positions().values():
            painter.drawRect(QRectF(hx - s / 2, hy - s / 2, s, s))
        # Rotation handle (only for kinds that support rotation)
        if self.layer.kind in ("rect", "ellipse", "text", "image"):
            rx, ry = self._rotation_handle_pos()
            painter.setPen(QPen(QColor(110, 180, 255, 200), 1.5))
            painter.drawLine(QPointF(cx, cy - h / 2), QPointF(rx, ry))
            painter.setPen(QPen(QColor(0, 0, 0, 180), 1))
            painter.setBrush(QBrush(QColor(120, 190, 255, 250)))
            painter.drawEllipse(QPointF(rx, ry), s / 2 + 1, s / 2 + 1)

    def hoverMoveEvent(self, e):  # noqa: N802
        h = self._hit_test(e.scenePos().x(), e.scenePos().y())
        cursors = {
            "tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor,
            "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
            "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
            "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
            "body": Qt.SizeAllCursor,
            "rotate": Qt.CrossCursor,
        }
        self.setCursor(cursors.get(h, Qt.ArrowCursor))
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton:
            e.ignore()
            return
        sp = e.scenePos()
        handle = self._hit_test(sp.x(), sp.y())
        if handle is None:
            e.ignore()
            return
        self._dragging = handle
        self._drag_start = sp
        self._drag_initial = self._bbox_pixels()
        self._drag_rot_initial = self._layer_rotation()
        e.accept()

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._dragging is None:
            return
        sp = e.scenePos()
        dx_px = sp.x() - self._drag_start.x()
        dy_px = sp.y() - self._drag_start.y()
        cx0, cy0, w0, h0 = self._drag_initial
        if self._dragging == "body":
            dx_n = dx_px / self.image_w
            dy_n = dy_px / self.image_h
            self.on_move(dx_n, dy_n)
            self._drag_start = sp
            e.accept()
            return
        if self._dragging == "rotate":
            import math
            ang = math.degrees(math.atan2(sp.y() - cy0, sp.x() - cx0)) + 90.0
            # Normalize to (-180, 180]
            ang = ((ang + 180) % 360) - 180
            self.on_rotate(ang)
            e.accept()
            return
        x1, y1 = cx0 - w0 / 2, cy0 - h0 / 2
        x2, y2 = cx0 + w0 / 2, cy0 + h0 / 2
        if "l" in self._dragging:
            x1 = min(x1 + dx_px, x2 - 20)
        if "r" in self._dragging:
            x2 = max(x2 + dx_px, x1 + 20)
        if "t" in self._dragging:
            y1 = min(y1 + dy_px, y2 - 20)
        if "b" in self._dragging:
            y2 = max(y2 + dy_px, y1 + 20)
        new_cx = (x1 + x2) / 2
        new_cy = (y1 + y2) / 2
        new_w = x2 - x1
        new_h = y2 - y1
        self.on_bbox(
            new_cx / self.image_w,
            new_cy / self.image_h,
            new_w / self.image_w,
            new_h / self.image_h,
        )
        e.accept()

    def mouseReleaseEvent(self, e):  # noqa: N802
        self._dragging = None


class ComposeViewer(ZoomableViewer):
    """ZoomableViewer with a Photoshop-style tool mode for compose authoring.

    Emits:
      shapeCreated(kind, cx, cy, w, h)   normalized — fired on mouse-release of rect/ellipse drag
      lineCreated(x1, y1, x2, y2)        normalized — fired on mouse-release of line drag
      textRequested(x, y)                normalized — click in text mode
      layerHitTested(x, y)               normalized — click in move mode; main_window picks layer
      layerDragged(dx, dy)               normalized delta — mouse move with move tool after a hit
    """

    shapeCreated = Signal(str, float, float, float, float)
    lineCreated = Signal(float, float, float, float)
    textRequested = Signal(float, float)
    layerHitTested = Signal(float, float)
    layerDragged = Signal(float, float)

    def __init__(self) -> None:
        super().__init__()
        self._tool = "move"
        self._drag_start_norm: tuple[float, float] | None = None
        self._last_pos_norm: tuple[float, float] | None = None
        self._preview_item = None
        self._is_layer_drag = False
        self._transform_overlay: _TransformOverlay | None = None
        self._on_move_cb: Callable[[float, float], None] | None = None
        self._on_bbox_cb: Callable[[float, float, float, float], None] | None = None
        self._on_rotate_cb: Callable[[float], None] | None = None

    def set_drag_callbacks(
        self,
        on_move: Callable[[float, float], None],
        on_bbox: Callable[[float, float, float, float], None],
        on_rotate: Callable[[float], None] | None = None,
    ) -> None:
        self._on_move_cb = on_move
        self._on_bbox_cb = on_bbox
        self._on_rotate_cb = on_rotate

    def set_selected_layer(self, layer: Layer | None) -> None:
        # Remove existing overlay
        if self._transform_overlay is not None:
            self._scene.removeItem(self._transform_overlay)
            self._transform_overlay = None
        if layer is None:
            return
        pix = self._pixmap_item.pixmap()
        if pix.isNull():
            return
        overlay = _TransformOverlay(
            layer, pix.width(), pix.height(),
            on_move=self._on_move_cb or (lambda dx, dy: None),
            on_bbox=self._on_bbox_cb or (lambda *_: None),
            on_rotate=self._on_rotate_cb or (lambda _deg: None),
        )
        self._scene.addItem(overlay)
        self._transform_overlay = overlay

    def refresh_selected_layer(self, layer: Layer | None) -> None:
        """Update the overlay's reference to the (same) selected layer after edits."""
        if self._transform_overlay is None:
            if layer is not None:
                self.set_selected_layer(layer)
            return
        if layer is None:
            self.set_selected_layer(None)
            return
        self._transform_overlay.update_for_layer(layer)

    def set_tool(self, tool: str) -> None:
        self._tool = tool
        cursors = {
            "move": Qt.ArrowCursor,
            "text": Qt.IBeamCursor,
            "rect": Qt.CrossCursor,
            "ellipse": Qt.CrossCursor,
            "line": Qt.CrossCursor,
            "hand": Qt.OpenHandCursor,
            "zoom": Qt.PointingHandCursor,
        }
        self.viewport().setCursor(cursors.get(tool, Qt.ArrowCursor))
        self._clear_preview()

    def current_tool(self) -> str:
        return self._tool

    # --- mouse handlers (override parent for compose tools) ---
    def mousePressEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton:
            super().mousePressEvent(e)
            return
        pix = self._pixmap_item.pixmap()
        if pix.isNull():
            super().mousePressEvent(e)
            return
        sp = self.mapToScene(e.position().toPoint())
        xn = sp.x() / pix.width()
        yn = sp.y() / pix.height()
        if not (0 <= xn <= 1 and 0 <= yn <= 1):
            super().mousePressEvent(e)
            return
        t = self._tool
        if t == "text":
            self.textRequested.emit(xn, yn)
            e.accept()
            return
        if t in ("rect", "ellipse", "line"):
            self._drag_start_norm = (xn, yn)
            self._start_preview(sp.x(), sp.y())
            e.accept()
            return
        if t == "move":
            self._drag_start_norm = (xn, yn)
            self._last_pos_norm = (xn, yn)
            self._is_layer_drag = True
            self.layerHitTested.emit(xn, yn)
            e.accept()
            return
        if t == "zoom":
            factor = (1 / 1.5) if (e.modifiers() & Qt.AltModifier) else 1.5
            self.scale(factor, factor)
            self.zoomChanged.emit(self.transform().m11())
            self._fit_mode = False
            e.accept()
            return
        if t == "hand":
            self.setDragMode(QGraphicsView.ScrollHandDrag)
            super().mousePressEvent(e)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):  # noqa: N802
        pix = self._pixmap_item.pixmap()
        if self._drag_start_norm is not None and not pix.isNull():
            sp = self.mapToScene(e.position().toPoint())
            xn = max(0.0, min(1.0, sp.x() / pix.width()))
            yn = max(0.0, min(1.0, sp.y() / pix.height()))
            if self._tool in ("rect", "ellipse", "line"):
                self._update_preview(sp.x(), sp.y())
                e.accept()
                return
            if self._tool == "move" and self._is_layer_drag and self._last_pos_norm:
                dx = xn - self._last_pos_norm[0]
                dy = yn - self._last_pos_norm[1]
                if dx != 0 or dy != 0:
                    self.layerDragged.emit(dx, dy)
                self._last_pos_norm = (xn, yn)
                e.accept()
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if self._drag_start_norm and self._tool in ("rect", "ellipse", "line"):
            pix = self._pixmap_item.pixmap()
            if not pix.isNull():
                sp = self.mapToScene(e.position().toPoint())
                xn_end = max(0.0, min(1.0, sp.x() / pix.width()))
                yn_end = max(0.0, min(1.0, sp.y() / pix.height()))
                x1, y1 = self._drag_start_norm
                if self._tool == "line":
                    if (xn_end - x1) ** 2 + (yn_end - y1) ** 2 > 0.0001:
                        self.lineCreated.emit(x1, y1, xn_end, yn_end)
                else:
                    cx = (x1 + xn_end) / 2.0
                    cy = (y1 + yn_end) / 2.0
                    w = abs(xn_end - x1)
                    h = abs(yn_end - y1)
                    if w > 0.01 and h > 0.01:
                        self.shapeCreated.emit(self._tool, cx, cy, w, h)
            self._drag_start_norm = None
            self._clear_preview()
            e.accept()
            return
        if self._is_layer_drag:
            self._is_layer_drag = False
            self._drag_start_norm = None
            self._last_pos_norm = None
            e.accept()
            return
        super().mouseReleaseEvent(e)
        if self._tool == "hand":
            self.setDragMode(QGraphicsView.NoDrag)

    # --- preview drawing ---
    def _start_preview(self, x: float, y: float) -> None:
        pen = QPen(QColor(255, 220, 80, 230), 1.5, Qt.DashLine)
        if self._tool == "rect":
            self._preview_item = self._scene.addRect(x, y, 0, 0, pen, QBrush(QColor(255, 220, 80, 30)))
        elif self._tool == "ellipse":
            self._preview_item = self._scene.addEllipse(x, y, 0, 0, pen, QBrush(QColor(255, 220, 80, 30)))
        elif self._tool == "line":
            self._preview_item = self._scene.addLine(x, y, x, y, pen)
        if self._preview_item is not None:
            self._preview_item.setZValue(60)

    def _update_preview(self, x: float, y: float) -> None:
        if self._preview_item is None or self._drag_start_norm is None:
            return
        pix = self._pixmap_item.pixmap()
        x0 = self._drag_start_norm[0] * pix.width()
        y0 = self._drag_start_norm[1] * pix.height()
        if self._tool in ("rect", "ellipse"):
            self._preview_item.setRect(
                QRectF(min(x0, x), min(y0, y), abs(x - x0), abs(y - y0))
            )
        elif self._tool == "line":
            self._preview_item.setLine(x0, y0, x, y)

    def _clear_preview(self) -> None:
        if self._preview_item is not None:
            self._scene.removeItem(self._preview_item)
            self._preview_item = None
