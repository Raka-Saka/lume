from __future__ import annotations

import numpy as np

from .edits import Edits


def auto_wb(linear: np.ndarray, edits: Edits) -> Edits:
    """Robust gray-world: trim outlier pixels, then balance per-channel means.

    Returns conservative shifts (clamped to ±50) so a single click never destroys WB.
    """
    sample = linear[::4, ::4].reshape(-1, 3)
    if sample.size == 0:
        return edits
    means = []
    for c in range(3):
        ch = sample[..., c]
        lo, hi = np.percentile(ch, [10.0, 90.0])
        in_band = ch[(ch >= lo) & (ch <= hi)]
        means.append(float(in_band.mean()) if in_band.size else float(ch.mean()))
    means_arr = np.array(means, dtype=np.float64)
    if not np.all(np.isfinite(means_arr)) or np.any(means_arr < 1e-4):
        return edits
    target = float(means_arr.mean())
    r_mult = target / means_arr[0]
    g_mult = target / means_arr[1]
    b_mult = target / means_arr[2]
    out = edits.copy()
    out.temp = float(np.clip((r_mult - b_mult) / (r_mult + b_mult) * 500.0, -50, 50))
    out.tint = float(np.clip((g_mult - 1.0) * -100.0, -50, 50))
    return out


def auto_tone(linear: np.ndarray, edits: Edits) -> Edits:
    """Set exposure / whites / blacks from histogram percentiles in perceptual space."""
    sample = linear[::4, ::4]
    lum_lin = (
        0.2126 * sample[..., 0]
        + 0.7152 * sample[..., 1]
        + 0.0722 * sample[..., 2]
    )
    lum_p = np.sqrt(np.maximum(lum_lin, 0.0)).ravel()
    p1, p50, p99 = np.percentile(lum_p, [1.0, 50.0, 99.0])
    out = edits.copy()
    if p50 > 0.02:
        target = 0.45  # perceptual midgray-ish
        # Each EV ~ doubles linear, ~sqrt(2) in our perceptual proxy
        out.exposure = float(np.clip(np.log2((target / max(p50, 1e-3)) ** 2), -2.0, 2.0))
    if p99 < 0.92:
        out.whites = float(np.clip((0.95 - p99) * 200.0, 0, 60))
    if p1 > 0.06:
        out.blacks = float(np.clip(-(p1 - 0.03) * 200.0, -60, 0))
    return out
