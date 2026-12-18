"""Note 13 main-study analysis, AMENDMENT 1 (outcome-blind; frozen before any main response is scored).

Supersedes the unit of analysis of n13.main_analysis (kept unchanged as the original freeze).
Amendment: docs/MAIN-ANALYSIS-AMENDMENT-1.md. Stimuli, requests, order and stages are unchanged.

Unit       the distinct semantic scene (n13.scenes.scene_key): 24 interior-ordering scenes,
           8 direction scenes, 24 image-control inputs.
Primary    per scene, the realisation with the lowest family index (n13.scenes.primary_realisations);
           its counterfactual pair is the scene's primary observation.
Estimand   paired accuracy (strict) over executed primary interior scenes; valid-only alongside.
Test       H0 paired accuracy <= 0.25 vs H1 > 0.25, one-sided exact binomial, alpha 0.025, n = 24
           planned (executed n if interrupted). Exact Clopper-Pearson 95 % interval.
Twins      never pooled as independent units. Reported as:
             placement replicates   (interior twins at a different anchor)   -> outcome agreement / changes
             exact duplicates       (interior twins at the same anchor; image-control twins;
                                     duplicate recognition videos) -> response repeatability
             option-order replicates (direction twins: same files, option order flipped)
Clustered  secondary: all executed interior realisations, scene-level mean of both_correct,
           averaged over scenes; cluster bootstrap over scenes (seed 13).

  python3 -m n13.main_analysis_a1 <run_m1> [<run_m2> [<run_m3>]]  -> results/main/main-analysis-a1.json
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from . import main_analysis as base
from .ledger import Ledger
from .main_build import SET
from .scenes import primary_realisations, scene_groups
from .stage1 import clopper_pearson
from .stats import cluster_bootstrap

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "stimuli" / SET
N_PLANNED = {"interior": 24, "direction": 8, "images": 24}


def scene_ids() -> dict:
    """family_id -> scene label S<nn> (stable: sorted scene keys)."""
    out = {}
    for i, (k, fids) in enumerate(sorted(scene_groups(D).items(), key=lambda kv: str(kv[0]))):
        for f in fids:
            out[f] = f"S{i:02d}"
    return out


def _resp_key(x):
    """Response as the PHYSICAL object named (internal labels are swapped between twins)."""
    if x["label"] is None:
        return (x["category"], None)
    objs = x.get("objects")
    if objs is None:                                    # image request: objects of its pair's family
        fam = next(m for m in base_manifest().values() if m["pair_id"] == x["pair_id"])["family"]
        objs = {o["obj_id"]: o for o in fam["objects"]}
    o = objs[x["label"]]
    return (x["category"], o["color"], o["shape"])


def analyse(runs: dict, ledger=None) -> dict:
    rs = base.rows(runs)
    sid = scene_ids()
    prim = primary_realisations(D)
    twin_of = {t: f for f, p in prim.items() for t in p["twins"]}
    P = base.pairs(rs, "primary")
    by_fam = {p["family"]: p for p in P}
    primary_pairs = [p for p in P if p["family"] in prim]
    s = base.summary(primary_pairs)
    k, n = s["paired_accuracy_strict"]["k"], s["paired_accuracy_strict"]["n"]
    test = base.primary_test(k, n)
    test.update(n_planned=N_PLANNED["interior"], complete_sample=n == N_PLANNED["interior"])
    rep = {"amendment": "docs/MAIN-ANALYSIS-AMENDMENT-1.md", "unit": "distinct semantic scene",
           "stages_executed": [st for st, r in runs.items() if r is not None]}
    rep["primary"] = {**s, "n_planned": N_PLANNED["interior"], "test": test,
                      "note": None if n == N_PLANNED["interior"] else
                      "INCOMPLETE: executed scenes only; unexecuted scenes are not failures"}
    rep["primary_by_kind"] = {kd: base.summary([p for p in primary_pairs if p["kind"] == kd]) for kd in base.KINDS}
    rep["primary_by_anchor"] = {a: base.summary([p for p in primary_pairs if p["anchor"] == a]) for a in ("onset", "centre", "offset")}
    rep["primary_by_stage"] = {st: base.summary([p for p in primary_pairs if p["stage"] == st]) for st in ("M1", "M2")}
    # twins
    rep_items, dup_items = [], []
    for f, p in prim.items():
        a = by_fam.get(f)
        for t in p["twins"]:
            b = by_fam.get(t)
            if a is None or b is None:
                continue
            same_files = a["v1"]["request_id"] and base_file(a, b)
            item = {"scene": sid[f], "primary": f, "twin": t, "kind": a["kind"], "anchors": [a["anchor"], b["anchor"]],
                    "executed": a["executed"] and b["executed"],
                    "outcomes": [a["outcome"], b["outcome"]] if a["executed"] and b["executed"] else None}
            if same_files:
                item["response_identical"] = [_resp_key(a[r]) == _resp_key(b[r]) for r in ("v1", "v2")] if item["executed"] else None
                dup_items.append(item)
            else:
                item["outcome_agrees"] = item["outcomes"][0] == item["outcomes"][1] if item["executed"] else None
                rep_items.append(item)
    ex_rep = [i for i in rep_items if i["executed"]]
    rep["placement_replicates"] = {
        "label": "same scene and prompt, different temporal placement (anchor); not independent",
        "n_executed": len(ex_rep), "outcome_agreement": base.prop(sum(i["outcome_agrees"] for i in ex_rep), len(ex_rep)),
        "changes": dict(Counter(f"{i['outcomes'][0]} -> {i['outcomes'][1]}" for i in ex_rep if not i["outcome_agrees"])),
        "items": rep_items}
    ex_dup = [i for i in dup_items if i["executed"]]
    rep["exact_duplicates_interior"] = {
        "label": "identical inputs (same files, same prompt); repeatability diagnostic",
        "n_executed_pairs": len(ex_dup), "videos_identical_response": f"{sum(sum(i['response_identical']) for i in ex_dup)}/{2 * len(ex_dup)}",
        "items": dup_items}
    # clustered secondary over all realisations
    allx = [p for p in P if p["executed"]]
    crow = [{"family_id": sid[p["family"]], "outcome": p["outcome"]} for p in allx]
    per_scene = {}
    for r in crow:
        per_scene.setdefault(r["family_id"], []).append(r["outcome"] == "both_correct")
    rep["clustered_all_realisations"] = {
        "label": "secondary; all executed interior realisations aggregated within scene (not independent)",
        "n_realisations": len(allx), "n_scenes": len(per_scene),
        "scene_mean_paired_accuracy": round(sum(sum(v) / len(v) for v in per_scene.values()) / len(per_scene), 4) if per_scene else None,
        "cluster_bootstrap_ci95": cluster_bootstrap(crow, "paired_accuracy", n_boot=4000, seed=13)["ci95"] if crow else None}
    # direction control: 8 scenes; twins are option-order replicates
    dpairs = {p["family"]: p for p in base.pairs(rs, "direction_control")}
    dprim = [p for f, p in dpairs.items() if f in prim]
    rep["direction_control"] = {"primary_scenes": base.summary(dprim), "n_planned": N_PLANNED["direction"],
                                "option_order_replicates": [
                                    {"scene": sid[f], "outcomes": [dpairs[f]["outcome"], dpairs[t]["outcome"]]}
                                    for f, p in prim.items() if f in dpairs for t in p["twins"] if t in dpairs
                                    and dpairs[f]["executed"] and dpairs[t]["executed"]]}
    # image control: scene level (twin requests are byte-identical)
    sets = {s_["pair_id"]: s_ for s_ in json.loads((D / "image_sets_v2.json").read_text())}
    ims = {x["pair_id"].split("/")[0]: x for x in rs if x["kind_req"] == "images" and x["executed"]}
    iprim = [ims[f] for f in prim if f in ims]
    lab = [x for x in iprim if x["label"]]
    rep["image_control"] = {
        "label": "exploratory, scene level; identical input for both pair members",
        "n_primary_executed": len(iprim), "n_planned": N_PLANNED["images"],
        "categories": dict(Counter(x["category"] for x in iprim)),
        "named_lead_object": base.prop(sum(x["label"] == sets[x["pair_id"]]["lead_object"] for x in lab), len(lab)),
        "exact_duplicate_agreement": f"{sum(_resp_key(ims[f]) == _resp_key(ims[t]) for f, p in prim.items() for t in p['twins'] if f in ims and t in ims)}"
                                     f"/{sum(1 for f, p in prim.items() for t in p['twins'] if f in ims and t in ims)}"}
    # conditional recognition (frozen M3 rule is family-level; duplicate requests reported as such)
    cond = [p for p in base.pairs(rs, "conditional_recognition_candidate") if p["executed"]]
    rep["conditional_recognition"] = {
        "label": "CONDITIONAL on primary failure (frozen M3 rule, family level); twins' recognition videos are exact duplicates",
        "items": [{"scene": sid[p["family"]], "family": p["family"], "is_primary_realisation": p["family"] in prim,
                   "recognition_outcome": p["outcome"]} for p in cond]}
    rep["accounting"] = (ledger or Ledger()).totals().get("main")
    return rep


def base_file(a, b) -> bool:
    """True iff the two realisations' pair members are the same files (exact duplicates)."""
    man = base_manifest()
    fa = {man[a[r]["request_id"].split("-", 1)[1]]["file_sha256"] for r in ("v1", "v2")}
    fb = {man[b[r]["request_id"].split("-", 1)[1]]["file_sha256"] for r in ("v1", "v2")}
    return fa == fb


_MAN = None


def base_manifest():
    global _MAN
    if _MAN is None:
        _MAN = {m["video_id"]: m for m in map(json.loads, (D / "manifest.jsonl").read_text().splitlines())}
    return _MAN


def precision(n: int = 24) -> dict:
    return {"n": n, "critical_k_vs_0.25": next(c for c in range(n + 2) if base.binom_sf(c, n, 0.25) <= 0.025),
            "lower_bound_if": {f"{n - j}/{n}": clopper_pearson(n - j, n)[0] for j in range(4)},
            "power_vs_0.25": {p: round(base.binom_sf(next(c for c in range(n + 2) if base.binom_sf(c, n, 0.25) <= 0.025), n, p), 3)
                              for p in (0.4, 0.5, 0.6, 0.7, 0.9)},
            "P_LB_ge_0.85": {p: round(sum(base.binom_sf(k, n, p) - base.binom_sf(k + 1, n, p)
                                          for k in range(n + 1) if clopper_pearson(k, n)[0] >= 0.85), 3) for p in (0.95, 0.97, 0.99)}}


if __name__ == "__main__":
    args = sys.argv[1:]
    runs = {st: (Path(a).resolve() if a != "-" else None) for st, a in zip(("M1", "M2", "M3"), args)}
    for st in ("M1", "M2", "M3"):
        runs.setdefault(st, None)
    rep = analyse(runs)
    out = ROOT / "results" / "main"
    out.mkdir(parents=True, exist_ok=True)
    (out / "main-analysis-a1.json").write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({"primary": rep["primary"]["test"], "stages_executed": rep["stages_executed"]}, indent=1, default=str))
