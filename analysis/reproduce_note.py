"""Workflow A: reproduce every numerical result reported in Experiment Note 13 (newly authored).

Offline: no API access, credentials or network. Needs numpy and Pillow only because the original
analysis modules import them transitively (see README, "Computational environment").

What it does
  1. Execution records: request, response, retry and validity accounting from the raw event logs.
  2. Experimental units: the 48 nominal realisations, their 24 scenes and the lowest-index primary
     rule, recomputed with the original n13.scenes code from the stimulus manifest alone.
  3. Runs the ORIGINAL amended analysis (n13.main_analysis_a1, frozen at tag main-analysis-a1) and the
     ORIGINAL superseded family-level analysis (n13.main_analysis, frozen at tag main-frozen) on the
     recorded responses, and compares their output with the frozen result files field by field.
  4. Recomputes the still-image breakdowns that the note reports but that no frozen analysis module
     computes (9/12 and 9/12, first-listed 10/24, first-mentioned 12/24). This step is new code.
  5. Compares each value with analysis/note13_reported.json (values as printed in the note).

  python3 analysis/reproduce_note.py            # writes runs/public-reproduce/reproduction.json
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (FROZEN_A1, FROZEN_ORIGINAL, ROOT, RUNS, STIM, NoLedger, describe, events, manifest,  # noqa: E402
                    output_dir, plan)

from n13 import main_analysis as original_analysis  # noqa: E402
from n13 import main_analysis_a1 as amended_analysis  # noqa: E402
from n13.scenes import primary_realisations, scene_groups  # noqa: E402

REPORTED = json.loads((ROOT / "analysis" / "note13_reported.json").read_text())


def binom_sf(k, n, p):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


# ---------------------------------------------------------------------------------------- 1. records

def execution_records() -> dict:
    out = {}
    for st in ("M1", "M2", "M3"):
        p, ev = plan(st), events(st)
        res = [e for e in ev if e["event"] == "result"]
        starts = [e for e in ev if e["event"] == "attempt_start"]
        ends = [e for e in ev if e["event"] == "attempt_end"]
        out[st] = {
            "planned_requests": len(p["requests"]),
            "video_requests": sum(r["kind"] == "video" for r in p["requests"]),
            "image_requests": sum(r["kind"] == "images" for r in p["requests"]),
            "unique_video_files_uploaded": len(p["uploads"]),
            "results": len(res),
            "outcomes": dict(Counter(e["outcome"] for e in res)),
            "attempts": len(starts),
            "retries": len(starts) - len(res),
            "max_attempt_number": max(e["attempts"] for e in res),
            "http_status": dict(Counter(e["http_status"] for e in ends)),
            "response_categories": dict(Counter(e["parsed"]["category"] for e in res)),
            "finish_reason": dict(Counter(e.get("finish_reason") for e in res)),
            "model_requested": sorted({e["model_requested"] for e in res}),
            "request_params": sorted({json.dumps(r["params"], sort_keys=True) for r in p["requests"]}),
            "images_per_image_request": sorted({len(r["images"]) for r in p["requests"] if r["kind"] == "images"}),
            "first_event": ev[0]["ts"], "last_event": ev[-1]["ts"],
        }
    tot = {k: sum(out[s][k] for s in out) for k in ("planned_requests", "video_requests", "image_requests",
                                                     "results", "attempts", "retries")}
    tot["valid_responses"] = sum(out[s]["response_categories"].get("valid", 0) for s in out)
    tot["answered"] = sum(out[s]["outcomes"].get("answered", 0) for s in out)
    m = manifest()
    vids = {r["file_sha256"] for s in ("M1", "M2") for r in plan(s)["requests"]}
    tot["unique_video_files_submitted"] = len(vids)
    tot["video_ids_submitted"] = len({r["video_id"] for s in ("M1", "M2") for r in plan(s)["requests"]})
    tot["manifest_videos"] = len(m)
    return {"by_stage": out, "total": tot}


# ---------------------------------------------------------------------------------------- 2. units

def units() -> dict:
    m = manifest()
    groups = scene_groups(STIM)                       # original code: scene key from physical attributes
    prim = primary_realisations(STIM)                 # original code: lowest family index per scene
    role = {mm["family"]["family_id"]: mm["params"]["role_in_study"] for mm in m.values() if mm["role"] == "v1"
            and mm["params"]["role_in_study"] in ("primary", "direction_control")}
    by_fam = {}
    for mm in m.values():
        if mm["params"].get("role_in_study") in ("primary", "direction_control"):
            by_fam.setdefault(mm["family"]["family_id"], {})[mm["role"]] = mm
    interior = [f for f, r in role.items() if r == "primary"]
    direction = [f for f, r in role.items() if r == "direction_control"]
    rel = Counter()
    for f, p in prim.items():
        if f not in by_fam:
            continue
        for t in p["twins"]:
            a, b = by_fam[f], by_fam[t]
            same = {a["v1"]["file_sha256"], a["v2"]["file_sha256"]} == {b["v1"]["file_sha256"], b["v2"]["file_sha256"]}
            same_prompt = a["v1"]["prompt"]["text"] == b["v1"]["prompt"]["text"]
            rel[(a["v1"]["kind"] != "vertical", "exact_duplicate" if same and same_prompt else
                 "option_order_replicate" if same else "placement_replicate")] += 1
    prim_int = [f for f in prim if role.get(f) == "primary"]
    return {
        "nominal_interior_realisations": len(interior),
        "interior_scenes": sum(1 for k, v in groups.items() if role.get(v[0]) == "primary"),
        "realisations_per_interior_scene": dict(Counter(len(v) for k, v in groups.items() if role.get(v[0]) == "primary")),
        "primary_interior_by_kind": dict(Counter(by_fam[f]["v1"]["kind"] for f in prim_int)),
        "primary_interior_by_anchor": dict(Counter(by_fam[f]["v1"]["params"]["anchor"] for f in prim_int)),
        "interior_twins": {k[1]: v for k, v in rel.items() if k[0]},
        "nominal_direction_realisations": len(direction),
        "direction_scenes": sum(1 for k, v in groups.items() if role.get(v[0]) == "direction_control"),
        "direction_twins": {k[1]: v for k, v in rel.items() if not k[0]},
        "primary_rule_is_lowest_index": all(int(f.rsplit("-", 1)[1]) < min(int(t.rsplit("-", 1)[1]) for t in p["twins"])
                                            for f, p in prim.items() if p["twins"]),
        "primary_families": sorted(prim_int),
        "matches_frozen_audit_scene_ids": _audit_scene_ids_match(),
    }


def _audit_scene_ids_match() -> bool:
    audit = json.loads((ROOT / "results" / "main" / "amendment1-audit.json").read_text())
    return audit["scene_ids"] == amended_analysis.scene_ids()


# ---------------------------------------------------------------------------------------- 3. analyses

def compare(frozen: dict, new: dict, ignore: tuple) -> dict:
    new = json.loads(json.dumps(new, default=str))
    diffs = [k for k in set(frozen) | set(new) if k not in ignore and frozen.get(k) != new.get(k)]
    return {"identical_fields": sorted(k for k in frozen if k not in ignore and k not in diffs),
            "differing_fields": sorted(diffs), "ignored_fields": list(ignore)}


def original_analyses(out: Path) -> dict:
    runs = {s: RUNS[s].resolve() for s in ("M1", "M2", "M3")}
    a1 = amended_analysis.analyse(runs, ledger=NoLedger())
    sup = original_analysis.analyse(runs, ledger=NoLedger())
    (out / "main-analysis-a1.json").write_text(json.dumps(a1, indent=1, default=str))
    (out / "main-analysis-original-superseded.json").write_text(json.dumps(sup, indent=1, default=str))
    return {"a1": a1, "superseded": sup,
            "a1_vs_frozen": compare(json.loads(FROZEN_A1.read_text()), a1, ("accounting",)),
            "superseded_vs_frozen": compare(json.loads(FROZEN_ORIGINAL.read_text()), sup, ("accounting", "runs"))}


# ---------------------------------------------------------------------------------------- 4. images

def image_breakdowns() -> dict:
    """Scene-level still-image control on the 24 primary realisations (new code, from raw records)."""
    m = manifest()
    prim = primary_realisations(STIM)
    sets = {s["pair_id"]: s for s in json.loads((STIM / "image_sets_v2.json").read_text())}
    res = {e["request_id"]: e for e in events("M3") if e["event"] == "result"}
    rows, twins = [], {}
    for r in plan("M3")["requests"]:
        s = sets[r["pair_id"]]
        mm = m[s["videos"][0]]
        fam = mm["family"]
        objs = {o["obj_id"]: o for o in fam["objects"]}
        e = res[r["request_id"]]
        ans = json.loads(e["data"])["answer"]
        lab = e["parsed"]["label"]
        row = {"family": fam["family_id"], "primary": fam["family_id"] in prim, "answer": ans, "label": lab,
               "valid": e["parsed"]["category"] == "valid",
               "lead_object": s["lead_object"], "lead_is_event_A_actor": s["lead_is_event_A_actor"],
               "named_lead": lab == s["lead_object"], "named_event_A_actor": lab == fam["actor_a"],
               "named_first_listed_option": ans == r["options"][0]["text"],
               "named_first_mentioned_object": lab == fam["mention_first"],
               "answer_text_check": ans == describe(objs[lab])}
        rows.append(row)
        twins.setdefault(next(k for k, v in scene_groups(STIM).items() if fam["family_id"] in v), []).append(row)
    p = [x for x in rows if x["primary"]]

    def frac(rs, key):
        return {"k": sum(x[key] for x in rs), "n": len(rs)}
    return {
        "n_requests": len(rows), "n_primary_scenes": len(p), "all_valid": all(x["valid"] for x in rows),
        "named_lead": frac(p, "named_lead"),
        "named_lead_when_lead_is_A": frac([x for x in p if x["lead_is_event_A_actor"]], "named_lead"),
        "named_lead_when_lead_is_not_A": frac([x for x in p if not x["lead_is_event_A_actor"]], "named_lead"),
        "named_event_A_actor": frac(p, "named_event_A_actor"),
        "named_first_listed_option": frac(p, "named_first_listed_option"),
        "named_first_mentioned_object": frac(p, "named_first_mentioned_object"),
        "twin_requests_identical_answer": {"k": sum(len({x["answer"] for x in v}) == 1 for v in twins.values()),
                                           "n": len(twins)},
        "answer_text_consistent_with_label": all(x["answer_text_check"] for x in rows),
    }


# ---------------------------------------------------------------------------------------- 5. compare

def fmt(k, n):
    return f"{k}/{n}"


def build_checks(rec, un, an, im) -> list[tuple]:
    a1 = an["a1"]
    pr = a1["primary"]
    t = pr["test"]
    R = REPORTED
    k, n = t["k"], t["n"]
    lb_exact = (0.025) ** (1 / n) if k == n else None
    checks = [
        ("population", "main-study requests", rec["total"]["planned_requests"], R["requests"]),
        ("population", "valid responses", rec["total"]["valid_responses"], R["valid_responses"]),
        ("population", "retries", rec["total"]["retries"], R["retries"]),
        ("population", "nominal interior realisations", un["nominal_interior_realisations"], R["nominal_realisations"]),
        ("population", "independent interior scenes", un["interior_scenes"], R["independent_scenes"]),
        ("population", "primary scenes per kind", un["primary_interior_by_kind"], R["scenes_per_kind"]),
        ("population", "direction-control scenes", un["direction_scenes"], R["direction_scenes"]),
        ("primary", "strict paired accuracy", fmt(k, n), R["primary"]["paired"]),
        ("primary", "rate", round(k / n, 2), R["primary"]["rate"]),
        ("primary", "95% CI (3 dp)", [round(x, 3) for x in t["ci95"]], R["primary"]["ci95"]),
        ("primary", "one-sided exact binomial p (3 sig. fig.)", float(f"{t['p_value']:.3g}"), R["primary"]["p"]),
        ("primary", "p equals 0.25**24 exactly", t["p_value"] == 0.25 ** 24 == binom_sf(24, 24, 0.25), True),
        ("primary", "closed-form CI lower bound (0.025**(1/24), 4 dp)", round(lb_exact, 4), t["ci95"][0]),
    ]
    for kd in ("rise", "region", "pulse"):
        s = a1["primary_by_kind"][kd]["paired_accuracy_strict"]
        checks.append(("by kind", kd, fmt(s["k"], s["n"]), R["by_kind"][kd]))
    for an_, lab in (("onset", "onset"), ("centre", "center"), ("offset", "offset")):
        s = a1["primary_by_anchor"][an_]["paired_accuracy_strict"]
        checks.append(("by placement", lab, fmt(s["k"], s["n"]), R["by_placement"][lab]))
    pa = a1["placement_replicates"]["outcome_agreement"]
    checks += [
        ("robustness", "placement replicates agree", fmt(pa["k"], pa["n"]), R["placement_agreement"]),
        ("robustness", "duplicate-video comparisons identical", a1["exact_duplicates_interior"]["videos_identical_response"],
         R["duplicate_agreement"]),
        ("control", "direction reversal, strictly correct scenes",
         fmt(a1["direction_control"]["primary_scenes"]["paired_accuracy_strict"]["k"],
             a1["direction_control"]["primary_scenes"]["paired_accuracy_strict"]["n"]), R["direction"]),
    ]
    il = a1["image_control"]["named_lead_object"]
    checks += [
        ("still images", "selects leading-still object (frozen analysis)", fmt(il["k"], il["n"]), R["images"]["lead"]),
        ("still images", "selects leading-still object (recomputed)", fmt(im["named_lead"]["k"], im["named_lead"]["n"]),
         R["images"]["lead"]),
        ("still images", "proportion", il["rate"], R["images"]["rate"]),
        ("still images", "95% CI (3 dp)", [round(x, 3) for x in il["ci95"]], R["images"]["ci95"]),
        ("still images", "lead is chronologically first", fmt(**im["named_lead_when_lead_is_A"]), R["images"]["lead_is_first"]),
        ("still images", "lead is not chronologically first", fmt(**im["named_lead_when_lead_is_not_A"]),
         R["images"]["lead_is_not_first"]),
        ("still images", "selects first-listed answer", fmt(**im["named_first_listed_option"]), R["images"]["first_listed"]),
        ("still images", "selects first-mentioned object", fmt(**im["named_first_mentioned_object"]),
         R["images"]["first_mentioned"]),
    ]
    return checks


def main() -> int:
    out = output_dir("public-reproduce")
    rec = execution_records()
    un = units()
    an = original_analyses(out)
    im = image_breakdowns()
    checks = build_checks(rec, un, an, im)
    ok_all = True
    print(f"Experiment Note 13 - reproduction of reported values ({len(checks)} checks)\n")
    print(f"{'section':<14} {'quantity':<46} {'reproduced':<22} {'note':<22} ")
    rows = []
    for sec, name, got, want in checks:
        ok = got == want
        ok_all &= ok
        rows.append({"section": sec, "quantity": name, "reproduced": got, "reported": want, "match": ok})
        print(f"{sec:<14} {name:<46} {str(got):<22} {str(want):<22} {'ok' if ok else 'MISMATCH'}")
    struct = {
        "a1_fields_identical_to_frozen": not an["a1_vs_frozen"]["differing_fields"],
        "superseded_fields_identical_to_frozen": not an["superseded_vs_frozen"]["differing_fields"],
        "scene_ids_match_frozen_audit": un["matches_frozen_audit_scene_ids"],
        "primary_rule_lowest_index": un["primary_rule_is_lowest_index"],
        "image_twin_requests_identical": im["twin_requests_identical_answer"]["k"] == im["twin_requests_identical_answer"]["n"],
    }
    print()
    for k, v in struct.items():
        print(f"{'structure':<14} {k:<46} {str(v):<22} {'':<22} {'ok' if v else 'MISMATCH'}")
        ok_all &= v
    report = {"checks": rows, "structure": struct, "execution_records": rec, "units": un,
              "original_analyses_vs_frozen": {"a1": an["a1_vs_frozen"], "superseded": an["superseded_vs_frozen"]},
              "image_control_breakdowns_new_code": im, "ALL_MATCH": ok_all}
    (out / "reproduction.json").write_text(json.dumps(report, indent=1, default=str))
    print(f"\n{'ALL MATCH' if ok_all else 'MISMATCHES FOUND'}; written to {out.relative_to(ROOT)}/")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
