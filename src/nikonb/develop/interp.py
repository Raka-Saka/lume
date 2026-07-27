from __future__ import annotations

import numpy as np


def pchip(x_query: np.ndarray, x_pts: np.ndarray, y_pts: np.ndarray) -> np.ndarray:
    """Monotonic cubic Hermite (PCHIP) interpolation in pure numpy.

    Same algorithm as scipy.interpolate.PchipInterpolator — preserves monotonicity
    between control points so tone curves never oscillate.
    """
    x_pts = np.asarray(x_pts, dtype=np.float64)
    y_pts = np.asarray(y_pts, dtype=np.float64)
    n = len(x_pts)
    if n < 2:
        return np.full_like(x_query, y_pts[0] if n == 1 else 0.0)
    if n == 2:
        return np.interp(x_query, x_pts, y_pts).astype(np.float32)

    h = np.diff(x_pts)
    d = np.diff(y_pts) / h

    m = np.zeros(n, dtype=np.float64)
    m[0] = d[0]
    m[-1] = d[-1]
    for k in range(1, n - 1):
        if d[k - 1] * d[k] <= 0:
            m[k] = 0.0
        else:
            w1 = 2 * h[k] + h[k - 1]
            w2 = h[k] + 2 * h[k - 1]
            m[k] = (w1 + w2) / (w1 / d[k - 1] + w2 / d[k])

    xq = np.asarray(x_query, dtype=np.float64)
    out = np.empty_like(xq)
    idx = np.clip(np.searchsorted(x_pts, xq, side="right") - 1, 0, n - 2)
    for k in range(n - 1):
        mask = idx == k
        if not mask.any():
            continue
        t = (xq[mask] - x_pts[k]) / h[k]
        h00 = 2 * t**3 - 3 * t**2 + 1
        h10 = t**3 - 2 * t**2 + t
        h01 = -2 * t**3 + 3 * t**2
        h11 = t**3 - t**2
        out[mask] = (
            h00 * y_pts[k]
            + h10 * h[k] * m[k]
            + h01 * y_pts[k + 1]
            + h11 * h[k] * m[k + 1]
        )
    return out.astype(np.float32)
