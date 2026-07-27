from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal

from ..develop.edits import Edits
from ..develop.render import render


class RenderWorker(QObject):
    """Background render dispatcher. Latest request wins; renders run on a worker thread."""

    rendered = Signal(object, str)  # numpy array (uint8 RGB), content_hash
    failed = Signal(str, str)       # content_hash, error_message

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._pending: tuple[str, str, str, int] | None = None
        self._stop = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def request(
        self,
        raw_path: Path,
        content_hash: str,
        edits: Edits,
        max_dim: int = 1600,
    ) -> None:
        with self._cv:
            self._pending = (str(raw_path), content_hash, edits.to_json(), max_dim)
            self._cv.notify()

    def shutdown(self) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify_all()

    def _loop(self) -> None:
        while True:
            with self._cv:
                while self._pending is None and not self._stop:
                    self._cv.wait()
                if self._stop:
                    return
                job = self._pending
                self._pending = None
            try:
                path_s, h, edits_json, max_dim = job
                edits = Edits.from_json(edits_json)
                img = render(Path(path_s), h, edits, max_dim=max_dim)
                self.rendered.emit(img, h)
            except Exception as e:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                self.failed.emit(h, f"{type(e).__name__}: {e}")
