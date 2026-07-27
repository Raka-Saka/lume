from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields

BLEND_MODES = (
    "normal",
    "multiply",
    "screen",
    "overlay",
    "soft_light",
    "hard_light",
    "darken",
    "lighten",
    "difference",
    "add",
    "subtract",
)


@dataclass
class TextProps:
    text: str = "Text"
    font_size: float = 0.06   # fraction of image short side
    color: list[int] = field(default_factory=lambda: [255, 255, 255])
    x: float = 0.5            # center, normalized [0,1]
    y: float = 0.5
    rotation: float = 0.0     # degrees
    bold: bool = False
    italic: bool = False
    align: str = "center"     # left | center | right
    stroke_width: float = 0.0
    stroke_color: list[int] = field(default_factory=lambda: [0, 0, 0])


@dataclass
class RectProps:
    x: float = 0.5            # center
    y: float = 0.5
    w: float = 0.3
    h: float = 0.15
    rotation: float = 0.0
    fill_color: list[int] | None = field(default_factory=lambda: [255, 255, 255])
    stroke_color: list[int] | None = None
    stroke_width: float = 0.0
    corner_radius: float = 0.0  # fraction of min(w,h)


@dataclass
class EllipseProps:
    x: float = 0.5
    y: float = 0.5
    w: float = 0.2
    h: float = 0.2
    rotation: float = 0.0
    fill_color: list[int] | None = field(default_factory=lambda: [255, 255, 255])
    stroke_color: list[int] | None = None
    stroke_width: float = 0.0


@dataclass
class LineProps:
    x1: float = 0.3
    y1: float = 0.5
    x2: float = 0.7
    y2: float = 0.5
    color: list[int] = field(default_factory=lambda: [255, 255, 255])
    width: float = 0.005      # fraction of image short side


@dataclass
class ImageProps:
    path: str = ""            # absolute path to the source image
    x: float = 0.5            # center, normalized
    y: float = 0.5
    w: float = 0.3            # fraction of image width
    h: float = 0.3            # fraction of image height
    rotation: float = 0.0     # degrees


@dataclass
class Layer:
    kind: str = "text"        # 'text' | 'rect' | 'ellipse' | 'line' | 'image'
    name: str = ""
    visible: bool = True
    opacity: float = 100.0    # 0-100
    blend_mode: str = "normal"
    text: TextProps | None = None
    rect: RectProps | None = None
    ellipse: EllipseProps | None = None
    line: LineProps | None = None
    image: ImageProps | None = None

    @classmethod
    def new_text(cls, text: str = "Caption") -> "Layer":
        return cls(kind="text", name="Text", text=TextProps(text=text))

    @classmethod
    def new_rect(cls) -> "Layer":
        return cls(kind="rect", name="Rectangle", rect=RectProps())

    @classmethod
    def new_ellipse(cls) -> "Layer":
        return cls(kind="ellipse", name="Ellipse", ellipse=EllipseProps())

    @classmethod
    def new_line(cls) -> "Layer":
        return cls(kind="line", name="Line", line=LineProps())

    @classmethod
    def new_image(cls, path: str) -> "Layer":
        import os
        return cls(
            kind="image",
            name=os.path.basename(path) or "Image",
            image=ImageProps(path=path),
        )

    def to_dict(self) -> dict:
        d = asdict(self)
        for key in ("text", "rect", "ellipse", "line", "image"):
            if key != self.kind:
                d.pop(key, None)
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "Layer":
        l = cls()
        for k, v in data.items():
            if k == "text" and v is not None:
                t = TextProps()
                _fill(t, v)
                l.text = t
            elif k == "rect" and v is not None:
                r = RectProps()
                _fill(r, v)
                l.rect = r
            elif k == "ellipse" and v is not None:
                e = EllipseProps()
                _fill(e, v)
                l.ellipse = e
            elif k == "line" and v is not None:
                ln = LineProps()
                _fill(ln, v)
                l.line = ln
            elif k == "image" and v is not None:
                im = ImageProps()
                _fill(im, v)
                l.image = im
            elif hasattr(l, k):
                setattr(l, k, v)
        return l


def _fill(obj, data: dict) -> None:
    names = {f.name for f in fields(obj)}
    for k, v in data.items():
        if k in names:
            setattr(obj, k, v)


@dataclass
class Composition:
    layers: list[Layer] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps({"layers": [l.to_dict() for l in self.layers]})

    @classmethod
    def from_json(cls, s: str | None) -> "Composition":
        if not s:
            return cls()
        try:
            data = json.loads(s)
        except Exception:
            return cls()
        return cls(layers=[Layer.from_dict(d) for d in data.get("layers", [])])

    def is_empty(self) -> bool:
        return not self.layers


def layer_at_point(comp: Composition, x: float, y: float) -> int:
    """Return index of the topmost visible layer whose bbox contains (x, y), or -1.

    Coordinates are normalized to image space (0..1).
    """
    for i in range(len(comp.layers) - 1, -1, -1):
        l = comp.layers[i]
        if not l.visible:
            continue
        if _layer_contains(l, x, y):
            return i
    return -1


def _layer_contains(l: Layer, x: float, y: float) -> bool:
    if l.kind == "rect" and l.rect:
        r = l.rect
        return abs(x - r.x) <= r.w / 2 + 0.003 and abs(y - r.y) <= r.h / 2 + 0.003
    if l.kind == "ellipse" and l.ellipse:
        e = l.ellipse
        if e.w <= 0 or e.h <= 0:
            return False
        dx = (x - e.x) / (e.w / 2)
        dy = (y - e.y) / (e.h / 2)
        return dx * dx + dy * dy <= 1.05
    if l.kind == "image" and l.image:
        im = l.image
        return abs(x - im.x) <= im.w / 2 + 0.003 and abs(y - im.y) <= im.h / 2 + 0.003
    if l.kind == "text" and l.text:
        t = l.text
        tw = max(0.06, t.font_size * max(1, len(t.text)) * 0.30)
        th = max(0.04, t.font_size * 1.2)
        return abs(x - t.x) <= tw / 2 + 0.003 and abs(y - t.y) <= th / 2 + 0.003
    if l.kind == "line" and l.line:
        ln = l.line
        dx = ln.x2 - ln.x1
        dy = ln.y2 - ln.y1
        L2 = dx * dx + dy * dy
        if L2 < 1e-7:
            return False
        t = ((x - ln.x1) * dx + (y - ln.y1) * dy) / L2
        t = max(0.0, min(1.0, t))
        px = ln.x1 + t * dx
        py = ln.y1 + t * dy
        dist = ((x - px) ** 2 + (y - py) ** 2) ** 0.5
        return dist <= max(ln.width, 0.012)
    return False


def move_layer(l: Layer, dx: float, dy: float) -> None:
    """Translate a layer by (dx, dy) in normalized coordinates, in place."""
    if l.kind == "rect" and l.rect:
        l.rect.x = max(0.0, min(1.0, l.rect.x + dx))
        l.rect.y = max(0.0, min(1.0, l.rect.y + dy))
    elif l.kind == "ellipse" and l.ellipse:
        l.ellipse.x = max(0.0, min(1.0, l.ellipse.x + dx))
        l.ellipse.y = max(0.0, min(1.0, l.ellipse.y + dy))
    elif l.kind == "image" and l.image:
        l.image.x = max(0.0, min(1.0, l.image.x + dx))
        l.image.y = max(0.0, min(1.0, l.image.y + dy))
    elif l.kind == "text" and l.text:
        l.text.x = max(0.0, min(1.0, l.text.x + dx))
        l.text.y = max(0.0, min(1.0, l.text.y + dy))
    elif l.kind == "line" and l.line:
        l.line.x1 = max(0.0, min(1.0, l.line.x1 + dx))
        l.line.y1 = max(0.0, min(1.0, l.line.y1 + dy))
        l.line.x2 = max(0.0, min(1.0, l.line.x2 + dx))
        l.line.y2 = max(0.0, min(1.0, l.line.y2 + dy))
