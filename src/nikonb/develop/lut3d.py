"""3D LUT (.cube file) loader + trilinear application.

.cube files are plain text with the format:
    TITLE "..."
    LUT_3D_SIZE N
    DOMAIN_MIN 0.0 0.0 0.0   (optional)
    DOMAIN_MAX 1.0 1.0 1.0   (optional)
    r g b
    r g b
    ...                       (N**3 rows)

The fastest-varying index is R, then G, then B (the spec's convention).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np


_LUT_CACHE: dict[str, tuple[np.ndarray, tuple[float, float, float], tuple[float, float, float]]] = {}


def load_cube(path: str | Path) -> tuple[np.ndarray, tuple[float, float, float], tuple[float, float, float]] | None:
    """Load a .cube file. Returns (lut, domain_min, domain_max) or None on failure.

    lut shape is (S, S, S, 3), indexed as [r, g, b] (r is the slowest axis after reshape).
    """
    path_s = str(Path(path).resolve())
    if path_s in _LUT_CACHE:
        return _LUT_CACHE[path_s]
    try:
        text = Path(path_s).read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None
    size: int | None = None
    domain_min = (0.0, 0.0, 0.0)
    domain_max = (1.0, 1.0, 1.0)
    data: list[tuple[float, float, float]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        upper = line.upper()
        if upper.startswith("TITLE"):
            continue
        if upper.startswith("LUT_3D_SIZE"):
            parts = line.split()
            if len(parts) >= 2:
                size = int(parts[1])
            continue
        if upper.startswith("LUT_1D_SIZE"):
            # 1D LUTs not supported here
            return None
        if upper.startswith("DOMAIN_MIN"):
            parts = line.split()
            domain_min = (float(parts[1]), float(parts[2]), float(parts[3]))
            continue
        if upper.startswith("DOMAIN_MAX"):
            parts = line.split()
            domain_max = (float(parts[1]), float(parts[2]), float(parts[3]))
            continue
        parts = line.split()
        if len(parts) == 3:
            try:
                data.append((float(parts[0]), float(parts[1]), float(parts[2])))
            except ValueError:
                continue
    if size is None or len(data) != size ** 3:
        return None
    arr = np.array(data, dtype=np.float32).reshape(size, size, size, 3)
    # Re-axis so the first index is R, second G, third B (the .cube convention puts R first in the flat order).
    # Standard .cube ordering: triplets vary as R fastest, then G, then B. So a reshape into (B, G, R, 3)
    # and transpose to (R, G, B, 3) gives us [r, g, b] indexing.
    arr = arr.transpose(2, 1, 0, 3).copy()
    result = (arr, domain_min, domain_max)
    if len(_LUT_CACHE) > 6:
        _LUT_CACHE.pop(next(iter(_LUT_CACHE)))
    _LUT_CACHE[path_s] = result
    return result


def apply_lut(
    rgb: np.ndarray,
    lut: np.ndarray,
    domain_min: tuple[float, float, float] = (0.0, 0.0, 0.0),
    domain_max: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> np.ndarray:
    """Apply a 3D LUT to RGB float [0,1] via trilinear interpolation. Returns float [0,1]."""
    S = lut.shape[0]
    dmin = np.array(domain_min, dtype=np.float32)
    dmax = np.array(domain_max, dtype=np.float32)
    domain = np.maximum(dmax - dmin, 1e-6)
    # Map input to [0, S-1]
    norm = (np.clip(rgb, dmin, dmax) - dmin) / domain
    r = norm[..., 0] * (S - 1)
    g = norm[..., 1] * (S - 1)
    b = norm[..., 2] * (S - 1)
    r0 = np.floor(r).astype(np.int32).clip(0, S - 2)
    g0 = np.floor(g).astype(np.int32).clip(0, S - 2)
    b0 = np.floor(b).astype(np.int32).clip(0, S - 2)
    r1, g1, b1 = r0 + 1, g0 + 1, b0 + 1
    fr = (r - r0)[..., None]
    fg = (g - g0)[..., None]
    fb = (b - b0)[..., None]
    c000 = lut[r0, g0, b0]
    c100 = lut[r1, g0, b0]
    c010 = lut[r0, g1, b0]
    c110 = lut[r1, g1, b0]
    c001 = lut[r0, g0, b1]
    c101 = lut[r1, g0, b1]
    c011 = lut[r0, g1, b1]
    c111 = lut[r1, g1, b1]
    c00 = c000 * (1 - fr) + c100 * fr
    c01 = c001 * (1 - fr) + c101 * fr
    c10 = c010 * (1 - fr) + c110 * fr
    c11 = c011 * (1 - fr) + c111 * fr
    c0 = c00 * (1 - fg) + c10 * fg
    c1 = c01 * (1 - fg) + c11 * fg
    return c0 * (1 - fb) + c1 * fb
