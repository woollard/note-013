"""Counterfactual-pair verification, at the source level and on decoded submission files.

Checks (numbering follows the brief, §4):
  1 frame counts equal            2 dimensions and frame rate equal     3 durations equal
  4 identical multisets of frame hashes (with multiplicity)
  5 identical opening and closing sequences (interior / recognition-free conditions)
  6 oracle answer reverses across the pair
  7 no unintended scene change: every non-event frame equals the rest frame, and during an
    event only the actor's pixels change
  8 (decoded) source->decoded mapping is a function: each source frame decodes identically
    wherever it appears, in both videos
  9 (decoded) non-visual container data identical: stream layout, tags, file size
"""
from __future__ import annotations

from collections import Counter

import numpy as np

from .oracle import color_mask
from .scene import PALETTE


def _check(name, ok, detail=None):
    return {"check": name, "ok": bool(ok), **({"detail": detail} if detail is not None else {})}


def source_pair_checks(v1, v2, store, sc, fam) -> list[dict]:
    out = []
    out.append(_check("1_frame_count", len(v1.sequence) == len(v2.sequence) == sc.duration_frames,
                      [len(v1.sequence), len(v2.sequence)]))
    if v1.condition == "C_recognition":
        # control pair, NOT frame-equivalent by design (different actor). Check matched structure instead.
        same_pos = [(t["start"], t["end"]) for t in v1.timeline] == [(t["start"], t["end"]) for t in v2.timeline]
        rest_same = all((a == b) for i, (a, b) in enumerate(zip(v1.sequence, v2.sequence))
                        if not any(t["start"] <= i < t["end"] for t in v1.timeline))
        out.append(_check("4c_recognition_matched_structure", same_pos and rest_same))
    else:
        out.append(_check("4_multiset", Counter(v1.sequence) == Counter(v2.sequence)))
    if v1.condition in ("B_interior", "D_coherence"):
        lay = v1.params.get("layout") or {}
        a = lay.get("a", 1)
        c = lay.get("c", 1)
        if v1.condition == "D_coherence":
            a = c = 1   # only the endpoints are guaranteed for shuffled variants
        out.append(_check("5_open_close", v1.sequence[:a] == v2.sequence[:a] and v1.sequence[-c:] == v2.sequence[-c:],
                          {"a": a, "c": c}))
        out.append(_check("5b_sequences_differ", v1.sequence != v2.sequence))
    if v1.oracle is not None or v2.oracle is not None:
        out.append(_check("6_oracle_reverses", v1.oracle is not None and v2.oracle is not None and v1.oracle != v2.oracle,
                          [v1.oracle, v2.oracle]))
    if v1.condition in ("B_interior", "C_recognition"):
        out.append(scene_change_check(v1, store, fam))
        out.append(scene_change_check(v2, store, fam))
    return out


def scene_change_check(v, store, fam, dilate: int = 3) -> dict:
    """Frames outside declared events must equal the rest frame byte-for-byte; inside an event,
    changed pixels must lie within the bounding box of the actor's colour mask (rest union
    current), dilated by a few pixels for anti-aliasing."""
    rest_h = v.sequence[0]
    rest = store.pixels(rest_h)
    span = {}
    for t in v.timeline:
        for i in range(t["start"], t["end"]):
            span[i] = t["actor"]
    bad = []
    for i, h in enumerate(v.sequence):
        if i not in span:
            if h != rest_h:
                bad.append((i, "rest frame differs"))
            continue
        fr = store.pixels(h)
        changed = np.any(fr != rest, axis=2)
        if not changed.any():
            bad.append((i, "event frame identical to rest"))
            continue
        col = PALETTE[fam.obj(span[i]).color]
        m = color_mask(fr, col) | color_mask(rest, col)
        ys, xs = np.nonzero(m)
        y0, y1, x0, x1 = ys.min() - dilate, ys.max() + dilate, xs.min() - dilate, xs.max() + dilate
        cy, cx = np.nonzero(changed)
        if cy.min() < y0 or cy.max() > y1 or cx.min() < x0 or cx.max() > x1:
            bad.append((i, "change outside actor envelope"))
    return _check(f"7_scene_{v.role}", not bad, bad[:5] or None)


def decoded_pair_checks(v1, v2, info1: dict, info2: dict, dec1: list[str], dec2: list[str]) -> list[dict]:
    """info*: probe_summary(); dec*: per-frame decoded hashes (native pixel format)."""
    out = []
    out.append(_check("D1_frame_count", info1["nb_read_frames"] == info2["nb_read_frames"] == len(v1.sequence)
                      and len(dec1) == len(dec2) == len(v1.sequence), [info1["nb_read_frames"], info2["nb_read_frames"]]))
    out.append(_check("D2_dims_fps", (info1["width"], info1["height"], info1["fps"], info1["pix_fmt"], info1["codec"], info1["profile"])
                      == (info2["width"], info2["height"], info2["fps"], info2["pix_fmt"], info2["codec"], info2["profile"])))
    out.append(_check("D3_duration", info1["duration"] == info2["duration"], [info1["duration"], info2["duration"]]))
    if v1.condition != "C_recognition":
        out.append(_check("D4_decoded_multiset", Counter(dec1) == Counter(dec2)))
    mapping, conflicts = {}, 0
    for seq, dec in ((v1.sequence, dec1), (v2.sequence, dec2)):
        for s, d in zip(seq, dec):
            if mapping.setdefault(s, d) != d:
                conflicts += 1
    out.append(_check("D8_source_to_decoded_function", conflicts == 0, {"conflicts": conflicts}))
    if v1.condition in ("B_interior",):
        a, c = v1.params["layout"]["a"], v1.params["layout"]["c"]
        out.append(_check("D5_decoded_open_close", dec1[:a] == dec2[:a] and dec1[-c:] == dec2[-c:]))
    # file size is identical only for frame-equivalent pairs under intra-only coding
    keys = ("n_streams", "format_tags", "stream_tags") + (("size",) if v1.condition != "C_recognition" else ())
    out.append(_check("D9_nonvisual_identical", all(info1[k] == info2[k] for k in keys),
                      {"size": [info1["size"], info2["size"]], "tags": info1["format_tags"]}))
    return out


def all_ok(checks: list[dict]) -> bool:
    return all(c["ok"] for c in checks)
