from __future__ import annotations

import json
from pathlib import Path

from .edits import Edits


def presets_dir() -> Path:
    p = Path.home() / ".nikonb" / "develop_presets"
    p.mkdir(parents=True, exist_ok=True)
    return p


def list_presets() -> list[str]:
    return sorted(p.stem for p in presets_dir().glob("*.json"))


def save_preset(name: str, edits: Edits) -> Path:
    safe = "".join(c for c in name if c.isalnum() or c in "-_ .").strip() or "untitled"
    path = presets_dir() / f"{safe}.json"
    path.write_text(edits.to_json(), encoding="utf-8")
    return path


def load_preset(name: str) -> Edits | None:
    path = presets_dir() / f"{name}.json"
    if not path.exists():
        return None
    try:
        return Edits.from_json(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def delete_preset(name: str) -> bool:
    path = presets_dir() / f"{name}.json"
    if path.exists():
        path.unlink()
        return True
    return False


# White-balance presets: linear-RGB multipliers applied on top of camera WB.
# Approximate; calibrated for typical Canon/Nikon daylight = baseline.
WB_PRESETS: dict[str, tuple[float, float, float]] = {
    "as_shot": (1.00, 1.00, 1.00),
    "daylight": (1.00, 1.00, 1.00),       # 5500K
    "cloudy": (1.10, 1.00, 0.90),         # 6500K
    "shade": (1.20, 1.00, 0.82),          # 7500K
    "tungsten": (0.55, 1.00, 1.60),       # 2850K
    "fluorescent": (0.80, 1.00, 1.20),    # 4000K
    "flash": (1.05, 1.00, 0.92),          # 5400-5800K
}


def kelvin_to_multipliers(k: float) -> tuple[float, float, float]:
    """Approximate Kelvin → linear-RGB multipliers (relative to 5500K = neutral)."""
    k = max(1500.0, min(50000.0, float(k)))
    # Anchor table for known Kelvins
    table = [
        (1500, 0.45, 1.10, 2.00),
        (2000, 0.50, 1.05, 1.85),
        (2850, 0.55, 1.00, 1.60),
        (3500, 0.65, 1.00, 1.40),
        (4000, 0.80, 1.00, 1.20),
        (4500, 0.90, 1.00, 1.08),
        (5000, 0.96, 1.00, 1.02),
        (5500, 1.00, 1.00, 1.00),
        (6000, 1.04, 1.00, 0.96),
        (6500, 1.10, 1.00, 0.90),
        (7000, 1.15, 1.00, 0.86),
        (7500, 1.20, 1.00, 0.82),
        (9000, 1.30, 1.00, 0.74),
        (12000, 1.45, 1.00, 0.65),
        (50000, 1.80, 1.00, 0.45),
    ]
    for i in range(1, len(table)):
        if table[i][0] >= k:
            (k0, r0, g0, b0) = table[i - 1]
            (k1, r1, g1, b1) = table[i]
            t = (k - k0) / (k1 - k0)
            return (r0 + (r1 - r0) * t, g0 + (g1 - g0) * t, b0 + (b1 - b0) * t)
    return (1.0, 1.0, 1.0)
