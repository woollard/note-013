"""Independent re-derivation of Note 13 main results from raw events + manifest (no n13 analysis code)."""
import json
from pathlib import Path

R = Path(__file__).resolve().parents[1]
man = {m["video_id"]: m for m in map(json.loads, (R / "stimuli/main-v1/manifest.jsonl").read_text().splitlines())}
ans = {}
for st in ("m1", "m2"):
    for l in (R / f"results/main/{st}/events.jsonl").read_text().splitlines():
        e = json.loads(l)
        if e.get("event") == "result" and e.get("outcome") == "answered":
            vid = e["request_id"].split("-", 1)[1]
            ans[vid] = json.loads(e["data"])["answer"] if isinstance(e.get("data"), str) else e["data"]["answer"]


def phys(m):                       # scene identity from physical attributes only
    o = {x["obj_id"]: x for x in m["family"]["objects"]}
    a = o[m["family"]["actor_a"]]
    return (m["kind"], tuple(sorted((x["color"], x["shape"], x["side"]) for x in o.values())), (a["color"], a["shape"]))


def correct(m):                    # option text of the correct answer
    return next(o["text"] for o in m["prompt"]["options"] if o["label"] == m["oracle"])


scenes = {}
for m in man.values():
    if m["params"].get("role_in_study") == "primary":
        scenes.setdefault(phys(m), {}).setdefault(m["family"]["family_id"], {})[m["role"]] = m
both = []
for sc, fams in scenes.items():
    f = min(fams, key=lambda x: int(x.rsplit("-", 1)[1]))          # lowest index = primary
    ok = all(ans[fams[f][r]["video_id"]] == correct(fams[f][r]) for r in ("v1", "v2"))
    both.append(ok)
print(json.dumps({"n_scenes": len(scenes), "primary_both_correct": sum(both),
                  "all_48_realisations_both_correct": sum(all(ans[v[r]["video_id"]] == correct(v[r]) for r in ("v1", "v2"))
                                                          for fams in scenes.values() for v in fams.values()),
                  "videos_answered": len(ans)}))
