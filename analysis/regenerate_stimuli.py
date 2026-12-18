"""Workflows C and E: regenerate the original main-v1 stimuli and compare them with the frozen files
(newly authored wrapper around the ORIGINAL builder, n13.main_build.build, which is called unchanged).

The original reconstruction check is `python3 -m n13.main_build --check`: the same builder rebuilds
the set in a temporary directory and requires byte-identical records and files. It expects all 224
videos to be present, but this repository includes only the 102 that were submitted, so this wrapper
performs the same comparison against the published files and the frozen hashes instead:

  * manifest.jsonl, assignment.json, image_sets_v2.json, frames.json, verification.json: byte-identical
  * every regenerated video (224, including the 48 never-submitted recognition-candidate pairs):
    sha256 equal to the frozen manifest's file_sha256
  * every included submission video and every image-control PNG: byte-identical to the regenerated file
  * the build's own source/decoded checks (all pairs ok) and balance audit equal the frozen one

Requirements: numpy, Pillow and ffmpeg/ffprobe with libx264 on PATH. Byte-identical video output
was established with ffmpeg 8.0.1 (Homebrew 8.0.1_4) and x264 r3222; other encoder builds may give
different bytes, in which case decoded-frame comparison (analysis/verify_stimuli.py) is the check.
The PNG stills are byte-identical only when Pillow writes them with zlib 1.2.12 (the original
environment: Homebrew Python 3.14's Pillow 12.3.0). The PyPI Pillow 12.3.0 wheel bundles zlib-ng and
writes different PNG bytes for identical pixels; the report then shows pixel identity separately.

NEVER run `python3 -m n13.main_build` without --check here: the original entry point deletes and
rebuilds stimuli/main-v1 in place.

  python3 analysis/regenerate_stimuli.py            # writes runs/public-regenerate/main-v1 (about 10-20 min)
"""
from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, STIM, output_dir, sha256  # noqa: E402

from n13 import main_build  # noqa: E402


def tool_version(cmd):
    try:
        return subprocess.run([cmd, "-version"], capture_output=True, text=True).stdout.splitlines()[0]
    except (OSError, IndexError):
        return None


def main() -> int:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("ffmpeg and ffprobe (with libx264) are required on PATH")
        return 2
    base = output_dir("public-regenerate")
    out = base / "main-v1"
    if out.exists():
        shutil.rmtree(out)
    t0 = time.time()
    summary = main_build.build(out)
    (out / "balance_audit.json").write_text(json.dumps(main_build.balance_audit(out), indent=1, default=dict))
    elapsed = time.time() - t0
    rep = {"environment": {"python": platform.python_version(), "platform": platform.platform(),
                           "ffmpeg": tool_version("ffmpeg"), "numpy": __import__("numpy").__version__,
                           "Pillow": __import__("PIL").__version__,
                           "Pillow_zlib": __import__("PIL.features", fromlist=["version"]).version("zlib")},
           "elapsed_s": round(elapsed, 1), "build_summary": json.loads(json.dumps(summary, default=dict))}
    recs = {}
    for f in ("manifest.jsonl", "assignment.json", "image_sets_v2.json", "frames.json", "verification.json",
              "balance_audit.json"):
        recs[f] = (out / f).read_bytes() == (STIM / f).read_bytes()
    rep["records_byte_identical"] = recs
    man = [json.loads(x) for x in (STIM / "manifest.jsonl").read_text().splitlines()]
    vid = {m["video_id"]: sha256(out / m["file"]) == m["file_sha256"] for m in man}
    rep["regenerated_videos_match_frozen_hash"] = {"k": sum(vid.values()), "n": len(vid),
                                                   "mismatches": [k for k, v in vid.items() if not v]}
    inc = sorted((STIM / "videos").glob("*.mp4"))
    rep["included_videos_byte_identical"] = {"k": sum((out / "videos" / p.name).read_bytes() == p.read_bytes() for p in inc),
                                             "n": len(inc)}
    pngs = sorted((STIM / "images-v2").rglob("*.png"))
    rep["image_stills_byte_identical"] = {"k": sum((out / p.relative_to(STIM)).read_bytes() == p.read_bytes() for p in pngs),
                                          "n": len(pngs)}
    import numpy as np
    from PIL import Image
    rep["image_stills_pixel_identical"] = {"k": sum(np.array_equal(np.asarray(Image.open(p)), np.asarray(Image.open(out / p.relative_to(STIM))))
                                                    for p in pngs), "n": len(pngs)}
    rep["BYTE_FOR_BYTE"] = (all(recs.values()) and rep["regenerated_videos_match_frozen_hash"]["k"] == len(vid)
                            and rep["included_videos_byte_identical"]["k"] == len(inc)
                            and rep["image_stills_byte_identical"]["k"] == len(pngs)
                            and summary["all_pairs_ok"] and summary["image_sets_ok"])
    (base / "regeneration-report.json").write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: v for k, v in rep.items() if k != "build_summary"}, indent=1))
    print("BYTE-FOR-BYTE RECONSTRUCTION" if rep["BYTE_FOR_BYTE"] else "NOT byte-identical (see report)")
    return 0 if rep["BYTE_FOR_BYTE"] else 1


if __name__ == "__main__":
    sys.exit(main())
