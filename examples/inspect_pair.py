"""Workflow F: inspect one original counterfactual pair end to end, offline (newly authored example).

Uses the actual submitted files and the recorded responses; no API call. Default: the primary
realisation of a rise scene at the centre placement. Any family id from stimuli/main-v1/manifest.jsonl
whose pair was submitted can be given instead.

  python3 examples/inspect_pair.py                 # needs ffmpeg for the decoded checks
  python3 examples/inspect_pair.py M-pulse-000
  python3 examples/inspect_pair.py --no-decode     # records only, no ffmpeg
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
from common import ROOT, STIM, describe, events, manifest, plan  # noqa: E402
from verify_stimuli import check_pair, submitted_file  # noqa: E402

from n13.main_analysis_a1 import scene_ids  # noqa: E402
from n13.scenes import primary_realisations  # noqa: E402
from n13.scoring import pair_outcome  # noqa: E402

DEFAULT = "M-rise-000"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("family", nargs="?", default=DEFAULT)
    ap.add_argument("--no-decode", action="store_true")
    a = ap.parse_args(argv)
    man = manifest()
    pair = {m["role"]: m for m in man.values() if m["family"]["family_id"] == a.family
            and m["params"]["role_in_study"] in ("primary", "direction_control")}
    if set(pair) != {"v1", "v2"}:
        print("not a submitted interior or direction family:", a.family)
        return 2
    m1, m2 = pair["v1"], pair["v2"]
    fam = m1["family"]
    objs = {o["obj_id"]: o for o in fam["objects"]}
    prim = primary_realisations(STIM)
    status = "primary realisation" if a.family in prim else \
        "twin of " + next(f for f, p in prim.items() if a.family in p["twins"])
    print(f"scene {scene_ids()[a.family]}  family {a.family}  ({status})")
    print(f"kind {m1['kind']}  stage {m1['params']['stage']}  placement {m1['params'].get('anchor', '-')}")
    print("objects: " + "; ".join(f"{o['obj_id']} = {describe(o)} on the {o['side']}" for o in fam["objects"]))
    print("prompt (identical for both members):\n  " + m1["prompt"]["text"])
    assert m1["prompt"]["text"] == m2["prompt"]["text"]
    if m1["condition"] == "B_interior":
        lay = m1["params"]["layout"]
        print(f"layout: R^{lay['a']} . E(48) . R^{lay['g']} . E(48) . R^{lay['c']}  = {lay['T']} frames at 24 fps")
    for m in (m1, m2):
        tl = ", ".join(f"{describe(objs[t['actor']]) if t['actor'] in objs else t['actor']} {t['event']} frames "
                       f"[{t['start']}, {t['end']})" for t in m["timeline"])
        print(f"  {m['role']}: {submitted_file(m).relative_to(ROOT)}  sha256 {m['file_sha256'][:16]}...  {tl}")
    frames = json.loads((STIM / "frames.json").read_text())["frames"]
    s1 = [frames[i] for i, n in m1["sequence_rle"] for _ in range(n)]
    s2 = [frames[i] for i, n in m2["sequence_rle"] for _ in range(n)]
    print(f"source frames: {len(s1)} / {len(s2)}; distinct {len(set(s1))}; multisets equal {Counter(s1) == Counter(s2)}; "
          f"sequences differ {s1 != s2}")
    if not a.no_decode and shutil.which("ffmpeg"):
        r = check_pair(m1, m2, frames)
        for c in r["checks"]:
            print(f"  decoded check {c['check']:<40} {'pass' if c['ok'] else 'FAIL'}")
        print(f"pixel oracle on decoded frames: v1 -> {r['pixel_oracle_answers'][0]}, v2 -> {r['pixel_oracle_answers'][1]}"
              f"; activity intervals {r['pixel_oracle_intervals']}")
    else:
        print("(decoded checks skipped)")
    res = {}
    for st in ("M1", "M2"):
        for e in events(st):
            if e["event"] == "result":
                res[e["request_id"]] = e
    reqs = {r["video_id"]: r for st in ("M1", "M2") for r in plan(st)["requests"]}
    labels = []
    for m in (m1, m2):
        r = reqs[m["video_id"]]
        e = res[r["request_id"]]
        labels.append(e["parsed"]["label"])
        print(f"  {m['role']} request {r['request_id']}  options {[o['text'] for o in r['options']]}")
        print(f"     correct: {next(o['text'] for o in r['options'] if o['label'] == m['oracle'])!r}; "
              f"raw response {e['data']!r}; parsed {e['parsed']['category']} -> {e['parsed']['label']}")
    if m1["condition"] == "B_interior":
        oc = pair_outcome(labels[0], labels[1], m1["oracle"], m2["oracle"])
        print(f"pair outcome (original n13.scoring.pair_outcome): {oc}; strict paired correct = {int(oc == 'both_correct')}")
    else:
        print(f"direction answers {labels}, correct {[m1['oracle'], m2['oracle']]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
