"""Note 13 main study (rev. 2 design, staged execution rev. 3) stimuli. Owner-authorised 2026-11-26.

Design (docs/MAIN-STUDY-PROPOSAL.md rev. 2; docs/NOTE13-STAGED-EXECUTION.md rev. 3):
  families   FRESH: master seed 13006, prefix M. One complete 16-family block per interior kind
             (rise, region, pulse) and one 16-family vertical direction block (make_families:
             side x event-A actor x option order x mention order [direction: x base direction]
             fully crossed; colour / shape exactly balanced per block).
  halves     each block splits by parity of its four binary factors into two 8-family half-blocks
             (2^(4-1), resolution IV). Even parity -> stage M1, odd parity -> stage M2.
  primary    one interior pair per family at gap 96 frames (4 s; 2-s events, 6-s onset asynchrony),
             12-s clips, placed by anchor. Anchor counts (onset, centre, offset) per half are
             (3,2,3) for even and (2,3,3) for odd halves, rotated by kind index, so each block has
             5/5/6, each stage 8/8/8 and the study 16/16/16. Within a half the anchor sequence is
             assigned to families by a seeded shuffle.
  direction  vertical block: one direction pair (both members) per family; even half in M1, odd in M2.
  recognition  candidate pool: one single-event pair (each actor alone, centred) per interior family.
             Only the families selected by the frozen M3 rule are ever requested.
  images     image-control v2 (n13.image_control) for every primary pair. Lead object is a block
             factor: lead = event-A actor iff option_first == mention_first, which crosses lead
             (A / not A) exactly with actor identity and side in each block (2 families per cell).

  python3 -m n13.main_build            -> stimuli/main-v1/
  python3 -m n13.main_build --check    -> rebuild in a temp dir; byte-identical manifest + files
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

from PIL import Image

from .config import DEFAULT
from .encode import decode_frames, decoded_native_hashes, encode_sequence, file_sha256, probe_summary
from .image_control import image_list, kendall_vs_time, precedence
from .oracle import pixel_oracle_direction, pixel_oracle_order, pixel_oracle_single, timeline_oracle
from .prompts import build_prompt
from .sampling import sampled_multiset_equal
from .scene import FrameStore
from .stimuli import derive_seed, direction_pair, interior_pair, make_families, recognition_pair
from .timeline import ANCHORS, anchor_offset
from .verify import all_ok, decoded_pair_checks, source_pair_checks

ROOT = Path(__file__).resolve().parents[2]
SET = "main-v1"
SPEC = {"master_seed": 13006, "prefix": "M", "kinds": ("rise", "region", "pulse"), "direction_kind": "vertical",
        "gap": 96, "half_anchor_counts": {0: (3, 2, 3), 1: (2, 3, 3)}}


def bits(f) -> tuple:
    """(side of o0, event-A actor / mover, option order, mention order or base direction)."""
    if f.base_direction is None:
        opt, last = int(f.option_first == "o1"), int(f.mention_first == "o1")
    else:                               # direction kinds: option order and base direction are direction labels
        opt, last = int(f.option_first in ("down", "farther")), int(f.base_direction in ("down", "farther"))
    return (int(f.objects[0].side == "right"), int(f.actor_a == "o1"), opt, last)


def half(f) -> int:
    return sum(bits(f)) % 2           # 0 -> M1, 1 -> M2


def anchors_for(kind_index: int, h: int, fams: list) -> dict:
    counts = SPEC["half_anchor_counts"][h]
    k = kind_index % 3
    counts = counts[-k:] + counts[:-k] if k else counts          # rotate right by kind index
    seq = [a for a, n in zip(ANCHORS, counts) for _ in range(n)]
    order = sorted(fams, key=lambda f: f.family_id)
    random.Random(derive_seed(SPEC["master_seed"], "anchor", kind_index, h)).shuffle(order)
    return {f.family_id: a for f, a in zip(order, seq)}


def lead_object(f) -> str:
    return f.actor_a if f.option_first == f.mention_first else f.other(f.actor_a)


def families() -> dict:
    out = {k: make_families(k, 16, SPEC["master_seed"], SPEC["prefix"]) for k in SPEC["kinds"]}
    out[SPEC["direction_kind"]] = make_families(SPEC["direction_kind"], 16, SPEC["master_seed"], SPEC["prefix"])
    return out


def build(out_dir: Path) -> dict:
    cfg = DEFAULT
    sc = cfg.scene
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "videos").mkdir(exist_ok=True)
    frame_index, manifest, verification, assignment, image_sets = {}, [], [], [], []

    def emit(fam, store, v1, v2, stage, extra):
        checks = source_pair_checks(v1, v2, store, sc, fam)      # includes 7_scene for every condition
        prompt = build_prompt(fam, v1.question)
        infos, decs, rgbs = [], [], []
        for v in (v1, v2):
            v.params.update(stage=stage, **extra)
            path = out_dir / "videos" / f"{v.video_id}.mp4"
            enc = encode_sequence(v.sequence, store, cfg, path)
            info = probe_summary(path)
            infos.append(info)
            decs.append(decoded_native_hashes(path))
            rgbs.append(list(decode_frames(path, sc.width, sc.height)))
            for h in v.sequence:
                frame_index.setdefault(h, len(frame_index))
            manifest.append({
                "video_id": v.video_id, "file": f"videos/{v.video_id}.mp4", "file_sha256": file_sha256(path),
                "family": fam.as_dict(), "pair_id": v.pair_id, "role": v.role, "condition": v.condition,
                "kind": v.kind, "timeline": v.timeline, "oracle": v.oracle,
                "timeline_oracle": timeline_oracle(v.condition, v.timeline, v.oracle if v.condition == "A_direction" else None),
                "question_id": v.question, "prompt": prompt, "params": v.params,
                "sequence_rle": [[frame_index[h], 1] for h in v.sequence],
                "multiset_sha256": hashlib.sha256("\n".join(sorted(v.sequence)).encode()).hexdigest(),
                "decoded_frame_md5": decs[-1], "encode": enc,
                "probe": {k: info[k] for k in ("codec", "profile", "pix_fmt", "width", "height", "fps",
                                               "nb_read_frames", "duration", "size")},
                "config_hash": cfg.config_hash()})
        checks += decoded_pair_checks(v1, v2, infos[0], infos[1], decs[0], decs[1])
        cols = {o.obj_id: o.color for o in fam.objects}
        if v1.condition == "B_interior":
            checks.append({"check": "D10_decoded_endpoints_identical",
                           "ok": decs[0][0] == decs[1][0] and decs[0][-1] == decs[1][-1]})
            px = [pixel_oracle_order(fr, cols)["answer"] for fr in rgbs]
        elif v1.condition == "C_recognition":
            px = [pixel_oracle_single(fr, cols)["answer"] for fr in rgbs]
        else:
            px = [pixel_oracle_direction(fr[0], fr[-1], cols, v1.kind)["answer"] for fr in rgbs]
            checks.append({"check": "D11_decoded_reversal",
                           "ok": decs[0] == list(reversed(decs[1]))})
        checks.append({"check": "6b_pixel_oracle_decoded_matches", "ok": px == [v1.oracle, v2.oracle], "detail": px})
        samp = {str(r): sampled_multiset_equal(v1.sequence, v2.sequence, sc.fps, r) for r in (0.5, 1, 2, 4)} \
            if v1.condition == "B_interior" else None
        verification.append({"pair_id": v1.pair_id, "condition": v1.condition, "kind": v1.kind, "stage": stage,
                             "videos": [v1.video_id, v2.video_id], "ok": all_ok(checks), "checks": checks,
                             "uniform_sampler_multiset_equal": samp})

    fams = families()
    T, d, m = sc.duration_frames, cfg.event.duration, cfg.min_edge_rest_frames
    for ki, kind in enumerate(SPEC["kinds"]):
        anc = {}
        for h in (0, 1):
            anc.update(anchors_for(ki, h, [f for f in fams[kind] if half(f) == h]))
        for fam in fams[kind]:
            h = half(fam)
            stage = "M1" if h == 0 else "M2"
            store = FrameStore(sc)
            anchor = anc[fam.family_id]
            off = anchor_offset(T, d, SPEC["gap"], anchor, m)
            v1, v2 = interior_pair(cfg, fam, store, SPEC["gap"], off)
            emit(fam, store, v1, v2, stage, {"anchor": anchor, "half": h, "role_in_study": "primary"})
            r1, r2 = recognition_pair(cfg, fam, store)
            emit(fam, store, r1, r2, "M3-candidate", {"half": h, "role_in_study": "conditional_recognition_candidate",
                                                      "for_primary_pair": v1.pair_id})
            colors = {o.obj_id: o.color for o in fam.objects}
            lead = lead_object(fam)
            l1 = image_list(v1.sequence, store, colors, fam.family_id, lead)
            l2 = image_list(v2.sequence, store, colors, fam.family_id, lead)
            other = fam.other(lead)
            ic = {"sampled_multisets_equal": l1["sampled_multiset"] == l2["sampled_multiset"],
                  "ordered_lists_equal": l1["list"] == l2["list"],
                  "precedence_lead_over_other": precedence(l1["objects"], lead, other),
                  "n_images": len(l1["list"]), "n_rest": l1["objects"].count("rest"),
                  "kendall_tau_vs_time": {"v1": round(kendall_vs_time(l1["list"], v1.sequence), 3),
                                          "v2": round(kendall_vs_time(l1["list"], v2.sequence), 3)}}
            ic_ok = ic["sampled_multisets_equal"] and ic["ordered_lists_equal"] and ic["precedence_lead_over_other"] == 0.5
            idir = out_dir / "images-v2" / v1.pair_id.replace("/", "_")
            idir.mkdir(parents=True, exist_ok=True)
            for j, hh in enumerate(l1["list"]):
                Image.fromarray(store.pixels(hh)).save(idir / f"img{j:02d}.png", optimize=False)
            image_sets.append({"pair_id": v1.pair_id, "dir": str(idir.relative_to(out_dir)), "frame_hashes": l1["list"],
                               "still_objects": l1["objects"], "lead_object": lead, "lead_is_event_A_actor": lead == fam.actor_a,
                               "event_A_actor": fam.actor_a, "videos": [v1.video_id, v2.video_id], "ok": ic_ok,
                               "algorithm": "image_control v2 (stride 12 phase 6; rest x2; hash order within object; XYYXXYYX); lead = balanced block factor",
                               "checks": ic, "prompt": build_prompt(fam, v1.question)["text"]})
            assignment.append({"family_id": fam.family_id, "kind": kind, "stage": stage, "half": h,
                               "bits_side_actor_option_mention": list(bits(fam)), "anchor": anchor,
                               "image_lead_is_A": lead == fam.actor_a,
                               "colours": [o.color for o in fam.objects], "shapes": [o.shape for o in fam.objects]})
            del store
    for fam in fams[SPEC["direction_kind"]]:
        h = half(fam)
        stage = "M1" if h == 0 else "M2"
        store = FrameStore(sc)
        v1, v2 = direction_pair(cfg, fam, store)
        emit(fam, store, v1, v2, stage, {"half": h, "role_in_study": "direction_control"})
        assignment.append({"family_id": fam.family_id, "kind": fam.kind, "stage": stage, "half": h,
                           "bits_side_mover_option_direction": list(bits(fam)),
                           "colours": [o.color for o in fam.objects], "shapes": [o.shape for o in fam.objects]})
        del store
    frames_table = sorted(frame_index, key=frame_index.get)
    (out_dir / "frames.json").write_text(json.dumps({"frames": frames_table}, indent=0))
    (out_dir / "manifest.jsonl").write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in manifest))
    (out_dir / "assignment.json").write_text(json.dumps(assignment, indent=1))
    (out_dir / "image_sets_v2.json").write_text(json.dumps(image_sets, indent=1))
    summary = {"set": SET, "config_hash": cfg.config_hash(), "n_videos": len(manifest),
               "n_pairs_verified": len(verification), "all_pairs_ok": all(v["ok"] for v in verification),
               "image_sets_ok": all(s["ok"] for s in image_sets), "n_image_sets": len(image_sets),
               "by_condition_stage": Counter(f"{v['condition']}/{v['stage']}" for v in verification),
               "failures": [{"pair": v["pair_id"], "checks": [c for c in v["checks"] if not c["ok"]]}
                            for v in verification if not v["ok"]]}
    (out_dir / "verification.json").write_text(json.dumps({"summary": summary, "pairs": verification}, indent=1, default=list))
    return summary


def balance_audit(stim_dir: Path) -> dict:
    """Counterbalancing per stage and overall (offline, from assignment.json)."""
    asg = json.loads((stim_dir / "assignment.json").read_text())
    inter = [a for a in asg if a["kind"] in SPEC["kinds"]]
    out = {}
    for scope, rows in (("M1", [a for a in inter if a["stage"] == "M1"]), ("M2", [a for a in inter if a["stage"] == "M2"]),
                        ("all", inter)):
        r = {"n_families": len(rows), "by_kind": Counter(a["kind"] for a in rows),
             "anchors": Counter(a["anchor"] for a in rows),
             "anchors_by_kind": {k: Counter(a["anchor"] for a in rows if a["kind"] == k) for k in SPEC["kinds"]},
             "factor_ones_by_kind": {k: [sum(a["bits_side_actor_option_mention"][i] for a in rows if a["kind"] == k)
                                         for i in range(4)] for k in SPEC["kinds"]},
             "image_lead_is_A": Counter(a["image_lead_is_A"] for a in rows),
             "colour_counts": Counter(c for a in rows for c in a["colours"]),
             "shape_counts": Counter(s for a in rows for s in a["shapes"]),
             "colour_x_actor_role": Counter(f"{a['colours'][a['bits_side_actor_option_mention'][1]]}:actorA" for a in rows)}
        out[scope] = r
    d = [a for a in asg if a["kind"] == SPEC["direction_kind"]]
    out["direction"] = {s: {"n": len([a for a in d if a["stage"] == s]),
                            "factor_ones": [sum(a["bits_side_mover_option_direction"][i] for a in d if a["stage"] == s) for i in range(4)]}
                        for s in ("M1", "M2")}
    lead = [(a["image_lead_is_A"], a["bits_side_actor_option_mention"][1], a["bits_side_actor_option_mention"][0]) for a in inter]
    out["image_lead_x_actor_x_side_per_kind"] = {k: Counter(str(x) for a, x in zip(inter, lead) if a["kind"] == k) for k in SPEC["kinds"]}
    return out


def check() -> bool:
    ref = ROOT / "stimuli" / SET
    with tempfile.TemporaryDirectory() as td:
        build(Path(td))
        same = all((ref / f).read_bytes() == (Path(td) / f).read_bytes()
                   for f in ("manifest.jsonl", "assignment.json", "image_sets_v2.json"))
        man = [json.loads(x) for x in (ref / "manifest.jsonl").read_text().splitlines()]
        files_ok = all(file_sha256(ref / m["file"]) == m["file_sha256"] for m in man)
        imgs_ok = all((ref / p.relative_to(td)).read_bytes() == p.read_bytes() for p in Path(td).glob("images-v2/*/*.png"))
        print(json.dumps({"manifest_assignment_images_byte_identical": same, "files_on_disk_match_manifest": files_ok,
                          "image_files_identical": imgs_ok}))
        return same and files_ok and imgs_ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.check:
        sys.exit(0 if check() else 1)
    out = ROOT / "stimuli" / SET
    if out.exists():
        shutil.rmtree(out)
    s = build(out)
    (out / "balance_audit.json").write_text(json.dumps(balance_audit(out), indent=1, default=dict))
    print(json.dumps({k: v for k, v in s.items() if k != "failures"}, default=dict, indent=1))
    for f in s["failures"]:
        print("FAIL", f)
    sys.exit(0 if s["all_pairs_ok"] and s["image_sets_ok"] else 1)
