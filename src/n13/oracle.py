"""Two independent oracles.

timeline_oracle : reads only the generator's declared timeline (metadata).
pixel_oracle    : reads only pixels (source or decoded) plus the two object colours named in
                  the prompt. It never sees the timeline. The build requires both to agree on
                  every item, on the decoded submission files.
"""
from __future__ import annotations

import numpy as np

from .scene import PALETTE


def timeline_oracle(condition: str, timeline: list, direction_label: str | None = None) -> str | None:
    if condition in ("B_interior", "D_coherence"):
        ev = sorted((t for t in timeline if t["event"] in ("A", "B")), key=lambda t: t["start"])
        if len(ev) != 2 or ev[0]["end"] > ev[1]["start"] or ev[0]["actor"] == ev[1]["actor"]:
            return None
        return ev[0]["actor"]
    if condition == "C_recognition":
        return timeline[0]["actor"] if len(timeline) == 1 else None
    if condition == "A_direction":
        return direction_label
    return None


def color_mask(frame: np.ndarray, rgb, tol: float = 60.0) -> np.ndarray:
    diff = frame.astype(np.int32) - np.asarray(rgb, dtype=np.int32)
    return (diff * diff).sum(axis=2) < tol * tol


def activity(frames, colors: dict, tol: float = 60.0, min_frac: float = 0.06, merge_gap: int = 2, ref=None) -> dict:
    """For each object id, a boolean list: is its colour mask different from frame 0's by at least
    `min_frac` of its frame-0 mask area? Short inactive gaps (<= merge_gap frames, e.g. a lossy
    frame near an event boundary) are bridged. Thresholds are relative so the same oracle runs
    on exact source frames and on lossy re-encodes."""
    frames = list(frames)
    ref_frame = frames[0] if ref is None else ref    # `ref`: explicit rest frame (e.g. modal sampled frame)
    ref = {o: color_mask(ref_frame, PALETTE[c], tol) for o, c in colors.items()}
    thr = {o: max(10, int(min_frac * ref[o].sum())) for o in colors}
    act = {o: [] for o in colors}
    memo: dict = {}   # repeated frame objects (e.g. source frames from a FrameStore) are scored once
    for f in frames:
        key = id(f)
        if key not in memo:
            memo[key] = {o: int(np.logical_xor(color_mask(f, PALETTE[c], tol), ref[o]).sum()) >= thr[o]
                         for o, c in colors.items()}
        for o in colors:
            act[o].append(memo[key][o])
    for o in act:
        a = act[o]
        iv = intervals(a)
        for (s1, e1), (s2, _) in zip(iv, iv[1:]):
            if s2 - e1 <= merge_gap:
                a[e1:s2] = [True] * (s2 - e1)
    return act


def intervals(flags: list[bool]) -> list[tuple[int, int]]:
    out, start = [], None
    for i, f in enumerate(flags + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            out.append((start, i))
            start = None
    return out


def pixel_oracle_order(frames, colors: dict, **kw) -> dict:
    """Which object changes first. Requires each object to have exactly one activity interval
    and the intervals not to overlap; otherwise answer is None with a reason."""
    act = activity(frames, colors, **kw)
    iv = {o: intervals(a) for o, a in act.items()}
    if any(len(v) != 1 for v in iv.values()):
        return {"answer": None, "reason": "not exactly one interval per object", "intervals": iv}
    (o1, (s1, e1)), (o2, (s2, e2)) = sorted(((o, v[0]) for o, v in iv.items()), key=lambda x: x[1][0])
    if e1 > s2:
        return {"answer": None, "reason": "overlap", "intervals": iv}
    return {"answer": o1, "intervals": {o: list(v[0]) for o, v in iv.items()}}


def pixel_oracle_single(frames, colors: dict, **kw) -> dict:
    act = activity(frames, colors, **kw)
    movers = [o for o, a in act.items() if any(a)]
    return {"answer": movers[0] if len(movers) == 1 else None, "movers": movers}


def _centroid(mask: np.ndarray):
    ys, xs = np.nonzero(mask)
    return (float(xs.mean()), float(ys.mean())) if len(xs) else (float("nan"), float("nan"))


def pixel_oracle_direction(first: np.ndarray, last: np.ndarray, colors: dict, kind: str, tol: float = 60.0) -> dict:
    c0 = {o: _centroid(color_mask(first, PALETTE[c], tol)) for o, c in colors.items()}
    c1 = {o: _centroid(color_mask(last, PALETTE[c], tol)) for o, c in colors.items()}
    if kind == "vertical":
        moved = {o: c1[o][1] - c0[o][1] for o in colors}
        mover = max(moved, key=lambda o: abs(moved[o]))
        return {"answer": "up" if moved[mover] < 0 else "down", "mover": mover, "dy": moved}
    if kind == "approach":
        o_a, o_b = list(colors)
        d0 = abs(c0[o_a][0] - c0[o_b][0])
        d1 = abs(c1[o_a][0] - c1[o_b][0])
        return {"answer": "closer" if d1 < d0 else "farther", "d0": d0, "d1": d1}
    raise ValueError(kind)
