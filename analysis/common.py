"""Shared helpers for the public reproduction tools (newly authored; not part of the original experiment).

The original package lives in src/n13 and is imported unchanged. These helpers only locate files,
load the frozen records and keep every new output under runs/.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

STIM = ROOT / "stimuli" / "main-v1"
PLANS = {"M1": ROOT / "plans" / "main-m1", "M2": ROOT / "plans" / "main-m2", "M3": ROOT / "plans" / "main-m3"}
RUNS = {"M1": ROOT / "results" / "main" / "m1", "M2": ROOT / "results" / "main" / "m2", "M3": ROOT / "results" / "main" / "m3"}
FROZEN_A1 = ROOT / "results" / "main" / "main-analysis-a1.json"
FROZEN_ORIGINAL = ROOT / "results" / "main" / "main-analysis-original-superseded.json"
PUBLIC_RUNS = ROOT / "runs"


class NoLedger:
    """Stand-in for n13.ledger.Ledger. The original analyses append an `accounting` block read from the
    private spend ledger, which is not published; with this stand-in that block is empty. No other
    field depends on the ledger."""

    def totals(self):
        return {}

    def video_seconds_used(self):
        return 0


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def manifest() -> dict:
    return {m["video_id"]: m for m in map(json.loads, (STIM / "manifest.jsonl").read_text().splitlines())}


def plan(stage: str) -> dict:
    return json.loads((PLANS[stage] / "plan.json").read_text())


def events(stage: str) -> list[dict]:
    return [json.loads(x) for x in (RUNS[stage] / "events.jsonl").read_text().splitlines() if x.strip()]


def output_dir(name: str) -> Path:
    """A fresh directory under runs/ for new outputs. Refuses anything else."""
    d = (PUBLIC_RUNS / name).resolve()
    if PUBLIC_RUNS.resolve() not in d.parents:
        raise SystemExit(f"refusing to write outside runs/: {d}")
    d.mkdir(parents=True, exist_ok=True)
    return d


def describe(obj: dict) -> str:
    return f"the {obj['color']} {obj['shape']}"
