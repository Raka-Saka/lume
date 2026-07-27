from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..compose.layers import Composition
from ..compose.render import composite as composite_layers
from ..develop.edits import Edits
from ..develop.render import render_full
from .presets import Preset


def crop_to_aspect(rgb: np.ndarray, aspect: tuple[int, int]) -> np.ndarray:
    h, w = rgb.shape[:2]
    aw, ah = aspect
    target_ratio = aw / ah
    cur_ratio = w / h
    if cur_ratio > target_ratio:
        new_w = int(round(h * target_ratio))
        x0 = (w - new_w) // 2
        return rgb[:, x0 : x0 + new_w]
    new_h = int(round(w / target_ratio))
    y0 = (h - new_h) // 2
    return rgb[y0 : y0 + new_h, :]


def resize_long_edge(rgb: np.ndarray, long_edge: int) -> np.ndarray:
    h, w = rgb.shape[:2]
    if max(h, w) <= long_edge:
        return rgb
    scale = long_edge / max(h, w)
    new_w, new_h = max(int(round(w * scale)), 1), max(int(round(h * scale)), 1)
    img = Image.fromarray(rgb).resize((new_w, new_h), Image.LANCZOS)
    return np.asarray(img)


def output_sharpen(rgb: np.ndarray, amount: int = 50) -> np.ndarray:
    if amount <= 0:
        return rgb
    pil = Image.fromarray(rgb)
    sharp = pil.filter(
        ImageFilter.UnsharpMask(radius=0.6, percent=amount, threshold=0)
    )
    return np.asarray(sharp)


_WATERMARK_POS = {
    "bottom-right": "br",
    "bottom-left": "bl",
    "top-right": "tr",
    "top-left": "tl",
    "center": "c",
}


def apply_watermark(
    rgb: np.ndarray,
    text: str,
    *,
    position: str = "bottom-right",
    opacity: float = 0.7,
    relative_size: float = 0.025,
) -> np.ndarray:
    if not text:
        return rgb
    pil = Image.fromarray(rgb).convert("RGBA")
    overlay = Image.new("RGBA", pil.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_size = max(12, int(min(pil.size) * relative_size))
    font = None
    for candidate in ("arial.ttf", "Arial.ttf", "DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"):
        try:
            font = ImageFont.truetype(candidate, font_size)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    margin = max(8, font_size // 2)
    pos = _WATERMARK_POS.get(position, "br")
    if pos == "br":
        xy = (pil.size[0] - tw - margin, pil.size[1] - th - margin)
    elif pos == "bl":
        xy = (margin, pil.size[1] - th - margin)
    elif pos == "tr":
        xy = (pil.size[0] - tw - margin, margin)
    elif pos == "tl":
        xy = (margin, margin)
    else:
        xy = ((pil.size[0] - tw) // 2, (pil.size[1] - th) // 2)
    alpha = int(max(0.0, min(1.0, opacity)) * 255)
    # Drop shadow for legibility
    draw.text((xy[0] + 1, xy[1] + 1), text, font=font, fill=(0, 0, 0, alpha))
    draw.text(xy, text, font=font, fill=(255, 255, 255, alpha))
    composed = Image.alpha_composite(pil, overlay).convert("RGB")
    return np.asarray(composed)


_PROFILE_TAGS = {
    "sRGB": "sRGB IEC61966-2.1",
    "Display P3": "Display P3",
    "Adobe RGB": "Adobe RGB (1998)",
}


def export_one(
    raw_path: Path,
    edits: Edits,
    preset: Preset,
    out_path: Path,
    *,
    quality: int = 92,
    output_sharpen_amount: int = 0,
    watermark: str = "",
    watermark_position: str = "bottom-right",
    watermark_opacity: float = 0.7,
    color_space: str = "sRGB",
    composition: Composition | None = None,
) -> Path:
    rgb = render_full(raw_path, edits)  # already includes any develop crop
    if preset.aspect is not None:
        rgb = crop_to_aspect(rgb, preset.aspect)
    if preset.long_edge is not None:
        rgb = resize_long_edge(rgb, preset.long_edge)
    # Compose layers are sized against the final output, so apply after resize.
    if composition is not None and not composition.is_empty():
        rgb = composite_layers(rgb, composition)
    if output_sharpen_amount > 0:
        rgb = output_sharpen(rgb, output_sharpen_amount)
    if watermark:
        rgb = apply_watermark(
            rgb,
            watermark,
            position=watermark_position,
            opacity=watermark_opacity,
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil = Image.fromarray(rgb)
    save_kwargs = dict(
        format="JPEG",
        quality=quality,
        subsampling=1,
        optimize=True,
        progressive=True,
    )
    # Embed an ICC tag-name as comment so software opening this file can know the intent.
    # We don't ship full ICC profiles here; the pixel values are written assuming sRGB transfer.
    save_kwargs["comment"] = f"ColorSpace: {_PROFILE_TAGS.get(color_space, 'sRGB IEC61966-2.1')}"
    pil.save(out_path, **save_kwargs)
    return out_path


def write_caption_files(
    out_path: Path,
    caption: str | None,
    alt_text: str | None,
    hashtags: str | None,
) -> None:
    if not any([caption, alt_text, hashtags]):
        return
    caption_path = out_path.with_suffix(out_path.suffix + ".caption.txt")
    parts: list[str] = []
    if caption:
        parts.append(caption.strip())
    if hashtags:
        parts.append("")
        parts.append(hashtags.strip())
    if alt_text:
        parts.append("")
        parts.append("--- alt text ---")
        parts.append(alt_text.strip())
    caption_path.write_text("\n".join(parts), encoding="utf-8")


def default_filename(stem: str, preset: Preset) -> str:
    return f"{stem}_{preset.platform}.jpg"
