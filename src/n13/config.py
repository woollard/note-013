"""Stimulus configuration. Every generated video is a pure function of (config, family seed, variant)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class SceneConfig:
    width: int = 640
    height: int = 360
    fps: int = 24
    duration_frames: int = 288          # 12.0 s at 24 fps
    supersample: int = 4                # anti-aliasing factor (render large, BOX-downsample)
    background: tuple = (205, 205, 205)    # relative luminance 0.61
    ground_color: tuple = (150, 150, 150)
    object_radius: int = 30             # radius of the equal-area reference circle, px
    left_x: float = 0.30                # object rest x positions (fractions of width)
    right_x: float = 0.70
    rest_y: float = 0.72                # object rest y (fraction of height; 0 = top)


@dataclass(frozen=True)
class EventConfig:
    ramp_frames: int = 12               # 0.5 s out
    hold_frames: int = 24               # 1.0 s held at the displaced state
    # return ramp has the same length as the outbound ramp
    rise_dy: float = 0.36               # fraction of height
    slide_dx: float = 0.20              # fraction of width (region kind: slide to centre)
    spin_deg: float = 120.0
    pulse_scale: float = 1.6

    @property
    def duration(self) -> int:
        return 2 * self.ramp_frames + self.hold_frames


@dataclass(frozen=True)
class DirectionConfig:
    move_frames: int = 96               # 4 s; the remaining 8 s are split equally into start / end holds
                                        # so the reversal leaves motion timing unchanged
    vertical_dy: float = 0.40
    approach_dx: float = 0.11           # each object moves this far toward the centre (end gap ~ 2 radii)


@dataclass(frozen=True)
class EncodeConfig:
    profile: str = "h264_intra_qp"      # see encode.PROFILES
    qp: int = 10


@dataclass(frozen=True)
class StimulusConfig:
    scene: SceneConfig = field(default_factory=SceneConfig)
    event: EventConfig = field(default_factory=EventConfig)
    direction: DirectionConfig = field(default_factory=DirectionConfig)
    encode: EncodeConfig = field(default_factory=EncodeConfig)
    min_edge_rest_frames: int = 24      # at least 1 s of rest before the first / after the last event

    def to_dict(self) -> dict:
        return asdict(self)

    def config_hash(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(blob).hexdigest()[:16]


DEFAULT = StimulusConfig()
