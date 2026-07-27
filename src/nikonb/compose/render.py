from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .layers import Composition, Layer

_FONT_CACHE: dict[tuple[str, int, bool, bool], ImageFont.FreeTypeFont] = {}


def _load_font(size_px: int, bold: bool, italic: bool) -> ImageFont.FreeTypeFont:
    key = ("default", size_px, bold, italic)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    candidates: list[str] = []
    if bold and italic:
        candidates += ["arialbi.ttf", "Arial Bold Italic.ttf", "DejaVuSans-BoldOblique.ttf"]
    elif bold:
        candidates += ["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"]
    elif italic:
        candidates += ["ariali.ttf", "Arial Italic.ttf", "DejaVuSans-Oblique.ttf"]
    else:
        candidates += ["arial.ttf", "Arial.ttf", "DejaVuSans.ttf"]
    candidates += ["C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/Arial.ttf"]
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont | None = None
    for c in candidates:
        try:
            font = ImageFont.truetype(c, size_px)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font  # type: ignore
    return font  # type: ignore


def _rasterize_text(layer: Layer, size: tuple[int, int]) -> Image.Image:
    """Render a text layer onto a fully-transparent canvas the size of the image."""
    w, h = size
    short = min(w, h)
    tp = layer.text
    if tp is None:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    font_size = max(8, int(round(tp.font_size * short)))
    font = _load_font(font_size, tp.bold, tp.italic)
    # Measure
    dummy = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dummy)
    try:
        bbox = dd.textbbox((0, 0), tp.text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        off_x, off_y = -bbox[0], -bbox[1]
    except Exception:
        tw, th = dd.textsize(tp.text, font=font)  # type: ignore
        off_x, off_y = 0, 0
    # Draw text on its own canvas
    margin = max(2, int(tp.stroke_width * short)) + 4
    local = Image.new("RGBA", (tw + 2 * margin, th + 2 * margin), (0, 0, 0, 0))
    ld = ImageDraw.Draw(local)
    fill = (tp.color[0], tp.color[1], tp.color[2], 255)
    pos = (margin + off_x, margin + off_y)
    if tp.stroke_width > 0:
        sc = tp.stroke_color
        stroke = max(1, int(round(tp.stroke_width * short)))
        ld.text(pos, tp.text, font=font, fill=fill,
                stroke_width=stroke, stroke_fill=(sc[0], sc[1], sc[2], 255))
    else:
        ld.text(pos, tp.text, font=font, fill=fill)
    if tp.rotation != 0:
        local = local.rotate(-tp.rotation, resample=Image.BILINEAR, expand=True)
    # Composite onto full-size canvas at (cx, cy)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = int(round(tp.x * w))
    cy = int(round(tp.y * h))
    paste_x = cx - local.width // 2
    paste_y = cy - local.height // 2
    canvas.alpha_composite(local, dest=(paste_x, paste_y))
    return canvas


def _rasterize_rect(layer: Layer, size: tuple[int, int]) -> Image.Image:
    w, h = size
    rp = layer.rect
    if rp is None:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rw = max(1, int(round(rp.w * w)))
    rh = max(1, int(round(rp.h * h)))
    margin = max(2, int(rp.stroke_width * min(w, h))) + 4
    local = Image.new("RGBA", (rw + 2 * margin, rh + 2 * margin), (0, 0, 0, 0))
    ld = ImageDraw.Draw(local)
    fill = None
    if rp.fill_color is not None:
        fill = (rp.fill_color[0], rp.fill_color[1], rp.fill_color[2], 255)
    stroke = None
    if rp.stroke_color is not None:
        stroke = (rp.stroke_color[0], rp.stroke_color[1], rp.stroke_color[2], 255)
    stroke_w = max(1, int(round(rp.stroke_width * min(w, h)))) if rp.stroke_color else 0
    radius_px = max(0, int(round(rp.corner_radius * min(rw, rh) / 2)))
    rect_box = (margin, margin, margin + rw, margin + rh)
    if radius_px > 0:
        ld.rounded_rectangle(rect_box, radius=radius_px, fill=fill, outline=stroke, width=stroke_w)
    else:
        ld.rectangle(rect_box, fill=fill, outline=stroke, width=stroke_w)
    if rp.rotation != 0:
        local = local.rotate(-rp.rotation, resample=Image.BILINEAR, expand=True)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = int(round(rp.x * w))
    cy = int(round(rp.y * h))
    canvas.alpha_composite(local, dest=(cx - local.width // 2, cy - local.height // 2))
    return canvas


def _rasterize_ellipse(layer: Layer, size: tuple[int, int]) -> Image.Image:
    w, h = size
    ep = layer.ellipse
    if ep is None:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ew = max(1, int(round(ep.w * w)))
    eh = max(1, int(round(ep.h * h)))
    margin = max(2, int(ep.stroke_width * min(w, h))) + 4
    local = Image.new("RGBA", (ew + 2 * margin, eh + 2 * margin), (0, 0, 0, 0))
    ld = ImageDraw.Draw(local)
    fill = None
    if ep.fill_color is not None:
        fill = (ep.fill_color[0], ep.fill_color[1], ep.fill_color[2], 255)
    stroke = None
    if ep.stroke_color is not None:
        stroke = (ep.stroke_color[0], ep.stroke_color[1], ep.stroke_color[2], 255)
    stroke_w = max(1, int(round(ep.stroke_width * min(w, h)))) if ep.stroke_color else 0
    ld.ellipse((margin, margin, margin + ew, margin + eh), fill=fill, outline=stroke, width=stroke_w)
    if ep.rotation != 0:
        local = local.rotate(-ep.rotation, resample=Image.BILINEAR, expand=True)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = int(round(ep.x * w))
    cy = int(round(ep.y * h))
    canvas.alpha_composite(local, dest=(cx - local.width // 2, cy - local.height // 2))
    return canvas


_IMAGE_CACHE: dict[str, Image.Image] = {}


def _load_image_cached(path: str) -> Image.Image | None:
    cached = _IMAGE_CACHE.get(path)
    if cached is not None:
        return cached
    try:
        img = Image.open(path).convert("RGBA")
    except Exception:
        return None
    if len(_IMAGE_CACHE) > 16:
        _IMAGE_CACHE.pop(next(iter(_IMAGE_CACHE)))
    _IMAGE_CACHE[path] = img
    return img


def _rasterize_image(layer: Layer, size: tuple[int, int]) -> Image.Image:
    w, h = size
    ip = layer.image
    if ip is None or not ip.path:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    src = _load_image_cached(ip.path)
    if src is None:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    iw = max(1, int(round(ip.w * w)))
    ih = max(1, int(round(ip.h * h)))
    scaled = src.resize((iw, ih), Image.LANCZOS)
    if ip.rotation != 0:
        scaled = scaled.rotate(-ip.rotation, resample=Image.BILINEAR, expand=True)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cx = int(round(ip.x * w))
    cy = int(round(ip.y * h))
    canvas.alpha_composite(scaled, dest=(cx - scaled.width // 2, cy - scaled.height // 2))
    return canvas


def _rasterize_line(layer: Layer, size: tuple[int, int]) -> Image.Image:
    w, h = size
    lp = layer.line
    if lp is None:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ld = ImageDraw.Draw(canvas)
    wpx = max(1, int(round(lp.width * min(w, h))))
    c = (lp.color[0], lp.color[1], lp.color[2], 255)
    ld.line(
        (int(round(lp.x1 * w)), int(round(lp.y1 * h)),
         int(round(lp.x2 * w)), int(round(lp.y2 * h))),
        fill=c, width=wpx,
    )
    return canvas


def _rasterize(layer: Layer, size: tuple[int, int]) -> Image.Image:
    if layer.kind == "text":
        return _rasterize_text(layer, size)
    if layer.kind == "rect":
        return _rasterize_rect(layer, size)
    if layer.kind == "ellipse":
        return _rasterize_ellipse(layer, size)
    if layer.kind == "line":
        return _rasterize_line(layer, size)
    if layer.kind == "image":
        return _rasterize_image(layer, size)
    return Image.new("RGBA", size, (0, 0, 0, 0))


def _blend(base: np.ndarray, top: np.ndarray, mode: str) -> np.ndarray:
    """base, top: HxWx3 float [0,1]. Returns blended."""
    if mode == "normal":
        return top
    if mode == "multiply":
        return base * top
    if mode == "screen":
        return 1.0 - (1.0 - base) * (1.0 - top)
    if mode == "overlay":
        return np.where(base < 0.5, 2.0 * base * top, 1.0 - 2.0 * (1.0 - base) * (1.0 - top))
    if mode == "soft_light":
        return np.where(
            top < 0.5,
            base - (1.0 - 2.0 * top) * base * (1.0 - base),
            base + (2.0 * top - 1.0) * (np.sqrt(np.clip(base, 0, 1)) - base),
        )
    if mode == "hard_light":
        return np.where(top < 0.5, 2.0 * base * top, 1.0 - 2.0 * (1.0 - base) * (1.0 - top))
    if mode == "darken":
        return np.minimum(base, top)
    if mode == "lighten":
        return np.maximum(base, top)
    if mode == "difference":
        return np.abs(base - top)
    if mode == "add":
        return np.clip(base + top, 0, 1)
    if mode == "subtract":
        return np.clip(base - top, 0, 1)
    return top


def composite(base_rgb: np.ndarray, comp: Composition) -> np.ndarray:
    """Composite the composition's layers onto base_rgb (uint8 HxWx3). Returns uint8."""
    if comp.is_empty():
        return base_rgb
    h, w = base_rgb.shape[:2]
    base_f = base_rgb.astype(np.float32) / 255.0
    out = base_f.copy()
    for layer in comp.layers:
        if not layer.visible:
            continue
        layer_img = _rasterize(layer, (w, h))
        layer_arr = np.asarray(layer_img).astype(np.float32) / 255.0
        layer_rgb = layer_arr[..., :3]
        alpha = layer_arr[..., 3] * (max(0.0, min(100.0, layer.opacity)) / 100.0)
        blended = _blend(out, layer_rgb, layer.blend_mode)
        a = alpha[..., None]
        out = out * (1.0 - a) + blended * a
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)
