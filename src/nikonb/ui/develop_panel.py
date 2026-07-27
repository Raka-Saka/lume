from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from PySide6.QtWidgets import QFileDialog as _QFileDialog

from ..develop.edits import HSL_COLORS, Edits
from ..develop.local import GraduatedMask, LocalAdjustment, RadialMask
from ..develop.looks import (
    BUILTIN_LOOKS,
    by_category as looks_by_category,
    lerp_edits as _lerp_edits,
    look_to_local_edits as _look_to_local,
    lookup as lookup_look,
)
from ..develop.presets import (
    delete_preset,
    list_presets,
    load_preset,
    save_preset,
)
from .collapsible import CollapsibleSection
from .tone_curve import ToneCurveWidget


class _ScrubLabel(QLabel):
    """Numeric label you can drag horizontally to scrub the value."""

    def __init__(self, slider: QSlider) -> None:
        super().__init__("0")
        self._slider = slider
        self.setMinimumWidth(40)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setCursor(Qt.SizeHorCursor)
        self._drag_start_x: int | None = None
        self._drag_start_val: int = 0
        self.setToolTip("Drag left/right to scrub · double-click to reset")

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.LeftButton:
            self._drag_start_x = int(e.position().x())
            self._drag_start_val = self._slider.value()
            self.setCursor(Qt.ClosedHandCursor)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._drag_start_x is None:
            return super().mouseMoveEvent(e)
        delta_px = int(e.position().x()) - self._drag_start_x
        span = self._slider.maximum() - self._slider.minimum()
        # 1 pixel = roughly span/300 step. Hold Shift for fine control.
        scale = span / 300.0
        if e.modifiers() & Qt.ShiftModifier:
            scale *= 0.2
        new_val = int(round(self._drag_start_val + delta_px * scale))
        new_val = max(self._slider.minimum(), min(self._slider.maximum(), new_val))
        if new_val != self._slider.value():
            self._slider.setValue(new_val)
        e.accept()

    def mouseReleaseEvent(self, e):  # noqa: N802
        self._drag_start_x = None
        self.setCursor(Qt.SizeHorCursor)
        super().mouseReleaseEvent(e)


class EditSlider(QWidget):
    valueChanged = Signal(float)

    def __init__(
        self,
        label: str,
        vmin: float = -100,
        vmax: float = 100,
        step: float = 1.0,
    ) -> None:
        super().__init__()
        self._scale = 1.0 / step
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.label = QLabel(label)
        self.label.setMinimumWidth(70)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(int(vmin * self._scale), int(vmax * self._scale))
        self.slider.setValue(0)
        self.slider.valueChanged.connect(self._on_slide)
        self.value_label = _ScrubLabel(self.slider)
        layout.addWidget(self.label)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.value_label)

    def _on_slide(self, raw: int) -> None:
        v = raw / self._scale
        self.value_label.setText(f"{v:g}")
        self.valueChanged.emit(v)

    def setValue(self, v: float) -> None:  # noqa: N802
        self.slider.blockSignals(True)
        self.slider.setValue(int(v * self._scale))
        self.value_label.setText(f"{v:g}")
        self.slider.blockSignals(False)

    def reset(self) -> None:
        self.setValue(0)
        self.valueChanged.emit(0.0)

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        self.reset()

    def wheelEvent(self, e):  # noqa: N802
        # Mouse-wheel on the slider row nudges the value (Lightroom convention).
        step = self.slider.singleStep() or 1
        if e.angleDelta().y() > 0:
            self.slider.setValue(self.slider.value() + step)
        else:
            self.slider.setValue(self.slider.value() - step)
        e.accept()


class DevelopPanel(QWidget):
    editsChanged = Signal(object)
    autoWbRequested = Signal()
    autoToneRequested = Signal()
    maskListChanged = Signal()         # masks added / removed / reordered
    maskSelectionChanged = Signal(int) # -1 if no selection
    brushModeChanged = Signal(bool, float)  # active, radius_norm
    brushRadiusChanged = Signal(float)  # radius_norm

    WB_MODES = [
        ("As shot", "as_shot"),
        ("Auto", "auto"),
        ("Daylight", "daylight"),
        ("Cloudy", "cloudy"),
        ("Shade", "shade"),
        ("Tungsten", "tungsten"),
        ("Fluorescent", "fluorescent"),
        ("Flash", "flash"),
        ("Custom (Kelvin)", "custom"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._edits = Edits()
        self._building = False
        self._active_mask: int = -1
        self._look_thumbs: dict[str, object] = {}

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
        self.reset_btn = QPushButton("Reset all")
        self.reset_btn.clicked.connect(self.reset)
        self.auto_wb_btn = QPushButton("Auto WB")
        self.auto_wb_btn.clicked.connect(self.autoWbRequested.emit)
        self.auto_tone_btn = QPushButton("Auto tone")
        self.auto_tone_btn.clicked.connect(self.autoToneRequested.emit)
        top.addWidget(self.reset_btn)
        top.addWidget(self.auto_wb_btn)
        top.addWidget(self.auto_tone_btn)
        layout.addWidget(top_box)

        # Looks (built-in preset library) — placed at the top so it's the first thing you see.
        looks_sec = CollapsibleSection("Looks / Presets", expanded=True)
        looks_sec.add(QLabel(
            "Built-in looks — double-click to apply at the chosen intensity. "
            "Crop, masks and LUT are preserved."
        ))
        # Category filter chips
        cat_row = QHBoxLayout()
        cat_row.addWidget(QLabel("Category:"))
        self.looks_category_combo = QComboBox()
        cats = ["All"] + list(looks_by_category().keys())
        for c in cats:
            self.looks_category_combo.addItem(c)
        self.looks_category_combo.currentIndexChanged.connect(self._refill_looks_list)
        cat_row.addWidget(self.looks_category_combo, 1)
        looks_sec.add_layout(cat_row)
        # Looks list
        self.looks_list = QListWidget()
        self.looks_list.setMaximumHeight(220)
        self.looks_list.setIconSize(QSize(56, 56))
        self.looks_list.itemDoubleClicked.connect(lambda _it: self._apply_selected_look())
        looks_sec.add(self.looks_list)
        # Intensity slider
        self.s_look_intensity = EditSlider("Intensity", 0, 100, 1)
        self.s_look_intensity.setValue(100)
        looks_sec.add(self.s_look_intensity)
        # Apply button
        looks_row = QHBoxLayout()
        apply_btn = QPushButton("Apply look (global)")
        apply_btn.setStyleSheet("background:#5577aa; color:white; padding:6px;")
        apply_btn.clicked.connect(self._apply_selected_look)
        looks_row.addWidget(apply_btn)
        looks_sec.add_layout(looks_row)
        # Apply-to-mask row (Photoshop-style "adjustment layer with mask")
        looks_sec.add(QLabel(
            "Apply as a mask — colour grading / tone curves / HSL / LUT are "
            "global-only and won't transfer, but the slider portion of the look "
            "will affect only the masked region."
        ))
        mask_row = QHBoxLayout()
        for label, kind in [("+ Radial mask", "radial"),
                             ("+ Graduated mask", "graduated"),
                             ("+ Brush mask", "brush")]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda checked=False, k=kind: self._apply_look_as_mask(k))
            mask_row.addWidget(btn)
        looks_sec.add_layout(mask_row)
        layout.addWidget(looks_sec)
        # Populate initial list
        self._refill_looks_list()

        # Masks (local adjustments) — placed prominently
        masks = CollapsibleSection("Masks (local adjustments)", expanded=True)
        masks_row = QHBoxLayout()
        self.btn_add_radial = QPushButton("+ Radial")
        self.btn_add_radial.clicked.connect(lambda: self._add_mask("radial"))
        self.btn_add_grad = QPushButton("+ Graduated")
        self.btn_add_grad.clicked.connect(lambda: self._add_mask("graduated"))
        self.btn_add_brush = QPushButton("+ Brush")
        self.btn_add_brush.clicked.connect(lambda: self._add_mask("brush"))
        self.btn_del_mask = QPushButton("Delete")
        self.btn_del_mask.clicked.connect(self._delete_mask)
        masks_row.addWidget(self.btn_add_radial)
        masks_row.addWidget(self.btn_add_grad)
        masks_row.addWidget(self.btn_add_brush)
        masks_row.addWidget(self.btn_del_mask)
        masks.add_layout(masks_row)
        self.mask_list = QListWidget()
        self.mask_list.setMaximumHeight(100)
        self.mask_list.currentRowChanged.connect(self._on_mask_row_changed)
        masks.add(self.mask_list)

        # Brush controls (visible only when a brush mask is selected)
        self.brush_controls = QWidget()
        bc_layout = QVBoxLayout(self.brush_controls)
        bc_layout.setContentsMargins(0, 0, 0, 0)
        bc_layout.setSpacing(2)
        bc_layout.addWidget(QLabel("<b>Brush</b> — drag to paint · hold Alt to erase"))
        self.brush_size = EditSlider("Size", 0.5, 50, 0.5)
        self.brush_size.setValue(5.0)
        self.brush_size.valueChanged.connect(self._on_brush_size_changed)
        self.brush_hardness = EditSlider("Hardness", 0, 100, 1)
        self.brush_hardness.setValue(50)
        self.brush_hardness.valueChanged.connect(self._on_brush_hardness_changed)
        self.brush_clear_btn = QPushButton("Clear all strokes")
        self.brush_clear_btn.clicked.connect(self._on_clear_brush)
        bc_layout.addWidget(self.brush_size)
        bc_layout.addWidget(self.brush_hardness)
        bc_layout.addWidget(self.brush_clear_btn)
        self.brush_controls.setVisible(False)
        masks.add(self.brush_controls)

        # Per-mask sub-panel
        self.mask_subpanel = QWidget()
        sub_layout = QVBoxLayout(self.mask_subpanel)
        sub_layout.setContentsMargins(0, 4, 0, 0)
        sub_layout.setSpacing(2)
        self.mask_inverted = QCheckBox("Invert mask")
        self.mask_inverted.toggled.connect(self._on_inverted_toggled)
        sub_layout.addWidget(self.mask_inverted)
        self.mask_feather = EditSlider("Feather", 0, 100, 1)
        self.mask_feather.valueChanged.connect(self._on_feather_changed)
        sub_layout.addWidget(self.mask_feather)
        # Local edit sliders
        self.local_sliders: dict[str, EditSlider] = {}
        for label, attr, lo, hi, step in [
            ("Exposure",   "exposure",         -5, 5, 0.05),
            ("Contrast",   "contrast",         -100, 100, 1),
            ("Highlights", "highlights",       -100, 100, 1),
            ("Shadows",    "shadows",          -100, 100, 1),
            ("Whites",     "whites",           -100, 100, 1),
            ("Blacks",     "blacks",           -100, 100, 1),
            ("Temp",       "temp",             -100, 100, 1),
            ("Tint",       "tint",             -100, 100, 1),
            ("Saturation", "saturation",       -100, 100, 1),
            ("Clarity",    "clarity",          -100, 100, 1),
            ("Dehaze",     "dehaze",           -100, 100, 1),
            ("Sharpen",    "sharpen_amount",   0,   150, 1),
            ("NR",         "noise_reduction",  0,   100, 1),
        ]:
            s = EditSlider(label, lo, hi, step)
            s.valueChanged.connect(lambda v, a=attr: self._on_local_slider(a, v))
            sub_layout.addWidget(s)
            self.local_sliders[attr] = s
        masks.add(self.mask_subpanel)
        self.mask_subpanel.setEnabled(False)
        layout.addWidget(masks)

        # White balance
        wb = CollapsibleSection("White balance", expanded=True)
        wb_row = QHBoxLayout()
        wb_row.addWidget(QLabel("Mode:"))
        self.wb_mode_combo = QComboBox()
        for label, _ in self.WB_MODES:
            self.wb_mode_combo.addItem(label)
        self.wb_mode_combo.currentIndexChanged.connect(self._on_wb_mode_changed)
        wb_row.addWidget(self.wb_mode_combo, 1)
        wb.add_layout(wb_row)
        self.s_kelvin = self._make("Kelvin", 1500, 50000, 50, "wb_kelvin")
        wb.add(self.s_kelvin)
        self.s_temp = self._make("Temp", -100, 100, 1, "temp")
        wb.add(self.s_temp)
        self.s_tint = self._make("Tint", -100, 100, 1, "tint")
        wb.add(self.s_tint)
        layout.addWidget(wb)

        # Tone
        tone = CollapsibleSection("Tone", expanded=True)
        self.s_exposure = self._make("Exposure", -5, 5, 0.05, "exposure")
        self.s_contrast = self._make("Contrast", -100, 100, 1, "contrast")
        self.s_highlights = self._make("Highlights", -100, 100, 1, "highlights")
        self.s_shadows = self._make("Shadows", -100, 100, 1, "shadows")
        self.s_whites = self._make("Whites", -100, 100, 1, "whites")
        self.s_blacks = self._make("Blacks", -100, 100, 1, "blacks")
        for s in (self.s_exposure, self.s_contrast, self.s_highlights,
                  self.s_shadows, self.s_whites, self.s_blacks):
            tone.add(s)
        layout.addWidget(tone)

        # Tone curve
        curve_section = CollapsibleSection("Tone curve", expanded=True)
        curve_top = QHBoxLayout()
        curve_top.addStretch(1)
        curve_reset = QPushButton("Reset curve")
        curve_reset.clicked.connect(self._reset_tone_curve)
        curve_top.addWidget(curve_reset)
        curve_section.add_layout(curve_top)
        self.tone_curve = ToneCurveWidget()
        self.tone_curve.pointsChanged.connect(self._on_tone_curve_changed)
        curve_section.add(self.tone_curve)
        curve_section.add(QLabel("Click to add a point · drag to move · right-click to delete · double-click empty area to reset"))
        layout.addWidget(curve_section)

        # Presence
        presence = CollapsibleSection("Presence", expanded=True)
        self.s_texture = self._make("Texture", -100, 100, 1, "texture")
        self.s_clarity = self._make("Clarity", -100, 100, 1, "clarity")
        self.s_dehaze = self._make("Dehaze", -100, 100, 1, "dehaze")
        for s in (self.s_texture, self.s_clarity, self.s_dehaze):
            presence.add(s)
        layout.addWidget(presence)

        # Color
        color = CollapsibleSection("Color", expanded=True)
        self.s_saturation = self._make("Saturation", -100, 100, 1, "saturation")
        self.s_vibrance = self._make("Vibrance", -100, 100, 1, "vibrance")
        for s in (self.s_saturation, self.s_vibrance):
            color.add(s)
        layout.addWidget(color)

        # Color Grading (3-way)
        cg = CollapsibleSection("Color Grading", expanded=False)
        cg.add(QLabel("Tint shadows / midtones / highlights — Lightroom-style."))
        # Shadows band
        cg.add(QLabel("<b>Shadows</b>"))
        self.s_cg_sh_hue = self._make("Hue", 0, 360, 1, "cg_shadow_hue")
        self.s_cg_sh_sat = self._make("Sat", 0, 100, 1, "cg_shadow_sat")
        self.s_cg_sh_lum = self._make("Lum", -100, 100, 1, "cg_shadow_lum")
        for s in (self.s_cg_sh_hue, self.s_cg_sh_sat, self.s_cg_sh_lum):
            cg.add(s)
        # Midtones
        cg.add(QLabel("<b>Midtones</b>"))
        self.s_cg_mid_hue = self._make("Hue", 0, 360, 1, "cg_mid_hue")
        self.s_cg_mid_sat = self._make("Sat", 0, 100, 1, "cg_mid_sat")
        self.s_cg_mid_lum = self._make("Lum", -100, 100, 1, "cg_mid_lum")
        for s in (self.s_cg_mid_hue, self.s_cg_mid_sat, self.s_cg_mid_lum):
            cg.add(s)
        # Highlights
        cg.add(QLabel("<b>Highlights</b>"))
        self.s_cg_hi_hue = self._make("Hue", 0, 360, 1, "cg_hi_hue")
        self.s_cg_hi_sat = self._make("Sat", 0, 100, 1, "cg_hi_sat")
        self.s_cg_hi_lum = self._make("Lum", -100, 100, 1, "cg_hi_lum")
        for s in (self.s_cg_hi_hue, self.s_cg_hi_sat, self.s_cg_hi_lum):
            cg.add(s)
        # Global + Balance + Blending
        cg.add(QLabel("<b>Global</b>"))
        self.s_cg_g_hue = self._make("Hue", 0, 360, 1, "cg_global_hue")
        self.s_cg_g_sat = self._make("Sat", 0, 100, 1, "cg_global_sat")
        cg.add(self.s_cg_g_hue)
        cg.add(self.s_cg_g_sat)
        self.s_cg_balance = self._make("Balance", -100, 100, 1, "cg_balance")
        self.s_cg_blending = self._make("Blending", 0, 100, 1, "cg_blending")
        self.s_cg_blending.setValue(50)
        cg.add(self.s_cg_balance)
        cg.add(self.s_cg_blending)
        layout.addWidget(cg)

        # HSL
        hsl = CollapsibleSection("HSL / Color mixer", expanded=True)
        self.hsl_sliders: dict[str, list[EditSlider]] = {}
        for c in HSL_COLORS:
            sub = QLabel(f"  {c.title()}")
            sub.setStyleSheet("font-weight:600; padding-top:4px;")
            hsl.add(sub)
            row: list[EditSlider] = []
            for j, ch in enumerate(("Hue", "Sat", "Lum")):
                s = EditSlider(ch)
                s.valueChanged.connect(
                    lambda v, color=c, k=j: self._set_hsl(color, k, v)
                )
                hsl.add(s)
                row.append(s)
            self.hsl_sliders[c] = row
        layout.addWidget(hsl)

        # Detail
        detail = CollapsibleSection("Detail", expanded=True)
        self.s_sharp_amount = self._make("Sharpen", 0, 150, 1, "sharpen_amount")
        self.s_sharp_radius = self._make("Sh. radius", 0.3, 3.0, 0.05, "sharpen_radius")
        self.s_sharp_radius.setValue(1.0)
        self.s_nr_lum = self._make("NR Lum", 0, 100, 1, "nr_luminance")
        self.s_nr_color = self._make("NR Color", 0, 100, 1, "nr_color")
        for s in (self.s_sharp_amount, self.s_sharp_radius, self.s_nr_lum, self.s_nr_color):
            detail.add(s)
        layout.addWidget(detail)

        # Effects
        effects = CollapsibleSection("Effects", expanded=True)
        self.s_vig_amount = self._make("Vignette", -100, 100, 1, "vignette_amount")
        self.s_vig_feather = self._make("Vig. feather", 0, 100, 1, "vignette_feather")
        self.s_vig_feather.setValue(50)
        self.s_grain = self._make("Grain", 0, 100, 1, "grain_amount")
        self.s_grain_size = self._make("Grain size", 0, 100, 1, "grain_size")
        self.s_grain_size.setValue(25)
        self.s_halation = self._make("Halation", 0, 100, 1, "halation_amount")
        self.s_halation_radius = self._make("Hal. radius", 0.5, 15, 0.5, "halation_radius")
        self.s_halation_radius.setValue(4)
        for s in (self.s_vig_amount, self.s_vig_feather, self.s_grain, self.s_grain_size,
                  self.s_halation, self.s_halation_radius):
            effects.add(s)
        layout.addWidget(effects)

        # 3D LUT
        lut_sec = CollapsibleSection("3D LUT (.cube)", expanded=False)
        lut_sec.add(QLabel("Load a .cube LUT file. Mix controls how strongly it's applied."))
        self.lut_path_label = QLabel("<i>(none loaded)</i>")
        self.lut_path_label.setWordWrap(True)
        self.lut_path_label.setStyleSheet("color:#888; font-size:11px;")
        lut_sec.add(self.lut_path_label)
        lut_row = QHBoxLayout()
        lut_load_btn = QPushButton("Load .cube…")
        lut_load_btn.clicked.connect(self._on_load_lut)
        lut_clear_btn = QPushButton("Clear")
        lut_clear_btn.clicked.connect(self._on_clear_lut)
        lut_row.addWidget(lut_load_btn)
        lut_row.addWidget(lut_clear_btn)
        lut_sec.add_layout(lut_row)
        self.s_lut_mix = self._make("LUT mix", 0, 100, 1, "lut_mix")
        self.s_lut_mix.setValue(100)
        lut_sec.add(self.s_lut_mix)
        layout.addWidget(lut_sec)

        # Presets
        presets_section = CollapsibleSection("Develop presets", expanded=False)
        self.preset_list = QListWidget()
        self.preset_list.setMaximumHeight(120)
        presets_section.add(self.preset_list)
        preset_buttons = QHBoxLayout()
        self.preset_save_btn = QPushButton("Save current…")
        self.preset_save_btn.clicked.connect(self._on_preset_save)
        self.preset_apply_btn = QPushButton("Apply")
        self.preset_apply_btn.clicked.connect(self._on_preset_apply)
        self.preset_delete_btn = QPushButton("Delete")
        self.preset_delete_btn.clicked.connect(self._on_preset_delete)
        preset_buttons.addWidget(self.preset_save_btn)
        preset_buttons.addWidget(self.preset_apply_btn)
        preset_buttons.addWidget(self.preset_delete_btn)
        presets_section.add_layout(preset_buttons)
        layout.addWidget(presets_section)
        self.refresh_presets()

        layout.addStretch(1)

    def _make(self, label: str, vmin: float, vmax: float, step: float, attr: str) -> EditSlider:
        s = EditSlider(label, vmin, vmax, step)
        s.valueChanged.connect(lambda v, a=attr: self._set_attr(a, v))
        return s

    def _set_attr(self, attr: str, value: float) -> None:
        if self._building:
            return
        setattr(self._edits, attr, float(value))
        self.editsChanged.emit(self._edits)

    def _set_hsl(self, color: str, channel: int, value: float) -> None:
        if self._building:
            return
        self._edits.hsl[color][channel] = float(value)
        self.editsChanged.emit(self._edits)

    def _on_wb_mode_changed(self, idx: int) -> None:
        if self._building:
            return
        mode = self.WB_MODES[idx][1]
        self._edits.wb_mode = mode
        self.editsChanged.emit(self._edits)

    def _on_tone_curve_changed(self, points: list) -> None:
        if self._building:
            return
        self._edits.tone_curve = [list(p) for p in points]
        self.editsChanged.emit(self._edits)

    # ===== Mask management =====
    def _refresh_mask_list(self) -> None:
        cur = self.mask_list.currentRow()
        self.mask_list.blockSignals(True)
        self.mask_list.clear()
        for i, la in enumerate(self._edits.local):
            kind = la.kind.title()
            self.mask_list.addItem(QListWidgetItem(f"{kind} {i + 1}"))
        self.mask_list.blockSignals(False)
        # Restore selection
        if 0 <= cur < len(self._edits.local):
            self.mask_list.setCurrentRow(cur)
        elif self._edits.local:
            self.mask_list.setCurrentRow(0)

    def _add_mask(self, kind: str) -> None:
        if self._building:
            return
        if kind == "radial":
            la = LocalAdjustment.new_radial()
        elif kind == "graduated":
            la = LocalAdjustment.new_graduated()
        elif kind == "brush":
            la = LocalAdjustment.new_brush()
        else:
            return
        self._edits.local.append(la)
        new_idx = len(self._edits.local) - 1
        self._refresh_mask_list()
        self.mask_list.setCurrentRow(new_idx)
        self.maskListChanged.emit()
        self.editsChanged.emit(self._edits)

    def _delete_mask(self) -> None:
        if self._building:
            return
        i = self.mask_list.currentRow()
        if not (0 <= i < len(self._edits.local)):
            return
        del self._edits.local[i]
        self._active_mask = -1
        self._refresh_mask_list()
        self._populate_subpanel(None)
        self.maskListChanged.emit()
        self.editsChanged.emit(self._edits)

    def _on_mask_row_changed(self, row: int) -> None:
        if self._building:
            return
        if 0 <= row < len(self._edits.local):
            self._active_mask = row
            self._populate_subpanel(self._edits.local[row])
        else:
            self._active_mask = -1
            self._populate_subpanel(None)
        self.maskSelectionChanged.emit(self._active_mask)

    def _populate_subpanel(self, la: LocalAdjustment | None) -> None:
        self._building = True
        if la is None:
            self.mask_subpanel.setEnabled(False)
            self.mask_inverted.setChecked(False)
            self.mask_feather.setValue(50)
            self.brush_controls.setVisible(False)
            self.brushModeChanged.emit(False, 0.05)
            for s in self.local_sliders.values():
                s.setValue(0)
        else:
            self.mask_subpanel.setEnabled(True)
            if la.kind == "radial" and la.radial is not None:
                self.mask_inverted.setChecked(la.radial.inverted)
                self.mask_feather.setValue(la.radial.feather)
                self.mask_feather.setVisible(True)
                self.brush_controls.setVisible(False)
                self.brushModeChanged.emit(False, 0.05)
            elif la.kind == "graduated" and la.graduated is not None:
                self.mask_inverted.setChecked(la.graduated.inverted)
                self.mask_feather.setVisible(False)
                self.brush_controls.setVisible(False)
                self.brushModeChanged.emit(False, 0.05)
            elif la.kind == "brush" and la.brush is not None:
                self.mask_inverted.setChecked(la.brush.inverted)
                self.mask_feather.setVisible(False)
                self.brush_controls.setVisible(True)
                self.brushModeChanged.emit(True, self.brush_size.slider.value() / self.brush_size._scale / 100.0)
            for attr, slider in self.local_sliders.items():
                slider.setValue(getattr(la.edits, attr))
        self._building = False

    def _on_brush_size_changed(self, value: float) -> None:
        if self._building:
            return
        # value is brush size as % of image width (0.5 to 50). Convert to fraction.
        self.brushRadiusChanged.emit(value / 100.0)

    def _on_brush_hardness_changed(self, _value: float) -> None:
        # Hardness applies to the NEXT stroke. Existing strokes unchanged.
        pass

    def _on_clear_brush(self) -> None:
        la = self._current_mask()
        if la is None or la.kind != "brush" or la.brush is None:
            return
        la.brush.strokes = []
        self.editsChanged.emit(self._edits)

    def add_brush_stroke(self, points: list[list[float]], erase: bool) -> None:
        """Called by main_window when the viewer reports a completed brush stroke."""
        la = self._current_mask()
        if la is None or la.kind != "brush" or la.brush is None:
            return
        from ..develop.local import BrushStroke
        stroke = BrushStroke(
            points=points,
            radius=self.brush_size.slider.value() / self.brush_size._scale / 100.0,
            hardness=self.brush_hardness.slider.value() / self.brush_hardness._scale,
            erase=erase,
        )
        la.brush.strokes.append(stroke)
        self.editsChanged.emit(self._edits)

    def active_mask_index(self) -> int:
        return self._active_mask

    def set_active_mask(self, idx: int) -> None:
        if 0 <= idx < len(self._edits.local):
            self.mask_list.setCurrentRow(idx)

    def _current_mask(self) -> LocalAdjustment | None:
        i = self._active_mask
        if 0 <= i < len(self._edits.local):
            return self._edits.local[i]
        return None

    def _on_inverted_toggled(self, on: bool) -> None:
        if self._building:
            return
        la = self._current_mask()
        if la is None:
            return
        if la.kind == "radial" and la.radial is not None:
            la.radial.inverted = on
        elif la.kind == "graduated" and la.graduated is not None:
            la.graduated.inverted = on
        self.editsChanged.emit(self._edits)

    def _on_feather_changed(self, value: float) -> None:
        if self._building:
            return
        la = self._current_mask()
        if la is None or la.kind != "radial" or la.radial is None:
            return
        la.radial.feather = float(value)
        self.editsChanged.emit(self._edits)

    def _on_local_slider(self, attr: str, value: float) -> None:
        if self._building:
            return
        la = self._current_mask()
        if la is None:
            return
        setattr(la.edits, attr, float(value))
        self.editsChanged.emit(self._edits)

    def update_radial_geometry(
        self, idx: int, cx: float, cy: float, rx: float, ry: float, angle: float, feather: float
    ) -> None:
        if not (0 <= idx < len(self._edits.local)):
            return
        la = self._edits.local[idx]
        if la.kind != "radial" or la.radial is None:
            return
        la.radial.cx = cx
        la.radial.cy = cy
        la.radial.rx = rx
        la.radial.ry = ry
        la.radial.angle = angle
        la.radial.feather = feather
        if idx == self._active_mask:
            self._building = True
            self.mask_feather.setValue(feather)
            self._building = False
        self.editsChanged.emit(self._edits)

    def update_graduated_geometry(
        self, idx: int, x1: float, y1: float, x2: float, y2: float
    ) -> None:
        if not (0 <= idx < len(self._edits.local)):
            return
        la = self._edits.local[idx]
        if la.kind != "graduated" or la.graduated is None:
            return
        la.graduated.x1 = x1
        la.graduated.y1 = y1
        la.graduated.x2 = x2
        la.graduated.y2 = y2
        self.editsChanged.emit(self._edits)

    def _reset_tone_curve(self) -> None:
        if self._building:
            return
        self.tone_curve.reset()

    def edits(self) -> Edits:
        return self._edits

    def set_edits(self, edits: Edits, *, emit: bool = False) -> None:
        self._building = True
        self._edits = edits.copy()
        pairs = [
            ("exposure", self.s_exposure),
            ("contrast", self.s_contrast),
            ("highlights", self.s_highlights),
            ("shadows", self.s_shadows),
            ("whites", self.s_whites),
            ("blacks", self.s_blacks),
            ("temp", self.s_temp),
            ("tint", self.s_tint),
            ("wb_kelvin", self.s_kelvin),
            ("texture", self.s_texture),
            ("clarity", self.s_clarity),
            ("dehaze", self.s_dehaze),
            ("saturation", self.s_saturation),
            ("vibrance", self.s_vibrance),
            ("sharpen_amount", self.s_sharp_amount),
            ("sharpen_radius", self.s_sharp_radius),
            ("nr_luminance", self.s_nr_lum),
            ("nr_color", self.s_nr_color),
            ("vignette_amount", self.s_vig_amount),
            ("vignette_feather", self.s_vig_feather),
            ("grain_amount", self.s_grain),
            ("grain_size", self.s_grain_size),
            ("halation_amount", self.s_halation),
            ("halation_radius", self.s_halation_radius),
            ("cg_shadow_hue", self.s_cg_sh_hue),
            ("cg_shadow_sat", self.s_cg_sh_sat),
            ("cg_shadow_lum", self.s_cg_sh_lum),
            ("cg_mid_hue", self.s_cg_mid_hue),
            ("cg_mid_sat", self.s_cg_mid_sat),
            ("cg_mid_lum", self.s_cg_mid_lum),
            ("cg_hi_hue", self.s_cg_hi_hue),
            ("cg_hi_sat", self.s_cg_hi_sat),
            ("cg_hi_lum", self.s_cg_hi_lum),
            ("cg_global_hue", self.s_cg_g_hue),
            ("cg_global_sat", self.s_cg_g_sat),
            ("cg_balance", self.s_cg_balance),
            ("cg_blending", self.s_cg_blending),
            ("lut_mix", self.s_lut_mix),
        ]
        for attr, sl in pairs:
            sl.setValue(getattr(self._edits, attr))
        for i, (_, mode) in enumerate(self.WB_MODES):
            if mode == self._edits.wb_mode:
                self.wb_mode_combo.setCurrentIndex(i)
                break
        for color, row in self.hsl_sliders.items():
            vals = self._edits.hsl.get(color, [0.0, 0.0, 0.0])
            for j, sl in enumerate(row):
                sl.setValue(vals[j])
        self.tone_curve.set_points(self._edits.tone_curve)
        # LUT path label
        if hasattr(self, "lut_path_label"):
            from pathlib import Path as _Path
            if self._edits.lut_path:
                self.lut_path_label.setText(_Path(self._edits.lut_path).name)
            else:
                self.lut_path_label.setText("<i>(none loaded)</i>")
        self._building = False
        # Repopulate masks list
        self._refresh_mask_list()
        if self._edits.local:
            self.mask_list.setCurrentRow(0)
        else:
            self._active_mask = -1
            self._populate_subpanel(None)
        self.maskListChanged.emit()
        if emit:
            self.editsChanged.emit(self._edits)

    def reset(self) -> None:
        self.set_edits(Edits(), emit=True)

    # presets
    def refresh_presets(self) -> None:
        self.preset_list.clear()
        for name in list_presets():
            self.preset_list.addItem(name)

    def _selected_preset_name(self) -> str | None:
        item = self.preset_list.currentItem()
        return item.text() if item else None

    def _on_preset_save(self) -> None:
        name, ok = QInputDialog.getText(self, "Save preset", "Preset name:")
        if not ok or not name.strip():
            return
        save_preset(name.strip(), self._edits)
        self.refresh_presets()

    def _on_preset_apply(self) -> None:
        name = self._selected_preset_name()
        if not name:
            return
        e = load_preset(name)
        if e is None:
            QMessageBox.warning(self, "Apply preset", f"Could not load preset {name!r}")
            return
        self.set_edits(e, emit=True)

    # ===== Built-in looks =====
    def _refill_looks_list(self) -> None:
        cur_name = None
        item = self.looks_list.currentItem()
        if item is not None:
            cur_name = item.data(Qt.UserRole)
        self.looks_list.blockSignals(True)
        self.looks_list.clear()
        chosen = self.looks_category_combo.currentText() if hasattr(self, "looks_category_combo") else "All"
        for look in BUILTIN_LOOKS:
            if chosen != "All" and look.category != chosen:
                continue
            it = QListWidgetItem(look.name)
            it.setData(Qt.UserRole, look.name)
            it.setToolTip(f"<b>{look.name}</b> · {look.category}<br><br>{look.description}")
            cached = self._look_thumbs.get(look.name) if hasattr(self, "_look_thumbs") else None
            if cached is not None:
                it.setIcon(cached)
            self.looks_list.addItem(it)
        self.looks_list.blockSignals(False)
        if cur_name is not None:
            for i in range(self.looks_list.count()):
                if self.looks_list.item(i).data(Qt.UserRole) == cur_name:
                    self.looks_list.setCurrentRow(i)
                    break
        if self.looks_list.currentRow() < 0 and self.looks_list.count() > 0:
            self.looks_list.setCurrentRow(0)

    def _apply_look_as_mask(self, kind: str) -> None:
        """Create a new local-adjustment mask whose edits come from the selected look."""
        item = self.looks_list.currentItem()
        if item is None:
            return
        name = item.data(Qt.UserRole) or item.text()
        look = lookup_look(name)
        if look is None:
            return
        intensity = self.s_look_intensity.slider.value() / 100.0
        local_edits = _look_to_local(look, intensity)
        if kind == "radial":
            la = LocalAdjustment.new_radial(f"{name} (radial)")
        elif kind == "graduated":
            la = LocalAdjustment.new_graduated(f"{name} (graduated)")
        elif kind == "brush":
            la = LocalAdjustment.new_brush(f"{name} (brush)")
        else:
            return
        la.edits = local_edits
        self._edits.local.append(la)
        new_idx = len(self._edits.local) - 1
        self._refresh_mask_list()
        self.mask_list.setCurrentRow(new_idx)
        self.maskListChanged.emit()
        self.editsChanged.emit(self._edits)

    def _apply_selected_look(self) -> None:
        item = self.looks_list.currentItem()
        if item is None:
            return
        name = item.data(Qt.UserRole) or item.text()
        look = lookup_look(name)
        if look is None:
            return
        # Preserve crop / rotate / local adjustments / LUT / orientation —
        # none of these are part of "a look".
        look.crop = self._edits.crop
        look.rotate = self._edits.rotate
        look.local = self._edits.local
        look.lut_path = self._edits.lut_path
        look.lut_mix = self._edits.lut_mix
        look.orientation_quarters = self._edits.orientation_quarters
        intensity = self.s_look_intensity.slider.value() / 100.0
        if intensity >= 0.999:
            self.set_edits(look, emit=True)
        else:
            self.set_edits(_lerp_edits(self._edits, look, intensity), emit=True)

    def set_look_thumbnail_source(self, linear_rgb) -> None:
        """Re-render every look's preview thumbnail using the given linear-RGB image.

        Called by main_window when a new photo is selected (linear preview is available).
        """
        from PIL import Image as _Img
        from PySide6.QtGui import QImage as _QImage, QIcon as _QIcon, QPixmap as _QPixmap
        from ..develop.render import apply_edits as _apply_edits
        import numpy as _np
        if linear_rgb is None or linear_rgb.size == 0:
            self._look_thumbs = {}
            self._refill_looks_list()
            return
        # Downscale to thumbnail size (~96px)
        h, w = linear_rgb.shape[:2]
        target = 96
        scale = target / max(w, h)
        nw = max(int(w * scale), 1)
        nh = max(int(h * scale), 1)
        # Per-channel resize using PIL float mode
        thumb_lin = _np.empty((nh, nw, 3), dtype=_np.float32)
        for c in range(3):
            ch = _Img.fromarray(linear_rgb[..., c], mode="F").resize((nw, nh), _Img.LANCZOS)
            thumb_lin[..., c] = _np.asarray(ch)
        self._look_thumbs = {}
        for look in BUILTIN_LOOKS:
            try:
                edits = look.factory()
                img = _apply_edits(thumb_lin, edits)
                contig = _np.ascontiguousarray(img)
                qimg = _QImage(bytes(contig.data), nw, nh, 3 * nw, _QImage.Format_RGB888).copy()
                self._look_thumbs[look.name] = _QIcon(_QPixmap.fromImage(qimg))
            except Exception:
                continue
        self._refill_looks_list()

    # ===== 3D LUT =====
    def _on_load_lut(self) -> None:
        path, _ = _QFileDialog.getOpenFileName(
            self, "Load a 3D LUT (.cube)",
            "",
            ".cube LUT files (*.cube);;All files (*)",
        )
        if not path:
            return
        # Verify it loads
        from ..develop.lut3d import load_cube as _load_cube
        result = _load_cube(path)
        if result is None:
            from PySide6.QtWidgets import QMessageBox as _MB
            _MB.warning(self, "LUT load failed",
                        "Could not parse the .cube file — check the format.")
            return
        self._edits.lut_path = path
        if hasattr(self, "lut_path_label"):
            from pathlib import Path as _Path
            self.lut_path_label.setText(_Path(path).name)
        self._emit_change()

    def _on_clear_lut(self) -> None:
        self._edits.lut_path = ""
        if hasattr(self, "lut_path_label"):
            self.lut_path_label.setText("<i>(none loaded)</i>")
        self._emit_change()

    def _emit_change(self) -> None:
        """Public-ish: emit editsChanged from external triggers."""
        if not self._building:
            self.editsChanged.emit(self._edits)

    def _on_preset_delete(self) -> None:
        name = self._selected_preset_name()
        if not name:
            return
        if QMessageBox.question(self, "Delete preset", f"Delete preset {name!r}?") == QMessageBox.Yes:
            delete_preset(name)
            self.refresh_presets()
