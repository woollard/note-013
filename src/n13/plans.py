"""Frozen request plans. A plan holds only what may be sent (opaque ids, files, prompts, options,
schemas, parameters) plus the seeded presentation order. Oracle answers stay in the stimulus
manifest and are joined only at scoring time (n13.score_run).

  python3 -m n13.plans smoke-v1      -> plans/smoke-v1/plan.json + plan.sha256
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .runner import freeze_plan, presentation_order, sha256_file

ROOT = Path(__file__).resolve().parents[2]
# max_tokens: the API rejects < 512 for pegasus1.6 sync analyze (observed in smoke-v1, 2026-11-25:
# "max_tokens must be between 512 and 98304 for this model and mode"). Billing uses actual output.
PARAMS = {"temperature": 0.0, "max_tokens": 512}


def _manifest(set_name):
    d = ROOT / "stimuli" / set_name
    man = [json.loads(x) for x in (d / "manifest.jsonl").read_text().splitlines()]
    return d, man


def _video_request(m, rid, purpose, response_format="pattern", params=None, file=None, file_sha=None,
                   profile="h264_intra_qp"):
    prompt = m["prompt"]
    rf = {"pattern": {"type": "json_schema", "json_schema": prompt["response_schema"]},
          "enum": {"type": "json_schema", "json_schema": {
              "type": "object", "required": ["answer"],
              "properties": {"answer": {"type": "string", "enum": [o["text"] for o in prompt["options"]]}}}},
          None: None}[response_format]
    return {"request_id": rid, "kind": "video", "purpose": purpose, "scientific": False,
            "video_id": m["video_id"], "file": file or m["file"], "file_sha256": file_sha or m["file_sha256"],
            "profile": profile, "billable_seconds": m["probe"]["duration"], "prompt": prompt["text"],
            "options": prompt["options"], "response_format_variant": response_format, "response_format": rf,
            "params": {**PARAMS, **(params or {})}, "pair_key": m["pair_id"], "pair_eligible": False}


def smoke_v2(set_name="representative-v2") -> dict:
    """smoke-v1 with max_tokens = 512 (the only change). Same requests, same seed, same order."""
    plan = smoke_v1(set_name)
    plan["plan_id"] = "smoke-v2"
    plan["supersedes"] = {"plan_id": "smoke-v1", "reason": "API rejects max_tokens < 512 (HTTP 400 parameter_invalid)",
                          "run": "results/smoke/run-1"}
    return plan


def smoke_v1(set_name="representative-v2") -> dict:
    d, man = _manifest(set_name)
    by = {(m["pair_id"], m["role"]): m for m in man}

    def pick(cond, kind, pid_suffix=None):
        cands = sorted((m for m in man if m["condition"] == cond and m["kind"] == kind
                        and (pid_suffix is None or m["pair_id"].endswith(pid_suffix))), key=lambda m: (m["pair_id"], m["role"]))
        return cands[0]["pair_id"]

    rise = pick("B_interior", "rise", "/B/g48/o0")
    region = pick("B_interior", "region", "/B/g48/o0")
    recog = pick("C_recognition", "pulse")
    vert = pick("A_direction", "vertical")
    appr = pick("A_direction", "approach")
    R = []
    R.append(_video_request(by[(rise, "v1")], "S01", "interior rise v1, pattern schema"))
    R.append(_video_request(by[(rise, "v2")], "S02", "interior rise v2, pattern schema"))
    R.append(_video_request(by[(region, "v1")], "S03", "interior region v1"))
    R.append(_video_request(by[(region, "v2")], "S04", "interior region v2"))
    R.append(_video_request(by[(recog, "v1")], "S05", "isolated event pulse v1"))
    R.append(_video_request(by[(recog, "v2")], "S06", "isolated event pulse v2"))
    R.append(_video_request(by[(vert, "v1")], "S07", "direction vertical v1"))
    R.append(_video_request(by[(appr, "v2")], "S08", "direction approach v2"))
    for r in R:                      # the primary call for each stimulus (others are variants)
        r["pair_eligible"] = True
    m1 = by[(rise, "v1")]
    R.append(_video_request(m1, "S09", "schema variant: enum", "enum"))
    R.append(_video_request(m1, "S10", "schema variant: none (JSON requested in prompt)", None))
    R.append(_video_request(m1, "S11", "repeat of S01 (determinism)"))
    R.append(_video_request(m1, "S12", "repeat of S01 (determinism)"))
    w = _video_request(m1, "S13", "time window 0-6 s (billing by window)", params={"start_time": 0.0, "end_time": 6.0})
    w["billable_seconds"] = 6.0
    R.append(w)
    alt = [a for a in json.loads((d / "alt_encodings.json").read_text()) if a["video_id"] == m1["video_id"]]
    if alt:
        R.append(_video_request(m1, "S14", "format probe: H.264 lossless 4:2:0 (High 4:4:4 Predictive)",
                                file=alt[0]["file"], file_sha=alt[0]["file_sha256"], profile=alt[0]["profile"]))
    # images: canonical unordered frames of the rise pair (identical for v1 and v2)
    imgset = next(s for s in json.loads((d / "image_sets.json").read_text()) if s["pair_id"] == rise)
    files = sorted((d / imgset["dir"]).glob("img*.png"))

    def img_req(rid, n, purpose):
        sel = files[:: max(1, len(files) // n)][:n]
        return {"request_id": rid, "kind": "images", "purpose": purpose, "scientific": False,
                "images": [{"name": f.stem, "file": str(f.relative_to(d)), "sha256": sha256_file(f)} for f in sel],
                "prompt": imgset["prompt"].replace("This video shows", "These images show"),
                "options": m1["prompt"]["options"], "response_format_variant": "pattern",
                "response_format": {"type": "json_schema", "json_schema": m1["prompt"]["response_schema"]},
                "params": dict(PARAMS), "pair_key": None}
    R.append(img_req("S15", 2, "image input: 2 images (token measurement)"))
    R.append(img_req("S16", 20, "image input: 20 images (unordered-frame control size)"))
    uploads, seen = [], set()
    for r in R:
        if r["kind"] == "video" and r["file_sha256"] not in seen:
            seen.add(r["file_sha256"])
            p = d / r["file"]
            uploads.append({"video_id": r["video_id"], "file": r["file"], "file_sha256": r["file_sha256"],
                            "profile": r["profile"], "size_bytes": p.stat().st_size,
                            "upload_name": f"{hashlib_short(r['file_sha256'])}.mp4"})
    seed = 1313_0001
    plan = {"plan_id": "smoke-v1", "phase": "smoke", "stimulus_set": set_name,
            "stimulus_dir": str(d.relative_to(ROOT)),
            "stimulus_manifest_sha256": sha256_file(d / "manifest.jsonl"),
            "model_name": "pegasus1.6", "max_retries": 2, "order_seed": seed,
            "note": "Engineering validation only. No response from this plan is scientific data.",
            "uploads": uploads, "requests": presentation_order(R, seed)}
    return plan


def _uploads(d, R):
    uploads, seen = [], set()
    for r in R:
        if r["kind"] == "video" and r["file_sha256"] not in seen:
            seen.add(r["file_sha256"])
            uploads.append({"video_id": r["video_id"], "file": r["file"], "file_sha256": r["file_sha256"],
                            "profile": r["profile"], "size_bytes": (d / r["file"]).stat().st_size,
                            "upload_name": f"{hashlib_short(r['file_sha256'])}.mp4"})
    return uploads


# Free-plan allowance sizing (owner, 2026-11-25): use a subset of the built pilot-v1 families.
PILOT_LIMITS = {"recognition_families": 4, "direction_families": 4, "endpoint_families": 1,
                "ordering_families": 3,      # one full Latin cycle of anchors x gaps
                "phase_shift_families": 2, "repeat_kinds": ("rise", "region"), "image_families": 1}


def pilot_v1(stage: int, set_name="pilot-v1", L=PILOT_LIMITS, image_sets="image_sets.json") -> dict:
    """Scientific pilot (NOT authorised). Stage 1 = instrument validity (recognition, direction,
    endpoint). Stage 2 = interior ordering x gap x anchor, phase-shift diagnostic, repeats, images.
    Stage 2 may only run after the stage-1 gates (docs/PILOT-PROTOCOL-v2.md). Built families not
    selected here are never used (not in the main study either)."""
    d, man = _manifest(set_name)
    fam_idx = lambda m: int(m["family"]["family_id"].rsplit("-", 1)[1])
    R = []
    if stage == 1:
        for m in man:
            if m["condition"] == "C_recognition" and fam_idx(m) < L["recognition_families"] or \
               m["condition"] == "A_direction" and fam_idx(m) < L["direction_families"]:
                r = _video_request(m, f"P1-{m['video_id']}", f"{m['condition']} {m['kind']} {m['role']}")
                r["pair_eligible"] = True
                R.append(r)
        seen = set()
        for m in man:
            if m["condition"] == "E_endpoint" and fam_idx(m) < L["endpoint_families"] and m["file_sha256"] not in seen:
                seen.add(m["file_sha256"])           # interior endpoint v1 == v2 byte-identical: one call
                R.append(_video_request(m, f"P1-{m['video_id']}", f"E_endpoint {m['kind']} {m['role']}"))
        for r in R:
            r["stage"] = "P1"
    else:
        for m in man:
            if m["condition"] != "B_interior":
                continue
            shift = "phase_shift_of" in m["params"]
            if (shift and fam_idx(m) >= L["phase_shift_families"]) or (not shift and fam_idx(m) >= L["ordering_families"]):
                continue
            tag = "phase_shift" if shift else "ordering"
            r = _video_request(m, f"P2-{m['video_id']}", f"{tag} {m['kind']} g{m['params']['layout']['g']} "
                                                         f"{m['params'].get('anchor')} {m['role']}")
            r["pair_eligible"], r["stage"] = True, "P2"
            R.append(r)
            if not shift and m["kind"] in L["repeat_kinds"] and m["params"]["layout"]["g"] == 48 and fam_idx(m) == 0:
                rep = _video_request(m, f"P3-rep-{m['video_id']}", f"repeat {m['kind']} g48 {m['role']}")
                rep["stage"] = "P3"
                R.append(rep)
        for s_ in json.loads((d / image_sets).read_text()):
            m1 = next(m for m in man if m["pair_id"] == s_["pair_id"] and m["role"] == "v1")
            if fam_idx(m1) >= L["image_families"]:
                continue
            files = sorted((d / s_["dir"]).glob("img*.png"))
            R.append({"request_id": f"P3-img-{s_['pair_id']}", "kind": "images", "stage": "P3",
                      "purpose": f"unordered images {m1['kind']}",
                      "images": [{"name": f.stem, "file": str(f.relative_to(d)), "sha256": sha256_file(f)} for f in files],
                      "prompt": s_["prompt"].replace("This video shows", "These images show"),
                      "options": m1["prompt"]["options"], "response_format_variant": "pattern",
                      "response_format": {"type": "json_schema", "json_schema": m1["prompt"]["response_schema"]},
                      "params": dict(PARAMS), "pair_key": None, "pair_id": s_["pair_id"]})
    for r in R:
        r["scientific"] = True
    seed = 1313_0002 + stage
    return {"plan_id": f"pilot-v1-s{stage}", "phase": "pilot", "status": "DRAFT - not authorised",
            "stimulus_set": set_name, "stimulus_dir": str(d.relative_to(ROOT)),
            "stimulus_manifest_sha256": sha256_file(d / "manifest.jsonl"), "model_name": "pegasus1.6",
            "max_retries": 2, "order_seed": seed, "settlement_model": "A_list_price",
            "limits": {k: list(v) if isinstance(v, tuple) else v for k, v in L.items()},
            "uploads": _uploads(d, R), "requests": presentation_order(R, seed)}


def pilot_s1_final() -> dict:
    """Stage-1 plan as authorised (owner, 2026-11-25). Identical requests, seed and order to the
    draft `pilot-v1-s1`; changes: plan_id, status, settlement model A (owner accounting policy)."""
    plan = pilot_v1(1)
    plan.update(plan_id="pilot-v1-s1-final", status="AUTHORISED (stage 1 only, owner 2026-11-25)",
                derived_from={"plan_id": "pilot-v1-s1", "changes": ["plan_id", "status", "settlement_model C -> A"]},
                gates="docs/GATES-STAGE1.md")
    return plan


def pilot_s2_final() -> dict:
    """Stage-2 plan as authorised (owner, 2026-11-25): the reviewed draft `pilot-v1-s2` with only
    (1) the approved image-control correction (image_sets_v2.json) and (2) settlement model A."""
    plan = pilot_v1(2, image_sets="image_sets_v2.json")
    plan.update(plan_id="pilot-v1-s2-final", status="AUTHORISED (stage 2, owner 2026-11-25)",
                derived_from={"plan_id": "pilot-v1-s2", "changes": [
                    "plan_id", "status", "settlement_model C -> A",
                    "image requests: image_control v2 (10 stills: stride-12 sample, 2 rest, hash order within object, XYYXXYYX interleave)"]},
                analysis="src/n13/stage2.py")
    return plan


def hashlib_short(h: str) -> str:
    return "u" + h[:16]


if __name__ == "__main__":
    name = sys.argv[1]
    plan = {"smoke-v1": smoke_v1, "smoke-v2": smoke_v2,
            "pilot-v1-s1": lambda: pilot_v1(1), "pilot-v1-s2": lambda: pilot_v1(2),
            "pilot-v1-s1-final": pilot_s1_final, "pilot-v1-s2-final": pilot_s2_final}[name]()
    out = ROOT / "plans" / name
    if (out / "plan.json").exists():
        sys.exit(f"{out} already frozen; refusing to overwrite")
    h = freeze_plan(plan, out)
    print(json.dumps({"plan": name, "sha256": h, "n_requests": len(plan["requests"]),
                      "n_uploads": len(plan["uploads"]), "order": [r["request_id"] for r in plan["requests"]]}, indent=1))
