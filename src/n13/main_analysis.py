"""Note 13 main-study analysis (frozen with the plans, BEFORE any main-study response exists).

Design: docs/MAIN-STUDY-PROPOSAL.md rev. 2; execution: docs/NOTE13-STAGED-EXECUTION.md rev. 3.
Run only after the last executed stage (no inspection between stages).

Units and definitions
  unit         the family; one primary counterfactual pair per family (interior kinds, gap 4 s).
  executed     a request is executed iff the run has a result event with outcome "answered"
               (any response category). A pair is executed iff both members are executed.
               Requests never sent (stage blocked by the allowance gate, refused by a cap) or not
               answered after the runner's retries are NOT EXECUTED: listed, never counted as failures.
  primary      PAIRED ACCURACY (strict) over executed primary pairs: both_correct / executed pairs,
               where a non-valid answer (ambiguous, refusal, malformed) makes the pair incomplete and
               therefore not both_correct. The valid-only rate (incomplete removed) is reported beside it.
  interval     exact Clopper-Pearson 95 %.
  test         H0: paired accuracy <= 0.25 vs H1 > 0.25, one-sided exact binomial, alpha 0.025,
               on the executed n (48 planned; fewer if interrupted).
  secondary    counterfactual sensitivity, individual accuracy, the four outcomes, invalid /
               ambiguous / refusal counts (separately) -- estimation only.
  exploratory  by kind, by anchor, by stage (descriptive drift check), invariance direction,
               direction control (both members correct per family), conditional recognition
               (labelled as conditional on primary failure), image control (does the answer name the
               lead object?), planned-vs-executed table.

  python3 -m n13.main_analysis <run_m1> [<run_m2> [<run_m3>]]  -> results/main/main-analysis.json
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .ledger import Ledger, _usd
from .main_build import SET
from .runner import load_plan
from .scoring import metrics, pair_outcome
from .stage1 import clopper_pearson

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "stimuli" / SET
PLANS = {"M1": ROOT / "plans" / "main-m1", "M2": ROOT / "plans" / "main-m2", "M3": ROOT / "plans" / "main-m3"}
KINDS = ("rise", "region", "pulse")
P0, ALPHA = 0.25, 0.025


def prop(k, n):
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None, "ci95": clopper_pearson(k, n) if n else None}


def binom_sf(k, n, p):
    from math import comb
    return sum(comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def _events(run_dir: Path | None) -> dict:
    if run_dir is None or not (run_dir / "events.jsonl").exists():
        return {}
    res = {}
    for e in map(json.loads, (run_dir / "events.jsonl").read_text().splitlines()):
        if e.get("event") == "result":
            res[e["request_id"]] = e
    return res


def rows(runs: dict) -> list[dict]:
    """runs: stage -> run_dir or None (stage not executed). Plans of non-run stages may be absent."""
    man = {m["video_id"]: m for m in map(json.loads, (D / "manifest.jsonl").read_text().splitlines())}
    out = []
    for stage, pd in PLANS.items():
        if not (pd / "plan.json").exists():
            continue
        plan, h = load_plan(pd)
        res = _events(runs.get(stage))
        for r in plan["requests"]:
            e = res.get(r["request_id"])
            ans = e is not None and e.get("outcome") == "answered"
            parsed = (e or {}).get("parsed") or {}
            x = {"request_id": r["request_id"], "stage": stage, "kind_req": r["kind"], "executed": ans,
                 "outcome": (e or {}).get("outcome", "not_executed"),
                 "category": parsed.get("category") if ans else None, "label": parsed.get("label") if ans else None}
            if r["kind"] == "video":
                m = man[r["video_id"]]
                x.update(pair_id=m["pair_id"], role=m["role"], condition=m["condition"], kind=m["kind"],
                         family=m["family"]["family_id"], oracle=m["oracle"], anchor=m["params"].get("anchor"),
                         role_in_study=m["params"]["role_in_study"], for_primary=m["params"].get("for_primary_pair"),
                         objects={o["obj_id"]: o for o in m["family"]["objects"]}, actor_a=m["family"]["actor_a"],
                         mention_first=m["family"]["mention_first"], options=[o["label"] for o in r["options"]])
            else:
                x.update(pair_id=r["pair_id"])
            out.append(x)
    return out


def pairs(rs: list[dict], role_in_study: str) -> list[dict]:
    by = defaultdict(dict)
    for x in rs:
        if x["kind_req"] == "video" and x["role_in_study"] == role_in_study:
            by[x["pair_id"]][x["role"]] = x
    out = []
    for pid, mm in by.items():
        v1, v2 = mm["v1"], mm["v2"]
        ex = v1["executed"] and v2["executed"]
        oc = pair_outcome(v1["label"], v2["label"], v1["oracle"], v2["oracle"]) if ex else None
        out.append({"pair_id": pid, "family": v1["family"], "kind": v1["kind"], "anchor": v1["anchor"], "stage": v1["stage"],
                    "executed": ex, "outcome": oc, "v1": v1, "v2": v2, "categories": [v1["category"], v2["category"]]})
    return out


def summary(pp: list[dict]) -> dict:
    ex = [p for p in pp if p["executed"]]
    m = metrics([p["outcome"] for p in ex]) if ex else {"n_pairs": 0}
    k = Counter(p["outcome"] for p in ex)
    n, nc = len(ex), len(ex) - k["incomplete"]
    return {"n_planned": len(pp), "n_executed": n, "n_not_executed": len(pp) - n,
            "paired_accuracy_strict": prop(k["both_correct"], n), "paired_accuracy_valid_only": prop(k["both_correct"], nc),
            "counterfactual_sensitivity": prop(k["both_correct"] + k["both_incorrect"], nc),
            "individual_accuracy": prop(2 * k["both_correct"] + k["invariant_A"] + k["invariant_B"], 2 * nc),
            "outcomes": {o: k[o] for o in ("both_correct", "both_incorrect", "invariant_A", "invariant_B", "incomplete")},
            "response_categories": dict(Counter(c for p in ex for c in p["categories"])), "metrics": m}


def primary_test(k: int, n: int) -> dict:
    if n == 0:
        return {"n": 0, "status": "not executed"}
    crit = next(c for c in range(n + 2) if binom_sf(c, n, P0) <= ALPHA)
    return {"H0": f"paired accuracy <= {P0}", "one_sided_alpha": ALPHA, "k": k, "n": n, "critical_k": crit,
            "p_value": binom_sf(k, n, P0), "reject_H0": k >= crit, "ci95": clopper_pearson(k, n),
            "n_planned": 48, "complete_sample": n == 48}


def analyse(runs: dict, ledger: Ledger | None = None) -> dict:
    rs = rows(runs)
    prim = pairs(rs, "primary")
    rep = {"runs": {s: str(r) if r else None for s, r in runs.items()},
           "stages_executed": [s for s, r in runs.items() if r is not None],
           "planned_vs_executed": {s: {"planned_requests": sum(x["stage"] == s for x in rs),
                                       "executed": sum(x["stage"] == s and x["executed"] for x in rs),
                                       "not_executed": [x["request_id"] for x in rs if x["stage"] == s and not x["executed"]]}
                                   for s in PLANS if any(x["stage"] == s for x in rs)}}
    s = summary(prim)
    rep["primary"] = {**s, "test": primary_test(s["paired_accuracy_strict"]["k"], s["paired_accuracy_strict"]["n"]),
                      "complete_sample": s["n_executed"] == 48,
                      "note": None if s["n_executed"] == 48 else
                      "INCOMPLETE EXECUTION: estimate and test use the executed families only; unexecuted pairs are not failures"}
    rep["by_kind"] = {k: summary([p for p in prim if p["kind"] == k]) for k in KINDS}
    rep["by_anchor"] = {a: summary([p for p in prim if p["anchor"] == a]) for a in ("onset", "centre", "offset")}
    rep["by_stage"] = {st: summary([p for p in prim if p["stage"] == st]) for st in ("M1", "M2")}
    inv = [p for p in prim if p["outcome"] in ("invariant_A", "invariant_B")]

    def chosen(p):
        lab = p["v1"]["label"]
        ob = p["v1"]["objects"][lab]
        return {"side": ob["side"], "colour": ob["color"], "shape": ob["shape"],
                "option_position": p["v1"]["options"].index(lab), "mention_first": lab == p["v1"]["mention_first"],
                "is_event_A_actor": lab == p["v1"]["actor_a"]}
    rep["invariance_direction"] = {"n": len(inv), **{k: dict(Counter(str(chosen(p)[k]) for p in inv))
                                                     for k in ("side", "colour", "shape", "option_position", "mention_first", "is_event_A_actor")}}
    rep["direction_control"] = {st: summary([p for p in pairs(rs, "direction_control") if p["stage"] == st]) for st in ("M1", "M2")}
    cond = pairs(rs, "conditional_recognition_candidate")
    run_cond = [p for p in cond if p["executed"]]
    po = {p["pair_id"]: p["outcome"] for p in prim}
    rep["conditional_recognition"] = {
        "label": "CONDITIONAL on primary-pair failure (frozen M3 rule); not a population estimate",
        "n_executed_families": len(run_cond),
        "items": [{"family": p["family"], "primary_outcome": po.get(p["v1"]["for_primary"]),
                   "recognition_outcome": p["outcome"]} for p in run_cond]}
    sets = {s_["pair_id"]: s_ for s_ in json.loads((D / "image_sets_v2.json").read_text())}
    ims = [x for x in rs if x["kind_req"] == "images" and x["executed"]]
    rep["image_control"] = {
        "label": "exploratory: identical input for both pair members; 'accuracy' is undefined",
        "n_executed": len(ims), "n_planned": sum(x["kind_req"] == "images" for x in rs),
        "categories": dict(Counter(x["category"] for x in ims)),
        "named_lead_object": prop(sum(x["label"] == sets[x["pair_id"]]["lead_object"] for x in ims if x["label"]),
                                  sum(1 for x in ims if x["label"])),
        "by_lead_is_A": {str(b): prop(sum(x["label"] == sets[x["pair_id"]]["lead_object"] for x in ims
                                          if x["label"] and sets[x["pair_id"]]["lead_is_event_A_actor"] == b),
                                      sum(1 for x in ims if x["label"] and sets[x["pair_id"]]["lead_is_event_A_actor"] == b))
                         for b in (True, False)}}
    L = ledger or Ledger()
    t = L.totals()
    rep["accounting"] = {"main_phase": t.get("main"), "list_price_equivalent_total_usd": round(sum(_usd(v) for v in t.values()), 6),
                         "monetary_total_usd": round(sum(v.get("monetary_usd", 0) for v in t.values()), 6),
                         "allowance_video_seconds_used": L.video_seconds_used()}
    return rep


if __name__ == "__main__":
    args = sys.argv[1:]
    runs = {s: (Path(a).resolve() if a != "-" else None) for s, a in zip(("M1", "M2", "M3"), args)}
    for s in ("M1", "M2", "M3"):
        runs.setdefault(s, None)
    rep = analyse(runs)
    out = ROOT / "results" / "main"
    out.mkdir(parents=True, exist_ok=True)
    (out / "main-analysis.json").write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({"primary": rep["primary"]["test"], "stages_executed": rep["stages_executed"]}, indent=1, default=str))
