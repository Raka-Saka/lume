from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..compose.layers import BLEND_MODES, Composition, Layer, layer_at_point, move_layer
from .collapsible import CollapsibleSection
from .develop_panel import EditSlider


def _layer_color(layer: Layer) -> list[int]:
    if layer.kind == "text" and layer.text:
        return layer.text.color
    if layer.kind == "rect" and layer.rect and layer.rect.fill_color:
        return layer.rect.fill_color
    if layer.kind == "ellipse" and layer.ellipse and layer.ellipse.fill_color:
        return layer.ellipse.fill_color
    if layer.kind == "line" and layer.line:
        return layer.line.color
    return [200, 200, 200]


def _layer_icon(layer: Layer) -> QIcon:
    pix = QPixmap(32, 32)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    color = QColor(*_layer_color(layer))
    if layer.kind == "text":
        p.setPen(QPen(color, 2))
        f = QFont()
        f.setPointSize(18)
        f.setBold(True)
        p.setFont(f)
        p.drawText(pix.rect(), Qt.AlignCenter, "T")
    elif layer.kind == "rect":
        p.fillRect(QRect(4, 8, 24, 16), color)
        p.setPen(QPen(QColor(80, 80, 80), 1))
        p.drawRect(QRect(4, 8, 23, 15))
    elif layer.kind == "ellipse":
        p.setBrush(QBrush(color))
        p.setPen(QPen(QColor(80, 80, 80), 1))
        p.drawEllipse(QRect(4, 4, 24, 24))
    elif layer.kind == "line":
        p.setPen(QPen(color, 3))
        p.drawLine(4, 26, 28, 6)
    elif layer.kind == "image":
        # Render the actual image if available, scaled to fit
        if layer.image and layer.image.path:
            src = QPixmap(layer.image.path)
            if not src.isNull():
                scaled = src.scaled(28, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                ox = (32 - scaled.width()) // 2
                oy = (32 - scaled.height()) // 2
                p.drawPixmap(ox, oy, scaled)
            else:
                p.setPen(QPen(QColor(150, 150, 150), 2))
                p.drawRect(QRect(4, 4, 24, 24))
                p.drawLine(4, 28, 28, 4)
        else:
            p.setPen(QPen(QColor(120, 120, 120), 2))
            p.drawRect(QRect(4, 4, 24, 24))
    p.end()
    return QIcon(pix)


def _color_button(initial: list[int]) -> QPushButton:
    btn = QPushButton()
    btn.setFixedWidth(60)
    btn.setFixedHeight(24)
    _set_color_btn(btn, initial)
    return btn


def _set_color_btn(btn: QPushButton, color: list[int] | None) -> None:
    if color is None:
        btn.setStyleSheet("background: transparent; border: 1px dashed #888;")
        btn.setText("none")
    else:
        css_color = f"rgb({color[0]}, {color[1]}, {color[2]})"
        text_color = "white" if sum(color) / 3 < 128 else "black"
        btn.setStyleSheet(
            f"background: {css_color}; color: {text_color}; border: 1px solid #888;"
        )
        btn.setText("")


class ComposePanel(QWidget):
    compositionChanged = Signal(object)  # Composition
    layerSelected = Signal(int)  # active layer index, -1 if none

    def __init__(self) -> None:
        super().__init__()
        self._comp = Composition()
        self._active_idx = -1
        self._building = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border:0; }")
        outer.addWidget(scroll)

        inner = QWidget()
        scroll.setWidget(inner)
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top action bar
        top_box = QWidget()
        top_box.setStyleSheet("background:#252527;")
        top = QHBoxLayout(top_box)
        top.setContentsMargins(8, 6, 8, 6)
        for label, kind in [("+ Text", "text"), ("+ Rect", "rect"),
                             ("+ Ellipse", "ellipse"), ("+ Line", "line")]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda checked=False, k=kind: self._add_layer(k))
            top.addWidget(btn)
        btn_img = QPushButton("+ Image…")
        btn_img.clicked.connect(self._on_add_image)
        top.addWidget(btn_img)
        layout.addWidget(top_box)

        # Layers list
        layers_sec = CollapsibleSection("Layers", expanded=True)
        list_row = QHBoxLayout()
        self.layer_list = QListWidget()
        self.layer_list.setMaximumHeight(160)
        self.layer_list.currentRowChanged.connect(self._on_row_changed)
        list_row.addWidget(self.layer_list, 1)
        list_btns = QVBoxLayout()
        up = QPushButton("▲")
        up.setFixedWidth(28)
        up.clicked.connect(self._move_up)
        down = QPushButton("▼")
        down.setFixedWidth(28)
        down.clicked.connect(self._move_down)
        delete = QPushButton("✕")
        delete.setFixedWidth(28)
        delete.clicked.connect(self._delete_layer)
        list_btns.addWidget(up)
        list_btns.addWidget(down)
        list_btns.addWidget(delete)
        list_btns.addStretch(1)
        list_row.addLayout(list_btns)
        layers_sec.add_layout(list_row)
        self.visible_chk = QCheckBox("Layer visible")
        self.visible_chk.toggled.connect(self._on_visible_toggled)
        layers_sec.add(self.visible_chk)
        layout.addWidget(layers_sec)

        # Common properties
        common_sec = CollapsibleSection("Layer properties", expanded=True)
        bm_row = QHBoxLayout()
        bm_row.addWidget(QLabel("Blend:"))
        self.blend_combo = QComboBox()
        for m in BLEND_MODES:
            self.blend_combo.addItem(m.replace("_", " ").title(), m)
        self.blend_combo.currentIndexChanged.connect(self._on_blend_changed)
        bm_row.addWidget(self.blend_combo, 1)
        common_sec.add_layout(bm_row)
        self.s_opacity = EditSlider("Opacity", 0, 100, 1)
        self.s_opacity.setValue(100)
        self.s_opacity.valueChanged.connect(self._on_opacity_changed)
        common_sec.add(self.s_opacity)
        layout.addWidget(common_sec)

        # Type-specific stack
        self.type_stack = QStackedWidget()
        self.type_pages: dict[str, QWidget] = {
            "text": self._build_text_page(),
            "rect": self._build_rect_page(),
            "ellipse": self._build_ellipse_page(),
            "line": self._build_line_page(),
            "image": self._build_image_page(),
            "empty": self._build_empty_page(),
        }
        for k in ("empty", "text", "rect", "ellipse", "line", "image"):
            self.type_stack.addWidget(self.type_pages[k])
        self.type_stack.setCurrentWidget(self.type_pages["empty"])
        layout.addWidget(self.type_stack)

        layout.addStretch(1)
        self._populate_for_layer(None)

    # ---- Build pages ----
    def _build_empty_page(self) -> QWidget:
        w = QWidget()
        L = QVBoxLayout(w)
        L.setContentsMargins(12, 8, 12, 8)
        L.addWidget(QLabel("<i>Add a layer or select one to edit its properties.</i>"))
        L.addStretch(1)
        return w

    def _build_text_page(self) -> QWidget:
        w = QWidget()
        L = QVBoxLayout(w)
        L.setContentsMargins(8, 6, 8, 6)
        L.setSpacing(4)
        L.addWidget(QLabel("<b>Text</b>"))
        self.text_edit = QLineEdit()
        self.text_edit.textChanged.connect(self._on_text_changed)
        L.addWidget(self.text_edit)
        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Color:"))
        self.text_color_btn = _color_button([255, 255, 255])
        self.text_color_btn.clicked.connect(self._on_text_color_clicked)
        color_row.addWidget(self.text_color_btn)
        color_row.addStretch(1)
        L.addLayout(color_row)
        style_row = QHBoxLayout()
        self.text_bold = QCheckBox("Bold")
        self.text_bold.toggled.connect(self._on_text_style_changed)
        self.text_italic = QCheckBox("Italic")
        self.text_italic.toggled.connect(self._on_text_style_changed)
        style_row.addWidget(self.text_bold)
        style_row.addWidget(self.text_italic)
        style_row.addStretch(1)
        L.addLayout(style_row)
        self.s_text_size = EditSlider("Size %", 1, 30, 0.5)
        self.s_text_size.setValue(6)
        self.s_text_size.valueChanged.connect(lambda v: self._set_text_attr("font_size", v / 100.0))
        L.addWidget(self.s_text_size)
        self.s_text_x = EditSlider("X", 0, 100, 0.5)
        self.s_text_x.setValue(50)
        self.s_text_x.valueChanged.connect(lambda v: self._set_text_attr("x", v / 100.0))
        L.addWidget(self.s_text_x)
        self.s_text_y = EditSlider("Y", 0, 100, 0.5)
        self.s_text_y.setValue(50)
        self.s_text_y.valueChanged.connect(lambda v: self._set_text_attr("y", v / 100.0))
        L.addWidget(self.s_text_y)
        self.s_text_rot = EditSlider("Rotate", -180, 180, 1)
        self.s_text_rot.valueChanged.connect(lambda v: self._set_text_attr("rotation", v))
        L.addWidget(self.s_text_rot)
        L.addStretch(1)
        return w

    def _build_rect_page(self) -> QWidget:
        w = QWidget()
        L = QVBoxLayout(w)
        L.setContentsMargins(8, 6, 8, 6)
        L.setSpacing(4)
        L.addWidget(QLabel("<b>Rectangle</b>"))
        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Fill:"))
        self.rect_fill_btn = _color_button([255, 255, 255])
        self.rect_fill_btn.clicked.connect(self._on_rect_fill_clicked)
        color_row.addWidget(self.rect_fill_btn)
        color_row.addStretch(1)
        L.addLayout(color_row)
        self.s_rect_x = EditSlider("X", 0, 100, 0.5)
        self.s_rect_x.setValue(50)
        self.s_rect_x.valueChanged.connect(lambda v: self._set_rect_attr("x", v / 100.0))
        L.addWidget(self.s_rect_x)
        self.s_rect_y = EditSlider("Y", 0, 100, 0.5)
        self.s_rect_y.setValue(50)
        self.s_rect_y.valueChanged.connect(lambda v: self._set_rect_attr("y", v / 100.0))
        L.addWidget(self.s_rect_y)
        self.s_rect_w = EditSlider("Width", 1, 100, 0.5)
        self.s_rect_w.setValue(30)
        self.s_rect_w.valueChanged.connect(lambda v: self._set_rect_attr("w", v / 100.0))
        L.addWidget(self.s_rect_w)
        self.s_rect_h = EditSlider("Height", 1, 100, 0.5)
        self.s_rect_h.setValue(15)
        self.s_rect_h.valueChanged.connect(lambda v: self._set_rect_attr("h", v / 100.0))
        L.addWidget(self.s_rect_h)
        self.s_rect_rot = EditSlider("Rotate", -180, 180, 1)
        self.s_rect_rot.valueChanged.connect(lambda v: self._set_rect_attr("rotation", v))
        L.addWidget(self.s_rect_rot)
        self.s_rect_radius = EditSlider("Corner %", 0, 100, 1)
        self.s_rect_radius.valueChanged.connect(lambda v: self._set_rect_attr("corner_radius", v / 100.0))
        L.addWidget(self.s_rect_radius)
        L.addStretch(1)
        return w

    def _build_ellipse_page(self) -> QWidget:
        w = QWidget()
        L = QVBoxLayout(w)
        L.setContentsMargins(8, 6, 8, 6)
        L.setSpacing(4)
        L.addWidget(QLabel("<b>Ellipse</b>"))
        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Fill:"))
        self.ellipse_fill_btn = _color_button([255, 255, 255])
        self.ellipse_fill_btn.clicked.connect(self._on_ellipse_fill_clicked)
        color_row.addWidget(self.ellipse_fill_btn)
        color_row.addStretch(1)
        L.addLayout(color_row)
        self.s_ell_x = EditSlider("X", 0, 100, 0.5)
        self.s_ell_x.setValue(50)
        self.s_ell_x.valueChanged.connect(lambda v: self._set_ellipse_attr("x", v / 100.0))
        L.addWidget(self.s_ell_x)
        self.s_ell_y = EditSlider("Y", 0, 100, 0.5)
        self.s_ell_y.setValue(50)
        self.s_ell_y.valueChanged.connect(lambda v: self._set_ellipse_attr("y", v / 100.0))
        L.addWidget(self.s_ell_y)
        self.s_ell_w = EditSlider("Width", 1, 100, 0.5)
        self.s_ell_w.setValue(20)
        self.s_ell_w.valueChanged.connect(lambda v: self._set_ellipse_attr("w", v / 100.0))
        L.addWidget(self.s_ell_w)
        self.s_ell_h = EditSlider("Height", 1, 100, 0.5)
        self.s_ell_h.setValue(20)
        self.s_ell_h.valueChanged.connect(lambda v: self._set_ellipse_attr("h", v / 100.0))
        L.addWidget(self.s_ell_h)
        self.s_ell_rot = EditSlider("Rotate", -180, 180, 1)
        self.s_ell_rot.valueChanged.connect(lambda v: self._set_ellipse_attr("rotation", v))
        L.addWidget(self.s_ell_rot)
        L.addStretch(1)
        return w

    def _build_image_page(self) -> QWidget:
        w = QWidget()
        L = QVBoxLayout(w)
        L.setContentsMargins(8, 6, 8, 6)
        L.setSpacing(4)
        L.addWidget(QLabel("<b>Image layer</b>"))
        self.image_path_label = QLabel("<i>(no image)</i>")
        self.image_path_label.setWordWrap(True)
        self.image_path_label.setStyleSheet("color:#888; font-size:11px;")
        L.addWidget(self.image_path_label)
        replace_btn = QPushButton("Replace image…")
        replace_btn.clicked.connect(self._on_replace_image)
        L.addWidget(replace_btn)
        self.s_img_x = EditSlider("X", 0, 100, 0.5)
        self.s_img_x.setValue(50)
        self.s_img_x.valueChanged.connect(lambda v: self._set_image_attr("x", v / 100.0))
        L.addWidget(self.s_img_x)
        self.s_img_y = EditSlider("Y", 0, 100, 0.5)
        self.s_img_y.setValue(50)
        self.s_img_y.valueChanged.connect(lambda v: self._set_image_attr("y", v / 100.0))
        L.addWidget(self.s_img_y)
        self.s_img_w = EditSlider("Width", 1, 100, 0.5)
        self.s_img_w.setValue(30)
        self.s_img_w.valueChanged.connect(lambda v: self._set_image_attr("w", v / 100.0))
        L.addWidget(self.s_img_w)
        self.s_img_h = EditSlider("Height", 1, 100, 0.5)
        self.s_img_h.setValue(30)
        self.s_img_h.valueChanged.connect(lambda v: self._set_image_attr("h", v / 100.0))
        L.addWidget(self.s_img_h)
        self.s_img_rot = EditSlider("Rotate", -180, 180, 1)
        self.s_img_rot.valueChanged.connect(lambda v: self._set_image_attr("rotation", v))
        L.addWidget(self.s_img_rot)
        L.addStretch(1)
        return w

    def _build_line_page(self) -> QWidget:
        w = QWidget()
        L = QVBoxLayout(w)
        L.setContentsMargins(8, 6, 8, 6)
        L.setSpacing(4)
        L.addWidget(QLabel("<b>Line</b>"))
        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Color:"))
        self.line_color_btn = _color_button([255, 255, 255])
        self.line_color_btn.clicked.connect(self._on_line_color_clicked)
        color_row.addWidget(self.line_color_btn)
        color_row.addStretch(1)
        L.addLayout(color_row)
        self.s_line_x1 = EditSlider("X1", 0, 100, 0.5)
        self.s_line_x1.setValue(30)
        self.s_line_x1.valueChanged.connect(lambda v: self._set_line_attr("x1", v / 100.0))
        L.addWidget(self.s_line_x1)
        self.s_line_y1 = EditSlider("Y1", 0, 100, 0.5)
        self.s_line_y1.setValue(50)
        self.s_line_y1.valueChanged.connect(lambda v: self._set_line_attr("y1", v / 100.0))
        L.addWidget(self.s_line_y1)
        self.s_line_x2 = EditSlider("X2", 0, 100, 0.5)
        self.s_line_x2.setValue(70)
        self.s_line_x2.valueChanged.connect(lambda v: self._set_line_attr("x2", v / 100.0))
        L.addWidget(self.s_line_x2)
        self.s_line_y2 = EditSlider("Y2", 0, 100, 0.5)
        self.s_line_y2.setValue(50)
        self.s_line_y2.valueChanged.connect(lambda v: self._set_line_attr("y2", v / 100.0))
        L.addWidget(self.s_line_y2)
        self.s_line_w = EditSlider("Thickness", 0.1, 5, 0.1)
        self.s_line_w.setValue(0.5)
        self.s_line_w.valueChanged.connect(lambda v: self._set_line_attr("width", v / 100.0))
        L.addWidget(self.s_line_w)
        L.addStretch(1)
        return w

    # ---- Composition state ----
    def composition(self) -> Composition:
        return self._comp

    def set_composition(self, comp: Composition) -> None:
        self._building = True
        self._comp = comp
        self._active_idx = -1
        self._refresh_list()
        self._building = False
        if self._comp.layers:
            self.layer_list.setCurrentRow(0)
        else:
            self._populate_for_layer(None)

    def _refresh_list(self) -> None:
        cur = self.layer_list.currentRow()
        self.layer_list.blockSignals(True)
        self.layer_list.clear()
        for i, l in enumerate(self._comp.layers):
            label = l.name or f"{l.kind.title()} {i + 1}"
            if not l.visible:
                label = "○ " + label
            item = QListWidgetItem(_layer_icon(l), label)
            self.layer_list.addItem(item)
        self.layer_list.setIconSize(QRect(0, 0, 32, 32).size())
        self.layer_list.blockSignals(False)
        if 0 <= cur < len(self._comp.layers):
            self.layer_list.setCurrentRow(cur)

    def _current_layer(self) -> Layer | None:
        i = self._active_idx
        if 0 <= i < len(self._comp.layers):
            return self._comp.layers[i]
        return None

    def _emit_change(self) -> None:
        if self._building:
            return
        self.compositionChanged.emit(self._comp)

    # ---- Layer add / delete / reorder ----
    def _add_layer(self, kind: str) -> None:
        if self._building:
            return
        if kind == "text":
            l = Layer.new_text("Caption")
        elif kind == "rect":
            l = Layer.new_rect()
        elif kind == "ellipse":
            l = Layer.new_ellipse()
        elif kind == "line":
            l = Layer.new_line()
        else:
            return
        self._comp.layers.append(l)
        new_idx = len(self._comp.layers) - 1
        self._refresh_list()
        self.layer_list.setCurrentRow(new_idx)
        self._emit_change()

    def _delete_layer(self) -> None:
        i = self.layer_list.currentRow()
        if not (0 <= i < len(self._comp.layers)):
            return
        del self._comp.layers[i]
        self._active_idx = -1
        self._refresh_list()
        self._populate_for_layer(None)
        self._emit_change()

    def _move_up(self) -> None:
        i = self.layer_list.currentRow()
        if i <= 0:
            return
        self._comp.layers[i - 1], self._comp.layers[i] = (
            self._comp.layers[i], self._comp.layers[i - 1]
        )
        self._refresh_list()
        self.layer_list.setCurrentRow(i - 1)
        self._emit_change()

    def _move_down(self) -> None:
        i = self.layer_list.currentRow()
        if not (0 <= i < len(self._comp.layers) - 1):
            return
        self._comp.layers[i + 1], self._comp.layers[i] = (
            self._comp.layers[i], self._comp.layers[i + 1]
        )
        self._refresh_list()
        self.layer_list.setCurrentRow(i + 1)
        self._emit_change()

    # ---- Selection / sub-panel population ----
    def _on_row_changed(self, row: int) -> None:
        if self._building:
            return
        if 0 <= row < len(self._comp.layers):
            self._active_idx = row
            self._populate_for_layer(self._comp.layers[row])
        else:
            self._active_idx = -1
            self._populate_for_layer(None)
        self.layerSelected.emit(self._active_idx)

    def active_layer(self) -> Layer | None:
        return self._current_layer()

    def _populate_for_layer(self, l: Layer | None) -> None:
        self._building = True
        if l is None:
            self.type_stack.setCurrentWidget(self.type_pages["empty"])
            self.visible_chk.setChecked(True)
            self.s_opacity.setValue(100)
            self.blend_combo.setCurrentIndex(0)
            self._building = False
            return
        self.visible_chk.setChecked(l.visible)
        self.s_opacity.setValue(l.opacity)
        bm = l.blend_mode
        for i in range(self.blend_combo.count()):
            if self.blend_combo.itemData(i) == bm:
                self.blend_combo.setCurrentIndex(i)
                break
        self.type_stack.setCurrentWidget(self.type_pages.get(l.kind, self.type_pages["empty"]))
        if l.kind == "text" and l.text is not None:
            t = l.text
            self.text_edit.setText(t.text)
            _set_color_btn(self.text_color_btn, t.color)
            self.text_bold.setChecked(t.bold)
            self.text_italic.setChecked(t.italic)
            self.s_text_size.setValue(t.font_size * 100)
            self.s_text_x.setValue(t.x * 100)
            self.s_text_y.setValue(t.y * 100)
            self.s_text_rot.setValue(t.rotation)
        elif l.kind == "rect" and l.rect is not None:
            r = l.rect
            _set_color_btn(self.rect_fill_btn, r.fill_color)
            self.s_rect_x.setValue(r.x * 100)
            self.s_rect_y.setValue(r.y * 100)
            self.s_rect_w.setValue(r.w * 100)
            self.s_rect_h.setValue(r.h * 100)
            self.s_rect_rot.setValue(r.rotation)
            self.s_rect_radius.setValue(r.corner_radius * 100)
        elif l.kind == "ellipse" and l.ellipse is not None:
            e = l.ellipse
            _set_color_btn(self.ellipse_fill_btn, e.fill_color)
            self.s_ell_x.setValue(e.x * 100)
            self.s_ell_y.setValue(e.y * 100)
            self.s_ell_w.setValue(e.w * 100)
            self.s_ell_h.setValue(e.h * 100)
            self.s_ell_rot.setValue(e.rotation)
        elif l.kind == "line" and l.line is not None:
            ln = l.line
            _set_color_btn(self.line_color_btn, ln.color)
            self.s_line_x1.setValue(ln.x1 * 100)
            self.s_line_y1.setValue(ln.y1 * 100)
            self.s_line_x2.setValue(ln.x2 * 100)
            self.s_line_y2.setValue(ln.y2 * 100)
            self.s_line_w.setValue(ln.width * 100)
        elif l.kind == "image" and l.image is not None:
            im = l.image
            short_path = im.path
            if len(short_path) > 60:
                short_path = "…" + short_path[-58:]
            self.image_path_label.setText(short_path or "<i>(no image)</i>")
            self.s_img_x.setValue(im.x * 100)
            self.s_img_y.setValue(im.y * 100)
            self.s_img_w.setValue(im.w * 100)
            self.s_img_h.setValue(im.h * 100)
            self.s_img_rot.setValue(im.rotation)
        self._building = False

    # ---- Property handlers ----
    def _on_visible_toggled(self, on: bool) -> None:
        l = self._current_layer()
        if l is None or self._building:
            return
        l.visible = on
        self._refresh_list()
        self._emit_change()

    def _on_opacity_changed(self, v: float) -> None:
        l = self._current_layer()
        if l is None or self._building:
            return
        l.opacity = float(v)
        self._emit_change()

    def _on_blend_changed(self, idx: int) -> None:
        l = self._current_layer()
        if l is None or self._building:
            return
        l.blend_mode = self.blend_combo.itemData(idx) or "normal"
        self._emit_change()

    def _on_text_changed(self, text: str) -> None:
        l = self._current_layer()
        if l is None or l.kind != "text" or l.text is None or self._building:
            return
        l.text.text = text
        self._emit_change()

    def _on_text_style_changed(self, _on: bool) -> None:
        l = self._current_layer()
        if l is None or l.kind != "text" or l.text is None or self._building:
            return
        l.text.bold = self.text_bold.isChecked()
        l.text.italic = self.text_italic.isChecked()
        self._emit_change()

    def _set_text_attr(self, attr: str, value) -> None:
        l = self._current_layer()
        if l is None or l.kind != "text" or l.text is None or self._building:
            return
        setattr(l.text, attr, value)
        self._emit_change()

    def _set_rect_attr(self, attr: str, value) -> None:
        l = self._current_layer()
        if l is None or l.kind != "rect" or l.rect is None or self._building:
            return
        setattr(l.rect, attr, value)
        self._emit_change()

    def _set_ellipse_attr(self, attr: str, value) -> None:
        l = self._current_layer()
        if l is None or l.kind != "ellipse" or l.ellipse is None or self._building:
            return
        setattr(l.ellipse, attr, value)
        self._emit_change()

    def _set_line_attr(self, attr: str, value) -> None:
        l = self._current_layer()
        if l is None or l.kind != "line" or l.line is None or self._building:
            return
        setattr(l.line, attr, value)
        self._emit_change()

    def _set_image_attr(self, attr: str, value) -> None:
        l = self._current_layer()
        if l is None or l.kind != "image" or l.image is None or self._building:
            return
        setattr(l.image, attr, value)
        self._emit_change()

    def _on_add_image(self) -> None:
        if self._building:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Place image as layer",
            "",
            "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.tiff *.tif)",
        )
        if not path:
            return
        l = Layer.new_image(path)
        # Try to compute a default aspect-preserving size at ~40% of image width
        try:
            from PIL import Image as _PIL
            im = _PIL.open(path)
            iw, ih = im.size
            l.image.w = 0.4
            l.image.h = 0.4 * (ih / max(iw, 1))
        except Exception:
            pass
        self._comp.layers.append(l)
        self._refresh_list()
        self.layer_list.setCurrentRow(len(self._comp.layers) - 1)
        self._emit_change()

    def _on_replace_image(self) -> None:
        l = self._current_layer()
        if l is None or l.kind != "image" or l.image is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Replace image",
            "",
            "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.tiff *.tif)",
        )
        if not path:
            return
        l.image.path = path
        self._refresh_list()
        self._populate_for_layer(l)
        self._emit_change()

    # ---- Color pickers ----
    def _pick_color(self, current: list[int] | None) -> list[int] | None:
        initial = QColor(*(current or [255, 255, 255]))
        c = QColorDialog.getColor(initial, self, "Choose color")
        if not c.isValid():
            return current
        return [c.red(), c.green(), c.blue()]

    def _on_text_color_clicked(self) -> None:
        l = self._current_layer()
        if l is None or l.kind != "text" or l.text is None:
            return
        new = self._pick_color(l.text.color)
        if new is not None:
            l.text.color = new
            _set_color_btn(self.text_color_btn, new)
            self._emit_change()

    def _on_rect_fill_clicked(self) -> None:
        l = self._current_layer()
        if l is None or l.kind != "rect" or l.rect is None:
            return
        new = self._pick_color(l.rect.fill_color)
        if new is not None:
            l.rect.fill_color = new
            _set_color_btn(self.rect_fill_btn, new)
            self._emit_change()

    def _on_ellipse_fill_clicked(self) -> None:
        l = self._current_layer()
        if l is None or l.kind != "ellipse" or l.ellipse is None:
            return
        new = self._pick_color(l.ellipse.fill_color)
        if new is not None:
            l.ellipse.fill_color = new
            _set_color_btn(self.ellipse_fill_btn, new)
            self._emit_change()

    def _on_line_color_clicked(self) -> None:
        l = self._current_layer()
        if l is None or l.kind != "line" or l.line is None:
            return
        new = self._pick_color(l.line.color)
        if new is not None:
            l.line.color = new
            _set_color_btn(self.line_color_btn, new)
            self._emit_change()

    # ===== Canvas-driven creation (drag-to-draw) =====
    def add_shape_at(self, kind: str, cx: float, cy: float, w: float, h: float) -> None:
        """Create a rect/ellipse with given normalized center + size."""
        if self._building:
            return
        if kind == "rect":
            l = Layer.new_rect()
            l.rect.x = cx; l.rect.y = cy; l.rect.w = w; l.rect.h = h
        elif kind == "ellipse":
            l = Layer.new_ellipse()
            l.ellipse.x = cx; l.ellipse.y = cy; l.ellipse.w = w; l.ellipse.h = h
        else:
            return
        self._comp.layers.append(l)
        self._refresh_list()
        self.layer_list.setCurrentRow(len(self._comp.layers) - 1)
        self._emit_change()

    def add_line_at(self, x1: float, y1: float, x2: float, y2: float) -> None:
        if self._building:
            return
        l = Layer.new_line()
        l.line.x1 = x1; l.line.y1 = y1; l.line.x2 = x2; l.line.y2 = y2
        self._comp.layers.append(l)
        self._refresh_list()
        self.layer_list.setCurrentRow(len(self._comp.layers) - 1)
        self._emit_change()

    def add_text_at(self, x: float, y: float) -> None:
        if self._building:
            return
        l = Layer.new_text("Caption")
        l.text.x = x; l.text.y = y
        self._comp.layers.append(l)
        self._refresh_list()
        self.layer_list.setCurrentRow(len(self._comp.layers) - 1)
        self._emit_change()

    def select_layer_at(self, x: float, y: float) -> None:
        idx = layer_at_point(self._comp, x, y)
        if idx >= 0:
            self.layer_list.setCurrentRow(idx)
        # else: deselect? Leave selection for now.

    def move_active(self, dx: float, dy: float) -> None:
        l = self._current_layer()
        if l is None or self._building:
            return
        move_layer(l, dx, dy)
        # Refresh sliders that reflect this layer's position
        self._populate_for_layer(l)
        self._emit_change()

    def set_active_rotation(self, degrees: float) -> None:
        l = self._current_layer()
        if l is None or self._building:
            return
        if l.kind == "rect" and l.rect:
            l.rect.rotation = float(degrees)
        elif l.kind == "ellipse" and l.ellipse:
            l.ellipse.rotation = float(degrees)
        elif l.kind == "text" and l.text:
            l.text.rotation = float(degrees)
        elif l.kind == "image" and l.image:
            l.image.rotation = float(degrees)
        else:
            return
        self._populate_for_layer(l)
        self._emit_change()

    def set_active_bbox(self, cx: float, cy: float, w: float, h: float) -> None:
        """Apply a new bounding-box geometry (from on-canvas transform handle drag)."""
        l = self._current_layer()
        if l is None or self._building:
            return
        if l.kind == "rect" and l.rect:
            l.rect.x = max(0.0, min(1.0, cx))
            l.rect.y = max(0.0, min(1.0, cy))
            l.rect.w = max(0.01, min(1.5, w))
            l.rect.h = max(0.01, min(1.5, h))
        elif l.kind == "ellipse" and l.ellipse:
            l.ellipse.x = max(0.0, min(1.0, cx))
            l.ellipse.y = max(0.0, min(1.0, cy))
            l.ellipse.w = max(0.01, min(1.5, w))
            l.ellipse.h = max(0.01, min(1.5, h))
        elif l.kind == "text" and l.text:
            # Scale font_size from new bbox height; text is centered at (cx, cy).
            l.text.x = max(0.0, min(1.0, cx))
            l.text.y = max(0.0, min(1.0, cy))
            l.text.font_size = max(0.005, min(0.5, h / 1.2))
        elif l.kind == "image" and l.image:
            l.image.x = max(0.0, min(1.0, cx))
            l.image.y = max(0.0, min(1.0, cy))
            l.image.w = max(0.01, min(1.5, w))
            l.image.h = max(0.01, min(1.5, h))
        elif l.kind == "line" and l.line:
            # Scale endpoints around the new center, preserving direction.
            ln = l.line
            ox = (ln.x1 + ln.x2) / 2
            oy = (ln.y1 + ln.y2) / 2
            ow = max(abs(ln.x2 - ln.x1), 1e-3)
            oh = max(abs(ln.y2 - ln.y1), 1e-3)
            sx = (w / ow) if ow > 0 else 1.0
            sy = (h / oh) if oh > 0 else 1.0
            ln.x1 = max(0.0, min(1.0, cx + (ln.x1 - ox) * sx))
            ln.y1 = max(0.0, min(1.0, cy + (ln.y1 - oy) * sy))
            ln.x2 = max(0.0, min(1.0, cx + (ln.x2 - ox) * sx))
            ln.y2 = max(0.0, min(1.0, cy + (ln.y2 - oy) * sy))
        self._populate_for_layer(l)
        self._emit_change()
