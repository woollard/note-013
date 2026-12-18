"""Stage-1 pilot analysis. Written and committed BEFORE any Stage-1 response existed
(docs/GATES-STAGE1.md). Calibration only; not a hypothesis test.

  python3 -m n13.stage1 <plan_dir> <run_dir>   -> <run_dir>/stage1-analysis.json + printed summary
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from math import comb
from pathlib import Path

from .ledger import Ledger, _usd
from .runner import load_plan
from .scoring import pair_outcome

ROOT = Path(__file__).resolve().parents[2]
INTERIOR = ("rise", "region", "pulse")
DIRECTION = ("vertical", "approach")


# ---------------------------------------------------------------- exact binomial CI

def _cdf(k, n, p):
    return sum(comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(0, k + 1))


def clopper_pearson(k: int, n: int, alpha: float = 0.05):
    """Exact (Clopper-Pearson) two-sided interval, by bisection on the binomial CDF."""
    if n == 0:
        return [None, None]
    lower = 0.0 if k == 0 else _invert_lower(k, n, alpha)
    upper = 1.0 if k == n else _invert_upper(k, n, alpha)
    return [round(lower, 4), round(upper, 4)]


def _invert_lower(k, n, alpha):
    lo, hi = 0.0, 1.0            # find p with P(X >= k | p) = alpha/2  (increasing in p)
    for _ in range(60):
        mid = (lo + hi) / 2
        if 1 - _cdf(k - 1, n, mid) < alpha / 2:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _invert_upper(k, n, alpha):
    lo, hi = 0.0, 1.0            # find p with P(X <= k | p) = alpha/2  (decreasing in p)
    for _ in range(60):
        mid = (lo + hi) / 2
        if _cdf(k, n, mid) > alpha / 2:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def prop(k, n):
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None, "ci95": clopper_pearson(k, n)}


# ---------------------------------------------------------------- analysis

def load(plan_dir: Path, run_dir: Path):
    plan, h = load_plan(plan_dir)
    d = ROOT / plan["stimulus_dir"]
    man = {m["video_id"]: m for m in map(json.loads, (d / "manifest.jsonl").read_text().splitlines())}
    evs = [json.loads(x) for x in (run_dir / "events.jsonl").read_text().splitlines() if x.strip()]
    res = {e["request_id"]: e for e in evs if e["event"] == "result"}
    rows = []
    for r in plan["requests"]:
        m = man[r["video_id"]]
        e = res.get(r["request_id"], {})
        parsed = e.get("parsed") or {}
        fam = m["family"]
        objs = {o["obj_id"]: o for o in fam["objects"]}
        opts = [o["label"] for o in r["options"]]
        lab = parsed.get("label")
        rows.append({"request_id": r["request_id"], "video_id": r["video_id"], "pair_id": m["pair_id"], "role": m["role"],
                     "condition": m["condition"], "kind": m["kind"], "family": fam["family_id"],
                     "outcome": e.get("outcome", "missing"), "category": parsed.get("category", "no_response"),
                     "label": lab, "oracle": m["oracle"], "options": opts, "objects": objs,
                     "actor_a": fam["actor_a"], "mention_first": fam["mention_first"], "data": e.get("data"),
                     "pair_eligible": bool(r.get("pair_eligible"))})
    return plan, h, rows


def _attr_breakdown(rows, key_fn):
    acc = defaultdict(lambda: [0, 0])
    for x in rows:
        k = key_fn(x)
        acc[k][1] += 1
        acc[k][0] += int(x["label"] is not None and x["label"] == x["oracle"])
    return {str(k): prop(*v) for k, v in sorted(acc.items(), key=lambda kv: str(kv[0]))}


def _choice_prefs(rows, interior=True):
    """Among VALID answers: which option position / side / colour / shape was chosen."""
    v = [x for x in rows if x["category"] == "valid"]
    out = {"n_valid": len(v), "chose_first_option": prop(sum(x["label"] == x["options"][0] for x in v), len(v))}
    if interior and v:
        out["chose_left_object"] = prop(sum(x["objects"][x["label"]]["side"] == "left" for x in v), len(v))
        out["chose_mention_first"] = prop(sum(x["label"] == x["mention_first"] for x in v), len(v))
        out["chose_colour"] = dict(Counter(x["objects"][x["label"]]["color"] for x in v))
        out["chose_shape"] = dict(Counter(x["objects"][x["label"]]["shape"] for x in v))
        out["colour_presented"] = dict(Counter(o["color"] for x in v for o in x["objects"].values()))
        out["shape_presented"] = dict(Counter(o["shape"] for x in v for o in x["objects"].values()))
    elif v:
        out["chose_label"] = dict(Counter(x["label"] for x in v))
    return out


def _pairs(rows):
    by = defaultdict(dict)
    for x in rows:
        if x["pair_eligible"]:
            by[x["pair_id"]][x["role"]] = x
    out = {}
    for pid, mm in by.items():
        if set(mm) == {"v1", "v2"}:
            out[pid] = pair_outcome(mm["v1"]["label"], mm["v2"]["label"], mm["v1"]["oracle"], mm["v2"]["oracle"])
    return out


def analyse(plan_dir: Path, run_dir: Path, ledger: Ledger | None = None) -> dict:
    plan, h, rows = load(plan_dir, run_dir)
    pairs = _pairs(rows)
    rep = {"plan_sha256": h, "n_requests": len(rows), "missing": [x["request_id"] for x in rows if x["outcome"] == "missing"]}
    # validity
    cat = Counter(x["category"] for x in rows)
    rep["validity"] = {"overall": {**prop(cat["valid"], len(rows)), "categories": dict(cat)},
                       "by_kind": {k: {**prop(sum(x["category"] == "valid" for x in rows if x["kind"] == k),
                                               sum(x["kind"] == k for x in rows)),
                                       "non_valid": sum(x["category"] != "valid" for x in rows if x["kind"] == k)}
                                   for k in INTERIOR + DIRECTION}}
    # recognition and direction
    for cond, kinds, name in (("C_recognition", INTERIOR, "recognition"), ("A_direction", DIRECTION, "direction")):
        sec = {}
        for k in kinds:
            rk = [x for x in rows if x["condition"] == cond and x["kind"] == k]
            po = Counter(o for pid, o in pairs.items() if any(x["pair_id"] == pid for x in rk))
            n_pairs = sum(po.values())
            sec[k] = {"individual_correct_strict": prop(sum(x["label"] == x["oracle"] for x in rk), len(rk)),
                      "individual_correct_valid_only": prop(sum(x["label"] == x["oracle"] for x in rk if x["category"] == "valid"),
                                                            sum(x["category"] == "valid" for x in rk)),
                      "pairs_both_correct": prop(po["both_correct"], n_pairs), "pair_outcomes": dict(po)}
        allr = [x for x in rows if x["condition"] == cond]
        sec["_pooled"] = {"individual_correct_strict": prop(sum(x["label"] == x["oracle"] for x in allr), len(allr))}
        if cond == "C_recognition":
            sec["_by_target_object"] = {
                "colour": _attr_breakdown(allr, lambda x: x["objects"][x["oracle"]]["color"]),
                "shape": _attr_breakdown(allr, lambda x: x["objects"][x["oracle"]]["shape"]),
                "side": _attr_breakdown(allr, lambda x: x["objects"][x["oracle"]]["side"]),
                "option_position": _attr_breakdown(allr, lambda x: x["options"].index(x["oracle"])),
                "mention_first": _attr_breakdown(allr, lambda x: x["oracle"] == x["mention_first"])}
            sec["_choice_preferences_valid"] = _choice_prefs(allr, True)
        else:
            sec["_by_correct_label"] = _attr_breakdown(allr, lambda x: x["oracle"])
            sec["_choice_preferences_valid"] = _choice_prefs(allr, False)
        rep[name] = sec
    # endpoint-only
    ep = [x for x in rows if x["condition"] == "E_endpoint"]
    rep["endpoint"] = {
        "interior": [{"kind": x["kind"], "family": x["family"], "category": x["category"], "data": x["data"],
                      "chose": (x["objects"][x["label"]] if x["label"] in x["objects"] else None),
                      "chose_option_position": x["options"].index(x["label"]) if x["label"] in x["options"] else None,
                      "matches_event_A_actor": (x["label"] == x["actor_a"]) if x["label"] else None}
                     for x in ep if x["kind"] in INTERIOR],
        "direction": [{"kind": x["kind"], "family": x["family"], "role": x["role"], "category": x["category"],
                       "label": x["label"], "oracle": x["oracle"], "correct": x["label"] == x["oracle"] if x["label"] else None}
                      for x in ep if x["kind"] in DIRECTION]}
    # gates (thresholds fixed in docs/GATES-STAGE1.md before execution)
    g = {}
    nonvalid = len(rows) - cat["valid"]
    g["G1_response_validity"] = {"criterion": "<= 2 of 47 non-valid overall and <= 1 non-valid per kind",
                                 "overall_non_valid": nonvalid,
                                 "per_kind_non_valid": {k: v["non_valid"] for k, v in rep["validity"]["by_kind"].items()}}
    g["G1_response_validity"]["pass"] = nonvalid <= 2 and all(v <= 1 for v in g["G1_response_validity"]["per_kind_non_valid"].values())
    g["G2_recognition"] = {}
    for k in INTERIOR:
        s = rep["recognition"][k]
        ok = s["pairs_both_correct"]["k"] >= 3 and s["individual_correct_strict"]["k"] >= 7 \
            and s["pairs_both_correct"]["n"] == 4 and s["individual_correct_strict"]["n"] == 8
        g["G2_recognition"][k] = {"pairs_both_correct": f"{s['pairs_both_correct']['k']}/{s['pairs_both_correct']['n']}",
                                  "individual": f"{s['individual_correct_strict']['k']}/{s['individual_correct_strict']['n']}",
                                  "criterion": ">= 3/4 pairs and >= 7/8 individual", "pass": ok}
    g["G3_direction"] = {}
    for k in DIRECTION:
        s = rep["direction"][k]
        ok = s["pairs_both_correct"]["k"] >= 3 and s["pairs_both_correct"]["n"] == 4
        g["G3_direction"][k] = {"pairs_both_correct": f"{s['pairs_both_correct']['k']}/{s['pairs_both_correct']['n']}",
                                "criterion": ">= 3/4 pairs", "pass": ok}
    matches = [e["matches_event_A_actor"] for e in rep["endpoint"]["interior"] if e["matches_event_A_actor"] is not None]
    g["G4_endpoint"] = {"descriptive": True,
                        "interior_matches_event_A_actor": f"{sum(matches)}/{len(matches)}",
                        "leakage_investigation_triggered": len(matches) == 3 and all(matches),
                        "rule": "investigate if all 3 interior endpoint answers name the family's event-A actor (p = 0.125 under no leakage)"}
    rep["gates"] = g
    rep["stage2_allowed_kinds"] = [k for k in INTERIOR if g["G2_recognition"][k]["pass"]] if g["G1_response_validity"]["pass"] else []
    any_dir = any(v["pass"] for v in g["G3_direction"].values())
    rep["instrument_decision"] = (
        "STOP: response format invalid (G1)" if not g["G1_response_validity"]["pass"] else
        "STOP: no event kind recognised (G2)" if not rep["stage2_allowed_kinds"] else
        "STOP: direction positive control failed for both kinds (G3)" if not any_dir else
        "OWNER DECISION: one direction kind failed (G3)" if not all(v["pass"] for v in g["G3_direction"].values()) else
        "Gates passed: Stage 2 may be recommended for the listed kinds (requires owner authorisation)")
    # accounting
    L = ledger or Ledger()
    t = L.totals()
    rep["accounting"] = {"pilot": t.get("pilot", {}), "all_phases": t,
                         "list_price_equivalent_total_usd": round(sum(_usd(v) for v in t.values()), 6),
                         "monetary_total_usd": round(sum(v.get("monetary_usd", 0) for v in t.values()), 6),
                         "allowance_video_seconds_used": L.video_seconds_used(),
                         "allowance_video_seconds_cap": L.auth.get("total_video_seconds_cap")}
    return rep


if __name__ == "__main__":
    pd, rd = Path(sys.argv[1]), Path(sys.argv[2])
    rep = analyse(pd, rd)
    (rd / "stage1-analysis.json").write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({"gates": rep["gates"], "decision": rep["instrument_decision"], "validity": rep["validity"]["overall"],
                      "accounting": {k: rep["accounting"][k] for k in ("list_price_equivalent_total_usd", "monetary_total_usd",
                                                                      "allowance_video_seconds_used")}}, indent=1))
