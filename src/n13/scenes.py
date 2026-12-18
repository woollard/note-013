"""Semantic scene identity and duplicate audits (no network; reads manifests and plans only).

A family's internal object labels (o0 / o1) carry no visual meaning. Two families are the SAME
SEMANTIC SCENE when they show the same event kind with the same two objects (colour, shape, side)
and the same physical object in the event-A role (for direction kinds: the same mover; the pair
holds both directions). The key is built only from physical
attributes, never from internal ids.

Levels used by the amended Note 13 analysis (docs/MAIN-ANALYSIS-AMENDMENT-1.md):
  independent scene   one semantic scene (the unit)
  exact duplicate     two requests with the same file bytes AND the same prompt, options-as-text
                      and schema (identical inputs)
  placement replicate same semantic scene, different temporal placement (different file bytes)
  option-order replicate  same file bytes, prompt differs only in option / mention order
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _phys(o: dict) -> tuple:
    return (o["color"], o["shape"], o["side"])


def scene_key(family: dict, kind: str) -> tuple:
    """Semantic scene from a manifest `family` dict: internal ids removed."""
    obj = {o["obj_id"]: o for o in family["objects"]}
    a = _phys(obj[family["actor_a"]])
    objs = tuple(sorted(_phys(o) for o in family["objects"]))
    # base direction is NOT part of the key: a direction pair contains both directions (v2 is the
    # reversal of v1), and relabelling twins flip it together with every other role bit.
    return (kind, objs, a)


def request_input_key(r: dict) -> tuple:
    """What the provider actually receives (internal labels removed)."""
    files = (r["file_sha256"],) if r["kind"] == "video" else tuple(i["sha256"] for i in r["images"])
    return (r["kind"], files, r["prompt"], tuple(o["text"] for o in r["options"]),
            json.dumps(r["response_format"], sort_keys=True), json.dumps(r.get("params"), sort_keys=True))


def manifest(stim_dir: Path) -> dict:
    return {m["video_id"]: m for m in map(json.loads, (stim_dir / "manifest.jsonl").read_text().splitlines())}


def family_scenes(stim_dir: Path) -> dict:
    """family_id -> scene key."""
    out = {}
    for m in manifest(stim_dir).values():
        out.setdefault(m["family"]["family_id"], scene_key(m["family"], m["kind"]))
    return out


def scene_groups(stim_dir: Path) -> dict:
    g = defaultdict(list)
    for fid, k in family_scenes(stim_dir).items():
        g[k].append(fid)
    return {k: sorted(v) for k, v in g.items()}


def audit_plans(plan_dirs: list[Path]) -> dict:
    """Exact-duplicate requests and semantic scene reuse within and across the given plans."""
    from .runner import load_plan
    inputs, scenes_by_plan = defaultdict(list), {}
    for pd in plan_dirs:
        plan, _ = load_plan(pd)
        d = ROOT / plan["stimulus_dir"]
        man = manifest(d)
        fs = family_scenes(d)
        sc = defaultdict(set)
        for r in plan["requests"]:
            inputs[request_input_key(r)].append((plan["plan_id"], r["request_id"]))
            if r["kind"] == "video":
                m = man[r["video_id"]]
                sc[fs[m["family"]["family_id"]]].add(m["family"]["family_id"])
        scenes_by_plan[plan["plan_id"]] = sc
    exact = [v for v in inputs.values() if len(v) > 1]
    within = {p: {str(k): sorted(v) for k, v in sc.items() if len(v) > 1} for p, sc in scenes_by_plan.items()}
    names = list(scenes_by_plan)
    across = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            shared = set(scenes_by_plan[a]) & set(scenes_by_plan[b])
            if shared:
                across[f"{a}|{b}"] = len(shared)
    return {"exact_duplicate_requests": exact, "n_exact_duplicate_groups": len(exact),
            "scenes_with_multiple_families_within_plan": within,
            "n_scenes_by_plan": {p: len(sc) for p, sc in scenes_by_plan.items()},
            "scene_reuse_across_plans": across}


def cross_set_reuse(sets: list[str], conditions=("B_interior",)) -> dict:
    """Semantic scenes shared between stimulus sets (ordering stimuli by default)."""
    sc = {}
    for s in sets:
        man = manifest(ROOT / "stimuli" / s)
        sc[s] = {scene_key(m["family"], m["kind"]) for m in man.values() if m["condition"] in conditions}
    out = {}
    for i, a in enumerate(sets):
        for b in sets[i + 1:]:
            out[f"{a}|{b}"] = len(sc[a] & sc[b])
    return {"n_scenes": {s: len(v) for s, v in sc.items()}, "shared": out}


def primary_realisations(stim_dir: Path) -> dict:
    """Frozen outcome-independent rule (Note 13 analysis amendment 1): within each semantic scene,
    the family with the LOWEST numeric family index (M-<kind>-NNN) is the primary realisation;
    the other is its twin. Uses only the stimulus manifest."""
    out = {}
    for k, fids in scene_groups(stim_dir).items():
        fids = sorted(fids, key=lambda f: int(f.rsplit("-", 1)[1]))
        out[fids[0]] = {"scene": k, "twins": fids[1:]}
    return out


def primary_balance(stim_dir: Path) -> dict:
    """Counterbalancing of the primary realisations (physical attributes only)."""
    from collections import Counter
    man = manifest(stim_dir)
    fam, extra = {}, {}
    for m in man.values():
        if m["params"].get("role_in_study") in ("primary", "direction_control") and m["role"] == "v1":
            fam[m["family"]["family_id"]] = m
    prim = primary_realisations(stim_dir)
    rows = []
    for fid, p in prim.items():
        m = fam.get(fid)
        if m is None:
            continue
        f = m["family"]
        obj = {o["obj_id"]: o for o in f["objects"]}
        a = obj[f["actor_a"]]
        twin = fam[p["twins"][0]] if p["twins"] else None
        rows.append({"family": fid, "kind": m["kind"], "stage": m["params"]["stage"], "anchor": m["params"].get("anchor"),
                     "twin": p["twins"][0] if p["twins"] else None,
                     "twin_anchor": twin["params"].get("anchor") if twin else None,
                     "relation": (None if twin is None else "exact_duplicate" if twin["file_sha256"] == m["file_sha256"]
                                  and twin["prompt"]["text"] == m["prompt"]["text"] else
                                  "option_order_replicate" if twin["file_sha256"] == m["file_sha256"] else "placement_replicate"),
                     "A_colour": a["color"], "A_shape": a["shape"], "A_side": a["side"],
                     "correct_option_first_in_v1": f["option_first"] == f["actor_a"] if f["base_direction"] is None
                     else f["option_first"] == f["base_direction"],
                     "A_mentioned_first": f["mention_first"] == f["actor_a"] if f["base_direction"] is None else None,
                     "base_direction": f["base_direction"]})
    def tab(rs, keys):
        return {k: dict(Counter(str(r[k]) for r in rs)) for k in keys}
    inter = [r for r in rows if r["kind"] in ("rise", "region", "pulse")]
    dirn = [r for r in rows if r["kind"] not in ("rise", "region", "pulse")]
    keys = ["kind", "stage", "anchor", "A_colour", "A_shape", "A_side", "correct_option_first_in_v1", "A_mentioned_first", "relation"]
    return {"rule": "lowest family index within each semantic scene", "n_interior": len(inter), "n_direction": len(dirn),
            "interior": tab(inter, keys),
            "interior_by_kind": {k: tab([r for r in inter if r["kind"] == k], ["anchor", "A_side", "correct_option_first_in_v1", "A_mentioned_first", "stage"]) for k in ("rise", "region", "pulse")},
            "direction": tab(dirn, ["stage", "A_colour", "A_shape", "A_side", "correct_option_first_in_v1", "base_direction", "relation"]),
            "rows": rows}
