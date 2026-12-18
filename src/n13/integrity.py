"""Pre-execution integrity checks for a frozen plan (no network).

  python3 -m n13.integrity <plan_dir>   -> prints a JSON report; exit 1 on any failure

Checks
  I1 plan hash matches plan.sha256; plan contains no oracle / timeline / answer fields
  I2 every file (videos, images) on disk matches the SHA-256 in the plan and in the manifest
  I3 answer key: manifest oracle == timeline oracle for every planned video; pixel oracle on the
     decoded submission file agreed at build time (verification.json check 6b) for its pair
  I4 every planned pair passed every source + decoded check at build time
  I5 pair members: same prompt text, same options, same schema; oracles differ (pair-eligible)
  I6 endpoint-only interior videos: byte-identical across the pair (no ordering information)
  I7 image requests: one identical image list and prompt serves both pair members; the Kendall tau
     between presentation order and chronological position (non-rest stills) is reported per member
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from .oracle import timeline_oracle
from .runner import load_plan

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = {"oracle", "timeline", "timeline_oracle", "answer", "correct"}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _kendall(xs):
    n = len(xs)
    s = sum((1 if xs[j] > xs[i] else -1) for i in range(n) for j in range(i + 1, n) if xs[i] != xs[j])
    return s / (n * (n - 1) / 2)


def check(plan_dir: Path) -> dict:
    out = {"plan_dir": str(plan_dir), "checks": {}}
    plan, h = load_plan(plan_dir)              # raises on hash mismatch
    out["plan_sha256"] = h
    leaked = [k for r in plan["requests"] for k in r if k in FORBIDDEN]
    out["checks"]["I1_no_answer_fields_in_plan"] = not leaked
    d = ROOT / plan["stimulus_dir"]
    man = {m["video_id"]: m for m in map(json.loads, (d / "manifest.jsonl").read_text().splitlines())}
    ver = {p["pair_id"]: p for p in json.loads((d / "verification.json").read_text())["pairs"]}
    bad_files, bad_key, bad_pair, bad_match = [], [], [], []
    for r in plan["requests"]:
        if r["kind"] == "video":
            m = man[r["video_id"]]
            if _sha(d / r["file"]) != r["file_sha256"] or m["file_sha256"] != r["file_sha256"]:
                bad_files.append(r["request_id"])
            tl = timeline_oracle(m["condition"], m["timeline"], m["oracle"] if m["condition"] == "A_direction" else None)
            if m["condition"] != "E_endpoint" and tl != m["oracle"]:
                bad_key.append(r["request_id"])
            v = ver.get(m["pair_id"])
            if m["condition"] in ("B_interior", "C_recognition", "A_direction"):
                if v is None or not v["ok"]:
                    bad_pair.append(m["pair_id"])
                else:
                    px = next((c for c in v["checks"] if c["check"] == "6b_pixel_oracle_decoded_matches"), None)
                    if px is None or not px["ok"]:
                        bad_key.append(r["request_id"])
            if r["prompt"] != m["prompt"]["text"] or r["options"] != m["prompt"]["options"]:
                bad_match.append(r["request_id"])
        else:
            for im in r["images"]:
                if _sha(d / im["file"]) != im["sha256"]:
                    bad_files.append(r["request_id"])
    out["checks"]["I2_files_match_hashes"] = not bad_files
    out["checks"]["I3_answer_key_consistent"] = not bad_key
    out["checks"]["I4_pairs_verified_at_build"] = not bad_pair
    # I5: pair-eligible members
    pairs = {}
    for r in plan["requests"]:
        if r["kind"] == "video" and r.get("pair_eligible"):
            pairs.setdefault(man[r["video_id"]]["pair_id"], []).append((r, man[r["video_id"]]))
    i5 = []
    for pid, mm in pairs.items():
        if len(mm) != 2:
            i5.append((pid, "not exactly 2 members"))
            continue
        (r1, m1), (r2, m2) = mm
        if (r1["prompt"], r1["options"], r1["response_format"]) != (r2["prompt"], r2["options"], r2["response_format"]):
            i5.append((pid, "prompt/options/schema differ"))
        if m1["oracle"] == m2["oracle"]:
            i5.append((pid, "oracles equal"))
    out["checks"]["I5_pair_members_matched"] = not i5 and not bad_match
    out["n_pairs"] = len(pairs)
    # I6: interior endpoint videos are byte-identical across the pair
    i6 = []
    eps = [m for m in man.values() if m["condition"] == "E_endpoint" and m["kind"] in ("rise", "region", "pulse")]
    by = {}
    for m in eps:
        by.setdefault(m["pair_id"], []).append(m["file_sha256"])
    for pid, hs in by.items():
        if len(set(hs)) != 1:
            i6.append(pid)
    out["checks"]["I6_interior_endpoints_identical"] = not i6
    # I7: image control. Works for both image-set versions; v2 gets the full approved checks.
    import numpy as np
    from PIL import Image
    taus, i7 = [], []
    frames = json.loads((d / "frames.json").read_text())["frames"]
    seqs = {m["video_id"]: [frames[i] for i, n in m["sequence_rle"] for _ in range(n)] for m in man.values()
            if m["condition"] == "B_interior"}
    v2_sets = {s_["pair_id"]: s_ for s_ in json.loads((d / "image_sets_v2.json").read_text())} \
        if (d / "image_sets_v2.json").exists() else {}
    for r in plan["requests"]:
        if r["kind"] != "images":
            continue
        pix = [hashlib.sha256(np.asarray(Image.open(d / im["file"]).convert("RGB"), dtype=np.uint8).tobytes()).hexdigest()
               for im in r["images"]]
        names_ok = [im["name"] for im in r["images"]] == [f"img{j:02d}" for j in range(len(r["images"]))]
        s_ = v2_sets.get(r.get("pair_id"))
        if s_ is None or not r["images"][0]["file"].startswith("images-v2/"):
            i7.append((r["request_id"], "not an approved v2 image set"))
            continue
        if pix != s_["frame_hashes"]:
            i7.append((r["request_id"], "PNG pixels differ from recorded ordered list"))
        s1, s2 = (seqs[v] for v in s_["videos"])
        samp1 = sorted(s1[i] for i in range(6, len(s1), 12))
        samp2 = sorted(s2[i] for i in range(6, len(s2), 12))
        if samp1 != samp2:
            i7.append((r["request_id"], "members' sampled multisets differ"))
        if any(h not in samp1 for h in pix):
            i7.append((r["request_id"], "image not drawn from the shared sampled multiset"))
        objs = s_["still_objects"]
        lead = s_["lead_object"]
        oth = [o for o in set(objs) if o not in ("rest", lead)][0]
        pa = [i for i, o in enumerate(objs) if o == lead]
        pb = [i for i, o in enumerate(objs) if o == oth]
        prec = sum(x < y for x in pa for y in pb) / (len(pa) * len(pb))
        if prec != 0.5 or not names_ok:
            i7.append((r["request_id"], f"precedence {prec} / names {names_ok}"))
        for role, sq in (("v1", s1), ("v2", s2)):
            ev = [h for h in pix if h != sq[0]]
            pos = [sq.index(h) for h in ev]
            n = len(pos)
            tau = sum((1 if pos[j] > pos[i] else -1) for i in range(n) for j in range(i + 1, n) if pos[i] != pos[j]) / (n * (n - 1) / 2)
            taus.append({"request_id": r["request_id"], "role": role, "kendall_tau_vs_time": round(tau, 3),
                         "n_images": len(pix), "n_rest": objs.count("rest"), "precedence": prec})
    out["image_order_vs_time"] = taus
    # one request (identical ordered list + prompt) serves both pair members by construction
    out["checks"]["I7_image_control_v2"] = not i7
    out["ok"] = all(out["checks"].values())
    out["failures"] = {"files": bad_files, "answer_key": bad_key, "pairs": bad_pair, "match": bad_match, "I5": i5, "I6": i6, "I7": i7}
    return out


if __name__ == "__main__":
    rep = check(Path(sys.argv[1]))
    print(json.dumps(rep, indent=1))
    sys.exit(0 if rep["ok"] else 1)
