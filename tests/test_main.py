"""Main-study plan, derivation and analysis tests (mocked responses; no network)."""
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN = (ROOT / "plans" / "main-m1" / "plan.json").exists()


class _NoLedger:
    def totals(self):
        return {}

    def video_seconds_used(self):
        return 0


def _write_run(plan_dir, run_dir, answer):
    """answer(request, manifest_row) -> label or None (None = not executed)."""
    from n13.main_plans import _man
    from n13.runner import load_plan
    plan, _ = load_plan(plan_dir)
    man = {m["video_id"]: m for m in _man()}
    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / "events.jsonl", "w") as f:
        for r in plan["requests"]:
            lab = answer(r, man.get(r.get("video_id")))
            if lab is None:
                continue
            f.write(json.dumps({"event": "result", "request_id": r["request_id"], "outcome": "answered",
                                "parsed": {"category": "valid", "label": lab}}) + "\n")


@unittest.skipUnless(FROZEN, "main plans not frozen")
class TestMainPlans(unittest.TestCase):
    def test_stage_contents_and_seconds(self):
        from n13.runner import load_plan
        p1, _ = load_plan(ROOT / "plans" / "main-m1")
        p2, _ = load_plan(ROOT / "plans" / "main-m2")
        pc, _ = load_plan(ROOT / "plans" / "main-m3-candidates")
        for p in (p1, p2):
            self.assertEqual(len(p["requests"]), 64)
            self.assertEqual(sum(r["billable_seconds"] for r in p["requests"]), 768)
            self.assertEqual(Counter(r["purpose"].split()[0] for r in p["requests"]),
                             {"primary": 48, "direction_control": 16})
        self.assertEqual(Counter(r["kind"] for r in pc["requests"]), {"video": 96, "images": 48})
        fam = lambda p: {r["pair_key"].split("/")[0] for r in p["requests"]}
        self.assertFalse(fam(p1) & fam(p2))                       # halves are disjoint
        self.assertEqual(len(fam(p1) | fam(p2)), 64)              # 48 interior + 16 direction families

    def test_retry_margin_fits_cumulative_caps(self):
        used, total = 0, 2622                                     # ledger before M1
        for planned in (768, 768, 120):                           # M3: at most 10 recognition videos
            self.assertLessEqual(used + planned * 1.1, 1716)
            self.assertLessEqual(total + planned * 1.1, 5100)
            used, total = used + planned, total + planned

    def test_derive_m3_rule(self):
        from n13.main_plans import derive_m3
        fails = set()

        def ans(r, m):                                            # first 7 primary pairs (M1 order) reversed
            if m["params"]["role_in_study"] == "primary" and (m["pair_id"] in fails or len(fails) < 7):
                fails.add(m["pair_id"])
                return [o for o in ("o0", "o1") if o != m["oracle"]][0]
            return m["oracle"]
        with tempfile.TemporaryDirectory() as td:
            _write_run(ROOT / "plans" / "main-m1", Path(td) / "m1", ans)
            p = derive_m3(Path(td) / "m1", None)
        sel = p["derived_from"]["selected_primary_pairs"]
        self.assertEqual(len(sel), 5)
        self.assertEqual(len(p["derived_from"]["not_executed_contingency_limit"]), 2)
        vids = [r for r in p["requests"] if r["kind"] == "video"]
        self.assertEqual(len(vids), 10)
        self.assertTrue(all(r["kind"] == "images" for r in p["requests"][10:]))
        self.assertEqual(len(p["requests"]), 58)

    def test_unexecuted_not_counted_as_failures(self):
        from n13.main_analysis import analyse
        with tempfile.TemporaryDirectory() as td:
            _write_run(ROOT / "plans" / "main-m1", Path(td) / "m1", lambda r, m: m["oracle"])
            rep = analyse({"M1": Path(td) / "m1", "M2": None, "M3": None}, ledger=_NoLedger())
        pr = rep["primary"]
        self.assertEqual(pr["n_executed"], 24)
        self.assertEqual(pr["n_not_executed"], 24)
        self.assertEqual(pr["paired_accuracy_strict"]["k"], 24)
        self.assertEqual(pr["paired_accuracy_strict"]["n"], 24)
        self.assertFalse(pr["complete_sample"])
        self.assertTrue(pr["test"]["reject_H0"])
        self.assertEqual(pr["test"]["critical_k"], 11)
        self.assertEqual(rep["direction_control"]["M1"]["outcomes"]["both_correct"], 8)

    def test_invalid_answer_is_executed_not_correct(self):
        from n13.main_analysis import analyse
        with tempfile.TemporaryDirectory() as td:
            _write_run(ROOT / "plans" / "main-m1", Path(td) / "m1", lambda r, m: m["oracle"])
            ev = [json.loads(x) for x in (Path(td) / "m1" / "events.jsonl").read_text().splitlines()]
            from n13.runner import load_plan
            plan, _ = load_plan(ROOT / "plans" / "main-m1")
            prim = {r["request_id"] for r in plan["requests"] if r["purpose"].startswith("primary")}
            i = next(j for j, e in enumerate(ev) if e["request_id"] in prim)
            ev[i]["parsed"] = {"category": "ambiguous", "label": None}
            (Path(td) / "m1" / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev))
            rep = analyse({"M1": Path(td) / "m1", "M2": None, "M3": None}, ledger=_NoLedger())
        pr = rep["primary"]
        self.assertEqual(pr["n_executed"], 24)                     # answered, so executed
        self.assertEqual(pr["outcomes"]["incomplete"], 1)
        self.assertEqual(pr["paired_accuracy_strict"]["k"], 23)    # counted as not correct (strict)
        self.assertEqual(pr["paired_accuracy_valid_only"]["n"], 23)


class TestBalance(unittest.TestCase):
    def test_every_half_block_balances_all_four_factors(self):
        from n13.main_build import bits, families, half
        for kind, fams in families().items():
            for h in (0, 1):
                hb = [f for f in fams if half(f) == h]
                self.assertEqual(len(hb), 8, kind)
                self.assertEqual([sum(bits(f)[i] for f in hb) for i in range(4)], [4, 4, 4, 4], (kind, h))

    def test_anchor_rotation(self):
        from n13.main_build import SPEC
        tot = Counter()
        for ki in range(3):
            for h in (0, 1):
                c = SPEC["half_anchor_counts"][h]
                c = c[-ki:] + c[:-ki] if ki else c
                tot.update(dict(zip(("onset", "centre", "offset"), c)))
        self.assertEqual(tot, {"onset": 16, "centre": 16, "offset": 16})


if __name__ == "__main__":
    unittest.main()
