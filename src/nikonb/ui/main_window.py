from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QSize, QModelIndex, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QKeySequence,
    QPalette,
    QColor,
    QPixmap,
    QShortcut,
    QStandardItem,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QStyleFactory,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .. import config as app_config
from ..catalog import db_path, open_catalog, previews_dir
from ..compose.layers import Composition
from ..compose.render import composite
from ..develop import auto, xmp
from ..develop.edits import Edits
from ..ingest import ingest_folder
from .compare_view import CompareView
from .compose_panel import ComposePanel
from .compose_viewer import ComposeViewer
from .develop_panel import DevelopPanel
from .export_dialog import ExportDialog
from .filmstrip import Filmstrip
from .histogram import HistogramWidget
from .render_worker import RenderWorker
from .toolbox import Toolbox
from .viewer import ZoomableViewer

THUMB_SIZE = 200

SORT_OPTIONS = [
    ("Date (newest)", "date"),
    ("Filename", "filename"),
    ("Rating (high → low)", "rating"),
    ("Orientation (landscape first)", "orientation_l"),
    ("Orientation (portrait first)", "orientation_p"),
]

ASPECT_OPTIONS = [
    ("Free", None),
    ("1:1", 1.0),
    ("4:5 (portrait)", 4 / 5),
    ("5:4 (landscape)", 5 / 4),
    ("3:2", 3 / 2),
    ("2:3", 2 / 3),
    ("16:9", 16 / 9),
    ("9:16", 9 / 16),
]

OVERLAY_OPTIONS = [
    ("Rule of thirds", "thirds"),
    ("Diagonals", "diagonals"),
    ("Golden ratio", "golden"),
    ("None", "none"),
]


def apply_dark_palette(app: QApplication) -> None:
    app.setStyle(QStyleFactory.create("Fusion"))
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(38, 38, 40))
    pal.setColor(QPalette.WindowText, QColor(220, 220, 220))
    pal.setColor(QPalette.Base, QColor(28, 28, 30))
    pal.setColor(QPalette.AlternateBase, QColor(45, 45, 47))
    pal.setColor(QPalette.ToolTipBase, QColor(220, 220, 220))
    pal.setColor(QPalette.ToolTipText, QColor(20, 20, 20))
    pal.setColor(QPalette.Text, QColor(220, 220, 220))
    pal.setColor(QPalette.Button, QColor(54, 54, 56))
    pal.setColor(QPalette.ButtonText, QColor(220, 220, 220))
    pal.setColor(QPalette.BrightText, QColor(255, 80, 80))
    pal.setColor(QPalette.Highlight, QColor(70, 130, 200))
    pal.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(120, 120, 120))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(120, 120, 120))
    app.setPalette(pal)
    app.setStyleSheet(
        "QToolTip { color: #1c1c1e; background-color: #d8d8d8; border: 1px solid #444; }"
        "QSplitter::handle { background:#222; }"
        "QStatusBar { background:#1c1c1e; }"
        "QToolBar { background:#1c1c1e; border:0; spacing:4px; padding:4px; }"
        "QPushButton { padding:4px 10px; }"
        "QListView { background:#1c1c1e; }"
    )


def format_meta_html(asset: dict) -> str:
    ap = asset.get("aperture")
    fl = asset.get("focal_length")
    ap_s = f"f/{ap:.1f}" if ap is not None else "f/?"
    fl_s = f"{fl:.0f}mm" if fl is not None else "?mm"
    iso = asset.get("iso") or "?"
    sh = asset.get("shutter") or "?"
    bits = [
        f"<b>{asset['filename']}</b>",
        asset.get("datetime_original") or "",
        f"{asset.get('camera_model') or '?'} &middot; {asset.get('lens_model') or '?'}",
        f"ISO {iso} &middot; {sh} &middot; {ap_s} &middot; {fl_s}",
        f"{asset.get('width') or '?'} × {asset.get('height') or '?'}",
        f"Rating: {'★' * (asset.get('rating') or 0) or '(none)'}",
        f"Pick: {asset.get('pick_flag') or '(none)'}",
        f"Color: {asset.get('color_label') or '(none)'}",
    ]
    return "<br>".join(bits)


class InfoPanel(QWidget):
    captionsChanged = Signal(str, str, str, str)

    def __init__(self) -> None:
        super().__init__()
        self._building = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        self.meta = QLabel()
        self.meta.setWordWrap(True)
        self.meta.setTextFormat(Qt.RichText)
        layout.addWidget(self.meta)

        layout.addWidget(self._h("Tags / Categories"))
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("portrait, golden-hour, mountains  (comma-separated)")
        self.tags.textChanged.connect(self._on_change)
        layout.addWidget(self.tags)

        layout.addWidget(self._h("Caption"))
        self.caption = QPlainTextEdit()
        self.caption.setMaximumHeight(80)
        self.caption.textChanged.connect(self._on_change)
        layout.addWidget(self.caption)

        layout.addWidget(self._h("Alt text"))
        self.alt = QPlainTextEdit()
        self.alt.setMaximumHeight(80)
        self.alt.textChanged.connect(self._on_change)
        layout.addWidget(self.alt)

        layout.addWidget(self._h("Hashtags"))
        self.hashtags = QLineEdit()
        self.hashtags.setPlaceholderText("#nature #goldenhour …")
        self.hashtags.textChanged.connect(self._on_change)
        layout.addWidget(self.hashtags)

        layout.addStretch(1)

    @staticmethod
    def _h(text: str) -> QLabel:
        l = QLabel(f"<b>{text}</b>")
        l.setStyleSheet("padding-top:6px;")
        return l

    def _on_change(self) -> None:
        if self._building:
            return
        self.captionsChanged.emit(
            self.caption.toPlainText(),
            self.alt.toPlainText(),
            self.hashtags.text(),
            self.tags.text(),
        )

    def set_asset(self, asset: dict) -> None:
        self._building = True
        self.meta.setText(format_meta_html(asset))
        self.tags.setText(asset.get("tags") or "")
        self.caption.setPlainText(asset.get("caption") or "")
        self.alt.setPlainText(asset.get("alt_text") or "")
        self.hashtags.setText(asset.get("hashtags") or "")
        self._building = False

    def refresh_meta(self, asset: dict) -> None:
        self.meta.setText(format_meta_html(asset))


class CropToolbar(QWidget):
    aspectChanged = Signal(object)
    overlayChanged = Signal(str)
    resetRequested = Signal()
    doneRequested = Signal()
    cancelRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setVisible(False)
        self.setStyleSheet("background:#252527;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.addWidget(QLabel("Crop"))
        layout.addSpacing(10)
        layout.addWidget(QLabel("Aspect:"))
        self.aspect_combo = QComboBox()
        for label, _ in ASPECT_OPTIONS:
            self.aspect_combo.addItem(label)
        self.aspect_combo.currentIndexChanged.connect(
            lambda i: self.aspectChanged.emit(ASPECT_OPTIONS[i][1])
        )
        layout.addWidget(self.aspect_combo)
        layout.addSpacing(10)
        layout.addWidget(QLabel("Overlay:"))
        self.overlay_combo = QComboBox()
        for label, _ in OVERLAY_OPTIONS:
            self.overlay_combo.addItem(label)
        self.overlay_combo.currentIndexChanged.connect(
            lambda i: self.overlayChanged.emit(OVERLAY_OPTIONS[i][1])
        )
        layout.addWidget(self.overlay_combo)
        layout.addStretch(1)
        reset = QPushButton("Reset")
        reset.clicked.connect(self.resetRequested.emit)
        layout.addWidget(reset)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.cancelRequested.emit)
        layout.addWidget(cancel)
        done = QPushButton("Done (Enter)")
        done.clicked.connect(self.doneRequested.emit)
        layout.addWidget(done)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Lume")
        self.resize(1700, 1050)

        self.catalog_root: Path | None = None
        self.assets: list[dict] = []
        self._copied_edits: Edits | None = None
        self._before_after_active = False
        self._crop_mode = False
        self._pending_crop_spawn = False
        self._current_module = "library"
        self._clipping_overlay = False
        self._last_render_img = None
        self._history: list[str] = []
        self._history_idx: int = -1
        self._history_hash: str | None = None
        self.config = app_config.load()

        # ===== shared model for grid + filmstrip =====
        self.model = QStandardItemModel(self)

        # ===== widgets =====
        self.grid = QListView()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setIconSize(QSize(THUMB_SIZE, THUMB_SIZE))
        self.grid.setGridSize(QSize(THUMB_SIZE + 24, THUMB_SIZE + 56))
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setSpacing(8)
        self.grid.setUniformItemSizes(True)
        self.grid.setMovement(QListView.Static)
        self.grid.setSelectionMode(QListView.ExtendedSelection)
        self.grid.setModel(self.model)

        self.filmstrip = Filmstrip()
        self.filmstrip.setModel(self.model)
        # Share the SAME selection model so navigation is in sync.
        self.filmstrip.setSelectionModel(self.grid.selectionModel())
        self.grid.selectionModel().currentChanged.connect(self.on_select)

        # Mouse wiring on both photo views
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(
            lambda pos: self._show_photo_context_menu(self.grid, pos)
        )
        self.grid.doubleClicked.connect(self._on_photo_double_clicked)
        self.filmstrip.setContextMenuPolicy(Qt.CustomContextMenu)
        self.filmstrip.customContextMenuRequested.connect(
            lambda pos: self._show_photo_context_menu(self.filmstrip, pos)
        )
        self.filmstrip.doubleClicked.connect(self._on_photo_double_clicked)

        self.viewer = ZoomableViewer()
        self.viewer.zoomChanged.connect(self._on_zoom_changed)
        self.viewer.setContextMenuPolicy(Qt.CustomContextMenu)
        self.viewer.customContextMenuRequested.connect(self._show_viewer_context_menu)

        self.histogram = HistogramWidget()
        self.info_panel = InfoPanel()
        self.develop_panel = DevelopPanel()
        self.develop_panel.editsChanged.connect(self._on_edits_changed)
        self.develop_panel.autoWbRequested.connect(self.run_auto_wb)
        self.develop_panel.autoToneRequested.connect(self.run_auto_tone)
        self.develop_panel.maskListChanged.connect(self._rebuild_mask_overlays)
        self.develop_panel.brushModeChanged.connect(self._on_brush_mode_changed)
        self.develop_panel.brushRadiusChanged.connect(self._on_brush_radius_changed)
        self.viewer.brushStrokeCompleted.connect(self._on_brush_stroke_completed)
        self.info_panel.captionsChanged.connect(self._on_meta_changed)
        self._need_mask_rebuild_after_render = False

        self.crop_toolbar = CropToolbar()
        self.crop_toolbar.aspectChanged.connect(self._on_crop_aspect_changed)
        self.crop_toolbar.overlayChanged.connect(self._on_crop_overlay_changed)
        self.crop_toolbar.resetRequested.connect(self._on_crop_reset)
        self.crop_toolbar.doneRequested.connect(self._on_crop_done)
        self.crop_toolbar.cancelRequested.connect(self._on_crop_cancel)

        # ===== toolbar =====
        tb = QToolBar()
        tb.setMovable(False)
        self.addToolBar(tb)

        # Module switcher (left of toolbar)
        self.module_lib_btn = QPushButton("Library")
        self.module_lib_btn.setToolTip("Library — grid + filmstrip + metadata  [G]")
        self.module_dev_btn = QPushButton("Develop")
        self.module_dev_btn.setToolTip("Develop — sliders + preview + filmstrip  [D]")
        self.module_cmp_btn = QPushButton("Compare")
        self.module_cmp_btn.setToolTip("Compare two photos side-by-side (select two first)")
        self.module_compose_btn = QPushButton("Compose")
        self.module_compose_btn.setToolTip("Compose — text & shape layers over the photo  [N]")
        for btn in (self.module_lib_btn, self.module_dev_btn,
                    self.module_cmp_btn, self.module_compose_btn):
            btn.setCheckable(True)
            btn.setMinimumWidth(80)
        self.module_lib_btn.setChecked(True)
        bg = QButtonGroup(self)
        bg.addButton(self.module_lib_btn)
        bg.addButton(self.module_dev_btn)
        bg.addButton(self.module_cmp_btn)
        bg.addButton(self.module_compose_btn)
        bg.setExclusive(True)
        self.module_lib_btn.clicked.connect(lambda: self.set_module("library"))
        self.module_dev_btn.clicked.connect(lambda: self.set_module("develop"))
        self.module_cmp_btn.clicked.connect(self.enter_compare)
        self.module_compose_btn.clicked.connect(lambda: self.set_module("compose"))
        tb.addWidget(self.module_lib_btn)
        tb.addWidget(self.module_dev_btn)
        tb.addWidget(self.module_cmp_btn)
        tb.addWidget(self.module_compose_btn)
        tb.addSeparator()

        a = QAction("Open Catalog…", self, triggered=self.choose_catalog)
        a.setToolTip("Open an existing catalog folder (one with a .nikonb/ inside)")
        tb.addAction(a)
        a = QAction("Ingest Folder…", self, triggered=self.choose_ingest)
        a.setToolTip("Scan a folder for RAWs and build / refresh its catalog")
        tb.addAction(a)
        tb.addSeparator()
        a = QAction("Export Selected…", self, triggered=self.export_selected)
        a.setToolTip("Render & export the currently-selected photo(s) with social-media presets")
        tb.addAction(a)
        a = QAction("Export Visible…", self, triggered=self.export_all_visible)
        a.setToolTip("Export every photo currently shown by the filter")
        tb.addAction(a)
        tb.addSeparator()
        a = QAction("Copy Settings", self, triggered=self.copy_edits)
        a.setToolTip("Copy this photo's develop settings (Ctrl+Shift+C)")
        tb.addAction(a)
        a = QAction("Paste Settings", self, triggered=self.paste_edits)
        a.setToolTip("Apply the previously-copied settings to this photo (Ctrl+Shift+V)")
        tb.addAction(a)
        a = QAction("Sync Selection", self, triggered=self.sync_to_selection)
        a.setToolTip("Apply this photo's develop settings to every other photo in the selection (Ctrl+Alt+S)")
        tb.addAction(a)
        tb.addSeparator()
        a = QAction("Undo", self, triggered=self.undo_edit)
        a.setToolTip("Undo last edit (Ctrl+Z)")
        tb.addAction(a)
        a = QAction("Redo", self, triggered=self.redo_edit)
        a.setToolTip("Redo (Ctrl+Y / Ctrl+Shift+Z)")
        tb.addAction(a)
        self.clip_action = QAction("Clipping", self, triggered=self.toggle_clipping_overlay)
        self.clip_action.setCheckable(True)
        self.clip_action.setToolTip("Highlight blown highlights (red) and crushed shadows (blue)  [J]")
        tb.addAction(self.clip_action)
        a = QAction("Help", self, triggered=self.show_shortcuts)
        a.setToolTip("Keyboard shortcuts (? or F1)")
        tb.addAction(a)
        tb.addSeparator()
        a = QAction("Rotate ↻", self, triggered=lambda: self.rotate_quarter(1))
        a.setToolTip("Rotate this photo 90° clockwise — sticks across Library / Develop / Compose")
        tb.addAction(a)
        a = QAction("Rotate ↺", self, triggered=lambda: self.rotate_quarter(-1))
        a.setToolTip("Rotate this photo 90° counter-clockwise")
        tb.addAction(a)
        tb.addSeparator()
        tb.addWidget(QLabel(" Filter: "))
        self.filter = QComboBox()
        self.filter.addItems(["All", "Picks only", "Hide rejects", "4+ stars"])
        self.filter.currentIndexChanged.connect(self.refresh)
        tb.addWidget(self.filter)
        tb.addWidget(QLabel(" Sort: "))
        self.sort_combo = QComboBox()
        for label, _ in SORT_OPTIONS:
            self.sort_combo.addItem(label)
        # Restore sort from config
        for i, (_, key) in enumerate(SORT_OPTIONS):
            if key == self.config.sort_mode:
                self.sort_combo.setCurrentIndex(i)
                break
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        tb.addWidget(self.sort_combo)
        tb.addWidget(QLabel(" Tag: "))
        self.tag_filter = QLineEdit()
        self.tag_filter.setMaximumWidth(180)
        self.tag_filter.setPlaceholderText("any tag…")
        self.tag_filter.textChanged.connect(self._on_tag_filter_changed)
        tb.addWidget(self.tag_filter)

        # ===== Library page =====
        library_split = QSplitter()
        library_split.addWidget(self.grid)
        library_split.addWidget(self.info_panel)
        library_split.setStretchFactor(0, 4)
        library_split.setStretchFactor(1, 1)
        library_split.setSizes([1200, 400])
        library_page = QWidget()
        lp_layout = QVBoxLayout(library_page)
        lp_layout.setContentsMargins(0, 0, 0, 0)
        lp_layout.addWidget(library_split)

        # ===== Develop page =====
        # center column: crop toolbar + viewer
        center_col = QWidget()
        center_col_layout = QVBoxLayout(center_col)
        center_col_layout.setContentsMargins(0, 0, 0, 0)
        center_col_layout.setSpacing(0)
        center_col_layout.addWidget(self.crop_toolbar)
        center_col_layout.addWidget(self.viewer, 1)

        # right column: histogram + develop panel
        right_col = QWidget()
        right_col_layout = QVBoxLayout(right_col)
        right_col_layout.setContentsMargins(0, 0, 0, 0)
        right_col_layout.setSpacing(0)
        right_col_layout.addWidget(self.histogram)
        right_col_layout.addWidget(self.develop_panel, 1)

        develop_h = QSplitter()
        develop_h.addWidget(center_col)
        develop_h.addWidget(right_col)
        develop_h.setStretchFactor(0, 5)
        develop_h.setStretchFactor(1, 2)
        develop_h.setSizes([1200, 460])

        develop_page = QWidget()
        dp_layout = QVBoxLayout(develop_page)
        dp_layout.setContentsMargins(0, 0, 0, 0)
        dp_layout.setSpacing(0)
        dp_layout.addWidget(develop_h, 1)
        dp_layout.addWidget(self.filmstrip)

        # ===== compare 2-up page =====
        self.compare_view = CompareView()
        self.compare_view.closeRequested.connect(lambda: self.set_module("library"))
        self.compare_view.pickRequested.connect(self._on_compare_pick)

        # ===== compose page =====
        self.compose_viewer = ComposeViewer()
        self.compose_viewer.shapeCreated.connect(self._on_compose_shape_created)
        self.compose_viewer.lineCreated.connect(self._on_compose_line_created)
        self.compose_viewer.textRequested.connect(self._on_compose_text_requested)
        self.compose_viewer.layerHitTested.connect(self._on_compose_layer_hit)
        self.compose_viewer.layerDragged.connect(self._on_compose_layer_dragged)
        self.compose_panel = ComposePanel()
        self.compose_panel.compositionChanged.connect(self._on_composition_changed)
        self.compose_panel.layerSelected.connect(self._on_compose_layer_selected)
        self.compose_toolbox = Toolbox()
        self.compose_toolbox.toolChanged.connect(self.compose_viewer.set_tool)
        # Apply default tool to viewer
        self.compose_viewer.set_tool(self.compose_toolbox.current())
        # Drag callbacks for the on-canvas transform overlay
        self.compose_viewer.set_drag_callbacks(
            on_move=self.compose_panel.move_active,
            on_bbox=self.compose_panel.set_active_bbox,
            on_rotate=self.compose_panel.set_active_rotation,
        )
        compose_center = QWidget()
        cc_layout = QHBoxLayout(compose_center)
        cc_layout.setContentsMargins(0, 0, 0, 0)
        cc_layout.setSpacing(0)
        cc_layout.addWidget(self.compose_toolbox)
        cc_layout.addWidget(self.compose_viewer, 1)
        compose_h = QSplitter()
        compose_h.addWidget(compose_center)
        compose_h.addWidget(self.compose_panel)
        compose_h.setStretchFactor(0, 5)
        compose_h.setStretchFactor(1, 2)
        compose_h.setSizes([1200, 460])
        compose_page = QWidget()
        cp_layout = QVBoxLayout(compose_page)
        cp_layout.setContentsMargins(0, 0, 0, 0)
        cp_layout.setSpacing(0)
        cp_layout.addWidget(compose_h, 1)
        self.filmstrip_compose = Filmstrip()
        self.filmstrip_compose.setModel(self.model)
        self.filmstrip_compose.setSelectionModel(self.grid.selectionModel())
        cp_layout.addWidget(self.filmstrip_compose)

        # ===== stack =====
        self.stack = QStackedWidget()
        self.stack.addWidget(library_page)        # 0
        self.stack.addWidget(develop_page)        # 1
        self.stack.addWidget(self.compare_view)   # 2
        self.stack.addWidget(compose_page)        # 3
        self.setCentralWidget(self.stack)

        self._last_developed_img = None
        self._save_compose_timer = QTimer(self, singleShot=True, interval=400)
        self._save_compose_timer.timeout.connect(self._save_composition)

        self.setStatusBar(QStatusBar())
        self._status_module = QLabel("Library")
        self._status_module.setStyleSheet("color:#9b9b9d; padding:0 8px;")
        self._status_count = QLabel("")
        self._status_count.setStyleSheet("color:#9b9b9d; padding:0 8px;")
        self._status_edits = QLabel("")
        self._status_edits.setStyleSheet("color:#9b9b9d; padding:0 8px;")
        self.statusBar().addPermanentWidget(self._status_module)
        self.statusBar().addPermanentWidget(self._status_count)
        self.statusBar().addPermanentWidget(self._status_edits)

        # render worker
        self.render_worker = RenderWorker()
        self.render_worker.rendered.connect(self._on_rendered, Qt.QueuedConnection)
        self.render_worker.failed.connect(self._on_render_failed, Qt.QueuedConnection)

        self._save_edits_timer = QTimer(self, singleShot=True, interval=400)
        self._save_edits_timer.timeout.connect(self._save_edits)

        self._save_meta_timer = QTimer(self, singleShot=True, interval=400)
        self._save_meta_timer.timeout.connect(self._save_meta)

        self._tag_filter_timer = QTimer(self, singleShot=True, interval=300)
        self._tag_filter_timer.timeout.connect(self.refresh)

        self._build_shortcuts()

    def _update_status_bar(self) -> None:
        names = {"library": "Library", "develop": "Develop", "compare": "Compare"}
        self._status_module.setText(names.get(self._current_module, "?"))
        self._status_count.setText(f"{len(self.assets)} photos" if self.assets else "")
        sel = self._selected()
        if sel is not None:
            a = sel[1]
            edits = Edits.from_json(a.get("edits_json"))
            n_local = len(edits.local) if edits.local else 0
            extras = []
            if not edits.is_default():
                extras.append("edited")
            if n_local:
                extras.append(f"{n_local} mask{'s' if n_local != 1 else ''}")
            self._status_edits.setText(" · ".join(extras) if extras else "no edits")
        else:
            self._status_edits.setText("")

    # ===== module switching =====
    def set_module(self, mode: str) -> None:
        if mode == self._current_module:
            return
        # Cancel crop if leaving Develop
        if mode != "develop" and self._crop_mode:
            self._on_crop_cancel()
        # Cancel brush mode if leaving Develop
        if mode != "develop":
            self.viewer.set_brush_mode(False)
        self._current_module = mode
        if mode == "library":
            self.module_lib_btn.setChecked(True)
            self.stack.setCurrentIndex(0)
        elif mode == "compare":
            self.module_cmp_btn.setChecked(True)
            self.stack.setCurrentIndex(2)
        elif mode == "compose":
            self.module_compose_btn.setChecked(True)
            self.stack.setCurrentIndex(3)
            sel = self._selected()
            if sel and self.catalog_root:
                # Ensure we have a developed render to composite over
                if self._last_developed_img is None:
                    self._kick_render()
                else:
                    self._display_compose()
                self.filmstrip_compose.scrollTo(self.grid.currentIndex())
        else:
            self.module_dev_btn.setChecked(True)
            self.stack.setCurrentIndex(1)
            sel = self._selected()
            if sel and self.catalog_root:
                self._kick_render()
                self._need_mask_rebuild_after_render = True
                # Make sure filmstrip scrolls to the current selection
                self.filmstrip.scrollTo(self.grid.currentIndex())
        self._update_status_bar()

    def enter_compare(self) -> None:
        idxs = self._selected_indices()
        if len(idxs) < 2 or self.catalog_root is None:
            self.statusBar().showMessage(
                "Compare needs at least 2 photos selected — Ctrl-click to multi-select",
                3500,
            )
            self.module_lib_btn.setChecked(True)
            return
        left = self.assets[idxs[0]]
        right = self.assets[idxs[1]]
        self.compare_view.set_photos(self.catalog_root, left, right)
        self._compare_indices = (idxs[0], idxs[1])
        self.set_module("compare")

    def _on_compare_pick(self, side: int, flag: str) -> None:
        if not hasattr(self, "_compare_indices") or self.catalog_root is None:
            return
        i = self._compare_indices[side]
        if not (0 <= i < len(self.assets)):
            return
        a = self.assets[i]
        new_flag = flag if flag else None
        with open_catalog(self.catalog_root) as conn:
            conn.execute(
                "UPDATE assets SET pick_flag=? WHERE content_hash=?",
                (new_flag, a["content_hash"]),
            )
        a["pick_flag"] = new_flag
        self._refresh_item_label(i, a)
        # Re-render captions in compare view
        self.compare_view.refresh_captions()

    # ===== shortcuts =====
    def _build_shortcuts(self) -> None:
        # ratings 0-5 (grid-scoped)
        for n in range(6):
            for owner in (self.grid, self.filmstrip):
                sc = QShortcut(QKeySequence(str(n)), owner)
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                sc.activated.connect(lambda n=n: self.set_rating(n))
        # color labels 6-9
        for key, color in (("6", "red"), ("7", "yellow"), ("8", "green"), ("9", "blue")):
            for owner in (self.grid, self.filmstrip):
                sc = QShortcut(QKeySequence(key), owner)
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                sc.activated.connect(lambda c=color: self.set_color_label(c))
        # picks
        for key, flag in (("P", "pick"), ("X", "reject"), ("U", None)):
            for owner in (self.grid, self.filmstrip):
                sc = QShortcut(QKeySequence(key), owner)
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                sc.activated.connect(lambda f=flag: self.set_pick(f))

        # Module switching
        QShortcut(QKeySequence("G"), self).activated.connect(lambda: self.set_module("library"))
        QShortcut(QKeySequence("D"), self).activated.connect(lambda: self.set_module("develop"))
        QShortcut(QKeySequence("N"), self).activated.connect(lambda: self.set_module("compose"))
        # Zoom
        QShortcut(QKeySequence("F"), self).activated.connect(lambda: self.viewer.fit())
        QShortcut(QKeySequence("Z"), self).activated.connect(self._toggle_zoom_100)
        QShortcut(QKeySequence("="), self).activated.connect(lambda: self.viewer.zoom_in())
        QShortcut(QKeySequence("+"), self).activated.connect(lambda: self.viewer.zoom_in())
        QShortcut(QKeySequence("-"), self).activated.connect(lambda: self.viewer.zoom_out())
        # Develop tools
        QShortcut(QKeySequence("\\"), self).activated.connect(self.toggle_before_after)
        QShortcut(QKeySequence("C"), self).activated.connect(self.toggle_crop)
        QShortcut(QKeySequence("J"), self).activated.connect(self.toggle_clipping_overlay)
        QShortcut(QKeySequence("Ctrl+Z"), self).activated.connect(self.undo_edit)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self).activated.connect(self.redo_edit)
        QShortcut(QKeySequence("Ctrl+Y"), self).activated.connect(self.redo_edit)
        QShortcut(QKeySequence("?"), self).activated.connect(self.show_shortcuts)
        QShortcut(QKeySequence("F1"), self).activated.connect(self.show_shortcuts)
        QShortcut(QKeySequence("Return"), self).activated.connect(self._enter_pressed)
        QShortcut(QKeySequence("Escape"), self).activated.connect(self._escape_pressed)
        QShortcut(QKeySequence("Ctrl+Shift+C"), self).activated.connect(self.copy_edits)
        QShortcut(QKeySequence("Ctrl+Shift+V"), self).activated.connect(self.paste_edits)
        QShortcut(QKeySequence("Ctrl+Alt+S"), self).activated.connect(self.sync_to_selection)

    # ===== catalog =====
    def choose_catalog(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Open catalog folder")
        if d:
            self.open_catalog(Path(d))

    def open_catalog(self, root: Path) -> None:
        if not db_path(root).exists():
            self.statusBar().showMessage(f"No catalog at {root}", 5000)
            return
        self.catalog_root = root
        self.setWindowTitle(f"Lume — {root}")
        self.config = app_config.remember_catalog(self.config, root)
        self.refresh()

    def _on_sort_changed(self, idx: int) -> None:
        self.config.sort_mode = SORT_OPTIONS[idx][1]
        app_config.save(self.config)
        self.refresh()

    def _sort_clause(self) -> str:
        mode = self.config.sort_mode
        if mode == "filename":
            return "ORDER BY filename ASC"
        if mode == "rating":
            return "ORDER BY rating DESC, datetime_original DESC"
        if mode == "orientation_l":
            return "ORDER BY (CASE WHEN width > height THEN 0 ELSE 1 END) ASC, datetime_original DESC"
        if mode == "orientation_p":
            return "ORDER BY (CASE WHEN width > height THEN 1 ELSE 0 END) ASC, datetime_original DESC"
        return "ORDER BY datetime_original DESC"

    def choose_ingest(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose folder of RAW files to ingest")
        if not d:
            return
        src = Path(d)
        n = errs = 0
        self.statusBar().showMessage(f"Ingesting {src}…")
        QApplication.processEvents()
        for path, result in ingest_folder(src, src):
            n += 1
            if isinstance(result, str) and result.startswith("ERROR"):
                errs += 1
            self.statusBar().showMessage(f"Ingesting {src} — {n} files ({path.name})")
            QApplication.processEvents()
        suffix = f" ({errs} errors)" if errs else ""
        self.statusBar().showMessage(f"Ingested {n} files from {src}{suffix}", 5000)
        self.open_catalog(src)

    def _filter_clause(self) -> str:
        clauses: list[str] = []
        f = self.filter.currentIndex()
        if f == 1:
            clauses.append("pick_flag = 'pick'")
        elif f == 2:
            clauses.append("(pick_flag IS NULL OR pick_flag != 'reject')")
        elif f == 3:
            clauses.append("rating >= 4")
        tag = self.tag_filter.text().strip()
        if tag:
            safe = tag.replace("'", "''")
            clauses.append(f"(tags IS NOT NULL AND tags LIKE '%{safe}%')")
        if not clauses:
            return ""
        return "WHERE " + " AND ".join(clauses)

    def _on_tag_filter_changed(self, _text: str) -> None:
        self._tag_filter_timer.start()

    def refresh(self) -> None:
        self.model.clear()
        self.assets = []
        if not self.catalog_root:
            return
        with open_catalog(self.catalog_root) as conn:
            rows = conn.execute(
                f"SELECT * FROM assets {self._filter_clause()} {self._sort_clause()}"
            ).fetchall()
        prevs = previews_dir(self.catalog_root)
        for r in rows:
            d = dict(r)
            self.assets.append(d)
            item = QStandardItem()
            preview_path = prevs / f"{d['content_hash']}.jpg"
            if preview_path.exists():
                pix = QPixmap(str(preview_path))
                # Apply manual orientation override (stored in the photo's edits)
                edits_for_orient = Edits.from_json(d.get("edits_json"))
                if edits_for_orient.orientation_quarters % 4:
                    from PySide6.QtGui import QTransform as _QT
                    t = _QT()
                    t.rotate(90 * (edits_for_orient.orientation_quarters % 4))
                    pix = pix.transformed(t, Qt.SmoothTransformation)
                pix = pix.scaled(
                    THUMB_SIZE, THUMB_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
                item.setIcon(pix)
            item.setText(self._item_label(d))
            item.setEditable(False)
            self.model.appendRow(item)
        self.statusBar().showMessage(f"{len(self.assets)} assets")
        if self.assets:
            self.grid.setCurrentIndex(self.model.index(0, 0))
        self._update_status_bar()

    @staticmethod
    def _item_label(asset: dict) -> str:
        label = asset["filename"]
        if asset.get("rating"):
            label = f"{'★' * asset['rating']}  {label}"
        if asset.get("pick_flag") == "pick":
            label = f"● {label}"
        elif asset.get("pick_flag") == "reject":
            label = f"✖ {label}"
        return label

    def _refresh_item_label(self, i: int, asset: dict) -> None:
        item = self.model.item(i)
        if item is not None:
            item.setText(self._item_label(asset))

    # ===== selection =====
    def on_select(self, current: QModelIndex, _previous: QModelIndex) -> None:
        i = current.row()
        if not (0 <= i < len(self.assets)) or self.catalog_root is None:
            return
        a = self.assets[i]
        if self._crop_mode:
            self._on_crop_cancel()
        self._before_after_active = False
        _initial_edits_for_view = Edits.from_json(a.get("edits_json"))
        self.viewer.show_jpeg(self.catalog_root, a, _initial_edits_for_view.orientation_quarters)
        self.viewer.clear_mask_overlays()
        self._need_mask_rebuild_after_render = True
        self.info_panel.set_asset(a)
        initial_edits = Edits.from_json(a.get("edits_json"))
        self.develop_panel.set_edits(initial_edits)
        self.compose_panel.set_composition(Composition.from_json(a.get("composition_json")))
        self._last_developed_img = None  # forces re-render to use new photo's edits
        # Reset history for this photo, seed with current state.
        self._history = [initial_edits.to_json()]
        self._history_idx = 0
        self._history_hash = a["content_hash"]
        self._update_status_bar()
        if self._current_module == "develop":
            self._kick_render()
            self.filmstrip.scrollTo(current)
        elif self._current_module == "compose":
            self._kick_render()
            self.filmstrip_compose.scrollTo(current)

    def _selected(self) -> tuple[int, dict] | None:
        idx = self.grid.currentIndex()
        i = idx.row()
        if 0 <= i < len(self.assets):
            return i, self.assets[i]
        return None

    def _selected_indices(self) -> list[int]:
        idxs = self.grid.selectionModel().selectedIndexes()
        return sorted({i.row() for i in idxs if 0 <= i.row() < len(self.assets)})

    # ===== render =====
    def _kick_render(self) -> None:
        sel = self._selected()
        if not sel or self.catalog_root is None:
            return
        i, a = sel
        raw = Path(a["path"])
        if not raw.exists():
            self.statusBar().showMessage(f"RAW missing: {raw}", 4000)
            return
        if self._before_after_active:
            edits = Edits()
        else:
            edits = self.develop_panel.edits().copy()
            if self._crop_mode:
                edits.crop = None
        self.render_worker.request(raw, a["content_hash"], edits)
        self.statusBar().showMessage("Rendering…", 1200)

    def _on_rendered(self, img, content_hash: str) -> None:
        sel = self._selected()
        if not sel or sel[1]["content_hash"] != content_hash:
            return
        is_new_photo = self._last_developed_img is None  # first render for this selection
        self._last_render_img = img
        self._last_developed_img = img
        # If user has no actual edits, keep the camera JPEG visible in Develop so
        # the module switch and photo navigation feel seamless with Library. An
        # orientation override alone does NOT force the render pipeline — the
        # JPEG is rotated at display time instead.
        current_edits = self.develop_panel.edits()
        neutral_except_orient = self._is_effectively_neutral(current_edits)
        if self._current_module == "develop" and neutral_except_orient:
            if self.catalog_root is not None:
                self.viewer.show_jpeg(self.catalog_root, sel[1], current_edits.orientation_quarters)
        else:
            display = self._apply_clipping_overlay(img) if self._clipping_overlay else img
            self.viewer.set_array(display)
        # Histogram uses whatever the viewer is showing — JPEG when unedited, render when edited.
        if neutral_except_orient:
            jpeg_arr = self._load_jpeg_np(sel[1])
            if jpeg_arr is not None:
                self.histogram.set_image(jpeg_arr)
            else:
                self.histogram.set_image(img)
        else:
            self.histogram.set_image(img)
        if self._pending_crop_spawn:
            self._pending_crop_spawn = False
            self._spawn_crop_overlay()
        if self._need_mask_rebuild_after_render:
            self._need_mask_rebuild_after_render = False
            self._rebuild_mask_overlays()
        if self._current_module == "compose":
            self._display_compose()
        # On first render after a photo change, refresh the look thumbnails.
        if is_new_photo:
            try:
                from ..develop.render import get_linear_preview
                linear = get_linear_preview(Path(sel[1]["path"]), sel[1]["content_hash"])
                self.develop_panel.set_look_thumbnail_source(linear)
            except Exception:
                pass

    def _display_compose(self) -> None:
        # Base = camera JPEG when unedited (matches Library / Develop neutral),
        # otherwise use the rendered develop output.
        sel = self._selected()
        if sel is None:
            return
        base = None
        if self._is_effectively_neutral(self.develop_panel.edits()):
            base = self._load_jpeg_np(sel[1])
        if base is None:
            if self._last_developed_img is None:
                return
            base = self._last_developed_img
        out = composite(base, self.compose_panel.composition())
        self.compose_viewer.set_array(out)

    @staticmethod
    def _is_effectively_neutral(edits) -> bool:
        """True if the only deviation from default is the orientation override."""
        e2 = edits.copy()
        e2.orientation_quarters = 0
        return e2.is_default()

    def _load_jpeg_np(self, asset, orientation_quarters: int | None = None):
        """Load the camera-extracted JPEG for an asset as an RGB uint8 numpy array.

        Applies orientation_quarters so display matches everywhere. Always prefers
        the panel's live orientation over the (potentially stale) saved edits_json.
        """
        if self.catalog_root is None:
            return None
        prev = previews_dir(self.catalog_root) / f"{asset['content_hash']}.jpg"
        if not prev.exists():
            return None
        try:
            from PIL import Image as _Img
            img = _Img.open(prev).convert("RGB")
            if orientation_quarters is None:
                # Default to the develop panel's live edits if this asset is selected,
                # otherwise fall back to the DB-stored value.
                sel = self._selected()
                if sel is not None and sel[1] is asset:
                    orientation_quarters = self.develop_panel.edits().orientation_quarters
                else:
                    edits = Edits.from_json(asset.get("edits_json"))
                    orientation_quarters = edits.orientation_quarters
            q = orientation_quarters % 4
            if q:
                # PIL rotates CCW for positive angles, so for CW quarters we negate.
                img = img.rotate(-90 * q, expand=True)
            return np.asarray(img)
        except Exception:
            return None

    def _on_composition_changed(self, _comp: Composition) -> None:
        self._display_compose()
        self.compose_viewer.refresh_selected_layer(self.compose_panel.active_layer())
        self._save_compose_timer.start()
        self._update_status_bar()

    # ===== Compose canvas tool handlers =====
    def _on_compose_shape_created(self, kind: str, cx: float, cy: float, w: float, h: float) -> None:
        self.compose_panel.add_shape_at(kind, cx, cy, w, h)

    def _on_compose_line_created(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self.compose_panel.add_line_at(x1, y1, x2, y2)

    def _on_compose_text_requested(self, x: float, y: float) -> None:
        self.compose_panel.add_text_at(x, y)

    def _on_compose_layer_hit(self, x: float, y: float) -> None:
        self.compose_panel.select_layer_at(x, y)

    def _on_compose_layer_dragged(self, dx: float, dy: float) -> None:
        self.compose_panel.move_active(dx, dy)

    def _on_compose_layer_selected(self, idx: int) -> None:
        layer = self.compose_panel.active_layer() if idx >= 0 else None
        self.compose_viewer.set_selected_layer(layer)

    def _save_composition(self) -> None:
        sel = self._selected()
        if not sel or self.catalog_root is None:
            return
        _, a = sel
        comp = self.compose_panel.composition()
        js = comp.to_json() if not comp.is_empty() else None
        a["composition_json"] = js
        with open_catalog(self.catalog_root) as conn:
            conn.execute(
                "UPDATE assets SET composition_json=? WHERE content_hash=?",
                (js, a["content_hash"]),
            )

    @staticmethod
    def _apply_clipping_overlay(img: np.ndarray) -> np.ndarray:
        out = img.copy()
        hi = np.any(out >= 254, axis=-1)
        lo = np.all(out <= 2, axis=-1)
        out[hi] = [255, 80, 80]
        out[lo] = [80, 130, 240]
        return out

    def toggle_clipping_overlay(self) -> None:
        self._clipping_overlay = not self._clipping_overlay
        if hasattr(self, "clip_action"):
            self.clip_action.setChecked(self._clipping_overlay)
        self.statusBar().showMessage(
            "Clipping overlay ON (red=blown highlights, blue=crushed shadows)"
            if self._clipping_overlay else "Clipping overlay OFF",
            2000,
        )
        if self._last_render_img is not None:
            display = (
                self._apply_clipping_overlay(self._last_render_img)
                if self._clipping_overlay else self._last_render_img
            )
            self.viewer.set_array(display)

    def _rebuild_mask_overlays(self) -> None:
        self.viewer.clear_mask_overlays()
        if self._current_module != "develop":
            return
        for i, la in enumerate(self.develop_panel.edits().local):
            if la.kind == "radial":
                self.viewer.add_radial_overlay(
                    i, la,
                    lambda cx, cy, rx, ry, ang, feather, idx=i:
                        self.develop_panel.update_radial_geometry(idx, cx, cy, rx, ry, ang, feather),
                )
            elif la.kind == "graduated":
                self.viewer.add_graduated_overlay(
                    i, la,
                    lambda x1, y1, x2, y2, idx=i:
                        self.develop_panel.update_graduated_geometry(idx, x1, y1, x2, y2),
                )
            # 'brush' has no overlay handle — painting happens directly on the viewer

    def _on_brush_mode_changed(self, active: bool, radius_norm: float) -> None:
        self.viewer.set_brush_mode(active, radius_norm)
        if active:
            self.statusBar().showMessage(
                "Brush mode — drag to paint, Alt+drag to erase", 4000
            )

    def _on_brush_radius_changed(self, radius_norm: float) -> None:
        self.viewer.set_brush_radius(radius_norm)

    def _on_brush_stroke_completed(self, points: list, erase: bool) -> None:
        self.develop_panel.add_brush_stroke(points, erase)

    def _on_render_failed(self, _content_hash: str, message: str) -> None:
        self.statusBar().showMessage(f"Render error — {message}", 8000)

    def _on_zoom_changed(self, factor: float) -> None:
        self.statusBar().showMessage(f"Zoom: {factor*100:.0f}%", 1500)

    def _toggle_zoom_100(self) -> None:
        if abs(self.viewer.transform().m11() - 1.0) < 0.01:
            self.viewer.fit()
        else:
            self.viewer.zoom_to(1.0)

    # ===== before/after =====
    def toggle_before_after(self) -> None:
        if self._current_module != "develop":
            return
        self._before_after_active = not self._before_after_active
        self.statusBar().showMessage(
            "Showing original" if self._before_after_active else "Showing edited",
            1500,
        )
        self._kick_render()

    # ===== crop =====
    def toggle_crop(self) -> None:
        if self._current_module != "develop":
            self.set_module("develop")
        if self._crop_mode:
            self._on_crop_done()
        else:
            self._enter_crop()

    def _enter_crop(self) -> None:
        sel = self._selected()
        if sel is None:
            return
        self._crop_mode = True
        self._pending_crop_spawn = True
        self.crop_toolbar.aspect_combo.setCurrentIndex(0)
        self.crop_toolbar.overlay_combo.setCurrentIndex(0)
        self.crop_toolbar.setVisible(True)
        self._kick_render()
        self.statusBar().showMessage(
            "Crop mode — drag handles, Enter to apply, Esc to cancel", 4000
        )

    def _spawn_crop_overlay(self) -> None:
        cur = self.develop_panel.edits().crop
        idx = self.crop_toolbar.aspect_combo.currentIndex()
        aspect = ASPECT_OPTIONS[idx][1]
        self.viewer.begin_crop(cur, aspect)
        self.viewer.set_crop_overlay(
            OVERLAY_OPTIONS[self.crop_toolbar.overlay_combo.currentIndex()][1]
        )

    def _on_crop_aspect_changed(self, aspect) -> None:
        self.viewer.set_crop_aspect(aspect)

    def _on_crop_overlay_changed(self, overlay: str) -> None:
        self.viewer.set_crop_overlay(overlay)

    def _on_crop_reset(self) -> None:
        self.viewer.reset_crop()

    def _on_crop_done(self) -> None:
        if not self._crop_mode:
            return
        crop = self.viewer.end_crop()
        self._crop_mode = False
        self.crop_toolbar.setVisible(False)
        self.develop_panel.edits().crop = crop
        self.develop_panel.editsChanged.emit(self.develop_panel.edits())
        self._save_edits_timer.start()

    def _on_crop_cancel(self) -> None:
        if not self._crop_mode:
            return
        self.viewer.end_crop()
        self._crop_mode = False
        self.crop_toolbar.setVisible(False)
        self._kick_render()

    def _enter_pressed(self) -> None:
        if self._crop_mode:
            self._on_crop_done()

    def _escape_pressed(self) -> None:
        if self._crop_mode:
            self._on_crop_cancel()
        elif self._current_module == "compare":
            self.set_module("library")

    # ===== edit persistence =====
    def _on_edits_changed(self, _edits: Edits) -> None:
        if self._current_module == "develop":
            self._kick_render()
        self._save_edits_timer.start()

    def _save_edits(self) -> None:
        sel = self._selected()
        if not sel or self.catalog_root is None:
            return
        i, a = sel
        edits = self.develop_panel.edits()
        js = edits.to_json()
        a["edits_json"] = js
        with open_catalog(self.catalog_root) as conn:
            conn.execute(
                "UPDATE assets SET edits_json=? WHERE content_hash=?",
                (js, a["content_hash"]),
            )
        try:
            xmp.write(Path(a["path"]), edits)
        except Exception as e:  # noqa: BLE001
            self.statusBar().showMessage(f"Sidecar write failed: {e}", 3000)
        self._push_history(a["content_hash"], js)
        self._update_status_bar()

    def _push_history(self, content_hash: str, js: str) -> None:
        if content_hash != self._history_hash:
            self._history = []
            self._history_idx = -1
            self._history_hash = content_hash
        if self._history and self._history[self._history_idx] == js:
            return
        # Drop any "redo" tail when a new edit is committed
        self._history = self._history[: self._history_idx + 1]
        self._history.append(js)
        self._history_idx = len(self._history) - 1
        if len(self._history) > 100:
            drop = len(self._history) - 100
            self._history = self._history[drop:]
            self._history_idx -= drop

    def undo_edit(self) -> None:
        sel = self._selected()
        if not sel or self.catalog_root is None:
            return
        if self._history_idx <= 0 or not self._history:
            self.statusBar().showMessage("Nothing to undo", 1500)
            return
        self._history_idx -= 1
        js = self._history[self._history_idx]
        self._apply_history_state(sel, js, "undo")

    def redo_edit(self) -> None:
        sel = self._selected()
        if not sel or self.catalog_root is None:
            return
        if self._history_idx + 1 >= len(self._history):
            self.statusBar().showMessage("Nothing to redo", 1500)
            return
        self._history_idx += 1
        js = self._history[self._history_idx]
        self._apply_history_state(sel, js, "redo")

    def _apply_history_state(self, sel, js: str, label: str) -> None:
        i, a = sel
        edits = Edits.from_json(js)
        a["edits_json"] = js
        with open_catalog(self.catalog_root) as conn:
            conn.execute(
                "UPDATE assets SET edits_json=? WHERE content_hash=?",
                (js, a["content_hash"]),
            )
        try:
            xmp.write(Path(a["path"]), edits)
        except Exception:
            pass
        # set_edits will re-trigger render via editsChanged emit
        self.develop_panel.set_edits(edits, emit=True)
        self.statusBar().showMessage(f"{label.title()} ({self._history_idx + 1}/{len(self._history)})", 1500)

    def _on_meta_changed(self, caption: str, alt_text: str, hashtags: str, tags: str) -> None:
        sel = self._selected()
        if not sel:
            return
        _, a = sel
        a["caption"] = caption
        a["alt_text"] = alt_text
        a["hashtags"] = hashtags
        a["tags"] = tags
        self._save_meta_timer.start()

    def _save_meta(self) -> None:
        sel = self._selected()
        if not sel or self.catalog_root is None:
            return
        _, a = sel
        with open_catalog(self.catalog_root) as conn:
            conn.execute(
                "UPDATE assets SET caption=?, alt_text=?, hashtags=?, tags=? "
                "WHERE content_hash=?",
                (a.get("caption"), a.get("alt_text"), a.get("hashtags"),
                 a.get("tags"), a["content_hash"]),
            )

    # ===== copy/paste/sync =====
    def copy_edits(self) -> None:
        sel = self._selected()
        if not sel:
            return
        self._copied_edits = self.develop_panel.edits().copy()
        self.statusBar().showMessage("Develop settings copied", 1500)

    def paste_edits(self) -> None:
        if self._copied_edits is None:
            self.statusBar().showMessage("Nothing to paste — copy a photo's settings first", 2500)
            return
        self.develop_panel.set_edits(self._copied_edits, emit=True)
        self.statusBar().showMessage("Settings pasted", 1500)

    def sync_to_selection(self) -> None:
        idxs = self._selected_indices()
        cur = self._selected()
        if cur is None or self.catalog_root is None or len(idxs) <= 1:
            self.statusBar().showMessage("Select multiple photos first", 2500)
            return
        i_cur, _ = cur
        edits = self.develop_panel.edits()
        js = edits.to_json()
        applied = 0
        with open_catalog(self.catalog_root) as conn:
            for j in idxs:
                if j == i_cur:
                    continue
                target = self.assets[j]
                conn.execute(
                    "UPDATE assets SET edits_json=? WHERE content_hash=?",
                    (js, target["content_hash"]),
                )
                target["edits_json"] = js
                try:
                    xmp.write(Path(target["path"]), edits)
                except Exception:
                    pass
                applied += 1
        self.statusBar().showMessage(f"Synced settings to {applied} photo(s)", 2500)

    # ===== auto WB / tone =====
    def run_auto_wb(self) -> None:
        sel = self._selected()
        if not sel or self.catalog_root is None:
            return
        _, a = sel
        from ..develop.render import get_linear_preview

        try:
            linear = get_linear_preview(Path(a["path"]), a["content_hash"])
        except Exception as e:  # noqa: BLE001
            self.statusBar().showMessage(f"Auto WB failed: {e}", 3000)
            return
        new_edits = auto.auto_wb(linear, self.develop_panel.edits())
        self.develop_panel.set_edits(new_edits, emit=True)
        self.statusBar().showMessage("Auto WB applied", 1500)

    def run_auto_tone(self) -> None:
        sel = self._selected()
        if not sel or self.catalog_root is None:
            return
        _, a = sel
        from ..develop.render import get_linear_preview

        try:
            linear = get_linear_preview(Path(a["path"]), a["content_hash"])
        except Exception as e:  # noqa: BLE001
            self.statusBar().showMessage(f"Auto tone failed: {e}", 3000)
            return
        new_edits = auto.auto_tone(linear, self.develop_panel.edits())
        self.develop_panel.set_edits(new_edits, emit=True)
        self.statusBar().showMessage("Auto tone applied", 1500)

    # ===== rating / pick / color label =====
    def _advance_after_rating(self) -> None:
        sel = self._selected()
        if not sel:
            return
        i, _ = sel
        if i + 1 < len(self.assets):
            self.grid.setCurrentIndex(self.model.index(i + 1, 0))

    def set_rating(self, n: int) -> None:
        sel = self._selected()
        if sel is None or self.catalog_root is None:
            return
        i, a = sel
        with open_catalog(self.catalog_root) as conn:
            conn.execute(
                "UPDATE assets SET rating=? WHERE content_hash=?",
                (n, a["content_hash"]),
            )
        a["rating"] = n
        self._refresh_item_label(i, a)
        self.info_panel.refresh_meta(a)
        self.statusBar().showMessage(f"Rating: {('★' * n) or '(none)'}", 1200)
        self._advance_after_rating()

    def set_pick(self, flag: str | None) -> None:
        sel = self._selected()
        if sel is None or self.catalog_root is None:
            return
        i, a = sel
        with open_catalog(self.catalog_root) as conn:
            conn.execute(
                "UPDATE assets SET pick_flag=? WHERE content_hash=?",
                (flag, a["content_hash"]),
            )
        a["pick_flag"] = flag
        self._refresh_item_label(i, a)
        self.info_panel.refresh_meta(a)
        self.statusBar().showMessage(f"Pick: {flag or '(none)'}", 1200)
        self._advance_after_rating()

    def set_color_label(self, color: str | None) -> None:
        sel = self._selected()
        if sel is None or self.catalog_root is None:
            return
        i, a = sel
        new_color = None if a.get("color_label") == color else color
        with open_catalog(self.catalog_root) as conn:
            conn.execute(
                "UPDATE assets SET color_label=? WHERE content_hash=?",
                (new_color, a["content_hash"]),
            )
        a["color_label"] = new_color
        self._refresh_item_label(i, a)
        self.info_panel.refresh_meta(a)
        self.statusBar().showMessage(f"Color label: {new_color or '(none)'}", 1200)

    # ===== manual orientation =====
    def rotate_quarter(self, direction: int) -> None:
        """direction=+1 → 90° CW, -1 → 90° CCW. Persists in edits and refreshes display."""
        sel = self._selected()
        if sel is None or self.catalog_root is None:
            return
        i, a = sel
        edits = self.develop_panel.edits()
        edits.orientation_quarters = (edits.orientation_quarters + direction) % 4
        # Persist + emit change to trigger render and downstream updates
        self.develop_panel.set_edits(edits, emit=True)
        # Refresh the grid / filmstrip thumbnail since orientation changed
        self._refresh_item_label(i, a)  # text-only, but we also need to re-icon
        # Re-load the grid thumbnail with the new orientation
        item = self.model.item(i)
        if item is not None and self.catalog_root is not None:
            prev = previews_dir(self.catalog_root) / f"{a['content_hash']}.jpg"
            if prev.exists():
                pix = QPixmap(str(prev))
                q = edits.orientation_quarters % 4
                if q:
                    from PySide6.QtGui import QTransform as _QT
                    t = _QT()
                    t.rotate(90 * q)
                    pix = pix.transformed(t, Qt.SmoothTransformation)
                pix = pix.scaled(THUMB_SIZE, THUMB_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                item.setIcon(pix)
        self.statusBar().showMessage(
            f"Rotated {'CW' if direction > 0 else 'CCW'} (orientation = {edits.orientation_quarters})",
            1500,
        )

    # ===== export =====
    def export_selected(self) -> None:
        idxs = self._selected_indices()
        if not idxs:
            sel = self._selected()
            if sel is None:
                self.statusBar().showMessage("Nothing selected to export", 3000)
                return
            chosen = [sel[1]]
        else:
            chosen = [self.assets[i] for i in idxs]
        ExportDialog(self, chosen).exec()

    def export_all_visible(self) -> None:
        if not self.assets:
            self.statusBar().showMessage("No assets to export", 3000)
            return
        ExportDialog(self, list(self.assets)).exec()

    # ===== mouse interaction =====
    def _on_photo_double_clicked(self, _index) -> None:
        if self._current_module != "develop":
            self.set_module("develop")

    def _show_photo_context_menu(self, view, pos) -> None:
        index = view.indexAt(pos)
        if not index.isValid():
            return
        # Ensure the right-clicked item is current so set_rating/set_pick act on it.
        view.setCurrentIndex(index)
        menu = QMenu(self)

        rating_menu = menu.addMenu("Rating")
        for n in range(6):
            label = "(none)" if n == 0 else "★" * n
            a = rating_menu.addAction(label)
            a.triggered.connect(lambda checked=False, n=n: self.set_rating(n))

        flag_menu = menu.addMenu("Flag")
        flag_menu.addAction("Pick").triggered.connect(
            lambda checked=False: self.set_pick("pick")
        )
        flag_menu.addAction("Reject").triggered.connect(
            lambda checked=False: self.set_pick("reject")
        )
        flag_menu.addAction("Unflag").triggered.connect(
            lambda checked=False: self.set_pick(None)
        )

        color_menu = menu.addMenu("Color label")
        for color in (None, "red", "yellow", "green", "blue", "purple"):
            label = "(none)" if color is None else color.title()
            a = color_menu.addAction(label)
            a.triggered.connect(
                lambda checked=False, c=color: self.set_color_label(c)
            )

        menu.addSeparator()
        menu.addAction("Open in Develop").triggered.connect(
            lambda: self.set_module("develop")
        )
        menu.addAction("Compare with neighbour…").triggered.connect(self.enter_compare)
        menu.addSeparator()
        menu.addAction("Copy develop settings").triggered.connect(self.copy_edits)
        menu.addAction("Paste develop settings").triggered.connect(self.paste_edits)
        menu.addAction("Sync settings to selection").triggered.connect(self.sync_to_selection)
        menu.addSeparator()
        menu.addAction("Export selected…").triggered.connect(self.export_selected)

        menu.exec(view.viewport().mapToGlobal(pos))

    def _show_viewer_context_menu(self, pos) -> None:
        if self._current_module != "develop":
            return
        menu = QMenu(self)
        menu.addAction("Fit to window  (F)").triggered.connect(lambda: self.viewer.fit())
        menu.addAction("100% zoom  (Z)").triggered.connect(lambda: self.viewer.zoom_to(1.0))
        menu.addAction("Zoom in").triggered.connect(lambda: self.viewer.zoom_in())
        menu.addAction("Zoom out").triggered.connect(lambda: self.viewer.zoom_out())
        menu.addSeparator()
        menu.addAction("Before / after  (\\)").triggered.connect(self.toggle_before_after)
        menu.addAction("Toggle clipping overlay  (J)").triggered.connect(self.toggle_clipping_overlay)
        menu.addSeparator()
        if self._crop_mode:
            menu.addAction("Apply crop").triggered.connect(self._on_crop_done)
            menu.addAction("Cancel crop").triggered.connect(self._on_crop_cancel)
            menu.addAction("Reset crop rectangle").triggered.connect(self._on_crop_reset)
        else:
            menu.addAction("Crop…  (C)").triggered.connect(self.toggle_crop)
        menu.addSeparator()
        menu.addAction("Undo  (Ctrl+Z)").triggered.connect(self.undo_edit)
        menu.addAction("Redo  (Ctrl+Y)").triggered.connect(self.redo_edit)
        menu.exec(self.viewer.viewport().mapToGlobal(pos))

    def show_shortcuts(self) -> None:
        text = (
            "<table cellpadding='4'>"
            "<tr><td><b>G</b></td><td>Library module</td></tr>"
            "<tr><td><b>D</b></td><td>Develop module</td></tr>"
            "<tr><td><b>0-5</b></td><td>Set rating</td></tr>"
            "<tr><td><b>6-9</b></td><td>Color label (red / yellow / green / blue) — toggle</td></tr>"
            "<tr><td><b>P / X / U</b></td><td>Pick / reject / unflag</td></tr>"
            "<tr><td><b>F</b></td><td>Fit image to window</td></tr>"
            "<tr><td><b>Z</b></td><td>Toggle 100% zoom</td></tr>"
            "<tr><td><b>+ / −</b></td><td>Zoom in / out</td></tr>"
            "<tr><td><b>C</b></td><td>Toggle crop tool</td></tr>"
            "<tr><td><b>J</b></td><td>Clipping overlay (red/blue zebras)</td></tr>"
            "<tr><td><b>\\</b></td><td>Before / after toggle</td></tr>"
            "<tr><td><b>Ctrl+Z / Ctrl+Y</b></td><td>Undo / redo edits (per photo)</td></tr>"
            "<tr><td><b>Ctrl+Shift+C / V</b></td><td>Copy / paste develop settings</td></tr>"
            "<tr><td><b>Ctrl+Alt+S</b></td><td>Sync settings to selection</td></tr>"
            "<tr><td><b>Enter / Esc</b></td><td>Apply / cancel crop or compare</td></tr>"
            "<tr><td><b>? / F1</b></td><td>This help</td></tr>"
            "</table>"
            "<br><i>Mask handles: drag center to move · axis handles to resize · rotation handle on radial · Alt-drag in brush mode to erase.</i>"
        )
        QMessageBox.information(self, "Lume — keyboard shortcuts", text)

    def closeEvent(self, e):  # noqa: N802
        if self._save_edits_timer.isActive():
            self._save_edits_timer.stop()
            self._save_edits()
        if self._save_meta_timer.isActive():
            self._save_meta_timer.stop()
            self._save_meta()
        if self._save_compose_timer.isActive():
            self._save_compose_timer.stop()
            self._save_composition()
        self.render_worker.shutdown()
        super().closeEvent(e)
