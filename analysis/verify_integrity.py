"""Verify artifact integrity (newly authored).

  * every path in SHA256SUMS hashes to its recorded value (public derivative integrity);
  * every byte-identical original in publication/PROVENANCE.json hashes to its original value, and every
    sanitized original keeps its recorded original hash for reference (original experimental integrity);
  * each frozen plan matches its plan.sha256 and names the frozen stimulus manifest hash;
  * every submitted video and still matches the hash its frozen plan records.

  python3 analysis/verify_integrity.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, STIM, plan, sha256  # noqa: E402

from n13.runner import load_plan  # noqa: E402


def main() -> int:
    res = {}
    sums = [ln.split(None, 1) for ln in (ROOT / "SHA256SUMS").read_text().splitlines()]
    res["SHA256SUMS"] = (sum(sha256(ROOT / p) == h for h, p in sums), len(sums))
    prov = json.loads((ROOT / "publication" / "PROVENANCE.json").read_text())["files"]
    orig = [f for f in prov if f["status"] == "byte-identical original"]
    res["byte-identical originals"] = (sum(sha256(ROOT / f["public_path"]) == f["sha256"] for f in orig), len(orig))
    san = [f for f in prov if f["status"] == "sanitized original"]
    res["sanitized originals (public hash)"] = (sum(sha256(ROOT / f["public_path"]) == f["sha256"] for f in san), len(san))
    ok = 0
    for p in ("main-m1", "main-m2", "main-m3", "main-m3-candidates"):
        pl, _ = load_plan(ROOT / "plans" / p)
        ok += pl["stimulus_manifest_sha256"] == sha256(STIM / "manifest.jsonl")
    res["frozen plans (hash + manifest)"] = (ok, 4)
    files = [(u["file"], u["file_sha256"]) for s in ("M1", "M2") for u in plan(s)["uploads"]]
    files += [(i["file"], i["sha256"]) for r in plan("M3")["requests"] for i in r["images"]]
    res["submitted files vs plans"] = (sum(sha256(STIM / f) == h for f, h in files), len(files))
    for k, (a, b) in res.items():
        print(f"{k:<36} {a}/{b}")
    good = all(a == b for a, b in res.values())
    print("INTEGRITY OK" if good else "INTEGRITY FAILURE")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
