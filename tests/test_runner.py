"""Mocked-API tests for n13.runner. No network: a fake transport emulates the documented API."""
import json
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from n13.ledger import Ledger
from n13.runner import (MODEL, CredentialError, Runner, Stop, TransportError, freeze_plan, load_api_key,
                        presentation_order, sha256_file, worst_case)

KEY = "tl_FAKE_KEY_0123456789abcdef"
OPTS = [{"label": "o0", "text": "the red circle"}, {"label": "o1", "text": "the blue square"}]


class FakeAPI:
    """Assets: POST -> 201 processing; GET -> processing once, then ready.
    Analyze: per request id (looked up by prompt), a script of responses consumed in order;
    each script item is ('ok', data) | ('raw', status, body) | ('timeout',) | ('interrupt',)."""

    def __init__(self, scripts=None, default=("ok", '{"answer": "the red circle"}')):
        self.scripts = {k: list(v) for k, v in (scripts or {}).items()}
        self.default = default
        self.calls = []
        self.assets = {}

    def __call__(self, method, url, headers, body, timeout):
        assert headers["x-api-key"] == KEY
        path = url.split("/v1.3", 1)[1]
        self.calls.append((method, path, body))
        if method == "POST" and path == "/assets":
            assert headers["Content-Type"].startswith("multipart/form-data; boundary=")
            aid = f"asset{len(self.assets):03d}"
            self.assets[aid] = 0
            return 201, {}, json.dumps({"_id": aid, "status": "processing", "method": "direct"}).encode()
        if method == "GET" and path.startswith("/assets/"):
            aid = path.rsplit("/", 1)[1]
            self.assets[aid] += 1
            st = "ready" if self.assets[aid] > 1 else "processing"
            return 200, {}, json.dumps({"_id": aid, "status": st, "duration": 12.0}).encode()
        if method == "POST" and path == "/analyze":
            b = json.loads(body)
            rid = b["prompt"].split("[")[1].split("]")[0]
            item = (self.scripts.get(rid) or [self.default]).pop(0) if self.scripts.get(rid) else self.default
            kind = item[0]
            if kind == "ok":
                return 200, {"x-ratelimit-request-remaining": "59"}, json.dumps(
                    {"id": "r-" + rid, "data": item[1], "finish_reason": "stop",
                     "usage": {"output_tokens": 9, "input_tokens": 1500}}).encode()
            if kind == "raw":
                return item[1], item[3] if len(item) > 3 else {}, item[2].encode()
            if kind == "timeout":
                raise TransportError("timeout", "simulated")
            if kind == "interrupt":
                raise KeyboardInterrupt()
        raise AssertionError(f"unexpected {method} {path}")

    def analyze_count(self, rid=None):
        return sum(1 for m, p, b in self.calls if p == "/analyze" and (rid is None or f"[{rid}]" in json.loads(b)["prompt"]))


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        t = Path(self.td.name)
        self.stim = t / "stim"
        (self.stim / "videos").mkdir(parents=True)
        (self.stim / "images").mkdir()
        reqs, ups = [], []
        for i in range(6):
            f = self.stim / "videos" / f"v{i}.mp4"
            f.write_bytes(os.urandom(64))
            h = sha256_file(f)
            ups.append({"video_id": f"v{i}", "file": f"videos/v{i}.mp4", "file_sha256": h, "profile": "h264_intra_qp",
                        "size_bytes": 64, "upload_name": f"u{i}.mp4"})
            reqs.append({"request_id": f"R{i}", "kind": "video", "purpose": "t", "scientific": False,
                         "video_id": f"v{i}", "file": f"videos/v{i}.mp4", "file_sha256": h, "billable_seconds": 12.0,
                         "prompt": f"[R{i}] Which object moved first?", "options": OPTS,
                         "response_format": {"type": "json_schema", "json_schema": {"type": "object"}},
                         "params": {"temperature": 0.0, "max_tokens": 512}, "pair_key": f"p{i // 2}"})
        img = self.stim / "images" / "img00.png"
        img.write_bytes(b"\x89PNG fake")
        reqs.append({"request_id": "I0", "kind": "images", "purpose": "t", "scientific": False,
                     "images": [{"name": "img00", "file": "images/img00.png", "sha256": sha256_file(img)}],
                     "prompt": "[I0] Which object?", "options": OPTS, "response_format": None,
                     "params": {"temperature": 0.0, "max_tokens": 512}, "pair_key": None})
        self.plan = {"plan_id": "t", "phase": "smoke", "stimulus_dir": str(self.stim), "max_retries": 2,
                     "order_seed": 1, "uploads": ups, "requests": presentation_order(reqs, 1)}
        self.plan_dir = t / "plan"
        freeze_plan(self.plan, self.plan_dir)
        self.auth = t / "auth.json"
        self.set_cap(1.0)
        self.ledger = Ledger(t / "ledger.jsonl", self.auth)
        self.run_dir = t / "run"
        self.sleeps = []

    def set_cap(self, cap, authorized=True):
        self.auth.write_text(json.dumps({"total_cap_usd": 10.0, "phases": {"smoke": {"cap_usd": cap, "authorized": authorized}}}))

    def runner(self, api):
        return Runner(self.plan_dir, self.run_dir, Ledger(self.ledger.path, self.auth), KEY, transport=api,
                      sleep=self.sleeps.append, poll_interval=0, log=lambda *a: None)

    def results(self):
        evs = [json.loads(x) for x in (self.run_dir / "events.jsonl").read_text().splitlines()]
        return evs, {e["request_id"]: e for e in evs if e["event"] == "result"}

    def tearDown(self):
        self.td.cleanup()


class TestRunner(Base):
    def test_normal_run(self):
        api = FakeAPI()
        self.runner(api).run()
        evs, res = self.results()
        self.assertEqual(len(res), 7)
        for r in res.values():
            self.assertEqual(r["outcome"], "answered")
            self.assertEqual(r["parsed"]["category"], "valid")
            self.assertEqual(r["model_requested"], MODEL)
        for m, p, b in api.calls:
            if p == "/analyze":
                body = json.loads(b)
                self.assertEqual(body["model_name"], "pegasus1.6")
                self.assertIs(body["stream"], False)
                self.assertEqual(body["temperature"], 0.0)
                self.assertEqual(sum(k in body for k in ("video", "image")), 1)
        self.assertTrue(self.ledger.verify_chain())
        self.assertEqual(len(api.assets), 6)
        starts = [e for e in evs if e["event"] == "attempt_start"]
        self.assertTrue(all("request_body" in e and "estimate_usd" in e for e in starts))
        self.assertTrue(any(e["event"] == "attempt_end" and e["latency_s"] >= 0 for e in evs))

    def test_images_persist_hashes_not_bytes(self):
        api = FakeAPI()
        self.runner(api).run()
        evs, _ = self.results()
        s = next(e for e in evs if e["event"] == "attempt_start" and e["request_id"] == "I0")
        self.assertNotIn("base64_string", json.dumps(s["request_body"]))
        sent = next(json.loads(b) for m, p, b in api.calls if p == "/analyze" and "[I0]" in json.loads(b)["prompt"])
        self.assertIn("base64_string", sent["image"][0])
        self.assertNotIn("video", sent)

    def test_malformed_answer_not_retried(self):
        api = FakeAPI({"R1": [("ok", "I think it was probably something")], "R2": [("ok", "")],
                       "R3": [("ok", "I cannot tell from this video.")], "R4": [("ok", "Both at the same time")]})
        self.runner(api).run()
        _, res = self.results()
        self.assertEqual(res["R1"]["parsed"]["category"], "malformed")
        self.assertEqual(res["R2"]["parsed"]["category"], "malformed")
        self.assertEqual(res["R3"]["parsed"]["category"], "refusal")
        self.assertEqual(res["R4"]["parsed"]["category"], "ambiguous")
        for rid in ("R1", "R2", "R3", "R4"):
            self.assertEqual(api.analyze_count(rid), 1)

    def test_provider_body_not_json(self):
        api = FakeAPI({"R0": [("raw", 200, "<html>oops</html>")]})
        self.runner(api).run()
        _, res = self.results()
        self.assertEqual(res["R0"]["outcome"], "provider_malformed")
        self.assertEqual(api.analyze_count("R0"), 1)

    def test_rate_limit_retried_and_charged(self):
        body = json.dumps({"code": "too_many_requests", "message": "slow down"})
        api = FakeAPI({"R0": [("raw", 429, body, {"retry-after": "7"}), ("ok", '{"answer": "the blue square"}')]})
        self.runner(api).run()
        evs, res = self.results()
        self.assertEqual(res["R0"]["parsed"]["label"], "o1")
        self.assertEqual(res["R0"]["attempts"], 2)
        self.assertIn(7.0, self.sleeps)
        ends = [e for e in evs if e["event"] == "attempt_end" and e["request_id"] == "R0"]
        self.assertEqual(len(ends), 2)
        self.assertGreater(ends[0]["charged_usd"], 0)        # conservative: 429 charged
        settles = [r for r in self.ledger.records() if r["type"] == "settle"]
        self.assertEqual(len(settles), len([e for e in evs if e["event"] == "attempt_end"]))

    def test_timeout_retries_exhausted(self):
        api = FakeAPI({"R0": [("timeout",)] * 3})
        self.runner(api).run()
        evs, res = self.results()
        self.assertEqual(res["R0"]["outcome"], "transport_failure")
        self.assertEqual(api.analyze_count("R0"), 3)                 # 1 + max_retries
        charged = [e["charged_usd"] for e in evs if e["event"] == "attempt_end" and e["request_id"] == "R0"]
        self.assertEqual(len(charged), 3)
        self.assertTrue(all(c > 0 for c in charged))

    def test_allowance_exhausted_halts_and_resumes(self):
        from n13.runner import AllowanceExhausted
        order = [r["request_id"] for r in self.plan["requests"]]
        victim = order[2]
        api = FakeAPI({victim: [("raw", 422, json.dumps({"code": "workload_allowance_exhausted", "message": "x"}))]})
        with self.assertRaises(AllowanceExhausted):
            self.runner(api).run()
        self.assertEqual(api.analyze_count(), 3)               # nothing sent after the halt
        evs, res = self.results()
        self.assertNotIn(victim, res)                          # no result: resume will re-send it
        self.assertTrue(any(e["event"] == "run_halted" for e in evs))
        api2 = FakeAPI()
        api2.assets = api.assets
        self.runner(api2).run()
        _, res = self.results()
        self.assertEqual(len(res), 7)
        self.assertEqual(api2.analyze_count(victim), 1)
        for rid in order[:2]:
            self.assertEqual(api2.analyze_count(rid), 0)

    def test_client_error_not_retried_and_free(self):
        api = FakeAPI({"R0": [("raw", 400, json.dumps({"code": "parameter_invalid", "message": "bad"}))]})
        self.runner(api).run()
        evs, res = self.results()
        self.assertEqual(res["R0"]["outcome"], "http_error")
        self.assertEqual(api.analyze_count("R0"), 1)
        self.assertEqual(next(e for e in evs if e["event"] == "attempt_end" and e["request_id"] == "R0")["charged_usd"], 0.0)

    def test_interrupt_and_resume_without_duplicates(self):
        order = [r["request_id"] for r in self.plan["requests"]]
        victim = order[3]
        api = FakeAPI({victim: [("interrupt",)]})
        with self.assertRaises(KeyboardInterrupt):
            self.runner(api).run()
        api2 = FakeAPI()
        api2.assets = {}
        self.runner(api2).run()
        evs, res = self.results()
        self.assertEqual(len(res), 7)
        self.assertEqual(sum(1 for e in evs if e["event"] == "result"), 7)   # exactly one result each
        for rid in order[:3]:
            self.assertEqual(api2.analyze_count(rid), 0)                     # completed calls not repeated
        self.assertEqual(api2.analyze_count(victim), 1)
        orph = [e for e in evs if e["event"] == "attempt_orphaned"]
        self.assertEqual(len(orph), 1)
        self.assertGreater(orph[0]["charged_usd"], 0)
        self.assertEqual(sum(1 for m, p, b in api2.calls if p == "/assets" and m == "POST"), 0)   # assets reused
        t = self.ledger.totals()["smoke"]
        self.assertEqual(t["open"], 0)
        self.assertTrue(self.ledger.verify_chain())

    def test_stop_after_and_rerun_is_noop(self):
        api = FakeAPI()
        with self.assertRaises(Stop):
            self.runner(api).run(stop_after=2)
        self.assertEqual(api.analyze_count(), 2)
        self.runner(api).run()
        self.assertEqual(api.analyze_count(), 7)
        self.runner(api).run()                      # complete run: nothing re-sent
        self.assertEqual(api.analyze_count(), 7)

    def test_budget_exhaustion_sends_nothing_more(self):
        self.set_cap(0.03)   # ~2 video calls at the conservative estimate
        api = FakeAPI()
        self.runner(api).run()
        _, res = self.results()
        skipped = [r for r in res.values() if r["outcome"] == "skipped_budget"]
        answered = [r for r in res.values() if r["outcome"] == "answered"]
        self.assertGreater(len(skipped), 0)
        self.assertEqual(api.analyze_count(), len(answered))
        t = self.ledger.totals()["smoke"]
        self.assertLessEqual(t["committed"] + t["open"], 0.03 + 1e-12)

    def test_unauthorised_phase_sends_nothing(self):
        self.set_cap(1.0, authorized=False)
        api = FakeAPI()
        self.runner(api).run()
        _, res = self.results()
        self.assertTrue(all(r["outcome"] == "skipped_budget" for r in res.values()))
        self.assertEqual(api.analyze_count(), 0)

    def test_key_never_persisted(self):
        api = FakeAPI({"R0": [("raw", 401, json.dumps({"code": "api_key_invalid", "message": f"key {KEY} invalid"}))]})
        self.runner(api).run()
        for f in list(self.run_dir.rglob("*")) + [self.ledger.path]:
            if f.is_file():
                self.assertNotIn(KEY, f.read_text(), f)

    def test_plan_tamper_detected(self):
        p = self.plan_dir / "plan.json"
        p.write_text(p.read_text().replace("Which object", "Which thing"))
        with self.assertRaises(RuntimeError):
            self.runner(FakeAPI())

    def test_worst_case(self):
        wc = worst_case(self.plan)
        self.assertAlmostEqual(wc["worst_case_usd"] - wc["storage_usd"] - wc["token_rounding_usd"],
                               3 * (wc["expected_usd"] - wc["storage_usd"] - wc["token_rounding_usd"]))


class TestSettlementBound(Base):
    def test_settlement_never_exceeds_reservation(self):
        """Realistic usages (as observed in the smoke test, and 20% above) settle at or below the
        reservation for every settlement model."""
        from n13.runner import request_estimate
        r = Runner.__new__(Runner)
        for model in ("A_list_price", "B_plus_prompt_tokens", "C_all_input_tokens"):
            r.plan = {"settlement_model": model}
            for req in self.plan["requests"]:
                est = request_estimate(req, model=model)
                for scale in (1.0, 1.2):
                    usage = {"output_tokens": 14, "input_tokens": int((4617 if req["kind"] == "video" else 617) * scale)}
                    self.assertLessEqual(r.settle_amount(req, est, 200, usage), est + 1e-12, (model, req["kind"]))
                self.assertEqual(r.settle_amount(req, est, 400, None), 0.0)
                self.assertEqual(r.settle_amount(req, est, 503, None), est)


class TestAssetReuse(Base):
    def test_reuse_assets_from_previous_run(self):
        api = FakeAPI()
        self.runner(api).run()
        first_run = self.run_dir
        self.run_dir = Path(self.td.name) / "run2"
        api2 = FakeAPI()
        r = Runner(self.plan_dir, self.run_dir, Ledger(self.ledger.path, self.auth), KEY, transport=api2,
                   sleep=self.sleeps.append, poll_interval=0, log=lambda *a: None, reuse_assets_from=first_run)
        r.run()
        self.assertEqual(sum(1 for m, p, b in api2.calls if p == "/assets"), 0)
        evs, res = self.results()
        self.assertEqual(len(res), 7)
        self.assertEqual(sum(1 for e in evs if e.get("reused_from_run")), 6)


class TestVideoSecondsCap(Base):
    def test_allowance_cap_stops_requests(self):
        self.auth.write_text(json.dumps({"total_cap_usd": 10.0, "total_video_seconds_cap": 100, "prior_video_seconds": 60,
                                         "phases": {"smoke": {"cap_usd": 1.0, "authorized": True, "video_seconds_cap": 1000}}}))
        api = FakeAPI()
        self.runner(api).run()
        _, res = self.results()
        sent = api.analyze_count()
        videos_answered = [r for r in res.values() if r["kind"] == "video" and r["outcome"] == "answered"]
        self.assertEqual(len(videos_answered), 3)        # 60 + 3 x 12 = 96 <= 100; a 4th would be 108
        self.assertTrue(any(r["outcome"] == "skipped_budget" for r in res.values()))
        self.assertEqual(sent, len([r for r in res.values() if r["outcome"] == "answered"]))


class TestPlanAllowList(Base):
    def test_unlisted_plan_refused(self):
        from n13.ledger import BudgetError
        self.auth.write_text(json.dumps({"total_cap_usd": 10.0, "phases": {
            "smoke": {"cap_usd": 1.0, "authorized": True, "authorized_plans": ["some-other-plan"]}}}))
        api = FakeAPI()
        with self.assertRaises(BudgetError):
            self.runner(api).run()
        self.assertEqual(api.calls, [])


class TestOrdering(unittest.TestCase):
    def test_pairs_never_adjacent_and_deterministic(self):
        reqs = [{"request_id": f"r{i}", "pair_key": f"p{i // 2}"} for i in range(40)]
        a = presentation_order(reqs, 7)
        self.assertEqual(a, presentation_order(reqs, 7))
        self.assertNotEqual(a, presentation_order(reqs, 8))
        for x, y in zip(a, a[1:]):
            self.assertNotEqual(x["pair_key"], y["pair_key"])


class TestCredentials(unittest.TestCase):
    def test_env_preferred(self):
        self.assertEqual(load_api_key({"TWELVELABS_API_KEY": " abc \n"}, Path("/nonexistent")), "abc")

    def test_file_permissions_and_location(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "k"
            f.write_text("secret\n")
            os.chmod(f, 0o644)
            with self.assertRaises(CredentialError):
                load_api_key({}, f, repo_root=Path("/nonexistent-repo"))
            os.chmod(f, 0o600)
            self.assertEqual(load_api_key({}, f, repo_root=Path("/nonexistent-repo")), "secret")
            with self.assertRaises(CredentialError):
                load_api_key({}, f, repo_root=Path(td))      # inside the "repo"
        with self.assertRaises(CredentialError):
            load_api_key({}, Path("/nonexistent/key"))


if __name__ == "__main__":
    unittest.main()
