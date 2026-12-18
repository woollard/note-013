"""Note 13 standalone verification. Run from the package root:  python3 scripts/verify.py
Recomputes every principal result from raw/ and stimuli/ (standard library only) and compares
with frozen_results/main-analysis-a1.json. Writes verification/verify_output.json."""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from statlib import clopper_pearson, sf  # noqa: E402

man = {m["video_id"]: m for m in map(json.loads, (ROOT / "stimuli/manifest.jsonl").read_text().splitlines())}


def events(stage):
    out = {}
    for l in (ROOT / f"raw/responses/{stage}/events.jsonl").read_text().splitlines():
        e = json.loads(l)
        if e.get("event") == "result" and e.get("outcome") == "answered":
            out[e["request_id"]] = e
    return out


def plan(pid):
    return json.loads((ROOT / f"raw/plans/{pid}/plan.json").read_text())


def answer(e):
    d = e["data"] if isinstance(e["data"], dict) else json.loads(e["data"])
    return d["answer"]


def scene(m):
    o = {x["obj_id"]: x for x in m["family"]["objects"]}
    a = o[m["family"]["actor_a"]]
    return (m["kind"], tuple(sorted((x["color"], x["shape"], x["side"]) for x in o.values())), (a["color"], a["shape"]))


def text(m, label):
    return next(o["text"] for o in m["prompt"]["options"] if o["label"] == label)


def outcome(m1, a1, m2, a2):
    c1, c2 = a1 == text(m1, m1["oracle"]), a2 == text(m2, m2["oracle"])
    return "both_correct" if c1 and c2 else "both_incorrect" if not (c1 or c2) else ("invariant_A" if c1 else "invariant_B")


ans = {}
for st, pid in (("m1", "main-m1"), ("m2", "main-m2"), ("m3", "main-m3")):
    ev = events(st)
    for r in plan(pid)["requests"]:
        if r["request_id"] in ev:
            ans[r["request_id"]] = (r, answer(ev[r["request_id"]]), ev[r["request_id"]]["data"])

pairs = {}
for rid, (r, a, raw) in ans.items():
    if r["kind"] != "video":
        continue
    m = man[r["video_id"]]
    pairs.setdefault((m["params"]["role_in_study"], m["family"]["family_id"]), {})[m["role"]] = (m, a, raw)
real = {}
for (role, f), v in pairs.items():
    m = v["v1"][0]
    real.setdefault(role, {}).setdefault(scene(m), {})[f] = {"outcome": outcome(*v["v1"][:2], *v["v2"][:2]),
                                                           "anchor": m["params"].get("anchor"), "kind": m["kind"],
                                                           "files": (v["v1"][0]["file_sha256"], v["v2"][0]["file_sha256"]),
                                                           "prompt": m["prompt"]["text"], "answers": (v["v1"][1], v["v2"][1])}


def primary(group):
    return {sc: fams[min(fams, key=lambda x: int(x.rsplit("-", 1)[1]))] for sc, fams in group.items()}


P = primary(real["primary"])
k, n = sum(v["outcome"] == "both_correct" for v in P.values()), len(P)
rep = {"primary": {"k": k, "n": n, "ci95": clopper_pearson(k, n), "p_one_sided_vs_0.25": sf(k, n, 0.25)},
       "by_kind": {kd: f"{sum(v['outcome'] == 'both_correct' for v in P.values() if v['kind'] == kd)}/{sum(v['kind'] == kd for v in P.values())}" for kd in ("rise", "region", "pulse")},
       "by_anchor": {a: f"{sum(v['outcome'] == 'both_correct' for v in P.values() if v['anchor'] == a)}/{sum(v['anchor'] == a for v in P.values())}" for a in ("onset", "centre", "offset")}}
plac = dup = dup_ident = plac_agree = 0
for sc, fams in real["primary"].items():
    a, b = list(fams.values())
    if a["files"] == b["files"] or set(a["files"]) == set(b["files"]):
        dup += 1
        dup_ident += sum(x == y for x, y in zip(a["answers"], b["answers"]))
    else:
        plac += 1
        plac_agree += a["outcome"] == b["outcome"]
rep["placement_replicates"] = f"{plac_agree}/{plac}"
rep["exact_duplicates_identical_answers"] = f"{dup_ident}/{2 * dup}"
D = primary(real["direction_control"])
rep["direction_control"] = f"{sum(v['outcome'] == 'both_correct' for v in D.values())}/{len(D)}"
sets = {s["pair_id"]: s for s in json.loads((ROOT / "stimuli/image_sets_v2.json").read_text())}
prim_f = {min(f, key=lambda x: int(x.rsplit("-", 1)[1])) for f in [list(v) for v in real["primary"].values()]}
img = [(r, a) for r, a, _ in ans.values() if r["kind"] == "images" and r["pair_id"].split("/")[0] in prim_f]
lead = sum(a == text(man[sets[r["pair_id"]]["videos"][0]], sets[r["pair_id"]]["lead_object"]) for r, a in img)
rep["image_control_named_lead"] = {"k": lead, "n": len(img), "ci95": clopper_pearson(lead, len(img))}
rep["requests_answered"] = len(ans)

frozen = json.loads((ROOT / "frozen_results/main-analysis-a1.json").read_text())
checks = {
    "primary_k_n": (k, n) == (frozen["primary"]["paired_accuracy_strict"]["k"], frozen["primary"]["paired_accuracy_strict"]["n"]),
    "primary_ci": rep["primary"]["ci95"] == frozen["primary"]["paired_accuracy_strict"]["ci95"],
    "primary_p": abs(rep["primary"]["p_one_sided_vs_0.25"] - frozen["primary"]["test"]["p_value"]) < 1e-20,
    "placement": rep["placement_replicates"] == f"{frozen['placement_replicates']['outcome_agreement']['k']}/{frozen['placement_replicates']['n_executed']}",
    "duplicates": rep["exact_duplicates_identical_answers"] == frozen["exact_duplicates_interior"]["videos_identical_response"],
    "direction": rep["direction_control"] == f"{frozen['direction_control']['primary_scenes']['outcomes']['both_correct']}/{frozen['direction_control']['primary_scenes']['n_executed']}",
    "image_lead": (lead, len(img)) == (frozen["image_control"]["named_lead_object"]["k"], frozen["image_control"]["named_lead_object"]["n"]),
}
rep["checks_vs_frozen"] = checks
rep["ALL_PASS"] = all(checks.values())
(ROOT / "verification").mkdir(exist_ok=True)
(ROOT / "verification/verify_output.json").write_text(json.dumps(rep, indent=1, default=str))
print(json.dumps(rep, indent=1, default=str))
sys.exit(0 if rep["ALL_PASS"] else 1)
