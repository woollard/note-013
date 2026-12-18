"""Note 13 main-study frozen plans, M3 derivation and pre-execution integrity (no network).

  python3 -m n13.main_plans freeze                      -> plans/main-m1, main-m2, main-m3-candidates
  python3 -m n13.main_plans integrity <plan_dir>        -> JSON; exit 1 on any failure
  python3 -m n13.main_plans derive-m3 <m1 run> <m2 run> -> plans/main-m3 (frozen rule; emits ids only)

Stage boundaries (frozen; docs/NOTE13-STAGED-EXECUTION.md):
  main-m1  even-parity half-blocks: 24 primary pairs (8 per interior kind) + 8 direction pairs
  main-m2  odd-parity half-blocks: the other 24 primary pairs + 8 direction pairs
  main-m3  conditional recognition (<= 5 families, frozen rule below) followed by the 48 image calls
Within M1 and M2 the order is presentation_order(stage requests, stage seed): pair members are
never adjacent. M3's candidate plan fixes the order of all 48 recognition pairs and of the 48 image
calls; main-m3 keeps the selected recognition requests in that relative order, then all images.

Conditional-recognition rule (frozen, mechanical):
  a family qualifies iff its primary pair was EXECUTED (both members answered) and its outcome is
  not both_correct (both_incorrect, invariant_A, invariant_B, or incomplete = a non-valid answer).
  Qualifying families are taken in the frozen order in which their primary pair first appears in
  main-m1 then main-m2, up to 5 families (10 videos). Further qualifying families are listed as
  "not executed (contingency limit)". The derivation writes only the plan and request ids.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from .integrity import check as base_integrity
from .plans import PARAMS, _uploads, _video_request
from .runner import freeze_plan, load_plan, presentation_order, sha256_file
from .main_build import SET

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "stimuli" / SET
SEEDS = {"main-m1": 1313_1001, "main-m2": 1313_1002, "main-m3-candidates": 1313_1003}
MAX_COND_FAMILIES = 5
STATUS = {"main-m1": "AUTHORISED (owner 2026-11-26): main study stage M1",
          "main-m2": "FROZEN; runs only after a settled dashboard reading and owner authorisation",
          "main-m3-candidates": "FROZEN candidate pool; never run directly. main-m3 is derived by the frozen rule"}


def _man():
    return [json.loads(x) for x in (D / "manifest.jsonl").read_text().splitlines()]


def _base(plan_id, stage, R, extra=None):
    p = {"plan_id": plan_id, "phase": "main", "status": STATUS.get(plan_id, ""), "stage": stage,
         "stimulus_set": SET, "stimulus_dir": str(D.relative_to(ROOT)),
         "stimulus_manifest_sha256": sha256_file(D / "manifest.jsonl"), "model_name": "pegasus1.6",
         "max_retries": 2, "order_seed": SEEDS.get(plan_id), "settlement_model": "A_list_price",
         "protocol": "docs/NOTE13-STAGED-EXECUTION.md", "design": "docs/MAIN-STUDY-PROPOSAL.md (rev. 2)",
         "analysis": "src/n13/main_analysis.py", "uploads": _uploads(D, [r for r in R if r["kind"] == "video"]),
         "requests": R}
    p.update(extra or {})
    return p


def _req(m, stage, purpose):
    r = _video_request(m, f"{stage}-{m['video_id']}", purpose)
    r.update(scientific=True, pair_eligible=True, stage=stage)
    return r


def stage_plan(stage: str) -> dict:
    R = [_req(m, stage, f"{m['params']['role_in_study']} {m['kind']} {m['params'].get('anchor', '')} {m['role']}".replace("  ", " "))
         for m in _man() if m["params"].get("stage") == stage]
    pid = {"M1": "main-m1", "M2": "main-m2"}[stage]
    return _base(pid, stage, presentation_order(R, SEEDS[pid]))


def image_request(s: dict, m1: dict) -> dict:
    files = sorted((D / s["dir"]).glob("img*.png"))
    return {"request_id": f"M3-img-{s['pair_id']}", "kind": "images", "stage": "M3", "scientific": True,
            "purpose": f"unordered images v2 {m1['kind']} lead={'A' if s['lead_is_event_A_actor'] else 'B'}",
            "images": [{"name": f.stem, "file": str(f.relative_to(D)), "sha256": sha256_file(f)} for f in files],
            "prompt": s["prompt"].replace("This video shows", "These images show"),
            "options": m1["prompt"]["options"], "response_format_variant": "pattern",
            "response_format": {"type": "json_schema", "json_schema": m1["prompt"]["response_schema"]},
            "params": dict(PARAMS), "pair_key": None, "pair_id": s["pair_id"]}


def m3_candidates() -> dict:
    man = _man()
    rec = [_req(m, "M3", f"conditional recognition {m['kind']} {m['role']}") for m in man
           if m["params"].get("role_in_study") == "conditional_recognition_candidate"]
    for r, m in zip(rec, [m for m in man if m["params"].get("role_in_study") == "conditional_recognition_candidate"]):
        r["for_primary_pair"] = m["params"]["for_primary_pair"]
    rec = presentation_order(rec, SEEDS["main-m3-candidates"])
    by_pid = {(m["pair_id"], m["role"]): m for m in man}
    sets = json.loads((D / "image_sets_v2.json").read_text())
    imgs = [image_request(s, by_pid[(s["pair_id"], "v1")]) for s in sets]
    imgs = presentation_order(imgs, SEEDS["main-m3-candidates"] + 1)
    return _base("main-m3-candidates", "M3", rec + imgs, {
        "selection_rule": __doc__.split("Conditional-recognition rule (frozen, mechanical):")[1].strip(),
        "max_conditional_families": MAX_COND_FAMILIES})


def _executed_outcomes(plan_dir: Path, run_dir: Path) -> list[tuple[str, str | None]]:
    """[(primary pair_id, outcome or None if not executed)] in frozen plan order of first appearance.
    Reads labels mechanically; no aggregate is computed or printed."""
    from .scoring import pair_outcome
    plan, _ = load_plan(plan_dir)
    man = {m["video_id"]: m for m in _man()}
    res = {}
    if (run_dir / "events.jsonl").exists():
        for e in map(json.loads, (run_dir / "events.jsonl").read_text().splitlines()):
            if e.get("event") == "result":
                res[e["request_id"]] = e
    seen, by = [], {}
    for r in plan["requests"]:
        m = man[r["video_id"]]
        if m["params"]["role_in_study"] != "primary":
            continue
        if m["pair_id"] not in by:
            seen.append(m["pair_id"])
        e = res.get(r["request_id"])
        ans = e is not None and e.get("outcome") == "answered"
        by.setdefault(m["pair_id"], {})[m["role"]] = ((e.get("parsed") or {}).get("label") if ans else None, ans, m["oracle"])
    out = []
    for pid in seen:
        mm = by[pid]
        if not (mm["v1"][1] and mm["v2"][1]):
            out.append((pid, None))
        else:
            out.append((pid, pair_outcome(mm["v1"][0], mm["v2"][0], mm["v1"][2], mm["v2"][2])))
    return out


def derive_m3(m1_run: Path | None, m2_run: Path | None, cand_dir: Path = ROOT / "plans" / "main-m3-candidates") -> dict:
    cand, ch = load_plan(cand_dir)
    outcomes = []
    for pd, rd in ((ROOT / "plans" / "main-m1", m1_run), (ROOT / "plans" / "main-m2", m2_run)):
        if rd is not None:
            outcomes += _executed_outcomes(pd, rd)
    qual = [pid for pid, oc in outcomes if oc is not None and oc != "both_correct"]
    take, over = qual[:MAX_COND_FAMILIES], qual[MAX_COND_FAMILIES:]
    rec = [r for r in cand["requests"] if r["kind"] == "video" and r["for_primary_pair"] in take]
    order_rule = "candidate-plan relative order"
    if any(rec[i]["pair_key"] == rec[i - 1]["pair_key"] for i in range(1, len(rec))):
        rec, order_rule = presentation_order(rec, cand["order_seed"]), "fallback presentation_order(selected, candidate seed)"
    imgs = [r for r in cand["requests"] if r["kind"] == "images"]
    p = dict(cand)
    p.update(plan_id="main-m3", status="derived by the frozen conditional-recognition rule; runs only after owner authorisation",
             requests=rec + imgs, uploads=_uploads(D, rec),
             derived_from={"plan_id": "main-m3-candidates", "plan_sha256": ch, "order_rule": order_rule,
                           "selected_primary_pairs": take,
                           "not_executed_contingency_limit": over,
                           "runs_used": [str(x) for x in (m1_run, m2_run) if x is not None]})
    return p


def integrity(plan_dir: Path) -> dict:
    """Base checks I1-I7 (n13.integrity) plus main-specific M1-M6."""
    rep = base_integrity(plan_dir)
    plan, h = load_plan(plan_dir)
    man = {m["video_id"]: m for m in _man()}
    ver = {p["pair_id"]: p for p in json.loads((D / "verification.json").read_text())["pairs"]}
    vids = [r for r in plan["requests"] if r["kind"] == "video"]
    c = rep["checks"]
    need = {"B_interior": {"D4_decoded_multiset", "D5_decoded_open_close", "D10_decoded_endpoints_identical",
                           "6b_pixel_oracle_decoded_matches", "4_multiset"},
            "A_direction": {"D11_decoded_reversal", "6b_pixel_oracle_decoded_matches"},
            "C_recognition": {"4c_recognition_matched_structure", "6b_pixel_oracle_decoded_matches"}}
    bad = []
    for r in vids:
        m = man[r["video_id"]]
        oks = {x["check"] for x in ver[m["pair_id"]]["checks"] if x["ok"]}
        if not need[m["condition"]] <= oks:
            bad.append((r["request_id"], sorted(need[m["condition"]] - oks)))
    c["M1_required_decoded_endpoint_oracle_checks"] = not bad
    c["M2_stage_membership_matches_manifest"] = all(
        man[r["video_id"]]["params"]["stage"] == plan["stage"] or
        (plan["stage"] == "M3" and man[r["video_id"]]["params"]["stage"] == "M3-candidate") for r in vids)
    ids = [r["request_id"] for r in plan["requests"]]
    c["M3_no_duplicate_requests"] = len(ids) == len(set(ids))
    c["M4_pair_members_not_adjacent"] = not any(
        vids[i]["pair_key"] == vids[i - 1]["pair_key"] for i in range(1, len(vids)))
    pairs = {}
    for r in vids:
        pairs.setdefault(man[r["video_id"]]["pair_id"], []).append(r)
    c["M5_complete_pairs"] = all(len(v) == 2 for v in pairs.values())
    if plan["stage"] == "M3":
        im = [r for r in plan["requests"] if r["kind"] == "images"]
        c["M6_images_after_videos"] = all(r["kind"] == "images" for r in plan["requests"][len(vids):])
        sets = {s["pair_id"]: s for s in json.loads((D / "image_sets_v2.json").read_text())}
        c["M7_image_sets_verified"] = all(sets[r["pair_id"]]["ok"] and
                                          [i["sha256"] for i in r["images"]] == [sha256_file(D / sets[r["pair_id"]]["dir"] / f"img{j:02d}.png")
                                                                                for j in range(len(r["images"]))] for r in im)
    rep.update(n_requests=len(ids), n_video_requests=len(vids), n_pairs=len(pairs),
               video_seconds=sum(r["billable_seconds"] for r in vids),
               all_ok=all(v for v in c.values() if isinstance(v, bool)), failures_main=bad)
    return rep


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "freeze":
        for name, fn in (("main-m1", lambda: stage_plan("M1")), ("main-m2", lambda: stage_plan("M2")),
                         ("main-m3-candidates", m3_candidates)):
            out = ROOT / "plans" / name
            if (out / "plan.json").exists():
                sys.exit(f"{name} already frozen; refusing to overwrite")
            print(name, freeze_plan(fn(), out))
    elif cmd == "integrity":
        rep = integrity(Path(sys.argv[2]).resolve())
        print(json.dumps(rep, indent=1, default=str))
        sys.exit(0 if rep["all_ok"] else 1)
    elif cmd == "derive-m3":
        out = ROOT / "plans" / "main-m3"
        if (out / "plan.json").exists():
            sys.exit("main-m3 already frozen; refusing to overwrite")
        runs = [Path(x).resolve() if x != "-" else None for x in sys.argv[2:4]]
        p = derive_m3(*runs)
        h = freeze_plan(p, out)
        print(json.dumps({"main-m3": h, "n_requests": len(p["requests"]),
                          "selected_request_ids": [r["request_id"] for r in p["requests"] if r["kind"] == "video"]}, indent=1))
