from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields

from .local import LocalAdjustment, deserialize_locals, serialize_locals

HSL_COLORS = ("red", "orange", "yellow", "green", "aqua", "blue", "purple", "magenta")


@dataclass
class Edits:
    # Tone
    exposure: float = 0.0
    contrast: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    whites: float = 0.0
    blacks: float = 0.0
    # White balance
    wb_mode: str = "as_shot"  # as_shot | auto | daylight | cloudy | shade | tungsten | fluorescent | flash | custom
    wb_kelvin: float = 5500.0  # used when wb_mode == 'custom'
    temp: float = 0.0   # extra warm/cool shift on top of mode
    tint: float = 0.0   # extra green/magenta shift
    # Presence / detail
    clarity: float = 0.0
    dehaze: float = 0.0
    texture: float = 0.0
    sharpen_amount: float = 0.0   # 0..150
    sharpen_radius: float = 1.0   # 0.5..3.0 px
    nr_luminance: float = 0.0     # 0..100
    nr_color: float = 0.0         # 0..100
    # Color
    saturation: float = 0.0
    vibrance: float = 0.0
    # Effects
    vignette_amount: float = 0.0  # -100..+100
    vignette_feather: float = 50.0  # 0..100
    grain_amount: float = 0.0     # 0..100
    grain_size: float = 25.0      # 0..100
    # Curve + HSL
    tone_curve: list[list[float]] = field(
        default_factory=lambda: [[0.0, 0.0], [1.0, 1.0]]
    )
    hsl: dict[str, list[float]] = field(
        default_factory=lambda: {c: [0.0, 0.0, 0.0] for c in HSL_COLORS}
    )
    # Per-channel tone curves (R, G, B) — applied alongside the luminance tone_curve above.
    tone_curve_r: list[list[float]] = field(
        default_factory=lambda: [[0.0, 0.0], [1.0, 1.0]]
    )
    tone_curve_g: list[list[float]] = field(
        default_factory=lambda: [[0.0, 0.0], [1.0, 1.0]]
    )
    tone_curve_b: list[list[float]] = field(
        default_factory=lambda: [[0.0, 0.0], [1.0, 1.0]]
    )
    # 3-way Color Grading (Lightroom-style). hue 0..360, sat 0..100, lum -100..100.
    # blend 0..100 controls overlap of the 3 bands; balance -100..100 shifts the shadow/highlight boundary.
    cg_shadow_hue: float = 0.0
    cg_shadow_sat: float = 0.0
    cg_shadow_lum: float = 0.0
    cg_mid_hue: float = 0.0
    cg_mid_sat: float = 0.0
    cg_mid_lum: float = 0.0
    cg_hi_hue: float = 0.0
    cg_hi_sat: float = 0.0
    cg_hi_lum: float = 0.0
    cg_global_hue: float = 0.0
    cg_global_sat: float = 0.0
    cg_blending: float = 50.0
    cg_balance: float = 0.0
    # Halation (Cinestill-style red glow around bright areas), 0..100
    halation_amount: float = 0.0
    halation_radius: float = 0.04   # fraction of image short side
    # 3D LUT file path (None or '' = no LUT). Mix is 0..100 fraction of LUT effect.
    lut_path: str = ""
    lut_mix: float = 100.0
    # Crop: normalized [x1, y1, x2, y2] in 0..1, or None for no crop. Rotation in degrees.
    crop: list[float] | None = None
    rotate: float = 0.0   # -45..+45 degrees of straighten (fine rotation)
    orientation_quarters: int = 0   # 0/1/2/3 quarter-turns CW (manual orientation override)
    # Local adjustments: list of masked sub-edits
    local: list[LocalAdjustment] = field(default_factory=list)

    def to_json(self) -> str:
        d = asdict(self)
        d["local"] = serialize_locals(self.local)
        return json.dumps(d)

    @classmethod
    def from_json(cls, s: str | None) -> "Edits":
        if not s:
            return cls()
        try:
            data = json.loads(s)
        except Exception:
            return cls()
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict) -> "Edits":
        e = cls()
        names = {f.name for f in fields(cls)}
        for k, v in data.items():
            if k == "local":
                e.local = deserialize_locals(v)
            elif k in names:
                setattr(e, k, v)
        for c in HSL_COLORS:
            e.hsl.setdefault(c, [0.0, 0.0, 0.0])
        return e

    def is_default(self) -> bool:
        return asdict(self) == asdict(Edits())

    def copy(self) -> "Edits":
        return Edits.from_json(self.to_json())
