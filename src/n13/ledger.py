"""Persistent, append-only, hash-chained expenditure ledger with phase authorisation.

Three separately accounted quantities (owner policy, 2026-11-25):
  list-price equivalent  `actual_usd` on settle/restate records (field name kept for continuity).
                         Conservative list-price cost of each attempt under the plan's settlement
                         model. ALL dollar caps apply to this quantity.
  monetary expenditure   `monetary_usd`: money actually charged. $0 while the account is on the
                         Free plan (AUTHORIZATION.json `billing_plan`).
  allowance consumption  `video_seconds` on reserve records: analysed video-seconds of every
                         attempt (retries and orphans included), plus `prior_video_seconds`.
A `restate` record replaces the amounts of an earlier settlement (latest wins) without deleting
anything, e.g. when the settlement model is revised.

  budget/AUTHORIZATION.json   phase caps + `authorized` flags (edited only by the owner)
  ledger/spend_ledger.jsonl   one record per billable operation (reserve -> settle)

Every billable call must first `reserve()` its estimated cost. Reservation fails if the phase is
not authorised or if committed + reserved + estimate would exceed the phase cap or the total
cap. There is no network code in this repository during the offline phase.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AUTH_PATH = ROOT / "budget" / "AUTHORIZATION.json"
LEDGER_PATH = ROOT / "ledger" / "spend_ledger.jsonl"


class BudgetError(RuntimeError):
    pass


class Ledger:
    def __init__(self, ledger_path: Path = LEDGER_PATH, auth_path: Path = AUTH_PATH):
        self.path = Path(ledger_path)
        self.auth = json.loads(Path(auth_path).read_text())

    # ---------------------------------------------------------------- read
    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(ln) for ln in self.path.read_text().splitlines() if ln.strip()]

    def verify_chain(self) -> bool:
        prev = "0" * 64
        for r in self.records():
            body = {k: v for k, v in r.items() if k != "hash"}
            if r.get("prev") != prev or r["hash"] != _h(body):
                return False
            prev = r["hash"]
        return True

    def totals(self) -> dict:
        """Per phase: committed (list-price equivalent of settled attempts; the estimate if the
        amount is unknown), open (unsettled reservations at estimate), monetary_usd, video_seconds."""
        res, settled = {}, {}
        for r in self.records():
            if r["type"] == "reserve":
                res[r["rid"]] = r
            elif r["type"] in ("settle", "restate"):
                settled[r["rid"]] = r                     # latest settle/restate wins
        by_phase: dict = {}
        for rid, r in res.items():
            ph = by_phase.setdefault(r["phase"], {"committed": 0.0, "open": 0.0, "monetary_usd": 0.0, "video_seconds": 0})
            ph["video_seconds"] += r.get("video_seconds", 0)   # every attempt counts (allowance)
            if rid in settled:
                s = settled[rid]
                ph["committed"] += max(s["actual_usd"] if s["actual_usd"] is not None else r["estimate_usd"], 0.0)
                ph["monetary_usd"] += s.get("monetary_usd") or 0.0
            else:
                ph["open"] += r["estimate_usd"]
        return by_phase

    # ---------------------------------------------------------------- write
    def video_seconds_used(self) -> float:
        """Allowance usage in analysed video-seconds: all reserved attempts (any phase), plus usage
        recorded outside this ledger (`prior_video_seconds` in AUTHORIZATION.json)."""
        return sum(v.get("video_seconds", 0) for v in self.totals().values()) + self.auth.get("prior_video_seconds", 0)

    def reserve(self, phase: str, operation: str, estimate_usd: float, detail: dict | None = None,
                video_seconds: float = 0) -> str:
        ph = self.auth["phases"].get(phase)
        if ph is None:
            raise BudgetError(f"unknown phase {phase!r}")
        if not ph["authorized"]:
            raise BudgetError(f"phase {phase!r} is not authorised")
        if estimate_usd < 0:
            raise BudgetError("negative estimate")
        t = self.totals()
        used_phase = _usd(t.get(phase, {}))
        used_all = sum(_usd(v) for v in t.values())
        if used_phase + estimate_usd > ph["cap_usd"] + 1e-12:
            raise BudgetError(f"phase cap exceeded: {used_phase:.6f} + {estimate_usd:.6f} > {ph['cap_usd']}")
        if used_all + estimate_usd > self.auth["total_cap_usd"] + 1e-12:
            raise BudgetError("total cap exceeded")
        if video_seconds:
            vcap = ph.get("video_seconds_cap")
            used_ph_s = t.get(phase, {}).get("video_seconds", 0)
            if vcap is not None and used_ph_s + video_seconds > vcap:
                raise BudgetError(f"phase video-seconds cap exceeded: {used_ph_s} + {video_seconds} > {vcap}")
            tcap = self.auth.get("total_video_seconds_cap")
            if tcap is not None and self.video_seconds_used() + video_seconds > tcap:
                raise BudgetError("total video-seconds (provider allowance) cap exceeded")
        rid = hashlib.sha256(f"{time.time_ns()}|{phase}|{operation}".encode()).hexdigest()[:16]
        rec = {"type": "reserve", "rid": rid, "phase": phase, "operation": operation,
               "estimate_usd": estimate_usd, "detail": detail or {}}
        if video_seconds:
            rec["video_seconds"] = video_seconds
        self._append(rec)
        return rid

    def settle(self, rid: str, actual_usd: float | None, detail: dict | None = None,
               monetary_usd: float | None = None):
        """actual_usd = list-price equivalent (None = unknown: the estimate stays committed).
        monetary_usd defaults to 0 on the Free plan and to the list-price amount otherwise."""
        if not any(r["type"] == "reserve" and r["rid"] == rid for r in self.records()):
            raise BudgetError(f"unknown reservation {rid}")
        if any(r["type"] == "settle" and r["rid"] == rid for r in self.records()):
            raise BudgetError(f"reservation {rid} already settled")
        if monetary_usd is None:
            monetary_usd = 0.0 if self.auth.get("billing_plan") == "free" else actual_usd
        self._append({"type": "settle", "rid": rid, "actual_usd": actual_usd, "monetary_usd": monetary_usd,
                      "detail": detail or {}})

    def restate(self, rid: str, actual_usd: float, monetary_usd: float, reason: str, detail: dict | None = None):
        if not any(r["type"] == "settle" and r["rid"] == rid for r in self.records()):
            raise BudgetError(f"cannot restate unsettled reservation {rid}")
        self._append({"type": "restate", "rid": rid, "actual_usd": actual_usd, "monetary_usd": monetary_usd,
                      "reason": reason, "detail": detail or {}})

    def _append(self, body: dict):
        recs = self.records()
        body = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **body,
                "prev": recs[-1]["hash"] if recs else "0" * 64}
        body["hash"] = _h(body)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(body, sort_keys=True) + "\n")


def _usd(ph: dict) -> float:
    """Dollar usage of a phase-totals entry (committed + open), ignoring non-dollar fields."""
    return ph.get("committed", 0.0) + ph.get("open", 0.0)


def _h(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


if __name__ == "__main__":
    L = Ledger()
    t = L.totals()
    print(json.dumps({"chain_ok": L.verify_chain(), "totals": t,
                      "list_price_equivalent_usd_total": round(sum(_usd(v) for v in t.values()), 6),
                      "monetary_usd_total": round(sum(v["monetary_usd"] for v in t.values()), 6),
                      "billing_plan": L.auth.get("billing_plan"),
                      "video_seconds_used_incl_prior": L.video_seconds_used(),
                      "total_video_seconds_cap": L.auth.get("total_video_seconds_cap"),
                      "phases": L.auth["phases"], "total_cap_usd": L.auth["total_cap_usd"]}, indent=1))
