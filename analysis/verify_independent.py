"""Workflow B: run the ORIGINAL independent verifiers (newly authored launcher).

verification/independent_verify.py is the original standalone verifier (handoff/note13_verify.py in
the research repository, written at closeout). It imports nothing from n13: it re-derives scene
identity, the lowest-index primary rule, strict pair scoring, exact Clopper-Pearson intervals and the
exact binomial test from the raw event logs, the frozen plans and the stimulus manifest, using only
the Python standard library and its own statlib.py. Only after computing does it read the frozen
analysis output, to compare.

It expects the layout of the original handoff package (scripts/, stimuli/, raw/, frozen_results/).
This launcher copies the needed public files into that layout in a temporary directory, runs the
unmodified script there, and stores its output under runs/public-independent/. It also runs
verification/rederive_main.py (an earlier original re-derivation, repository layout, stdlib only).

  python3 analysis/verify_independent.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from common import output_dir  # noqa: E402

LAYOUT = {
    "scripts/verify.py": "verification/independent_verify.py",
    "scripts/statlib.py": "verification/statlib.py",
    "stimuli/manifest.jsonl": "stimuli/main-v1/manifest.jsonl",
    "stimuli/image_sets_v2.json": "stimuli/main-v1/image_sets_v2.json",
    "raw/responses/m1/events.jsonl": "results/main/m1/events.jsonl",
    "raw/responses/m2/events.jsonl": "results/main/m2/events.jsonl",
    "raw/responses/m3/events.jsonl": "results/main/m3/events.jsonl",
    "raw/plans/main-m1/plan.json": "plans/main-m1/plan.json",
    "raw/plans/main-m2/plan.json": "plans/main-m2/plan.json",
    "raw/plans/main-m3/plan.json": "plans/main-m3/plan.json",
    "frozen_results/main-analysis-a1.json": "results/main/main-analysis-a1.json",
}


def main() -> int:
    out = output_dir("public-independent")
    with tempfile.TemporaryDirectory() as td:
        for dst, src in LAYOUT.items():
            p = Path(td) / dst
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / src, p)
        r = subprocess.run([sys.executable, "-I", "scripts/verify.py"], cwd=td, capture_output=True, text=True)
        shutil.copyfile(Path(td) / "verification" / "verify_output.json", out / "verify_output.json")
    rep = json.loads((out / "verify_output.json").read_text())
    r2 = subprocess.run([sys.executable, "-I", str(ROOT / "verification" / "rederive_main.py")],
                        capture_output=True, text=True)
    red = json.loads(r2.stdout)
    (out / "rederive_main.json").write_text(json.dumps(red, indent=1))
    print("independent_verify.py (original, standard library only):")
    for k in ("primary", "by_kind", "by_anchor", "placement_replicates", "exact_duplicates_identical_answers",
              "direction_control", "image_control_named_lead", "requests_answered"):
        print(f"  {k:<36} {rep[k]}")
    print("  checks against the frozen analysis:", rep["checks_vs_frozen"])
    print("rederive_main.py (original, standard library only):", red)
    ok = r.returncode == 0 and rep["ALL_PASS"] and red["primary_both_correct"] == red["n_scenes"] == 24
    print("ALL_PASS" if ok else "FAILED", f"; written to runs/{out.name}/")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
