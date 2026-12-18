"""Inference runner for Pegasus 1.6 (Twelve Labs API v1.3). The only network code in the repo.

Design (owner requirements, 2026-11-25):
  * model_name "pegasus1.6" is sent explicitly in every request; requested and (if any) returned
    model identifiers are recorded.
  * Plans are frozen JSON (plan.json + SHA-256). Request order is a seeded shuffle with pair
    members never adjacent; the seed and order are part of the frozen plan.
  * Every video / image request is independent: one HTTP call, no conversation state.
  * Every attempt is reserved in the ledger before it is sent and settled afterwards, under a
    conservative billing policy (docs/API-WIRE-SPEC.md). A request is never sent if its
    reservation is refused (unauthorised phase, phase cap, total cap).
  * Retries: only transport failures (timeout, connection), 429 and 5xx; at most `max_retries`;
    each retry is its own ledger reservation. A 200 response is final whatever its content:
    malformed, refusal and ambiguous answers are never retried.
  * Append-only event log (events.jsonl). Resumption skips requests with a recorded result; an
    attempt that started but never finished (interrupted) is settled at its full estimate as an
    orphan before the request is re-sent.
  * The API key comes from $TWELVELABS_API_KEY or ~/.config/note13/twelvelabs_api_key (must be
    outside the repo, mode 0600). It is never written anywhere; all persisted text is redacted.
  * The runner never sees oracle answers: plans carry opaque video ids, prompts and options only.

CLI
  python3 -m n13.runner preflight <plan_dir>
  python3 -m n13.runner run <plan_dir> --run-dir <dir> [--stop-after N]
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import random
import socket
import stat
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import cost
from .ledger import BudgetError, Ledger, _usd
from .scoring import parse

API_BASE = "https://api.twelvelabs.io/v1.3"
MODEL = "pegasus1.6"
ROOT = Path(__file__).resolve().parents[2]
KEY_FILE = Path.home() / ".config" / "note13" / "twelvelabs_api_key"
FREE_STATUSES = {400, 401, 403, 404}          # rejected at validation/auth: charged $0
RETRY_STATUSES = {429, 500, 502, 503, 504}
RATE_HEADERS = ("retry-after", "x-ratelimit-dimensions")


# ------------------------------------------------------------------ credentials

class CredentialError(RuntimeError):
    pass


def load_api_key(env=os.environ, key_file: Path = KEY_FILE, repo_root: Path = ROOT) -> str:
    k = env.get("TWELVELABS_API_KEY")
    if k:
        return k.strip()
    p = Path(key_file).expanduser().resolve()
    if not p.exists():
        raise CredentialError(f"no API key: set TWELVELABS_API_KEY or create {key_file} (mode 600)")
    if repo_root.resolve() in p.parents:
        raise CredentialError("key file must live outside the repository")
    if stat.S_IMODE(p.stat().st_mode) & 0o077:
        raise CredentialError(f"{key_file} must not be readable by group/others (chmod 600)")
    k = p.read_text().strip()
    if not k:
        raise CredentialError("key file is empty")
    return k


def key_fingerprint(key: str) -> str:
    """Non-reversible identifier for provenance (first 8 hex of SHA-256)."""
    return hashlib.sha256(key.encode()).hexdigest()[:8]


class Redactor:
    def __init__(self, secret: str):
        self.secret = secret

    def __call__(self, obj):
        s = json.dumps(obj, sort_keys=True) if not isinstance(obj, str) else obj
        if self.secret and self.secret in s:
            s = s.replace(self.secret, "[REDACTED]")
        return s if isinstance(obj, str) else json.loads(s)


# ------------------------------------------------------------------ transport

class TransportError(RuntimeError):
    def __init__(self, kind: str, detail: str):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind  # "timeout" | "connection"


class UrllibTransport:
    def __call__(self, method: str, url: str, headers: dict, body: bytes | None, timeout: float):
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
        except urllib.error.HTTPError as e:
            return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read()
        except (socket.timeout, TimeoutError) as e:
            raise TransportError("timeout", str(e))
        except urllib.error.URLError as e:
            if isinstance(e.reason, (socket.timeout, TimeoutError)):
                raise TransportError("timeout", str(e.reason))
            raise TransportError("connection", str(e.reason))
        except (ConnectionError, OSError) as e:
            raise TransportError("connection", str(e))


def multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    boundary = "n13-" + uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, (fname, data, ctype) in files.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{fname}"\r\n'
                   f"Content-Type: {ctype}\r\n\r\n".encode() + data + b"\r\n")
    out.append(f"--{boundary}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={boundary}"


# ------------------------------------------------------------------ plans

def presentation_order(requests: list[dict], seed: int, min_gap: int = 2) -> list[dict]:
    """Seeded shuffle such that requests sharing a `pair_key` are at least `min_gap` apart."""
    rng = random.Random(seed)
    for _ in range(10000):
        order = requests[:]
        rng.shuffle(order)
        ok = True
        for i, r in enumerate(order):
            k = r.get("pair_key")
            if k is None:
                continue
            for j in range(max(0, i - min_gap + 1), i):
                if order[j].get("pair_key") == k:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            return order
    raise RuntimeError("could not satisfy non-adjacency")


def sha256_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def freeze_plan(plan: dict, plan_dir: Path) -> str:
    plan_dir.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(plan, indent=1, sort_keys=True).encode()
    (plan_dir / "plan.json").write_bytes(blob)
    h = hashlib.sha256(blob).hexdigest()
    (plan_dir / "plan.sha256").write_text(h + "\n")
    return h


def load_plan(plan_dir: Path) -> tuple[dict, str]:
    blob = (plan_dir / "plan.json").read_bytes()
    h = hashlib.sha256(blob).hexdigest()
    if (plan_dir / "plan.sha256").read_text().strip() != h:
        raise RuntimeError("plan.json does not match its frozen hash")
    return json.loads(blob), h


SETTLEMENT_DEFAULT = "A_list_price"   # owner policy 2026-11-25: video input tokens are covered by duration pricing
VIDEO_TOKENS_PER_S = cost.MEASURED["video_input_tokens_per_12s_call"] / 12.0
MARGIN = 1.25


def input_allowance_tokens(r: dict, model: str) -> float:
    """Token-rate input allowance for a video call under a settlement model (with margin)."""
    if model == "A_list_price":
        return 0.0
    if model == "B_plus_prompt_tokens":
        return 650 * MARGIN
    return VIDEO_TOKENS_PER_S * math.ceil(r.get("billable_seconds", 0.0)) * MARGIN


def request_estimate(r: dict, measured_tokens_per_image: float | None = None, model: str = SETTLEMENT_DEFAULT) -> float:
    """Reservation for one attempt. Always >= what settle_amount can charge for that attempt
    under the same settlement model (tested)."""
    out = r["params"]["max_tokens"] * cost.PRICES["output_usd_per_mtok"] / 1e6
    tok = cost.PRICES["image_usd_per_mtok"] / 1e6
    if r["kind"] == "video":
        secs = math.ceil(r.get("billable_seconds", 0.0))
        return secs * cost.PRICES["video_usd_per_hour"] / 3600 + input_allowance_tokens(r, model) * tok + out
    per_img = max(cost.ASSUMPTIONS["tokens_per_image_ceiling"], measured_tokens_per_image or 0)
    return (len(r["images"]) * per_img + cost.ASSUMPTIONS["prompt_tokens_billed_at_image_rate"]) * tok + out


def worst_case(plan: dict) -> dict:
    model = plan.get("settlement_model", SETTLEMENT_DEFAULT)
    per = [request_estimate(r, model=model) for r in plan["requests"]]
    n_att = 1 + plan["max_retries"]
    storage = cost.plan_cost([], n_assets=len(plan["uploads"]),
                             asset_mb=max([u["size_bytes"] for u in plan["uploads"]] + [0]) / 2 ** 20)["storage_usd"]
    rounding = cost.ASSUMPTIONS["token_period_rounding"] * (cost.PRICES["output_usd_per_mtok"] + cost.PRICES["image_usd_per_mtok"]) / 1e6
    secs = sum(math.ceil(r.get("billable_seconds", 0)) for r in plan["requests"] if r["kind"] == "video")
    return {"n_requests": len(per), "video_seconds": secs, "video_seconds_worst_case": secs * n_att,
            "expected_usd": sum(per) + storage + rounding,
            "worst_case_usd": sum(per) * n_att + storage + rounding,
            "per_request_max_usd": max(per) if per else 0.0, "attempts_per_request": n_att,
            "storage_usd": storage, "token_rounding_usd": rounding}


# ------------------------------------------------------------------ runner

class Stop(Exception):
    pass


class AllowanceExhausted(Stop):
    """Provider reports the plan allowance or usage limit is exhausted (Free plans have no
    overage). The run halts; the triggering request gets NO result, so a later resume re-sends it."""


HALT_CODES = {"workload_allowance_exhausted", "usage_limit_exceeded", "api_allowed_for_paid_plan"}


class Runner:
    def __init__(self, plan_dir: Path, run_dir: Path, ledger: Ledger, api_key: str,
                 transport=None, sleep=time.sleep, clock=time.time, timeout: float = 120.0,
                 poll_interval: float = 3.0, asset_timeout: float = 600.0, log=print,
                 reuse_assets_from: Path | None = None):
        self.plan, self.plan_sha = load_plan(plan_dir)
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.ledger, self.key = ledger, api_key
        self.redact = Redactor(api_key)
        self.http = transport or UrllibTransport()
        self.sleep, self.clock, self.timeout = sleep, clock, timeout
        self.poll_interval, self.asset_timeout = poll_interval, asset_timeout
        self.log = log
        self.events_path = self.run_dir / "events.jsonl"
        self.stim_root = ROOT / self.plan["stimulus_dir"]
        self.reuse_from = Path(reuse_assets_from) if reuse_assets_from else None

    # ---------------- event log
    def events(self) -> list[dict]:
        if not self.events_path.exists():
            return []
        return [json.loads(x) for x in self.events_path.read_text().splitlines() if x.strip()]

    def emit(self, ev: dict):
        ev = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(self.clock())) + "Z", **ev}
        line = self.redact(json.dumps(ev, sort_keys=True))
        with self.events_path.open("a") as f:
            f.write(line + "\n")

    # ---------------- http
    def _headers(self, ctype: str | None = "application/json") -> dict:
        h = {"x-api-key": self.key, "Accept": "application/json"}
        if ctype:
            h["Content-Type"] = ctype
        return h

    def _call(self, method, path, body=None, ctype="application/json"):
        t0 = self.clock()
        st, hd, raw = self.http(method, API_BASE + path, self._headers(ctype), body, self.timeout)
        return st, hd, raw, self.clock() - t0

    # ---------------- uploads
    def assets(self) -> dict:
        return {e["file_sha256"]: e for e in self.events() if e["event"] == "asset_ready"}

    def _import_assets(self):
        """Reuse assets already uploaded by an earlier run (same file SHA-256): avoids duplicate
        uploads and storage. Each reuse is recorded with its source run."""
        if self.reuse_from is None:
            return
        have = self.assets()
        src = [json.loads(x) for x in (self.reuse_from / "events.jsonl").read_text().splitlines() if x.strip()]
        wanted = {u["file_sha256"] for u in self.plan["uploads"]}
        for e in src:
            if e["event"] == "asset_ready" and e["file_sha256"] in wanted and e["file_sha256"] not in have:
                self.emit({**{k: v for k, v in e.items() if k != "ts"}, "reused_from_run": str(self.reuse_from)})
                have[e["file_sha256"]] = e

    def upload_all(self):
        self._import_assets()
        done = self.assets()
        for u in self.plan["uploads"]:
            if u["file_sha256"] in done:
                continue
            path = self.stim_root / u["file"]
            if sha256_file(path) != u["file_sha256"]:
                raise RuntimeError(f"file hash mismatch for {u['file']}")
            body, ctype = multipart({"method": "direct", "filename": u["upload_name"]},
                                    {"file": (u["upload_name"], path.read_bytes(), "video/mp4")})
            try:
                st, hd, raw, lat = self._call("POST", "/assets", body, ctype)
            except TransportError as e:
                self.emit({"event": "asset_error", "file_sha256": u["file_sha256"], "error": e.kind})
                raise
            rec = _json(raw)
            self.emit({"event": "asset_created", "file_sha256": u["file_sha256"], "http_status": st,
                       "latency_s": round(lat, 3), "response": rec})
            if st not in (200, 201) or not isinstance(rec, dict) or "_id" not in rec:
                raise RuntimeError(f"asset upload failed: HTTP {st}")
            aid = rec["_id"]
            t0 = self.clock()
            while True:
                st, hd, raw, lat = self._call("GET", f"/assets/{aid}", None, None)
                rec = _json(raw)
                status = rec.get("status") if isinstance(rec, dict) else None
                if status == "ready":
                    self.emit({"event": "asset_ready", "file_sha256": u["file_sha256"], "asset_id": aid,
                               "video_id": u["video_id"], "profile": u.get("profile"), "asset": rec})
                    break
                if status == "failed" or st >= 400:
                    self.emit({"event": "asset_failed", "file_sha256": u["file_sha256"], "asset_id": aid,
                               "http_status": st, "asset": rec})
                    break
                if self.clock() - t0 > self.asset_timeout:
                    self.emit({"event": "asset_timeout", "file_sha256": u["file_sha256"], "asset_id": aid})
                    break
                self.sleep(self.poll_interval)

    # ---------------- requests
    def body_for(self, r: dict, assets: dict) -> tuple[dict, dict]:
        """(wire body, persisted body). Persisted body replaces image bytes with their hashes."""
        p = r["params"]
        body = {"model_name": MODEL, "prompt": r["prompt"], "temperature": p["temperature"],
                "max_tokens": p["max_tokens"], "stream": False}
        if r.get("response_format") is not None:
            body["response_format"] = r["response_format"]
        for k in ("start_time", "end_time"):
            if k in p:
                body[k] = p[k]
        if r["kind"] == "video":
            a = assets.get(r["file_sha256"])
            if a is None:
                raise RuntimeError("asset not ready")
            body["video"] = {"type": "asset_id", "asset_id": a["asset_id"]}
            return body, body
        imgs, rec = [], []
        for im in r["images"]:
            data = (self.stim_root / im["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != im["sha256"]:
                raise RuntimeError("image hash mismatch")
            imgs.append({"name": im["name"], "base64_string": base64.b64encode(data).decode()})
            rec.append({"name": im["name"], "base64_sha256_of_file": im["sha256"]})
        body["image"] = imgs
        return body, {**body, "image": rec}

    def measured_tokens_per_image(self) -> float | None:
        vals = []
        for e in self.events():
            if e["event"] == "result" and e.get("kind") == "images" and e.get("usage", {}).get("input_tokens"):
                vals.append((e["usage"]["input_tokens"] - cost.ASSUMPTIONS["prompt_tokens_billed_at_image_rate"])
                            / max(1, e["n_images"]))
        return max(vals) if vals else None

    def settle_amount(self, r, est, http_status, usage) -> float:
        """Charged amount for one attempt under the plan's settlement model, capped at the
        reservation `est` only if usage is missing (then the reservation itself is charged)."""
        if http_status in FREE_STATUSES:
            return 0.0
        if http_status != 200 or not isinstance(usage, dict):
            return est
        model = self.plan.get("settlement_model", SETTLEMENT_DEFAULT)
        tok = cost.PRICES["image_usd_per_mtok"] / 1e6
        out_tok = usage.get("output_tokens")
        out_tok = r["params"]["max_tokens"] if out_tok is None else out_tok
        out = out_tok * cost.PRICES["output_usd_per_mtok"] / 1e6
        in_tok = usage.get("input_tokens")
        if r["kind"] == "video":
            dur = math.ceil(r["billable_seconds"]) * cost.PRICES["video_usd_per_hour"] / 3600
            if model == "A_list_price":
                extra = 0.0
            elif model == "B_plus_prompt_tokens":
                extra = 650 * tok
            else:
                extra = (in_tok if in_tok is not None else input_allowance_tokens(r, model)) * tok
            return dur + extra + out
        return (in_tok if in_tok is not None else est / tok) * tok + out

    def run(self, stop_after: int | None = None):
        allowed = self.ledger.auth["phases"].get(self.plan["phase"], {}).get("authorized_plans")
        if allowed is not None and self.plan["plan_id"] not in allowed:
            raise BudgetError(f"plan {self.plan['plan_id']!r} is not in the authorised plan list for phase {self.plan['phase']!r}")
        evs = self.events()
        if not evs:
            self.emit({"event": "run_start", "plan_sha256": self.plan_sha, "phase": self.plan["phase"],
                       "model_requested": MODEL, "key_fingerprint": key_fingerprint(self.key)})
        else:
            self.emit({"event": "run_resume", "plan_sha256": self.plan_sha})
        if any(e.get("plan_sha256") not in (None, self.plan_sha) for e in evs):
            raise RuntimeError("run directory belongs to a different plan")
        self._settle_orphans()
        self.upload_all()
        assets = self.assets()
        done = {e["request_id"] for e in self.events() if e["event"] == "result"}
        completed_now = 0
        for r in self.plan["requests"]:
            if r["request_id"] in done:
                continue
            if r["kind"] == "video" and r["file_sha256"] not in assets:
                self.emit({"event": "result", "request_id": r["request_id"], "kind": r["kind"],
                           "outcome": "skipped_asset_unavailable"})
                continue
            self._do_request(r, assets)
            completed_now += 1
            if stop_after is not None and completed_now >= stop_after:
                self.emit({"event": "run_stopped", "reason": f"stop_after={stop_after}"})
                raise Stop()
        self.emit({"event": "run_complete"})

    def _settle_orphans(self):
        started, ended = {}, set()
        for e in self.events():
            if e["event"] == "attempt_start":
                started[(e["request_id"], e["attempt"])] = e
            elif e["event"] in ("attempt_end", "attempt_orphaned"):
                ended.add((e["request_id"], e["attempt"]))
        for k, e in started.items():
            if k not in ended:
                self.ledger.settle(e["ledger_rid"], None, {"orphan": True})
                self.emit({"event": "attempt_orphaned", "request_id": k[0], "attempt": k[1],
                           "charged_usd": e["estimate_usd"], "note": "interrupted mid-call; charged at estimate"})

    def _next_attempt(self, rid) -> int:
        return 1 + max([e["attempt"] for e in self.events()
                        if e["event"] in ("attempt_start",) and e["request_id"] == rid] + [0])

    def _do_request(self, r, assets):
        body, persisted = self.body_for(r, assets)
        wire = json.dumps(body).encode()
        body_sha = hashlib.sha256(json.dumps(persisted, sort_keys=True).encode()).hexdigest()
        retries_left = self.plan["max_retries"]
        while True:
            attempt = self._next_attempt(r["request_id"])
            est = request_estimate(r, self.measured_tokens_per_image(), self.plan.get("settlement_model", SETTLEMENT_DEFAULT))
            try:
                vs = math.ceil(r.get("billable_seconds", 0)) if r["kind"] == "video" else 0
                lrid = self.ledger.reserve(self.plan["phase"], f"analyze:{r['kind']}", est,
                                           {"request_id": r["request_id"], "attempt": attempt}, video_seconds=vs)
            except BudgetError as e:
                self.emit({"event": "result", "request_id": r["request_id"], "kind": r["kind"],
                           "outcome": "skipped_budget", "detail": str(e)})
                return
            self.emit({"event": "attempt_start", "request_id": r["request_id"], "attempt": attempt,
                       "ledger_rid": lrid, "estimate_usd": est, "request_body": persisted,
                       "request_body_sha256": body_sha, "model_requested": MODEL})
            t0 = self.clock()
            try:
                st, hd, raw = self.http("POST", API_BASE + "/analyze", self._headers(), wire, self.timeout)
                err = None
            except TransportError as e:
                st, hd, raw, err = None, {}, b"", e.kind
            lat = self.clock() - t0
            rec = _json(raw)
            usage = rec.get("usage") if isinstance(rec, dict) else None
            charged = est if st is None else self.settle_amount(r, est, st, usage)
            self.ledger.settle(lrid, charged, {"http_status": st, "transport_error": err})
            self.emit({"event": "attempt_end", "request_id": r["request_id"], "attempt": attempt,
                       "http_status": st, "transport_error": err, "latency_s": round(lat, 3),
                       "response_headers": {k: v for k, v in hd.items() if k.startswith("x-ratelimit") or k in RATE_HEADERS or k.endswith("request-id")},
                       "response_raw": raw.decode("utf-8", "replace"), "charged_usd": charged})
            code = rec.get("code") if isinstance(rec, dict) else None
            if code in HALT_CODES:
                self.emit({"event": "run_halted", "request_id": r["request_id"], "reason": code,
                           "note": "allowance/usage limit; request left without result so resume re-sends it"})
                raise AllowanceExhausted(code)
            retryable = err is not None or st in RETRY_STATUSES
            if retryable and retries_left > 0:
                retries_left -= 1
                ra = hd.get("retry-after")
                self.sleep(min(float(ra), 120.0) if ra and _isnum(ra) else 2.0 * (self.plan["max_retries"] - retries_left))
                continue
            self._record_result(r, st, err, rec, raw, attempt)
            return

    def _record_result(self, r, st, err, rec, raw, attempt):
        out = {"event": "result", "request_id": r["request_id"], "kind": r["kind"], "attempts": attempt,
               "video_id": r.get("video_id"), "file_sha256": r.get("file_sha256"),
               "n_images": len(r.get("images", [])), "model_requested": MODEL,
               "model_returned": (rec.get("model_name") or rec.get("model")) if isinstance(rec, dict) else None}
        if err is not None:
            out.update(outcome="transport_failure", transport_error=err)
        elif st != 200:
            out.update(outcome="http_error", http_status=st,
                       error=rec if isinstance(rec, dict) else raw.decode("utf-8", "replace")[:2000])
        elif not isinstance(rec, dict) or not isinstance(rec.get("data"), str):
            out.update(outcome="provider_malformed", http_status=st, parsed={"category": "malformed", "label": None})
        else:
            p = parse(rec["data"], r["options"])
            out.update(outcome="answered", http_status=st, response_id=rec.get("id"), data=rec["data"],
                       finish_reason=rec.get("finish_reason"), usage=rec.get("usage"), provider_error=rec.get("error"),
                       parsed={"category": p.category, "label": p.label, "source": p.source, "matched": list(p.matched)},
                       parser="n13.scoring.parse v1")
        self.emit(out)


def _json(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _isnum(s) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("preflight")
    p1.add_argument("plan_dir")
    p2 = sub.add_parser("run")
    p2.add_argument("plan_dir")
    p2.add_argument("--run-dir", required=True)
    p2.add_argument("--stop-after", type=int)
    p2.add_argument("--reuse-assets-from", help="run dir whose ready assets (same file hash) are reused")
    a = ap.parse_args(argv)
    plan, h = load_plan(Path(a.plan_dir))
    L = Ledger()
    t = L.totals()
    ph = L.auth["phases"][plan["phase"]]
    used_phase = _usd(t.get(plan["phase"], {}))
    used_all = sum(_usd(v) for v in t.values())
    wc = worst_case(plan)
    head = {"plan_sha256": h, "phase": plan["phase"], "authorized": ph["authorized"], "phase_cap_usd": ph["cap_usd"],
            "phase_used_usd": round(used_phase, 6), "total_used_usd": round(used_all, 6), **{k: round(v, 6) if isinstance(v, float) else v for k, v in wc.items()}}
    # Fit rule: expected cost + 10% retry allowance must fit the remaining caps (smoke: 0 retries in
    # 16 calls). The all-attempts-retried worst case is reported; at run time every attempt is still
    # reserved individually, so no cap can be exceeded whatever happens.
    head["expected_plus_retry_allowance_usd"] = round(wc["expected_usd"] * 1.10, 6)
    head["fits"] = ph["authorized"] and used_phase + wc["expected_usd"] * 1.10 <= ph["cap_usd"] and \
        used_all + wc["expected_usd"] * 1.10 <= L.auth["total_cap_usd"]
    vcap, tcap = ph.get("video_seconds_cap"), L.auth.get("total_video_seconds_cap")
    used_ph_s = t.get(plan["phase"], {}).get("video_seconds", 0)
    head.update(phase_video_seconds_cap=vcap, phase_video_seconds_used=used_ph_s,
                allowance_video_seconds_used=L.video_seconds_used(), allowance_video_seconds_cap=tcap)
    # expected (no-retry) plan must fit the seconds caps; retries are then stopped by the ledger itself
    head["fits_video_seconds"] = (vcap is None or used_ph_s + wc["video_seconds"] * 1.10 <= vcap) and \
        (tcap is None or L.video_seconds_used() + wc["video_seconds"] * 1.10 <= tcap)
    allowed = ph.get("authorized_plans")
    head["plan_authorized"] = allowed is None or plan["plan_id"] in allowed
    head["fits"] = head["fits"] and head["fits_video_seconds"] and head["plan_authorized"]
    if a.cmd == "preflight":
        try:
            key = load_api_key()
            head["credentials"] = f"ok (fingerprint {key_fingerprint(key)})"
        except CredentialError as e:
            head["credentials"] = f"MISSING: {e}"
        print(json.dumps(head, indent=1))
        return 0 if head["fits"] else 1
    if not head["fits"]:
        print(json.dumps(head, indent=1))
        print("refusing to run: worst case does not fit the authorised cap", file=sys.stderr)
        return 1
    r = Runner(Path(a.plan_dir), Path(a.run_dir), L, load_api_key(), reuse_assets_from=a.reuse_assets_from)
    try:
        r.run(stop_after=a.stop_after)
    except AllowanceExhausted as e:
        print(f"HALTED: provider allowance/usage limit ({e}); resume with the same command when it is restored")
        return 4
    except Stop:
        print("stopped as requested; resume with the same command")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
