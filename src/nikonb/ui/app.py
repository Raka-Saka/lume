from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from .. import config as app_config
from ..catalog import db_path
from .main_window import MainWindow, apply_dark_palette


def run(catalog_root: Path | None = None) -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Lume")
    app.setApplicationDisplayName("Lume")
    apply_dark_palette(app)
    win = MainWindow()

    # Pick a catalog to open: explicit arg > remembered last > nothing
    target = catalog_root
    if target is None:
        cfg = app_config.load()
        if cfg.last_catalog:
            p = Path(cfg.last_catalog)
            if db_path(p).exists():
                target = p
    if target is not None:
        win.open_catalog(target)

    win.show()
    return app.exec()
