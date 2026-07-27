from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..compose.layers import Composition
from ..develop.edits import Edits
from ..export.presets import PRESETS
from ..export.writer import default_filename, export_one, write_caption_files


class ExportDialog(QDialog):
    def __init__(self, parent, assets: list[dict]) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Export {len(assets)} photo(s)")
        self.resize(620, 700)
        self.assets = assets

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("<b>Presets</b> (each photo writes one file per checked preset)"))
        self.preset_list = QListWidget()
        self.preset_list.setSelectionMode(QListWidget.NoSelection)
        for p in PRESETS:
            item = QListWidgetItem(p.name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            self.preset_list.addItem(item)
        for i in range(self.preset_list.count()):
            if "Instagram portrait" in self.preset_list.item(i).text():
                self.preset_list.item(i).setCheckState(Qt.Checked)
        layout.addWidget(self.preset_list)

        form = QFormLayout()

        self.dest_edit = QLineEdit()
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_dest)
        dest_row = QHBoxLayout()
        dest_row.addWidget(self.dest_edit, 1)
        dest_row.addWidget(browse)
        form.addRow("Output folder:", self._wrap(dest_row))

        self.quality_spin = QSpinBox()
        self.quality_spin.setRange(60, 100)
        self.quality_spin.setValue(92)
        form.addRow("JPEG quality:", self.quality_spin)

        self.output_sharpen_spin = QSpinBox()
        self.output_sharpen_spin.setRange(0, 200)
        self.output_sharpen_spin.setValue(40)
        self.output_sharpen_spin.setSuffix(" %")
        form.addRow("Output sharpen:", self.output_sharpen_spin)

        self.color_space_combo = QComboBox()
        self.color_space_combo.addItems(["sRGB", "Display P3", "Adobe RGB"])
        form.addRow("Color space tag:", self.color_space_combo)

        # Watermark
        self.wm_text = QLineEdit()
        self.wm_text.setPlaceholderText("(empty = no watermark)")
        form.addRow("Watermark text:", self.wm_text)

        wm_row = QHBoxLayout()
        self.wm_position = QComboBox()
        self.wm_position.addItems([
            "bottom-right", "bottom-left", "top-right", "top-left", "center"
        ])
        self.wm_opacity = QDoubleSpinBox()
        self.wm_opacity.setRange(0.05, 1.0)
        self.wm_opacity.setSingleStep(0.05)
        self.wm_opacity.setValue(0.7)
        wm_row.addWidget(QLabel("Position:"))
        wm_row.addWidget(self.wm_position)
        wm_row.addSpacing(10)
        wm_row.addWidget(QLabel("Opacity:"))
        wm_row.addWidget(self.wm_opacity)
        form.addRow("", self._wrap(wm_row))

        self.write_captions = QCheckBox("Write caption / alt-text / hashtags as sibling .txt")
        self.write_captions.setChecked(True)
        form.addRow("", self.write_captions)

        self.include_compose = QCheckBox("Include Compose layers (text/shapes)")
        self.include_compose.setChecked(True)
        form.addRow("", self.include_compose)

        layout.addLayout(form)

        self.status = QLabel("")
        self.status.setStyleSheet("color:#888;")
        layout.addWidget(self.status)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Export")
        bb.accepted.connect(self._do_export)
        bb.rejected.connect(self.reject)
        layout.addWidget(bb)

    @staticmethod
    def _wrap(layout):
        w = QWidget()
        w.setLayout(layout)
        return w

    def _browse_dest(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Output folder")
        if d:
            self.dest_edit.setText(d)

    def _selected_presets(self):
        out = []
        for i in range(self.preset_list.count()):
            it = self.preset_list.item(i)
            if it.checkState() == Qt.Checked:
                out.append(PRESETS[i])
        return out

    def _do_export(self) -> None:
        dest = self.dest_edit.text().strip()
        if not dest:
            QMessageBox.warning(self, "Missing folder", "Pick an output folder.")
            return
        dest_path = Path(dest)
        presets = self._selected_presets()
        if not presets:
            QMessageBox.warning(self, "No presets", "Pick at least one preset.")
            return

        total = len(self.assets) * len(presets)
        done = errors = 0
        quality = self.quality_spin.value()
        sharpen_amount = self.output_sharpen_spin.value()
        wm_text = self.wm_text.text().strip()
        wm_pos = self.wm_position.currentText()
        wm_opacity = self.wm_opacity.value()
        cs = self.color_space_combo.currentText()
        write_cap = self.write_captions.isChecked()

        include_compose = self.include_compose.isChecked()
        for asset in self.assets:
            raw = Path(asset["path"])
            if not raw.exists():
                errors += 1
                continue
            stem = raw.stem
            edits = Edits.from_json(asset.get("edits_json"))
            comp = Composition.from_json(asset.get("composition_json")) if include_compose else None
            for preset in presets:
                fname = default_filename(stem, preset)
                out_path = dest_path / fname
                self.status.setText(f"Exporting {done+1}/{total}: {fname}")
                QApplication.processEvents()
                try:
                    export_one(
                        raw,
                        edits,
                        preset,
                        out_path,
                        quality=quality,
                        output_sharpen_amount=sharpen_amount,
                        watermark=wm_text,
                        watermark_position=wm_pos,
                        watermark_opacity=wm_opacity,
                        color_space=cs,
                        composition=comp,
                    )
                    if write_cap:
                        write_caption_files(
                            out_path,
                            asset.get("caption"),
                            asset.get("alt_text"),
                            asset.get("hashtags"),
                        )
                except Exception as e:  # noqa: BLE001
                    errors += 1
                    self.status.setText(f"Error on {fname}: {e}")
                    QApplication.processEvents()
                done += 1

        msg = f"Done. {done} files written"
        if errors:
            msg += f" ({errors} errors)"
        self.status.setText(msg)
        QMessageBox.information(self, "Export complete", msg)
        self.accept()
