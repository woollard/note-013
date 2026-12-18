"""Unordered-image control, version 2 (owner-approved correction, 2026-11-25).

Algorithm (recorded in docs/PILOT-PROTOCOL-v2.md §8):
  1. Sample each pair member separately with a fixed-stride sampler: stride S = 12 frames,
     phase 6 (segment centres), 24 stills. S divides the onset asynchrony (d + g = 96 frames at
     gap 2 s), so the two members' sampled multisets are identical (asserted by hash).
  2. Label every still by which object is displaced relative to the rest frame, using the pixel
     activity rule of n13.oracle (colour masks). No timeline or oracle is read.
  3. Keep every event still (4 per object: 2 ramp + 2 hold) and exactly 2 rest stills (rest
     frames are otherwise redundant: 16 of 24 samples).
  4. Order each object's stills by frame hash (independent of chronology and of the answer).
  5. Choose a leading object X by a hash coin of the family id (independent of which object
     moves first in either member) and interleave X Y Y X X Y Y X. The precedence of X's stills
     over Y's is exactly 0.5, so neither object's evidence systematically comes first.
  6. Final list: rest, XYYXXYYX, rest -> img00..img09 (names carry no information).
  7. The list is computed independently from v1 and from v2; both must give the identical
     ordered sequence of frame hashes.

  python3 -m n13.image_control pilot-v1   -> stimuli/pilot-v1/images-v2/<pair>/img*.png, image_sets_v2.json
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

from .config import DEFAULT
from .oracle import color_mask
from .prompts import build_prompt
from .scene import PALETTE, FrameStore
from .stimuli import derive_seed, interior_pair, make_families
from .timeline import ANCHORS, anchor_offset

ROOT = Path(__file__).resolve().parents[2]
STRIDE, PHASE, N_REST = 12, 6, 2
PATTERN = "XYYXXYYX"


def _label(frame, rest, colors, tol=60.0, min_frac=0.06):
    act = []
    for o, c in colors.items():
        ref = color_mask(rest, PALETTE[c], tol)
        if int((color_mask(frame, PALETTE[c], tol) ^ ref).sum()) >= max(10, int(min_frac * ref.sum())):
            act.append(o)
    if len(act) > 1:
        raise ValueError("both objects displaced in one still")
    return act[0] if act else "rest"


def image_list(seq: list, store: FrameStore, colors: dict, family_id: str, lead: str | None = None) -> dict:
    """`lead` fixes the leading object (main study: balanced block factor); default = hash coin (pilot)."""
    idx = list(range(PHASE, len(seq), STRIDE))
    stills = [seq[i] for i in idx]
    rest_h = Counter(stills).most_common(1)[0][0]
    rest = store.pixels(rest_h)
    groups = {o: [] for o in colors}
    for h in stills:
        lab = _label(store.pixels(h), rest, colors)
        if lab != "rest":
            groups[lab].append(h)
    objs = sorted(colors)
    lead = lead or objs[derive_seed("image-order", family_id) % 2]
    other = [o for o in objs if o != lead][0]
    if len(groups[lead]) != 4 or len(groups[other]) != 4:
        raise ValueError(f"expected 4 stills per object, got {[len(v) for v in groups.values()]}")
    q = {lead: sorted(groups[lead]), other: sorted(groups[other])}
    seq_out, used = [rest_h], {lead: 0, other: 0}
    for ch in PATTERN:
        o = lead if ch == "X" else other
        seq_out.append(q[o][used[o]])
        used[o] += 1
    seq_out += [rest_h] * (N_REST - 1)
    who = ["rest"] + [lead if ch == "X" else other for ch in PATTERN] + ["rest"] * (N_REST - 1)
    return {"sampled_multiset": sorted(stills), "list": seq_out, "objects": who, "lead_object": lead}


def precedence(objects: list, a: str, b: str) -> float:
    pa = [i for i, o in enumerate(objects) if o == a]
    pb = [i for i, o in enumerate(objects) if o == b]
    return sum(x < y for x in pa for y in pb) / (len(pa) * len(pb))


def kendall_vs_time(lst: list, seq: list) -> float:
    ev = [h for h in lst if h != seq[0]]
    pos = [seq.index(h) for h in ev]
    n = len(pos)
    s = sum((1 if pos[j] > pos[i] else -1) for i in range(n) for j in range(i + 1, n) if pos[i] != pos[j])
    return s / (n * (n - 1) / 2)


def build(set_name: str, kinds=("rise", "region", "pulse"), families=1, gap=48):
    from .build import SETS
    spec = SETS[set_name]
    cfg = DEFAULT
    d = ROOT / "stimuli" / set_name
    man = {m["pair_id"] + "/" + m["role"]: m for m in map(json.loads, (d / "manifest.jsonl").read_text().splitlines())}
    frames_tab = json.loads((d / "frames.json").read_text())["frames"]
    out = []
    for kind in kinds:
        fams = make_families(kind, spec["families_per_kind"], spec["master_seed"], spec["prefix"])
        for fi in range(families):
            fam = fams[fi]
            gi = spec["gaps"].index(gap)
            off = anchor_offset(cfg.scene.duration_frames, cfg.event.duration, gap, ANCHORS[(fi + gi) % 3], cfg.min_edge_rest_frames)
            store = FrameStore(cfg.scene)
            v1, v2 = interior_pair(cfg, fam, store, gap, off)
            # integrity: regenerated sequences == built manifest sequences
            for v in (v1, v2):
                m = man[v.pair_id + "/" + v.role]
                built = [frames_tab[i] for i, n in m["sequence_rle"] for _ in range(n)]
                if built != v.sequence:
                    raise RuntimeError(f"regenerated sequence differs from manifest for {v.video_id}")
            colors = {o.obj_id: o.color for o in fam.objects}
            r1 = image_list(v1.sequence, store, colors, fam.family_id)
            r2 = image_list(v2.sequence, store, colors, fam.family_id)
            checks = {"sampled_multisets_equal": r1["sampled_multiset"] == r2["sampled_multiset"],
                      "ordered_lists_equal": r1["list"] == r2["list"],
                      "precedence_lead_over_other": precedence(r1["objects"], r1["lead_object"],
                                                               [o for o in colors if o != r1["lead_object"]][0]),
                      "n_images": len(r1["list"]), "n_rest": r1["objects"].count("rest"),
                      "kendall_tau_vs_time": {"v1": round(kendall_vs_time(r1["list"], v1.sequence), 3),
                                              "v2": round(kendall_vs_time(r1["list"], v2.sequence), 3)}}
            if not (checks["sampled_multisets_equal"] and checks["ordered_lists_equal"] and checks["precedence_lead_over_other"] == 0.5):
                raise RuntimeError(f"image control check failed: {checks}")
            idir = d / "images-v2" / v1.pair_id.replace("/", "_")
            idir.mkdir(parents=True, exist_ok=True)
            for j, h in enumerate(r1["list"]):
                Image.fromarray(store.pixels(h)).save(idir / f"img{j:02d}.png", optimize=False)
            out.append({"pair_id": v1.pair_id, "dir": str(idir.relative_to(d)), "frame_hashes": r1["list"],
                        "still_objects": r1["objects"], "lead_object": r1["lead_object"],
                        "event_A_actor": fam.actor_a, "videos": [v1.video_id, v2.video_id],
                        "algorithm": "image_control v2: stride 12 phase 6; rest x2; hash order within object; XYYXXYYX",
                        "checks": checks, "prompt": build_prompt(fam, v1.question)["text"]})
    (d / "image_sets_v2.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    for s in build(sys.argv[1]):
        print(s["pair_id"], s["lead_object"], "A=", s["event_A_actor"], s["checks"])
