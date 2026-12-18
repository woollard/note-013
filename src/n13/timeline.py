"""Timeline layouts.

Interior-ordering videos have the form  R^a  E1  R^g  E2  R^c  with |E1| = |E2| = d and
a + d + g + d + c = T fixed. Both members of a counterfactual pair share (a, g, c); only the
actor occupying slot E1 vs E2 differs. The separation manipulation changes g. Because T and
d are fixed, a + c = T - 2d - g necessarily shrinks as g grows: larger separation always
puts the events closer to the video edges. That coupling is unavoidable under the brief's
constraints; the `offset` factor shifts the event pair as a block so that absolute onset is
not a deterministic function of separation, and edge distance is recorded as a covariate.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class InteriorLayout:
    T: int
    d: int
    a: int          # opening rest frames
    g: int          # gap (separation) frames between event offset and next onset
    c: int          # closing rest frames
    offset: int     # requested block shift relative to centred placement

    @property
    def slot1(self):
        return (self.a, self.a + self.d)            # [start, end)

    @property
    def slot2(self):
        s = self.a + self.d + self.g
        return (s, s + self.d)

    @property
    def onset_asynchrony(self) -> int:
        return self.d + self.g

    def as_dict(self) -> dict:
        return {"T": self.T, "d": self.d, "a": self.a, "g": self.g, "c": self.c, "offset": self.offset,
                "slot1": list(self.slot1), "slot2": list(self.slot2),
                "onset_asynchrony": self.onset_asynchrony}


def interior_layout(T: int, d: int, gap: int, offset: int = 0, min_edge: int = 0) -> InteriorLayout:
    if min(T, d) <= 0 or gap < 0:
        raise ValueError("T, d must be positive and gap non-negative")
    slack = T - 2 * d - gap
    a = slack // 2 + offset
    c = slack - a
    if a < min_edge or c < min_edge:
        raise ValueError(f"infeasible layout: T={T} d={d} gap={gap} offset={offset} -> a={a}, c={c} < {min_edge}")
    return InteriorLayout(T, d, a, gap, c, offset)


def max_gap(T: int, d: int, min_edge: int, max_abs_offset: int = 0) -> int:
    return T - 2 * d - 2 * (min_edge + max_abs_offset)


def single_layout(T: int, d: int, start: int | None = None) -> tuple[int, int]:
    """(start, end) of a lone event; centred by default."""
    if start is None:
        start = (T - d) // 2
    if start < 0 or start + d > T:
        raise ValueError("event does not fit")
    return start, start + d


def eased_profile(ramp: int, hold: int) -> list[float]:
    """Progress values for one out-hold-back event; every value is > 0 (object displaced),
    and the profile is a palindrome."""
    up = [0.5 - 0.5 * math.cos(math.pi * (i + 1) / (ramp + 1)) for i in range(ramp)]
    return up + [1.0] * hold + list(reversed(up))


def eased_ramp(n: int) -> list[float]:
    """n progress values strictly between 0 and 1 for a one-way move."""
    return [0.5 - 0.5 * math.cos(math.pi * (i + 1) / (n + 1)) for i in range(n)]


ANCHORS = ("onset", "centre", "offset")


def anchor_offset(T: int, d: int, gap: int, anchor: str, min_edge: int) -> int:
    """`offset` (as used by interior_layout) that places the event block by an anchor:
    onset  -> first event starts at min_edge (1 s);
    centre -> block centred at T/2;
    offset -> last event ends at T - min_edge."""
    slack = T - 2 * d - gap
    L = 2 * d + gap
    a = {"onset": min_edge, "centre": T // 2 - L // 2, "offset": T - min_edge - L}[anchor]
    return a - slack // 2
