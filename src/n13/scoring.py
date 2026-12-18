"""Response parsing and pair-level scoring, keyed to semantic labels (object id or direction),
never to option position.

Response categories:
  valid      exactly one option identified
  ambiguous  more than one option identified, or "both / neither / same time"
  refusal    explicit inability or refusal, with no option identified
  malformed  empty, unparseable, or no option identified
Only `valid` responses produce a prediction. Nothing is coerced.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .scene import PALETTE, SHAPES

REFUSAL_PAT = re.compile(r"\b(cannot|can't|can not|unable|not possible|impossible to|no way to|"
                         r"i'm sorry|i am sorry|not (?:able|clear|visible|determinable)|unclear|"
                         r"insufficient|don't know|do not know|cannot be determined)\b", re.I)
# "neither / same time" overrides a single option hit; "both" only marks ambiguity when no single
# option is identified (so "both objects moved closer together" stays a valid direction answer).
AMBIG_STRONG = re.compile(r"\b(neither|simultaneous(?:ly)?|at the same time|same time|none of)\b", re.I)
AMBIG_WEAK = re.compile(r"\bboth\b", re.I)
DIRECTION_ALIASES = {
    "up": ["up", "upward", "upwards", "rose", "rises", "higher"],
    "down": ["down", "downward", "downwards", "fell", "falls", "lower"],
    "closer": ["closer", "closer together", "toward each other", "towards each other", "approach", "approached", "nearer"],
    "farther": ["farther", "further", "farther apart", "further apart", "apart", "away from each other", "separated"],
}


@dataclass(frozen=True)
class Parsed:
    category: str          # valid | ambiguous | refusal | malformed
    label: str | None
    source: str            # json | text | none
    matched: tuple = ()


def _aliases(opt: dict) -> list[str]:
    lab, text = opt["label"], opt["text"].lower()
    if lab in DIRECTION_ALIASES:
        return [text] + DIRECTION_ALIASES[lab]
    words = text.replace("the ", "").split()
    colour = [w for w in words if w in PALETTE]
    shape = [w for w in words if w in SHAPES]
    return [text, text.replace("the ", "")] + colour + shape


def _match(s: str, opts: list[dict]) -> list[str]:
    s = s.lower()
    hits = []
    for o in opts:
        for a in _aliases(o):
            if re.search(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", s):
                hits.append(o["label"])
                break
    return hits


def _extract_json_answer(raw: str):
    cand = raw.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", cand, re.S)
    if m:
        cand = m.group(1).strip()
    m = re.search(r"\{.*\}", cand, re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if isinstance(obj, dict) and isinstance(obj.get("answer"), str):
        return obj["answer"]
    return None


def parse(raw: str | None, opts: list[dict]) -> Parsed:
    if raw is None or not raw.strip():
        return Parsed("malformed", None, "none")
    ans = _extract_json_answer(raw)
    src = "json" if ans is not None else "text"
    s = ans if ans is not None else raw
    # exact option text is decisive
    exact = [o["label"] for o in opts if s.strip().strip('."').lower() == o["text"].lower()]
    if len(exact) == 1:
        return Parsed("valid", exact[0], src, tuple(exact))
    hits = _match(s, opts)
    if len(hits) == 1 and not AMBIG_STRONG.search(s):
        return Parsed("valid", hits[0], src, tuple(hits))
    if len(hits) > 1 or AMBIG_STRONG.search(s) or AMBIG_WEAK.search(s):
        return Parsed("ambiguous", None, src, tuple(hits))
    if REFUSAL_PAT.search(s):
        return Parsed("refusal", None, src)
    return Parsed("malformed", None, src)


# ------------------------------------------------------------------ pair outcomes

PAIR_OUTCOMES = ("both_correct", "both_incorrect", "invariant_A", "invariant_B", "incomplete")


def pair_outcome(pred1: str | None, pred2: str | None, oracle1: str, oracle2: str) -> str:
    """oracle1 = label 'A' (correct for v1), oracle2 = label 'B' (correct for v2).
    invariant_A: both predictions equal oracle1; invariant_B: both equal oracle2."""
    if oracle1 == oracle2:
        raise ValueError("not a counterfactual pair")
    if pred1 is None or pred2 is None:
        return "incomplete"
    if pred1 == oracle1 and pred2 == oracle2:
        return "both_correct"
    if pred1 == oracle2 and pred2 == oracle1:
        return "both_incorrect"
    if pred1 == pred2 == oracle1:
        return "invariant_A"
    if pred1 == pred2 == oracle2:
        return "invariant_B"
    raise ValueError(f"prediction outside the option set: {pred1!r}, {pred2!r}")


def metrics(outcomes: list[str], n_invalid_videos: int | None = None) -> dict:
    """Pair-level metrics. Rates are reported over complete pairs and, separately, with
    incomplete pairs counted as failures (strict). Individual accuracy over complete pairs
    equals both_correct + (invariant_A + invariant_B)/2."""
    n = len(outcomes)
    k = {o: outcomes.count(o) for o in PAIR_OUTCOMES}
    nc = n - k["incomplete"]
    def r(x, d):
        return x / d if d else float("nan")
    return {
        "n_pairs": n, "n_complete": nc, "counts": k,
        "paired_accuracy": r(k["both_correct"], nc),
        "individual_accuracy": r(2 * k["both_correct"] + k["invariant_A"] + k["invariant_B"], 2 * nc),
        "counterfactual_sensitivity": r(k["both_correct"] + k["both_incorrect"], nc),
        "paired_accuracy_strict": r(k["both_correct"], n),
        "counterfactual_sensitivity_strict": r(k["both_correct"] + k["both_incorrect"], n),
        "incomplete_rate": r(k["incomplete"], n),
        **({"n_invalid_videos": n_invalid_videos} if n_invalid_videos is not None else {}),
    }
