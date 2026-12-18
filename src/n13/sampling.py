"""Temporal-sampling coverage. Pegasus's frame sampling is undocumented, so we compute, for
hypothetical uniform samplers (rate r fps, phase phi), which source frames would be seen.

Key structural fact (tested): for a uniform sampler with period P frames, the sampled frames of v1
and v2 form identical multisets iff the onset asynchrony (d + g) is a multiple of P. Then slot 1
and slot 2 are sampled at the same event phases, and the swap of content between slots is the only
difference. Otherwise each event is seen at different phases in the two videos. With a hold
plateau most samples land on the identical held frame, but ramp phases can differ. Gaps are
therefore restricted to values making d + g a multiple of 24 frames (1 s) and preferably 48 (2 s).
"""
from __future__ import annotations


def sample_indices(T: int, fps: int, rate: float, phase: float = 0.0) -> list[int]:
    """Indices chosen by a uniform sampler at `rate` Hz with phase in [0, 1) of a period."""
    period = fps / rate
    out, k = [], 0
    while True:
        t = (phase + k) * period
        i = int(t)
        if i >= T:
            break
        out.append(i)
        k += 1
    return out


def event_coverage(timeline: list, T: int, fps: int, rate: float, phases: int = 24, hold_only: list | None = None) -> dict:
    """Min / max over phases of the number of sampled frames inside each event (and inside its
    hold plateau when `hold_only` gives [start, end) per event)."""
    res = {}
    for j, ev in enumerate(timeline):
        counts, holds = [], []
        for p in range(phases):
            idx = sample_indices(T, fps, rate, p / phases)
            counts.append(sum(ev["start"] <= i < ev["end"] for i in idx))
            if hold_only:
                hs, he = hold_only[j]
                holds.append(sum(hs <= i < he for i in idx))
        res[ev["actor"] + f"#{j}"] = {"min": min(counts), "max": max(counts),
                                      **({"hold_min": min(holds), "hold_max": max(holds)} if hold_only else {})}
    return res


def hold_windows(timeline: list, ramp: int, hold: int) -> list[list[int]]:
    return [[ev["start"] + ramp, ev["start"] + ramp + hold] for ev in timeline]


def sampled_multiset_equal(seq1: list, seq2: list, fps: int, rate: float, phases: int = 24) -> bool:
    from collections import Counter
    for p in range(phases):
        idx = sample_indices(len(seq1), fps, rate, p / phases)
        if Counter(seq1[i] for i in idx) != Counter(seq2[i] for i in idx):
            return False
    return True
