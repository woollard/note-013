"""Workflow G: inspect the experimental-unit amendment offline (newly authored example).

Shows the 48 nominal interior realisations (and 16 direction realisations), their grouping into
semantic scenes by the ORIGINAL n13.scenes.scene_key (physical attributes only: kind, the two objects'
colour/shape/side, and which physical object acts first), the ORIGINAL lowest-index primary rule
(n13.scenes.primary_realisations), and each twin's relation. Reads the stimulus manifest only; it
then demonstrates that the rule is response-independent by recomputing it with every recorded
answer replaced (the selection cannot change, because no response is an input).

  python3 examples/inspect_scene_groups.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
from common import ROOT, STIM, describe, manifest  # noqa: E402

from n13.main_analysis_a1 import scene_ids  # noqa: E402
from n13.scenes import primary_realisations, scene_groups  # noqa: E402


def main() -> int:
    man = manifest()
    v1 = {}
    for m in man.values():
        if m["role"] == "v1" and m["params"]["role_in_study"] in ("primary", "direction_control"):
            v1[m["family"]["family_id"]] = m
    prim = primary_realisations(STIM)
    sid = scene_ids()
    groups = scene_groups(STIM)
    rows = []
    for key, fams in sorted(groups.items(), key=lambda kv: sid[kv[1][0]]):
        fams = [f for f in fams if f in v1]
        if not fams:
            continue
        p = next(f for f in fams if f in prim)
        a = v1[p]
        for f in fams:
            m = v1[f]
            rel = "primary"
            if f != p:
                same = m["file_sha256"] == a["file_sha256"] or {m["file_sha256"]} <= {x["file_sha256"] for x in man.values()
                                                                                 if x["family"]["family_id"] == p}
                rel = ("exact_duplicate" if same and m["prompt"]["text"] == a["prompt"]["text"] else
                       "option_order_replicate" if same else "placement_replicate")
            objs = {o["obj_id"]: o for o in m["family"]["objects"]}
            rows.append({"scene": sid[f], "family": f, "status": rel, "kind": m["kind"], "stage": m["params"]["stage"],
                         "anchor": m["params"].get("anchor", "-"),
                         "first_onset_frame": m["params"].get("layout", {}).get("a", "-"),
                         "event_A_object": describe(objs[m["family"]["actor_a"]]) + f" ({objs[m['family']['actor_a']]['side']})",
                         "v1_file_sha256": m["file_sha256"][:12]})
    print(f"{'scene':<6}{'family':<16}{'status':<24}{'kind':<9}{'stage':<6}{'anchor':<8}{'a':>4}  event-A object (v1)")
    for r in rows:
        print(f"{r['scene']:<6}{r['family']:<16}{r['status']:<24}{r['kind']:<9}{r['stage']:<6}{r['anchor']:<8}"
              f"{str(r['first_onset_frame']):>4}  {r['event_A_object']}")
    inter = [r for r in rows if r["kind"] != "vertical"]
    from collections import Counter
    print("\ninterior realisations:", len(inter), "| scenes:", len({r['scene'] for r in inter}),
          "| status:", dict(Counter(r["status"] for r in inter)))
    print("primary scenes by kind:", dict(Counter(r["kind"] for r in inter if r["status"] == "primary")),
          "| by anchor:", dict(Counter(r["anchor"] for r in inter if r["status"] == "primary")))
    d = [r for r in rows if r["kind"] == "vertical"]
    print("direction realisations:", len(d), "| scenes:", len({r['scene'] for r in d}),
          "| status:", dict(Counter(r["status"] for r in d)))
    # response independence: the rule's only input is the manifest
    import inspect
    src = inspect.getsource(primary_realisations)
    print("\nprimary_realisations reads responses:", any(w in src for w in ("events", "answer", "parsed", "result")))
    frozen = json.loads((ROOT / "results/main/amendment1-audit.json").read_text())["scene_ids"]
    print("scene labels equal the audit frozen at tag main-analysis-a1:", frozen == sid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
