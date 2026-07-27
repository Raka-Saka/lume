from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Preset:
    name: str
    aspect: tuple[int, int] | None  # (w, h) ratio; None = original
    long_edge: int | None  # px on the long edge after crop; None = no resize
    platform: str  # short tag for the filename: "ig", "tiktok", "x", "pin", "raw"


PRESETS: list[Preset] = [
    Preset("Original (full size)", None, None, "raw"),
    Preset("Instagram square (1:1, 1440)", (1, 1), 1440, "ig-sq"),
    Preset("Instagram portrait (4:5, 1440)", (4, 5), 1440, "ig-pt"),
    Preset("Instagram story / Reels (9:16, 1920)", (9, 16), 1920, "ig-st"),
    Preset("TikTok (9:16, 1920)", (9, 16), 1920, "tiktok"),
    Preset("X / Twitter post (16:9, 1920)", (16, 9), 1920, "x"),
    Preset("X portrait (4:5, 1600)", (4, 5), 1600, "x-pt"),
    Preset("Pinterest (2:3, 1500)", (2, 3), 1500, "pin"),
    Preset("Web (long-edge 2048)", None, 2048, "web"),
]


def by_name(name: str) -> Preset | None:
    for p in PRESETS:
        if p.name == name:
            return p
    return None
