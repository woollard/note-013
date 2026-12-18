"""Workflow D: verify the counterfactual invariants on the actual encoded submission files
(newly authored driver; every check function it applies is ORIGINAL code from src/n13, unchanged).

For each submitted pair (24 x 2 interior realisations and 16 direction realisations = 64 pairs, 102
distinct files) it decodes both MP4 files with ffmpeg and applies:

  original n13.verify.decoded_pair_checks:
    D1 frame counts (288)      D2 dimensions / fps / pixel format / codec / profile equal
    D3 durations equal         D4 decoded-frame multisets equal, multiplicities included (native yuv420p
                                  frame MD5s from ffmpeg's framemd5 muxer, compared as Counters)
    D5 opening R^a and closing R^c sequences identical (interior; full a and c lengths)
    D8 each source frame decodes identically wherever it occurs
    D9 non-visual container data (stream layout, tags, file size) identical
  checks of the original build (n13.main_build.build, reproduced here):
    D10 first and last decoded frames identical (interior)
    D11 v2 is the exact decoded frame reversal of v1 (direction)
    6b  the original pixel oracle (n13.oracle) run on decoded RGB frames, which reads only pixels and
        the two object colours, returns the manifest answer for each member; the answers differ
  plus, for this public check:
    expected geometry      640x360, 24 fps, 288 frames, H.264 High yuv420p
    decoded MD5s equal the frozen manifest record (decoded_frame_md5)
    file sha256 equals the frozen manifest record

The equivalence established here is at the submission boundary (the files sent to the provider).
Provider-side decoding, sampling, resizing or tokenisation is undocumented and is not covered.

  python3 analysis/verify_stimuli.py                  # all 64 submitted pairs (a few minutes)
  python3 analysis/verify_stimuli.py --family M-rise-000
  python3 analysis/verify_stimuli.py --files a.mp4 b.mp4 --like M-rise-000   # any two files, scored
        against that family's manifest geometry (used by the tests' corrupted fixtures)
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import STIM, manifest, output_dir, plan, sha256  # noqa: E402

from n13.encode import decode_frames, decoded_native_hashes, probe_summary  # noqa: E402
from n13.oracle import pixel_oracle_direction, pixel_oracle_order  # noqa: E402
from n13.verify import decoded_pair_checks  # noqa: E402


def source_sequence(m: dict, frames: list[str]) -> list[str]:
    return [frames[i] for i, n in m["sequence_rle"] for _ in range(n)]


def submitted_pairs() -> list[tuple[dict, dict]]:
    man = manifest()
    ids = {r["video_id"] for s in ("M1", "M2") for r in plan(s)["requests"]}
    by = {}
    for v in ids:
        m = man[v]
        by.setdefault(m["pair_id"], {})[m["role"]] = m
    return [(p["v1"], p["v2"]) for _, p in sorted(by.items())]


_BY_HASH: dict = {}


def submitted_file(m: dict) -> Path:
    """The included file for a manifest row. Exact-duplicate realisations have their own video ids but
    the same bytes; the frozen plans upload each distinct file once (plans/*/plan.json `uploads`), and
    only those uploaded files are included, so files are located by sha256."""
    if not _BY_HASH:
        for s in ("M1", "M2"):
            for u in plan(s)["uploads"]:
                _BY_HASH[u["file_sha256"]] = STIM / u["file"]
    return _BY_HASH[m["file_sha256"]]


def check_pair(m1: dict, m2: dict, frames: list[str], files: tuple[Path, Path] | None = None) -> dict:
    p1, p2 = files or (submitted_file(m1), submitted_file(m2))
    v1 = SimpleNamespace(sequence=source_sequence(m1, frames), condition=m1["condition"], params=m1["params"])
    v2 = SimpleNamespace(sequence=source_sequence(m2, frames), condition=m2["condition"], params=m2["params"])
    i1, i2 = probe_summary(p1), probe_summary(p2)
    d1, d2 = decoded_native_hashes(p1), decoded_native_hashes(p2)
    checks = decoded_pair_checks(v1, v2, i1, i2, d1, d2)
    W, H = i1["width"], i1["height"]
    r1, r2 = list(decode_frames(p1, W, H)), list(decode_frames(p2, W, H))
    cols = {o["obj_id"]: o["color"] for o in m1["family"]["objects"]}
    if m1["condition"] == "B_interior":
        checks.append({"check": "D10_decoded_endpoints_identical", "ok": d1[0] == d2[0] and d1[-1] == d2[-1]})
        px = [pixel_oracle_order(fr, cols) for fr in (r1, r2)]
        answers = [x["answer"] for x in px]
        onsets = [x.get("intervals") for x in px]
    else:
        checks.append({"check": "D11_decoded_reversal", "ok": d1 == list(reversed(d2))})
        px = [pixel_oracle_direction(fr[0], fr[-1], cols, m1["kind"]) for fr in (r1, r2)]
        answers, onsets = [x["answer"] for x in px], None
    checks.append({"check": "6b_pixel_oracle_decoded_matches", "ok": answers == [m1["oracle"], m2["oracle"]],
                   "detail": answers})
    checks.append({"check": "oracle_answers_differ", "ok": answers[0] is not None and answers[0] != answers[1]})
    checks.append({"check": "expected_geometry", "ok": all((i["width"], i["height"], i["fps"], i["nb_read_frames"],
                                                            i["codec"], i["profile"], i["pix_fmt"])
                                                           == (640, 360, 24.0, 288, "h264", "High", "yuv420p")
                                                           for i in (i1, i2))})
    checks.append({"check": "decoded_md5_equal_frozen_record",
                   "ok": d1 == m1["decoded_frame_md5"] and d2 == m2["decoded_frame_md5"]})
    checks.append({"check": "file_sha256_equal_frozen_record",
                   "ok": sha256(p1) == m1["file_sha256"] and sha256(p2) == m2["file_sha256"]})
    return {"pair_id": m1["pair_id"], "family": m1["family"]["family_id"], "kind": m1["kind"],
            "condition": m1["condition"], "files": [p1.name, p2.name], "ok": all(c["ok"] for c in checks),
            "pixel_oracle_answers": answers, "pixel_oracle_intervals": onsets,
            "manifest_answers": [m1["oracle"], m2["oracle"]],
            "distinct_decoded_frames": len(set(d1)), "checks": checks}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", help="only this family's submitted pair, e.g. M-rise-000")
    ap.add_argument("--files", nargs=2, type=Path, help="check two arbitrary files ...")
    ap.add_argument("--like", help="... against this family's manifest records (with --files)")
    a = ap.parse_args(argv)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("ffmpeg and ffprobe are required on PATH")
        return 2
    frames = json.loads((STIM / "frames.json").read_text())["frames"]
    pairs = submitted_pairs()
    if a.family or a.like:
        pairs = [p for p in pairs if p[0]["family"]["family_id"] == (a.like or a.family)]
        if not pairs:
            print("no submitted pair for that family")
            return 2
    results = [check_pair(m1, m2, frames, tuple(a.files) if a.files else None) for m1, m2 in pairs]
    for r in results:
        bad = [c["check"] for c in r["checks"] if not c["ok"]]
        print(f"{r['pair_id']:<28} {r['kind']:<9} oracle={r['pixel_oracle_answers']} "
              f"{'all checks pass' if not bad else 'FAILED: ' + ', '.join(bad)}")
    n_ok = sum(r["ok"] for r in results)
    files = {f for r in results for f in r["files"]}
    print(f"\n{n_ok}/{len(results)} pairs pass all checks ({len(files)} distinct files decoded)")
    if not a.files:
        out = output_dir("public-verify-stimuli")
        name = f"verify-{a.family}.json" if a.family else "verify-all.json"
        (out / name).write_text(json.dumps({"n_pairs": len(results), "n_ok": n_ok, "pairs": results}, indent=1))
        print(f"written to runs/{out.name}/{name}")
    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
