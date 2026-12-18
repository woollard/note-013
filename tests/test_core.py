"""Offline test suite. Run: PYTHONPATH=src python3 -m unittest discover -s tests -v"""
import dataclasses
import json
import re
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from n13 import cost, scoring, stats
from n13.config import DEFAULT, EventConfig, SceneConfig, StimulusConfig
from n13.encode import decoded_native_hashes, encode_sequence, probe_summary
from n13.ledger import BudgetError, Ledger
from n13.oracle import pixel_oracle_direction, pixel_oracle_order, pixel_oracle_single, timeline_oracle
from n13.prompts import build_prompt
from n13.sampling import sample_indices
from n13.scene import FrameStore
from n13.stimuli import (DIRECTION_KINDS, INTERIOR_KINDS, coherence_pair, direction_pair, endpoint_video,
                         interior_pair, make_families, recognition_pair)
from n13.timeline import interior_layout
from n13.verify import all_ok, decoded_pair_checks, source_pair_checks

ROOT = Path(__file__).resolve().parents[1]
# A short, small configuration keeps encode/decode tests fast; geometry logic is unchanged.
SMALL = StimulusConfig(scene=SceneConfig(width=320, height=180, duration_frames=96, supersample=2, object_radius=15),
                       event=EventConfig(ramp_frames=4, hold_frames=6), min_edge_rest_frames=6)


def _pair(kind="rise", gap=10, cfg=SMALL, i=0, offset=0):
    fam = make_families(kind, i + 1, 99)[i]
    st = FrameStore(cfg.scene)
    return fam, st, interior_pair(cfg, fam, st, gap, offset)


class TestTimeline(unittest.TestCase):
    def test_layout_conserves_duration(self):
        for gap in (0, 12, 72, 120):
            for off in (-12, 0, 12):
                L = interior_layout(288, 48, gap, off, 24)
                self.assertEqual(L.a + 2 * L.d + L.g + L.c, 288)
                self.assertEqual(L.slot2[0] - L.slot1[1], gap)

    def test_infeasible_layout_raises(self):
        with self.assertRaises(ValueError):
            interior_layout(288, 48, 160, 0, 24)


class TestCounterfactualPairs(unittest.TestCase):
    def test_interior_pairs_all_kinds(self):
        for kind in INTERIOR_KINDS:
            for i in range(4):
                fam, st, (v1, v2) = _pair(kind, i=i)
                checks = source_pair_checks(v1, v2, st, SMALL.scene, fam)
                self.assertTrue(all_ok(checks), (kind, [c for c in checks if not c["ok"]]))
                self.assertEqual(Counter(v1.sequence), Counter(v2.sequence))
                self.assertNotEqual(v1.sequence, v2.sequence)
                self.assertEqual(v1.sequence[0], v1.sequence[-1])  # endpoints are both the rest frame

    def test_determinism(self):
        a = _pair("pulse", i=2)[2]
        b = _pair("pulse", i=2)[2]
        self.assertEqual(a[0].sequence, b[0].sequence)
        self.assertEqual(a[0].video_id, b[0].video_id)

    def test_direction_pair_is_exact_reversal(self):
        for kind in DIRECTION_KINDS:
            fam = make_families(kind, 1, 5)[0]
            st = FrameStore(SMALL.scene)
            v1, v2 = direction_pair(SMALL, fam, st)
            self.assertEqual(v2.sequence, list(reversed(v1.sequence)))
            self.assertNotEqual(v1.oracle, v2.oracle)
            r1 = pixel_oracle_direction(st.pixels(v1.sequence[0]), st.pixels(v1.sequence[-1]),
                                        {o.obj_id: o.color for o in fam.objects}, kind)
            self.assertEqual(r1["answer"], v1.oracle)

    def test_endpoint_control_interior_is_unanswerable(self):
        fam, st, (v1, v2) = _pair()
        e1, e2 = endpoint_video(SMALL, v1, fam), endpoint_video(SMALL, v2, fam)
        self.assertEqual(e1.sequence, e2.sequence)          # literally identical input
        self.assertIsNone(e1.oracle)

    def test_recognition_pair(self):
        fam = make_families("rise", 1, 3)[0]
        st = FrameStore(SMALL.scene)
        v1, v2 = recognition_pair(SMALL, fam, st)
        self.assertTrue(all_ok(source_pair_checks(v1, v2, st, SMALL.scene, fam)))
        cols = {o.obj_id: o.color for o in fam.objects}
        for v in (v1, v2):
            self.assertEqual(pixel_oracle_single([st.pixels(h) for h in v.sequence], cols)["answer"], v.oracle)

    def test_pixel_oracle_independent_of_timeline(self):
        for kind in INTERIOR_KINDS:
            fam, st, (v1, v2) = _pair(kind, i=1)
            cols = {o.obj_id: o.color for o in fam.objects}
            for v in (v1, v2):
                px = pixel_oracle_order([st.pixels(h) for h in v.sequence], cols)["answer"]
                self.assertEqual(px, v.oracle)
                self.assertEqual(timeline_oracle(v.condition, v.timeline), v.oracle)

    def test_scene_change_detector_catches_tampering(self):
        fam, st, (v1, v2) = _pair()
        other = v1.timeline[1]["actor"]
        # put the other actor's hold frame inside the first actor's rest period
        v1.sequence[2] = v1.sequence[v1.timeline[1]["start"] + 6]
        checks = source_pair_checks(v1, v2, st, SMALL.scene, fam)
        self.assertFalse(all_ok(checks))
        self.assertTrue(other)

    def test_opaque_ids(self):
        fam, st, (v1, v2) = _pair()
        for v in (v1, v2):
            self.assertRegex(v.video_id, r"^v[0-9a-f]{12}$")
        self.assertNotEqual(v1.video_id, v2.video_id)


class TestCounterbalancing(unittest.TestCase):
    def test_full_blocks_balance_factors(self):
        fams = make_families("rise", 64, 11)
        for attr in ("actor_a", "option_first", "mention_first"):
            self.assertEqual(Counter(getattr(f, attr) for f in fams), Counter({"o0": 32, "o1": 32}))
        self.assertEqual(Counter(f.obj(f.actor_a).side for f in fams), Counter({"left": 32, "right": 32}))
        self.assertEqual(Counter(f.option_first == f.actor_a for f in fams), Counter({True: 32, False: 32}))

    def test_pair_answers_balanced_on_every_attribute(self):
        """Within every pair each object is the correct answer exactly once, so the correct answer is
        uncorrelated with colour, shape, side and option position by construction."""
        for f in make_families("region", 16, 2):
            opts = build_prompt(f, "order_region")["options"]
            st = FrameStore(SMALL.scene)
            v1, v2 = interior_pair(SMALL, f, st, 10)
            pos = [[o["label"] for o in opts].index(v.oracle) for v in (v1, v2)]
            self.assertEqual(sorted(pos), [0, 1])
            self.assertEqual({v1.oracle, v2.oracle}, {"o0", "o1"})

    def test_direction_families_balance_base_direction(self):
        fams = make_families("vertical", 16, 4)
        self.assertEqual(Counter(f.base_direction for f in fams), Counter({"up": 8, "down": 8}))
        self.assertEqual(Counter(f.option_first for f in fams), Counter({"up": 8, "down": 8}))


class TestPrompts(unittest.TestCase):
    def test_prompt_has_no_leaks(self):
        for kind in INTERIOR_KINDS:
            for f in make_families(kind, 8, 1):
                t = build_prompt(f, f"order_{kind}")["text"].lower()
                for w in ("frame", "second", "timestamp", "video 1", "v1", "v2", "reversed", "counterfactual",
                          "twiml", "condition", "slot"):
                    self.assertNotIn(w, t)
                self.assertIn(f.obj("o0").description, t)
                self.assertIn(f.obj("o1").description, t)

    def test_option_order_follows_family(self):
        f = make_families("rise", 1, 1)[0]
        p = build_prompt(f, "order_rise")
        self.assertEqual(p["options"][0]["label"], f.option_first)
        self.assertIn("pattern", p["response_schema"]["properties"]["answer"])


class TestScoring(unittest.TestCase):
    OPTS = [{"label": "o0", "text": "the red circle"}, {"label": "o1", "text": "the blue square"}]
    DIR = [{"label": "closer", "text": "closer together"}, {"label": "farther", "text": "farther apart"}]

    def p(self, raw, opts=None):
        return scoring.parse(raw, opts or self.OPTS)

    def test_valid_forms(self):
        for raw, lab in [('{"answer": "the red circle"}', "o0"), ("```json\n{\"answer\":\"the blue square\"}\n```", "o1"),
                         ("The blue square.", "o1"), ("red circle", "o0"), ("It was the red one.", "o0"),
                         ('{"answer": "The Blue Square"}', "o1")]:
            r = self.p(raw)
            self.assertEqual((r.category, r.label), ("valid", lab), raw)

    def test_ambiguous(self):
        for raw in ("Both moved at the same time.", "the red circle and the blue square", "the red square",
                    '{"answer": "neither"}', "They moved simultaneously; the red circle maybe.", "both"):
            self.assertEqual(self.p(raw).category, "ambiguous", raw)

    def test_refusal_and_malformed(self):
        self.assertEqual(self.p("I cannot determine this from the video.").category, "refusal")
        self.assertEqual(self.p("").category, "malformed")
        self.assertEqual(self.p(None).category, "malformed")
        self.assertEqual(self.p('{"answer": 1}').category, "malformed")
        self.assertEqual(self.p("the green triangle").category, "malformed")
        self.assertEqual(self.p("A").category, "malformed")  # positional reply is never coerced

    def test_direction_parsing(self):
        self.assertEqual(self.p("Both objects moved closer together.", self.DIR).label, "closer")
        self.assertEqual(self.p('{"answer": "farther apart"}', self.DIR).label, "farther")
        self.assertEqual(self.p("closer, then farther apart", self.DIR).category, "ambiguous")

    def test_pair_outcomes(self):
        self.assertEqual(scoring.pair_outcome("A", "B", "A", "B"), "both_correct")
        self.assertEqual(scoring.pair_outcome("B", "A", "A", "B"), "both_incorrect")
        self.assertEqual(scoring.pair_outcome("A", "A", "A", "B"), "invariant_A")
        self.assertEqual(scoring.pair_outcome("B", "B", "A", "B"), "invariant_B")
        self.assertEqual(scoring.pair_outcome(None, "B", "A", "B"), "incomplete")
        with self.assertRaises(ValueError):
            scoring.pair_outcome("A", "C", "A", "B")

    def test_uniform_baseline(self):
        m = stats.enumerate_uniform()
        self.assertAlmostEqual(m["individual_accuracy"], 0.5)
        self.assertAlmostEqual(m["paired_accuracy"], 0.25)
        self.assertAlmostEqual(m["counterfactual_sensitivity"], 0.5)
        e = stats.exact_baseline(0.5)
        self.assertAlmostEqual(e["paired_accuracy"], 0.25)

    def test_constant_strategy(self):
        m = scoring.metrics(["invariant_A"] * 10)
        self.assertEqual((m["individual_accuracy"], m["paired_accuracy"], m["counterfactual_sensitivity"]), (0.5, 0.0, 0.0))

    def test_sensitive_but_wrong(self):
        m = scoring.metrics(["both_incorrect"] * 4)
        self.assertEqual((m["individual_accuracy"], m["counterfactual_sensitivity"]), (0.0, 1.0))

    def test_incomplete_kept_separate(self):
        m = scoring.metrics(["both_correct", "incomplete"])
        self.assertEqual(m["paired_accuracy"], 1.0)
        self.assertEqual(m["paired_accuracy_strict"], 0.5)

    def test_family_clustering(self):
        rows = [{"family_id": "f1", "outcome": "both_correct"}] * 9 + [{"family_id": "f2", "outcome": "invariant_A"}]
        r = stats.cluster_bootstrap(rows, "paired_accuracy", n_boot=200)
        self.assertAlmostEqual(r["estimate"], 0.5)   # each family weighs once
        self.assertEqual(r["n_families"], 2)


class TestSampling(unittest.TestCase):
    def test_sampled_multisets_equal_iff_period_divides_asynchrony(self):
        """A uniform sampler sees identical multisets in both pair members exactly when the onset
        asynchrony (d + g) is a whole number of sampling periods; otherwise slot 1 and slot 2 are
        sampled at different event phases and the sampled evidence differs (DESIGN.md S3.3)."""
        fam, st, (v1, v2) = _pair("rise", gap=10)          # d=14, asynchrony 24 frames
        asyn = v1.params["layout"]["onset_asynchrony"]
        self.assertEqual(asyn, 24)
        T = len(v1.sequence)
        for rate in (1, 2, 3, 4, 6, 8):                      # periods 24, 12, 8, 6, 4, 3 frames
            for ph in range(10):
                idx = sample_indices(T, 24, rate, ph / 10)
                self.assertEqual(Counter(v1.sequence[i] for i in idx), Counter(v2.sequence[i] for i in idx), rate)
        unequal = 0
        for ph in range(10):                                 # 0.5 fps: period 48 does not divide 24
            idx = sample_indices(T, 24, 0.5, ph / 10)
            unequal += Counter(v1.sequence[i] for i in idx) != Counter(v2.sequence[i] for i in idx)
        self.assertGreater(unequal, 0)


class TestCoherence(unittest.TestCase):
    def test_permutations_preserve_multiset_and_endpoints(self):
        fam, st, base = _pair("rise", gap=10)
        for mode, blk in (("within_event", 1), ("global", 1), ("block", 6)):
            d1, d2 = coherence_pair(SMALL, fam, base, mode, seed=7, block=blk)
            self.assertEqual(Counter(d1.sequence), Counter(d2.sequence))
            self.assertEqual(Counter(d1.sequence), Counter(base[0].sequence))
            self.assertEqual((d1.sequence[0], d1.sequence[-1]), (d2.sequence[0], d2.sequence[-1]))
            self.assertEqual(d1.params["positions"], d2.params["positions"])
        w1, w2 = coherence_pair(SMALL, fam, base, "within_event", seed=7)
        self.assertEqual(w1.params["precedence_first_over_second"], 1.0)
        self.assertEqual((w1.oracle, w2.oracle), (base[0].oracle, base[1].oracle))
        g1, _ = coherence_pair(SMALL, fam, base, "global", seed=7)
        self.assertIsNone(g1.oracle)
        self.assertLess(g1.params["precedence_first_over_second"], 0.9)


class TestEncoding(unittest.TestCase):
    def _roundtrip(self, profile):
        cfg = dataclasses.replace(SMALL, encode=dataclasses.replace(SMALL.encode, profile=profile))
        fam, st, (v1, v2) = _pair("pulse", cfg=cfg)
        with tempfile.TemporaryDirectory() as td:
            info, dec = [], []
            for v in (v1, v2):
                p = Path(td) / f"{v.video_id}.mp4"
                encode_sequence(v.sequence, st, cfg, p)
                info.append(probe_summary(p))
                dec.append(decoded_native_hashes(p))
        return {c["check"]: c["ok"] for c in decoded_pair_checks(v1, v2, info[0], info[1], dec[0], dec[1])}, info[0]

    def test_submission_profile_exact(self):
        checks, info = self._roundtrip("h264_intra_qp")
        self.assertTrue(all(checks.values()), checks)
        self.assertEqual((info["codec"], info["profile"], info["pix_fmt"]), ("h264", "High", "yuv420p"))
        self.assertEqual(info["format_tags"].get("encoder"), None)

    def test_inter_profile_breaks_equivalence(self):
        checks, _ = self._roundtrip("h264_default")
        self.assertFalse(checks["D8_source_to_decoded_function"])


class TestBudget(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.auth = Path(self.td.name) / "auth.json"
        self.auth.write_text(json.dumps({"total_cap_usd": 1.0, "phases": {
            "offline": {"cap_usd": 0.0, "authorized": True}, "smoke": {"cap_usd": 0.5, "authorized": True},
            "pilot": {"cap_usd": 2.0, "authorized": False}}}))
        self.L = Ledger(Path(self.td.name) / "l.jsonl", self.auth)

    def tearDown(self):
        self.td.cleanup()

    def test_unauthorized_refused(self):
        with self.assertRaises(BudgetError):
            self.L.reserve("pilot", "analyze", 0.01)

    def test_offline_cannot_spend(self):
        with self.assertRaises(BudgetError):
            self.L.reserve("offline", "analyze", 0.001)

    def test_cap_and_settle(self):
        r = self.L.reserve("smoke", "analyze", 0.3)
        self.L.settle(r, 0.25)
        with self.assertRaises(BudgetError):
            self.L.reserve("smoke", "analyze", 0.3)
        self.L.reserve("smoke", "analyze", 0.2)       # open reservation counts at estimate
        self.assertAlmostEqual(self.L.totals()["smoke"]["committed"], 0.25)
        self.assertAlmostEqual(self.L.totals()["smoke"]["open"], 0.2)
        with self.assertRaises(BudgetError):
            self.L.settle(r, 0.1)
        self.assertTrue(self.L.verify_chain())

    def test_three_quantities_and_restate(self):
        L = self.L
        r = L.reserve("smoke", "analyze", 0.3, video_seconds=12)
        L.settle(r, 0.2)                                  # non-free plan: monetary defaults to list price
        t = L.totals()["smoke"]
        self.assertEqual((t["committed"], t["monetary_usd"], t["video_seconds"]), (0.2, 0.2, 12))
        L.restate(r, 0.05, 0.0, "policy change")
        t = L.totals()["smoke"]
        self.assertEqual((t["committed"], t["monetary_usd"], t["video_seconds"]), (0.05, 0.0, 12))
        self.assertTrue(L.verify_chain())
        with self.assertRaises(BudgetError):
            L.restate("nope", 0, 0, "x")

    def test_free_plan_monetary_zero(self):
        a = json.loads(self.auth.read_text())
        a["billing_plan"] = "free"
        self.auth.write_text(json.dumps(a))
        L = Ledger(self.L.path, self.auth)
        r = L.reserve("smoke", "analyze", 0.1)
        L.settle(r, 0.07)
        self.assertEqual(L.totals()["smoke"]["monetary_usd"], 0.0)
        self.assertEqual(L.totals()["smoke"]["committed"], 0.07)

    def test_tamper_detected(self):
        self.L.reserve("smoke", "analyze", 0.1)
        self.L.reserve("smoke", "analyze", 0.1)
        lines = self.L.path.read_text().splitlines()
        lines[0] = lines[0].replace("0.1", "0.0")
        self.L.path.write_text("\n".join(lines) + "\n")
        self.assertFalse(self.L.verify_chain())

    def test_repo_authorization_offline_only(self):
        a = json.loads((ROOT / "budget" / "AUTHORIZATION.json").read_text())
        self.assertEqual(sorted(p for p, v in a["phases"].items() if v["authorized"]), ["main", "n14_e1", "offline", "pilot", "smoke", "tr_calibration"])
        tr = a["phases"]["tr_calibration"]                 # owner 2026-11-25; cap amendment 1 (1,056 -> 1,140 s)
        self.assertEqual((tr["cap_usd"], tr["video_seconds_cap"], tr["authorized_plans"]), (1.0, 1140, ["tr1-a", "tr1-b-gated"]))
        self.assertEqual([(m["from"], m["to"]) for m in a["amendments"]][:4], [(1056, 1140), (3338, 1716), (7.0, 3.0), (5100, 7900)])
        self.assertEqual(a["total_video_seconds_cap"], 7900)          # owner 2026-11-26
        e1, e2 = a["phases"]["n14_e1"], a["phases"]["n14_e2"]
        self.assertEqual((e1["cap_usd"], e1["video_seconds_cap"], e1["authorized_plans"]), (0.5, 845, ["n14-e1a", "n14-e1b"]))
        self.assertEqual((e2["cap_usd"], e2["video_seconds_cap"], e2["authorized"]), (1.5, 2640, False))
        self.assertEqual(a["phases"]["smoke"]["cap_usd"], 1.0)
        self.assertEqual(a["phases"]["pilot"]["authorized_plans"], ["pilot-v1-s1-final", "pilot-v1-s2-final"])  # Stages 1-2 (owner)
        self.assertEqual((a["phases"]["pilot"]["cap_usd"], a["phases"]["pilot"]["video_seconds_cap"]), (2.0, 1600))
        mn = a["phases"]["main"]                           # owner 2026-11-26: staged; M1 only until next authorisation
        self.assertEqual((mn["cap_usd"], mn["video_seconds_cap"], mn["authorized_plans"]), (3.0, 1716, ["main-m1", "main-m2", "main-m3"]))
        self.assertEqual(a["billing_plan"], "free")
        self.assertEqual(a["total_cap_usd"], 10.0)


class TestCost(unittest.TestCase):
    def test_video_request(self):
        c = cost.request_cost(cost.Request("video", 12.0))
        self.assertAlmostEqual(c, 12 * 1.75 / 3600 + 400 * 3 / 1e6 + 512 * 7.5 / 1e6)

    def test_seconds_round_up(self):
        self.assertEqual(cost.request_cost(cost.Request("video", 11.01)), cost.request_cost(cost.Request("video", 12)))

    def test_plan_includes_retries_rounding_storage(self):
        p = cost.plan_cost([cost.Request("video", 12)] * 10, n_assets=10)
        self.assertGreater(p["total_usd"], p["base_usd"] * 1.25)


class TestHygiene(unittest.TestCase):
    def test_network_code_only_in_runner(self):
        pat = re.compile(r"^\s*(import|from)\s+(urllib|http|socket|requests|twelvelabs|aiohttp)\b", re.M)
        for f in (ROOT / "src").rglob("*.py"):
            if f.name == "runner.py":      # the single module allowed to talk to the provider
                continue
            self.assertIsNone(pat.search(f.read_text()), f)

    def test_built_set_if_present(self):
        d = ROOT / "stimuli" / "representative-v2"
        if not (d / "verification.json").exists():
            self.skipTest("set not built")
        v = json.loads((d / "verification.json").read_text())
        self.assertTrue(v["summary"]["all_pairs_ok"])
        sub = json.loads((d / "submission.json").read_text())
        for s in sub:
            self.assertEqual(set(s), {"video_id", "file", "prompt", "response_schema"})
            self.assertRegex(Path(s["file"]).name, r"^v[0-9a-f]{12}\.mp4$")
        # pair members get byte-identical prompts
        man = [json.loads(x) for x in (d / "manifest.jsonl").read_text().splitlines()]
        by_pair = {}
        for m in man:
            by_pair.setdefault(m["pair_id"], set()).add(m["prompt"]["text"])
        self.assertTrue(all(len(p) == 1 for p in by_pair.values()))


if __name__ == "__main__":
    unittest.main()


class TestTRSim(unittest.TestCase):
    """Offline temporal-resolution simulation (n13.tr_sim)."""

    def test_overlap_multiset_and_endpoints(self):
        from n13 import tr_sim
        for d, D in tr_sim.CELLS:
            v1, v2 = tr_sim.timelines(d, D)
            self.assertEqual(Counter(v1), Counter(v2), (d, D))      # palindromic profile => equal multisets
            self.assertEqual((v1[0], v1[-1]), (v2[0], v2[-1]))
            self.assertEqual(tr_sim.observer(v1, range(len(v1))), "A")  # dense sampling recovers order
            self.assertEqual(tr_sim.observer(v2, range(len(v2))), "B")

    def test_pilot_regime_robust(self):
        from n13 import tr_sim
        r = tr_sim.evaluate(48, 144)
        self.assertEqual(r["all_samplers"]["correct"], 1.0)
        self.assertEqual(r["all_samplers"]["multiset_equal"], 1.0)
