"""Encoding study: which submission encodings preserve decoded-frame equivalence, and how large
are neighbour-dependent discrepancies if the provider re-encodes with a typical inter codec.

  python3 -m n13.encoding_study [--out results/encoding-study.json]

Writes temporary videos to a scratch directory (deleted afterwards).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np

from .config import DEFAULT
from .encode import (PROFILES, decode_frames, decoded_native_hashes, encode, file_sha256, probe_summary)
from .oracle import pixel_oracle_order
from .scene import FrameStore
from .stimuli import INTERIOR_KINDS, interior_pair, make_families
from .verify import decoded_pair_checks

# Plausible server-side re-encodes (we cannot observe the real one).
TRANSCODES = {
    "crf23_gop250": ["-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p"],
    "crf28_gop48": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-g", "48", "-pix_fmt", "yuv420p"],
}


def _transcode(src: Path, dst: Path, args: list[str]):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), *args,
                    "-fps_mode", "passthrough", "-an", str(dst)], check=True)


def _neighbour_dependence(seqs, decoded_lists):
    """For each source frame, max abs pixel difference among all of its decoded copies."""
    copies = defaultdict(list)
    for seq, dec in zip(seqs, decoded_lists):
        for s, d in zip(seq, dec):
            copies[s].append(d)
    worst, mean_abs = 0, []
    for frames in copies.values():
        ref = frames[0].astype(np.int16)
        for f in frames[1:]:
            diff = np.abs(f.astype(np.int16) - ref)
            worst = max(worst, int(diff.max()))
            mean_abs.append(float(diff.mean()))
    return {"max_abs_diff": worst, "mean_abs_diff": float(np.mean(mean_abs)) if mean_abs else 0.0,
            "n_source_frames": len(copies)}


def _signal(store, v):
    """Reference magnitude: mean |held event frame - rest frame| over pixels that change."""
    rest = store.pixels(v.sequence[0]).astype(np.int16)
    t = v.timeline[0]
    hold = store.pixels(v.sequence[(t["start"] + t["end"]) // 2]).astype(np.int16)
    d = np.abs(hold - rest)
    m = d.max(axis=2) > 0
    return {"changed_px": int(m.sum()), "mean_abs_diff_changed": float(d[m].mean())}


def run(out_path: Path, kinds=INTERIOR_KINDS, gap: int = 36) -> dict:
    cfg = DEFAULT
    sc = cfg.scene
    report = {"config_hash": cfg.config_hash(), "gap": gap, "profiles": {}, "transcode_sim": {}, "determinism": {}}
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for kind in kinds:
            fam = make_families(kind, 1, 1313, prefix="ENC")[0]
            store = FrameStore(sc)
            v1, v2 = interior_pair(cfg, fam, store, gap)
            colors = {o.obj_id: o.color for o in fam.objects}
            src_frames = {h: store.pixels(h) for h in set(v1.sequence)}
            for prof in PROFILES:
                paths, infos, decs, rgb = [], [], [], []
                for v in (v1, v2):
                    p = td / f"{kind}_{prof}_{v.role}.mp4"
                    encode((store.pixels(h) for h in v.sequence), len(v.sequence), sc.width, sc.height, sc.fps, p, prof, cfg.encode.qp)
                    paths.append(p)
                    infos.append(probe_summary(p))
                    decs.append(decoded_native_hashes(p))
                    rgb.append(list(decode_frames(p, sc.width, sc.height)))
                checks = decoded_pair_checks(v1, v2, infos[0], infos[1], decs[0], decs[1])
                fid = max(int(np.abs(f.astype(np.int16) - src_frames[s].astype(np.int16)).max())
                          for s, f in zip(v1.sequence, rgb[0]))
                orc = [pixel_oracle_order(rgb[i], colors)["answer"] for i in range(2)]
                entry = {"checks": {c["check"]: c["ok"] for c in checks},
                         "profile_reported": infos[0]["profile"], "pix_fmt": infos[0]["pix_fmt"],
                         "size_bytes": [infos[0]["size"], infos[1]["size"]],
                         "max_abs_err_vs_source_rgb": fid,
                         "neighbour_dependence": _neighbour_dependence((v1.sequence, v2.sequence), rgb),
                         "pixel_oracle_on_decoded": orc, "pixel_oracle_correct": orc == [v1.oracle, v2.oracle]}
                report["profiles"].setdefault(prof, {})[kind] = entry
                if prof == cfg.encode.profile:
                    # determinism: re-encode v1 and compare bytes
                    p2 = td / f"{kind}_{prof}_v1_again.mp4"
                    encode((store.pixels(h) for h in v1.sequence), len(v1.sequence), sc.width, sc.height, sc.fps, p2, prof, cfg.encode.qp)
                    report["determinism"][kind] = file_sha256(paths[0]) == file_sha256(p2)
                    report.setdefault("signal", {})[kind] = _signal(store, v1)
                    for tname, targs in TRANSCODES.items():
                        trgb = []
                        for i, p in enumerate(paths):
                            q = td / f"{kind}_{tname}_{i}.mp4"
                            _transcode(p, q, targs)
                            trgb.append(list(decode_frames(q, sc.width, sc.height)))
                        torc = [pixel_oracle_order(trgb[i], colors)["answer"] for i in range(2)]
                        report["transcode_sim"].setdefault(tname, {})[kind] = {
                            "frames": [len(trgb[0]), len(trgb[1])],
                            "neighbour_dependence": _neighbour_dependence((v1.sequence, v2.sequence), trgb),
                            "pixel_oracle_correct": torc == [v1.oracle, v2.oracle]}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=1, sort_keys=True))
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/encoding-study.json")
    a = ap.parse_args()
    r = run(Path(a.out))
    for prof, kinds in r["profiles"].items():
        ok = all(all(e["checks"].values()) for e in kinds.values())
        print(f"{prof:20s} all-checks={ok}  sizes={[e['size_bytes'][0] for e in kinds.values()]} "
              f"err_vs_src={[e['max_abs_err_vs_source_rgb'] for e in kinds.values()]} "
              f"neigh={[e['neighbour_dependence']['max_abs_diff'] for e in kinds.values()]}")
    for t, kinds in r["transcode_sim"].items():
        print(f"transcode {t:14s} neigh_max={[e['neighbour_dependence']['max_abs_diff'] for e in kinds.values()]} "
              f"neigh_mean={[round(e['neighbour_dependence']['mean_abs_diff'], 3) for e in kinds.values()]} "
              f"oracle_ok={[e['pixel_oracle_correct'] for e in kinds.values()]}")
    print("determinism", r["determinism"])
    print("signal", r["signal"])
