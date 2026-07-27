"""Built-in look presets.

Values are tuned to be *subtle starting points* — the kind you'd build a
real grade on top of. Push harder via the Intensity slider, or stack with
develop adjustments. No content derived from any proprietary preset pack.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .edits import Edits


def _e(**kwargs) -> Edits:
    e = Edits()
    for k, v in kwargs.items():
        setattr(e, k, v)
    return e


# ---- Cinematic ---------------------------------------------------------------

def neutral() -> Edits:
    return Edits()


def bleach_bypass() -> Edits:
    e = _e(saturation=-18, contrast=15, clarity=10, whites=8, blacks=-5)
    e.cg_hi_hue = 30
    e.cg_hi_sat = 10
    return e


def teal_and_orange() -> Edits:
    e = _e(contrast=8, vibrance=8)
    e.cg_shadow_hue = 195
    e.cg_shadow_sat = 22
    e.cg_hi_hue = 28
    e.cg_hi_sat = 24
    e.cg_balance = -5
    return e


def cinematic_noir() -> Edits:
    e = _e(saturation=-40, contrast=18, shadows=-10, highlights=-8, vignette_amount=-15)
    e.cg_shadow_hue = 200
    e.cg_shadow_sat = 12
    e.cg_hi_hue = 35
    e.cg_hi_sat = 6
    e.tone_curve = [[0.0, 0.03], [0.3, 0.26], [0.7, 0.74], [1.0, 0.97]]
    return e


def sunset_warm() -> Edits:
    e = _e(temp=15, tint=3, contrast=5, vibrance=10, shadows=5)
    e.cg_hi_hue = 25
    e.cg_hi_sat = 18
    e.cg_shadow_hue = 210
    e.cg_shadow_sat = 8
    return e


# ---- Film simulations --------------------------------------------------------

def kodak_portra_400() -> Edits:
    """Warm, soft, slightly lifted shadows; gentle on skin tones."""
    e = _e(temp=5, contrast=-3, saturation=-5, vibrance=6, clarity=-3)
    e.tone_curve = [[0.0, 0.03], [0.3, 0.30], [0.7, 0.73], [1.0, 0.97]]
    e.tone_curve_b = [[0.0, 0.03], [0.5, 0.48], [1.0, 0.95]]
    e.cg_hi_hue = 30
    e.cg_hi_sat = 6
    return e


def kodak_tri_x_400() -> Edits:
    """High-contrast B&W with classic photojournalist punch + grain."""
    e = _e(saturation=-100, contrast=18, clarity=12, whites=5, blacks=-8,
           grain_amount=18, grain_size=22)
    e.tone_curve = [[0.0, 0.0], [0.30, 0.22], [0.70, 0.78], [1.0, 1.0]]
    return e


def fuji_velvia_50() -> Edits:
    """Punchy saturated landscapes."""
    e = _e(contrast=12, saturation=10, vibrance=18, clarity=8)
    e.tone_curve = [[0.0, 0.0], [0.3, 0.25], [0.7, 0.78], [1.0, 1.0]]
    e.hsl["green"] = [0, 22, -5]
    e.hsl["red"] = [0, 15, 0]
    e.hsl["blue"] = [0, 12, 0]
    return e


def kodachrome_64() -> Edits:
    """Saturated reds and oranges, deep blues."""
    e = _e(contrast=10, saturation=8, temp=3)
    e.tone_curve = [[0.0, 0.01], [0.3, 0.28], [0.7, 0.75], [1.0, 1.0]]
    e.hsl["red"] = [0, 18, 0]
    e.hsl["orange"] = [0, 15, 0]
    e.hsl["blue"] = [-3, 12, -5]
    e.cg_hi_hue = 35
    e.cg_hi_sat = 5
    return e


def fuji_pro_400h() -> Edits:
    """Pastel highlights, cyan-shifted shadows."""
    e = _e(temp=-2, tint=-2, contrast=-5, saturation=-7, vibrance=5, highlights=-8, shadows=6)
    e.tone_curve = [[0.0, 0.05], [0.4, 0.43], [1.0, 0.96]]
    e.cg_shadow_hue = 195
    e.cg_shadow_sat = 10
    e.cg_hi_hue = 50
    e.cg_hi_sat = 6
    return e


def cinestill_800t() -> Edits:
    """Tungsten-balanced cinema look with red halation."""
    e = _e(temp=8, contrast=5, saturation=5, clarity=5,
           halation_amount=35, grain_amount=12, grain_size=25)
    e.cg_shadow_hue = 220
    e.cg_shadow_sat = 8
    e.cg_hi_hue = 25
    e.cg_hi_sat = 10
    return e


def polaroid_sx70() -> Edits:
    """Faded, soft, slight blue cast — 70s instant film."""
    e = _e(temp=-3, contrast=-6, saturation=-8, vibrance=3, highlights=-12)
    e.tone_curve = [[0.0, 0.08], [0.4, 0.42], [1.0, 0.94]]
    e.cg_shadow_hue = 200
    e.cg_shadow_sat = 12
    e.cg_hi_hue = 50
    e.cg_hi_sat = 5
    return e


def agfa_vista() -> Edits:
    """Warm with a faint green cast."""
    e = _e(temp=6, tint=-5, contrast=3, saturation=5)
    e.tone_curve = [[0.0, 0.02], [0.5, 0.50], [1.0, 0.97]]
    e.cg_hi_hue = 60
    e.cg_hi_sat = 6
    return e


# ---- Mood --------------------------------------------------------------------

def soft_matte() -> Edits:
    e = _e(contrast=-8, shadows=8, highlights=-8, saturation=-5)
    e.tone_curve = [[0.0, 0.06], [0.4, 0.43], [1.0, 0.97]]
    return e


def moody_dark() -> Edits:
    e = _e(exposure=-0.25, contrast=12, shadows=-8, highlights=-15, saturation=-8,
           clarity=8, vignette_amount=-20, vignette_feather=50)
    e.cg_shadow_hue = 230
    e.cg_shadow_sat = 14
    return e


def golden_hour() -> Edits:
    e = _e(temp=12, tint=3, contrast=5, shadows=8, vibrance=10, clarity=6)
    e.cg_hi_hue = 35
    e.cg_hi_sat = 12
    e.cg_shadow_hue = 220
    e.cg_shadow_sat = 6
    return e


def soft_portrait() -> Edits:
    e = _e(contrast=-3, shadows=6, highlights=-5, clarity=-8, texture=-5,
           saturation=-3, vibrance=6)
    e.cg_hi_hue = 30
    e.cg_hi_sat = 6
    return e


def cool_cyan() -> Edits:
    e = _e(temp=-12, contrast=6, saturation=-3)
    e.cg_shadow_hue = 200
    e.cg_shadow_sat = 14
    e.cg_hi_hue = 180
    e.cg_hi_sat = 8
    return e


def vintage_film() -> Edits:
    e = _e(contrast=-5, saturation=-6, temp=10, tint=-3, clarity=-5,
           grain_amount=14, grain_size=30, vignette_amount=-15, vignette_feather=50)
    e.tone_curve = [[0.0, 0.05], [0.5, 0.50], [1.0, 0.96]]
    e.cg_shadow_hue = 30
    e.cg_shadow_sat = 10
    return e


# ---- B&W ---------------------------------------------------------------------

def bw_high_contrast() -> Edits:
    e = _e(saturation=-100, contrast=22, clarity=12, whites=6, blacks=-10)
    e.tone_curve = [[0.0, 0.0], [0.25, 0.20], [0.75, 0.80], [1.0, 1.0]]
    return e


def bw_soft() -> Edits:
    e = _e(saturation=-100, contrast=2, shadows=12, highlights=-10)
    e.tone_curve = [[0.0, 0.04], [0.4, 0.46], [1.0, 0.94]]
    return e


def sepia() -> Edits:
    e = _e(saturation=-100, contrast=5)
    e.cg_shadow_hue = 25
    e.cg_shadow_sat = 22
    e.cg_mid_hue = 30
    e.cg_mid_sat = 20
    e.cg_hi_hue = 40
    e.cg_hi_sat = 15
    return e


def cyanotype() -> Edits:
    """Blueprint-style deep cyan B&W."""
    e = _e(saturation=-100, contrast=8)
    e.cg_shadow_hue = 215
    e.cg_shadow_sat = 32
    e.cg_mid_hue = 210
    e.cg_mid_sat = 25
    e.cg_hi_hue = 200
    e.cg_hi_sat = 15
    return e


# ---- Color / Stylized -------------------------------------------------------

def cross_process() -> Edits:
    e = _e(saturation=8, contrast=10)
    e.tone_curve_r = [[0.0, 0.02], [0.5, 0.50], [1.0, 1.0]]
    e.tone_curve_g = [[0.0, 0.0], [0.5, 0.47], [1.0, 0.97]]
    e.tone_curve_b = [[0.0, 0.10], [0.5, 0.51], [1.0, 0.95]]
    return e


def lomo() -> Edits:
    e = _e(saturation=12, contrast=15, vignette_amount=-30, vignette_feather=45)
    e.cg_shadow_hue = 220
    e.cg_shadow_sat = 15
    e.cg_hi_hue = 30
    e.cg_hi_sat = 14
    return e


def faded_pastel() -> Edits:
    e = _e(contrast=-10, saturation=-14, vibrance=-3, highlights=-8, shadows=8)
    e.tone_curve = [[0.0, 0.08], [0.4, 0.45], [1.0, 0.93]]
    e.cg_hi_hue = 50
    e.cg_hi_sat = 6
    return e


def wedding_pastel() -> Edits:
    e = _e(temp=2, contrast=-5, saturation=-6, vibrance=10, highlights=-6, shadows=10)
    e.tone_curve = [[0.0, 0.04], [0.4, 0.45], [1.0, 0.97]]
    e.cg_hi_hue = 40
    e.cg_hi_sat = 8
    return e


# ---- Registry ----------------------------------------------------------------

@dataclass
class Look:
    name: str
    category: str
    description: str
    factory: Callable[[], Edits]


BUILTIN_LOOKS: list[Look] = [
    # Cinematic
    Look("Neutral",            "Cinematic", "Reset to baseline render.",                neutral),
    Look("Bleach Bypass",      "Cinematic", "Desaturated, contrast-heavy.",             bleach_bypass),
    Look("Teal & Orange",      "Cinematic", "Cool shadows + warm highlights.",          teal_and_orange),
    Look("Cinematic Noir",     "Cinematic", "Detective-movie green-tinted shadows.",    cinematic_noir),
    Look("Sunset Warm",        "Cinematic", "Warm cast for golden-hour feel.",          sunset_warm),
    # Film simulations
    Look("Kodak Portra 400",   "Film",      "Soft, warm, skin-friendly.",               kodak_portra_400),
    Look("Kodak Tri-X 400",    "Film",      "Punchy B&W photojournalism.",              kodak_tri_x_400),
    Look("Fuji Velvia 50",     "Film",      "Saturated landscape film.",                fuji_velvia_50),
    Look("Kodachrome 64",      "Film",      "Saturated reds, deep blues.",              kodachrome_64),
    Look("Fuji Pro 400H",      "Film",      "Pastel highlights, cyan shadows.",         fuji_pro_400h),
    Look("Cinestill 800T",     "Film",      "Tungsten-balanced + red halation.",        cinestill_800t),
    Look("Polaroid SX-70",     "Film",      "Faded instant-film blue cast.",            polaroid_sx70),
    Look("Agfa Vista",         "Film",      "Warm with subtle green cast.",             agfa_vista),
    # Mood
    Look("Soft Matte",         "Mood",      "Lifted blacks, low contrast.",             soft_matte),
    Look("Moody Dark",         "Mood",      "Underexposed, blue shadows, vignette.",    moody_dark),
    Look("Golden Hour",        "Mood",      "Warm + lifted shadows.",                   golden_hour),
    Look("Soft Portrait",      "Mood",      "Low-clarity skin-friendly warmth.",        soft_portrait),
    Look("Cool Cyan",          "Mood",      "Cool, cyan-shadowed.",                     cool_cyan),
    Look("Vintage Film",       "Mood",      "Warm + grain + vignette.",                 vintage_film),
    # B&W
    Look("B&W High Contrast",  "B&W",       "Punchy monochrome.",                       bw_high_contrast),
    Look("B&W Soft",           "B&W",       "Low-contrast monochrome.",                 bw_soft),
    Look("Sepia",              "B&W",       "Warm tonal split monochrome.",             sepia),
    Look("Cyanotype",          "B&W",       "Blueprint-style cyan monochrome.",         cyanotype),
    # Color / Stylized
    Look("Cross-Process",      "Color",     "E-6-in-C-41 chemistry shift.",             cross_process),
    Look("Lomo",               "Color",     "Saturated + heavy vignette.",              lomo),
    Look("Faded Pastel",       "Color",     "Soft, desaturated, lifted.",               faded_pastel),
    Look("Wedding Pastel",     "Color",     "Bright, warm, soft.",                      wedding_pastel),
]


def lookup(name: str) -> Edits | None:
    for look in BUILTIN_LOOKS:
        if look.name == name:
            return look.factory()
    return None


def look_to_local_edits(look: Edits, intensity: float = 1.0):
    """Project a global look's *slider* values into LocalEdits.

    Tone curves, HSL, color grading, vignette, grain, halation and LUT have
    no local-mask equivalent and are silently dropped — only the per-pixel
    scalar adjustments transfer.
    """
    from .local import LocalEdits
    le = LocalEdits()
    le.exposure = look.exposure * intensity
    le.contrast = look.contrast * intensity
    le.highlights = look.highlights * intensity
    le.shadows = look.shadows * intensity
    le.whites = look.whites * intensity
    le.blacks = look.blacks * intensity
    le.temp = look.temp * intensity
    le.tint = look.tint * intensity
    le.saturation = look.saturation * intensity
    le.clarity = look.clarity * intensity
    le.dehaze = look.dehaze * intensity
    le.sharpen_amount = look.sharpen_amount * intensity
    le.noise_reduction = look.nr_luminance * intensity
    return le


def by_category() -> dict[str, list[Look]]:
    out: dict[str, list[Look]] = {}
    for look in BUILTIN_LOOKS:
        out.setdefault(look.category, []).append(look)
    return out


_HUE_FIELDS = {"cg_shadow_hue", "cg_mid_hue", "cg_hi_hue", "cg_global_hue"}
_PRESERVE_FIELDS = {"orientation_quarters", "wb_mode", "lut_path"}


def lerp_edits(a: Edits, b: Edits, t: float) -> Edits:
    """Linearly interpolate from a → b by t in [0,1]. Used for look-intensity blending.

    Scalar float fields are lerped. Tone curves & HSL get pointwise lerp.
    Hue fields are taken from b (the look's value) since hue is angular and
    linear interpolation produces unintended colours mid-transition.
    Manual orientation (orientation_quarters) is preserved from a so applying
    a look doesn't undo or fractionally-blend a rotation.
    """
    from dataclasses import fields as _fields
    out = b.copy()
    for f in _fields(Edits):
        va = getattr(a, f.name)
        vb = getattr(b, f.name)
        if isinstance(va, bool) or isinstance(vb, bool):
            continue
        if f.name == "orientation_quarters":
            setattr(out, f.name, a.orientation_quarters)
            continue
        if f.name in _HUE_FIELDS:
            # Hue is angular — take the look's value directly. Saturation fields
            # control how visible this hue becomes; they're the ones being lerped.
            setattr(out, f.name, vb)
            continue
        if f.name in _PRESERVE_FIELDS:
            continue
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            setattr(out, f.name, float(va) + (float(vb) - float(va)) * t)
        elif f.name in ("tone_curve", "tone_curve_r", "tone_curve_g", "tone_curve_b"):
            if isinstance(va, list) and isinstance(vb, list) and len(va) == len(vb):
                pts = []
                for pa, pb in zip(va, vb):
                    if len(pa) == 2 and len(pb) == 2:
                        pts.append([
                            pa[0] + (pb[0] - pa[0]) * t,
                            pa[1] + (pb[1] - pa[1]) * t,
                        ])
                if pts:
                    setattr(out, f.name, pts)
        elif f.name == "hsl" and isinstance(va, dict) and isinstance(vb, dict):
            mixed = {}
            for k in vb:
                aa = va.get(k, [0, 0, 0])
                bb = vb.get(k, [0, 0, 0])
                # Hue inside HSL is also angular — take look's hue, lerp sat/lum.
                mixed[k] = [
                    bb[0],
                    aa[1] + (bb[1] - aa[1]) * t,
                    aa[2] + (bb[2] - aa[2]) * t,
                ]
            out.hsl = mixed
    return out
