"""Item families and video variants.

Terminology (see DESIGN.md §2):
  event kind   - the visual action: rise | region | spin | pulse (interior ordering),
                 vertical | approach (direction controls).
  item family  - one independently seeded configuration (two objects, colours, shapes,
                 sides, prompt orders). The statistical unit.
  pair         - two videos from one family that differ only in temporal organisation and
                 whose oracle answers differ.
"""
from __future__ import annotations

import hashlib
import itertools
import random
from dataclasses import dataclass, field

from .config import StimulusConfig
from .scene import PALETTE, SHAPES, FrameState, FrameStore, ObjectState
from .timeline import eased_profile, eased_ramp, interior_layout, single_layout

INTERIOR_KINDS = ("rise", "region", "pulse")
RETIRED_KINDS = ("spin",)   # dropped 2026-11-25 (owner decision: low salience); code kept for reference
DIRECTION_KINDS = ("vertical", "approach")
OBJ_IDS = ("o0", "o1")


def derive_seed(*parts) -> int:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "big")


@dataclass(frozen=True)
class ObjectSpec:
    obj_id: str
    color: str
    shape: str
    side: str            # "left" | "right"

    @property
    def description(self) -> str:
        return f"the {self.color} {self.shape}"


@dataclass(frozen=True)
class Family:
    family_id: str
    kind: str
    seed: int
    objects: tuple       # (ObjectSpec o0, ObjectSpec o1)
    actor_a: str         # object performing event A (slot 1 in video v1); direction kinds: the mover
    option_first: str    # object (or direction label) listed first among answer options
    mention_first: str   # object described first in the preamble
    base_direction: str | None = None   # direction kinds: which direction v1 shows

    def obj(self, obj_id: str) -> ObjectSpec:
        return {o.obj_id: o for o in self.objects}[obj_id]

    def other(self, obj_id: str) -> str:
        return "o1" if obj_id == "o0" else "o0"

    def as_dict(self) -> dict:
        return {"family_id": self.family_id, "kind": self.kind, "seed": self.seed,
                "objects": [o.__dict__ for o in self.objects], "actor_a": self.actor_a,
                "option_first": self.option_first, "mention_first": self.mention_first,
                "base_direction": self.base_direction}


def _role_vector(cell, obj_id):
    """(actor, left, option_first, mention_first) bits of one object in a factor cell. For direction
    kinds the third bit is the base direction (v1 shows the first label), the fourth the mover."""
    side0, actor_a, opt_first, f4 = cell
    a = int(obj_id == actor_a)
    l = int((obj_id == "o0") == (side0 == "left"))
    if f4 in OBJ_IDS:                      # interior kinds
        o, m = int(obj_id == opt_first), int(obj_id == f4)
    else:                                  # direction kinds: object-free factors, encoded so the
        first = obj_id == "o0"             # bit flips between o0 and o1 (keeps the map bijective)
        o = int((opt_first in ("up", "closer")) == first)
        m = int((f4 in ("up", "closer")) == first)
    return a, l, o, m


def balance_appearance(cells, seed):
    """Exact appearance balancing for one block of 16 cells.

    Each object's role bits (a, l, o, m) are mapped to colour bits (a^l^o, l^o^m) and shape bits
    (a^l^m, a^o^m). The 4x4 GF(2) map is full rank, so over the 16 cells (each role vector occurs
    once as o0 and once, complemented, as o1):
      * every colour and every shape occurs 8 times, 4 times in each role (actor / non-actor,
        left / right, option-first / second, mention-first / second);
      * every colour x shape combination occurs exactly twice;
      * the two objects of a family always differ in colour AND shape (complementing the role
        vector flips every odd parity).
    Which colour / shape name each bit pattern gets is permuted per block from `seed`."""
    rng = random.Random(seed)
    colors, shapes = sorted(PALETTE), list(SHAPES)
    rng.shuffle(colors)
    rng.shuffle(shapes)
    out = []
    for cell in cells:
        objs = []
        for oid in OBJ_IDS:
            a, l, o, m = _role_vector(cell, oid)
            objs.append((colors[2 * (a ^ l ^ o) + (l ^ o ^ m)], shapes[2 * (a ^ l ^ m) + (a ^ o ^ m)]))
        (c0, s0), (c1, s1) = objs
        assert c0 != c1 and s0 != s1
        out.append(((c0, c1), (s0, s1)))
    return out


def make_families(kind: str, n: int, master_seed: int, prefix: str = "F") -> list[Family]:
    """Families in blocks of 16 with binary factors fully crossed:
         side of o0 x actor_a x option_first x mention_first     (interior kinds)
         side of o0 x mover   x option_first x base_direction    (direction kinds)
       Within each block, colours and shapes are assigned by `balance_appearance`: exactly balanced
       in every object role and fully crossed with each other. Exact balance holds for whole
       blocks only; use n that is a multiple of 16 for scientific sets."""
    is_dir = kind in DIRECTION_KINDS
    labels = (("up", "down") if kind == "vertical" else ("closer", "farther")) if is_dir else OBJ_IDS
    cells = list(itertools.product(("left", "right"), OBJ_IDS, labels, labels if is_dir else OBJ_IDS))
    block_rng = random.Random(derive_seed(master_seed, kind, prefix, "blocks"))
    order: list = []
    appearance: list = []
    b = 0
    while len(order) < n:
        blk = cells[:]
        block_rng.shuffle(blk)
        order.extend(blk)
        appearance.extend(balance_appearance(blk, derive_seed(master_seed, kind, prefix, "appearance", b)))
        b += 1
    out = []
    for i in range(n):
        side0, actor_a, opt_first, f4 = order[i]
        seed = derive_seed(master_seed, kind, prefix, i)
        (c0, c1), (s0, s1) = appearance[i]
        side1 = "right" if side0 == "left" else "left"
        objs = (ObjectSpec("o0", c0, s0, side0), ObjectSpec("o1", c1, s1, side1))
        men_first, base_dir = (actor_a, f4) if is_dir else (f4, None)
        out.append(Family(f"{prefix}-{kind}-{i:03d}", kind, seed, objs, actor_a, opt_first, men_first, base_dir))
    return out


# --------------------------------------------------------------------------- geometry

class Geometry:
    def __init__(self, cfg: StimulusConfig, fam: Family):
        self.cfg, self.fam = cfg, fam
        sc = cfg.scene
        self.W, self.H = sc.width, sc.height
        self.rest_y = sc.rest_y * sc.height
        self.marker = fam.kind == "spin"
        self.region = None
        if fam.kind == "region":
            half = 1.5 * sc.object_radius
            cx, cy = 0.5 * sc.width, self.rest_y
            self.region = (cx - half, cy - half, cx + half, cy + half)

    def rest_x(self, obj_id: str) -> float:
        sc = self.cfg.scene
        return (sc.left_x if self.fam.obj(obj_id).side == "left" else sc.right_x) * sc.width

    def rest_state(self, obj_id: str) -> ObjectState:
        o = self.fam.obj(obj_id)
        return ObjectState(o.color, o.shape, self.rest_x(obj_id), self.rest_y, 1.0, 0.0, self.marker)

    def displaced(self, obj_id: str, p: float) -> ObjectState:
        ev = self.cfg.event
        r = self.rest_state(obj_id)
        k = self.fam.kind
        if k == "rise":
            return ObjectState(r.color, r.shape, r.cx, r.cy - p * ev.rise_dy * self.H, 1.0, 0.0, r.marker)
        if k == "region":
            sgn = 1.0 if self.fam.obj(obj_id).side == "left" else -1.0
            return ObjectState(r.color, r.shape, r.cx + sgn * p * ev.slide_dx * self.W, r.cy, 1.0, 0.0, r.marker)
        if k == "spin":
            return ObjectState(r.color, r.shape, r.cx, r.cy, 1.0, p * ev.spin_deg, r.marker)
        if k == "pulse":
            return ObjectState(r.color, r.shape, r.cx, r.cy, 1.0 + p * (ev.pulse_scale - 1.0), 0.0, r.marker)
        raise ValueError(k)

    def frame(self, states: dict) -> FrameState:
        # draw order is fixed by obj_id, never by role, so swapping roles cannot change layering
        return FrameState(tuple(states[o] for o in OBJ_IDS), self.region)

    def rest_frame(self) -> FrameState:
        return self.frame({o: self.rest_state(o) for o in OBJ_IDS})

    def event_frames(self, actor: str) -> list[FrameState]:
        ev = self.cfg.event
        other = self.fam.other(actor)
        return [self.frame({actor: self.displaced(actor, p), other: self.rest_state(other)})
                for p in eased_profile(ev.ramp_frames, ev.hold_frames)]


# --------------------------------------------------------------------------- videos

@dataclass
class Video:
    video_id: str
    family_id: str
    pair_id: str
    role: str                       # "v1" | "v2"
    condition: str                  # A_direction | B_interior | C_recognition | E_endpoint | D_coherence
    kind: str
    sequence: list                  # frame hashes, length T
    timeline: list                  # [{"actor", "event", "start", "end"}]
    oracle: str | None              # semantic answer label (object id or direction label); None = no oracle
    question: str                   # question template id
    params: dict = field(default_factory=dict)


def opaque_id(config_hash: str, family_id: str, variant: str) -> str:
    return "v" + hashlib.sha256(f"n13|{config_hash}|{family_id}|{variant}".encode()).hexdigest()[:12]


def _vid(cfg, fam, variant):
    return opaque_id(cfg.config_hash(), fam.family_id, variant)


def interior_pair(cfg: StimulusConfig, fam: Family, store: FrameStore, gap: int, offset: int = 0) -> tuple[Video, Video]:
    """Condition B: R^a A R^g B R^c  vs  R^a B R^g A R^c."""
    g = Geometry(cfg, fam)
    T, d = cfg.scene.duration_frames, cfg.event.duration
    lay = interior_layout(T, d, gap, offset, cfg.min_edge_rest_frames)
    rest = store.key(g.rest_frame())
    a_id, b_id = fam.actor_a, fam.other(fam.actor_a)
    ev = {o: [store.key(s) for s in g.event_frames(o)] for o in OBJ_IDS}
    pair_id = f"{fam.family_id}/B/g{gap}/o{offset}"
    vids = []
    for role, first, second in (("v1", a_id, b_id), ("v2", b_id, a_id)):
        seq = [rest] * lay.a + ev[first] + [rest] * lay.g + ev[second] + [rest] * lay.c
        tl = [{"actor": first, "event": "A" if first == a_id else "B", "start": lay.slot1[0], "end": lay.slot1[1]},
              {"actor": second, "event": "A" if second == a_id else "B", "start": lay.slot2[0], "end": lay.slot2[1]}]
        vids.append(Video(_vid(cfg, fam, f"{pair_id}/{role}"), fam.family_id, pair_id, role, "B_interior",
                          fam.kind, seq, tl, first, f"order_{fam.kind}", {"layout": lay.as_dict()}))
    return vids[0], vids[1]


def recognition_pair(cfg: StimulusConfig, fam: Family, store: FrameStore, start: int | None = None) -> tuple[Video, Video]:
    """Single-event control: only one object acts; the pair differs in which object."""
    g = Geometry(cfg, fam)
    T, d = cfg.scene.duration_frames, cfg.event.duration
    s, e = single_layout(T, d, start)
    rest = store.key(g.rest_frame())
    pair_id = f"{fam.family_id}/C/s{s}"
    vids = []
    for role, actor in (("v1", fam.actor_a), ("v2", fam.other(fam.actor_a))):
        seq = [rest] * s + [store.key(x) for x in g.event_frames(actor)] + [rest] * (T - e)
        vids.append(Video(_vid(cfg, fam, f"{pair_id}/{role}"), fam.family_id, pair_id, role, "C_recognition",
                          fam.kind, seq, [{"actor": actor, "event": "single", "start": s, "end": e}], actor,
                          f"single_{fam.kind}", {"start": s}))
    return vids[0], vids[1]


def direction_pair(cfg: StimulusConfig, fam: Family, store: FrameStore) -> tuple[Video, Video]:
    """Condition A: a one-way directional move and its exact frame reversal."""
    g = Geometry(cfg, fam)
    dc = cfg.direction
    T = cfg.scene.duration_frames
    m = dc.move_frames
    hold = (T - m) // 2
    hold_end = T - m - hold
    if fam.kind == "vertical":
        mover = fam.actor_a
        other = fam.other(mover)
        lo, hi = g.rest_y, g.rest_y - dc.vertical_dy * g.H
        y0, y1 = (lo, hi) if fam.base_direction == "up" else (hi, lo)

        def st(p):
            r = g.rest_state(mover)
            return g.frame({mover: ObjectState(r.color, r.shape, r.cx, y0 + p * (y1 - y0), 1.0, 0.0, False),
                            other: g.rest_state(other)})
        rev_label = {"up": "down", "down": "up"}
    elif fam.kind == "approach":
        sgn = {o: (1.0 if fam.obj(o).side == "left" else -1.0) for o in OBJ_IDS}
        far, near = 0.0, dc.approach_dx * g.W
        x0, x1 = (far, near) if fam.base_direction == "closer" else (near, far)

        def st(p):
            out = {}
            for o in OBJ_IDS:
                r = g.rest_state(o)
                out[o] = ObjectState(r.color, r.shape, r.cx + sgn[o] * (x0 + p * (x1 - x0)), r.cy, 1.0, 0.0, False)
            return g.frame(out)
        rev_label = {"closer": "farther", "farther": "closer"}
    else:
        raise ValueError(fam.kind)
    seq = ([store.key(st(0.0))] * hold + [store.key(st(p)) for p in eased_ramp(m)] + [store.key(st(1.0))] * hold_end)
    pair_id = f"{fam.family_id}/A"
    tl = [{"actor": fam.actor_a if fam.kind == "vertical" else "both", "event": "move", "start": hold, "end": hold + m}]
    tl_rev = [{"actor": tl[0]["actor"], "event": "move", "start": hold_end, "end": hold_end + m}]
    v1 = Video(_vid(cfg, fam, f"{pair_id}/v1"), fam.family_id, pair_id, "v1", "A_direction", fam.kind, seq, tl,
               fam.base_direction, f"direction_{fam.kind}", {"hold": hold, "move": m})
    v2 = Video(_vid(cfg, fam, f"{pair_id}/v2"), fam.family_id, pair_id, "v2", "A_direction", fam.kind,
               list(reversed(seq)), tl_rev, rev_label[fam.base_direction], f"direction_{fam.kind}",
               {"hold": hold_end, "move": m, "reversal_of": v1.video_id})
    return v1, v2


def endpoint_video(cfg: StimulusConfig, src: Video, fam: Family) -> Video:
    """Endpoint-only control: first frame held for T//2, then last frame for the remainder."""
    T = len(src.sequence)
    seq = [src.sequence[0]] * (T // 2) + [src.sequence[-1]] * (T - T // 2)
    oracle = src.oracle if src.condition == "A_direction" else None   # interior: unanswerable by design
    return Video(_vid(cfg, fam, f"{src.pair_id}/E/{src.role}"), src.family_id, f"{src.pair_id}/E", src.role,
                 "E_endpoint", src.kind, seq, [], oracle, src.question, {"source": src.video_id})


# --------------------------------------------------------------------------- condition D (exploratory)

def precedence(seq: list, timeline: list, order_actor: str, other_actor: str, positions: list[int]) -> float:
    """P(a randomly chosen frame of `order_actor`'s event precedes one of `other_actor`'s), given
    `positions[i]` = original index of the frame now shown at time i."""
    span = {t["actor"]: range(t["start"], t["end"]) for t in timeline}
    ta = [i for i, p in enumerate(positions) if p in span[order_actor]]
    tb = [i for i, p in enumerate(positions) if p in span[other_actor]]
    if not ta or not tb:
        return float("nan")
    tb_sorted = sorted(tb)
    import bisect
    wins = sum(len(tb_sorted) - bisect.bisect_right(tb_sorted, x) for x in ta)
    return wins / (len(ta) * len(tb))


def coherence_permutation(T: int, timeline: list, mode: str, seed: int, block: int = 1, keep: int = 1) -> list[int]:
    """positions[i] = source index displayed at time i.
       within_event : permute frames inside each event slot (event order preserved).
       global       : permute all frames except the first/last `keep` (event order destroyed).
       block        : permute blocks of `block` frames inside the interior [keep, T-keep)."""
    rng = random.Random(seed)
    pos = list(range(T))
    if mode == "within_event":
        for t in sorted(timeline, key=lambda t: t["start"]):
            idx = pos[t["start"]:t["end"]]
            rng.shuffle(idx)
            pos[t["start"]:t["end"]] = idx
    elif mode in ("global", "block"):
        b = 1 if mode == "global" else block
        interior = list(range(keep, T - keep))
        blocks = [interior[i:i + b] for i in range(0, len(interior), b)]
        rng.shuffle(blocks)
        pos[keep:T - keep] = [x for blk in blocks for x in blk]
    else:
        raise ValueError(mode)
    return pos


def coherence_pair(cfg: StimulusConfig, fam: Family, base: tuple[Video, Video], mode: str, seed: int,
                   block: int = 1) -> tuple[Video, Video]:
    """Apply the SAME permutation to both members of an interior pair."""
    v1, v2 = base
    T = len(v1.sequence)
    pos = coherence_permutation(T, v1.timeline, mode, seed, block)
    out = []
    a_id = fam.actor_a
    for v in (v1, v2):
        seq = [v.sequence[p] for p in pos]
        first = v.timeline[0]["actor"]
        second = v.timeline[1]["actor"]
        prec = precedence(seq, v.timeline, first, second, pos)
        span = {t["actor"]: range(t["start"], t["end"]) for t in v.timeline}
        onset = next(span_actor for i, p in enumerate(pos) for span_actor in (first, second) if p in span[span_actor])
        oracle = first if mode == "within_event" else None   # order oracle defined only when slots are intact
        pid = f"{v.pair_id}/D/{mode}{block if mode == 'block' else ''}/s{seed}"
        out.append(Video(_vid(cfg, fam, f"{pid}/{v.role}"), v.family_id, pid, v.role, "D_coherence", v.kind, seq,
                         v.timeline, oracle, v.question,
                         {"mode": mode, "block": block, "perm_seed": seed, "positions": pos,
                          "precedence_first_over_second": prec, "first_onset_actor": onset,
                          "event_A_actor": a_id, "base_video": v.video_id}))
    return out[0], out[1]
