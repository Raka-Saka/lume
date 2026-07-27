from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

import numpy as np
import rawpy
from PIL import Image, ImageFilter

from .edits import Edits
from .interp import pchip
from .local_render import apply_local_adjustments
from .lut3d import apply_lut, load_cube
from .presets import WB_PRESETS, kelvin_to_multipliers

_PREVIEW_CACHE: "OrderedDict[tuple[str, int], np.ndarray]" = OrderedDict()
_CACHE_LIMIT = 6


def demosaic_linear(raw_path: Path, max_dim: int) -> np.ndarray:
    """Decode RAW to linear RGB float32 [0,1]; camera WB applied; resized to max_dim."""
    with rawpy.imread(str(raw_path)) as raw:
        rgb = raw.postprocess(
            output_bps=16,
            no_auto_bright=True,
            use_camera_wb=True,
            gamma=(1, 1),
            output_color=rawpy.ColorSpace.sRGB,
        )
    rgb_f = rgb.astype(np.float32) / 65535.0
    h, w = rgb_f.shape[:2]
    if max(h, w) > max_dim:
        scale = max_dim / max(h, w)
        new_w = max(int(w * scale), 1)
        new_h = max(int(h * scale), 1)
        out = np.empty((new_h, new_w, 3), dtype=np.float32)
        for c in range(3):
            ch = Image.fromarray(rgb_f[..., c], mode="F").resize(
                (new_w, new_h), Image.LANCZOS
            )
            out[..., c] = np.asarray(ch)
        return out
    return rgb_f


def _cache_get(content_hash: str, max_dim: int) -> np.ndarray | None:
    key = (content_hash, max_dim)
    arr = _PREVIEW_CACHE.get(key)
    if arr is not None:
        _PREVIEW_CACHE.move_to_end(key)
    return arr


def _cache_put(content_hash: str, max_dim: int, arr: np.ndarray) -> None:
    _PREVIEW_CACHE[(content_hash, max_dim)] = arr
    while len(_PREVIEW_CACHE) > _CACHE_LIMIT:
        _PREVIEW_CACHE.popitem(last=False)


def get_linear_preview(
    raw_path: Path, content_hash: str, max_dim: int = 1600
) -> np.ndarray:
    linear = _cache_get(content_hash, max_dim)
    if linear is None:
        linear = demosaic_linear(raw_path, max_dim)
        _cache_put(content_hash, max_dim, linear)
    return linear


def render(
    raw_path: Path,
    content_hash: str,
    edits: Edits,
    max_dim: int = 1600,
    *,
    full_quality: bool = False,
) -> np.ndarray:
    """Return developed image as uint8 sRGB HxWx3."""
    linear = get_linear_preview(raw_path, content_hash, max_dim)
    return apply_edits(linear, edits, full_quality=full_quality)


def render_full(raw_path: Path, edits: Edits) -> np.ndarray:
    with rawpy.imread(str(raw_path)) as raw:
        rgb = raw.postprocess(
            output_bps=16,
            no_auto_bright=True,
            use_camera_wb=True,
            gamma=(1, 1),
            output_color=rawpy.ColorSpace.sRGB,
        )
    linear = rgb.astype(np.float32) / 65535.0
    return apply_edits(linear, edits, full_quality=True)


def apply_edits(
    linear: np.ndarray, edits: Edits, *, full_quality: bool = False
) -> np.ndarray:
    rgb = linear.astype(np.float32, copy=True)

    # WB mode + Kelvin
    mults = WB_PRESETS.get(edits.wb_mode)
    if mults is None and edits.wb_mode == "custom":
        mults = kelvin_to_multipliers(edits.wb_kelvin)
    if mults is not None and mults != (1.0, 1.0, 1.0):
        rgb[..., 0] *= mults[0]
        rgb[..., 1] *= mults[1]
        rgb[..., 2] *= mults[2]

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

    # Perceptual luminance for region masks (sqrt approximates a 1/2.2 gamma).
    lum_lin = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lum_p = np.sqrt(np.maximum(lum_lin, 0.0))
    if edits.highlights != 0:
        mask = np.clip((lum_p - 0.5) * 2.0, 0, 1)[..., None]
        rgb = rgb * (1.0 + (edits.highlights / 100.0) * 0.6 * mask)
    if edits.shadows != 0:
        mask = np.clip((0.5 - lum_p) * 2.0, 0, 1)[..., None]
        rgb = rgb * (1.0 + (edits.shadows / 100.0) * 0.7 * mask)
    if edits.whites != 0:
        mask = np.clip((lum_p - 0.75) / 0.25, 0, 1)[..., None]
        rgb = rgb * (1.0 + (edits.whites / 100.0) * 0.5 * mask)
    if edits.blacks != 0:
        mask = np.clip((0.25 - lum_p) / 0.25, 0, 1)[..., None]
        rgb = rgb + (edits.blacks / 100.0) * 0.15 * mask

    if edits.contrast != 0:
        f = edits.contrast / 100.0
        rgb = (rgb - 0.5) * (1.0 + f) + 0.5

    rgb = np.clip(rgb, 0.0, None)

    # Clarity / Texture / Dehaze: local-contrast variants via unsharp on luminance
    if edits.clarity != 0 or edits.texture != 0 or edits.dehaze != 0:
        rgb = _apply_local_contrast(
            rgb,
            clarity=edits.clarity,
            texture=edits.texture,
            dehaze=edits.dehaze,
        )

    # Saturation / Vibrance
    if edits.saturation != 0 or edits.vibrance != 0:
        gray = (
            0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
        )[..., None]
        if edits.saturation != 0:
            rgb = gray + (rgb - gray) * (1.0 + edits.saturation / 100.0)
        if edits.vibrance != 0:
            mx = np.max(rgb, axis=2, keepdims=True)
            mn = np.min(rgb, axis=2, keepdims=True)
            cur_sat = np.clip(mx - mn, 0, 1)
            f = (edits.vibrance / 100.0) * (1.0 - cur_sat)
            rgb = gray + (rgb - gray) * (1.0 + f)

    if any(any(v) for v in edits.hsl.values()):
        rgb = _apply_hsl(np.clip(rgb, 0, 1), edits.hsl)

    if edits.tone_curve and edits.tone_curve != [[0.0, 0.0], [1.0, 1.0]]:
        rgb = _apply_tone_curve(rgb, edits.tone_curve)

    # Per-channel curves (R/G/B) — for cross-process, matte fade, channel mixing
    for ch_idx, ch_pts in (
        (0, edits.tone_curve_r),
        (1, edits.tone_curve_g),
        (2, edits.tone_curve_b),
    ):
        if ch_pts and ch_pts != [[0.0, 0.0], [1.0, 1.0]]:
            rgb[..., ch_idx] = _apply_channel_curve(rgb[..., ch_idx], ch_pts)

    # 3-way Color Grading (after curves, before locals)
    if any((edits.cg_shadow_sat, edits.cg_mid_sat, edits.cg_hi_sat, edits.cg_global_sat,
            edits.cg_shadow_lum, edits.cg_mid_lum, edits.cg_hi_lum)):
        rgb = _apply_color_grading(rgb, edits)

    # Local adjustments: applied to the globally-edited linear image, in original (uncropped) coords.
    if edits.local:
        rgb = apply_local_adjustments(np.clip(rgb, 0.0, None), edits.local)

    rgb = np.clip(rgb, 0.0, 1.0)

    # Baseline contrast curve — approximates a camera's built-in tone curve so an
    # unedited render doesn't look flat next to the camera JPEG. Applied in linear
    # space using perceptual luminance.
    rgb = _apply_baseline_curve(rgb)

    # Encode to sRGB. Vignette, NR, sharpen, grain all run in display space so the
    # visible effect matches perception (linear-space ops get crushed by gamma).
    rgb_srgb = _linear_to_srgb(rgb)

    if edits.vignette_amount != 0:
        rgb_srgb = _apply_vignette(rgb_srgb, edits.vignette_amount, edits.vignette_feather)
    if edits.nr_luminance > 0 or edits.nr_color > 0:
        rgb_srgb = _apply_noise_reduction(rgb_srgb, edits.nr_luminance, edits.nr_color)
    if edits.sharpen_amount > 0:
        rgb_srgb = _apply_sharpen(
            rgb_srgb, edits.sharpen_amount, edits.sharpen_radius
        )
    if edits.grain_amount > 0:
        rgb_srgb = _apply_grain(rgb_srgb, edits.grain_amount, edits.grain_size)

    # Halation in display space — bright reds bleed outward as a soft red glow.
    if edits.halation_amount > 0:
        rgb_srgb = _apply_halation(rgb_srgb, edits.halation_amount, edits.halation_radius)

    # 3D LUT applied last (still in display sRGB-ish space).
    if edits.lut_path and edits.lut_mix > 0:
        loaded = load_cube(edits.lut_path)
        if loaded is not None:
            lut, dmin, dmax = loaded
            graded = apply_lut(rgb_srgb, lut, dmin, dmax)
            mix = edits.lut_mix / 100.0
            rgb_srgb = rgb_srgb * (1.0 - mix) + graded * mix

    rgb_srgb = np.clip(rgb_srgb, 0.0, 1.0)
    out = (rgb_srgb * 255.0 + 0.5).astype(np.uint8)

    # Crop + rotate (in display space, last)
    if edits.rotate:
        out = _apply_rotate(out, edits.rotate)
    if edits.crop:
        out = _apply_crop(out, edits.crop)
    if edits.orientation_quarters:
        out = np.rot90(out, k=-(edits.orientation_quarters % 4)).copy()
    return out


def _apply_baseline_curve(rgb: np.ndarray) -> np.ndarray:
    """Gentle midtone lift + small saturation boost.

    Earlier versions used an S-curve, which crushed shadows and created a
    phantom-vignette effect on photos with natural lens darkening at the edges.
    We now use a monotonic gamma lift that brightens midtones without darkening
    shadows, and a 10% chroma boost to approximate camera-baked colour.
    """
    lum_lin = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lum_p = np.sqrt(np.maximum(lum_lin, 0.0))
    # Gentle gamma lift — power <1 brightens midtones uniformly.
    new_lum_p = np.power(np.clip(lum_p, 0.0, 1.0), 0.92, dtype=np.float32)
    new_lum = new_lum_p * new_lum_p
    safe = np.maximum(lum_lin, 1e-5)
    ratio = (new_lum / safe)[..., None]
    rgb = rgb * ratio
    # Mild chroma boost — cameras typically apply some.
    gray = (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2])[..., None]
    rgb = gray + (rgb - gray) * 1.10
    return np.clip(rgb, 0.0, None)


def _linear_to_srgb(c: np.ndarray) -> np.ndarray:
    a = 0.055
    return np.where(
        c <= 0.0031308,
        12.92 * c,
        (1 + a) * np.power(np.maximum(c, 0.0), 1 / 2.4) - a,
    )


def _apply_channel_curve(channel: np.ndarray, points: list[list[float]]) -> np.ndarray:
    """Apply a PCHIP-smoothed curve to a single channel (HxW float)."""
    pts = sorted(points, key=lambda p: p[0])
    xs = np.array([p[0] for p in pts], dtype=np.float32)
    ys = np.array([p[1] for p in pts], dtype=np.float32)
    lut_x = np.linspace(0.0, 1.0, 1024, dtype=np.float32)
    lut_y = np.clip(pchip(lut_x, xs, ys), 0.0, 1.0)
    return np.interp(np.clip(channel, 0, 1), lut_x, lut_y).astype(np.float32)


def _apply_color_grading(rgb: np.ndarray, edits: Edits) -> np.ndarray:
    """3-way color grading: tint shadows / midtones / highlights with hue+sat, plus per-band luminance.

    Adapted from Lightroom's Color Grading panel. Bands are weighted by perceptual luminance,
    with `cg_balance` shifting the boundary and `cg_blending` controlling overlap.
    """
    out = rgb.copy()
    lum_lin = 0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2]
    lum_p = np.sqrt(np.maximum(lum_lin, 0.0)).astype(np.float32)
    balance = float(edits.cg_balance) / 100.0          # -1..+1
    blending = float(edits.cg_blending) / 100.0        # 0..1
    soft = max(blending, 0.05) * 0.4                   # soft band width
    sh_center = 0.18 + balance * 0.15                  # shadow band center
    hi_center = 0.78 + balance * 0.15                  # highlight band center
    sh_w = np.clip((sh_center + soft - lum_p) / (2 * soft), 0, 1) ** 2
    hi_w = np.clip((lum_p - (hi_center - soft)) / (2 * soft), 0, 1) ** 2
    mid_w = np.clip(1.0 - sh_w - hi_w, 0, 1)

    def _tint(rgb_in, weight, hue_deg, sat_pct, lum_pct, intensity=0.45):
        out_ = rgb_in
        if sat_pct > 0:
            tint = _hue_sat_to_rgb(hue_deg, sat_pct / 100.0)
            # additive tint weighted by the band mask, scaled by sat
            shift = (tint - 0.5)[None, None, :] * (sat_pct / 100.0) * intensity
            out_ = out_ + shift * weight[..., None]
        if lum_pct != 0:
            out_ = out_ * (1.0 + (lum_pct / 100.0) * 0.4 * weight[..., None])
        return out_

    out = _tint(out, sh_w, edits.cg_shadow_hue, edits.cg_shadow_sat, edits.cg_shadow_lum)
    out = _tint(out, mid_w, edits.cg_mid_hue, edits.cg_mid_sat, edits.cg_mid_lum)
    out = _tint(out, hi_w, edits.cg_hi_hue, edits.cg_hi_sat, edits.cg_hi_lum)
    if edits.cg_global_sat > 0:
        full = np.ones_like(sh_w)
        out = _tint(out, full, edits.cg_global_hue, edits.cg_global_sat, 0.0, intensity=0.30)
    return np.clip(out, 0.0, None)


def _hue_sat_to_rgb(hue_deg: float, sat: float) -> np.ndarray:
    """Convert (hue, sat) at value=0.5 to a 3-element RGB float vector in [0,1]."""
    h = (hue_deg % 360.0) / 360.0
    i = int(np.floor(h * 6.0)) % 6
    f = h * 6.0 - np.floor(h * 6.0)
    v = 0.5
    p = v * (1.0 - sat)
    q = v * (1.0 - f * sat)
    t = v * (1.0 - (1.0 - f) * sat)
    if i == 0:
        rgb = (v, t, p)
    elif i == 1:
        rgb = (q, v, p)
    elif i == 2:
        rgb = (p, v, t)
    elif i == 3:
        rgb = (p, q, v)
    elif i == 4:
        rgb = (t, p, v)
    else:
        rgb = (v, p, q)
    return np.array(rgb, dtype=np.float32)


def _apply_halation(rgb_srgb: np.ndarray, amount: float, radius: float) -> np.ndarray:
    """Cinestill-style red glow around bright pixels."""
    if amount <= 0:
        return rgb_srgb
    h, w = rgb_srgb.shape[:2]
    short = min(h, w)
    blur_px = max(2.0, radius * short)
    img8 = (np.clip(rgb_srgb, 0, 1) * 255).astype(np.uint8)
    pil = Image.fromarray(img8)
    blurred = np.asarray(pil.filter(ImageFilter.GaussianBlur(radius=blur_px))).astype(np.float32) / 255.0
    # Bright mask: where any channel is high enough to "burn" into the emulsion
    bright = np.clip((np.maximum.reduce(rgb_srgb, axis=2) - 0.6) / 0.4, 0, 1)
    # Add a red glow proportional to blur and brightness
    intensity = amount / 100.0 * 0.7
    out = rgb_srgb.copy()
    out[..., 0] = np.clip(out[..., 0] + blurred[..., 0] * bright * intensity, 0, 1)
    # A small amount of green too (real halation is mostly red but greens add warmth)
    out[..., 1] = np.clip(out[..., 1] + blurred[..., 1] * bright * intensity * 0.25, 0, 1)
    return out


def _apply_tone_curve(rgb: np.ndarray, points: list[list[float]]) -> np.ndarray:
    pts = sorted(points, key=lambda p: p[0])
    xs = np.array([p[0] for p in pts], dtype=np.float32)
    ys = np.array([p[1] for p in pts], dtype=np.float32)
    # Build a 1024-entry LUT via PCHIP so the curve is smooth between control points.
    lut_x = np.linspace(0.0, 1.0, 1024, dtype=np.float32)
    lut_y = np.clip(pchip(lut_x, xs, ys), 0.0, 1.0)
    lum = (
        0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    ).astype(np.float32)
    new_lum = np.interp(np.clip(lum, 0, 1), lut_x, lut_y).astype(np.float32)
    safe = np.maximum(lum, 1e-5)
    ratio = (new_lum / safe)[..., None]
    return rgb * ratio


_HSL_CENTERS = {
    "red": 0.0, "orange": 30.0, "yellow": 60.0, "green": 120.0,
    "aqua": 180.0, "blue": 240.0, "purple": 280.0, "magenta": 320.0,
}
_HSL_BAND = 30.0


def _apply_hsl(rgb: np.ndarray, hsl: dict[str, list[float]]) -> np.ndarray:
    h, s, v = _rgb_to_hsv(rgb)
    h_deg = h * 360.0
    new_h, new_s, new_v = h.copy(), s.copy(), v.copy()
    for name, (dh, ds, dv) in hsl.items():
        if dh == 0 and ds == 0 and dv == 0:
            continue
        center = _HSL_CENTERS.get(name)
        if center is None:
            continue
        diff = (h_deg - center + 540.0) % 360.0 - 180.0
        weight = np.clip(1.0 - np.abs(diff) / _HSL_BAND, 0, 1)
        if dh:
            new_h = (new_h + (dh / 100.0) * (_HSL_BAND / 360.0) * weight) % 1.0
        if ds:
            new_s = np.clip(new_s * (1.0 + (ds / 100.0) * weight), 0, 1)
        if dv:
            new_v = np.clip(new_v * (1.0 + (dv / 100.0) * weight), 0, 1)
    return _hsv_to_rgb(new_h, new_s, new_v)


def _rgb_to_hsv(rgb: np.ndarray):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.max(rgb, axis=-1)
    mn = np.min(rgb, axis=-1)
    diff = mx - mn
    safe = np.maximum(diff, 1e-7)
    rc = (mx - r) / safe
    gc = (mx - g) / safe
    bc = (mx - b) / safe
    cond_r = (mx == r) & (diff > 1e-7)
    cond_g = (mx == g) & (diff > 1e-7) & ~cond_r
    cond_b = (mx == b) & (diff > 1e-7) & ~cond_r & ~cond_g
    h = np.zeros_like(mx)
    h = np.where(cond_r, bc - gc, h)
    h = np.where(cond_g, 2.0 + rc - bc, h)
    h = np.where(cond_b, 4.0 + gc - rc, h)
    h = (h / 6.0) % 1.0
    s = np.where(mx > 1e-7, diff / np.maximum(mx, 1e-7), 0.0)
    return h.astype(np.float32), s.astype(np.float32), mx.astype(np.float32)


def _hsv_to_rgb(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> np.ndarray:
    i = np.floor(h * 6.0).astype(np.int32) % 6
    f = h * 6.0 - np.floor(h * 6.0)
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    out = np.zeros(h.shape + (3,), dtype=np.float32)
    masks = [
        (i == 0, (v, t, p)), (i == 1, (q, v, p)), (i == 2, (p, v, t)),
        (i == 3, (p, q, v)), (i == 4, (t, p, v)), (i == 5, (v, p, q)),
    ]
    for sel, (cr, cg, cb) in masks:
        out[..., 0] = np.where(sel, cr, out[..., 0])
        out[..., 1] = np.where(sel, cg, out[..., 1])
        out[..., 2] = np.where(sel, cb, out[..., 2])
    return out


def _apply_local_contrast(
    rgb: np.ndarray, *, clarity: float, texture: float, dehaze: float
) -> np.ndarray:
    """Mid-tone local contrast: clarity uses a wide blur, texture a tight one, dehaze adds saturation+contrast in haze regions."""
    img8 = (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
    pil = Image.fromarray(img8)
    out = rgb.copy()

    if clarity != 0:
        radius = 30 if rgb.shape[0] > 800 else 15
        blurred = np.asarray(pil.filter(ImageFilter.GaussianBlur(radius=radius))).astype(np.float32) / 255.0
        out = np.clip(out + (out - blurred) * (clarity / 100.0) * 0.6, 0, None)
    if texture != 0:
        blurred = np.asarray(pil.filter(ImageFilter.GaussianBlur(radius=2))).astype(np.float32) / 255.0
        out = np.clip(out + (out - blurred) * (texture / 100.0) * 0.5, 0, None)
    if dehaze != 0:
        # Crude dehaze: subtract per-channel "haze floor" estimated as 5th percentile, then boost contrast.
        sample = out.reshape(-1, 3)
        floor = np.percentile(sample, 5.0, axis=0).astype(np.float32)
        f = dehaze / 100.0
        if f > 0:
            out = (out - floor * f * 0.6) / max(1.0 - f * 0.5, 0.4)
            gray = (0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2])[..., None]
            out = gray + (out - gray) * (1.0 + f * 0.4)
        else:
            out = out * (1.0 + f * 0.3) + floor * (-f * 0.4)
        out = np.clip(out, 0, None)
    return out


def _apply_vignette(rgb: np.ndarray, amount: float, feather: float) -> np.ndarray:
    """Apply vignette in display space. Negative amount darkens corners, positive brightens."""
    h, w = rgb.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w / 2.0, h / 2.0
    r_max = np.hypot(cx, cy)
    r = np.hypot(xx - cx, yy - cy) / r_max
    feather = max(0.05, feather / 100.0)
    edge = max(0.05, 1.0 - feather)
    # Smoothstep falloff from edge → 1
    t = np.clip((r - edge) / max(feather, 1e-3), 0, 1)
    mask = t * t * (3.0 - 2.0 * t)
    factor = 1.0 + (amount / 100.0) * 0.9 * mask
    return np.clip(rgb * factor[..., None], 0, 1)


def _apply_noise_reduction(rgb: np.ndarray, lum_amount: float, color_amount: float) -> np.ndarray:
    if lum_amount <= 0 and color_amount <= 0:
        return rgb
    img8 = (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
    pil = Image.fromarray(img8)
    out = np.asarray(pil).astype(np.float32) / 255.0

    if lum_amount > 0:
        radius = 0.5 + (lum_amount / 100.0) * 1.5
        blurred = np.asarray(
            pil.filter(ImageFilter.GaussianBlur(radius=radius))
        ).astype(np.float32) / 255.0
        # Preserve edges via simple high-pass blend
        edge = np.abs(out - blurred).max(axis=2, keepdims=True)
        edge_mask = np.clip(1.0 - edge * 6.0, 0, 1)
        f = lum_amount / 100.0
        out = out * (1 - f * edge_mask) + blurred * (f * edge_mask)
    if color_amount > 0:
        # Color NR: blur chroma only (keep luminance sharp)
        radius = 1.0 + (color_amount / 100.0) * 3.0
        blurred = np.asarray(
            pil.filter(ImageFilter.GaussianBlur(radius=radius))
        ).astype(np.float32) / 255.0
        lum = (0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2])[..., None]
        lum_blur = (0.2126 * blurred[..., 0] + 0.7152 * blurred[..., 1] + 0.0722 * blurred[..., 2])[..., None]
        chroma = out - lum
        chroma_blur = blurred - lum_blur
        f = color_amount / 100.0
        out = lum + chroma * (1 - f) + chroma_blur * f
    return np.clip(out, 0, 1)


def _apply_sharpen(rgb: np.ndarray, amount: float, radius: float) -> np.ndarray:
    img8 = (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
    pil = Image.fromarray(img8)
    sharp = pil.filter(
        ImageFilter.UnsharpMask(
            radius=max(0.3, float(radius)),
            percent=int(amount * 2),
            threshold=2,
        )
    )
    return np.asarray(sharp).astype(np.float32) / 255.0


def _apply_grain(rgb: np.ndarray, amount: float, size: float) -> np.ndarray:
    h, w = rgb.shape[:2]
    grain_scale = max(0.5, size / 25.0)
    gh, gw = max(1, int(h / grain_scale)), max(1, int(w / grain_scale))
    rng = np.random.default_rng(42)
    noise = rng.standard_normal((gh, gw)).astype(np.float32)
    if (gh, gw) != (h, w):
        noise_img = Image.fromarray(
            ((noise - noise.min()) / (noise.max() - noise.min() + 1e-7) * 255).astype(np.uint8)
        )
        noise_img = noise_img.resize((w, h), Image.BILINEAR)
        noise = np.asarray(noise_img).astype(np.float32) / 255.0 * 2 - 1
    # Stronger ramp so 50 is clearly grainy, 100 is heavy.
    f = amount / 100.0 * 0.18
    # Weight grain by luminance so it sits in midtones (Lightroom-like).
    lum = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    weight = 4.0 * lum * (1.0 - lum)  # 0 at extremes, 1 at midgray
    return np.clip(rgb + noise[..., None] * f * weight[..., None], 0, 1)


def _apply_rotate(rgb: np.ndarray, degrees: float) -> np.ndarray:
    if abs(degrees) < 1e-3:
        return rgb
    pil = Image.fromarray(rgb)
    rot = pil.rotate(-degrees, resample=Image.BILINEAR, expand=False)
    return np.asarray(rot)


def _apply_crop(rgb: np.ndarray, crop: list[float]) -> np.ndarray:
    h, w = rgb.shape[:2]
    x1 = int(np.clip(crop[0], 0, 1) * w)
    y1 = int(np.clip(crop[1], 0, 1) * h)
    x2 = int(np.clip(crop[2], 0, 1) * w)
    y2 = int(np.clip(crop[3], 0, 1) * h)
    if x2 <= x1 or y2 <= y1:
        return rgb
    return rgb[y1:y2, x1:x2]


def to_qimage(rgb_uint8: np.ndarray):
    from PySide6.QtGui import QImage

    h, w, _ = rgb_uint8.shape
    contig = np.ascontiguousarray(rgb_uint8)
    qimg = QImage(bytes(contig.data), w, h, 3 * w, QImage.Format_RGB888)
    return qimg.copy()


def compute_histogram(rgb_uint8: np.ndarray, bins: int = 256) -> dict[str, np.ndarray]:
    """Per-channel + luminance histogram."""
    out: dict[str, np.ndarray] = {}
    for i, ch in enumerate(("r", "g", "b")):
        hist, _ = np.histogram(rgb_uint8[..., i], bins=bins, range=(0, 256))
        out[ch] = hist
    lum = (
        0.2126 * rgb_uint8[..., 0]
        + 0.7152 * rgb_uint8[..., 1]
        + 0.0722 * rgb_uint8[..., 2]
    )
    hist, _ = np.histogram(lum, bins=bins, range=(0, 256))
    out["lum"] = hist
    return out
