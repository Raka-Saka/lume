from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    content_hash      TEXT PRIMARY KEY,
    path              TEXT NOT NULL,
    filename          TEXT NOT NULL,
    filesize          INTEGER NOT NULL,
    imported_at       TEXT NOT NULL,
    camera_make       TEXT,
    camera_model      TEXT,
    lens_model        TEXT,
    iso               INTEGER,
    shutter           TEXT,
    aperture          REAL,
    focal_length      REAL,
    datetime_original TEXT,
    width             INTEGER,
    height            INTEGER,
    rating            INTEGER NOT NULL DEFAULT 0,
    color_label       TEXT,
    pick_flag         TEXT,
    caption           TEXT,
    alt_text          TEXT,
    hashtags          TEXT,
    edits_json        TEXT,
    tags              TEXT,
    composition_json  TEXT
);
CREATE INDEX IF NOT EXISTS idx_assets_path ON assets(path);
CREATE INDEX IF NOT EXISTS idx_assets_datetime ON assets(datetime_original);
"""


def catalog_dir(root: Path) -> Path:
    return root / ".nikonb"


def previews_dir(root: Path) -> Path:
    return catalog_dir(root) / "previews"


def db_path(root: Path) -> Path:
    return catalog_dir(root) / "catalog.db"


@contextmanager
def open_catalog(root: Path):
    catalog_dir(root).mkdir(exist_ok=True)
    previews_dir(root).mkdir(exist_ok=True)
    conn = sqlite3.connect(db_path(root))
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(assets)").fetchall()}
    if "edits_json" not in cols:
        conn.execute("ALTER TABLE assets ADD COLUMN edits_json TEXT")
    if "tags" not in cols:
        conn.execute("ALTER TABLE assets ADD COLUMN tags TEXT")
    if "composition_json" not in cols:
        conn.execute("ALTER TABLE assets ADD COLUMN composition_json TEXT")


def upsert_asset(conn: sqlite3.Connection, asset: dict) -> None:
    """Insert-or-update a row; only the columns present in `asset` are touched on conflict.

    User-assigned fields (rating, color_label, pick_flag, caption, alt_text, hashtags) must
    NOT be in `asset` for ingest — keep them out and re-ingest preserves them.
    """
    cols = list(asset.keys())
    placeholders = ",".join("?" * len(cols))
    updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "content_hash")
    sql = (
        f"INSERT INTO assets ({','.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT(content_hash) DO UPDATE SET {updates}"
    )
    conn.execute(sql, list(asset.values()))
