from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from .local import BrushMask, GraduatedMask, LocalAdjustment, LocalEdits, RadialMask


def compute_radial_mask(shape: tuple[int, int], mask: RadialMask) -> np.ndarray:
    """Return a HxW float32 mask in [0,1]. 1 inside the ellipse, 0 outside (or vice versa)."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx = mask.cx * w
    cy = mask.cy * h
    rx = max(mask.rx * w, 1.0)
    ry = max(mask.ry * w, 1.0)
    angle = np.radians(mask.angle)
    cos_a = float(np.cos(angle))
    sin_a = float(np.sin(angle))
    dx_w = xx - cx
    dy_w = yy - cy
    dx = dx_w * cos_a + dy_w * sin_a
    dy = -dx_w * sin_a + dy_w * cos_a
    r = np.sqrt((dx / rx) ** 2 + (dy / ry) ** 2)
    feather = max(mask.feather / 100.0, 0.01)
    t = np.clip((1.0 - r) / feather, 0, 1)
    m = (t * t * (3.0 - 2.0 * t)).astype(np.float32)
    if mask.inverted:
        m = 1.0 - m
    return m


def compute_brush_mask(shape: tuple[int, int], mask: BrushMask) -> np.ndarray:
    """Rasterize brush strokes into a HxW mask in [0,1]."""
    h, w = shape
    out = np.zeros((h, w), dtype=np.float32)
    for stroke in mask.strokes:
        if not stroke.points:
            continue
        radius_px = max(stroke.radius * w, 1.0)
        # Densify the stroke: insert intermediate points so painting feels continuous.
        pts: list[tuple[float, float]] = []
        last: tuple[float, float] | None = None
        spacing = max(radius_px * 0.25, 1.0)
        for pn in stroke.points:
            x = float(pn[0]) * w
            y = float(pn[1]) * h
            if last is None:
                pts.append((x, y))
            else:
                dx, dy = x - last[0], y - last[1]
                dist = (dx * dx + dy * dy) ** 0.5
                if dist > spacing:
                    n = int(dist / spacing)
                    for i in range(1, n + 1):
                        t = i / (n + 1)
                        pts.append((last[0] + dx * t, last[1] + dy * t))
                pts.append((x, y))
            last = (x, y)
        r_int = int(radius_px) + 2
        soft = radius_px * (1.0 - stroke.hardness / 100.0)
        for x, y in pts:
            x0 = max(0, int(x - r_int))
            y0 = max(0, int(y - r_int))
            x1 = min(w, int(x + r_int) + 1)
            y1 = min(h, int(y + r_int) + 1)
            if x1 <= x0 or y1 <= y0:
                continue
            yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
            dist = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
            if soft < 1.0:
                alpha = (dist <= radius_px).astype(np.float32)
            else:
                t = np.clip((radius_px - dist) / soft, 0, 1)
                alpha = (t * t * (3 - 2 * t)).astype(np.float32)
            patch = out[y0:y1, x0:x1]
            if stroke.erase:
                np.multiply(patch, 1.0 - alpha, out=patch)
            else:
                np.maximum(patch, alpha, out=patch)
    if mask.inverted:
        out = 1.0 - out
    return out


def compute_graduated_mask(shape: tuple[int, int], mask: GraduatedMask) -> np.ndarray:
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    x1, y1 = mask.x1 * w, mask.y1 * h
    x2, y2 = mask.x2 * w, mask.y2 * h
    dx, dy = x2 - x1, y2 - y1
    length_sq = dx * dx + dy * dy
    if length_sq < 1.0:
        return np.zeros((h, w), dtype=np.float32)
    t = ((xx - x1) * dx + (yy - y1) * dy) / length_sq
    t = np.clip(t, 0.0, 1.0)
    m = (t * t * (3.0 - 2.0 * t)).astype(np.float32)
    if mask.inverted:
        m = 1.0 - m
    return m


def apply_local_edits_to_linear(linear: np.ndarray, edits: LocalEdits) -> np.ndarray:
    """Apply local edits to a linear-RGB image. Returns linear-RGB."""
    rgb = linear.astype(np.float32, copy=True)

    if edits.exposure != 0:
        rgb *= float(2.0 ** edits.exposure)

    if edits.temp != 0:
        f = edits.temp / 100.0 * 0.20
        rgb[..., 0] *= 1.0 + f
        rgb[..., 2] *= 1.0 - f
    if edits.tint != 0:
        f = edits.tint / 100.0 * 0.20
        if f > 0:
            rgb[..., 0] *= 1.0 + f * 0.5
            rgb[..., 2] *= 1.0 + f * 0.5
        else:
            rgb[..., 1] *= 1.0 + f

    # Tone region adjustments (perceptual lum)
    lum_lin = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lum_p = np.sqrt(np.maximum(lum_lin, 0.0))
    if edits.highlights != 0:
        m = np.clip((lum_p - 0.5) * 2.0, 0, 1)[..., None]
        rgb = rgb * (1.0 + (edits.highlights / 100.0) * 0.6 * m)
    if edits.shadows != 0:
        m = np.clip((0.5 - lum_p) * 2.0, 0, 1)[..., None]
        rgb = rgb * (1.0 + (edits.shadows / 100.0) * 0.7 * m)
    if edits.whites != 0:
        m = np.clip((lum_p - 0.75) / 0.25, 0, 1)[..., None]
        rgb = rgb * (1.0 + (edits.whites / 100.0) * 0.5 * m)
    if edits.blacks != 0:
        m = np.clip((0.25 - lum_p) / 0.25, 0, 1)[..., None]
        rgb = rgb + (edits.blacks / 100.0) * 0.15 * m

    if edits.contrast != 0:
        f = edits.contrast / 100.0
        rgb = (rgb - 0.5) * (1.0 + f) + 0.5

    rgb = np.clip(rgb, 0.0, None)

    if edits.clarity != 0 or edits.dehaze != 0:
        rgb = _local_contrast(rgb, clarity=edits.clarity, dehaze=edits.dehaze)

    if edits.saturation != 0:
        gray = (
            0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
        )[..., None]
        rgb = gray + (rgb - gray) * (1.0 + edits.saturation / 100.0)

    return np.clip(rgb, 0.0, 1.0)


def _local_contrast(rgb: np.ndarray, *, clarity: float, dehaze: float) -> np.ndarray:
    img8 = (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
    pil = Image.fromarray(img8)
    out = rgb.copy()
    if clarity != 0:
        radius = 18 if rgb.shape[0] > 800 else 10
        blurred = (
            np.asarray(pil.filter(ImageFilter.GaussianBlur(radius=radius))).astype(np.float32) / 255.0
        )
        out = np.clip(out + (out - blurred) * (clarity / 100.0) * 0.6, 0, None)
    if dehaze != 0:
        sample = out.reshape(-1, 3)
        floor = np.percentile(sample, 5.0, axis=0).astype(np.float32)
        f = dehaze / 100.0
        if f > 0:
            out = (out - floor * f * 0.6) / max(1.0 - f * 0.5, 0.4)
        else:
            out = out * (1.0 + f * 0.3) + floor * (-f * 0.4)
        out = np.clip(out, 0, None)
    return out


def apply_local_adjustments(
    linear: np.ndarray,
    adjustments: list[LocalAdjustment],
) -> np.ndarray:
    """Apply each local adjustment to a globally-edited linear image, blending via its mask."""
    if not adjustments:
        return linear
    h, w = linear.shape[:2]
    out = linear
    for la in adjustments:
        if la.kind == "radial" and la.radial is not None:
            mask = compute_radial_mask((h, w), la.radial)
        elif la.kind == "graduated" and la.graduated is not None:
            mask = compute_graduated_mask((h, w), la.graduated)
        elif la.kind == "brush" and la.brush is not None:
            mask = compute_brush_mask((h, w), la.brush)
        else:
            continue
        if float(mask.max()) < 0.001:
            continue
        modified = apply_local_edits_to_linear(out, la.edits)
        m = mask[..., None]
        out = out * (1.0 - m) + modified * m
    return np.clip(out, 0.0, None)
