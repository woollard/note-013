"""Deterministic 2-D scene renderer.

A frame is a pure function of a hashable FrameState. Rendering never reads a clock, a
frame index or a random source, so two frames with the same state are byte-identical
wherever they occur in a video. That property is what makes the counterfactual
frame multisets exactly equal.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw

from .config import SceneConfig

# Equal-luminance, readily nameable colours (owner decision 2026-11-25, palette v2).
# Each has WCAG relative luminance 0.170 (CIELAB L* = 48.3), so every object has the same
# luminance contrast (3.0:1) against the light-grey background. Yellow and orange were rejected:
# at this luminance they render as olive / brown. Closest pair: blue-purple, CIELAB dE = 42.
PALETTE = {
    "red": (227, 23, 23),
    "green": (33, 132, 49),
    "blue": (38, 102, 253),
    "purple": (176, 46, 232),
}
PALETTE_TARGET_LUMINANCE = 0.170
SHAPES = ("circle", "square", "triangle", "diamond")
MARKER_COLOR = (250, 250, 250)
REGION_COLOR = (40, 40, 40)


def relative_luminance(rgb) -> float:
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@dataclass(frozen=True)
class ObjectState:
    color: str
    shape: str
    cx: float          # pixels, output resolution
    cy: float
    scale: float = 1.0
    angle: float = 0.0  # degrees, clockwise
    marker: bool = False


@dataclass(frozen=True)
class FrameState:
    objects: tuple                 # tuple[ObjectState, ...], drawn in order
    region: tuple | None = None    # (x0, y0, x1, y1) outlined box, output pixels


def _polygon(shape: str, cx: float, cy: float, r_eq: float, angle: float):
    """Vertices of an equal-area polygon (area = pi * r_eq^2)."""
    if shape == "square" or shape == "diamond":
        half = r_eq * math.sqrt(math.pi) / 2.0
        R = half * math.sqrt(2.0)
        base = 45.0 if shape == "square" else 0.0
        n = 4
    elif shape == "triangle":
        side = math.sqrt(4.0 * math.pi * r_eq ** 2 / math.sqrt(3.0))
        R = side / math.sqrt(3.0)
        base = -90.0
        n = 3
    else:
        raise ValueError(shape)
    pts = []
    for k in range(n):
        th = math.radians(base + angle + 360.0 * k / n)
        pts.append((cx + R * math.cos(th), cy + R * math.sin(th)))
    return pts  # equilateral triangle: centroid == circumcentre, so (cx, cy) is its centre


def render(state: FrameState, sc: SceneConfig) -> np.ndarray:
    s = sc.supersample
    W, H = sc.width * s, sc.height * s
    img = Image.new("RGB", (W, H), sc.background)
    d = ImageDraw.Draw(img)
    ground_y = int(round((sc.rest_y * sc.height + sc.object_radius * 1.25) * s))
    d.rectangle([0, ground_y, W, ground_y + 2 * s], fill=sc.ground_color)
    if state.region is not None:
        x0, y0, x1, y1 = (v * s for v in state.region)
        d.rectangle([x0, y0, x1, y1], outline=REGION_COLOR, width=3 * s)
    for ob in state.objects:
        r = sc.object_radius * ob.scale * s
        cx, cy = ob.cx * s, ob.cy * s
        col = PALETTE[ob.color]
        if ob.shape == "circle":
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
        else:
            d.polygon(_polygon(ob.shape, cx, cy, r, ob.angle), fill=col)
        if ob.marker:
            th = math.radians(ob.angle - 90.0)
            mx, my = cx + 0.55 * r * math.cos(th), cy + 0.55 * r * math.sin(th)
            mr = 0.22 * r
            d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=MARKER_COLOR)
    if s > 1:
        img = img.resize((sc.width, sc.height), Image.BOX)
    return np.asarray(img, dtype=np.uint8).copy()


def frame_hash(arr: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(arr).tobytes()).hexdigest()


class FrameStore:
    """Memoised renderer: state -> (hash, pixels). Unique frames are rendered once."""

    def __init__(self, sc: SceneConfig):
        self.sc = sc
        self._by_state: dict = {}
        self._pixels: dict = {}

    def key(self, state: FrameState) -> str:
        h = self._by_state.get(state)
        if h is None:
            arr = render(state, self.sc)
            h = frame_hash(arr)
            self._by_state[state] = h
            self._pixels.setdefault(h, arr)
        return h

    def pixels(self, h: str) -> np.ndarray:
        return self._pixels[h]

    def __len__(self):
        return len(self._pixels)
