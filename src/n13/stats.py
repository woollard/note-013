"""Reference baselines and family-clustered summaries. The confirmatory test is NOT fixed here."""
from __future__ import annotations

import itertools
import random

from .scoring import metrics, pair_outcome


def exact_baseline(p_first: float = 0.5, p_first_v2: float | None = None) -> dict:
    """Exact pair-level metrics when each video's prediction is independently 'oracle1' with
    probability p_first (v1) and p_first_v2 (v2; defaults to p_first, i.e. answer-insensitive
    bias toward one object)."""
    q1 = p_first
    q2 = p_first if p_first_v2 is None else p_first_v2
    probs = {"both_correct": q1 * (1 - q2), "both_incorrect": (1 - q1) * q2,
             "invariant_A": q1 * q2, "invariant_B": (1 - q1) * (1 - q2)}
    return {"outcome_probs": probs, "paired_accuracy": probs["both_correct"],
            "individual_accuracy": (q1 + (1 - q2)) / 2,
            "counterfactual_sensitivity": probs["both_correct"] + probs["both_incorrect"]}


def enumerate_uniform() -> dict:
    """Brute-force check of the uniform baseline (no closed forms)."""
    outs = [pair_outcome(a, b, "A", "B") for a, b in itertools.product("AB", repeat=2)]
    return metrics(outs)


def family_means(rows: list[dict], metric: str) -> dict:
    """rows: {'family_id', 'outcome'}. Each family contributes one value (its metric over its own
    pairs), so families with more variants do not get more weight."""
    by = {}
    for r in rows:
        by.setdefault(r["family_id"], []).append(r["outcome"])
    vals = {f: metrics(o)[metric] for f, o in by.items()}
    return {f: v for f, v in vals.items() if v == v}  # drop NaN (all-incomplete families)


def cluster_bootstrap(rows: list[dict], metric: str, n_boot: int = 2000, seed: int = 0) -> dict:
    vals = list(family_means(rows, metric).values())
    if not vals:
        return {"estimate": float("nan"), "ci95": [float("nan")] * 2, "n_families": 0}
    rng = random.Random(seed)
    est = sum(vals) / len(vals)
    boots = sorted(sum(rng.choice(vals) for _ in vals) / len(vals) for _ in range(n_boot))
    return {"estimate": est, "ci95": [boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]],
            "n_families": len(vals)}
