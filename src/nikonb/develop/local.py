from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields


@dataclass
class LocalEdits:
    """Edits that can be applied within a local-adjustment mask."""
    exposure: float = 0.0
    contrast: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    whites: float = 0.0
    blacks: float = 0.0
    temp: float = 0.0
    tint: float = 0.0
    saturation: float = 0.0
    clarity: float = 0.0
    dehaze: float = 0.0
    sharpen_amount: float = 0.0
    noise_reduction: float = 0.0


@dataclass
class RadialMask:
    """Elliptical mask. All coordinates normalized to [0,1] in image space (uncropped)."""
    cx: float = 0.5
    cy: float = 0.5
    rx: float = 0.25  # semi-axis as fraction of image width
    ry: float = 0.25  # semi-axis as fraction of image width (so the mask is isotropic by default)
    angle: float = 0.0  # degrees
    feather: float = 50.0  # 0..100
    inverted: bool = False  # If True, mask is OUTSIDE the ellipse


@dataclass
class GraduatedMask:
    """Linear gradient mask. Two endpoints define the gradient direction; 0 at p1, 1 at p2."""
    x1: float = 0.5
    y1: float = 0.0
    x2: float = 0.5
    y2: float = 0.5
    inverted: bool = False


@dataclass
class BrushStroke:
    """One paint stroke. Points are normalized [x, y] in image space."""
    points: list[list[float]] = field(default_factory=list)
    radius: float = 0.05      # as fraction of image width
    hardness: float = 50.0    # 0..100; 100 = hard edge
    erase: bool = False


@dataclass
class BrushMask:
    strokes: list[BrushStroke] = field(default_factory=list)
    inverted: bool = False


@dataclass
class LocalAdjustment:
    kind: str = "radial"   # 'radial' | 'graduated' | 'brush'
    name: str = ""
    radial: RadialMask | None = None
    graduated: GraduatedMask | None = None
    brush: BrushMask | None = None
    edits: LocalEdits = field(default_factory=LocalEdits)

    @classmethod
    def new_radial(cls, name: str = "") -> "LocalAdjustment":
        return cls(kind="radial", name=name, radial=RadialMask())

    @classmethod
    def new_graduated(cls, name: str = "") -> "LocalAdjustment":
        return cls(kind="graduated", name=name, graduated=GraduatedMask())

    @classmethod
    def new_brush(cls, name: str = "") -> "LocalAdjustment":
        return cls(kind="brush", name=name, brush=BrushMask())

    @classmethod
    def from_dict(cls, data: dict) -> "LocalAdjustment":
        la = cls()
        for k, v in data.items():
            if k == "edits" and isinstance(v, dict):
                e = LocalEdits()
                names = {f.name for f in fields(LocalEdits)}
                for k2, v2 in v.items():
                    if k2 in names:
                        setattr(e, k2, v2)
                la.edits = e
            elif k == "radial" and v is not None:
                r = RadialMask()
                for k2, v2 in v.items():
                    if hasattr(r, k2):
                        setattr(r, k2, v2)
                la.radial = r
            elif k == "graduated" and v is not None:
                g = GraduatedMask()
                for k2, v2 in v.items():
                    if hasattr(g, k2):
                        setattr(g, k2, v2)
                la.graduated = g
            elif k == "brush" and v is not None:
                b = BrushMask()
                if "inverted" in v:
                    b.inverted = bool(v["inverted"])
                for s_data in v.get("strokes", []):
                    s = BrushStroke()
                    if "points" in s_data:
                        s.points = [list(p) for p in s_data["points"]]
                    if "radius" in s_data:
                        s.radius = float(s_data["radius"])
                    if "hardness" in s_data:
                        s.hardness = float(s_data["hardness"])
                    if "erase" in s_data:
                        s.erase = bool(s_data["erase"])
                    b.strokes.append(s)
                la.brush = b
            elif hasattr(la, k):
                setattr(la, k, v)
        return la

    def to_dict(self) -> dict:
        d = asdict(self)
        if self.kind == "radial":
            d.pop("graduated", None); d.pop("brush", None)
        elif self.kind == "graduated":
            d.pop("radial", None); d.pop("brush", None)
        elif self.kind == "brush":
            d.pop("radial", None); d.pop("graduated", None)
        return d


def serialize_locals(locals_list: list[LocalAdjustment]) -> list[dict]:
    return [la.to_dict() for la in locals_list]


def deserialize_locals(data: list) -> list[LocalAdjustment]:
    if not data:
        return []
    return [LocalAdjustment.from_dict(d) for d in data if isinstance(d, dict)]
