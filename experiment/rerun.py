"""Workflow H: rerun the original request plans against Twelve Labs Pegasus 1.6 with YOUR OWN API key
(newly authored wrapper; the network code is the ORIGINAL n13.runner.Runner, called unchanged).

Nothing here runs during the offline workflows or tests. `dry-run` never contacts the provider.

  python3 experiment/rerun.py dry-run --plan main-m1        # validate files and hashes, show counts, no network
  python3 experiment/rerun.py smoke --run-name my-smoke --max-usd 0.10
  python3 experiment/rerun.py full --plan main-m1 --run-name my-m1 --max-usd 1.00 --confirm "note13 full rerun"
  python3 experiment/rerun.py score --run-name my-m1 [--run-name my-m2 ...]

What the original runner does (src/n13/runner.py; Twelve Labs API v1.3, as used on 2026-11-26):
  * uploads each distinct video once: POST {API_BASE}/assets (multipart, method=direct, filename
    u<first 16 hex of the file sha256>.mp4) and polls GET /assets/{id} until status "ready";
  * sends one independent synchronous request per video or image set: POST {API_BASE}/analyze with
    {"model_name": "pegasus1.6", "prompt", "temperature": 0.0, "max_tokens": 512, "stream": false,
     "response_format": {"type": "json_schema", "json_schema": ...}, "video": {"type": "asset_id", ...}}
    or, for the still-image control, "image": [{"name": "img00".., "base64_string": ...}] (10 PNGs);
  * request order is the plan's frozen seeded order; no conversation state is shared;
  * retries only on transport errors, 429 and 5xx (max_retries from the plan, 2); a 200 is final;
  * timeout 120 s per call; the key is read from TWELVELABS_API_KEY (or ~/.config/note13/twelvelabs_api_key,
    mode 600, outside the repository) and is never written; events.jsonl is redacted.
The provider's API, model behaviour and preprocessing may have changed since; this wrapper does not
adapt the integration to newer versions. Each call is billed to your account.

Gates: `smoke` needs execution.json "public-smoke".approved = true; `full` needs
"public-rerun-full".approved = true and the --confirm phrase. Every attempt is reserved against
--max-usd in a fresh ledger under runs/<run-name>/ (the original ledger code, with a newly written
authorisation file); a request whose reservation would exceed the cap is not sent.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from common import PUBLIC_RUNS, STIM, NoLedger, describe, manifest  # noqa: E402

from n13 import runner as R  # noqa: E402
from n13.ledger import Ledger  # noqa: E402

FROZEN = {"main-m1": ROOT / "plans/main-m1", "main-m2": ROOT / "plans/main-m2", "main-m3": ROOT / "plans/main-m3"}
CONFIRM = "note13 full rerun"
SMOKE_FAMILY = "M-rise-000"


def approvals() -> dict:
    return json.loads((ROOT / "execution.json").read_text())


def run_dir(name: str, fresh: bool) -> Path:
    d = (PUBLIC_RUNS / name).resolve()
    if PUBLIC_RUNS.resolve() not in d.parents:
        raise SystemExit("run directories must be under runs/")
    if fresh and (d / "events.jsonl").exists():
        raise SystemExit(f"{d} already holds a run; use a new --run-name (or --resume to continue it)")
    d.mkdir(parents=True, exist_ok=True)
    return d


def validate(plan: dict) -> dict:
    """Offline checks of a plan's local inputs: every upload and image file exists with its frozen hash."""
    bad = []
    for u in plan["uploads"]:
        p = STIM / u["file"]
        if not p.exists() or R.sha256_file(p) != u["file_sha256"]:
            bad.append(u["file"])
    for r in plan["requests"]:
        for im in r.get("images", []):
            p = STIM / im["file"]
            if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != im["sha256"]:
                bad.append(im["file"])
    wc = R.worst_case(plan)
    return {"plan_id": plan["plan_id"], "phase": plan["phase"], "model_name": plan.get("model_name"),
            "requests": len(plan["requests"]),
            "video_requests": sum(r["kind"] == "video" for r in plan["requests"]),
            "image_requests": sum(r["kind"] == "images" for r in plan["requests"]),
            "uploads": len(plan["uploads"]), "video_seconds": wc["video_seconds"], "max_retries": plan["max_retries"],
            "conservative_list_price_estimate_usd_2026_11_25_prices": round(wc["expected_usd"], 4),
            "missing_or_mismatched_files": bad, "inputs_ok": not bad}


def smoke_plan(out: Path) -> Path:
    """A NEW two-request plan (one primary pair from main-m1), written to runs/<name>/plan. It is a
    subset of the frozen plan's requests, unchanged; it is not part of the original experiment."""
    src, _ = R.load_plan(FROZEN["main-m1"])
    man = manifest()
    reqs = [r for r in src["requests"] if r["kind"] == "video" and man[r["video_id"]]["family"]["family_id"] == SMOKE_FAMILY
            and man[r["video_id"]]["params"]["role_in_study"] == "primary"]
    hashes = {r["file_sha256"] for r in reqs}
    plan = {**src, "plan_id": "public-smoke", "stage": "public-smoke", "status": "public smoke test (not original)",
            "derived_from": "plans/main-m1 (frozen)", "requests": reqs,
            "uploads": [u for u in src["uploads"] if u["file_sha256"] in hashes]}
    pd = out / "plan"
    R.freeze_plan(plan, pd)
    return pd


def make_ledger(d: Path, plan: dict, max_usd: float) -> Ledger:
    auth = {"_note": "public rerun authorisation written by experiment/rerun.py", "billing_plan": "paid",
            "total_cap_usd": max_usd, "phases": {plan["phase"]: {"authorized": True, "cap_usd": max_usd,
                                                                "authorized_plans": [plan["plan_id"]]}}}
    (d / "AUTHORIZATION.json").write_text(json.dumps(auth, indent=1))
    return Ledger(ledger_path=d / "ledger.jsonl", auth_path=d / "AUTHORIZATION.json")


def execute(plan_dir: Path, d: Path, max_usd: float, stop_after: int | None) -> int:
    plan, h = R.load_plan(plan_dir)
    v = validate(plan)
    if not v["inputs_ok"]:
        print("local inputs do not match the frozen hashes:", v["missing_or_mismatched_files"])
        return 1
    key = R.load_api_key()
    L = make_ledger(d, plan, max_usd)
    run = R.Runner(plan_dir, d, L, key)
    try:
        run.run(stop_after=stop_after)
    except R.AllowanceExhausted as e:
        print("provider reports the allowance is exhausted:", e)
        return 4
    except R.Stop:
        print("stopped as requested; resume with the same command and --resume")
        return 3
    print(f"run complete; events in {d.relative_to(ROOT)}/events.jsonl")
    return 0


def score(names: list[str]) -> int:
    """Score new runs of the frozen plans with the original amended analysis. Runs are matched to
    stages by their plan hash; stages without a new run count as not executed."""
    from n13 import main_analysis_a1 as A
    want = {R.load_plan(p)[1]: st for st, p in (("M1", FROZEN["main-m1"]), ("M2", FROZEN["main-m2"]), ("M3", FROZEN["main-m3"]))}
    runs = {"M1": None, "M2": None, "M3": None}
    for n in names:
        d = PUBLIC_RUNS / n
        ev = [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines() if x.strip()]
        h = next(e["plan_sha256"] for e in ev if e["event"] == "run_start")
        if h in want:
            runs[want[h]] = d.resolve()
        else:   # the smoke plan, or anything else: report per request
            res = [e for e in ev if e["event"] == "result"]
            man = manifest()
            for e in res:
                m = man.get(e.get("video_id"))
                print(e["request_id"], e["outcome"], (e.get("parsed") or {}).get("category"), e.get("data", "")[:80].replace("\n", " "),
                      "| correct:", describe({o["obj_id"]: o for o in m["family"]["objects"]}[m["oracle"]]) if m else "")
    if any(runs.values()):
        rep = A.analyse(runs, ledger=NoLedger())
        out = PUBLIC_RUNS / names[0] / "main-analysis-a1.json"
        out.write_text(json.dumps(rep, indent=1, default=str))
        print(json.dumps({"stages": rep["stages_executed"], "primary": rep["primary"]["test"]}, indent=1, default=str))
        print("written to", out.relative_to(ROOT))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("dry-run")
    a.add_argument("--plan", choices=sorted(FROZEN) + ["smoke"], default="main-m1")
    b = sub.add_parser("smoke")
    b.add_argument("--run-name", required=True)
    b.add_argument("--max-usd", type=float, required=True)
    b.add_argument("--resume", action="store_true")
    c = sub.add_parser("full")
    c.add_argument("--plan", choices=sorted(FROZEN), required=True)
    c.add_argument("--run-name", required=True)
    c.add_argument("--max-usd", type=float, required=True)
    c.add_argument("--confirm", default="")
    c.add_argument("--resume", action="store_true")
    c.add_argument("--stop-after", type=int)
    s = sub.add_parser("score")
    s.add_argument("--run-name", action="append", required=True)
    x = ap.parse_args(argv)
    if x.cmd == "dry-run":
        if x.plan == "smoke":
            import tempfile
            with tempfile.TemporaryDirectory() as td:
                plan, _ = R.load_plan(smoke_plan(Path(td)))
        else:
            plan, _ = R.load_plan(FROZEN[x.plan])
        v = validate(plan)
        print(json.dumps(v, indent=1))
        r0 = plan["requests"][0]
        body = {"model_name": R.MODEL, "prompt": r0["prompt"], "temperature": r0["params"]["temperature"],
                "max_tokens": r0["params"]["max_tokens"], "stream": False, "response_format": r0["response_format"]}
        body.update({"video": {"type": "asset_id", "asset_id": "<asset id from upload>"}} if r0["kind"] == "video"
                    else {"image": [{"name": i["name"], "base64_string": "<base64 PNG>"} for i in r0["images"]]})
        print("first request body (POST " + R.API_BASE + "/analyze):\n" + json.dumps(body, indent=1))
        return 0 if v["inputs_ok"] else 1
    if x.cmd == "score":
        return score(x.run_name)
    gate = "public-smoke" if x.cmd == "smoke" else "public-rerun-full"
    if not approvals().get(gate, {}).get("approved"):
        print(f'refusing: execution.json "{gate}".approved is false. Set it to true for your own run.')
        return 5
    if x.cmd == "full" and x.confirm != CONFIRM:
        print(f'refusing: pass --confirm "{CONFIRM}" to send every request of {x.plan}')
        return 5
    d = run_dir(x.run_name, fresh=not x.resume)
    pd = (d / "plan") if x.cmd == "smoke" and x.resume else smoke_plan(d) if x.cmd == "smoke" else FROZEN[x.plan]
    return execute(pd, d, x.max_usd, getattr(x, "stop_after", None))


if __name__ == "__main__":
    sys.exit(main())
