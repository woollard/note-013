"""Semantic-scene regression tests: duplicates must be detected even when internal ids differ."""
import json
import tempfile
import unittest
from pathlib import Path

from n13.scenes import audit_plans, cross_set_reuse, primary_realisations, scene_groups, scene_key

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "stimuli" / "main-v1"


def fam(o0, o1, actor, opt, men, base=None):
    return {"objects": [dict(obj_id="o0", **o0), dict(obj_id="o1", **o1)], "actor_a": actor,
            "option_first": opt, "mention_first": men, "base_direction": base}


class TestSceneKey(unittest.TestCase):
    R = {"color": "red", "shape": "circle", "side": "left"}
    B = {"color": "blue", "shape": "square", "side": "right"}

    def test_relabelled_twin_is_same_scene(self):
        a = fam(self.R, self.B, "o0", "o0", "o1")
        b = fam(self.B, self.R, "o1", "o1", "o0")          # labels swapped, same physical scene
        self.assertEqual(scene_key(a, "rise"), scene_key(b, "rise"))

    def test_different_first_actor_or_side_is_different_scene(self):
        a = fam(self.R, self.B, "o0", "o0", "o1")
        self.assertNotEqual(scene_key(a, "rise"), scene_key(fam(self.R, self.B, "o1", "o0", "o1"), "rise"))
        moved = dict(self.R, side="right"), dict(self.B, side="left")
        self.assertNotEqual(scene_key(a, "rise"), scene_key(fam(*moved, "o0", "o0", "o1"), "rise"))
        self.assertNotEqual(scene_key(a, "rise"), scene_key(a, "pulse"))

    def test_direction_twins_same_scene(self):
        a = fam(self.R, self.B, "o0", "up", "o0", "up")
        b = fam(self.B, self.R, "o1", "down", "o1", "down")
        self.assertEqual(scene_key(a, "vertical"), scene_key(b, "vertical"))


@unittest.skipUnless((ROOT / "plans" / "main-m1" / "plan.json").exists(), "main plans not frozen")
class TestMainAudit(unittest.TestCase):
    def test_main_scene_structure(self):
        g = scene_groups(MAIN)
        inter = [k for k in g if k[0] in ("rise", "region", "pulse")]
        self.assertEqual(len(inter), 24)
        self.assertEqual(len([k for k in g if k[0] == "vertical"]), 8)
        self.assertTrue(all(len(v) == 2 for v in g.values()))
        self.assertEqual(len(primary_realisations(MAIN)), 32)

    def test_exact_request_duplication_detected(self):
        r = audit_plans([ROOT / "plans" / "main-m1", ROOT / "plans" / "main-m2"])
        self.assertEqual(r["n_exact_duplicate_groups"], 10)        # 2 + 3 same-anchor interior twin pairs
        self.assertTrue(all(len(v) == 2 for v in r["exact_duplicate_requests"]))

    def test_no_unintended_scene_reuse_across_stages(self):
        r = audit_plans([ROOT / "plans" / "main-m1", ROOT / "plans" / "main-m2"])
        self.assertEqual(r["scene_reuse_across_plans"], {})
        self.assertEqual(r["n_scenes_by_plan"], {"main-m1": 16, "main-m2": 16})
        r3 = audit_plans([ROOT / "plans" / "main-m1", ROOT / "plans" / "main-m3-candidates"])
        self.assertEqual(r3["scene_reuse_across_plans"], {"main-m1|main-m3-candidates": 12})   # intended (recognition)

    def test_no_scene_reuse_between_scientific_sets(self):
        r = cross_set_reuse(["pilot-v1", "tr1-v1", "main-v1"])
        self.assertEqual(set(r["shared"].values()), {0})

    def test_primary_rule_is_manifest_only_and_lowest_index(self):
        p = primary_realisations(MAIN)
        for f, v in p.items():
            for t in v["twins"]:
                self.assertLess(int(f.rsplit("-", 1)[1]), int(t.rsplit("-", 1)[1]))
        self.assertEqual(p, primary_realisations(MAIN))

    def test_amendment_changes_no_requests(self):
        fc = json.loads((ROOT / "results" / "main" / "freeze-checks.json").read_text())["hashes"]
        for name in ("main-m1", "main-m2", "main-m3-candidates"):
            self.assertEqual((ROOT / "plans" / name / "plan.sha256").read_text().split()[0], fc[f"plan:{name}"])


@unittest.skipUnless((ROOT / "plans" / "main-m1" / "plan.json").exists(), "main plans not frozen")
class TestAmendedAnalysis(unittest.TestCase):
    def test_scene_level_primary_and_twins(self):
        from test_main import _NoLedger, _write_run
        from n13.main_analysis_a1 import analyse
        with tempfile.TemporaryDirectory() as td:
            _write_run(ROOT / "plans" / "main-m1", Path(td) / "m1", lambda r, m: m["oracle"])
            rep = analyse({"M1": Path(td) / "m1", "M2": None, "M3": None}, ledger=_NoLedger())
        pr = rep["primary"]
        self.assertEqual((pr["n_executed"], pr["n_planned"]), (12, 24))
        self.assertEqual(pr["paired_accuracy_strict"]["k"], 12)
        self.assertEqual(pr["test"]["critical_k"], 7)               # executed n = 12: P(X>=7|.25)=0.014
        self.assertFalse(pr["test"]["complete_sample"])
        self.assertEqual(rep["exact_duplicates_interior"]["n_executed_pairs"], 2)
        self.assertEqual(rep["exact_duplicates_interior"]["videos_identical_response"], "4/4")
        self.assertEqual(rep["placement_replicates"]["n_executed"], 10)
        self.assertEqual(rep["clustered_all_realisations"]["n_scenes"], 12)
        self.assertEqual(rep["direction_control"]["primary_scenes"]["n_executed"], 4)

    def test_precision_n24(self):
        from n13.main_analysis_a1 import precision
        p = precision(24)
        self.assertEqual(p["critical_k_vs_0.25"], 11)
        self.assertAlmostEqual(p["lower_bound_if"]["24/24"], 0.8575, places=3)


if __name__ == "__main__":
    unittest.main()
