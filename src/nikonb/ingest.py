from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import exifread
import rawpy

from .catalog import open_catalog, previews_dir, upsert_asset
from .develop import xmp as _xmp

RAW_EXTS = {".cr2", ".cr3", ".nef", ".nrw"}


def is_raw(p: Path) -> bool:
    return p.suffix.lower() in RAW_EXTS


def walk_raws(root: Path) -> Iterator[Path]:
    for p in root.rglob("*"):
        if p.is_file() and is_raw(p):
            yield p


def hash_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while buf := f.read(chunk):
            h.update(buf)
    return h.hexdigest()


def _ratio(tag) -> float | None:
    if tag is None:
        return None
    try:
        v = tag.values[0]
        return float(v.num) / float(v.den) if v.den else float(v.num)
    except Exception:
        return None


def _int(tag) -> int | None:
    if tag is None:
        return None
    try:
        return int(tag.values[0])
    except Exception:
        return None


def _str(tag) -> str | None:
    if tag is None:
        return None
    s = str(tag).strip()
    return s or None


def read_exif(path: Path) -> dict:
    with path.open("rb") as f:
        tags = exifread.process_file(f, details=False)
    g = tags.get
    return {
        "camera_make": _str(g("Image Make")),
        "camera_model": _str(g("Image Model")),
        "lens_model": _str(g("EXIF LensModel")) or _str(g("MakerNote LensType")),
        "iso": _int(g("EXIF ISOSpeedRatings")),
        "shutter": _str(g("EXIF ExposureTime")),
        "aperture": _ratio(g("EXIF FNumber")),
        "focal_length": _ratio(g("EXIF FocalLength")),
        "datetime_original": _str(g("EXIF DateTimeOriginal")),
    }


def write_preview(raw_path: Path, dest: Path) -> tuple[int, int] | None:
    """Extract the camera's embedded JPEG preview. Returns (width, height) of the RAW or None."""
    with rawpy.imread(str(raw_path)) as raw:
        w, h = raw.sizes.width, raw.sizes.height
        try:
            thumb = raw.extract_thumb()
        except rawpy.LibRawNoThumbnailError:
            return (w, h)
        if thumb.format == rawpy.ThumbFormat.JPEG:
            dest.write_bytes(thumb.data)
    return (w, h)


def ingest_file(conn, catalog_root: Path, path: Path) -> str:
    digest = hash_file(path)
    preview = previews_dir(catalog_root) / f"{digest}.jpg"
    dims = write_preview(path, preview) if not preview.exists() else None
    exif = read_exif(path)
    asset = {
        "content_hash": digest,
        "path": str(path.resolve()),
        "filename": path.name,
        "filesize": path.stat().st_size,
        "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "width": dims[0] if dims else None,
        "height": dims[1] if dims else None,
        **exif,
    }
    upsert_asset(conn, asset)
    row = conn.execute(
        "SELECT edits_json FROM assets WHERE content_hash=?", (digest,)
    ).fetchone()
    if row is not None and row[0] is None:
        sidecar = _xmp.read(path)
        if sidecar is not None:
            conn.execute(
                "UPDATE assets SET edits_json=? WHERE content_hash=?",
                (sidecar.to_json(), digest),
            )
    return digest


def ingest_folder(catalog_root: Path, source: Path) -> Iterator[tuple[Path, str]]:
    with open_catalog(catalog_root) as conn:
        for raw_path in walk_raws(source):
            try:
                digest = ingest_file(conn, catalog_root, raw_path)
                yield (raw_path, digest)
            except Exception as e:
                yield (raw_path, f"ERROR: {e}")
