"""Tests of the public artifact (newly authored for publication; not part of the original protocol).

  python3 -m unittest discover -s tests_artifact -v

No test contacts the network: socket connections are blocked for the whole module. Tests that need
numpy/Pillow (the original analysis imports them) or ffmpeg skip with a reason when those are missing.
Negative stimulus fixtures are created at test time in a temporary directory; they are test
fixtures, not historical stimuli, and are never written into the repository.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(ROOT / "src"))
import common  # noqa: E402

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None and importlib.util.find_spec("PIL") is not None
HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
_real_connect = socket.socket.connect


def setUpModule():
    def blocked(*a, **k):
        raise RuntimeError("network access attempted during tests")
    socket.socket.connect = blocked


def tearDownModule():
    socket.socket.connect = _real_connect


def quiet(fn, *a, **k):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **k)


class TestIntegrity(unittest.TestCase):
    def test_sha256sums(self):
        sums = ROOT / "SHA256SUMS"
        if not sums.exists():
            self.skipTest("SHA256SUMS not generated yet")
        bad = []
        for ln in sums.read_text().splitlines():
            h, p = ln.split(None, 1)
            if hashlib.sha256((ROOT / p).read_bytes()).hexdigest() != h:
                bad.append(p)
        self.assertEqual(bad, [])

    def test_provenance_original_hashes(self):
        prov = json.loads((ROOT / "publication" / "PROVENANCE.json").read_text())
        for f in prov["files"]:
            if f["status"] == "byte-identical original":
                self.assertEqual(common.sha256(ROOT / f["public_path"]), f["sha256"], f["public_path"])

    def test_frozen_plans_match_their_hashes(self):
        from n13.runner import load_plan
        for p in ("main-m1", "main-m2", "main-m3", "main-m3-candidates"):
            load_plan(ROOT / "plans" / p)          # raises on mismatch

    def test_plans_reference_the_frozen_manifest(self):
        h = common.sha256(common.STIM / "manifest.jsonl")
        for st in ("M1", "M2", "M3"):
            self.assertEqual(common.plan(st)["stimulus_manifest_sha256"], h)

    def test_submitted_files_present_with_frozen_hashes(self):
        for st in ("M1", "M2"):
            for u in common.plan(st)["uploads"]:
                self.assertEqual(common.sha256(common.STIM / u["file"]), u["file_sha256"])
        for r in common.plan("M3")["requests"]:
            self.assertEqual(len(r["images"]), 10)
            for im in r["images"]:
                self.assertEqual(common.sha256(common.STIM / im["file"]), im["sha256"])

    def test_no_secrets_or_provider_asset_ids_in_events(self):
        for st in ("M1", "M2", "M3"):
            txt = (common.RUNS[st] / "events.jsonl").read_text()
            self.assertNotRegex(txt, r'"[0-9a-f]{24}"')          # provider asset ids
            for e in common.events(st):
                if e["event"] == "run_start":
                    self.assertEqual(e["key_fingerprint"], "<REDACTED>")

    def test_outputs_confined_to_runs(self):
        with self.assertRaises(SystemExit):
            common.output_dir("../results/main")


class TestExecutionRecords(unittest.TestCase):
    def test_176_requests_all_valid_no_retries(self):
        n = valid = attempts = 0
        for st in ("M1", "M2", "M3"):
            ev = common.events(st)
            res = [e for e in ev if e["event"] == "result"]
            self.assertEqual(len(res), len(common.plan(st)["requests"]))
            n += len(res)
            valid += sum(e["parsed"]["category"] == "valid" for e in res)
            attempts += sum(e["event"] == "attempt_start" for e in ev)
            self.assertTrue(all(e["attempts"] == 1 and e["http_status"] == 200 for e in res))
        self.assertEqual((n, valid, attempts), (176, 176, 176))

    def test_original_parser_reproduces_recorded_parses(self):
        from n13.scoring import parse
        for st in ("M1", "M2", "M3"):
            req = {r["request_id"]: r for r in common.plan(st)["requests"]}
            for e in common.events(st):
                if e["event"] == "result":
                    p = parse(e["data"], req[e["request_id"]]["options"])
                    self.assertEqual((p.category, p.label, p.source), (e["parsed"]["category"], e["parsed"]["label"],
                                                                       e["parsed"]["source"]))

    def test_members_receive_identical_prompts_and_options(self):
        man = common.manifest()
        by = {}
        for st in ("M1", "M2"):
            for r in common.plan(st)["requests"]:
                by.setdefault(man[r["video_id"]]["pair_id"], []).append(r)
        for pid, rs in by.items():
            self.assertEqual(len(rs), 2, pid)
            self.assertEqual(rs[0]["prompt"], rs[1]["prompt"])
            self.assertEqual(rs[0]["options"], rs[1]["options"])
            self.assertEqual(rs[0]["response_format"], rs[1]["response_format"])

    def test_wire_body_carries_no_answer_metadata(self):
        for e in common.events("M1"):
            if e["event"] == "attempt_start":
                self.assertEqual(set(e["request_body"]), {"max_tokens", "model_name", "prompt", "response_format",
                                                          "stream", "temperature", "video"})
                self.assertEqual(e["request_body"]["model_name"], "pegasus1.6")
                self.assertEqual((e["request_body"]["temperature"], e["request_body"]["max_tokens"]), (0.0, 512))


class TestScoring(unittest.TestCase):
    def test_strict_pair_semantics(self):
        from n13.scoring import metrics, pair_outcome
        table = {("A", "B"): "both_correct", ("A", "A"): "invariant_A", ("B", "B"): "invariant_B",
                 ("B", "A"): "both_incorrect", (None, "B"): "incomplete"}
        for (p1, p2), want in table.items():
            self.assertEqual(pair_outcome(p1, p2, "A", "B"), want)
        m = metrics(list(table.values()))
        self.assertEqual(m["paired_accuracy_strict"], 1 / 5)       # only A,B counts; invalid counts as failure

    def test_invariant_answers_never_strictly_correct(self):
        from n13.scoring import pair_outcome
        for x in ("A", "B"):
            self.assertNotEqual(pair_outcome(x, x, "A", "B"), "both_correct")

    def test_statistics_reference_and_orientation(self):
        from n13.main_analysis import P0, ALPHA, binom_sf, primary_test
        self.assertEqual((P0, ALPHA), (0.25, 0.025))
        t = primary_test(24, 24)
        self.assertEqual(t["p_value"], 0.25 ** 24)
        self.assertEqual(t["ci95"], [0.8575, 1.0])
        self.assertEqual(t["critical_k"], 11)
        self.assertGreater(binom_sf(11, 24, 0.25), binom_sf(12, 24, 0.25))   # upper tail
        sys.path.insert(0, str(ROOT / "verification"))
        from statlib import clopper_pearson
        self.assertEqual(clopper_pearson(18, 24), [0.5329, 0.9023])


@unittest.skipUnless(HAVE_NUMPY, "numpy and Pillow are needed (the original analysis imports them)")
class TestUnitsAndAnalysis(unittest.TestCase):
    def test_48_realisations_24_scenes_8_per_kind(self):
        from n13.scenes import primary_realisations, scene_groups
        g = scene_groups(common.STIM)
        man = common.manifest()
        role = {m["family"]["family_id"]: m["params"]["role_in_study"] for m in man.values()
                if m["params"]["role_in_study"] in ("primary", "direction_control")}
        inter = {k: v for k, v in g.items() if role.get(v[0]) == "primary"}
        self.assertEqual(sum(len(v) for v in inter.values()), 48)
        self.assertEqual(len(inter), 24)
        self.assertEqual(Counter(k[0] for k in inter), {"rise": 8, "region": 8, "pulse": 8})
        prim = primary_realisations(common.STIM)
        for k, v in inter.items():
            self.assertIn(min(v, key=lambda f: int(f.rsplit("-", 1)[1])), prim)

    def test_primary_selection_ignores_responses(self):
        """Score fabricated all-wrong responses: the primary families and counts must not change."""
        from n13 import main_analysis_a1 as A
        man = common.manifest()
        with tempfile.TemporaryDirectory() as td:
            runs = {}
            for st in ("M1", "M2", "M3"):
                d = Path(td) / st
                d.mkdir()
                with open(d / "events.jsonl", "w") as f:
                    for r in common.plan(st)["requests"]:
                        m = man.get(r.get("video_id"))
                        wrong = (r["options"][0]["label"] if m is None else
                                 next(o["label"] for o in r["options"] if o["label"] != m["oracle"]))
                        f.write(json.dumps({"event": "result", "request_id": r["request_id"], "outcome": "answered",
                                            "parsed": {"category": "valid", "label": wrong}}) + "\n")
                runs[st] = d
            fake = A.analyse(runs, ledger=common.NoLedger())
        real = A.analyse({s: common.RUNS[s] for s in ("M1", "M2", "M3")}, ledger=common.NoLedger())
        fam = lambda rep: sorted(i["primary"] for i in rep["placement_replicates"]["items"])  # noqa: E731
        self.assertEqual(fam(fake), fam(real))
        self.assertEqual(fake["primary"]["n_executed"], real["primary"]["n_executed"])
        self.assertEqual(fake["primary"]["paired_accuracy_strict"]["k"], 0)
        self.assertEqual(real["primary"]["paired_accuracy_strict"]["k"], 24)

    def test_reproduction_all_match(self):
        import reproduce_note
        self.assertEqual(quiet(reproduce_note.main), 0)
        rep = json.loads((ROOT / "runs/public-reproduce/reproduction.json").read_text())
        self.assertTrue(rep["ALL_MATCH"])
        self.assertEqual(rep["units"]["interior_twins"], {"placement_replicate": 19, "exact_duplicate": 5})
        self.assertEqual(rep["units"]["direction_twins"], {"option_order_replicate": 8})

    def test_frozen_files_unchanged_by_reproduction(self):
        before = {p: common.sha256(p) for p in (ROOT / "results").rglob("*") if p.is_file()}
        import reproduce_note
        quiet(reproduce_note.main)
        self.assertEqual(before, {p: common.sha256(p) for p in (ROOT / "results").rglob("*") if p.is_file()})

    def test_source_frames_regenerate_without_encoder(self):
        """Render one pair's source frames with the original generator; they must equal the manifest's
        source-frame hash sequence (no ffmpeg involved)."""
        from n13.config import DEFAULT
        from n13.main_build import SPEC, anchors_for, families, half
        from n13.scene import FrameStore
        from n13.stimuli import interior_pair
        from n13.timeline import anchor_offset
        frames = json.loads((common.STIM / "frames.json").read_text())["frames"]
        man = {(m["pair_id"], m["role"]): m for m in common.manifest().values()}
        fams = families()
        for ki, kind in enumerate(SPEC["kinds"]):
            fam = fams[kind][0]
            anc = anchors_for(ki, half(fam), [f for f in fams[kind] if half(f) == half(fam)])[fam.family_id]
            off = anchor_offset(288, 48, 96, anc, 24)
            v1, v2 = interior_pair(DEFAULT, fam, FrameStore(DEFAULT.scene), 96, off)
            for v in (v1, v2):
                m = man[(v.pair_id, v.role)]
                self.assertEqual(v.video_id, m["video_id"])
                self.assertEqual(v.sequence, [frames[i] for i, n in m["sequence_rle"] for _ in range(n)])

    def test_event_timing_and_placements(self):
        lay = {m["params"]["anchor"]: m["params"]["layout"] for m in common.manifest().values()
               if m["condition"] == "B_interior"}
        self.assertEqual({k: v["a"] for k, v in lay.items()}, {"onset": 24, "centre": 48, "offset": 72})
        for v in lay.values():
            self.assertEqual((v["T"], v["d"], v["g"], v["onset_asynchrony"]), (288, 48, 96, 144))
            self.assertEqual(v["a"] + 2 * v["d"] + v["g"] + v["c"], 288)
        from n13.config import DEFAULT
        from n13.timeline import eased_profile
        p = eased_profile(DEFAULT.event.ramp_frames, DEFAULT.event.hold_frames)
        self.assertEqual((len(p), p.count(1.0), p, min(p) > 0), (48, 24, p[::-1], True))


@unittest.skipUnless(HAVE_NUMPY and HAVE_FFMPEG, "numpy, Pillow and ffmpeg are needed")
class TestDecodedStimuli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import verify_stimuli as V
        cls.V = V
        cls.frames = json.loads((common.STIM / "frames.json").read_text())["frames"]
        cls.pairs = {m1["family"]["family_id"]: (m1, m2) for m1, m2 in V.submitted_pairs()}

    def test_original_pairs_pass(self):
        for fam in ("M-rise-000", "M-region-000", "M-pulse-000", "M-vertical-000"):
            r = self.V.check_pair(*self.pairs[fam], self.frames)
            self.assertTrue(r["ok"], [c for c in r["checks"] if not c["ok"]])
            self.assertNotEqual(r["pixel_oracle_answers"][0], r["pixel_oracle_answers"][1])

    def _fixture(self, td, m, transform, profile="h264_intra_qp"):
        from n13.encode import decode_frames, encode
        src = self.V.submitted_file(m)
        fr = transform(list(decode_frames(src, 640, 360)))
        out = Path(td) / f"fixture-{transform.__name__}-{profile}.mp4"
        encode(iter(fr), len(fr), 640, 360, 24, out, profile, 10)
        return out

    def test_corrupted_fixtures_are_detected(self):
        m1, m2 = self.pairs["M-pulse-000"]
        p1 = self.V.submitted_file(m1)

        def drop_last(f):
            return f[:-1] + f[-2:-1]            # same length, one frame duplicated: multiplicities change

        def reverse_all(f):
            return f[::-1]                      # full-video reversal instead of interior swap

        def same_as_v1(f):
            return f
        with tempfile.TemporaryDirectory() as td:
            cases = {"multiplicity": (p1, self._fixture(td, m2, drop_last)),
                     "full_reversal": (p1, self._fixture(td, m1, reverse_all)),
                     "invariant_video": (p1, self._fixture(td, m1, same_as_v1)),
                     "lossy_long_gop": (p1, self._fixture(td, m2, same_as_v1, "h264_default"))}
            for name, files in cases.items():
                r = self.V.check_pair(m1, m2, self.frames, files)
                self.assertFalse(r["ok"], name)
            r = self.V.check_pair(m1, m2, self.frames, cases["multiplicity"])
            failed = {c["check"] for c in r["checks"] if not c["ok"]}
            self.assertIn("D4_decoded_multiset", failed)


@unittest.skipUnless(HAVE_NUMPY, "numpy and Pillow are needed")
class TestRerunOffline(unittest.TestCase):
    def test_gates_refuse_without_approval(self):
        sys.path.insert(0, str(ROOT / "experiment"))
        import rerun
        self.assertFalse(json.loads((ROOT / "execution.json").read_text())["public-smoke"]["approved"])
        self.assertEqual(quiet(rerun.main, ["smoke", "--run-name", "t", "--max-usd", "0"]), 5)
        self.assertEqual(quiet(rerun.main, ["full", "--plan", "main-m1", "--run-name", "t", "--max-usd", "0"]), 5)

    def test_mocked_transport_smoke(self):
        """The original Runner against a MOCKED transport (no provider contact): uploads, analyze calls,
        parsing and event records for the two-request smoke plan."""
        sys.path.insert(0, str(ROOT / "experiment"))
        import rerun
        from n13.runner import Runner, load_plan
        with tempfile.TemporaryDirectory(dir=ROOT / "runs") as td:
            d = Path(td)
            pd = rerun.smoke_plan(d)
            plan, _ = load_plan(pd)
            man = common.manifest()
            answer = {r["video_id"]: next(o["text"] for o in r["options"] if o["label"] == man[r["video_id"]]["oracle"])
                      for r in plan["requests"]}
            by_hash16 = {r["file_sha256"][:16]: r["video_id"] for r in plan["requests"]}
            calls = []

            def transport(method, url, headers, body, timeout):
                calls.append(url.rsplit("/", 1)[-1])
                if url.endswith("/assets"):                     # multipart upload: filename u<sha16>.mp4
                    h16 = body.split(b'filename="u', 1)[1][:16].decode()
                    return 201, {}, json.dumps({"_id": "a" + h16, "status": "processing"}).encode()
                if "/assets/" in url:
                    return 200, {}, json.dumps({"_id": url.rsplit("/", 1)[-1], "status": "ready"}).encode()
                vid = by_hash16[json.loads(body)["video"]["asset_id"][1:]]
                return 200, {}, json.dumps({"id": "x", "data": json.dumps({"answer": answer[vid]}), "finish_reason": "stop",
                                            "usage": {"input_tokens": 1, "output_tokens": 1}}).encode()
            L = rerun.make_ledger(d, plan, 1.0)
            Runner(pd, d, L, "test-key", transport=transport, sleep=lambda s: None, log=lambda *a: None).run()
            ev = [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines()]
            res = [e for e in ev if e["event"] == "result"]
            self.assertEqual(len(res), 2)
            self.assertTrue(all(e["outcome"] == "answered" and e["parsed"]["category"] == "valid" for e in res))
            self.assertNotIn("test-key", (d / "events.jsonl").read_text())
            self.assertEqual(calls.count("analyze"), 2)
            self.assertTrue(all(e["parsed"]["label"] == common.manifest()[e["video_id"]]["oracle"] for e in res))


@unittest.skipUnless(HAVE_NUMPY, "numpy and Pillow are needed")
class TestIndependentVerification(unittest.TestCase):
    def test_original_verifier_all_pass(self):
        import verify_independent
        self.assertEqual(quiet(verify_independent.main), 0)

    def test_verifier_imports_no_n13(self):
        for f in ("independent_verify.py", "statlib.py", "rederive_main.py"):
            txt = (ROOT / "verification" / f).read_text()
            self.assertNotRegex(txt, r"(?m)^\s*(from|import)\s+n13", f)


class TestOriginalSuites(unittest.TestCase):
    """The four original test modules run against the public layout. Exactly five tests cannot run
    here because they need materials deliberately not published (see README, Tests)."""
    EXPECTED_ERRORS = {
        "test_core.TestBudget.test_repo_authorization_offline_only",       # budget/AUTHORIZATION.json (accounting)
        "test_core.TestTRSim.test_overlap_multiset_and_endpoints",        # n13.tr_sim (TR-1 / Note 14 code)
        "test_core.TestTRSim.test_pilot_regime_robust",                   # n13.tr_sim
        "test_main.TestMainPlans.test_derive_m3_rule",                    # never-submitted recognition videos
        "test_scenes.TestMainAudit.test_no_scene_reuse_between_scientific_sets",  # pilot / TR-1 manifests
    }

    @unittest.skipUnless(HAVE_NUMPY and HAVE_FFMPEG, "numpy, Pillow and ffmpeg are needed by the original suites")
    def test_original_suites(self):
        r = subprocess.run([sys.executable, "-m", "unittest", "-v"], cwd=ROOT / "tests", capture_output=True, text=True,
                           env={"PYTHONPATH": str(ROOT / "src"), "PATH": __import__("os").environ["PATH"]})
        bad = set()
        for ln in r.stderr.splitlines():
            if ln.startswith(("ERROR: ", "FAIL: ")):
                bad.add(ln.split(" (", 1)[1].rstrip(")"))
        self.assertEqual(bad, self.EXPECTED_ERRORS, r.stderr[-3000:])
        self.assertIn("Ran 83 tests", r.stderr)


if __name__ == "__main__":
    unittest.main()
